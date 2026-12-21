"""Controlled full-page Compose assembly using reviewed layout, never source credentials."""
import copy
import hashlib
import html
import page_title_contract as PTC
import json
import re
from html.parser import HTMLParser
from pathlib import Path
import common as C
import execution_plan as EP
import runtime_credentials as RC
import compose_inputs as CI
import delivery_recovery as DR
import compose_presentation as CP
import compose_quality as CQ
import page_style as PS
import page_blocks as PB

RECEIPT_FILE = 'receipts/compose-build.json'
SUPPORTED = {'layout', 'layout+style', 'original'}

COMPOSE_LAYOUT_CSS = (
    '.qb-compose-module,.qb-compose-presentation{grid-column:1/-1;min-width:0;max-width:100%}'
    '.qb-compose-presentation>*{min-width:0;max-width:100%}'
    '.qb-table-scroll{width:100%;max-width:100%;overflow-x:auto;overscroll-behavior-inline:contain;-webkit-overflow-scrolling:touch}'
    '.qb-table-scroll>table{width:100%}'
    '.qb-compose-module>h2{margin:12px 0 20px;font-size:24px;line-height:1.4}'
    '.qb-compose-panels{display:grid;gap:20px;grid-template-columns:repeat(12,minmax(0,1fr));align-items:start}'
    '@media(max-width:680px) and (max-height:650px){'
    '.qb-dashboard{padding-top:8px}'
    '.qb-dashboard .std-hero{margin-bottom:6px;padding-bottom:6px}'
    '.qb-dashboard .std-lead{margin-top:4px}'
    '.qb-dashboard .lead-note{margin-top:2px;line-height:1.35}'
    '.qb-dashboard #grid,.qb-compose-panels{gap:10px}'
    '.qb-compose-module>h2{margin:2px 0 6px;font-size:20px;line-height:1.25}'
    '}'
)

_TABLE_SCROLL_WRAPPERS = {'qb-table-scroll', 'prose-table'}

# G3 L1: safe line-break fallback CSS. Long tokens (codes, URLs, numbers) wrap
# instead of overflowing 320px/390px viewports. R3 red line: this only enables
# wrapping and column shrink — it never adds a horizontal scrollbar to core
# content (tables keep the sanctioned .qb-table-scroll wrapper pattern).
SAFE_WRAP_CSS = (
    '.qb-dashboard,.qb-dashboard *{overflow-wrap:anywhere;word-break:normal}'
    '.qb-dashboard td,.qb-dashboard th{overflow-wrap:anywhere;hyphens:auto}'
    '.qb-dashboard .text-panel,.qb-dashboard [data-qb-prose],.qb-compose-panels,.qb-compose-module{min-width:0}'
)

DELIVERY_DISCLAIMER_TEXT = '本页由 AI 生成，仅供研究参考，不构成投资建议。'


def _observation_dates(document):
    match = re.search(r'data-qb-observation-dates=["\'](\[[^\]]*\])["\']', str(document or ''))
    if not match:
        return []
    try:
        values = json.loads(match.group(1))
    except (ValueError, TypeError):
        return []
    return [str(item) for item in values if isinstance(item, (str, int)) and str(item).strip()][:3]


def ensure_delivery_footnotes(document):
    """G3 L1 metadata auto-fill: append the standard AI/disclaimer footnote and
    the dataset's observation dates when the candidate lacks them. Returns
    ``(document, filled_items)``; an unchanged document returns no items."""
    import soft_gates as SG
    source = str(document or '')
    if not source.strip():
        return source, []
    filled = []
    parts = []
    if '不构成投资建议' not in source:
        parts.append(f'<p class="qb-delivery-footnote">{DELIVERY_DISCLAIMER_TEXT}</p>')
        filled.append('disclaimer')
    dates = _observation_dates(source)
    if dates and '观察日' not in source and '数据日期' not in source:
        parts.append('<p class="qb-delivery-footnote">数据观察日：' + '、'.join(dates) + '（以页面数据源返回日期为准）。</p>')
        filled.append('observation_dates')
    if not parts:
        return source, []
    note = '<div class="qb-delivery-footnotes" data-qb-delivery-footnote="autofilled">' + ''.join(parts) + '</div>'
    anchor = source.rfind('</main>')
    insert_at = anchor if anchor >= 0 else source.rfind('</body>')
    if insert_at < 0:
        return source, []
    SG.collect('DELIVERY_FOOTNOTE_AUTOFILLED', '已自动补齐交付脚注（免责声明/观察日标注）', items=','.join(filled))
    return source[:insert_at] + note + source[insert_at:], filled


