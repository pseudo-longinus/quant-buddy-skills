"""Protected host-only last step after bounded SDK recovery. No new research.

Uses normal page creation, plan revisions, browser gates and reply validation.
Never overwrites a published good version or repeats an uncertain write.
"""
import hashlib,json,re,sys,os
from pathlib import Path
import common as C
import execution_plan as EP
import delivery_state as DS
import delivery_recovery as recovery
import research_contract as RC
import static_page as SP
import export_delivery as export


def _build_contract_reply(plan,contract,live):
    # Shared with the always-deliver exit so degraded and normal finishes emit
    # the same contract-conformant reply shape (single source of truth).
    import always_deliver as AD
    return AD.contract_reply(plan,contract,live)


def _verified_reply_inputs(task,turn,plan,state):
    """Read the current verified publication's sealed reply inputs, or None."""
    try:
        # 本轮写入/公开验收失败时 last_good_version 是保住的旧版本；此时既不能
        # 自动完成回复，也不能把“页面已验收，尚待回复校验”当作下一步——那会把
        # 失败交付误报成已验收（PRESERVED_LAST_GOOD_PAGE 回退场景）。修复/重构
        # 成功后 mark_verified 会把 execution_status 移出 failed，该入口自动恢复。
        if state.get('execution_status') == 'failed': return None
        good=state.get('last_good_version') or {}
        contract_hash=str(state.get('reply_contract_hash') or '')
        flags=DS.flags(state)
        if (str(state.get('turn_id') or '') != str(turn) or state.get('delivery_state') != 'published'
                or not all(flags.get(key) for key in ('written','public_reachable','verified'))
                or good.get('page_id') != plan['target_page_id']
                or not isinstance(good.get('version_no'),int) or not str(good.get('url') or '').strip()
                or state.get('reply_plan_hash') != plan['plan_hash']
                or not re.fullmatch(r'[0-9a-f]{64}',contract_hash)):
            return None
        params=json.loads(C.task_temp_path(task,'reply-validate.json').read_text(encoding='utf-8'))
        if params.get('contract_sha256') != contract_hash: return None
        contract_file=Path(str(params.get('contract_file') or ''))
        if not contract_file.is_file(): return None
        contract_bytes=contract_file.read_bytes()
        if hashlib.sha256(contract_bytes).hexdigest() != contract_hash: return None
        contract=json.loads(contract_bytes.decode('utf-8'))
        contract=contract.get('agent_reply_contract') or contract
        return params,contract
    except Exception:
        return None


def reply_validation_action(task,turn,plan,state):
    """Offer the sealed reply validator without changing the page or its status."""
    if state.get('execution_status') == 'succeeded': return None
    inputs=_verified_reply_inputs(task,turn,plan,state)
    if inputs is None: return None
    return {'command':'validate_agent_reply','script':'scripts/validate_agent_reply.py',
            'params_file':str(C.task_temp_path(task,'reply-validate.json')),
            'instruction':'页面已验收，尚待回复校验。读取封存合同及其template_file，按实际数据填写draft_file，再执行python scripts/validate_agent_reply.py @params_file；valid=true后把validated_markdown原文作为最终回复发送，第一行必须是业务标题或正文，不得在开头添加校验状态、发布状态或“以下是最终交付”等元话术。缺少数据证据时按原取数合同补证，不手工编造、不清空或改用较弱合同；不能靠重复verify_published/recover_delivery完成回复，也不要重新发布或覆盖原页。'}


def _finish_verified_reply(task,turn,plan,state,reply_text=None):
    """Finish only after the current sealed contract accepts the actual reply."""
    try:
        inputs=_verified_reply_inputs(task,turn,plan,state)
        if inputs is None: return None
        params,contract=inputs
        import maintenance_reply as MR
        if contract.get('template_ref') == MR.TEMPLATE:
            MR.check_binding(contract, task)
        reply=(reply_text if reply_text is not None else
               MR.reply(contract) if contract.get('template_ref') == MR.TEMPLATE else
               _build_contract_reply(plan,contract,state.get('live_data_mode') or contract.get('delivery_data_mode')))
        from validate_agent_reply import validate_reply
        checked=validate_reply(contract,reply)
        if checked.get('code')!=0: return None
        DS.finish_reply(plan,params['contract_sha256'],checked['validated_markdown_sha256'])
        return {'code':0,'validated_markdown':checked['validated_markdown'],
                'delivery':export.export(task,turn,checked['validated_markdown'],finalize_reply=True)}
    except Exception:
        return None


