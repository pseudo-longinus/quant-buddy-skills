"""Bind a presentation edit to a verified, owned, already-published page.

This is a separate candidate receipt, never a rewritten Compose build receipt.
Publication continues through the normal browser, data and version gates.
"""
import hashlib
import json
import re
from html.parser import HTMLParser
from pathlib import Path
import common as C
import execution_plan as EP
import delivery_state as DS
import page_title_contract as PTC

VERSION = 'qbv_presentation_maintenance_v1'


class _BespokeRuntime(HTMLParser):
    """Keep authored data scripts and declarative bindings immutable.

    Explicit presentation scripts are DOM-only additions, sealed separately by
    the candidate hash. They cannot replace existing runtime scripts.
    hybrid-v1 pages are recognized by their root/render-engine markers so the
    presentation contract can seal the compiled runtime without BOOT.
    """
    BINDINGS = {'data-package-role', 'data-outputs', 'data-formulas', 'data-stats',
                'data-unit', 'data-qb-runtime-src', 'data-grant-id', 'data-package-id'}
    NETWORK = re.compile(r'\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon|'
                         r'importScripts|eval|Function|QB_DATA_RUNTIME|DATA|FORMULAS|'
                         r'package_id|grant_id|signature)\b|https?://|\bimport\s*\(')

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.scripts, self.bindings = [], []
        self.active = None
        self.bespoke = False
        self.hybrid = False

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get('data-qb-page-design') == 'bespoke-v1':
            self.bespoke = True
        if values.get('data-qb-page-design') == 'hybrid-v1' \
                or values.get('data-qb-render-engine') == 'hybrid-v1':
            self.hybrid = True
        bindings = sorted((k, v) for k, v in attrs if k in self.BINDINGS)
        if bindings:
            self.bindings.append((tag, values.get('id'), bindings))
        if tag == 'script':
            self.active = [sorted(attrs), '', values.get('data-qb-presentation-script') == 'true']

    def handle_data(self, data):
        if self.active is not None:
            self.active[1] += data

    def handle_endtag(self, tag):
        if tag != 'script' or self.active is None:
            return
        attrs, body, presentation = self.active
        if presentation:
            if dict(attrs).get('src') or self.NETWORK.search(body):
                raise EP.PlanError('MAINTENANCE_PRESENTATION_SCRIPT_INVALID',
                                   '展示脚本只能操作DOM，不能加载外部脚本、取数或改写数据合同')
        else:
            self.scripts.append((attrs, body))
        self.active = None


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _hybrid_spec_script(attrs):
    values = dict(attrs)
    return values.get('id') == 'qb-hybrid-spec' and values.get('type') == 'application/json'


def _hybrid_contract(parsed, kernels):
    """hybrid-v1 数据合同：锁定数据层，展示层（theme/文案/布局/样式）可改。

    除 qb-hybrid-spec JSON（只锁数据字段）与纯 DOM 展示脚本（NETWORK 黑名单校验）
    外，其余所有 script（credentials/runtime/data kernel）与声明式绑定保持不可变。
    kernel 只允许整体保持：源页有则必须唯一且哈希不变，源页无则必须保持为空，
    维护中不得凭空新增或删除实时取数内核。
    """
    spec_bodies, scripts = [], []
    for attrs, body in parsed.scripts:
        if _hybrid_spec_script(attrs):
            spec_bodies.append(body)
        else:
            scripts.append((attrs, body))
    if len(spec_bodies) != 1:
        raise EP.PlanError('MAINTENANCE_RUNTIME_UNSUPPORTED',
                           'hybrid-v1维护要求存在且仅存在一个qb-hybrid-spec数据合同脚本')
    try:
        spec = json.loads(spec_bodies[0])
    except (ValueError, TypeError) as exc:
        raise EP.PlanError('MAINTENANCE_RUNTIME_INVALID', 'hybrid-v1数据合同不可解析') from exc
    if not isinstance(spec, dict):
        raise EP.PlanError('MAINTENANCE_RUNTIME_INVALID', 'hybrid-v1数据合同必须是JSON对象')
    if len(kernels) > 1:
        raise EP.PlanError('MAINTENANCE_RUNTIME_UNSUPPORTED',
                           'hybrid-v1维护至多保留唯一实时取数内核')
    elements = spec.get('elements') if isinstance(spec.get('elements'), dict) else {}
    element_sources = {}
    for element_id, node in elements.items():
        props = node.get('props') if isinstance(node, dict) and isinstance(node.get('props'), dict) else {}
        if 'dataSource' in props:
            element_sources[element_id] = props['dataSource']
    return {'kind': 'hybrid-v1', 'scripts': scripts, 'bindings': parsed.bindings,
            'kernel_sha256': sha(kernels[0]) if kernels else '',
            'spec': {'schemaVersion': spec.get('schemaVersion'),
                     'renderEngine': spec.get('renderEngine'),
                     'dataSources': spec.get('dataSources'),
                     'snapshots': spec.get('snapshots'),
                     'sources': spec.get('sources'),
                     'elementDataSource': element_sources}}


