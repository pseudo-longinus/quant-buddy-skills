"""Skill-only publication through the existing updateStaticPage API.

The journal prevents replay of uncertain writes; the server version precondition
protects the interval between reading and writing an existing page.
"""
import copy
import hashlib
import re
import urllib.parse
import common as C
import execution_plan as EP
import delivery_state as DS
import share_shell_contract as SSC

UPDATE_PATH = '/skill/updateStaticPage'
CONSISTENCY = 'local_journal_and_server_cas'
AUDIT_FIELDS = {'trace_evidence', 'user_query', 'expected_current_version_id'}
CHANGE_ASPECT_VALUES = frozenset({'content', 'data', 'layout', 'metadata'})
TAGS_PATH = '/skill/listPageTags'


def mutation_body(body):
    return {key: value for key, value in body.items() if key not in AUDIT_FIELDS}


def _fail(code, message, **details):
    return {'code': 1, 'error': code, 'message': message, **details}


def validate_change_aspect(body):
    value = body.get('change_aspect')
    if value is None or not str(value).strip():
        return None
    if str(value).strip() not in CHANGE_ASPECT_VALUES:
        return _fail('BAD_CHANGE_ASPECT',
                     'change_aspect 只接受 content / data / layout / metadata；不传则由服务端推断',
                     retryable=False)
    return None


def requested_scene_tags(body):
    value = body.get('scene_tags')
    if value is None:
        return []
    if isinstance(value, str):
        return [item.strip() for item in value.split(',') if item.strip()]
    if not isinstance(value, list):
        raise ValueError('scene_tags 必须是字符串、逗号分隔字符串或字符串数组')
    tags = []
    for item in value:
        if isinstance(item, str):
            token = item.strip()
        elif isinstance(item, dict):
            token = str(item.get('name') or item.get('tag_id') or '').strip()
        else:
            raise ValueError('scene_tags 数组元素必须是字符串或标签对象')
        if token:
            tags.append(token)
    return tags


def validate_scene_tags(body, endpoint, key):
    """Check scene tags against the server before observation or journal writes."""
    try:
        requested = requested_scene_tags(body)
    except ValueError as exc:
        return _fail('SCENE_TAG_INVALID', str(exc), retryable=False,
                     publish_phase='client_pre_write_validation', page_write_applied=False, retry_safe=True)
    if not requested:
        return None
    url = C.api_url(endpoint, TAGS_PATH) + '?' + urllib.parse.urlencode({'tag_type': 'scene'})
    response = C.http_json('GET', url, C.headers(key), timeout=30)
    if not isinstance(response, dict) or response.get('code') != 0 or not isinstance(response.get('list'), list):
        return _fail('SCENE_TAG_PREFLIGHT_FAILED', '无法读取服务端场景标签，发布前校验未完成',
                     retryable=True, server_error=response.get('error') if isinstance(response, dict) else None,
                     publish_phase='client_pre_write_validation', page_write_applied=False, retry_safe=False)
    allowed = set()
    for item in response['list']:
        if not isinstance(item, dict):
            continue
        for field in ('tag_id', 'name'):
            token = str(item.get(field) or '').strip()
            if token:
                allowed.add(token)
    missing = [tag for tag in requested if tag not in allowed]
    if missing:
        return _fail('SCENE_TAG_NOT_FOUND', '场景标签不存在（只能从已有场景标签中选）：' + '、'.join(missing),
                     retryable=False, missing_scene_tags=missing,
                     publish_phase='client_pre_write_validation', page_write_applied=False, retry_safe=True)
    return None


def _check_ack(plan, intent, result):
    remote = DS._remote(result)
    version = remote['version_no']
    if (result.get('code') != 0 or remote['page_id'] != plan['target_page_id']
            or not isinstance(version, int) or isinstance(version, bool)
            or version <= intent['base']['version_no']
            or not re.fullmatch(r'[a-f0-9]{64}', str(remote['sha256'] or ''))
            or not remote['url']):
        raise EP.PlanError('PUBLISH_ACK_INVALID', '现有更新接口未返回目标页的有效版本/哈希/链接；不能确认发布成功')