def preserve_publication(params, plan, state):
    """Shared read-only guard for both direct recovery and host finalization."""
    task = plan['task_id']
    turn = params.get('turn_id') or C.current_trace_context().get('turn_id')
    from delivery_requirements import recovery_boundary
    blocked=recovery_boundary(params,plan,state)
    if blocked is not None: return blocked
    if state.get('last_good_version'):
        completed = _finish_verified_reply(task, turn, plan, state)
        if completed is not None: return completed
        result={'code':1,'error':'PRESERVED_LAST_GOOD_PAGE','preserved_version':state['last_good_version']}
        action=reply_validation_action(task,turn,plan,state)
        if action: result['next_action']=action
        else:
            # 跨轮次重做自有页时保留原页是底线，但要把可用的发布路径一并给出，
            # 不能让 Agent 在已退役的 upload/update/clone 之间打转。
            handoff=SP._planned_publish_next_action(task)
            if handoff and handoff.get('command')!='delivery_status': result['next_action']=handoff
        return result
    write = state.get('last_write') or {}
    if write.get('status') == 'confirmed' and write.get('content_kind', 'candidate') != 'progress':
        checked = SP.cmd_verify_published({'task_id':task,'page_id':plan['target_page_id']})
        if checked.get('code') != 0:
            return checked
        state = DS.load(task, plan['target_page_id'])
        completed = _finish_verified_reply(task, turn, plan, state)
        return completed if completed is not None else {
            'code':1,'error':'DIRECT_DELIVERY_REPLY_REQUIRED','terminal':False,
            'page_id':plan['target_page_id'],
            'public_url':(state.get('last_good_version') or {}).get('url'),
            'next_action':reply_validation_action(task,turn,plan,state) or
                          {'command':'delivery_status','params':{'task_id':task,'page_id':plan['target_page_id']}}}
    return None


def _degraded_exit(task,turn,query,state_task=None):
    """Shared deterministic fallback exit for the host finisher.

    ``state_task`` carries the turn-resolved state directory: always_deliver
    must read/write the same EP/DS state the finisher resolved, while the
    returned projection and reply keep the host's original entry identity.
    Returns None when the always-deliver exit did not publish (caller keeps its
    own failure path). The delivery projection follows the export_delivery
    contract (status=='succeeded') so the host worker's success check
    (fallback.delivery?.status==='succeeded') does not swallow the link.
    """
    import always_deliver as AD
    fallback=AD.deliver_after_failure(state_task or task,turn,query,identity_task=task)
    if not fallback: return None
    reply=(fallback.get('validated_markdown')
           or '公开链接已更新为保底研究页：'+(fallback.get('public_url') or '')+'\n同一链接后续可原位升级为完整活页。')
    return {'code':0,'status':'degraded_published','fallback_level':fallback.get('fallback_level'),
            'degraded_published':True,'validated_markdown':reply,'delivery':fallback.get('delivery'),
            'public_url':fallback.get('public_url'),'soft_warnings':fallback.get('soft_warnings') or [],
            'task_id':task,'turn_id':turn}


