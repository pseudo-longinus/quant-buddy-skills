"""Read-only, bounded Host delivery projection. Never loads API credentials or calls APIs."""
import argparse
import hashlib
import json
import re
from urllib.parse import urlsplit
import delivery_state as DS
import execution_plan as EP


def _url(value):
    if not isinstance(value, str) or len(value) > 2048:
        return None
    parsed = urlsplit(value)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password or parsed.query:
        return None
    return value


def _written_preview(state, task, turn, page):
    """Expose an actual current-turn write without certifying its acceptance."""
    write = state.get('last_write') or {}
    remote = write.get('remote') or {}
    url = _url(remote.get('url'))
    version = remote.get('version_no')
    if (state.get('task_id') != task or state.get('turn_id') != turn or state.get('page_id') != page
            or write.get('status') != 'confirmed' or write.get('turn_id') != turn
            or remote.get('page_id') != page
            or type(version) is not int or version < 1
            or not re.fullmatch(r'[a-f0-9]{64}', str(remote.get('sha256') or '')) or not url
            or urlsplit(url).path.rsplit('/', 1)[-1] not in (page, page + '.html')):
        return {}
    return {'progress_url': url, 'version_no': version,
            'content_kind': 'progress' if write.get('content_kind') == 'progress' else 'candidate'}


GENERIC_REPLY_TEMPLATE_REF = 'generic_live_page_delivery_v1'
# Mirror of the Host reply-error-sanitizer allowlists (reply-error-sanitizer.js):
# the exemption below must be at least as strict as the Host's own leak check.
_TEMPLATE_SHAPE_ERROR_CODES = frozenset({'REQUIRED_SECTION_MISSING', 'REQUIRED_MARKER_MISSING'})
_ALLOWED_UPPER_CODES = frozenset({
    'PE_TTM', 'PB_MRQ', 'PS_TTM', 'PCF_TTM', 'EV_EBITDA', 'A_SHARE', 'HK_STOCK', 'US_STOCK',
    'WS_TEST_OK', 'ISO_8601', 'UTC_PLUS_8', 'CSI_300', 'CSI_500', 'CSI_1000', 'SSE_50',
})
_ALLOWED_SNAKE_IDENTIFIERS = frozenset({
    'self_iv', 'self_delta', 'self_gamma', 'self_theta', 'self_vega', 'self_rho',
    'pe_ttm', 'pe_lyr', 'pb_mrq', 'ps_ttm', 'pcf_ttm', 'ev_ebitda',
    'roe_ttm', 'roa_ttm', 'eps_ttm', 'bps_mrq', 'dps_ttm',
    'pct_chg', 'turnover_rate', 'market_cap', 'float_market_cap', 'total_mv', 'circ_mv',
    'dividend_yield', 'net_profit', 'net_profit_yoy', 'revenue_yoy', 'gross_margin', 'net_margin',
    'free_cash_flow', 'operating_cash_flow', 'total_revenue',
    'close', 'open', 'high', 'low', 'volume', 'amount', 'trade_date', 'pre_close', 'adj_close',
    'vol_ratio', 'net_inflow', 'main_inflow', 'north_inflow', 'limit_up', 'limit_down',
    'max_drawdown', 'sharpe_ratio', 'annual_return', 'win_rate',
    'impl_vol', 'hist_vol', 'hv_20', 'hv_60', 'iv_rank', 'iv_percentile',
    'put_call_ratio', 'strike_price', 'expiry_date', 'days_to_expiry',
    'ma_5', 'ma_10', 'ma_20', 'ma_60', 'ma_120', 'ma_250', 'ema_12', 'ema_26',
    'macd_dif', 'macd_dea', 'rsi_6', 'rsi_12', 'rsi_14', 'kdj_k', 'kdj_d', 'kdj_j',
    'boll_upper', 'boll_mid', 'boll_lower',
    'a_share', 'hk_stock', 'us_stock', 'csi_300', 'csi_500', 'csi_1000', 'sse_50',
})
# R4-M1 (H2)：状态对扫描同时覆盖等号与冒号形态（`is_live: true`、`verified：false`）。
_STATUS_PAIR_RE = re.compile(r'`?\b(?:published|verified|written|reachable|is_live|research_status|live_data_mode)\s*[=:：]\s*(?:true|false|healthy|partial|complete|live|snapshot|static|fallback|ok|failed)\b`?', re.I)
# SHA256[:=] <hex>：纯数字串不误伤（十六进制串必须含至少一个 a-f 字母）。
_SHA256_HEX_RE = re.compile(r'\b(?:sha[-_]?256)\s*[:：=]\s*([0-9a-fA-F]{8,64})\b', re.I)
_ERROR_CODE_RE = re.compile(r'\b[A-Z]{2,}(?:_[A-Z0-9]+)*_(?:REQUIRED|MISSING|INVALID|MISMATCH|FAILED|ERROR|FORBIDDEN|BLOCKED|CONFLICT|UNKNOWN|STALE|UNAVAILABLE|DENIED|REJECTED|INCOMPLETE|EXPIRED|EXHAUSTED|NOT_SATISFIED|NOT_FOUND|INTERRUPTED|OVERFLOW)\b')
_INTERNAL_ASSIGNMENT_RE = re.compile(r'(?<![A-Za-z0-9_])([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\s*=\s*[A-Za-z0-9_.-]+\b')
_BACKTICK_SNAKE_RE = re.compile(r'(?<!`)`([a-zA-Z][a-zA-Z0-9]*(?:_[a-zA-Z0-9]+)+)`(?!`)')
_URL_TOKEN_RE = re.compile(r'https?://[^\s<>`"\'()\[\]]+', re.I)
_PAGE_URL_RE = re.compile(r'(?:^|/)page_[A-Za-z0-9_-]+(?:\.html)?/?$', re.I)
_UNVERIFIED_WORDING_RE = re.compile(r'交付待核验|尚未完成核验|暂不提供本轮结果链接')