def _wrap_bare_tables(fragment):
    """Wrap bare <table> elements in a horizontal-scroll container to prevent 320px/390px overflow."""
    source = str(fragment or '')
    if '<table' not in source.lower():
        return source
    out = []
    pos = 0
    wrapper_stack = []
    table_depth = 0
    for match in re.finditer(r'<(/?)(table|div)\b([^>]*)>', source, re.I):
        tag = match.group(2).lower()
        is_close = bool(match.group(1))
        attrs = match.group(3) or ''
        if tag == 'div':
            if not is_close:
                cls_match = re.search(r'\bclass\s*=\s*["\']([^"\']*)["\']', attrs, re.I)
                classes = set((cls_match.group(1) if cls_match else '').split())
                wrapper_stack.append(bool(classes & _TABLE_SCROLL_WRAPPERS))
            elif wrapper_stack:
                wrapper_stack.pop()
            continue
        # tag == 'table'
        if not is_close:
            if table_depth == 0 and not any(wrapper_stack):
                out.append(source[pos:match.start()])
                out.append('<div class="qb-table-scroll">')
                pos = match.start()
            table_depth += 1
        else:
            if table_depth > 0:
                table_depth -= 1
                if table_depth == 0 and not any(wrapper_stack):
                    out.append(source[pos:match.end()])
                    out.append('</div>')
                    pos = match.end()
    out.append(source[pos:])
    return ''.join(out)


def _panel_shell(index, panel, *, show_title=True):
    """Keep the Compose body on the same component/width contract as the default builder."""
    kind = str(panel.get('type') or 'table')
    span = panel.get('span')
    if span not in ('full', 'wide', 'auto'):
        span = 'auto' if kind == 'number' else 'full'
    title = html.escape(str(panel.get('title') or ''))
    description = ('<p>' + html.escape(str(panel['description'])) + '</p>') if panel.get('description') and kind not in ('number', 'text') else ''
    heading = '<div class="card-head"><h3>' + title + '</h3>' + description + '</div>' if show_title else description
    return ('<article class="card card-' + html.escape(kind, quote=True) + ' span-' + span
            + ('' if show_title else ' card-unheaded') + '">' + heading
            + '<div id="qb-compose-body-' + str(index) + '"></div></article>')


class _OuterSection(HTMLParser):
    def __init__(self, source):
        super().__init__(); self.classes = []
        self.feed(source)
    def handle_starttag(self, tag, attrs):
        if tag == 'section' and not self.classes:
            self.classes = [x for x in dict(attrs).get('class', '').split() if re.fullmatch(r'[A-Za-z_][\w-]*', x)]


def _scoped_styles(entry, classes, section_id):
    """Only inert presentation declarations for the selected outer layout container."""
    allowed = {'color', 'background', 'background-color', 'border', 'border-color', 'border-radius',
               'padding', 'margin', 'gap', 'font-family', 'font-size', 'font-weight', 'line-height',
               'box-shadow', 'display', 'grid-template-columns', 'max-width', 'width', 'min-width'}
    out = []
    for item in entry.get('style_kit') or []:
        css = str(item.get('css') or '')
        if any(x in css.lower() for x in ('url(', '@import', 'expression', '</', '\\')): continue
        for selector, body in re.findall(r'([^{}]+)\{([^{}]*)\}', css):
            if not any(re.fullmatch(r'\.' + re.escape(c), selector.strip()) for c in classes): continue
            declarations = []
            for declaration in body.split(';'):
                key, sep, value = declaration.partition(':')
                if sep and key.strip().lower() in allowed and '!important' not in value.lower():
                    # Source sections may be hidden by a tab/cover/media rule.
                    # Compose does not inherit that source interaction state;
                    # every selected research module must remain readable.
                    if key.strip().lower() == 'display' and value.strip().lower() == 'none':
                        continue
                    declarations.append(key.strip() + ':' + value.strip())
            if declarations: out.append('#' + section_id + '{' + ';'.join(declarations) + '}')
    return '\n'.join(out)


