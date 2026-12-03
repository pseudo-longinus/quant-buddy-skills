"""Persist the version read for editing; never replace it during publication."""
import json
import hashlib
import re
import common as C
import execution_plan as EP


def _path(task,page):
    return C.task_temp_path(task,'receipts/edit-base-'+hashlib.sha256(page.encode()).hexdigest()[:20]+'.json',create_parent=True)


_UNOBSERVED = object()


def remember(task,page,version_id,*,page_style=_UNOBSERVED,page_style_revision=None):
    if task and page and version_id:
        record={'task_id':task,'page_id':page,'expected_current_version_id':version_id}
        path=_path(task,page)
        if page_style is _UNOBSERVED and path.is_file():
            previous=json.loads(path.read_text(encoding='utf-8'))
            if previous.get('expected_current_version_id') == version_id:
                page_style=previous.get('page_style')
                page_style_revision=previous.get('page_style_revision')
        if isinstance(page_style,str):
            record['page_style']=page_style
            record['page_style_revision']=page_style_revision or 'v1'
        EP.atomic_json(path,record)


def observed_preset(params):
    task=params.get('task_id') or C.current_trace_context().get('task_id')
    page=params.get('page_id')
    if not task or not page:
        return None
    path=_path(task,page)
    if not path.is_file():
        return None
    value=json.loads(path.read_text(encoding='utf-8'))
    if value.get('task_id')!=task or value.get('page_id')!=page:
        raise ValueError('PAGE_BASELINE_IDENTITY_CONFLICT')
    expected_version=params.get('expected_current_version_id')
    if expected_version and value['expected_current_version_id'] != expected_version:
        return None
    style=value.get('page_style')
    return (style,value.get('page_style_revision') or 'v1') if style else None


def observed_style(params):
    preset=observed_preset(params)
    return preset[0] if preset else None


def expected(params):
    if params.get('expected_current_version_id'):
        return params['expected_current_version_id']
    task=params.get('task_id') or C.current_trace_context().get('task_id')
    page=params.get('page_id')
    if not task or not page: return None
    path=_path(task,page)
    if not path.is_file(): return None
    value=json.loads(path.read_text(encoding='utf-8'))
    if value.get('task_id')!=task or value.get('page_id')!=page:
        raise ValueError('PAGE_BASELINE_IDENTITY_CONFLICT')
    return value['expected_current_version_id']


# Only reject clear lexical conflicts in an explicit request to edit one
# existing area. Semantic matches outside this grammar are handled by Agent.
_BLOCK_EDIT_REFERENCE = re.compile(
    r'(?:^|[。！？；\n])\s*(?:请\s*)?(?:把|将)\s*'
    r'([\u4e00-\u9fffA-Za-z0-9][\u4e00-\u9fffA-Za-z0-9 \t_-]{0,23}?)\s*'
    r'(?:的[ \t]*)?那(?:一)?(?:块|段|部分|个区块)\s*(?:[，,]\s*)?(?:改|修改|更新|重写|优化)'
)


def host_block_reference():
    """Use the current host turn only, never an edit command's query or history."""
    host = C.host_trace_context()
    if host and host.get('turn_id'):
        match = _BLOCK_EDIT_REFERENCE.search(host['user_query'])
        return match[1].strip() if match else None
    return None


def block_clarification(catalog, reference):
    if not catalog or not reference:
        return None
    needle = reference.casefold()
    exact = [b for b in catalog if needle in (b['id'].casefold(), b['title'].casefold())]
    matches = exact or [b for b in catalog if any(needle in b[key].casefold() for key in ('title', 'purpose'))]
    if len(matches) < 2:
        return None
    candidates = [{k: b[k] for k in ('id', 'title', 'purpose')} for b in matches]
    return EP.PlanError('BLOCK_EDIT_TARGET_AMBIGUOUS',
                        '本轮指代匹配到多个现有区块。请列出候选标题，请用户指明要改哪一块；本轮不要锁定、编辑或发布。',
                        block_candidates=candidates, next_action={'type': 'ask_user'})


def _block_scope_identity(task, page):
    context = C.current_trace_context()
    turn = context.get('turn_id')
    if not task or not turn or context.get('task_id') != task or not page:
        return None, None
    key = hashlib.sha256(f'{page}\n{turn}'.encode()).hexdigest()
    return turn, C.task_temp_path(task, f'receipts/block-edit-{key}.json')


def block_edit_scope(task, page):
    turn, path = _block_scope_identity(task, page)
    if path is None or not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        if (value.get('task_id'), value.get('page_id'), value.get('turn_id')) != (task, page, turn):
            raise ValueError('identity mismatch')
        if not all(isinstance(value.get(k), str) and value[k] for k in ('block_id', 'version_id', 'sha256')):
            raise ValueError('missing block scope')
    except (OSError, ValueError, AttributeError) as exc:
        raise EP.PlanError('BLOCK_EDIT_SCOPE_INVALID', '无法读取本轮区块修改范围，未写入') from exc
    return value


def select_block(task, page, version_id, sha256, block_id):
    turn, path = _block_scope_identity(task, page)
    if path is None or not version_id or not sha256:
        raise EP.PlanError('BLOCK_EDIT_BASE_REQUIRED', '定点修改需要当前任务、轮次和已校验的活页版本')
    value = {'task_id': task, 'page_id': page, 'turn_id': turn, 'version_id': version_id,
             'sha256': sha256, 'block_id': block_id}
    with EP.locked(task):
        previous = block_edit_scope(task, page)
        if previous and previous != value:
            raise EP.PlanError('BLOCK_EDIT_ALREADY_SELECTED', '本轮已锁定其他区块或版本；请用新一轮确认目标，未写入活页')
        if not previous:
            EP.atomic_json(path, value)
    return value