def _has_foreign_page_link(text, url):
    host = urlsplit(url).hostname
    for token in _URL_TOKEN_RE.findall(str(text or '')):
        token = token.rstrip('.,;!?')
        if token == url:
            continue
        try:
            parts = urlsplit(token)
        except ValueError:
            continue
        path = parts.path or ''
        if _PAGE_URL_RE.search(path):
            return True
        if parts.hostname == host and path.startswith('/pages/'):
            return True
    return False


def _has_internal_status_leak(text):
    masked = _URL_TOKEN_RE.sub(' ', str(text or ''))
    if _STATUS_PAIR_RE.search(masked) or _UNVERIFIED_WORDING_RE.search(masked):
        return True
    for match in _SHA256_HEX_RE.finditer(masked):
        if any(ch in 'abcdefABCDEF' for ch in match.group(1)):  # 纯数字串不误伤
            return True
    for code in _ERROR_CODE_RE.findall(masked):
        if code not in _ALLOWED_UPPER_CODES:
            return True
    for match in _INTERNAL_ASSIGNMENT_RE.finditer(masked):
        key = match.group(1)
        if len(key) >= 4 and key.lower() not in _ALLOWED_SNAKE_IDENTIFIERS:
            return True
    for match in _BACKTICK_SNAKE_RE.finditer(masked):
        ident = match.group(1)
        if len(ident) >= 4 and ident.lower() not in _ALLOWED_SNAKE_IDENTIFIERS:
            return True
    return False


def _accepts_generic_composed_reply(contract, state, turn, result, reply_text, errors):
    """answer-first 组合文本豁免：仅当 sealed 泛用模板交付已发布已验收、链接
    归属当前 turn 的 confirmed 写入、文本仅缺模板章节/标记、含本页公开链接、
    无外页链接与内部状态泄露时，接受宿主组合文本。任何其他错误码、他页链接
    或键值对状态泄露都不豁免，维持原拒绝行为。"""
    text = str(reply_text or '')
    url = result.get('result_url')
    if (contract.get('template_ref') != GENERIC_REPLY_TEMPLATE_REF
            or any(error.get('code') not in _TEMPLATE_SHAPE_ERROR_CODES for error in (errors or []))):
        return False
    good = state.get('last_good_version') or {}
    write = state.get('last_write') or {}
    if (contract.get('public_url') != good.get('url') or contract.get('public_url') != url
            or contract.get('page_id') != state.get('page_id')
            or write.get('status') != 'confirmed' or str(write.get('turn_id') or '') != str(turn)
            or write.get('remote') != good
            or not url or url not in text or len(text.strip()) < 200
            or _has_foreign_page_link(text, url) or _has_internal_status_leak(text)):
        return False
    return True