def _contract_dict(document):
    document = document.replace('\r\n', '\n')
    matches = re.findall(r'^const BOOT = (.+);$', document, re.M)
    kernels = re.findall(r'/\* QB_DATA_KERNEL_START:v2 \*/.*?/\* QB_DATA_KERNEL_END:v2 \*/', document, re.S)
    if not matches:
        parsed = _BespokeRuntime()
        parsed.feed(document)
        if parsed.active is not None:
            raise EP.PlanError('MAINTENANCE_RUNTIME_UNSUPPORTED', '维护要求标准BOOT、bespoke-v1或hybrid-v1页面')
        if parsed.hybrid:
            return _hybrid_contract(parsed, kernels)
        if not parsed.bespoke or len(kernels) != 1 or not parsed.scripts:
            raise EP.PlanError('MAINTENANCE_RUNTIME_UNSUPPORTED', '维护要求标准BOOT、bespoke-v1或hybrid-v1页面')
        return {'kind': 'bespoke-v1', 'scripts': parsed.scripts,
                'bindings': parsed.bindings, 'kernel_sha256': sha(kernels[0])}
    if len(matches) != 1:
        raise EP.PlanError('MAINTENANCE_RUNTIME_UNSUPPORTED', '标准看板必须保留唯一BOOT合同')
    try:
        boot = json.loads(matches[0])
    except (ValueError, TypeError) as exc:
        raise EP.PlanError('MAINTENANCE_RUNTIME_INVALID', '看板合同不可解析') from exc
    # Only presentation panels/share labels/build time may change. Sources,
    # credentials, read configuration and any future unknown fields stay equal.
    source = {k: v for k, v in boot.items() if k not in ('panels', 'share', 'generatedAt')}
    if len(kernels) != 1:
        raise EP.PlanError('MAINTENANCE_RUNTIME_UNSUPPORTED', '维护必须保留唯一标准实时取数内核')
    return {'boot': source, 'kernel_sha256': sha(kernels[0])}


def contract(document):
    return EP.digest(_contract_dict(document))


def _context(sp, params, plan):
    task, page = plan['task_id'], plan['target_page_id']
    routing, _, error = sp._read_routing_credential(task)
    if error:
        raise EP.PlanError('MAINTENANCE_ROUTE_REQUIRED', '维护路由不可读取')
    reference = (routing or {}).get('existing_page_reference') or {}
    if reference.get('page_id') != page or sp._existing_page_route_mode(reference) != 'in_place':
        raise EP.PlanError('MAINTENANCE_ROUTE_REQUIRED', '先interpret并确认同页原位维护权限')
    state = DS.load(task, page)
    if (state.get('last_write') or {}).get('status') in ('pending', 'unknown'):
        raise EP.PlanError('PUBLISH_OUTCOME_UNKNOWN', '先确认上次发布结果，不准备或重放维护写入')
    if state.get('delivery_state') != 'published' or not state.get('last_good_version'):
        raise EP.PlanError('MAINTENANCE_PUBLISHED_REQUIRED', '此入口只维护已完成公开验收的页面')
    result = sp.cmd_template({'page_id': page})
    if not isinstance(result, dict) or result.get('code') != 0:
        raise EP.PlanError('MAINTENANCE_PAGE_UNAVAILABLE', '无法核对线上页面，未写入')
    meta = sp._template_record(result)
    if meta.get('can_update_in_place') is not True or meta.get('access_role') not in ('owner', 'page_admin'):
        raise EP.PlanError('MAINTENANCE_OWNER_REQUIRED', '维护需要服务端确认owner/page_admin写权限')
    current = DS._remote(meta)
    if (current['page_id'] != page or type(current['version_no']) is not int
            or current['version_no'] < 1 or not re.fullmatch(r'[a-f0-9]{64}', str(current['sha256'] or ''))
            or not str(current['url'] or '').startswith('https://')):
        raise EP.PlanError('MAINTENANCE_BASE_INVALID', '维护基线身份、版本或哈希不完整')
    if current != state['last_good_version']:
        raise EP.PlanError('MAINTENANCE_BASE_CHANGED', '线上版本不是本任务最后已验收版本；先对齐并发修改')
    return current, meta


