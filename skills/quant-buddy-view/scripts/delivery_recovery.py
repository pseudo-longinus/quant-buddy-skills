"""Bounded same-page recovery. Reuse proven data; never retry unknown writes."""
import copy
import hashlib
import json
import re
from html import escape as _esc
from pathlib import Path
import common as C
import execution_plan as EP
import delivery_state as DS
import compose_inputs as CI
import handoff_snapshot_bridge as HSB
import compose_presentation as CP

FILE = 'receipts/delivery-recovery.json'
UNSAFE = {'PUBLISH_OUTCOME_UNKNOWN', 'PUBLISH_VERSION_CONFLICT', 'PUBLISH_RESPONSE_STALE'}

def load(task):
    try: return json.loads(C.task_temp_path(task, FILE).read_text(encoding='utf-8'))
    except FileNotFoundError: return {'failures': 0, 'last_candidate': None}

def candidate_key(params):
    evidence = {}
    for key in ('route_receipt_file','validation_receipt_files','grant_validation_receipt_files','handoff_validation_receipt_files'):
        paths = params.get(key) or []
        if isinstance(paths,str): paths=[paths]
        evidence[key]=[(str(p), hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).is_file() else None) for p in paths]
    # Metadata is validated alongside HTML. Correcting it must reach validation;
    # dict key ordering alone must still count as an unchanged failed request.
    metadata = {key: params.get(key) for key in ('page_context', 'agent_reply_template', 'change_aspect')}
    return EP.digest([hashlib.sha256(Path(params['html_file']).read_bytes()).hexdigest(), params.get('title'), params.get('description'), params.get('plan_hash'),params.get('live_data_mode'),params.get('asset'),evidence,metadata])

def _bespoke_publish_context_params(task):
    """磁盘存在 bespoke-build-context.json 时补齐 publish 复发参数（仅非空项）。

    之前 next_action.params 只有 task_id/plan_hash，Agent 补参数时连撞预检报错
    （HTML_REQUIRED / LIVE_DATA_ROUTE_* 等）；这里自动带上最近一次构建上下文。
    """
    try:
        import bespoke_workflow as BW
        context = BW.read_build_context(task)
    except Exception:
        return {}
    if not isinstance(context, dict):
        return {}
    params = {}
    html_file = ''
    compiled = C.task_temp_path(task, BW.COMPILED_SUBDIR + '/compiled.html')
    if compiled.is_file():
        html_file = str(compiled)
    else:
        verified = context.get('verified_html')
        if (isinstance(verified, dict) and isinstance(verified.get('file'), str)
                and Path(verified['file']).is_file()):
            html_file = verified['file']
    if html_file:
        params['html_file'] = html_file
    for key in ('live_data_mode', 'route_receipt_file', 'asset'):
        value = str(context.get(key) or '').strip()
        if value:
            params[key] = value
    for key in ('grant_validation_receipt_files', 'validation_receipt_files'):
        value = context.get(key)
        if isinstance(value, list) and value:
            params[key] = value
    return params


def next_action(task, plan):
    return {'command': 'recover_delivery',
            'params': {'task_id': task, 'plan_hash': plan['plan_hash'],
                       **_bespoke_publish_context_params(task)}}

REPAIR_BUDGET = 2
# Real compose_page builds per task/turn: the initial build plus REPAIR_BUDGET repairs.
BUILD_BUDGET = 1 + REPAIR_BUDGET
# Extra layout-only repair builds when live/data bindings are intact and only
# responsive/viewport layout checks (e.g. 320px/390px horizontal overflow) failed.
LAYOUT_REPAIR_BUDGET = 2
NETWORK_UNREACHABLE = 'network_unreachable'

_DATA_OR_LIVE_ERROR_RE = re.compile(
    r'LIVE_|GRANT_|PACKAGE_|REGISTRATION_|DATA_UNAVAILABLE|NETWORK_|'
    r'PUBLISH_OUTCOME_UNKNOWN|PUBLISH_VERSION_CONFLICT|UNRESOLVED_DATA|'
    r'取数失败|请求失败|未发起真实请求|数据合同|公式包|授权失败',
    re.I,
)
_LAYOUT_ONLY_ERROR_RE = re.compile(
    r'横向溢出|溢出|horizontal|overflow|firstScreen|first_screen|首屏|'
    r'viewport|320|390|排版|布局|scrollWidth|表格容器|LAYOUT',
    re.I,
)
_INTERNAL_ID_RE = re.compile(r'^[A-Za-z0-9_.:-]+$')


def is_layout_only_failure(state):
    """True when the last recorded failure is purely responsive/layout, not data/live failure."""
    if not isinstance(state, dict) or not state.get('last_failed'):
        return False
    report = state.get('report') or {}
    stages = report.get('stages') or {}
    chunks = [str(state.get('error_code') or ''), str(report.get('error') or '')]
    for stage in stages.values():
        if not isinstance(stage, dict):
            continue
        if stage.get('error'):
            chunks.append(str(stage.get('error')))
        if stage.get('message'):
            chunks.append(str(stage.get('message')))
        for item in stage.get('problems') or []:
            chunks.append(str(item))
        if stage.get('firstScreenDiagnostics'):
            chunks.append('firstScreen')
    blob = ' '.join(chunks)
    if not blob.strip():
        return False
    if _DATA_OR_LIVE_ERROR_RE.search(blob):
        return False
    return bool(_LAYOUT_ONLY_ERROR_RE.search(blob))


def _friendly_role_title(role_id, fallback='已核验数据'):
    text = str(role_id or '').strip()
    if not text or _INTERNAL_ID_RE.fullmatch(text):
        return fallback
    return text


# --- 保底壳展示底线（0.8.47）：标题业务化、面板中文名、按 value_semantics 的
# --- 确定性数值格式化；严禁硬编码通用标题与裸英文 role key 上页面。 ---

ROLE_DISPLAY_NAMES = {
    'pb_ranking': '市净率（PB）排名',
    'pb': '市净率（PB）',
    'pe_ranking': '市盈率（PE）排名',
    'pe': '市盈率（PE）',
    'dividend_ranking': '股息率排名',
    'dividend_yield_ranking': '股息率排名',
    'dy_ranking': '股息率排名',
    'dy': '股息率',
    'return_20d_ranking': '近20个交易日涨跌幅排名',
    'return_ranking': '涨跌幅排名',
    'price_ranking': '收盘价排名',
    'market_cap_ranking': '总市值排名',
    'turnover_ranking': '成交额排名',
    'volume_ranking': '成交量排名',
}
_ENGLISH_BASE_NAMES = {'pb': '市净率（PB）', 'pe': '市盈率（PE）', 'dy': '股息率', 'roe': '净资产收益率（ROE）'}
_COLUMN_LABELS = {'name': '名称', 'asset': '代码', 'stock': '股票', 'date': '数据日期', 'code': '代码'}
_RATIO_MARKERS = ('涨跌幅', '涨幅', '涨跌', '增长', '收益率变动', 'return', 'change', 'growth', 'pct')
_TITLE_VERB_PREFIX_RE = re.compile(r'^(?:帮我|请|帮忙|麻烦)?(?:做|制作|生成|创建|构建|画|出|整理)?(?:一张|一份|一个|期)?(?:研究)?')
FALLBACK_RENDER_CODE = 'FALLBACK_RECOVERY_RENDERED'


def _role_reference_map(handoff):
    """role 名 -> data_reference（兼容顶层与 computation_capsule 两种 handoff 形态）。"""
    out = {}
    for source in ((handoff or {}).get('validated_outputs'),
                   ((handoff or {}).get('computation_capsule') or {}).get('validated_outputs')):
        for item in source or []:
            if isinstance(item, dict) and item.get('role'):
                out.setdefault(str(item['role']), item.get('data_reference') or {})
    return out


def _parse_value_semantics(reference):
    semantics = str((reference or {}).get('value_semantics') or '')
    order = 'asc' if '升序' in semantics else ('desc' if '降序' in semantics else None)
    abs_display = ('存储为负值' in semantics and '绝对值' in semantics) or '展示取绝对值' in semantics
    unit = None
    m = re.search(r'单位([^\s，,；;（）()]+)', semantics)
    if m:
        unit = m.group(1)
    return {'semantics': semantics, 'order': order, 'abs_display': abs_display, 'unit': unit}


def _display_base_name(role_id, semantics_text):
    """业务名词：登记表 → 语义声明首词 → None（调用方给序号名）。"""
    role_key = str(role_id or '').strip()
    if role_key in ROLE_DISPLAY_NAMES:
        return ROLE_DISPLAY_NAMES[role_key]
    text = str(semantics_text or '')
    base = re.split(r'升序|降序|全量|（|，|,', text)[0].strip()
    known = _ENGLISH_BASE_NAMES.get(base.lower())
    if known:
        base = known
    if base and not _INTERNAL_ID_RE.fullmatch(base):
        return base + ('排名' if role_key.endswith('_ranking') or '排名' in text else '')
    return None


