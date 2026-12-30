"""Task execution vs published-content state; preserves last good content on failure.

Locks serialize local callers only. No remote atomic/CAS guarantees are claimed.
"""
import copy
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
import common as C
import execution_plan as EP

FILE = 'receipts/delivery-state.json'
STYLE_RECHECK_REQUIRED = 'PAGE_STYLE_RECHECK_REQUIRED'
DETERMINISTIC_REJECTIONS = frozenset({
    'PAGE_VERSION_CONFLICT', 'IDEMPOTENCY_KEY_REUSED',
    'WRITE_APPLIED_NOT_CURRENT', 'BAD_CHANGE_ASPECT', 'SCENE_TAG_NOT_FOUND',
})


def _now(): return datetime.now(timezone.utc).isoformat()


def load(task, page):
    path = C.task_temp_path(task, FILE)
    try: state = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {'version': 'qbv_delivery_state_v1', 'task_id': task, 'page_id': page,
                'execution_status': 'running', 'delivery_state': 'unknown', 'revision': 0,
                'last_good_version': None, 'last_write': None}
    except (OSError, ValueError) as exc: raise EP.PlanError('DELIVERY_STATE_INVALID', '交付状态不可读') from exc
    if state.get('task_id') != task or state.get('page_id') != page:
        raise EP.PlanError('DELIVERY_STATE_IDENTITY_CONFLICT', '交付状态身份不一致')
    if state.get('state_hash') != EP.digest({k: v for k, v in state.items() if k != 'state_hash'}):
        raise EP.PlanError('DELIVERY_STATE_INVALID', '交付状态hash不一致')
    return state


def _save(state):
    context = C.current_trace_context()
    if context.get('task_id') == state['task_id'] and context.get('turn_id'):
        state['turn_id'] = context['turn_id']
    state['revision'] += 1
    state['updated_at'] = _now()
    state.pop('state_hash', None)
    state['state_hash'] = EP.digest(state)
    EP.atomic_json(C.task_temp_path(state['task_id'], FILE, create_parent=True), state)
    return state


def flags(state):
    """Separate "written", "reachable" and "verified" without renaming legacy fields.

    States saved before these fields existed are derived from the write journal.
    """
    state = state or {}
    write = state.get('last_write') or {}
    confirmed = write.get('status') == 'confirmed' and write.get('content_kind', 'candidate') != 'progress'
    verified = state.get('verified')
    if verified is None:
        verified = bool(confirmed and state.get('delivery_state') == 'published'
                        and state.get('last_good_version') == write.get('remote'))
    written = state.get('written')
    if written is None:
        written = confirmed
    reachable = state.get('public_reachable')
    if reachable is None and verified:
        reachable = True
    return {'written': bool(written), 'public_reachable': reachable, 'verified': bool(verified)}


def confirmed_style_write(state, turn_id):
    write = state.get('last_write') or {}
    return bool(turn_id and write.get('turn_id') == turn_id and write.get('status') == 'confirmed'
                and (write.get('block_edit') or {}).get('style_changed'))


def style_recheck(task, page):
    return {'code': 1, 'error': STYLE_RECHECK_REQUIRED, 'published': True, 'written': True, 'verified': False,
            'page_id': page, 'message': '本轮风格切换已写入。只复验现有版本，不要重新发布或修订计划。',
            'next_action': {'command': 'verify_published', 'params': {'task_id': task, 'page_id': page}}}


def initialize(task, page):
    """Only call after successful new_page, not after loading an arbitrary old URL."""
    with EP.locked(task):
        state = load(task, page)
        if state['revision'] == 0:
            state['delivery_state'] = 'placeholder'
            return _save(state)
        return state