def _candidate(params):
    path = Path(str(params.get('html_file') or '')).resolve()
    try:
        raw = path.read_bytes()
        document = raw.decode('utf-8')
    except (OSError, UnicodeError) as exc:
        raise EP.PlanError('MAINTENANCE_CANDIDATE_REQUIRED', '提供可读取的UTF-8候选HTML文件') from exc
    return path, document, hashlib.sha256(raw).hexdigest()


def _block_review(task, page, source, candidate):
    import page_blocks as PB
    if 'data-qb-page-blocks' not in source:
        return {}
    try:
        previous, current = PB.inspect(source), PB.inspect(candidate)
    except PB.BlockError:
        return {}
    import page_baseline
    clarification = page_baseline.block_clarification(previous, page_baseline.host_block_reference())
    if clarification:
        raise clarification
    if previous is None or current is None:
        return {}
    scope = page_baseline.block_edit_scope(task, page)
    return {'block_changes': PB.compare(previous, current),
            'block_edit_review': {
                'locked': scope is not None,
                **({'target_block_id': scope['block_id']} if scope else {}),
                'instruction': ('发布前核对实际区块差异。修改单个已有区块时先锁定唯一目标，只改该区块并保留 ID；'
                                '目标不明确先向用户确认，本轮不要发布。明确新增时只插入新块，不改已有块或其序号。'),
            }}


def prepare(sp, params):
    try:
        plan = EP.require(str(params.get('task_id') or ''), page_id=params.get('page_id'), plan_hash=params.get('plan_hash'))
        base, meta = _context(sp, params, plan)
        path, document, candidate_hash = _candidate(params)
        source, error = sp._fetch_oss(base['url'])
        if error or sha(source) != base['sha256']:
            raise EP.PlanError('MAINTENANCE_BASE_DOCUMENT_MISMATCH', '线上正文与权威版本哈希不一致')
        mode = params.get('maintenance_mode', 'presentation')
        if mode not in ('presentation', 'runtime_loading'):
            raise EP.PlanError('MAINTENANCE_MODE_INVALID', '仅支持presentation或runtime_loading维护')
        runtime = contract(source)
        loading_review = None
        if mode == 'runtime_loading':
            if _contract_dict(source).get('kind') == 'hybrid-v1':
                raise EP.PlanError('MAINTENANCE_RUNTIME_UNSUPPORTED',
                                   'hybrid-v1页面仅支持presentation展示维护；实时加载钩子维护只支持bespoke-v1页面')
            import loading_maintenance as LM
            # Validate standard bespoke/kernel eligibility before the narrow hook review.
            contract(document)
            loading_review = LM.review(source, document)
            runtime = contract(document)
        elif contract(document) != runtime:
            raise EP.PlanError('MAINTENANCE_DATA_CONTRACT_CHANGED', '此入口仅支持展示层维护；数据源或实时取数合同变化需要重新验证构建')
        normalized, title_check = PTC.prepare(document, params)
        if mode == 'runtime_loading' and normalized != document:
            raise EP.PlanError('MAINTENANCE_LOADING_CONTRACT_CHANGED', '加载维护必须先对齐标题，不能隐式改写候选正文')
        if normalized != document:
            path = path.with_name(path.stem + '-title-candidate.html')
            path.write_bytes(normalized.encode('utf-8'))
            document, candidate_hash = normalized, sha(normalized)
        turn = C.current_trace_context().get('turn_id')
        if not turn:
            raise EP.PlanError('MAINTENANCE_TURN_REQUIRED', '维护需要可信的当前用户轮次')
        block_review = _block_review(plan['task_id'], plan['target_page_id'], source, document)
        record = {'version': VERSION, 'task_id': plan['task_id'], 'page_id': plan['target_page_id'],
                  'page_title': title_check,
                  'plan_hash': plan['plan_hash'], 'turn_id': turn, 'base': base,
                  'html_file': str(path), 'html_sha256': candidate_hash, 'runtime_digest': runtime}
        if loading_review is not None:
            record.update(maintenance_mode=mode, loading_review=loading_review)
        if params.get('recover_runtime_evidence'):
            mapping = params.get('receipt_path_map', {})
            if not isinstance(mapping, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in mapping.items()):
                raise EP.PlanError('MAINTENANCE_RECEIPT_MAP_INVALID', '收据映射必须是原路径到本地路径的对象')
            record['receipt_path_map'] = mapping
        digest = EP.digest(record)
        receipt = C.task_temp_path(plan['task_id'], 'receipts/maintenance/' + digest + '.json', create_parent=True)
        EP.atomic_json(receipt, record)
        publish = {k: v for k, v in params.items() if not k.startswith('_')}
        publish.update(maintenance_mode=mode, maintenance_receipt_file=str(receipt),
                       maintenance_receipt_sha256=digest, html_file=str(path), plan_hash=plan['plan_hash'], turn_id=turn,
                       title=title_check['title'])
        if params.get('recover_runtime_evidence'):
            import runtime_route
            recovered = runtime_route.bind(publish)
            publish.update(route_receipt_file=recovered['route_receipt_file'],
                           live_data_mode=publish.get('live_data_mode') or recovered['live_data_mode'],
                           validation_receipt_files=[r['receipt_file'] for r in recovered['selected_routes'] if r['kind'] == 'formula'],
                           grant_validation_receipt_files=[r['receipt_file'] for r in recovered['selected_routes'] if r['kind'] != 'formula'])
        publish_path = path.parent / ('maintenance-publish-' + digest[:12] + '.json')
        EP.atomic_json(publish_path, publish)
        return {'code': 0, 'terminal': False, 'page_id': plan['target_page_id'], 'base': base,
                'candidate_sha256': candidate_hash, 'runtime_unchanged': mode == 'presentation',
                **({'loading_review': loading_review} if loading_review is not None else {}),
                'maintenance_receipt_file': str(receipt), **block_review,
                'next_action': {'command': 'publish_verified', 'params_file': str(publish_path),
                                **({'instruction': block_review['block_edit_review']['instruction']} if block_review else {})}}
    except EP.PlanError as exc:
        return exc.as_dict()
    except PTC.TitleError as exc:
        return exc.as_dict()