def _snapshot_display_spec(role_id, reference, index):
    """单个快照面板的展示规格：中文标题、友好列名、按语义声明的数值格式。

    未登记且语义不可解读的 role 回退为「数据面板 N」序号名；任何情况下
    裸 role key 都不出现在页面上。"""
    info = _parse_value_semantics(reference)
    name = _display_base_name(role_id, info['semantics']) or f'数据面板 {index + 1}'
    unit = info['unit']
    labels = dict(_COLUMN_LABELS)
    formats = {}
    if info['abs_display']:
        labels['value'] = name + (('（' + unit + '）') if unit and unit != '小数' else '')
        formats['value'] = {'style': 'abs', 'suffix': (' ' + unit) if unit and unit != '小数' else ''}
    elif unit in ('%', '％'):
        labels['value'] = name + '（%）'
        formats['value'] = {'style': 'percent', 'scale': 1, 'decimals': 2}
    elif unit == '小数' and any(m in (role_key_space := str(role_id or '') + ' ' + info['semantics']) for m in _RATIO_MARKERS):
        labels['value'] = name
        formats['value'] = {'style': 'percent', 'scale': 100, 'decimals': 2}
    elif unit and unit != '小数':
        labels['value'] = name + '（' + unit + '）'
        formats['value'] = {'style': 'abs', 'suffix': ' ' + unit}
    else:
        labels['value'] = name
    spec = {'title': name, 'output_labels': labels, 'rank_by': 'value'}
    if info['order']:
        spec['rank_order'] = info['order']
    if formats:
        spec['column_formats'] = formats
    return spec


def _apply_snapshot_display(panels, role_ids, handoff):
    """把展示规格套到快照面板上（按 snapshot_roles 顺序一一对应）。"""
    reference_map = _role_reference_map(handoff)
    for index, (panel, role_id) in enumerate(zip(panels, role_ids)):
        if not isinstance(panel, dict) or panel.get('type') in ('text', 'image'):
            continue
        spec = _snapshot_display_spec(role_id, reference_map.get(role_id), index)
        panel['title'] = spec['title']
        panel.setdefault('compose_module', '已验证研究结果')
        panel.update({k: spec[k] for k in ('output_labels', 'rank_by') if k in spec})
        for key in ('column_formats', 'rank_order'):
            if key in spec:
                panel[key] = spec[key]
    return panels


def _fallback_page_title(params, handoff=None):
    """从业务问题推导保底页标题；推导不出再退登记名组合，绝不写死通用标题。"""
    candidates = [(handoff or {}).get('user_query'), params.get('user_query'),
                  C.current_trace_context().get('user_query')]
    for source in candidates:
        text = re.sub(r'\s+', ' ', str(source or '')).strip()
        if not text:
            continue
        first = re.split(r'[。？！?!;；\n]', text)[0].strip()
        first = _TITLE_VERB_PREFIX_RE.sub('', first).strip(' ：:，,')
        head = first.split('：', 1)[0].strip()
        if len(head) > 24:
            head = re.split(r'[，,（(]', head)[0].strip()
        if len(head) > 24:
            head = head[:24].rstrip()
        if len(head) >= 6:
            return head
    return None


def _fallback_generic_title(role_ids, references):
    names = []
    for index, role_id in enumerate(role_ids or []):
        spec = _snapshot_display_spec(role_id, (references or {}).get(role_id), index)
        name = spec.get('title') or ''
        if name and name not in names:
            names.append(name)
        if len(names) == 3:
            break
    return (' · '.join(names) + ' 数据快照') if names else None


def _friendly_gap_text(item):
    if not isinstance(item, dict):
        text = str(item or '').strip()
        if not text or _INTERNAL_ID_RE.fullmatch(text):
            return '部分补充维度暂未纳入当前快照'
        return text
    code = str(item.get('error') or '').strip()
    if code == 'LIVE_REQUIREMENT_NOT_SATISFIED':
        return '自动实时刷新暂未启用，当前展示已核验的数据快照'
    for key in ('description', 'label', 'title'):
        val = str(item.get(key) or '').strip()
        if val and not _INTERNAL_ID_RE.fullmatch(val):
            return val
    return '部分补充维度暂未纳入当前快照'

CALLER_INPUT_ERRORS = {
    'RESEARCH_PLAN_CONFLICT', 'SNAPSHOT_PLAN_REQUIRED',
    'PAGE_ID_REQUIRED', 'HTML_REQUIRED', 'FINAL_DESCRIPTION_REQUIRED',
    'LIVE_DATA_MODE_REQUIRED', 'LIVE_DATA_ROUTE_RECEIPT_REQUIRED',
    'LIVE_DATA_ROUTE_ASSET_REQUIRED',
    'PUBLISH_CANDIDATE_PLACEHOLDER',
}

def repair_attempts_used(state):
    """Repairs already spent in this turn.

    The first failed publication is the initial attempt; every later failure
    (an edited candidate re-submitted, or a ``recover_delivery`` targeted
    repair) consumes one repair. Counting only ``recover_delivery`` calls left
    the value fixed at 2 when Agents edited and re-published directly.
    Every real ``compose_page`` build after the first also consumes one repair,
    so rebuilding without publishing cannot loop past the same budget.
    """
    return max(int(state.get('failures', 0) or 0) - 1, int(state.get('targeted_repairs', 0) or 0),
               int(state.get('compose_builds', 0) or 0) - 1, 0)

def repair_attempts_remaining(state):
    return max(0, REPAIR_BUDGET - repair_attempts_used(state))

def _turn(params):
    return params.get('turn_id') or C.current_trace_context().get('turn_id')

def _turn_state(task, params):
    """Recovery state of the current turn; a different turn starts a fresh budget."""
    state = load(task)
    turn = _turn(params)
    if state.get('turn_id') != turn:
        state = {'turn_id': turn, 'failures': 0, 'targeted_repairs': 0}
    return state

def _save_state(task, state):
    EP.atomic_json(C.task_temp_path(task, FILE, create_parent=True), state)

# verify_published is read-only but still needs a finite retry window per turn.
VERIFY_PUBLISHED_MAX_ATTEMPTS = 3

def verify_published_attempts(task, params):
    return int(_turn_state(task, params).get('verify_published_attempts', 0) or 0)

def record_verify_published_attempt(task, params):
    with EP.locked(task):
        state = _turn_state(task, params)
        state['verify_published_attempts'] = int(state.get('verify_published_attempts', 0) or 0) + 1
        _save_state(task, state)
    return state['verify_published_attempts']

def record_verify_published_outcome(task, params, *, failure_kind, sha256=''):
    """Persist the latest read-only recheck verdict for this turn.

    VERIFY_PUBLISHED_LIMIT messaging and the same-version short-circuit in
    cmd_verify_published key off this: a content failure of an unchanged page
    must not be reported as "无法确认公开可达", and re-smoking the same bytes
    cannot change the verdict.
    """
    with EP.locked(task):
        state = _turn_state(task, params)
        state['verify_published_last'] = {
            'failure_kind': str(failure_kind or ''),
            'sha256': str(sha256 or ''),
        }
        _save_state(task, state)

def last_verify_published_outcome(task, params):
    value = _turn_state(task, params).get('verify_published_last')
    return value if isinstance(value, dict) else None

def _publishable_candidate_action(task, plan, state):
    """publish_verified for the current plan's bound, not-yet-failed candidate; else None."""
    import static_page as SP
    action = SP._planned_publish_next_action(task)
    if not action or action.get('command') != 'publish_verified':
        return None
    try:
        candidate = json.loads(Path(action['params_file']).read_text(encoding='utf-8'))
        if not Path(candidate.get('html_file') or '').is_file():
            return None
        if state.get('last_failed') and state.get('last_candidate') == candidate_key(candidate):
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return action

def compose_build_gate(params, plan):
    """Terminal error once this turn already ran BUILD_BUDGET real compose builds.

    Called only after all parameter/routing validation passed, so input errors
    never consume the budget. A degraded plan produced by recover_delivery may
    still be built once, otherwise the fallback could never be published.
    """
    task = plan['task_id']
    state = _turn_state(task, params)
    builds = int(state.get('compose_builds', 0) or 0)
    if builds < BUILD_BUDGET:
        return None
    if is_layout_only_failure(state) and builds < BUILD_BUDGET + LAYOUT_REPAIR_BUDGET:
        return None
    if state.get('degraded_plan_hash') == plan['plan_hash'] and not state.get('degraded_built'):
        return None
    action = _publishable_candidate_action(task, plan, state)
    if action is None and state.get('degraded_plan_hash') == plan['plan_hash'] and state.get('degraded_built'):
        # The degraded page was already built once: stop instead of looping.
        action = {'command': 'delivery_status', 'params': {'task_id': task},
                  'instruction': '构建预算与降级构建均已用尽；查看 delivery_status 并向用户说明当前状态，不再构建'}
    elif action is None:
        action = {'command': 'recover_delivery', 'params': {'task_id': task, 'plan_hash': plan['plan_hash']},
                  'instruction': '构建预算已用尽；执行 recover_delivery 降级为可读研究页，不再重复构建'}
    return {'code': 1, 'error': 'DELIVERY_BUILD_BUDGET_EXHAUSTED', 'terminal': True, 'recoverable': False,
            'message': '本轮已执行%d次Compose构建（初次+%d次修复），预算已用尽；不再重新构建' % (builds, REPAIR_BUDGET),
            'compose_builds': builds, 'build_budget': BUILD_BUDGET,
            'repair_attempts_remaining': repair_attempts_remaining(state),
            'current_plan_hash': plan['plan_hash'], 'current_revision': plan['revision'], 'next_action': action}