def record_progress(plan, params):
    with EP.locked(plan['task_id']):
        state = load(plan['task_id'], plan['target_page_id'])
        requested = params.get('page_status', 'running')
        if requested == 'done': raise EP.PlanError('PROGRESS_TERMINAL_REQUIRED', '交付成功由发布验收生成，不能用进度命令设置')
        state.update(execution_status=requested, current_step=params['current_step'],
                     plan_hash=plan['plan_hash'], required_input=params.get('required_input') if requested == 'waiting_input' else None)
        if requested == 'failed':
            state['last_error'] = {'error_code': params.get('error_code') or 'PROGRESS_FAILED',
                                   'stage': params['current_step'], 'message': params.get('message', ''),
                                   'next_action': params.get('next_action') or {'command': 'delivery_status'}}
        return _save(state)


def _remote(meta):
    return {'page_id': meta.get('page_id'), 'version_no': meta.get('version_no') if meta.get('version_no') is not None else meta.get('current_version_no'),
            'sha256': meta.get('sha256'), 'url': meta.get('public_url') or meta.get('url') or meta.get('download_url')}


def prepare_write(plan, candidate_hash, observed, request_body=None, content_kind="candidate", *, block_edit=None):
    """Record intent before write. Uncertain prior writes never retry blindly."""
    task, page = plan['task_id'], plan['target_page_id']
    current = _remote(observed)
    if current['page_id'] != page or not current['sha256'] or current['version_no'] is None:
        raise EP.PlanError('PUBLISH_VERSION_REQUIRED', '发布前需要同页权威版本与hash，不能盲写')
    with EP.locked(task):
        state = load(task, page)
        previous = state.get('last_write') or {}
        if previous.get('status') in ('pending', 'unknown'):
            raise EP.PlanError('PUBLISH_OUTCOME_UNKNOWN', '前一次写入结果尚不确定；现有接口无法证明请求不会迟到，不自动重发或仅凭哈希猜测成功', next_action='delivery_status')
        if previous.get('status') == 'rejected' and previous.get('request_body_sha256') == (EP.digest(request_body) if request_body is not None else None):
            raise EP.PlanError('PUBLISH_VERSION_CONFLICT','先重新对齐目标内容，不原样重复冲突请求')
        if previous.get('status') == 'confirmed' and previous.get('candidate_hash') == candidate_hash:
            remote = previous.get('remote') or {}
            if current['sha256'] == remote.get('sha256') and current['version_no'] == remote.get('version_no') and (request_body is None or previous.get('request_body_sha256')==EP.digest(request_body)):
                return {'reuse_result': observed, 'state': state}
        last_good = state.get('last_good_version')
        reference = previous.get('remote') if previous.get('status') == 'confirmed' else last_good
        if reference and (current['sha256'], current['version_no']) != (reference.get('sha256'), reference.get('version_no')):
            # 自动对齐到最新版本作为新的基线，继续编辑
            state['last_good_version'] = {
                'sha256': current['sha256'],
                'version_no': current['version_no'],
                'page_id': current['page_id'],
                'aligned_at': _now()
            }
        intent = {'status': 'pending', 'candidate_hash': candidate_hash, 'plan_hash': plan['plan_hash'],
                  'base': current, 'idempotency_key': EP.digest([task, page, plan['plan_hash'], candidate_hash, EP.digest(request_body) if request_body is not None else None, current['version_no'], current['sha256']]),
                  'request_body_sha256': EP.digest(request_body) if request_body is not None else None,
                  'started_at': _now(), 'consistency': 'local_lock_and_read_before_write_no_server_cas'}
        intent['content_kind'] = content_kind
        turn_id = C.current_trace_context().get('turn_id')
        if turn_id:
            intent['turn_id'] = turn_id
        if block_edit:
            intent['block_edit'] = {**block_edit, 'base_version_id': observed.get('current_version_id') or observed.get('version_id')}
        state.pop('block_changes', None)
        state.pop('pending_block_changes', None)
        state['last_write'] = intent
        if content_kind != 'progress':
            state.update(execution_status='running', current_step='final_publish',
                         written=False, public_reachable=None, verified=False)
        return {'intent': intent, 'state': _save(state)}


