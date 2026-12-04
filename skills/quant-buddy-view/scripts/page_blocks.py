"""Semantic blocks for opted-in WebAgent page edits."""
import hashlib
import re
from collections import Counter
from html.parser import HTMLParser


BLOCK_ID = re.compile(r'blk_[a-z0-9][a-z0-9_-]{0,59}', re.ASCII)
SEMANTIC_TAGS = {'section', 'article', 'aside'}
HEADINGS = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
INERT = {'head', 'template', 'script', 'style', 'noscript', 'textarea', 'svg', 'math'}
VOID = set('area base br col embed hr img input link meta param source track wbr'.split())


class BlockError(ValueError):
    pass


def _text(value):
    return ' '.join(value.split())


class _Document(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.html = html
        self.line_start = [0] + [m.end() for m in re.finditer('\n', html)]
        self.stack = []
        self.ids = Counter()
        self.blocks = []
        self.page_h1 = []
        self.enabled = False
        self.errors = []
        self.feed(html)
        self.close()

    def source_offset(self):
        line, col = self.getpos()
        return self.line_start[line - 1] + col

    def handle_starttag(self, tag, attrs):
        self.start(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self.start(tag, attrs, True)

    def start(self, tag, attrs, self_closing):
        a = dict(attrs)
        if tag == 'html' and not self.stack and a.get('data-qb-page-blocks') == '1':
            self.enabled = True
        parent = self.stack[-1] if self.stack else {}
        inert = parent.get('inert') or tag in INERT
        current_block = parent.get('block')
        heading = parent.get('heading')
        entry = {'tag': tag, 'inert': inert, 'block': current_block, 'heading': heading}
        if not parent.get('inert'):
            element_id = a.get('id') or ''
            if element_id:
                self.ids[element_id] += 1
            is_block_heading = (not inert and tag in HEADINGS and element_id
                                and ((current_block and element_id == current_block['label'])
                                     or (not current_block and tag == 'h1')))
            if is_block_heading:
                heading = {'id': element_id, 'text': []}
                if current_block:
                    current_block['headings'].append(heading)
                else:
                    self.page_h1.append(heading)
                entry['heading'] = heading
            elif element_id.startswith('blk_'):
                if (inert or self_closing or tag not in SEMANTIC_TAGS or not BLOCK_ID.fullmatch(element_id)
                        or current_block or len(a) != len(attrs)):
                    self.errors.append(
                        f'无效或嵌套的业务区块：{element_id[:64]}（仅顶级 section/article/aside 可用 blk_ 前缀，子容器请去掉 blk_ 前缀或提升为顶级区块）'
                    )
                else:
                    block = {'id': element_id, 'label': a.get('aria-labelledby') or '',
                             'purpose': _text(a.get('data-block-purpose') or ''), 'headings': [],
                             'tag': tag, 'offset': self.source_offset()}
                    self.blocks.append(block)
                    entry.update(block=block, own_block=block)
            elif not inert and tag in HEADINGS and element_id and (current_block or tag == 'h1'):
                heading = {'id': element_id, 'text': []}
                if current_block:
                    current_block['headings'].append(heading)
                else:
                    self.page_h1.append(heading)
                entry['heading'] = heading
        if tag not in VOID and not self_closing:
            self.stack.append(entry)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]['tag'] != tag:
                continue
            for item in self.stack[i + 1:]:
                if item.get('own_block'):
                    self.errors.append(f"区块缺少结束标签：{item['own_block']['id']}")
            block = self.stack[i].get('own_block')
            if block:
                end = self.html.find('>', self.source_offset())
                block['hash'] = hashlib.sha256(self.html[block['offset']:end + 1].encode()).hexdigest()
            del self.stack[i:]
            return

    def handle_data(self, value):
        if self.stack and not self.stack[-1]['inert'] and self.stack[-1]['heading'] is not None:
            self.stack[-1]['heading']['text'].append(value)


def inspect(html):
    """Return blocks in document order; None is a legacy page."""
    doc = _Document(html)
    if not doc.enabled:
        return None
    if doc.errors:
        raise BlockError(doc.errors[0])
    if not 1 <= len(doc.blocks) <= 48:
        raise BlockError('启用区块协议的页面须有 1 至 48 个业务区块')
    result = []
    for block in doc.blocks:
        label = block['label']
        title = next((_text(''.join(h['text'])) for h in block['headings'] if h['id'] == label), '')
        if not title and len(doc.page_h1) == 1 and doc.page_h1[0]['id'] == label:
            title = _text(''.join(doc.page_h1[0]['text']))
        if (doc.ids[block['id']] != 1 or doc.ids[label] != 1 or not 1 <= len(title) <= 50
                or not 1 <= len(block['purpose']) <= 120 or not block.get('hash')):
            raise BlockError(f"区块锚点重复、标题/用途无效或标签未闭合：{block['id']}")
        result.append({'id': block['id'], 'title': title, 'purpose': block['purpose'],
                       'sha256': block['hash']})
    return result


def validate_target_edit(previous, candidate, block_id):
    """A targeted update changes one existing block while preserving its anchor and position."""
    if not previous or not candidate or block_id not in {b['id'] for b in previous}:
        raise BlockError('找不到原区块或候选已移除有效区块契约；未写入')
    if [b['id'] for b in previous] != [b['id'] for b in candidate]:
        raise BlockError('定点修改须保留所有区块及原顺序；不能改编号、移动、追加或删块')
    changed = [a['id'] for a, b in zip(previous, candidate) if a['sha256'] != b['sha256']]
    if any(key != block_id for key in changed):
        raise BlockError('定点修改触及了其他区块；未写入')
    return bool(changed)


def compare(previous, candidate, *, style_note=''):
    """Describe verified structural changes; migration is not an addition."""
    if previous is None:
        return {'change_note': '；'.join(filter(None, [style_note, '为原有活页建立区块锚点'])), 'added_block_ids': [], 'updated_block_ids': [], 'removed_block_ids': []}
    old = {b['id']: b for b in previous}
    new = {b['id']: b for b in candidate}
    old_order = [key for key in old if key in new]
    new_order = [key for key in new if key in old]
    moved = {key for key, other in zip(new_order, old_order) if key != other}
    added, updated, removed = [], [], []
    notes = []
    for key, block in new.items():
        title = block['title']
        if key not in old:
            notes.append(f'新增「{title}」')
            added.append(key)
            continue
        before = old[key]
        if before['sha256'] == block['sha256'] and key not in moved:
            continue
        changes = []
        if before['title'] != title:
            changes.append(f'原名「{before["title"]}」')
        if before['purpose'] != block['purpose']:
            changes.append('调整用途')
        if key in moved:
            changes.append('调整位置')
        if not changes:
            changes.append('调整内容或呈现')
        notes.append(f'更新「{title}」（{"、".join(changes)}）')
        updated.append(key)
    for key, block in old.items():
        if key not in new:
            notes.append(f'移除「{block["title"]}」')
            removed.append(key)
    visible = [style_note] if style_note else []
    for i, note in enumerate(notes):
        suffix = f'；另有 {len(notes) - i - 1} 处区块变更' if i + 1 < len(notes) else ''
        if len('；'.join([*visible, note]) + suffix) > 200:
            visible.append(f'另有 {len(notes) - i} 处区块变更')
            break
        visible.append(note)
    return {'change_note': '；'.join(visible), 'added_block_ids': added,
            'updated_block_ids': updated, 'removed_block_ids': removed}