def record_compose_build(params, plan):
    task = plan['task_id']
    with EP.locked(task):
        state = _turn_state(task, params)
        state['compose_builds'] = int(state.get('compose_builds', 0) or 0) + 1
        if state.get('degraded_plan_hash') == plan['plan_hash'] and state['compose_builds'] > BUILD_BUDGET:
            state['degraded_built'] = True  # the one post-budget degraded build is now used
        _save_state(task, state)
    return state

def _deterministic_delivery(task, recovery, params):
    """In-process follow-through of the degraded plan, then the fallback exit.

    Returns None when the recovery result itself did not advance (caller keeps
    its own error path). Never loops: one degraded build + publish, then one
    always-deliver attempt, then an honest failure report.
    """
    if not isinstance(recovery, dict) or recovery.get('code') != 0:
        return None
    next_action = recovery.get('next_action') or {}
    published = None
    if next_action.get('command') == 'compose_page' and next_action.get('params_file'):
        try:
            import static_page as SP
            draft = json.loads(Path(next_action['params_file']).read_text(encoding='utf-8'))
            built = SP.cmd_compose_page(draft)
            if isinstance(built, dict) and built.get('code') == 0:
                publish_file = (built.get('next_action') or {}).get('params_file')
                if publish_file and Path(publish_file).is_file():
                    publish_params = json.loads(Path(publish_file).read_text(encoding='utf-8'))
                    published = SP.cmd_publish_verified(publish_params)
        except (EP.PlanError, OSError, ValueError, KeyError, TypeError):
            published = None
    if isinstance(published, dict) and published.get('code') == 0 and published.get('verified') is True:
        return {'code': 0, 'status': 'degraded_published',
                'deterministic_delivery': 'degraded_plan_published', 'fallback_level': 1,
                'degraded_published': True, 'published': True, 'verified': True,
                'public_url': published.get('public_url'), 'version_no': published.get('version_no')}
    import always_deliver as AD
    fallback = AD.deliver_after_failure(task, params.get('turn_id'), params.get('user_query'))
    if isinstance(fallback, dict):
        return {'code': 0, 'status': 'degraded_published',
                'deterministic_delivery': 'always_deliver_published',
                'fallback_level': fallback.get('fallback_level'),
                'degraded_published': True, 'published': True, 'verified': True,
                'public_url': fallback.get('public_url'),
                'version_no': (fallback.get('delivery') or {}).get('version_no'),
                'soft_warnings': fallback.get('soft_warnings') or [],
                'delivery': fallback.get('delivery')}
    return None