def _verify_final_reply(result, task, turn, plan, state, reply_text, finalize_reply):
    """Check the text being delivered, even if a different draft passed earlier.

    This projection is read-only: a mismatch must not mutate an accepted page,
    its sealed draft, or its historical delivery state.
    """
    if not finalize_reply or result.get('status') != 'succeeded':
        return result
    error = 'REPLY_CONTRACT_STALE'
    try:
        from finish_research_delivery import _verified_reply_inputs
        inputs = _verified_reply_inputs(task, turn, plan, state)
        if inputs is not None:
            _, contract = inputs
            import maintenance_reply as MR
            if contract.get('template_ref') == MR.TEMPLATE:
                # This credential-free projection has no Agent context. The
                # Host task/turn identifies the already verified sealed journal;
                # public version checks remain in publication/reply validation.
                MR.check_binding(contract, task, observe=False, turn_id=turn)
            from validate_agent_reply import validate_reply
            checked = validate_reply(contract, reply_text)
            if checked.get('valid') is True or _accepts_generic_composed_reply(
                    contract, state, turn, result, reply_text, checked.get('errors')):
                return {**result, 'reply_markdown_sha256': hashlib.sha256(reply_text.encode('utf-8')).hexdigest()}
            error = 'FINAL_REPLY_CONTRACT_INVALID'
    except (EP.PlanError, ValueError, TypeError, KeyError, OSError):
        pass
    rejected = {**result, 'status': 'failed', 'verified': False,
                'failure_stage': 'reply_validation', 'error_code': error}
    url = rejected.pop('result_url', None)
    if url:
        rejected['progress_url'] = url
    return rejected