def _read_binding(plan, routing, sp):
    if plan.get('source_route') == 'unmatched':
        if (routing.get('routing_decision', {}).get('mode') != 'unmatched' or plan.get('source_page_id')
                or any(m.get('borrow_level') != 'original' for m in plan.get('borrow_modules', []))):
            raise EP.PlanError('COMPOSE_BINDING_IDENTITY_CONFLICT', '原创组装必须保留unmatched路由，不能冒用来源布局')
        return {}
    # Fix 1: recovery degradation (fork/inherit → compose_page with no binding).
    # When delivery_recovery forces build_mode='compose_page' for a degraded plan
    # (methodology/researched_static/partial_research with runtime_roles=[]),
    # compose_binding_sha256 is None because no compose binding was prepared.
    # Allow this path: the degraded plan has only text panels and snapshot roles,
    # so no source template binding is needed.
    if not plan.get('compose_binding_sha256') and not plan.get('runtime_roles'):
        return {}
    binding, error = sp._compose_binding_publish_state(routing, plan['target_page_id'])
    if error: raise EP.PlanError(error.get('error'), error.get('message', 'Compose绑定无效'))
    if not binding or binding.get('compose_binding_sha256') != plan.get('compose_binding_sha256'):
        raise EP.PlanError('COMPOSE_BINDING_STALE', '计划与Compose绑定不一致')
    path = Path(binding['compose_binding_file'])
    material = json.loads(path.read_text(encoding='utf-8'))
    if material.get('task_id') != plan['task_id'] or material.get('page_id') != plan['target_page_id']:
        raise EP.PlanError('COMPOSE_BINDING_IDENTITY_CONFLICT', 'Compose绑定身份不一致')
    digest = json.loads(Path(material['research_digest_file']).read_text(encoding='utf-8'))
    sha = EP.digest({k: v for k, v in digest.items() if k != 'digest_sha256'})
    if sha != material.get('research_digest_sha256') or sha != digest.get('digest_sha256'):
        raise EP.PlanError('COMPOSE_DIGEST_STALE', '研究摘要内容已改变，重新确认借鉴计划')
    entry = next((x for x in digest.get('templates', []) if x.get('page_id') == plan['source_page_id']), None)
    if not entry: raise EP.PlanError('COMPOSE_SOURCE_NOT_IN_DIGEST', '来源不在研究摘要内')
    return entry