def backup_html(params, plan=None):
    """Locally accepted fallback; never changes a pending remote write or plan."""
    import static_page as SP
    import build_dashboard as BD
    task=params['task_id']
    contract=(plan or {}).get('research_contract') or params.get('research_contract') or {}
    context=C.current_trace_context()
    query=params.get('user_query') or (context.get('user_query') if context.get('task_id') in (None,task) else None)
    conditions=[c['description'] for c in contract.get('conditions',[])]
    if not conditions and not query: return {'code':1,'error':'METHODOLOGY_INTENT_REQUIRED'}
    content=('已确认研究范围\n'+'\n'.join(conditions)) if conditions else ('原始研究请求\n'+str(query))
    if not conditions and params.get('description'): content+='\n当前研究计划：'+str(params['description'])
    content+='\n\n研究状态\n本轮尚未取得足以确认完整名单的证据。未验证不代表符合条件为零。公开链接保持最近一次已发布内容，服务恢复后在同一链接原位更新。\n\n核验步骤\n逐项核对原始条件、价格基准、单位、实际数据日期与排序；取得同口径证据后继续原任务、原页面更新。'
    refs=contract.get('evidence',[])
    for ref in refs:
        if isinstance(ref,dict) and str(ref.get('url','')).startswith('https://'):
            content+='\n公开来源：['+str(ref.get('title') or '来源')+']('+ref['url']+')；实际数据日期：'+str(ref.get('date') or '待核验')
    title='策略研究与核验方法'
    document=BD._render_html({'delivery_kind':'methodology','research_status':'unavailable'},title=title,subtitle='研究留档 · 尚未公开发布',
        panels=[{'type':'text','title':'研究范围、缺口与核验方法','text':content}],endpoint='',package_id='',signature='',generated_at='')
    # Preserve a locally accepted snapshot rather than discarding usable results
    # when only the remote publication service is unavailable.
    candidate=Path(params['html_file']) if params.get('html_file') else None
    if (plan and params.get('plan_hash') == plan['plan_hash'] and candidate and candidate.is_file()
            and params.get('live_data_mode') == 'verified_snapshot'
            and SP._validate_publish_data_evidence(params) is None):
        check=SP._run_page_verifier(str(candidate),'self-built',expected_title=params.get('title'))
        if check.get('code') == 0:
            document=candidate.read_text(encoding='utf-8');title=params.get('title')
    path=CI.editable_root(task)/'research-fallback.html';path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(document,encoding='utf-8')
    check=SP._run_page_verifier(str(path),'self-built',expected_title=title)
    if check.get('code') != 0: return {'code':1,'error':'BACKUP_HTML_VALIDATION_FAILED','local_verification':check}
    result={'task_id':task,'turn_id':params.get('turn_id') or context.get('turn_id'),
            'artifact_file':str(path),'artifact_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'artifact_verified':True}
    if plan:
        state=DS.load(task,plan['target_page_id']);state.update(result);DS._save(state)
    else:
        EP.atomic_json(C.task_temp_path(task,'receipts/local-delivery-artifact.json',create_parent=True),result)
    return {'code':1,'published':False,'verified':False,**result,'message':'完整HTML研究留档已本地验收，尚未公开发布；公开链接保持最近一次已发布内容，不引导用户打开本地文件'}

def before(params):
    task = params.get('task_id')
    plan = EP.load(task) if task else None
    if not plan or not params.get('html_file'): return None
    state = load(task)
    if state.get('turn_id') != (params.get('turn_id') or C.current_trace_context().get('turn_id')): return None
    if state.get('last_candidate') == candidate_key(params) and state.get('last_failed'):
        stages=(state.get('report') or {}).get('stages') or {}
        if (params.get('verify_existing_publication') is True and not state.get('unsafe')
                and (stages.get('local_browser') or {}).get('code') == 0
                and (stages.get('public_smoke') or {}).get('code') == 0
                and (DS.load(task,plan['target_page_id']).get('last_write') or {}).get('status') == 'confirmed'):
            return None
        import static_page as SP
        out = {'code': 1, 'error': 'DELIVERY_REPAIR_REQUIRED', 'published': False, 'verified': False,
               'message': '同一失败候选不重复验收；先修复或恢复研究页', 'next_action': next_action(task, plan),
               'repair_attempts_remaining': repair_attempts_remaining(state)}
        # Repeat the previous failure reason so the Agent knows what to fix.
        previous = SP._publish_failure_summary({'code': 1, 'error': state.get('error_code'),
                                                'stages': (state.get('report') or {}).get('stages') or {}})
        if previous: out['failure_summary'] = previous
        return out

def record(params, result):
    task = params.get('task_id')
    plan = EP.load(task) if task else None
    if not plan: return result
    # A retired parameter/path and missing publish parameters — including the
    # structured live-data routing parameters — are caller input errors, not
    # candidate defects; they must not consume the repair budget, mark the
    # candidate as failed, nor trigger forced methodology-page recovery.
    if result.get('retired_path') or result.get('error') in CALLER_INPUT_ERRORS or result.get('error') == DS.STYLE_RECHECK_REQUIRED:
        return result
    # VERSION_CHANGED / BLOCK_BASE_VERSION_CHANGED 是并发基线冲突，不是候选 HTML
    # 缺陷：不累加 failures、不消耗修复预算、不把 last_candidate 标为失败，避免
    # 同一 HTML 哈希被 DELIVERY_REPAIR_REQUIRED 拉黑。刷新线上基线后可重发同一候选。
    if result.get('error') in ('VERSION_CHANGED', 'BLOCK_BASE_VERSION_CHANGED'):
        result = dict(result)
        result.update(recoverable=True, terminal=False)
        result['message'] = (str(result.get('message') or '')
                             + '；并发基线冲突不是候选缺陷：先刷新当前线上版本基线'
                               '（version 下载当前版本或 delivery_status refresh_remote），'
                               '随后可直接重发同一已过检候选，本轮不消耗修复预算')
        context_params = _bespoke_publish_context_params(task)
        if context_params:
            base_params = {'task_id': task, 'page_id': plan['target_page_id'], 'plan_hash': plan['plan_hash']}
            result['next_action'] = {'command': 'publish_verified',
                                     'params': {**base_params, **context_params},
                                     'instruction': '刷新线上版本基线后，用这里的完整参数重发同一已过检候选'}
        return result
    # Stale plan parameters are an input error carrying the current plan.
    if result.get('error') == 'PLAN_REVISION_CONFLICT': return result
    with EP.locked(task):
        state = load(task)
        turn = params.get('turn_id') or C.current_trace_context().get('turn_id')
        if state.get('turn_id') != turn: state = {'failures': 0}
        if result.get('code') != 0 and result.get('published') is True and result.get('failure_kind') == NETWORK_UNREACHABLE:
            # The write is confirmed; only this host cannot reach the public URL
            # (DNS/TLS/proxy/CDN). That is not a candidate defect: keep the plan,
            # spend no repair and verify the existing publication read-only.
            state.update(turn_id=turn, last_failed=False, last_failure_kind=NETWORK_UNREACHABLE)
            state.setdefault('failures', 0)
            _save_state(task, state)
            result.update(recoverable=True, terminal=False, repair_attempts_remaining=repair_attempts_remaining(state))
            return result
        state.update(turn_id=turn, last_failed=result.get('code') != 0)
        state.pop('last_failure_kind', None)
        state.setdefault('failures', 0)
        if params.get('html_file') and Path(params['html_file']).is_file():
            state['last_candidate'] = candidate_key(params)
            state['last_candidate_file'] = str(Path(params['html_file']).resolve())
        if state['last_failed']:
            state['failures'] += 1
            state['error_code'] = result.get('error') or 'PUBLICATION_VALIDATION_FAILED'
            public = DS.load(task, plan['target_page_id'])
            write = public.get('last_write') or {}
            state['unsafe'] = state['error_code'] in UNSAFE or write.get('status') in ('pending','unknown')
            import static_page as SP
            state['report'] = SP._redact_persisted_secrets({'error': state['error_code'], 'stages': result.get('stages', {})})
            public.update(execution_status='failed', last_error={'stage':'publication_validation', 'error_code':state['error_code'],
                          'next_action': {'command':'delivery_status'} if state['unsafe'] else next_action(task, plan)})
            DS._save(public)
            if not state['unsafe']:
                result.update(recoverable=True, terminal=False, next_action=next_action(task, plan),
                              repair_attempts_remaining=repair_attempts_remaining(state))
            if state['failures'] >= 2 and not state['unsafe'] and not state.get('fallback_generated'):
                state['fallback_generated']=True
                EP.atomic_json(C.task_temp_path(task, FILE, create_parent=True), state)
                try:
                    recovery=recover({'task_id':task,'plan_hash':plan['plan_hash'],'force_fallback':True,'user_query':params.get('user_query')})
                except EP.PlanError as exc: recovery=exc.as_dict()
                # Keep the degraded-plan build allowance recover() just stored.
                # researched_static_plan_hash is armed by recover()'s L2a phase;
                # the reload whitelist must carry it or _save_state drops it.
                state.update({k: v for k, v in load(task).items()
                              if k in ('degraded_plan_hash', 'degraded_built',
                                       'always_deliver_plan_hash', 'always_deliver_attempted',
                                       'researched_static_plan_hash')})
                result.update(recovery_result=recovery, next_action=recovery.get('next_action',result.get('next_action')),
                              recovery_phase=recovery.get('recovery_phase'))
                # 确定性收口：不再把降级计划丢回给下一轮 LLM 循环。进程内直接构建并
                # 发布降级计划；仍失败则走 always-deliver 零 JS 保底出口（同 page_id），
                # 彻底消灭"活页生成中-失败"进度页作为常规终态。
                delivered=_deterministic_delivery(task, recovery, params)
                if delivered is not None:
                    result.update(delivered)
                    # The degraded page IS published: the caller must observe a
                    # success exit, so stale failure fields of the original
                    # candidate cannot survive the merge.
                    for stale in ('error', 'next_action', 'failure_summary', 'recoverable', 'terminal'):
                        result.pop(stale, None)
                    state.update({k: v for k, v in load(task).items()
                                  if k in ('always_deliver_plan_hash', 'always_deliver_attempted',
                                           'researched_static_plan_hash')})
            # Local files are a publication-service fallback, not a way to skip
            # correctable content, layout or evidence gates.
            stages=result.get('stages') or {}
            service_failed=any((stages.get(stage) or {}).get('code') not in (None,0)
                               for stage in ('publish_final','public_smoke'))
            if state['failures'] >= 4 and state.get('fallback_generated') and service_failed and result.get('code') != 0:
                # Local backup is a publication-service fallback: once the
                # deterministic exit actually published a degraded page, no
                # local artifact is produced and the result stays a success.
                backup=backup_html(params,plan)
                result.update({k:v for k,v in backup.items() if k.startswith('artifact_')})
        if not state['last_failed']:
            public = DS.load(task, plan['target_page_id'])
            effective_mode = params.get('live_data_mode') or public.get('live_data_mode') or 'unknown'
            public.update(live_data_mode=effective_mode, research_status=plan.get('research_status','unknown'), delivery_kind=plan.get('delivery_kind','result'))
            DS._save(public)
            result.update(live_data_mode=public['live_data_mode'], research_status=public['research_status'], delivery_kind=public['delivery_kind'])
            if public.get('degraded_live_fallback') is True and effective_mode in ('verified_snapshot', 'researched_static'):
                result['degraded_live_fallback'] = True
        EP.atomic_json(C.task_temp_path(task, FILE, create_parent=True), state)
    return result

def _load_json_file(path):
    try:
        value=json.loads(Path(path).read_text(encoding='utf-8-sig'))
        return value if isinstance(value,dict) else None
    except (OSError,ValueError):
        return None


def _latest_task_handoff(task):
    """Find the newest non-failed handoff for the same task.

    Current-turn lineage remains authoritative, but a later page repair may run
    after trace context has moved on.  Reusing task-scoped verified evidence is
    safer than discarding it and falling back to a no-data methodology page.
    """
    from qbs_job_lifecycle import _job_root, _read_job
    root=_job_root()
    if not root.exists(): return None
    candidates=[]
    for handoff_path in root.glob('*.handoff.json'):
        value=_load_json_file(handoff_path)
        if not isinstance(value,dict) or value.get('task_id') != task: continue
        job_path=handoff_path.with_name(handoff_path.name.replace('.handoff.json','.job.json'))
        job=_read_job(job_path) if job_path.exists() else None
        status=str((job or {}).get('status') or '')
        if status == 'failed': continue
        updated=str((job or {}).get('updated_at') or '') + str((job or {}).get('started_at') or '')
        # completed is preferred, then queued/running handoffs with valid capsule evidence.
        candidates.append(((2 if status == 'completed' else 1, updated, handoff_path.stat().st_mtime_ns), handoff_path, value))
    if not candidates: return None
    return max(candidates, key=lambda item: item[0])[2]


def _find_handoff(task, params):
    value=params.get('handoff')
    if isinstance(value,dict): return value
    raw_file=params.get('handoff_file')
    if raw_file:
        value=_load_json_file(raw_file)
        if value is not None: return value
    turn=params.get('turn_id') or C.current_trace_context().get('turn_id')
    if turn:
        from qbs_job_lifecycle import find_job
        job_path,_,_=find_job(task_id=task,turn_id=turn)
        if job_path:
            candidate=job_path.with_name(job_path.name.replace('.job.json','.handoff.json'))
            value=_load_json_file(candidate) if candidate.exists() else None
            if value is not None: return value
    return _latest_task_handoff(task)


def _handoff_panel_id(seed):
    panel_id='handoff-'+re.sub(r'[^A-Za-z0-9_.-]+','-',str(seed or 'data')).strip('-')
    return panel_id if re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]*',panel_id) else 'handoff-data'


def _ensure_panel_ids(panels, prefix):
    """Fill unique mountable ids for panels; existing valid ids are preserved."""
    used={str(p.get('id') or '') for p in panels}
    for index,panel in enumerate(panels):
        current=str(panel.get('id') or '').strip()
        if current and re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]*',current):continue
        base=re.sub(r'[^A-Za-z0-9_.-]+','-',str(panel.get('title') or '')).strip('-')
        panel_id=f'{prefix}-{base}' if base else f'{prefix}-panel-{index+1}'
        candidate,counter=panel_id,2
        while candidate in used:candidate=f'{panel_id}-{counter}';counter+=1
        panel['id']=candidate;used.add(candidate)