def write(plan, body, endpoint, key, observe, content_kind='candidate', read_only=False, *,
          prepare_block_edit=None, before_new_write=None):
    preview_error = SSC.public_preview_context_error(body.get('html') if isinstance(body, dict) else '')
    if preview_error:
        return {**preview_error, 'publish_phase': 'client_pre_write_validation', 'page_write_applied': False, 'retry_safe': True}
    invalid_aspect = validate_change_aspect(body)
    if invalid_aspect:
        return invalid_aspect
    invalid_tags = validate_scene_tags(body, endpoint, key)
    if invalid_tags:
        return invalid_tags
    try:
        with EP.locked(plan['task_id']):
            EP.require(plan['task_id'], page_id=body.get('page_id'), plan_hash=plan['plan_hash'])
            body = copy.deepcopy(body)
            observed = observe()
            if (not isinstance(observed, dict) or observed.get('code') not in (None, 0)
                    or observed.get('page_id') != plan['target_page_id']):
                return _fail('PUBLISH_VERSION_REQUIRED', '无法读取现有目标页面身份/版本；未写入')
            previous = DS.load(plan['task_id'], plan['target_page_id']).get('last_write') or {}
            if previous.get('status') in ('pending', 'unknown'):
                return _fail('PUBLISH_OUTCOME_UNKNOWN', '上次更新结果不确定；现有接口不能证明请求是否仍会执行，不自动重发或改用新任务绕过',
                             next_action={'command': 'delivery_status'}, write_consistency=CONSISTENCY)
            candidate_hash = hashlib.sha256(body['html'].encode('utf-8')).hexdigest()
            # A retry must use the note derived from the original edit base;
            # the now-current document is already the candidate, not its base.
            saved_edit = previous.get('block_edit') or {}
            if not read_only and DS.confirmed_style_write({'last_write': previous}, C.current_trace_context().get('turn_id')):
                return DS.style_recheck(plan['task_id'], plan['target_page_id'])
            same_document = (previous.get('status') == 'confirmed'
                             and previous.get('candidate_hash') == candidate_hash
                             and previous.get('plan_hash') == plan['plan_hash']
                             and previous.get('turn_id') == C.current_trace_context().get('turn_id')
                             and DS._remote(observed) == previous.get('remote'))
            if prepare_block_edit and same_document and saved_edit.get('change_note'):
                body['change_note'] = saved_edit['change_note']
            if read_only:
                remote = DS._remote(observed)
                confirmed = previous.get('remote') or {}
                if (previous.get('status') != 'confirmed' or previous.get('candidate_hash') != candidate_hash
                        or previous.get('request_body_sha256') != EP.digest(mutation_body(body))
                        or remote.get('version_no') != confirmed.get('version_no') or remote.get('sha256') != confirmed.get('sha256')):
                    return _fail('PUBLISH_READBACK_CONFLICT', '只读复验不能更改候选、元数据或远端版本；未写入')
                result = previous.get('confirmed_result')
                if not result: return _fail('PUBLISH_RECEIPT_REQUIRED', '只读复验缺少已确认收据')
                _check_ack(plan, previous, result)
                return {**result, 'reused_existing_version': True, 'write_consistency': CONSISTENCY}
            import page_baseline
            expected = page_baseline.expected({**body,'task_id':plan['task_id']})
            current = observed.get('current_version_id') or observed.get('version_id')
            block_edit = None
            same_confirmed = (previous.get('status') == 'confirmed'
                              and previous.get('candidate_hash') == candidate_hash
                              and previous.get('request_body_sha256') == EP.digest(mutation_body(body))
                              and DS._remote(observed) == previous.get('remote'))
            if not same_confirmed:
                if expected and expected != current:
                    return _fail('VERSION_CHANGED', '页面在编辑后已变化，停止写入；先读取新版本')
                if not (expected or current):
                    return _fail('PUBLISH_VERSION_REQUIRED', '缺少服务端版本ID，不能执行并发安全更新')
                body['expected_current_version_id'] = expected or current
                if before_new_write:
                    before_new_write(observed)
                if prepare_block_edit and expected and content_kind == 'candidate':
                    block_edit = prepare_block_edit(body, observed)
            prepared = DS.prepare_write(plan, candidate_hash, observed, request_body=mutation_body(body), content_kind=content_kind,
                                        **({'block_edit': block_edit} if block_edit else {}))
            if prepared.get('reuse_result'):
                result = previous.get('confirmed_result')
                if not result:
                    return _fail('PUBLISH_RECEIPT_REQUIRED', '缺少上次已确认的发布收据；不自动重复更新')
                _check_ack(plan, previous, result)
                return {**result, 'reused_existing_version': True, 'write_consistency': CONSISTENCY}
            intent = prepared['intent']
            # Preserve the original editing baseline in the actual server POST.
            try:
                result = C.http_json('POST', C.api_url(endpoint, UPDATE_PATH), C.headers(key), body, timeout=600)
            except (OSError, TimeoutError, ValueError):
                result = _fail('PUBLISH_OUTCOME_UNKNOWN', '更新请求未取得确定结果；保留现场且不自动重发')
            if not isinstance(result, dict):
                result = _fail('PUBLISH_RESPONSE_INVALID', '未取得结构化更新响应')
            if result.get('code') == 0:
                try:
                    _check_ack(plan, intent, result)
                except EP.PlanError as exc:
                    result = exc.as_dict()
            DS.record_write(plan, result, expected_idempotency_key=intent['idempotency_key'], content_kind=content_kind)
            if result.get('code') == 0:
                # 自身写入确认成功后才推进编辑基线（绝不在写前覆盖）：同轮第二次
                # 原位更新不再撞自己造出的 VERSION_CHANGED；外部并发变化仍在下一次
                # 写前被 expected != current 拦截。
                new_version_id = result.get('version_id') or result.get('current_version_id')
                if isinstance(new_version_id, str) and new_version_id.strip():
                    page_baseline.remember(plan['task_id'], plan['target_page_id'], new_version_id.strip())
            return {**result, 'reused_existing_version': False, 'write_consistency': CONSISTENCY}
    except EP.PlanError as exc:
        return exc.as_dict()
    except (OSError, ValueError, KeyError, TypeError):
        return _fail('PUBLISH_JOURNAL_INVALID', '本地发布日志或版本证据不完整；保留状态并停止写入')


def verify_current(plan, published, observed, browser_evidence=None):
    if (observed.get('page_id') != plan['target_page_id']
            or DS._remote(observed)['version_no'] != DS._remote(published)['version_no']
            or observed.get('sha256') != published.get('sha256')):
        return _fail('PUBLISH_VERSION_CHANGED', '公开验收期间页面版本变化，不能确认当前交付')
    if browser_evidence is not None:
        viewports = (browser_evidence.get('browser') or {}).get('viewports') or []
        if not viewports or any(view.get('document_sha256') != published.get('sha256') for view in viewports):
            return _fail('PUBLIC_DOCUMENT_MISMATCH', '浏览器实际主文档字节不是已发布版本，不能用后台metadata代替公网验证')
    return {'code': 0, 'version_no': DS._remote(observed)['version_no'], 'sha256': observed.get('sha256'),
            'write_consistency': CONSISTENCY}