def _check_roles(plan, params, panels):
    used_grants = {p['grant_id'] for p in panels if p.get('grant_id') and p.get('type') not in ('text','image')}
    used_packages = {params['package_id']} if params.get('package_id') else set()
    expected_grants = {r.get('grant_id') for r in plan['runtime_roles'] if r['kind'] == 'grant'}
    expected_packages = {r.get('package_id') for r in plan['runtime_roles'] if r['kind'] == 'package'}
    if None in expected_grants or None in expected_packages or used_grants != expected_grants or used_packages != expected_packages:
        raise EP.PlanError('PLAN_ROLE_CONFLICT', '页面数据源与目标计划不一致，先修订计划中的运行角色')
    import verified_snapshot as VS
    import soft_gates as SG
    expected_snapshots={str(Path(role['snapshot_receipt_file']).resolve()):role for role in plan.get('snapshot_roles',[])}
    used_snapshots={str(Path(panel['snapshot_receipt_file']).resolve()) for panel in panels if panel.get('snapshot_receipt_file')}
    # Soft gate: panels may consume a subset of the planned snapshot roles.
    # Simplifying panels (e.g. 10 planned roles, fewer rendered) must not
    # deadlock the build; unconsumed roles are pruned with a warning. Consuming
    # a snapshot outside the plan stays a hard error (unregistered data).
    unregistered=sorted(used_snapshots-set(expected_snapshots))
    if unregistered:
        raise EP.PlanError('PLAN_SNAPSHOT_UNREGISTERED','面板引用了计划外的快照收据，不能消费未注册数据',unregistered_snapshots=unregistered)
    pruned=sorted(set(expected_snapshots)-used_snapshots)
    if pruned:
        SG.collect('PLAN_SNAPSHOT_PRUNED','部分计划快照角色未被面板消费，已按子集继续构建；不冒充未展示的数据',pruned_snapshot_files=pruned)
    for path,role in expected_snapshots.items():
        if path not in used_snapshots: continue
        snapshot=VS.load(plan['task_id'],path,role['snapshot_receipt_sha256'])
        if snapshot['resource']=='package':
            required=set(role.get('required_outputs') or [read['output'] for read in snapshot['contract'].get('reads',[])])
            consumed=set()
            for panel in panels:
                if panel.get('snapshot_receipt_file') and str(Path(panel['snapshot_receipt_file']).resolve())==path:
                    consumed.update(panel.get('snapshot_outputs') or [panel.get('snapshot_output')])
            if required-consumed:
                raise EP.PlanError('PLAN_OUTPUTS_NOT_CONSUMED','快照中用户要求的产出未被页面消费',missing_outputs=sorted(required-consumed))
    registrations = {}
    for role in plan['runtime_roles']:
        try:
            receipt = json.loads(Path(role['validation_receipt_file']).read_text(encoding='utf-8'))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise EP.PlanError('COMPOSE_ROLE_EVIDENCE_REQUIRED', '目标运行角色需要验证收据', role_id=role['role_id']) from exc
        if receipt.get('task_id') != plan['task_id'] or receipt.get('success') is not True or receipt.get('status') != 'completed':
            raise EP.PlanError('COMPOSE_ROLE_EVIDENCE_INVALID', '运行角色验证收据身份/状态不一致')
        if not role.get('contract_fingerprint') or receipt.get('contract_fingerprint') != role['contract_fingerprint']:
            raise EP.PlanError('COMPOSE_ROLE_EVIDENCE_INVALID', '运行角色合同fingerprint不一致')
        registration = RC.verify_binding(plan['task_id'], role['kind'], role['grant_id'] if role['kind']=='grant' else role['package_id'], role['contract_fingerprint'])
        if role['kind']=='package':
            required=set(role.get('required_outputs') or [read['output'] for read in registration['contract'].get('reads',[])])
            consumed=set()
            for panel in panels:
                if not panel.get('grant_id') and not panel.get('snapshot_receipt_file'):
                    consumed.update(panel.get('outputs') or [panel.get('output')])
            if required-consumed:
                raise EP.PlanError('PLAN_OUTPUTS_NOT_CONSUMED','运行时必需产出未被页面消费',missing_outputs=sorted(required-consumed))
        registrations[role['role_id']] = registration['record_hash']
    return registrations