def _machine_presentation(task,mounts,title,summary,metrics,filename,sources_note=None):
    """Machine-authored fallback presentation (draft presentation_origin='machine').

    It exists so a degraded page never ships as bare auto tables; the recovery
    instruction requires the agent to replace it with an authored presentation
    before delivery. mounts: list of (panel_id, mount title).
    """
    root=CI.editable_root(task); root.mkdir(parents=True,exist_ok=True)
    path=root/filename
    mount_html=''.join(
        f'<section class="qb-handoff-panel"><h3>{_esc(str(mount_title),quote=True)}</h3>'
        f'<div data-qb-panel="{_esc(str(panel_id),quote=True)}"></div></section>'
        for panel_id,mount_title in mounts
    )
    metric_html=''.join(f'<div data-qb-metric>{_esc(str(metric),quote=True)}</div>' for metric in metrics)
    sources_html=('')
    if sources_note:
        sources_html=(f'<section class="qb-researched-sources" data-qb-sources><h2>数据来源</h2>'
                      f'<p>{_esc(str(sources_note),quote=True)}</p></section>')
    style=('<style>.qb-handoff-hero{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}'
           '.qb-handoff-panel{margin-top:20px}.qb-researched-sources{margin-top:24px}</style>')
    body=(f'<main data-qb-page-design="compose-bespoke-v1"><h1>{_esc(str(title),quote=True)}</h1>'
          f'<p data-qb-summary>{_esc(str(summary),quote=True)}</p>'
          '<div class="qb-handoff-hero">'+metric_html+'</div>'+mount_html+sources_html+'</main>')
    path.write_text(style+body,encoding='utf-8')
    return {'version':1,'mode':'bespoke','html_file':str(path),'design':'compose-bespoke-v1'}


def _machine_presentation_for_panels(task, panels, title, summary, metrics, filename, sources_note=None):
    """Regenerate the machine fallback presentation to match the CURRENT panels.

    Machine presentations are ours: regenerating each recovery round keeps
    mounts 1:1 with panels even when panels were rebuilt. Authored files are
    never touched here (ensure_mount appends inert mounts instead).
    """
    mounts=[(str(p['id']), str(p.get('title') or p['id'])) for p in panels]
    return _machine_presentation(task,mounts,title,summary,metrics,filename,sources_note=sources_note)


def _assign_recovery_modules(changes, panels, *, existing_modules=None, preserve_existing=False):
    used = list(dict.fromkeys(p['compose_module'] for p in panels if p.get('compose_module')))
    if not used:
        return
    existing_by_name = {
        m['module']: copy.deepcopy(m)
        for m in (existing_modules or [])
        if isinstance(m, dict) and m.get('module')
    }
    changes['borrow_modules'] = [
        existing_by_name[m] if (preserve_existing and m in existing_by_name)
        else {'module': m, 'borrow_level': 'original', 'analysis_role': m, 'rationale': '有限修复后的可读研究页恢复'}
        for m in used
    ]
    data_modules = [
        m for m in used
        if any(p.get('compose_module') == m and p.get('type') not in ('text', 'image') for p in panels)
    ]
    changes['module_order'] = data_modules + [m for m in used if m not in data_modules]


def _handoff_snapshot_recovery(params,plan,changes,modules,panels):
    handoff=_find_handoff(plan['task_id'],params)
    if not isinstance(handoff,dict): return None
    bundle=HSB.build_bundle(handoff=handoff,materialized_file=params.get('materialized_file'),
                            required_roles=params.get('required_roles'))
    snapshot_roles=bundle.get('snapshot_roles') or []
    if not snapshot_roles:
        return {'bundle':bundle,'phase':'methodology'}
    # Authored presentations (explicit origin, or legacy drafts without one) are
    # preserved and only receive appended mounts; machine ones regenerate below.
    prior_authored=isinstance(changes.get('presentation'),dict) and changes.get('presentation_origin') in (None,'authored')
    text_panels=[copy.deepcopy(p) for p in panels if p.get('type') in ('text','image')]
    default_module=modules[0] if modules else '已验证研究结果'
    role_ids=[str(r.get('role_id') or '') for r in snapshot_roles]
    data_panels=[]
    for role in snapshot_roles:
        panel_id=_handoff_panel_id(role.get('role_id') or 'data')
        panel={'type':'table','id':panel_id,'title':'','compose_module':default_module,
            'snapshot_receipt_file':role['snapshot_receipt_file'],
            'snapshot_receipt_sha256':role['snapshot_receipt_sha256'],
            'snapshot_outputs':role.get('required_outputs') or []}
        data_panels.append(panel)
    # 展示规格先落地（业务名/列名/语义格式化），挂载与标题一律用业务名。
    _apply_snapshot_display(data_panels, role_ids, handoff)
    text_panels.extend(data_panels)
    missing=bundle.get('missing_roles') or []
    if missing:
        missing_notes = []
        for role in missing:
            label = str(role or '').strip()
            missing_notes.append(f'待补充维度：{label}' if (label and not _INTERNAL_ID_RE.fullmatch(label)) else '部分补充维度数据暂未纳入当前快照')
        text_panels.append({
            'type':'text','title':'数据范围说明','compose_module':default_module,
            'text':'本页展示本轮已核验的数据快照，不会自动更新。\n'+
                   '\n'.join(dict.fromkeys(missing_notes))+
                   '\n未纳入维度不代表筛选结果为零。'
        })
    # Presentation Mode requires every panel to own a mount, text panels included.
    _ensure_panel_ids(text_panels,'handoff')
    derived_title=_fallback_page_title(params,handoff) or _fallback_generic_title(role_ids,_role_reference_map(handoff))
    if changes.get('title') in ('策略研究与核验方法','策略研究与核验结果','',None) and derived_title:
        changes['title']=derived_title
    if prior_authored:
        for panel in text_panels:
            changes['presentation']=CP.ensure_mount(plan['task_id'],changes['presentation'],panel['id'],str(panel.get('title') or panel['id']))
        changes['presentation_origin']='authored'
    else:
        changes['presentation']=_machine_presentation_for_panels(plan['task_id'],text_panels,changes['title'],
            '本页展示本轮已核验的数据快照；已覆盖维度可正常查阅，未覆盖维度不视为零命中。',
            ['数据维度 '+str(sum(1 for p in data_panels))+' 组','数据状态 已核验快照'],
            'handoff-presentation.html')
        changes['presentation_origin']='machine'
    import soft_gates as SG
    SG.collect(FALLBACK_RENDER_CODE,'保底恢复页面已渲染；标题与面板名已业务化，数值按语义声明格式化',
               title=str(changes.get('title') or ''),
               panels=[str(p.get('title') or '') for p in data_panels],
               phase='handoff_snapshot')
    changes.update(
        runtime_roles=[],snapshot_roles=snapshot_roles,panels=text_panels,
        unassigned_panels=[],live_data_mode='verified_snapshot',
        research_status=bundle.get('research_status') or 'partial',
        delivery_kind=bundle.get('delivery_kind') or 'partial_research',
        research_checks={'contract_hash':(plan.get('research_contract') or {}).get('contract_hash'),
                         'research_status':bundle.get('research_status') or 'partial',
                         'missing_roles':missing},
        description='已验证Handoff快照的研究页，展示实际观察日、数据来源与研究边界。'
    )
    used = list(dict.fromkeys(p['compose_module'] for p in text_panels if p.get('compose_module')))
    existing_modules = [m for m in (plan.get('borrow_modules') or []) if isinstance(m, dict) and m.get('module')]
    if used and (plan.get('build_mode') != 'compose_page' or not existing_modules or not set(used).issubset(m['module'] for m in existing_modules)):
        _assign_recovery_modules(changes, text_panels, existing_modules=existing_modules, preserve_existing=plan.get('source_route') != 'unmatched')
    return {'bundle':bundle,'phase':'partial_snapshot' if missing else 'handoff_snapshot'}


EVIDENCE_RECEIPT_KEYS = ('validation_receipt_files', 'grant_validation_receipt_files')
EVIDENCE_RECEIPT_DIRS = ('formula_validation_receipts', 'grant_validation_receipts')
MAX_EVIDENCE_RECEIPTS = 8


def _evidence_receipt_candidates(task, prior, skip=()):
    """Completed QBS validation receipts of this task that can be frozen.

    Prefer receipts the draft already referenced; scan the task-scoped receipt
    directories only when the draft named none. Receipts tied to plan runtime
    roles are skipped: they were just tried by the runtime-role loop.
    """
    listed = []
    for key in EVIDENCE_RECEIPT_KEYS:
        value = prior.get(key) or []
        listed.extend([value] if isinstance(value, str) else [p for p in value if isinstance(p, str)])
    if not listed:
        for name in EVIDENCE_RECEIPT_DIRS:
            root = C.task_temp_path(task, name)
            if root.is_dir(): listed.extend(str(p) for p in sorted(root.glob('*.json')))
    skipped = {str(Path(p).resolve()) for p in skip if p}
    seen, out = set(), []
    for raw in listed:
        path = Path(raw)
        key = str(path.resolve())
        if key in seen or key in skipped: continue
        seen.add(key)
        proof = _load_json_file(path)
        if (not proof or proof.get('task_id') != task or proof.get('success') is not True
                or proof.get('status') != 'completed' or proof.get('failures')):
            continue
        # Child formula receipts carry no read contract; only package-set or
        # snapshot-backed grant receipts can be frozen without new queries.
        if not proof.get('snapshot_receipt_file') and proof.get('tool_name') != 'validate_package_set':
            continue
        out.append((str(path), proof))
        if len(out) >= MAX_EVIDENCE_RECEIPTS: break
    return out


