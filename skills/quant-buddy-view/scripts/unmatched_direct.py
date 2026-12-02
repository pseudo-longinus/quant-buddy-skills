"""Admission gate for model-authored `unmatched` research pages (direct path).

Scope is deliberately narrow: only plans routed as ``unmatched`` that ship hand-written
HTML. Stock quick pages and mature public templates never reach this module's checks.
It adds evidence requirements; it never relaxes the data-truth, security or browser
three-viewport gates enforced elsewhere (verify_page.mjs ``self-built`` profile).

Feature flag: QBV_UNMATCHED_BESPOKE_DIRECT (default on). 0/false/off/no disables the gate
and restores the previous behaviour exactly.
"""
import os
import re

import chart_dependency as CD

_SECRET = re.compile(r'(?i)(api[_-]?key|authorization|access[_-]?token)')
_PUBLIC_RUNTIME_ID = re.compile(r'(?i)\b(?:dg|pkg)_[a-z0-9_-]{6,}')


def enabled():
    return os.environ.get('QBV_UNMATCHED_BESPOKE_DIRECT', '1').strip().lower() not in ('0', 'false', 'off', 'no')


def applies(plan):
    return enabled() and bool(plan) and plan.get('source_route') == 'unmatched' and plan.get('build_mode') != 'compose_page'


def _problem(code, message):
    return {'code': 1, 'error': code, 'message': message, 'published': False, 'verified': False,
            'recoverable': True, 'terminal': False}


def check(plan, html, evidence=None):
    """Return None when the page may enter browser verification, else an error dict.

    ``evidence`` overrides the plan-bound snapshot test: True when the task holds QBS-verified
    data that is not yet bound into the plan (the publish_verified path)."""
    if not applies(plan):
        return None
    html = str(html or '')
    # 1. charts must use the managed async runtime (compiled from <!-- QB_CHART_RUNTIME -->)
    if '<!-- QB_CHART_RUNTIME -->' in html:
        return _problem('UNMATCHED_CHART_RUNTIME_NOT_COMPILED',
                        '自建页仍含未编译的 <!-- QB_CHART_RUNTIME --> 占位符；先用 compile_bespoke_page.py 编译注入')
    error = CD.contract_error(html)
    if error:
        return _problem('UNMATCHED_CHART_CONTRACT', error['message'])
    # 2. financial results need plan-bound verified snapshots; never hand-typed numbers
    if (plan.get('target_scope') or {}).get('kind', 'unspecified') != 'unspecified' \
            and plan.get('delivery_kind') == 'result' and not (plan.get('snapshot_roles') or plan.get('runtime_roles') or evidence):
        return _problem('UNMATCHED_DATA_EVIDENCE_REQUIRED',
                        '金融范围的自建结果页必须绑定已验证快照（SNAPSHOT）或运行数据角色，不得手填数字')
    # Public runtime IDs are allowed here; managed publication validates their bindings.
    if _SECRET.search(html):
        return _problem('UNMATCHED_CREDENTIAL_FORBIDDEN', '自建页含私密凭据特征，已拒绝发布')
    return None


def task_has_verified_data(task):
    """True when this task already holds QBS-verified data: plan snapshot roles that load,
    or a completed same-task QBS receipt a snapshot can be frozen from. Hand-typed pages
    have neither, so they stay rejected."""
    import execution_plan as EP
    import verified_snapshot as VS
    plan = EP.load(task) if task else None
    for role in (plan or {}).get('snapshot_roles') or []:
        try:
            VS.load(task, role['snapshot_receipt_file'], role['snapshot_receipt_sha256'])
            return True
        except (EP.PlanError, KeyError, TypeError):
            continue
    try:
        import delivery_recovery as DR
        return any(True for _ in DR._evidence_receipt_candidates(task, {}))
    except Exception:
        return False


def static_only_exemption(plan, params, html):
    """Allow a compiled bespoke page to skip STATIC_CONTENT_ONLY_FORBIDDEN / compose detour.

    Only for unmatched plans with the flag on, real same-task QBS evidence, and a page that
    passes check(). The page is published as a SNAPSHOT-labelled result, never as
    static_content_only. Returns True only when every condition holds."""
    if not applies(plan) or _PUBLIC_RUNTIME_ID.search(str(html or '')):
        return False
    if not task_has_verified_data(plan.get('task_id') or (params or {}).get('task_id')):
        return False
    return check(plan, html, evidence=True) is None