def build(params):
    import static_page as SP
    import build_dashboard as BD
    try:
        task = str(params.get('task_id') or '')
        if not params.get('plan_hash'): raise EP.PlanError('PLAN_HASH_REQUIRED', 'Compose构建必须绑定当前plan_hash')
        plan = EP.require(task, page_id=params.get('page_id'), plan_hash=params['plan_hash'])
        if plan['build_mode'] != 'compose_page': raise EP.PlanError('COMPOSE_ROUTING_REQUIRED', '当前计划不是Compose')
        if (plan['target_scope'].get('kind') == 'unspecified' and plan.get('delivery_kind') != 'methodology'
                and not (plan.get('delivery_kind') == 'partial_research' and params.get('live_data_mode') == 'researched_static')):
            # researched_static carries no QBS scope by design: its provenance is
            # the sources manifest, gated by the recovery-origin lock at publish.
            raise EP.PlanError('PLAN_SCOPE_REQUIRED', '先用execution_plan明确资产/研究范围')
        routing, _, error = SP._read_routing_credential(task)
        if error: return error
        if (routing or {}).get('page_id') != plan['target_page_id']:
            raise EP.PlanError('PLAN_PAGE_CONFLICT', '路由和计划目标不一致')
        mutation_error = SP._existing_page_mutation_error(params, action='compose_page')
        if mutation_error: return mutation_error
        entry = _read_binding(plan, routing, SP)
        modules = plan['borrow_modules']
        if not modules: raise EP.PlanError('COMPOSE_MODULES_REQUIRED', 'Compose必须声明实际借鉴模块')
        if any(x['borrow_level'] not in SUPPORTED for x in modules):
            raise EP.PlanError('COMPOSE_MODULE_ADAPTER_REQUIRED', '此组装器仅接受layout/layout+style/original；脚本或公式借鉴需显式运行角色适配，不能偷偷继承全部来源')
        params, binding_issues = CI.normalize_panels(plan, params)
        if binding_issues:
            recovery = CI.prepare(plan, params)
            return {'code': 1, 'error': 'PLAN_ROLE_CONFLICT', 'message': '面板未正确消费计划角色；按issues与修正草稿恢复，不能删除已验证角色',
                    'terminal': False, 'issues': binding_issues, **recovery}
        panels = copy.deepcopy(params.get('panels') or [])
        if not panels or any(not isinstance(p, dict) for p in panels): raise EP.PlanError('COMPOSE_CONTENT_REQUIRED', '填写目标研究panels')
        presentation_info = None
        if params.get('presentation') is not None:
            presentation_info = CP.load(task, params.get('presentation'), panels)
            panel_ids = CP.validate_panel_ids(panels, require_mounts=True)
            for panel, panel_id in zip(panels, panel_ids):
                panel['id'] = panel_id
                panel['target_selector'] = f'[data-qb-panel="{panel_id}"]'
        compose_quality = CQ.evaluate(task, plan, panels, presentation_info, params)
        registrations = _check_roles(plan, params, panels)
        by_module = {m['module']: [] for m in modules}
        for index, panel in enumerate(panels):
            name = panel.get('compose_module') or panel.get('title')
            if name not in by_module: raise EP.PlanError('COMPOSE_PANEL_MODULE_REQUIRED', '每个panel需要匹配计划中的compose_module')
            if panel.get('type') == 'text' and not str(panel.get('text') or '').strip():
                raise EP.PlanError('COMPOSE_CONTENT_REQUIRED', '不能交付空研究占位内容', module=name)
            by_module[name].append((index, panel))
        if any(not group for group in by_module.values()): raise EP.PlanError('COMPOSE_CONTENT_REQUIRED', '每个计划模块都需要目标内容')
        order = plan.get('module_order')
        if order:
            modules = sorted(modules, key=lambda m: order.index(m['module']))
        else:
            # The final shell is grouped by module, not by global panel order.
            modules = sorted(modules, key=lambda m: all(p.get('type') in ('text', 'image') for _, p in by_module[m['module']]))
        shells, styles, provenance = [], [], []
        for module_index, module in enumerate(modules):
            section_id = 'qb-compose-' + str(module_index)
            source_classes, source_html = [], ''
            if module['borrow_level'] != 'original':
                ref = module['borrowed_from']['ref']
                block = next((b for b in entry.get('section_blocks', []) if ref in ('section:' + str(b.get('sec_id')), 'heading:' + str(b.get('title')))), None)
                if not block: raise EP.PlanError('COMPOSE_LAYOUT_REQUIRED', '需要研究摘要中的具体section，不能仅用标题冒充布局借鉴')
                source_html = block['html']
                source_classes = _OuterSection(source_html).classes
                if module['borrow_level'] == 'layout+style': styles.append(_scoped_styles(entry, source_classes, section_id))
            if presentation_info is None:
                if by_module[module['module']] and all(
                        panel.get('hero') for _, panel in by_module[module['module']]
                ):
                    provenance.append({'module': module['module'], 'borrow_level': module['borrow_level'],
                                       'source_section_sha256': hashlib.sha256(source_html.encode()).hexdigest() if source_html else None,
                                       'source_classes': source_classes})
                    continue
                bodies = []
                for index, panel in by_module[module['module']]:
                    target = 'qb-compose-body-' + str(index)
                    if not panel.get('hero'):
                        panel['target_selector'] = '#' + target
                    show_title = len(by_module[module['module']]) > 1 or panel.get('title') != module['module']
                    bodies.append(_panel_shell(index, panel, show_title=show_title))
                # Copy only the selected outer layout classes/presentation, not old content or executable code.
                shells.append('<section id="' + section_id + '" class="qb-compose-module ' + ' '.join(source_classes) + '"><h2>' + html.escape(module['module']) + '</h2><div class="qb-compose-panels">' + ''.join(bodies) + '</div></section>')
            provenance.append({'module': module['module'], 'borrow_level': module['borrow_level'],
                               'source_section_sha256': hashlib.sha256(source_html.encode()).hexdigest() if source_html else None,
                               'source_classes': source_classes})
        artifact = C.task_temp_path(task, 'compose/candidate.html', create_parent=True)
        spec = dict(params, panels=panels, out_file=str(artifact), upload=False, update_page_id=None)
        if presentation_info is not None:
            spec['layout_order'] = 'authored'
            spec['presentation'] = {k: presentation_info[k] for k in ('version', 'mode', 'design', 'file', 'file_sha256')}
        # A verified Compose plan defines its own modules and data roles. A
        # title containing "个股画像" does not opt into the fixed factsheet's
        # unrelated outputs. Explicit single-stock templates still take priority
        # in build_dashboard._is_single_stock_candidate.
        spec.setdefault('template_contract', 'custom')
        for key in ('research_contract', 'research_checks', 'research_status', 'delivery_kind'):
            spec[key] = plan.get(key, {'research_status': 'unknown', 'delivery_kind': 'result'}.get(key))
        spec.pop('emit', None)
        # Input/routing errors above never reach this point, so they never
        # consume the shared build/repair budget.
        exhausted = DR.compose_build_gate(params, plan)
        if exhausted: return exhausted
        built = BD._build_authorized(spec)
        if built.get('code') != 0: return built
        built['compose_quality'] = compose_quality
        if presentation_info is not None:
            built['presentation'] = {'mode': 'bespoke', 'file': presentation_info['file'], 'file_sha256': presentation_info['file_sha256']}
        document = artifact.read_text(encoding='utf-8')
        if '<div id="grid"></div>' not in document:
            raise EP.PlanError('COMPOSE_RENDERER_CONTRACT_CHANGED', '标准renderer的grid接口发生变化')
        if presentation_info is None:
            document = document.replace('<div id="grid"></div>', '<div id="grid">' + ''.join(shells) + '</div>', 1)
        else:
            # Standard panels own their mounted bodies; the authored file owns only
            # inert narrative/layout around those pre-validated containers.
            safe_body = _wrap_bare_tables(presentation_info['body_html'])
            document = document.replace('<div id="grid"></div>', '<div id="grid">' + safe_body + '</div>', 1)
            document = document.replace('data-qb-page-design="research-v1"', 'data-qb-page-design="compose-bespoke-v1"', 1)
            if compose_quality.get('interactivityRequired'):
                document = document.replace('<main class="qb-dashboard"', '<main class="qb-dashboard" data-qb-interactivity-required="true"', 1)
        css = COMPOSE_LAYOUT_CSS + SAFE_WRAP_CSS
        if presentation_info is not None:
            css += '\n' + presentation_info['css']
        document = document.replace('</head>', '<style>' + css + '\n' + '\n'.join(styles) + '</style></head>', 1)
        import soft_gates as SG
        SG.collect('SAFE_WRAP_CSS_INJECTED', '已注入安全折行兜底 CSS（仅折行与列宽收缩，不加横向滚动条）')
        document, footnotes_filled = ensure_delivery_footnotes(document)
        import page_baseline
        chosen_style = PS.selected_style(params)
        try:
            preset = (PS.latest(chosen_style) if chosen_style else
                      page_baseline.observed_preset({**params, 'page_id': plan['target_page_id']}))
            if preset:
                document = PS.apply(document, preset[0], revision=preset[1])
        except (PS.StyleError, PB.BlockError) as exc:
            raise EP.PlanError('PAGE_STYLE_CANDIDATE_INVALID', str(exc)) from exc
        document, title_check = PTC.prepare(document, params)
        artifact.write_text(document, encoding='utf-8')
        built['size'] = artifact.stat().st_size
        content_hash = hashlib.sha256(artifact.read_bytes()).hexdigest()
        receipt = {'version': 'qbv_compose_build_v1', 'task_id': task, 'page_id': plan['target_page_id'],
                   'page_title': title_check,
                   'source_page_id': plan['source_page_id'], 'plan_hash': plan['plan_hash'],
                   'html_file': str(artifact), 'html_sha256': content_hash,
                   'runtime_roles': plan['runtime_roles'], 'registration_bindings': registrations, 'borrow_provenance': provenance,
                   'data_mode': built.get('data_mode', built['mode']), 'snapshot_bindings': built.get('snapshot_bindings', {}), 'verification': 'candidate_only',
                   'compose_quality': compose_quality,
                   **({} if presentation_info is None else {'presentation': {'version': presentation_info['version'], 'design': presentation_info['design'],
                                                                              'file': presentation_info['file'], 'file_sha256': presentation_info['file_sha256'],
                                                                              **({'origin': params['presentation_origin']} if params.get('presentation_origin') else {})}})}
        receipt_path = C.task_temp_path(task, RECEIPT_FILE, create_parent=True)
        EP.atomic_json(receipt_path, receipt)
        research = [{k: v for k, v in panel.items() if k not in ('signature', 'target_selector')} for panel in panels]
        EP.atomic_json(C.task_temp_path(task, 'compose/research.json', create_parent=True),
                       {'plan_hash': plan['plan_hash'], 'panels': research, 'compose_quality': compose_quality,
                        **({} if presentation_info is None else {'presentation': {'file': presentation_info['file'], 'file_sha256': presentation_info['file_sha256'], 'design': presentation_info['design']}})})
        manifest = json.loads(Path(built['manifest']).read_text(encoding='utf-8'))
        manifest.update(html_sha256=content_hash, execution_plan_hash=plan['plan_hash'], compose_provenance=provenance)
        EP.atomic_json(built['manifest'], manifest)
        publish = {k: params[k] for k in ('task_id', 'title', 'description', 'page_context', 'agent_reply_template',
                   'live_data_mode', 'route_receipt_file', 'validation_receipt_files', 'grant_validation_receipt_files',
                   'market_data_required', 'agent_intent', 'asset', 'turn_id', 'handoff_validation_receipt_files',
                   'sources_manifest_file','expected_current_version_id') if k in params}
        publish.update(page_id=plan['target_page_id'], html_file=str(artifact), plan_hash=plan['plan_hash'], require_live_data=plan.get('require_live_data',False))
        if chosen_style:
            publish['page_style'] = chosen_style
        if params.get('page_style_override') == 'custom':
            publish['page_style_override'] = 'custom'
        baseline=page_baseline.expected(publish)
        if baseline: publish['expected_current_version_id']=baseline
        publish['compose_quality'] = compose_quality
        for key in ('research_contract','research_checks','research_status','delivery_kind'):
            if key in plan: publish[key] = plan[key]
        publish['title'] = title_check['title']
        if plan.get('delivery_kind') == 'methodology':
            publish['market_data_required'] = False
            publish.pop('asset', None)
        if receipt['data_mode'] in ('snapshot','mixed'):
            publish['live_data_mode']='verified_snapshot' if receipt['data_mode']=='snapshot' else 'mixed'
        publish, evidence_error = CI.evidence(plan, publish)
        if evidence_error:
            return {**built, **evidence_error, 'out_file': str(artifact), 'page_id': plan['target_page_id'], 'terminal': False,
                    'publication_ready': False, 'compose_receipt_file': str(receipt_path), **CI.prepare(plan, params)}
        publish_path = C.task_temp_path(task, 'compose/publish-params.json', create_parent=True)
        EP.atomic_json(publish_path, publish)
        # Count only builds that produced a publishable candidate; missing
        # evidence/parameters above are input errors with a corrected draft.
        DR.record_compose_build(params, plan)
        return {**built, 'out_file': str(artifact), 'page_id': plan['target_page_id'], 'terminal': False,
                'compose_receipt_file': str(receipt_path), 'plan_hash': plan['plan_hash'], 'compose_quality': compose_quality,
                **({} if presentation_info is None else {'presentation': {'mode': 'bespoke', 'file': presentation_info['file'], 'file_sha256': presentation_info['file_sha256']}}),
                'message': '完整Compose候选页已生成；尚未完成浏览器验收和发布',
                'next_action': {'command': 'publish_verified', 'params_file': str(publish_path)}}
    except EP.PlanError as exc: return exc.as_dict()
    except PTC.TitleError as exc: return exc.as_dict()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {'code': 1, 'error': 'COMPOSE_ARTIFACT_INVALID', 'message': str(exc)}