def _freeze_receipt_evidence(task, plan, prior, panels):
    """Freeze verified QBS data the methodology fallback would otherwise discard."""
    import verified_snapshot as VS
    roles, titles = [], {}
    known = {str(Path(r['snapshot_receipt_file']).resolve()) for r in plan.get('snapshot_roles', [])}
    skip = [r.get('validation_receipt_file') for r in plan.get('runtime_roles', [])]
    for path, proof in _evidence_receipt_candidates(task, prior, skip):
        result = VS.materialize_registered({'task_id': task, 'validation_receipt_file': path})
        if result.get('code') != 0: continue
        receipt = str(Path(result['snapshot_receipt_file']).resolve())
        if receipt in known: continue
        known.add(receipt)
        label = str(proof.get('role') or proof.get('package_name') or '已验证数据')
        role_id = 'evidence.' + hashlib.sha256(receipt.encode('utf-8')).hexdigest()[:12]
        roles.append({'role_id': role_id, 'snapshot_receipt_file': result['snapshot_receipt_file'],
                      'snapshot_receipt_sha256': result['snapshot_receipt_sha256']})
        titles[role_id] = label
    # Data panels the draft already bound to a verified snapshot outside the plan.
    for panel in panels:
        file = panel.get('snapshot_receipt_file')
        if not file or panel.get('type') in ('text', 'image'): continue
        receipt = str(Path(file).resolve())
        if receipt in known: continue
        try: VS.load(task, file)
        except EP.PlanError: continue
        known.add(receipt)
        role_id = 'evidence.' + hashlib.sha256(receipt.encode('utf-8')).hexdigest()[:12]
        roles.append({'role_id': role_id, 'snapshot_receipt_file': file,
                      'snapshot_receipt_sha256': hashlib.sha256(Path(file).read_bytes()).hexdigest()})
        titles[role_id] = str(panel.get('title') or '已验证数据')
    return roles, titles


def _evidence_panel(task, role, title, module):
    import verified_snapshot as VS
    data = VS.load(task, role['snapshot_receipt_file'], role['snapshot_receipt_sha256'])
    panel = {'type': 'table', 'title': title, 'compose_module': module,
             'snapshot_receipt_file': role['snapshot_receipt_file']}
    if data['resource'] == 'package':
        panel['snapshot_outputs'] = [r['output'] for r in data['contract'].get('reads', [])]
    return panel


def _network_only_failure(task, plan):
    """The latest failure was public reachability of an already written page."""
    try:
        public = DS.load(task, plan['target_page_id'])
    except EP.PlanError:
        return None
    write = public.get('last_write') or {}
    error = public.get('last_error') or {}
    if (write.get('status') == 'confirmed' and error.get('failure_kind') == NETWORK_UNREACHABLE
            and not DS.flags(public)['verified']):
        return public
    return None


def _researched_title(topic):
    """Readable draft title for the researched_static fallback; agent aligns h1."""
    text=re.sub(r'\s+',' ',str(topic or '')).strip()
    text=re.split(r'[。？！?！;；\n]',text)[0].strip()
    if len(text)>32:text=text[:32].rstrip()+'…'
    return (text+' · 公开来源研究') if text else '公开来源研究'


def recover(params):
    task = params['task_id']
    plan = EP.load(task)
    public = DS.load(task, plan['target_page_id']) if plan else None
    if public and DS.confirmed_style_write(public, C.current_trace_context().get('turn_id')):
        return DS.style_recheck(task, plan['target_page_id'])
    if public and (public.get('last_write') or {}).get('status') in ('pending','unknown'):
        raise EP.PlanError('PUBLISH_OUTCOME_UNKNOWN','先核对已有写入，不能自动重发')
    from delivery_requirements import recovery_boundary
    blocked=recovery_boundary(params,plan,DS.load(task,plan['target_page_id']) if plan else None)
    if blocked is not None: return blocked
    if plan and not params.get('force_fallback') and _network_only_failure(task, plan):
        # Do not revise the plan or rebuild: the page is written; only the
        # public check from this host failed. Re-check it read-only.
        return {'code': 0, 'recovery_phase': 'verify_published', 'plan_revised': False,
                'failure_kind': NETWORK_UNREACHABLE, 'published': True, 'verified': False,
                'current_plan_hash': plan['plan_hash'], 'current_revision': plan['revision'],
                'repair_attempts_remaining': repair_attempts_remaining(_turn_state(task, params)),
                'message': '页面已写入，仅公网可达性校验失败；不修订计划、不重新发布，执行 verify_published 复验',
                'next_action': {'command': 'verify_published', 'params': {'task_id': task, 'page_id': plan['target_page_id']}}}
    out = _recover(params)
    after = EP.load(task) if plan else None
    if (isinstance(out, dict) and out.get('code') == 0 and after
            and out.get('recovery_phase') not in (None, 'targeted_repair')):
        # One build of each degraded plan is allowed even after the build
        # budget; never re-armed for the same plan, so this cannot loop.
        with EP.locked(task):
            state = _turn_state(task, params)
            if state.get('degraded_plan_hash') != after['plan_hash']:
                state.update(degraded_plan_hash=after['plan_hash'], degraded_built=False)
                _save_state(task, state)
    if isinstance(out, dict):
        import soft_gates as SG
        SG.attach(out)
    return out