def validate(sp, params, plan):
    if params.get('maintenance_mode') not in ('presentation', 'runtime_loading'):
        raise EP.PlanError('MAINTENANCE_MODE_INVALID', '仅支持presentation或runtime_loading维护')
    digest = str(params.get('maintenance_receipt_sha256') or '')
    if not re.fullmatch(r'[a-f0-9]{64}', digest):
        raise EP.PlanError('MAINTENANCE_RECEIPT_REQUIRED', '先prepare_maintenance绑定候选')
    expected = C.task_temp_path(plan['task_id'], 'receipts/maintenance/' + digest + '.json').resolve()
    if Path(str(params.get('maintenance_receipt_file') or '')).resolve() != expected:
        raise EP.PlanError('MAINTENANCE_RECEIPT_INVALID', '维护收据必须属于当前任务')
    try:
        record = json.loads(expected.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise EP.PlanError('MAINTENANCE_RECEIPT_INVALID', '维护收据不可读取') from exc
    if EP.digest(record) != digest or record.get('version') != VERSION:
        raise EP.PlanError('MAINTENANCE_RECEIPT_INVALID', '维护收据哈希不一致')
    if record.get('maintenance_mode', 'presentation') != params.get('maintenance_mode'):
        raise EP.PlanError('MAINTENANCE_MODE_INVALID', '维护模式与候选收据不一致')
    required = {'task_id': plan['task_id'], 'page_id': plan['target_page_id'],
                'plan_hash': plan['plan_hash'], 'turn_id': C.current_trace_context().get('turn_id')}
    if not required['turn_id'] or any(record.get(k) != v for k, v in required.items()):
        raise EP.PlanError('MAINTENANCE_RECEIPT_STALE', '候选不属于当前任务、轮次或计划')
    path, document, candidate_hash = _candidate(params)
    if str(path) != record['html_file'] or candidate_hash != record['html_sha256'] or contract(document) != record['runtime_digest']:
        raise EP.PlanError('MAINTENANCE_CANDIDATE_CHANGED', '维护候选已改变，重新prepare并验收')
    try:
        normalized, title_check = PTC.prepare(document, params)
    except PTC.TitleError as exc:
        raise EP.PlanError(exc.error, str(exc)) from exc
    if normalized != document or record.get('page_title', {}).get('title') not in (None, title_check['title']):
        raise EP.PlanError('MAINTENANCE_CANDIDATE_CHANGED', '维护标题变化，重新prepare并验收')
    base, _ = _context(sp, params, plan)
    if base != record['base']:
        raise EP.PlanError('MAINTENANCE_BASE_CHANGED', '维护基线已改变，停止覆盖')
    if params.get('maintenance_mode') == 'runtime_loading':
        import loading_maintenance as LM
        source, error = sp._fetch_oss(base['url'])
        if error or sha(source) != base['sha256'] or LM.review(source, document) != record.get('loading_review'):
            raise EP.PlanError('MAINTENANCE_LOADING_CONTRACT_CHANGED', '加载维护原文或受保护语句发生变化')
    return record