def export(task, turn, reply_text='', *, finalize_reply=False, plan_only=False):
    result = {'schema_version': 1, 'task_id': task, 'turn_id': turn, 'status': 'unknown',
              'page_delivery_required': False}
    try:
        if not all(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,159}', v) for v in (task, turn)):
            return result
        # Fix 3: resolve turn-scoped task_id for cross-turn independent pages.
        # When a second independent page was created in a different turn, its state
        # lives under a derived task_id. Check the turn index first.
        import turn_scope
        effective_task = turn_scope.resolve_turn_task_id(task, turn)
        import page_versions
        restored=page_versions.export(effective_task,turn)
        if restored is not None: return restored
        plan = EP.load(effective_task)
        if plan_only:
            if plan and plan.get('delivery_kind')=='methodology' and plan.get('research_status')=='unavailable' and not plan.get('runtime_roles') and not plan.get('snapshot_roles'):
                result.update(page_delivery_required=True,page_id=plan['target_page_id'],delivery_kind='methodology',research_status='unavailable')
            return result
        if not plan:
            # Same-page maintenance publishes carry no execution plan but still
            # leave a durable delivery state; project it with the same identity
            # and turn checks instead of falling through to "unknown".
            import common as C
            state_path = C.task_temp_path(effective_task, 'receipts/delivery-state.json')
            if state_path.is_file():
                try:
                    raw = json.loads(state_path.read_text(encoding='utf-8'))
                    page = str(raw.get('page_id') or '')
                    state = DS.load(effective_task, page)
                    if not state.get('turn_id') or str(state.get('turn_id')) != str(turn):
                        return result
                    result['page_id'] = page
                    result['page_delivery_required'] = True
                    result.update(_written_preview(state, effective_task, turn, page))
                    write = state.get('last_write') or {}
                    if (bool(turn) and str(write.get('turn_id') or '') == str(turn)
                            and write.get('status') in ('pending','unknown','confirmed','rejected')):
                        result['write_outcome'] = write['status']
                        result['write_turn_id'] = str(turn)
                    good = state.get('last_good_version') or {}
                    if finalize_reply and reply_text and state.get('execution_status') != 'succeeded':
                        import static_page as SP
                        from finish_research_delivery import _finish_verified_reply
                        _, _, direct_plan = SP._load_direct_maintenance_delivery(effective_task, page)
                        completed = _finish_verified_reply(effective_task, turn, direct_plan, state, reply_text=reply_text)
                        if completed is not None:
                            return completed['delivery']
                    if (state.get('execution_status') == 'succeeded' and state.get('delivery_state') == 'published'
                            and state.get('verified') and good == write.get('remote')
                            and state.get('reply_plan_hash') == state.get('plan_hash')
                            and all(re.fullmatch(r'[0-9a-f]{64}', str(state.get(k) or '')) for k in ('reply_contract_hash','validated_markdown_sha256'))
                            and _url(good.get('url')) and isinstance(good.get('version_no'), int)):
                        direct_plan = {'task_id': effective_task, 'target_page_id': page, 'plan_hash': state.get('plan_hash')}
                        projected = {'schema_version': 1, 'task_id': task, 'turn_id': turn, 'status': 'succeeded',
                                'page_delivery_required': True, 'page_id': page,
                                'result_url': _url(good['url']), 'version_no': good['version_no']}
                        if (write.get('status') == 'confirmed' and bool(turn)
                                and str(write.get('turn_id') or '') == str(turn)):
                            projected['write_outcome'] = 'confirmed'
                            projected['write_turn_id'] = str(turn)
                        if state.get('live_data_mode'):
                            projected['live_data_mode'] = state['live_data_mode']
                        if state.get('degraded_live_fallback') is True and state.get('live_data_mode') in (
                                'verified_snapshot', 'researched_static', 'static_content_only'):
                            projected['degraded_live_fallback'] = True
                        checked = _verify_final_reply(projected, effective_task, turn, direct_plan, state, reply_text, finalize_reply)
                        changes = state.get('block_changes') or {}
                        if (checked['status'] == 'succeeded' and write.get('turn_id') == turn
                                and changes.get('version_no') == good['version_no']
                                and changes.get('sha256') == good.get('sha256') and changes.get('version_id')):
                            checked['block_changes'] = changes
                        return checked
                    error = state.get('last_error') or {}
                    if error.get('error_code'):
                        return {**result, 'status': 'failed', 'failure_stage': error.get('stage'),
                                'error_code': error['error_code']}
                    if result.get('progress_url'):
                        result['status'] = 'failed' if state.get('execution_status') == 'failed' else 'waiting_input' if state.get('execution_status') == 'waiting_input' else 'unknown'
                        return result
                except Exception:
                    pass
            import fast_page_delivery as fast
            fast_result = fast.export(effective_task, turn, reply_text, finalize_reply=finalize_reply)
            from qbs_job_lifecycle import find_job
            _,job,_ = find_job(task_id=effective_task,turn_id=turn)
            if job and fast_result.get('status') != 'succeeded':
                fast_result.update(page_delivery_required=True,status='failed' if job.get('status') == 'failed' else 'unknown')
            import common as C
            path=C.task_temp_path(effective_task,'receipts/local-delivery-artifact.json')
            if path.is_file():
                artifact=json.loads(path.read_text(encoding='utf-8'))
                if artifact.get('task_id') == effective_task and artifact.get('turn_id') == turn:
                    fast_result.update({key:artifact[key] for key in ('artifact_file','artifact_sha256','artifact_verified') if key in artifact})
                    fast_result.update(page_delivery_required=True,status='failed',research_status='unavailable',delivery_kind='methodology',live_data_mode='static_content_only')
                    import bootstrap_publication as bootstrap
                    if bootstrap.load(effective_task).get('status') in ('pending','unknown'): fast_result['error_code']='PUBLISH_OUTCOME_UNKNOWN'
            return fast_result
        state = DS.load(effective_task, plan['target_page_id'])
        if state.get('turn_id') != turn:
            return result
        if finalize_reply and reply_text and state.get('execution_status') != 'succeeded':
            # The host already has the model's final answer. Validate that exact
            # answer against the sealed, current-version contract rather than
            # synthesizing generic headings that a specialized template rejects.
            from finish_research_delivery import _finish_verified_reply
            completed = _finish_verified_reply(task, turn, plan, state, reply_text=reply_text)
            if completed is not None:
                return completed['delivery']
        result['page_id'] = plan['target_page_id']
        result['page_delivery_required'] = True
        result['research_status'] = plan.get('research_status', 'unknown')
        result['delivery_kind'] = plan.get('delivery_kind', 'result')
        result['require_live_data'] = plan.get('require_live_data',False)
        if state.get('live_data_mode'): result['live_data_mode'] = state['live_data_mode']
        for key in ('artifact_file','artifact_sha256','artifact_verified'):
            if key in state: result[key]=state[key]
        execution = state.get('execution_status')
        public = state.get('delivery_state')
        write = state.get('last_write') or {}
        if (bool(turn) and str(write.get('turn_id') or '') == str(turn)
                and write.get('status') in ('pending','unknown','confirmed','rejected')):
            result['write_outcome']=write['status']
            result['write_turn_id']=str(turn)
        remote = write.get('remote') or {}
        result.update(_written_preview(state, task, turn, plan['target_page_id']))
        result['status'] = ('failed' if execution == 'failed' else 'waiting_input' if execution == 'waiting_input'
                            else 'placeholder' if public == 'placeholder' else 'unknown')
        good = state.get('last_good_version') or {}
        if (execution == 'succeeded' and public == 'published' and good.get('page_id') == plan['target_page_id']
                and state.get('reply_plan_hash') == plan['plan_hash']
                and all(re.fullmatch(r'[0-9a-f]{64}', str(state.get(k) or '')) for k in ('reply_contract_hash','validated_markdown_sha256'))
                and re.fullmatch(r'[0-9a-f]{64}', str(good.get('sha256') or '')) and good.get('version_no') is not None
                and _url(good.get('url'))):
            result.update(status='succeeded', result_url=_url(good['url']), version_no=good['version_no'])
            receipt=state.get('publication_receipt')
            if receipt:
                if (receipt.get('task_id')!=task or receipt.get('turn_id')!=turn
                        or receipt.get('page_id')!=result['page_id'] or receipt.get('version_no')!=good['version_no']
                        or receipt.get('sha256')!=good['sha256'] or receipt.get('plan_hash')!=plan['plan_hash']):
                    result.update(status='unknown')
                    result.pop('result_url',None)
                else:
                    result.update({k:receipt[k] for k in ('research_status','delivery_kind','live_data_mode')})
                    receipt_out = dict(receipt)
                    degraded_mode = result.get('live_data_mode') in (
                        'verified_snapshot', 'researched_static', 'static_content_only')
                    degraded_ok = (
                        degraded_mode
                        and (receipt.get('degraded_live_fallback') is True or state.get('degraded_live_fallback') is True)
                        and receipt.get('degraded_live_fallback') is not False
                        and state.get('degraded_live_fallback') is not False
                    )
                    if degraded_ok:
                        receipt_out['degraded_live_fallback'] = True
                        result['degraded_live_fallback'] = True
                    else:
                        receipt_out.pop('degraded_live_fallback', None)
                        result.pop('degraded_live_fallback', None)
                    result['publication_receipt'] = receipt_out
            elif state.get('degraded_live_fallback') is True and result.get('live_data_mode') in (
                    'verified_snapshot', 'researched_static', 'static_content_only'):
                result['degraded_live_fallback'] = True
            # Always-deliver outcome is a success shape, not a failure: expose the
            # degraded tier and its warnings for observability without blocking.
            if state.get('degraded_published') is True:
                result['degraded_published'] = True
                if isinstance(state.get('fallback_level'), int):
                    result['fallback_level'] = state['fallback_level']
                if isinstance(state.get('soft_warnings'), list) and state['soft_warnings']:
                    result['soft_warnings'] = state['soft_warnings'][-20:]
            degraded_allowed = (
                result.get('degraded_live_fallback') is True
                and result.get('live_data_mode') in ('verified_snapshot', 'researched_static', 'static_content_only')
            )
            if result.get('require_live_data') and result.get('live_data_mode') not in ('live','mixed') and not degraded_allowed:
                result.update(status='failed',error_code='LIVE_REQUIREMENT_NOT_SATISFIED',failure_stage='live_verification')
                result.pop('result_url',None)
        error = state.get('last_error') or {}
        for src, dst in [('stage','failure_stage'),('error_code','error_code')]:
            value = str(error.get(src) or '')
            if re.fullmatch(r'[A-Za-z0-9_-]{1,96}', value):
                result[dst] = value
    except (EP.PlanError, ValueError, TypeError, KeyError, OSError):
        return {'schema_version': 1, 'task_id': task, 'turn_id': turn, 'status': 'unknown'}
    checked = _verify_final_reply({k:v for k,v in result.items() if v is not None},
                                  task, turn, plan, state, reply_text, finalize_reply)
    changes = state.get('block_changes') or {}
    if (checked['status'] == 'succeeded' and write.get('turn_id') == turn
            and good == write.get('remote') and changes.get('version_no') == good.get('version_no')
            and changes.get('sha256') == good.get('sha256') and changes.get('version_id')):
        checked['block_changes'] = changes
    return checked


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task-id', required=True)
    parser.add_argument('--turn-id', required=True)
    parser.add_argument('--reply-file')
    parser.add_argument('--finalize-reply', action='store_true')
    parser.add_argument('--plan-only-projection', action='store_true')
    args = parser.parse_args()
    reply = ''
    if args.reply_file:
        from pathlib import Path
        file = Path(args.reply_file)
        if file.stat().st_size <= 256 * 1024:
            reply = file.read_text(encoding='utf-8')
    print(json.dumps(export(args.task_id, args.turn_id, reply, finalize_reply=args.finalize_reply,plan_only=args.plan_only_projection), ensure_ascii=False))