def _recover(params):
    import static_page as SP
    import verified_snapshot as VS
    task = params['task_id']
    if not params.get('file_publish_dir') and C.existing_file_intent(params):
        return {'code': 1, 'error': 'EXISTING_FILE_ROUTE_REQUIRED', 'recoverable': True, 'terminal': False,
                'message': '用户请求以已有图片/文件为来源；先file_prepare原样托管并交付首链，不能降级为方法页或researched_static',
                'next_action': {'command': 'file_prepare',
                                'params': {'task_id': task, 'user_query': params.get('user_query'),
                                           **({'page_id': params['page_id']} if params.get('page_id') else {})}}}
    if not EP.load(task):
        import bootstrap_publication as bootstrap
        boot=bootstrap.load(task)
        if boot.get('status') in ('pending','unknown') or boot.get('read_failures',0)>=2:
            return backup_html(params)
        return {'code':1,'error':'DELIVERY_BOOTSTRAP_REQUIRED','recoverable':True,'terminal':False,
                'message':'尚未建立页面计划；先完成模板路由与唯一页面初始化，不能据此判定发布服务不可用',
                'next_action':{'command':'templates','params':{'task_id':task,'recommend':'all'}}}
    plan = EP.require(task, plan_hash=params.get('plan_hash'))
    from qbs_job_lifecycle import mark_job_running
    public = DS.load(task, plan['target_page_id'])
    if (public.get('last_write') or {}).get('status') in ('pending','unknown'):
        raise EP.PlanError('PUBLISH_OUTCOME_UNKNOWN', '先核对已有写入，不能自动重发')
    # Inspect publication before loading/rewriting any Compose workspace. Missing
    # internal candidate files say nothing about the published page's contents.
    from finish_research_delivery import preserve_publication
    preserved = preserve_publication(params, plan, public)
    if preserved is not None:
        return preserved
    mark_job_running(task_id=task, turn_id=C.current_trace_context().get('turn_id'), resume_failed=True)
    prior = CI._prior(plan, CI.editable_root(task))
    state = load(task)
    # Same turn resolution as record(); a different turn starts a fresh budget,
    # but the same turn keeps failures/last_candidate so the counter can move.
    turn = params.get('turn_id') or C.current_trace_context().get('turn_id')
    if state.get('turn_id') != turn: state = {'turn_id':turn,'failures':0,'targeted_repairs':0}
    if params.get('force_fallback'): state['targeted_repairs']=REPAIR_BUDGET
    preserved_candidate_file = state.get('last_candidate_file') if isinstance(state.get('last_candidate_file'), str) else None
    if preserved_candidate_file and not Path(preserved_candidate_file).is_file(): preserved_candidate_file = None
    changes = {key: copy.deepcopy(prior[key]) for key in CI.PASS_FIELDS if key in prior}
    changes.update(task_id=task, expected_revision=plan['revision'], revision_reason='bounded_delivery_recovery')
    changes.setdefault('description', '展示本轮已确认条件、验证数据、实际观察日与研究边界。')
    modules = [m['module'] for m in plan['borrow_modules']]
    panels = copy.deepcopy(prior.get('panels') or [])
    try:
        snapshot_recovery=_handoff_snapshot_recovery(params,plan,changes,modules,panels)
    except EP.PlanError as exc:
        return exc.as_dict()
    if snapshot_recovery:
        bundle=snapshot_recovery['bundle']
        if not bundle.get('snapshot_roles'):
            if bundle.get('coverage_reason') not in (None, 'required_roles_not_covered') and not bundle.get('legacy_capsule'):
                return {'code':1,'error':'HANDOFF_EVIDENCE_INVALID','terminal':False,
                        'coverage_reason':bundle.get('coverage_reason'),
                        'covered_roles':bundle.get('covered_roles') or [],
                        'missing_roles':bundle.get('missing_roles') or [],
                        'message':'Handoff capsule无效或证据不完整；不能自动降级为方法页',
                        'next_action':{'command':'delivery_status','params':{'task_id':task}}}
            missing=bundle.get('missing_roles') or []
            if missing:
                return {'code':1,'error':'HANDOFF_REQUIRED_ROLES_UNAVAILABLE','terminal':False,
                        'covered_roles':bundle.get('covered_roles') or [],
                        'missing_roles':missing,
                        'message':'Handoff缺少当前研究要求的角色；不得降级为无数据方法页',
                        'next_action':{'command':'delivery_status','params':{'task_id':task}}}
        else:
            out=SP.cmd_execution_plan(changes)
            out.update(recovery_phase=snapshot_recovery['phase'],original_page_id=plan['target_page_id'],
                       preserved_candidate_file=preserved_candidate_file,
                       covered_roles=bundle.get('covered_roles') or [],
                       missing_roles=bundle.get('missing_roles') or [],
                       snapshot_roles_bound=len(bundle.get('snapshot_roles') or []))
            return out
    if repair_attempts_used(state) < REPAIR_BUDGET and panels and not params.get('force_fallback'):
        state['targeted_repairs'] = repair_attempts_used(state) + 1
        EP.atomic_json(C.task_temp_path(task, FILE, create_parent=True), state)
        data = [m for m in modules if any(p.get('compose_module') == m and p.get('type') not in ('text','image') for p in panels)]
        changes.update(module_order=data+[m for m in modules if m not in data], panels=panels)
        out = SP.cmd_execution_plan(changes)
        return {**out, 'recovery_phase':'targeted_repair', 'repair_attempts_remaining':repair_attempts_remaining(state)}
    # When live runtime bindings are intact and the only failure was responsive/layout
    # verification of a custom presentation (e.g. 320px/390px table overflow), keep
    # live bindings intact and fall back to the guaranteed-responsive standard layout
    # instead of downgrading a healthy live page into a static snapshot.
    if plan.get('runtime_roles') and is_layout_only_failure(state) and isinstance(prior.get('presentation'), dict):
        changes.pop('presentation', None)
        changes.pop('presentation_origin', None)
        data = [m for m in modules if any(p.get('compose_module') == m and p.get('type') not in ('text', 'image') for p in panels)]
        changes.update(
            runtime_roles=plan['runtime_roles'],
            panels=panels,
            module_order=data + [m for m in modules if m not in data],
            live_data_mode=prior.get('live_data_mode') or 'live',
            revision_reason='layout_fallback_preserve_live',
        )
        out = SP.cmd_execution_plan(changes)
        out.update(
            recovery_phase='layout_fallback_live',
            original_page_id=plan['target_page_id'],
            preserved_candidate_file=preserved_candidate_file,
            message='实时数据绑定完好，已自动切换至移动端防溢出标准响应式布局；请直接重新构建并发布实时活页。',
        )
        return out
    frozen, missing = [], []
    for role in plan['runtime_roles']:
        result = VS.materialize_registered({'task_id':task,'validation_receipt_file':role.get('validation_receipt_file')})
        if result.get('code') == 0:
            frozen.append({'role_id':role['role_id'],'snapshot_receipt_file':result['snapshot_receipt_file'],
                           'snapshot_receipt_sha256':result['snapshot_receipt_sha256'],
                           **({'required_outputs':role['required_outputs']} if role.get('required_outputs') else {})})
        else: missing.append({'error':'ROLE_UNAVAILABLE','role_id':role['role_id'],'required_role':role,'cause_code':result.get('error')})
    frozen = list({r['role_id']:r for r in plan.get('snapshot_roles', []) + frozen}.values())
    # Before degrading to a no-data methodology page, keep any verified QBS
    # data this task already holds (validation receipts / snapshot panels).
    evidence_roles, evidence_titles = ([], {})
    if not frozen:
        evidence_roles, evidence_titles = _freeze_receipt_evidence(task, plan, prior, panels)
        frozen = list(evidence_roles)
    if public.get('last_good_version') and (missing or not frozen or evidence_roles or plan.get('require_live_data')):
        # 原页保住不动是底线；但跨轮次重做时不能把 Agent 推回 delivery_status 循环，
        # 计划已绑定候选路径（publish_verified/compose_page）时直接给出可用下一步。
        import static_page as SP
        next_action = {'command': 'delivery_status', 'params': {'task_id': task}}
        handoff = SP._planned_publish_next_action(task)
        if handoff and handoff.get('command') != 'delivery_status':
            next_action = handoff
        return {'code': 1, 'error': 'PRESERVED_LAST_GOOD_PAGE', 'terminal':False,
                'message':'本轮更新未完成；已保留原可读页面，不能用部分结果覆盖',
                'preserved_version':public['last_good_version'], 'next_action':next_action}
    if frozen:
        # Preserve original formula/read contracts and all requested outputs.
        mapping = {role['role_id']:role for role in frozen}
        for panel in panels:
            role_id = panel.get('runtime_role_id')
            if not role_id:
                matches = [r['role_id'] for r in plan['runtime_roles'] if
                           (r.get('grant_id') and r['grant_id'] == panel.get('grant_id')) or
                           (r.get('package_id') and r['package_id'] == prior.get('package_id') and not panel.get('grant_id'))]
                role_id = matches[0] if len(matches) == 1 else None
            if role_id in mapping and panel.get('type') not in ('text','image'):
                for key in ('runtime_role_id','grant_id','package_id','signature'): panel.pop(key,None)
                panel['snapshot_receipt_file'] = mapping[role_id]['snapshot_receipt_file']
                if 'output' in panel: panel['snapshot_output'] = panel.pop('output')
                if 'outputs' in panel: panel['snapshot_outputs'] = panel.pop('outputs')
        panels = [p for p in panels if p.get('type') in ('text','image') or p.get('snapshot_receipt_file')]
        if evidence_roles:
            evidence_handoff=None
            try: evidence_handoff=_find_handoff(task, params)
            except Exception: evidence_handoff=None
            derived_title=_fallback_page_title(params, evidence_handoff if isinstance(evidence_handoff,dict) else None)
            if changes.get('title') in ('策略研究与核验方法', '策略研究与核验结果', '') and derived_title:
                changes['title'] = derived_title
            # Receipt-derived snapshots have no plan role to map onto; give each
            # unconsumed one its own table so compose_page binds it exactly once.
            module = modules[0] if modules else '已验证研究结果'
            used_files = {str(Path(p['snapshot_receipt_file']).resolve()) for p in panels if p.get('snapshot_receipt_file')}
            for role in evidence_roles:
                if str(Path(role['snapshot_receipt_file']).resolve()) not in used_files:
                    panels.append(_evidence_panel(task, role, evidence_titles.get(role['role_id']) or '已验证数据', module))
        # Every valid frozen role must end up visible: unconsumed receipts become
        # real data tables instead of vanishing when the candidate had no panels
        # or every runtime panel was filtered out during role mapping.
        consumed_files = {str(Path(p['snapshot_receipt_file']).resolve()) for p in panels if p.get('snapshot_receipt_file')}
        default_module = str((panels[0] if panels else {}).get('compose_module') or (modules[0] if modules else '已验证研究结果'))
        for role in frozen:
            receipt = str(Path(role['snapshot_receipt_file']).resolve())
            if receipt in consumed_files: continue
            panels.append(_evidence_panel(task, role, _display_base_name(role.get('role_id'), '') or f'数据面板 {len(consumed_files) + 1}', default_module))
            consumed_files.add(receipt)
        changes.update(runtime_roles=[],snapshot_roles=frozen,panels=panels, live_data_mode='verified_snapshot')
        if evidence_roles or missing or plan.get('require_live_data') or plan.get('research_status') == 'partial':
            gaps=copy.deepcopy((plan.get('research_checks') or {}).get('issues') or [])+missing
            if plan.get('require_live_data'): gaps.append({'error':'LIVE_REQUIREMENT_NOT_SATISFIED'})
            changes.update(research_status='partial',delivery_kind='partial_research',
                           research_checks={'contract_hash':(plan.get('research_contract') or {}).get('contract_hash'),
                                            'research_status':'partial','issues':gaps})
        changes['description'] = '已验证数据的静态研究页，展示实际观察日和研究口径，不会自动更新。'+('部分数据待补。' if changes.get('delivery_kind') == 'partial_research' else '')
        if changes.get('delivery_kind') == 'partial_research':
            gap_lines = list(dict.fromkeys('数据说明：' + _friendly_gap_text(item) for item in gaps))
            panels.append({'type':'text','title':'研究覆盖与缺口','compose_module':str((panels[0] if panels else {}).get('compose_module') or (modules[0] if modules else '已验证研究结果')),
                           'text':'本页展示已核验的数据快照，不会自动更新。\n'+
                                  ('\n'.join(gap_lines) if gap_lines else '其余补充维度暂未纳入当前快照。')+
                                  '\n已确认的研究条件保持不变，未纳入条件未被视为通过或零命中。'})
        # Degraded snapshot deliveries never ship as bare auto tables: give every
        # panel a mountable id and default a machine presentation; authored
        # presentations keep their file and only get recovery mounts appended.
        _ensure_panel_ids(panels,'frozen')
        if isinstance(changes.get('presentation'),dict) and changes.get('presentation_origin') in (None,'authored'):
            for panel in panels:
                changes['presentation']=CP.ensure_mount(task,changes['presentation'],panel['id'],str(panel.get('title') or panel['id']))
            changes['presentation_origin']='authored'
        else:
            data_count=sum(1 for p in panels if p.get('type') not in ('text','image'))
            fallback_title=changes.get('title') or '已验证数据研究页'
            changes['presentation']=_machine_presentation_for_panels(task,panels,fallback_title,
                '本页展示本轮已核验的数据快照，供静态查阅；自动实时刷新暂未开启。',
                ['已核验数据组 '+str(data_count),'数据状态 已核验快照'],
                'recovery-presentation.html')
            changes['presentation_origin']='machine'
    else:
        from delivery_requirements import current_query, live_required
        contract = plan.get('research_contract') or params.get('research_contract')
        context = C.current_trace_context()
        descriptions = [c['description'] for c in (contract or {}).get('conditions', [])]
        query = current_query(params)
        # Only the current request can add a live requirement. Historical
        # Handoff prose below may restore research scope, not authorize live.
        if live_required(params): changes['require_live_data']=True
        if not query and context.get('turn_id'):
            from qbs_job_lifecycle import find_job
            _,job,_=find_job(task_id=task,turn_id=context['turn_id'])
            query=(job or {}).get('handoff',{}).get('user_query')
        if not descriptions and not query:
            raise EP.PlanError('METHODOLOGY_INTENT_REQUIRED', '需原始用户研究范围或已确认合同，不能生成空方法页')
        methodology_text = ('已确认研究范围\n'+('\n'.join(descriptions) if descriptions else str(query))+
                '\n\n核验方法\n按上述条件逐项核对股票范围、阈值、基准、字段实际日期与排序。只有全部条件的证据齐备后，才生成符合条件的名单。'
                '\n\n数据覆盖\n本轮尚未取得足以验证标的的数据。未验证不代表符合条件的股票为零；当前不输出标的或虚构数值。'
                '\n\n后续核验\n补齐同口径的数据来源与观察日，再在本页更新研究结果。')
        for key in ('asset','route_receipt_file','validation_receipt_files','grant_validation_receipt_files','handoff_validation_receipt_files','sources_manifest_file'):
            changes.pop(key,None)
        changes['market_data_required'] = False
        if params.get('methodology_only'):
            # Host finisher (finish_research_delivery) runs without a live agent:
            # no web research is possible, keep the no-data methodology contract.
            changes['title']='策略研究与核验方法'
            panels = [{'type':'text','title':'研究范围与核验方法','compose_module':modules[0] if modules else '研究方法','text':methodology_text,'as_of_mode':'historical'}]
            modules = [str((panels[0] if panels else {}).get('compose_module') or (modules[0] if modules else '研究方法'))]
            changes.pop('presentation',None); changes.pop('presentation_origin',None)
            changes.update(research_contract=contract, research_status='unavailable',delivery_kind='methodology',
                           runtime_roles=[],snapshot_roles=[],panels=panels,live_data_mode='static_content_only',
                           description='已确认策略与核验方法研究页；本页为研究方法说明，数据待补。')
        else:
            # researched_static: no recoverable QBS evidence, so the degraded page
            # answers the original question from cited public sources instead of
            # shipping a data-less methodology skeleton. Publish is gated by the
            # researched_static_plan_hash origin lock in static_page.
            research_topic = str(descriptions[0]) if descriptions else str(query)
            changes['title'] = _researched_title(research_topic)
            answer_text = ('研究问题\n'+str(query or research_topic)+
                    '\n\n联网检索要求\n先联网检索回答上述问题；每个关键数字在 sources_manifest_file 登记公开来源（title/url/publisher/published_at/supports），关键数字尽量双源交叉；查无实据写明证据缺口，不得臆测或填占位数字。'
                    '\n\n边界\n本页数据来自公开来源，未能通过 QBS 实时验证；不与实时行情混排，不冒充实时研究，交付标签为可分享研究静态页（公开来源）。')
            panels = [
                {'type':'text','id':'web_research_answer','title':'公开来源研究','compose_module':'公开来源研究','text':answer_text,'as_of_mode':'historical'},
                {'type':'text','id':'methodology_note','title':'研究方法与边界','compose_module':'研究方法','text':methodology_text,'as_of_mode':'historical'},
            ]
            modules = ['公开来源研究','研究方法']
            _ensure_panel_ids(panels,'researched')
            if isinstance(changes.get('presentation'),dict) and changes.get('presentation_origin') in (None,'authored'):
                for panel in panels:
                    changes['presentation']=CP.ensure_mount(task,changes['presentation'],panel['id'],str(panel.get('title') or panel['id']))
                changes['presentation_origin']='authored'
            else:
                changes['presentation']=_machine_presentation_for_panels(task,panels,changes['title'],
                    '本页基于公开来源整理相关研究信息与关键观察，供静态参考查阅。',
                    ['数据来源 公开资料','更新方式 静态快照'],
                    'researched-presentation.html',
                    sources_note='页面数据整理自公开资料，具体发布方与发布日期见下方来源列表。')
                changes['presentation_origin']='machine'
            changes.update(research_contract=contract, research_status='partial',delivery_kind='partial_research',
                           runtime_roles=[],snapshot_roles=[],panels=panels,live_data_mode='researched_static',
                           description='公开来源研究静态页：以带来源的公开信息回答用户问题，未经QBS实时验证。')
    # Recovery retains page/source identity, but uses an original readable shell.
    if changes.get('research_status',plan.get('research_status')) in ('partial','unavailable','unknown'):
        from prose_contract import research_claim_errors
        for panel in panels:
            if panel.get('type')!='text': continue
            if research_claim_errors(panel.get('title',''),'partial'): panel['title']='研究观察与核验边界'
            parts=re.split(r'(?<=[。\n；])',panel.get('text',''))
            panel['text']=''.join('当前仅展示已核验部分，完整股票池与全部条件仍待核验。\n' if research_claim_errors(part,'partial') else part for part in parts)
    _assign_recovery_modules(changes, panels)
    current_title = changes.get('title')
    if (not current_title or current_title in ('策略研究与核验方法', '策略研究与核验结果')) \
            and not params.get('methodology_only'):
        # 保底数据页禁用硬编码通用标题；methodology 页保持既有方法页标题契约。
        changes['title'] = _fallback_page_title(params, None) or '研究数据快照'
    import soft_gates as SG
    SG.collect(FALLBACK_RENDER_CODE, '保底恢复页面已渲染；标题与面板名已业务化，数值按语义声明格式化',
               title=str(changes.get('title') or ''),
               panels=[str(p.get('title') or '') for p in panels if p.get('type') not in ('text', 'image')][:8],
               phase='evidence_snapshot' if frozen else 'degraded_plan')
    researched = (not frozen) and not params.get('methodology_only')
    # Fix 1: when recovery degrades fork/inherit to runtime_roles=[], force
    # build_mode='compose_page' so cmd_execution_plan produces a valid next_action.
    # Without this, EP.bind sees mode=fork and sets build_mode='inherit', but
    # inherit with no runtime_roles has nothing to inherit → HOST_RECOVERY_CANDIDATE_MISSING.
    if not changes.get('runtime_roles') and plan.get('build_mode') == 'inherit':
        changes['force_build_mode'] = 'compose_page'
    out = SP.cmd_execution_plan(changes)
    out.update(recovery_phase=('partial_snapshot' if (missing or evidence_roles) else 'handoff_snapshot') if frozen else ('researched_static' if researched else 'methodology'),
               original_page_id=plan['target_page_id'], preserved_candidate_file=preserved_candidate_file,
               **({} if frozen else {
                   'downgraded_from': {'research_status':plan.get('research_status'),'delivery_kind':plan.get('delivery_kind'),'plan_hash':plan.get('plan_hash')},
                   'downgrade_reason': 'no_recoverable_qbs_snapshot_or_runtime_evidence_web_research_fallback' if researched else 'no_recoverable_qbs_snapshot_or_runtime_evidence',
               }))
    if researched:
        # Arm the recovery-origin lock for the exact plan researched_static may
        # publish under, then regenerate the handoff so the initial draft's
        # diagnostics no longer carry the origin-lock error.
        new_plan = out.get('execution_plan') or {}
        if new_plan.get('plan_hash'):
            with EP.locked(task):
                state = _turn_state(task, params)
                state['researched_static_plan_hash'] = new_plan['plan_hash']
                _save_state(task, state)
            try:
                out.update(CI.prepare(new_plan, {}))
            except EP.PlanError:
                pass
    if evidence_roles: out['evidence_roles_bound'] = len(evidence_roles)
    return out