def record_write(plan, result, expected_idempotency_key=None, content_kind='candidate'):
    with EP.locked(plan['task_id']):
        state = load(plan['task_id'], plan['target_page_id'])
        write = state.get('last_write') or {}
        if expected_idempotency_key and write.get('idempotency_key')!=expected_idempotency_key:
            raise EP.PlanError('PUBLISH_RESPONSE_STALE','旧请求响应不能覆盖新发布状态')
        if write.get('status')=='confirmed' and result.get('code')!=0:
            return state # a late failed retry must not erase a confirmed success
        publish_trace_id = result.get('publish_trace_id')
        if isinstance(publish_trace_id, str) and publish_trace_id.strip():
            write['publish_trace_id'] = publish_trace_id.strip()
        # The server contract is authoritative when present. False means the
        # service proved no target-page write; true/null on failure remains
        # uncertain and must keep the replay guard closed.
        page_write_applied = result.get('page_write_applied')
        if isinstance(page_write_applied, bool):
            write['page_write_applied'] = page_write_applied
        for key in ('publish_phase', 'retry_safe'):
            if result.get(key) is not None:
                write[key] = result[key]

        remote = _remote(result)
        if result.get('code') == 0 and remote['page_id'] == plan['target_page_id'] and remote['sha256'] and remote['version_no'] is not None:
            write.update(status='confirmed', remote=remote, confirmed_result={k:v for k,v in result.items() if k not in ('signature','api_key')})
            edit = write.get('block_edit') or {}
            version_id = result.get('version_id') or result.get('current_version_id')
            added = edit.get('added_block_ids') or []
            updated = edit.get('updated_block_ids') or []
            if (edit and (added or updated) and write.get('turn_id')
                    and result.get('idempotent') is not True and version_id != edit['base_version_id']
                    and isinstance(version_id, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,160}', version_id)):
                state['pending_block_changes'] = {
                    'version_id': version_id, 'version_no': remote['version_no'], 'sha256': remote['sha256'],
                    'candidate_blocks_sha256': edit['candidate_blocks_sha256'],
                    'candidate_document_sha256': write['candidate_hash'],
                    'added_block_ids': added, 'updated_block_ids': updated,
                    **({'focus_block_id': added[0]} if added else {}),
                }
            # Do not promote last_good until the public verification succeeds.
            if content_kind!='progress':state.update(delivery_state='partial', written=True, public_reachable=None, verified=False)
            else:state.pop('progress_sync_error',None)
        else:
            error=result.get('error');error=error.get('code') if isinstance(error,dict) else error
            server_rejected = page_write_applied is False
            write['status'] = 'rejected' if server_rejected or error in DETERMINISTIC_REJECTIONS else 'unknown'
            write['error_code']=error
            failure={'error_code': error if write['status'] == 'rejected' and error else 'PUBLISH_OUTCOME_UNKNOWN',
                     'next_action': {'command': 'delivery_status'}, 'stage': 'final_publish'}
            if content_kind == 'progress':state['progress_sync_error']=failure
            else:state.update(execution_status='failed', last_error=failure)
        state['last_write'] = write
        return _save(state)


def find_reconciliation(write, trace_id):
    for item in (write or {}).get('reconciliations') or []:
        if isinstance(item, dict) and item.get('trace_id') == trace_id:
            return item
    return None


def reconcile_write(plan, trace_id, outcome):
    """Apply a server-confirmed deterministic rejection to an existing unknown write."""
    task, page = plan['task_id'], plan['target_page_id']
    with EP.locked(task):
        state = load(task, page)
        write = state.get('last_write') or {}
        previous_trace = write.get('publish_trace_id')
        if previous_trace and previous_trace != trace_id:
            raise EP.PlanError('PUBLISH_RECONCILE_TRACE_CONFLICT', '本地写入已绑定其他发布trace，不能替换核销')
        if write.get('status') == 'rejected' and find_reconciliation(write, trace_id):
            return {'state': state, 'reused_reconciliation': True}
        if write.get('status') != 'unknown':
            raise EP.PlanError('PUBLISH_RECONCILE_NOT_ALLOWED', '只有结果不确定的旧写入可以核销')
        local_error = write.get('error_code')
        if not isinstance(local_error, str) or not local_error:
            raise EP.PlanError('PUBLISH_RECONCILE_NOT_ALLOWED', '旧写入缺少可匹配的服务端错误码')
        if not isinstance(outcome, dict):
            raise EP.PlanError('PUBLISH_OUTCOME_UNCONFIRMED', '服务端未返回结构化发布结果')
        expected = {'trace_id': trace_id, 'task_id': task, 'page_id': page,
                    'outcome': 'rejected', 'error_code': local_error, 'write_applied': False}
        if any(outcome.get(key) != value for key, value in expected.items()):
            raise EP.PlanError('PUBLISH_OUTCOME_UNCONFIRMED', '服务端结果与本地写入不匹配，不能核销')
        # Legacy logs did not carry retry_safe. New server contracts must
        # explicitly mark the corrected request as safe to retry.
        if outcome.get('retry_safe') is False and local_error not in DETERMINISTIC_REJECTIONS:
            raise EP.PlanError('PUBLISH_OUTCOME_UNCONFIRMED', '服务端未确认该拒绝可安全重发')
        reconciliation = {
            'from_status': 'unknown', 'to_status': 'rejected', 'trace_id': trace_id,
            'base': copy.deepcopy(write.get('base')),
            'candidate_hash': write.get('candidate_hash'),
            'request_body_sha256': write.get('request_body_sha256'),
            'server_outcome_hash': EP.digest(outcome), 'reconciled_at': _now(),
        }
        write.setdefault('reconciliations', []).append(reconciliation)
        write['publish_trace_id'] = trace_id
        write['status'] = 'rejected'
        next_action = {'command': 'prepare_maintenance',
                       'params': {'task_id': task, 'page_id': page, 'plan_hash': plan['plan_hash']}}
        state['last_write'] = write
        state.update(execution_status='failed', last_error={
            'error_code': local_error, 'stage': 'final_publish',
            'message': '服务端已确认写入前拒绝，未写入页面版本',
            'next_action': next_action,
        })
        return {'state': _save(state), 'reused_reconciliation': False}


NETWORK_UNREACHABLE = 'network_unreachable'


def mark_verified(plan, result, *, complete, failure_kind=None, params=None, block_proof=None):
    with EP.locked(plan['task_id']):
        state = load(plan['task_id'], plan['target_page_id'])
        write = state.get('last_write') or {}
        if not complete:
            network = failure_kind == NETWORK_UNREACHABLE
            # A confirmed write whose public URL is unreachable from this host
            # only needs a read-only re-check, not a new plan or publication.
            action = ({'command': 'verify_published', 'params': {'task_id': plan['task_id'], 'page_id': plan['target_page_id']}}
                      if network and write.get('status') == 'confirmed' else {'command': 'publish_verified'})
            error = {'error_code': 'PUBLIC_VERIFICATION_FAILED', 'next_action': action, 'stage': 'public_verify'}
            if failure_kind: error['failure_kind'] = failure_kind
            state.update(execution_status='failed', last_error=error, verified=False,
                         public_reachable=False if network else (True if failure_kind == 'content' else state.get('public_reachable')))
            return _save(state)
        if write.get('status') != 'confirmed':
            raise EP.PlanError('PUBLISH_RECEIPT_REQUIRED', '公开验收不能替代发布版本收据')
        state.update(execution_status='running', current_step='reply_validation', delivery_state='published',
                     last_good_version=write['remote'], required_input=None, last_error=None,
                     written=True, public_reachable=True, verified=True)
        state.update({key: plan.get(key, default) for key, default in
                      [('research_status', 'unknown'), ('delivery_kind', 'result')]})
        mode = result.get('live_data_mode')
        if not mode or mode == 'unknown':
            mode = (params or {}).get('live_data_mode') or state.get('live_data_mode') or 'unknown'
        if mode == 'unknown' and result.get('is_live') is False:
            mode = 'static_content_only'
        state['live_data_mode'] = mode
        from delivery_requirements import is_degraded_live_fallback
        check_params = dict(params or {})
        check_params.setdefault('task_id', plan.get('task_id'))
        check_params.setdefault('page_id', plan.get('target_page_id'))
        if plan.get('require_live_data') is True and check_params.get('require_live_data') is not True:
            check_params['require_live_data'] = True
        degraded_fallback = is_degraded_live_fallback(check_params, plan, live_data_mode=mode)
        if degraded_fallback:
            state['degraded_live_fallback'] = True
        else:
            state.pop('degraded_live_fallback', None)
            # 正常验收通过且非降级时，清掉历史 always_deliver 残留的降级标记，
            # 避免 export_delivery 把新一轮正常交付误标成 degraded_published。
            # always_deliver 自身在 mark_verified 之后才写 degraded_published，不受影响。
            state.pop('degraded_published', None)
            state.pop('fallback_level', None)
        if (block_proof is not None and block_proof == state.get('pending_block_changes')
                and write.get('status') == 'confirmed' and write.get('turn_id') == state.get('turn_id')
                and block_proof.get('sha256') == write['remote'].get('sha256')
                and block_proof.get('version_no') == write['remote'].get('version_no')):
            state['block_changes'] = {k: v for k, v in block_proof.items() if not k.startswith('candidate_')}
        receipt = {
            'task_id':plan['task_id'],'turn_id':C.current_trace_context().get('turn_id') or state.get('turn_id'),
            'page_id':plan['target_page_id'],'version_no':write['remote'].get('version_no'),
            'sha256':write['remote'].get('sha256'),'plan_hash':plan['plan_hash'],
            'live_data_mode':state['live_data_mode'],'research_status':state['research_status'],
            'delivery_kind':state['delivery_kind'],
            'covered_roles':[r['role_id'] for r in plan.get('runtime_roles',[])+plan.get('snapshot_roles',[])],
        }
        if degraded_fallback:
            receipt['degraded_live_fallback'] = True
        state['publication_receipt'] = receipt
        return _save(state)


def bind_reply_contract(plan, contract_hash):
    with EP.locked(plan['task_id']):
        state = load(plan['task_id'], plan['target_page_id'])
        if state['delivery_state'] != 'published':
            raise EP.PlanError('PUBLIC_VERIFICATION_REQUIRED', '公开验收后才能绑定终态回复')
        state['reply_contract_hash'] = contract_hash
        state['reply_plan_hash'] = plan['plan_hash']
        return _save(state)


def finish_reply(plan, contract_hash, markdown_hash):
    with EP.locked(plan['task_id']):
        state = load(plan['task_id'], plan['target_page_id'])
        if plan.get('direct_maintenance'):
            context = C.current_trace_context()
            write = state.get('last_write') or {}
            if (context.get('task_id') != plan['task_id'] or context.get('turn_id') != state.get('turn_id')
                    or write.get('turn_id') != state.get('turn_id') or write.get('status') != 'confirmed'
                    or state.get('last_good_version') != write.get('remote')
                    or not all(flags(state).get(k) for k in ('written','verified','public_reachable'))):
                raise EP.PlanError('REPLY_CONTRACT_STALE', '同页回复与当前轮已验收写入不一致')
        if state.get('reply_contract_hash') != contract_hash or state.get('reply_plan_hash') != plan['plan_hash']:
            raise EP.PlanError('REPLY_CONTRACT_STALE', '回复合同不是当前已验收版本')
        if state['delivery_state'] != 'published' or not state.get('last_good_version'):
            raise EP.PlanError('PUBLIC_VERIFICATION_REQUIRED', '不能在页面验收之前完成任务')
        state.update(execution_status='succeeded', current_step='reply_validated',
                     validated_markdown_sha256=markdown_hash)
        return _save(state)