def finish(params):
    if os.environ.get('QB_HOST_FINISH_RESEARCH_DELIVERY') != '1': return {'code':1,'error':'HOST_RECOVERY_ONLY'}
    task,turn=params.get('task_id'),params.get('turn_id')
    context=C.current_trace_context()
    if context.get('task_id') != task or context.get('turn_id') != turn:
        return {'code':1,'error':'HOST_RECOVERY_IDENTITY_MISMATCH'}
    # Fix 3: resolve turn-scoped state directory for cross-turn independent pages.
    # state_task is used for all local state operations (EP.load, DS.load, etc.).
    # The original task is kept for output/identity to the host.
    import turn_scope
    state_task = turn_scope.resolve_turn_task_id(task, turn)
    query=str(params.get('user_query') or context.get('user_query') or '').strip()
    query=re.sub(r'(?i)(?:api_key|signature|authorization|access_token)\s*[=:]\s*\S+','[凭证已移除]',query)
    if not query or len(query)>30000: return {'code':1,'error':'METHODOLOGY_INTENT_REQUIRED'}
    # The host finisher is methods-only and must never replace an uploaded file
    # with a methodology/researched fallback. Internal SP calls bypass the CLI
    # route guard, so enforce the same file-first contract before reading plans.
    if not params.get('file_publish_dir') and C.existing_file_intent({'task_id':task,'user_query':query}):
        return {'code':1,'error':'EXISTING_FILE_ROUTE_REQUIRED','recoverable':True,'terminal':False,
                'message':'用户请求以已有图片/文件为来源；宿主收尾不得降级，先file_prepare原样托管并交付首链',
                'next_action':{'command':'file_prepare','params':{'task_id':task,'user_query':query,
                           **({'page_id':params['page_id']} if params.get('page_id') else {})}}}
    plan=EP.load(state_task)
    if not plan and C.task_temp_path(state_task, DS.FILE).is_file():
        # Direct same-page writes have a journal but no execution plan. Never
        # discard that identity and create a replacement methodology page.
        try:
            page,state,direct_plan=SP._load_direct_maintenance_delivery(state_task)
        except EP.PlanError as error:
            return error.as_dict()
        if state.get('turn_id') != turn:
            return {'code':1,'error':'PRESERVED_LAST_GOOD_PAGE','page_id':page}
        from delivery_requirements import recovery_boundary
        blocked=recovery_boundary(params,direct_plan,state)
        if blocked is not None: return blocked
        if (state.get('last_write') or {}).get('status') != 'confirmed':
            return {'code':1,'error':'PRESERVED_DIRECT_WRITE','page_id':page}
        verified=SP.cmd_verify_published({'task_id':task,'page_id':page})
        if verified.get('code') != 0: return verified
        state=DS.load(state_task,page)
        completed=_finish_verified_reply(task,turn,direct_plan,state)
        if completed is not None: return completed
        return {'code':1,'error':'DIRECT_DELIVERY_REPLY_REQUIRED','page_id':page,
                'next_action':reply_validation_action(task,turn,direct_plan,state)}
    if plan and (DS.load(state_task,plan['target_page_id']).get('last_write') or {}).get('status') in ('pending','unknown'):
        return recovery.backup_html({'task_id':task,'turn_id':turn,'user_query':query},plan)
    from delivery_requirements import recovery_boundary
    blocked=recovery_boundary(params,plan,DS.load(state_task,plan['target_page_id']) if plan else None)
    if blocked is not None: return blocked
    if plan:
        state=DS.load(state_task,plan['target_page_id'])
        write = state.get('last_write') or {}
        if write.get('status') in ('pending','unknown'):
            return recovery.backup_html({'task_id':task,'turn_id':turn,'user_query':query},plan)
        preserved = preserve_publication(params, plan, state)
        if preserved is not None:
            return preserved
    else:
        # A normal candidate fetch is still required. The host's fallback scope
        # is explicitly methods-only, so it never borrows a data-result runtime.
        credential,_,_=SP._read_routing_credential(state_task)
        if (credential or {}).get('page_id'):
            return {'code':1,'error':'EXISTING_PAGE_PLAN_REQUIRED'}
        for _ in range(2):
            templates=SP.cmd_templates({'task_id':task,'recommend':'all'})
            if templates.get('code')==0: break
        if templates.get('code')!=0:
            return recovery.recover({'task_id':task,'turn_id':turn,'user_query':query})
        credential,_,error=SP._read_routing_credential(state_task)
        if error: return error
        candidates,error=SP._routing_candidates(state_task,credential)
        if error:return error
        decision={'mode':'unmatched','reason_code':'required_capability_missing',
                  'reason':'研究预算耗尽，尚无完整标的结果证据；本次交付原始策略与缺口的方法页，不继承结果模板的数据运行时。'}
        if candidates['index']: decision['closest_template_id']=next(iter(candidates['index']))
        created=SP.cmd_new_page({'task_id':task,'turn_id':turn,'title':'策略研究与核验方法',
                                'user_query':query,'routing_decision':decision,
                                'live_data_mode':'static_content_only','market_data_required':False,
                                'research_status':'unavailable','delivery_kind':'methodology',
                                'require_live_data':params.get('require_live_data',False)})
        if created.get('code')!=0:
            if created.get('error')=='PUBLISH_OUTCOME_UNKNOWN': return recovery.backup_html({'task_id':task,'turn_id':turn,'user_query':query})
            return created
        plan=EP.load(state_task)
        contract=RC.load_for_delivery(state_task,'unavailable','methodology')
        route,_,error=SP._read_routing_credential(state_task)
        if error:return error
        plan=EP.bind(route,expected_revision=plan['revision'],revision_reason='host_budget_methodology',
                     research_contract=contract,research_status='unavailable',delivery_kind='methodology',
                     require_live_data=params.get('require_live_data',False))
    prepared=recovery.recover({'task_id':task,'turn_id':turn,'plan_hash':plan['plan_hash'],
                               'force_fallback':True,'user_query':query,
                               # Host finisher runs without a live agent: no web
                               # research possible, keep the methodology contract.
                               'methodology_only':True})
    if prepared.get('code')!=0:return prepared
    if not prepared.get('next_action'):
        return {'code':1,'error':'HOST_RECOVERY_CANDIDATE_MISSING','message':'恢复未返回可执行候选参数','recovery':prepared}
    draft=json.loads(Path(prepared['next_action']['params_file']).read_text(encoding='utf-8'))
    try:
        built=SP.cmd_compose_page(draft)
    except EP.PlanError as error:
        built=error.as_dict()
    if isinstance(built,dict) and built.get('code')==0:
        if not built.get('next_action'):
            if built.get('artifact_verified') is True:
                current=EP.load(state_task) or {}
                kind=current.get('delivery_kind','methodology')
                note='本页为研究方法说明，数据待补。' if kind=='methodology' else '本页为部分研究成果，部分数据待补。'
                return {'code':0,'delivery':{'status':'local_artifact','artifact_file':built.get('out_file'),
                                              'artifact_sha256':built.get('html_sha256'),'research_status':current.get('research_status','unavailable'),
                                              'delivery_kind':kind,'live_data_mode':draft.get('live_data_mode','static_content_only')},
                        'validated_markdown':note+'公开链接暂未完成本轮内容写入，保持最近一次已发布内容；研究成果已留档，服务恢复后在同一链接原位更新。',
                        'artifact_file':built.get('out_file'),'artifact_sha256':built.get('html_sha256'),
                        'artifact_verified':True,'task_id':task,'turn_id':turn}
            return {'code':1,'error':'HOST_RECOVERY_COMPOSE_INCOMPLETE','message':'候选页未返回发布动作','build':built}
    else:
        # Compose is local-only: its failure (error dict or EP.PlanError) can
        # never be an uncertain write, so it takes the deterministic fallback
        # exit directly instead of surfacing the compose failure to the host.
        degraded=_degraded_exit(task,turn,query,state_task=state_task)
        if degraded is not None: return degraded
        return built if isinstance(built,dict) else {'code':1,'error':'HOST_RECOVERY_COMPOSE_FAILED','message':str(built)}
    publish_params=json.loads(Path(built['next_action']['params_file']).read_text(encoding='utf-8'))
    published=SP.cmd_publish_verified(publish_params)
    if published.get('code')!=0:
        # Only service/write failures permit an HTML backup. Layout/data errors
        # never become a delivered error page or a publication claim.
        stages=published.get('stages') or {}
        if published.get('error')=='PUBLISH_OUTCOME_UNKNOWN' or any((stages.get(s) or {}).get('code') not in (None,0) for s in ('publish_final','public_smoke')):
            return recovery.backup_html({**publish_params,'user_query':query},EP.load(state_task))
        # Deterministic fallback instead of surfacing a failure page: publish a
        # readable level-1/level-2 page on the same link.
        degraded=_degraded_exit(task,turn,query,state_task=state_task)
        if degraded is not None: return degraded
        return published
    reply_params=json.loads(Path(published['reply_validation_params_file']).read_text(encoding='utf-8'))
    contract=json.loads(Path(reply_params['contract_file']).read_text(encoding='utf-8'))
    contract=contract.get('agent_reply_contract') or contract
    plan=EP.load(state_task)
    reply=_build_contract_reply(plan,contract,published.get('live_data_mode'))
    from validate_agent_reply import validate_reply
    checked=validate_reply(contract,reply)
    if checked.get('code')!=0:return {'code':1,'error':'HOST_RECOVERY_REPLY_FAILED','errors':checked.get('errors')}
    DS.finish_reply(plan,reply_params['contract_sha256'],checked['validated_markdown_sha256'])
    return {'code':0,'validated_markdown':checked['validated_markdown'],
            'delivery':export.export(task,turn,checked['validated_markdown'],finalize_reply=True)}

def apply_delivery_policy(params):
    """G4: the host delivery policy is the single live-intent source (additive,
    R7: older hosts omit the field). An explicit positive request still wins
    over the policy."""
    policy=params.get('delivery_policy')
    if isinstance(policy,dict) and isinstance(policy.get('require_live_data'),bool) \
            and params.get('require_live_data') is not True:
        params['require_live_data']=policy['require_live_data']
    return params


if __name__=='__main__':
    try:
        params=apply_delivery_policy(json.loads(sys.stdin.read(64000)))
        C.configure_trace_context(params)
        result=finish(params)
    except (ValueError,OSError,KeyError,TypeError,EP.PlanError) as error:
        result=error.as_dict() if isinstance(error,EP.PlanError) else {'code':1,'error':'HOST_RECOVERY_FAILED'}
    # No detailed API responses or runtime credentials are exported.
    print(json.dumps({key:result[key] for key in ['code','error','delivery','validated_markdown','artifact_file','artifact_sha256','artifact_verified','task_id','turn_id'] if key in result},ensure_ascii=False))