def validate_candidate(params):
    plan = EP.require(params['task_id'], page_id=params.get('page_id'), plan_hash=params.get('plan_hash'))
    if not params.get('plan_hash'): raise EP.PlanError('PLAN_HASH_REQUIRED', '发布需要候选页绑定的plan_hash')
    try: receipt = json.loads(C.task_temp_path(plan['task_id'], RECEIPT_FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc: raise EP.PlanError('COMPOSE_BUILD_REQUIRED', '先运行compose_page生成完整候选页') from exc
    if receipt.get('plan_hash') != plan['plan_hash'] or receipt.get('page_id') != plan['target_page_id']:
        raise EP.PlanError('COMPOSE_BUILD_STALE', '候选页属于旧计划或其他目标')
    if receipt.get('runtime_roles') != plan['runtime_roles']: raise EP.PlanError('PLAN_ROLE_CONFLICT', '候选角色与计划不同')
    for role in plan['runtime_roles']:
        registration = RC.verify_binding(plan['task_id'], role['kind'], role.get('grant_id') or role.get('package_id'), role['contract_fingerprint'])
        if receipt.get('registration_bindings', {}).get(role['role_id']) != registration['record_hash']:
            raise EP.PlanError('COMPOSE_CREDENTIAL_STALE', '凭据注册/轮换版本变化，重新构建候选页')
    import verified_snapshot as VS
    import soft_gates as SG
    expected_snapshots={str(Path(role['snapshot_receipt_file']).resolve()):role['snapshot_receipt_sha256'] for role in plan.get('snapshot_roles',[])}
    receipt_bindings=receipt.get('snapshot_bindings',{})
    unregistered=sorted(set(receipt_bindings)-set(expected_snapshots))
    if unregistered:
        raise EP.PlanError('PLAN_SNAPSHOT_UNREGISTERED','候选收据引用了计划外快照，不能发布',unregistered_snapshots=unregistered)
    pruned=sorted(set(expected_snapshots)-set(receipt_bindings))
    if pruned:
        SG.collect('PLAN_SNAPSHOT_PRUNED','候选未绑定全部计划快照角色，按子集继续发布',pruned_snapshot_files=pruned)
    for file,sha in receipt_bindings.items():VS.load(plan['task_id'],file,sha)
    path = Path(str(params.get('html_file') or ''))
    if not path.is_file() or path.resolve() != Path(receipt['html_file']).resolve():
        raise EP.PlanError('COMPOSE_BUILD_STALE', '只能发布当前已绑定的候选文件')
    if hashlib.sha256(path.read_bytes()).hexdigest() != receipt['html_sha256']:
        raise EP.PlanError('COMPOSE_BUILD_STALE', '候选HTML变化，重新构建并验收')
    import page_title_contract as PTC
    try:
        _, check = PTC.prepare(path.read_text(encoding='utf-8'), params)
    except PTC.TitleError as exc:
        raise EP.PlanError(exc.error, str(exc)) from exc
    if receipt.get('page_title', {}).get('title') not in (None, check['title']):
        raise EP.PlanError('COMPOSE_BUILD_STALE', '候选标题变化，重新构建并验收')
    return receipt
