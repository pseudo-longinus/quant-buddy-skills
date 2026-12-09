"""Deterministic presentation presets, applied before candidate hashes are frozen."""
import argparse
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re

import page_blocks as PB

LABELS = {'financial_terminal': '金融软件风格', 'research_report': '研报风格'}
ROOT = 'data-qb-page-style'
SHEET = 'data-qb-page-style-sheet'
# Version 1 is immutable: downloaded and restored versions must remain readable.
ASSETS = Path(__file__).resolve().parent.parent / 'assets'
REVISIONS = {'financial_terminal': ('v1', 'v2'), 'research_report': ('v1',)}


class StyleError(ValueError):
    pass


class _Document(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.text = text
        self.lines = [0] + [m.end() for m in re.finditer('\n', text)]
        self.root = None
        self.head_end = None
        self.sheets = []
        self.style_start = None
        self.in_head = False
        self.in_body = False
        self.feed(text)
        self.close()

    def source_offset(self):
        row, col = self.getpos()
        return self.lines[row - 1] + col

    def handle_starttag(self, tag, attrs):
        if tag == 'html' and self.root is None and not (self.in_head or self.in_body):
            self.root = (self.source_offset(), self.get_starttag_text(), attrs)
        if tag == 'head' and not self.in_body:
            self.in_head = True
        if tag == 'body':
            self.in_body = True
        if tag == 'style' and any(k == SHEET for k, _ in attrs):
            if not self.in_head or self.in_body:
                raise StyleError('预设风格样式必须在 HTML head 内')
            self.style_start = self.source_offset()

    def handle_endtag(self, tag):
        if tag == 'head' and self.in_head:
            self.in_head = False
            self.head_end = self.source_offset()
        if tag == 'style' and self.style_start is not None:
            self.sheets.append((self.style_start, self.text.index('>', self.source_offset()) + 1))
            self.style_start = None


def host_style():
    value = os.environ.get('QB_HOST_PAGE_STYLE')
    return value if value in LABELS else None


def selected_style(params):
    return params.get('page_style') or (host_style() if params.get('page_style_override') != 'custom' else None)


def latest(style):
    if not isinstance(style, str) or style not in REVISIONS:
        raise StyleError('风格仅支持 financial_terminal 或 research_report')
    return style, REVISIONS[style][-1]


def _style_tag(style, revision):
    if revision not in REVISIONS[style]:
        raise StyleError('未知的预设样式版本')
    css = (ASSETS / f'page-style-{revision}' / (style + '.css')).read_text(encoding='utf-8').rstrip()
    return f'<style {SHEET}="{revision}">\n{css}\n</style>'


def _read(html):
    doc = _Document(html)
    root_attrs = doc.root[2] if doc.root else []
    markers = [value for key, value in root_attrs if key == ROOT]
    if not markers and not doc.sheets and doc.style_start is None:
        return doc, None
    if (len(markers) != 1 or markers[0] not in LABELS or len(doc.sheets) != 1 or doc.style_start is not None):
        raise StyleError('风格标记须与唯一一份预设样式配套')
    start, end = doc.sheets[0]
    sheet = html[start:end].replace('\r\n', '\n')
    for revision in REVISIONS[markers[0]]:
        if sheet == _style_tag(markers[0], revision):
            return doc, (markers[0], revision)
    raise StyleError('预设样式已被修改或版本未知，请重新使用 page_style.py 准备候选')


def inspect_preset(html):
    return _read(html)[1]


def inspect(html):
    preset = inspect_preset(html)
    return preset[0] if preset else None


def apply(html, style, *, revision=None):
    """Transform only the root marker and owned stylesheet; all body bytes stay intact."""
    style, current_latest = latest(style)
    revision = current_latest if revision is None else revision
    doc, current = _read(html)
    if not doc.root or doc.head_end is None:
        raise StyleError('需要带 html 根标签及 head 结束标签的完整文档')
    root_at, root_tag, attrs = doc.root
    declared = [v for k, v in attrs if k == 'data-qb-page-blocks']
    if declared and declared != ['1']:
        raise StyleError('HTML 区块协议声明无效')
    next_root = root_tag
    if current:
        # Replace only this attribute, without formatting or reserializing the rest.
        attr = re.compile(r"""(\sdata-qb-page-style\s*=\s*)(?:"[^"]*"|'[^']*'|[^\s>]+)""", re.I)
        # Generated markers are appended to the root tag. Verify the resulting
        # document after replacement, so text in another attribute cannot win.
        next_root = attr.sub(lambda m: f'{m[1]}"{style}"', root_tag, count=1)
    else:
        next_root = next_root[:-1] + f' {ROOT}="{style}">'
    if not declared:
        next_root = next_root[:-1] + ' data-qb-page-blocks="1">'
    start, end = doc.sheets[0] if current else (doc.head_end, doc.head_end)
    if start < root_at + len(root_tag):
        raise StyleError('预设样式在无效文档位置')
    result = (html[:root_at] + next_root + html[root_at + len(root_tag):start]
              + _style_tag(style, revision) + html[end:])
    if inspect_preset(result) != (style, revision) or PB.inspect(result) is None:
        raise StyleError('预设风格要求完整的语义区块')
    return result


def validate_candidate(html, *, expected=None, revision=None):
    if expected is not None and (not isinstance(expected, str) or expected not in LABELS):
        raise StyleError('风格仅支持 financial_terminal 或 research_report')
    normalized = html.lower()
    if not (expected or ROOT in normalized or SHEET in normalized):
        return None
    preset = inspect_preset(html)
    style = preset[0] if preset else None
    if expected and (style != expected or (revision is not None and preset != (expected, revision))):
        label = LABELS[expected] + (f'（{revision}）' if revision else '')
        raise StyleError(f'候选须使用{label}。先使用 page_style.py 或 Compose 准备候选，再验收发布。')
    if style and PB.inspect(html) is None:
        raise StyleError('预设风格要求完整的语义区块')
    return style


def main():
    parser = argparse.ArgumentParser(description='给本地活页候选套用受控预设；只写新的输出文件。')
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--style', choices=LABELS)
    args = parser.parse_args()
    try:
        document = args.source.read_bytes().decode('utf-8')
        chosen = args.style or host_style()
        preset = latest(chosen) if chosen else inspect_preset(document)
        if preset is None:
            raise StyleError('请选择要应用的预设风格')
        style, revision = preset
        result = apply(document, style, revision=revision)
        if args.output.exists():
            raise StyleError('输出文件已存在，请改用新输出文件名：' + str(args.output))
        with args.output.open('xb') as target:
            target.write(result.encode('utf-8'))
    except (OSError, StyleError, PB.BlockError, UnicodeError) as exc:
        print(json.dumps({'code': 1, 'error': 'PAGE_STYLE_INVALID', 'message': str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps({'code': 0, 'page_style': style, 'page_style_revision': revision, 'html_file': str(args.output)}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
