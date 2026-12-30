# -*- coding: utf-8 -*-
"""路线A（Stitch 级 Design System + 轻量语义 HTML）编排器。

最后一步 UI 设计只需要写 0 行 CSS / 0 行 JS 的干净语义 HTML（.qbe-* 结构 +
data-qbe-* 数据引用），由本模块负责全部"脏活累活"：

1. 安全清洗：删除 ``<script>`` / ``on*`` 事件属性 / ``<style>`` / iframe 等容器、
   白名单外标签与属性；``style`` 属性仅放行 ``width:N%``（供 .qbe-bar-fill 进度条）。
2. SSR Sparkline：``[data-qbe-spark="1,2,3"]`` 直接展开为内联 <svg> 迷你走势线
   （离线快照与无 JS 也可锐利展示，绝不实例化 ECharts）。
3. 长表 Top10 折叠：>10 行的 .qbe-table 自动注入 hidden 属性、"展开全部 N 条"
   按钮 [data-qbe-table-toggle] 与行数计数器（运行时接管交互）。
4. 平台证据契约：给 .qbe-kpi 注入 data-qb-metric、给 .qbe-chart 注入
   data-qb-chart / data-qb-chart-evidence（对齐 verify_page.mjs 验收口径）。
5. 单文件自包含组装：内联 editorial-ds.css + editorial-runtime.js + OSS ECharts
   双源引导（assets/echarts-loader.js，经 chart_dependency.runtime_source）+
   官网 ShareShell 兼容静态外框（qb-head 回退头 / qb-footer，无 iframe 依赖）。
6. 正式管线 compile_editorial_fragment()：同一套清洗/装饰/校验产出标准中间业务
   片段，交 compile_bespoke_page 装配正式官网 ShareShell（页头/收藏/分享海报/
   更新活页/页尾 + QB_DATA_KERNEL + window.__QB_CREDENTIALS__ + QBShareShell.init
   守护），走 prepare_bespoke → ship_bespoke 主链路（compose_editorial_page 保留
   为静态预览模式，100% 向下兼容）。

运行：
    python quant-buddy-view/scripts/editorial_composer.py \
        --body page_body.html --data page_data.json \
        --title "页面标题" --out out/preview.html --mood precision-light --as-of 2026-12-29
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from html import escape
from html.parser import HTMLParser
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import chart_dependency  # noqa: E402  复用 OSS ECharts 双源运行时装配

ASSETS = SKILL_ROOT / "assets"
MOODS = ("precision-light", "warm-paper", "terminal-dark")
DEFAULT_FOLD = 10

# ── 白名单契约 ──────────────────────────────────────────────
_ALLOWED_TAGS = frozenset({
    "section", "div", "header", "footer", "article", "aside",
    "p", "span", "strong", "em", "b", "i", "small", "br", "hr",
    "h1", "h2", "h3", "h4", "ul", "ol", "li",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption",
    "figure", "figcaption", "time",
    "svg", "g", "polyline", "circle", "line", "rect", "path", "text",
})
_VOID_TAGS = frozenset({"br", "hr"})
# 命中即连同内容整体丢弃（防把脚本内容当正文漏出）
_DROP_WITH_CONTENT = frozenset({"script", "style", "iframe", "object", "embed", "template", "noscript"})
_GLOBAL_ATTRS = frozenset({"class", "id", "hidden", "title", "role", "scope", "colspan", "rowspan"})
_SVG_ATTRS = frozenset({
    "viewbox", "preserveaspectratio", "xmlns", "points", "cx", "cy", "r", "rx", "ry",
    "x", "y", "x1", "x2", "y1", "y2", "d", "fill", "stroke", "stroke-width",
    "stroke-dasharray", "stroke-linecap", "stroke-linejoin", "fill-opacity",
    "stroke-opacity", "opacity", "transform", "font-size", "font-family",
    "font-weight", "text-anchor", "width", "height", "dominant-baseline",
})
_ATTR_CASE_FIX = {"viewbox": "viewBox", "preserveaspectratio": "preserveAspectRatio"}
_BAR_WIDTH_RE = re.compile(r"^width\s*:\s*-?\d+(?:\.\d+)?%\s*;?$", re.I)
_DATA_ATTR_RE = re.compile(r"^(data-[a-z0-9_-]+)$", re.I)
_ARIA_ATTR_RE = re.compile(r"^aria-[a-z]+$", re.I)
_SPARK_ATTR = "data-qbe-spark"


def _attr_allowed(tag: str, name: str) -> bool:
    n = name.lower()
    if n in _GLOBAL_ATTRS or n in _SVG_ATTRS:
        return True
    if _DATA_ATTR_RE.match(n) or _ARIA_ATTR_RE.match(n):
        return True
    return False


def _parse_spark_values(raw: str):
    vals = []
    for piece in str(raw or "").replace(" ", "").split(","):
        try:
            vals.append(float(piece))
        except ValueError:
            return None
    return vals if len(vals) >= 2 else None


def _spark_svg(values, cls: str = "") -> str:
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1.0
    n = len(values)
    pts = []
    for i, v in enumerate(values):
        x = (i / (n - 1)) * 56 + 2
        y = 18 - ((v - lo) / span) * 14
        pts.append(f"{x:.1f},{y:.1f}")
    lx, ly = pts[-1].split(",")
    klass = "qbe-spark-svg" + (f" {cls}" if cls else "")
    return (f'<svg class="{klass}" viewBox="0 0 60 22" aria-hidden="true">'
            f'<polyline fill="none" stroke="currentColor" stroke-width="1.5" points="{" ".join(pts)}"/>'
            f'<circle cx="{lx}" cy="{ly}" r="2" fill="currentColor"/></svg>')


class _Sanitizer(HTMLParser):
    """白名单重建式清洗：只输出允许的标签/属性，其他一律丢弃。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.stack: list[str] = []
        self.sparks = 0
        self.dropped: dict[str, int] = {}
        self._drop_tag: str | None = None
        self._drop_depth = 0
        self._spark_tag: str | None = None
        self._spark_depth = 0

    # -- helpers --
    def _emit_attrs(self, attrs) -> str:
        parts = []
        for name, value in attrs:
            low = name.lower()
            if low == "style":
                # 仅放行进度条 width:N%（白名单已在 _filtered_attrs 处理，这里再防一道）
                if not _BAR_WIDTH_RE.match(value or ""):
                    continue
            elif not _attr_allowed(self._cur_tag, low):
                continue
            if value is None:
                parts.append(low)
            else:
                name_out = _ATTR_CASE_FIX.get(low, low)
                parts.append(f'{name_out}="{escape(value, quote=True)}"')
        return (" " + " ".join(parts)) if parts else ""

    def _filtered_attrs(self, tag: str, attrs):
        self._cur_tag = tag
        kept = []
        for name, value in attrs:
            low = name.lower()
            if low == "style":
                if _BAR_WIDTH_RE.match(value or ""):
                    kept.append(("style", value))
                continue
            if low == _SPARK_ATTR:
                kept.append((low, value))
                continue
            if _attr_allowed(tag, low):
                kept.append((low, value))
        return kept

    # -- parser events --
    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if self._drop_tag is not None:
            if tag == self._drop_tag:
                self._drop_depth += 1
            elif tag not in _VOID_TAGS:
                self._drop_depth += 1
            return
        if self._spark_tag is not None:
            if tag not in _VOID_TAGS:
                self._spark_depth += 1
            return
        if tag in _DROP_WITH_CONTENT:
            self.dropped[tag] = self.dropped.get(tag, 0) + 1
            self._drop_tag, self._drop_depth = tag, 1
            return
        if tag not in _ALLOWED_TAGS:
            self.dropped[tag] = self.dropped.get(tag, 0) + 1
            return  # 丢标签保内容（a/button/form 等）
        kept = self._filtered_attrs(tag, attrs)
        spark_raw = None
        for name, value in kept:
            if name == _SPARK_ATTR:
                spark_raw = value
                break
        if spark_raw is not None:
            values = _parse_spark_values(spark_raw or "")
            if values is not None:
                cls = next((v for n, v in kept if n == "class"), "")
                self.out.append(_spark_svg(values, cls))
                self.sparks += 1
                if tag not in _VOID_TAGS:
                    self._spark_tag, self._spark_depth = tag, 1
                return
            kept = [(n, v) for n, v in kept if n != _SPARK_ATTR]  # 退化：非法值仅去属性
        self.out.append(f"<{tag}{self._emit_attrs(kept)}>")
        if tag not in _VOID_TAGS:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        if self._drop_tag is not None or self._spark_tag is not None:
            return
        if tag in _DROP_WITH_CONTENT or tag not in _ALLOWED_TAGS:
            self.dropped[tag] = self.dropped.get(tag, 0) + 1
            return
        kept = self._filtered_attrs(tag, attrs)
        spark_raw = next((v for n, v in kept if n == _SPARK_ATTR), None)
        if spark_raw is not None:
            values = _parse_spark_values(spark_raw or "")
            if values is not None:
                cls = next((v for n, v in kept if n == "class"), "")
                self.out.append(_spark_svg(values, cls))
                self.sparks += 1
                return
            kept = [(n, v) for n, v in kept if n != _SPARK_ATTR]
        self.out.append(f"<{tag}{self._emit_attrs(kept)}/>")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self._drop_tag is not None:
            if tag == self._drop_tag:
                self._drop_depth -= 1
                if self._drop_depth <= 0:
                    self._drop_tag = None
            elif self._drop_depth > 1:
                self._drop_depth -= 1
            return
        if self._spark_tag is not None:
            if tag == self._spark_tag:
                self._spark_depth -= 1
                if self._spark_depth <= 0:
                    self._spark_tag = None
            elif tag not in _VOID_TAGS:
                self._spark_depth -= 1
            return
        if tag in _DROP_WITH_CONTENT or tag not in _ALLOWED_TAGS or tag in _VOID_TAGS:
            return
        if tag in self.stack:
            while self.stack:
                top = self.stack.pop()
                self.out.append(f"</{top}>")
                if top == tag:
                    break
        # 栈中不存在的孤立闭合标签：静默丢弃

    def handle_data(self, data):
        if self._drop_tag is not None or self._spark_tag is not None:
            return
        if data:
            self.out.append(escape(data, quote=False))

    def handle_comment(self, data):  # 注释整体丢弃（防占位符/暗桩藏匿）
        return

    def handle_decl(self, decl):
        return

    def handle_pi(self, data):
        return

    def close(self):
        super().close()
        while self.stack:  # 补齐未闭合标签，保证输出良构
            self.out.append(f"</{self.stack.pop()}>")

    def result(self) -> str:
        return "".join(self.out)


def _classes_in(attrs) -> list[str]:
    for name, value in attrs:
        if name.lower() == "class" and value:
            return [c for c in re.split(r"\s+", value) if c]
    return []


class _Analyzer(HTMLParser):
    """一遍扫描：记录每张 .qbe-table 的行数与是否处于 .qbe-table-wrap 内。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[dict] = []
        self._stack: list[dict] = []
        self._wrap_seen = 0
        self._cur: dict | None = None
        self._tbody = 0

    def _push(self, tag, attrs):
        classes = _classes_in(attrs)
        info = {"tag": tag, "classes": classes}
        if tag == "div" and "qbe-table-wrap" in classes:
            self._wrap_seen += 1
            info["wrap_id"] = self._wrap_seen
        self._stack.append(info)

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        classes = _classes_in(attrs)
        if tag == "table" and "qbe-table" in classes and self._cur is None:
            wrap = next((e for e in reversed(self._stack) if "wrap_id" in e), None)
            self._cur = {"index": len(self.tables), "rows": 0, "wrap_id": wrap["wrap_id"] if wrap else None}
        elif tag == "tbody" and self._cur is not None:
            self._tbody += 1
        elif tag == "tr" and self._cur is not None and self._tbody:
            self._cur["rows"] += 1
        self._push(tag, attrs)

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == "tbody" and self._tbody:
            self._tbody -= 1
        if tag == "table" and self._cur is not None:
            self.tables.append(self._cur)
            self._cur = None
            self._tbody = 0
        while self._stack:
            top = self._stack.pop()
            if top["tag"] == tag:
                break


class _Decorator(HTMLParser):
    """第二遍重建：注入折叠属性、折叠脚注、平台证据属性、缺省滚动容器。"""

    def __init__(self, tables: list[dict]) -> None:
        super().__init__(convert_charrefs=True)
        self.tables = {t["index"]: t for t in tables}
        self.folded: list[dict] = []
        self.out: list[str] = []
        self._stack: list[dict] = []
        self._cur: dict | None = None
        self._tbody = 0
        self._row = 0
        self._pending_open = False  # 由本模块补开的 .qbe-table-wrap
        self._deferred_feet: list[dict] = []  # 折叠表已在 wrap 内闭合，foot 待 wrap 关闭时注入

    # -- emission helpers --
    @staticmethod
    def _attrs_to_str(attrs) -> str:
        parts = []
        for name, value in attrs:
            if value is None:
                parts.append(name)
            else:
                parts.append(f'{name}="{escape(value, quote=True)}"')
        return (" " + " ".join(parts)) if parts else ""

    @staticmethod
    def _merge_class(attrs, token) -> list[tuple]:
        out, has = [], False
        for name, value in attrs:
            if name.lower() == "class":
                has = True
                toks = [c for c in re.split(r"\s+", value or "") if c]
                if token not in toks:
                    toks.append(token)
                out.append(("class", " ".join(toks)))
            else:
                out.append((name, value))
        if not has:
            out.append(("class", token))
        return out

    @staticmethod
    def _set_attr(attrs, name, value) -> list[tuple]:
        out = [(n, v) for n, v in attrs if n.lower() != name]
        out.append((name, value))
        return out

    @staticmethod
    def _has_attr(attrs, name) -> bool:
        return any(n.lower() == name for n, _ in attrs)

    def _foot_html(self, table: dict) -> str:
        per = table["fold"]
        n = table["rows"]
        k = min(per, n)
        return (f'<div class="qbe-panel-foot qbe-table-foot">'
                f'<span class="qbe-table-note" data-qbe-row-counter>显示前 {k} 条 / 共 {n} 条</span>'
                f'<button type="button" class="qbe-toggle" data-qbe-table-toggle '
                f'data-label-expand="展开全部 {n} 条" data-label-collapse="收起至前 {k} 条">'
                f'展开全部 {n} 条</button></div>')

    # -- parser events --
    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        classes = _classes_in(attrs)
        attrs = [(n.lower(), v) for n, v in attrs]

        if tag == "table" and "qbe-table" in classes:
            pending = [t for t in self.tables.values() if not t.get("seen")]
            info = pending[0] if pending else None
            if info is not None:
                info["seen"] = True
                self._cur = info
                self._row = 0
                if info["rows"] > DEFAULT_FOLD:
                    info["fold"] = DEFAULT_FOLD
                    self.folded.append({"rows": info["rows"], "keep": DEFAULT_FOLD,
                                        "wrapped": info["wrap_id"] is not None})
                    attrs = self._set_attr(attrs, "data-qbe-collapsible", str(DEFAULT_FOLD))
                if not self._stack_has_wrap():
                    self.out.append('<div class="qbe-table-wrap">')
                    self._pending_open = True
        elif tag == "tbody" and self._cur is not None:
            self._tbody += 1
        elif tag == "tr" and self._cur is not None and self._tbody:
            self._row += 1
            if self._cur.get("fold") and self._row > self._cur["fold"]:
                attrs = self._merge_class(attrs, "qbe-row-extra")
                if not self._has_attr(attrs, "hidden"):
                    attrs.append(("hidden", None))
                attrs = self._set_attr(attrs, "data-qbe-extra", "1")
        elif tag == "div" and "qbe-kpi" in classes and not self._has_attr(attrs, "data-qb-metric"):
            attrs = self._set_attr(attrs, "data-qb-metric", "")
        elif tag == "div" and "qbe-chart" in classes:
            if not self._has_attr(attrs, "data-qb-chart"):
                attrs = self._set_attr(attrs, "data-qb-chart", "")
            if not self._has_attr(attrs, "data-qb-chart-evidence"):
                attrs = self._set_attr(attrs, "data-qb-chart-evidence", "")

        self.out.append(f"<{tag}{self._attrs_to_str(attrs)}>")
        if tag not in _VOID_TAGS:
            entry = {"tag": tag, "classes": classes}
            if tag == "div" and "qbe-table-wrap" in classes:
                entry["wrap_id"] = self._stack_count_wrap() + 1
            self._stack.append(entry)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        tag = tag.lower()
        if tag not in _VOID_TAGS:
            self.handle_endtag(tag)

    def _stack_has_wrap(self) -> bool:
        return any("wrap_id" in e for e in self._stack)

    def _stack_count_wrap(self) -> int:
        return sum(1 for e in self._stack if "wrap_id" in e)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == "tbody" and self._tbody:
            self._tbody -= 1
        if tag == "table" and self._cur is not None:
            self.out.append("</table>")
            if self._pending_open:
                # 兜底：正文没写 .qbe-table-wrap，由本模块补开又补合
                self._pending_open = False
                if self._cur.get("fold") and not self._cur.get("footed"):
                    self.out.append(self._foot_html(self._cur))
                    self._cur["footed"] = True
                self.out.append("</div>")
            elif self._cur.get("fold") and not self._cur.get("footed") and self._cur.get("wrap_id") is not None:
                self._deferred_feet.append({"wrap_id": self._cur["wrap_id"], "table": self._cur})
            self._cur = None
            return
        matched = None
        while self._stack:
            top = self._stack.pop()
            if top["tag"] == tag:
                matched = top
                break
        if matched is None:
            return
        self.out.append(f"</{tag}>")
        if "wrap_id" in matched and self._deferred_feet:
            hit = next((d for d in self._deferred_feet if d["wrap_id"] == matched["wrap_id"]), None)
            if hit is not None:
                self._deferred_feet.remove(hit)
                self.out.append(self._foot_html(hit["table"]))
                hit["table"]["footed"] = True

    def handle_data(self, data):
        if data:
            self.out.append(escape(data, quote=False))

    def close(self):
        super().close()
        while self._stack:
            top = self._stack.pop()
            self.out.append(f"</{top['tag']}>")
            if "wrap_id" in top and self._deferred_feet:
                hit = next((d for d in self._deferred_feet if d["wrap_id"] == top["wrap_id"]), None)
                if hit is not None:
                    self._deferred_feet.remove(hit)
                    self.out.append(self._foot_html(hit["table"]))
                    hit["table"]["footed"] = True

    def result(self) -> str:
        return "".join(self.out)


def _sanitize(body_html: str) -> str:
    parser = _Sanitizer()
    parser.feed(str(body_html or ""))
    parser.close()
    return parser.result()


def _decorate(body_html: str):
    analyzer = _Analyzer()
    analyzer.feed(body_html)
    analyzer.close()
    decorator = _Decorator(analyzer.tables)
    decorator.feed(body_html)
    decorator.close()
    return decorator.result(), decorator.folded


def _shell_css() -> str:
    # 官网 ShareShell 兼容静态外框（同名 qb-head / qb-footer 结构，无 iframe 依赖）
    return """
.qb-head{position:relative;z-index:10;width:100%;background:#0b0e14;color:#e1e2eb;overflow:hidden}
.qb-live-page-header-fallback{display:flex;min-height:53px;padding:9px 16px;align-items:center;justify-content:space-between;gap:12px;background:#0b0e14}
.qb-header-fallback-brand{font:800 15px/1 system-ui,-apple-system,"Segoe UI",sans-serif;color:#e1e2eb}
.qb-header-fallback-meta{font:600 12px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;color:#9ca3af}
@media(max-width:520px){.qb-header-fallback-meta{display:none}}
.qb-footer{margin:0;border-top:1px solid #2c323d;padding:16px 24px 22px;color:#d9c3ae;font-size:11.5px;line-height:1.75;background:#0b0e14}
.qb-footer-inner{max-width:1220px;margin:0 auto;display:flex;align-items:flex-start;justify-content:space-between;gap:18px;flex-wrap:wrap}
.qb-footer-brand{color:#e1e2eb;font-size:12.5px;font-weight:750}
.qb-footer-note{margin-top:3px}
body{margin:0}
"""


def _theme_tokens_style(theme_tokens) -> str:
    """将可选 theme_tokens 严格校验后序列化为内联 CSS 变量，联动全页与 ECharts。"""
    if not theme_tokens:
        return ""
    if not isinstance(theme_tokens, dict):
        raise ValueError("EDITORIAL_THEME_TOKENS_INVALID: theme_tokens 必须为对象")
    color_map = {
        "canvas": "--qbe-bg",
        "surface": "--qbe-surface",
        "surface2": "--qbe-surface-2",
        "line": "--qbe-line",
        "primary": "--qbe-primary",
        "navy": "--qbe-navy",
        "accent": "--qbe-accent",
    }
    decls = []
    for k, val in theme_tokens.items():
        if val is None or val == "":
            continue
        sval = str(val).strip()
        if k in color_map:
            if not re.fullmatch(r"#[0-9a-fA-F]{3,8}", sval):
                raise ValueError(f"EDITORIAL_THEME_TOKEN_INVALID: {k}={sval!r} 仅允许 #RGB/#RRGGBB 色值")
            decls.append(f"{color_map[k]}:{sval}")
        elif k == "radius":
            if not re.fullmatch(r"\d{1,2}px", sval):
                raise ValueError(f"EDITORIAL_THEME_TOKEN_INVALID: radius={sval!r} 仅允许 Npx（如 6px）")
            decls.append(f"--qbe-radius:{sval}")
        else:
            raise ValueError(f"EDITORIAL_THEME_TOKEN_INVALID: 不支持的键 {k!r}")
    return ";".join(decls)


def _page_template(body: str, *, title: str, mood: str, as_of: str,
                   ds_css: str, loader_js: str, runtime_js: str, data_json: str,
                   theme_style: str = "") -> str:
    as_of_note = f"数据截至 {escape(as_of)} · " if as_of else ""
    head = (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title, quote=True)}</title>\n"
        f"<style>{_shell_css()}{ds_css}</style>\n"
        "</head>\n<body>\n"
    )
    style_attr = f' style="{theme_style}"' if theme_style else ""
    shell_open = (
        '<header class="qb-head"><div class="qb-live-page-header-fallback">'
        '<span class="qb-header-fallback-brand">QuantBuddy · 宽宝</span>'
        '<span class="qb-header-fallback-meta">研究快照静态预览</span></div></header>\n'
        f'<main class="qbe-shell" data-qbe-mood="{mood}"{style_attr} data-qb-poster-target>\n'
        '<div class="qbe-body">\n'
    )
    shell_close = (
        "\n</div>\n</main>\n"
        '<footer class="qb-footer"><div class="qb-footer-inner"><div>'
        '<div class="qb-footer-brand">QuantBuddy · 宽宝</div>'
        f'<div class="qb-footer-note">{as_of_note}本页为静态研究快照，不自动更新；'
        "内容为量化研究展示，不构成投资建议。</div></div></div></footer>\n"
    )
    tail = (
        f'<script type="application/json" id="qb-editorial-data">{data_json}</script>\n'
        f"<script>{loader_js}</script>\n"
        f"<script>{runtime_js}</script>\n"
        "</body>\n</html>\n"
    )
    return head + shell_open + body + shell_close + tail


def _validated_inputs(body_html, data_bundle, *, mood, theme_tokens):
    """共享校验与清洗：mood / theme_tokens / 白名单清洗 / 长表装饰 / h1 / 禁词。

    compose_editorial_page（静态预览）与 build_editorial_fragment（正式管线）
    必须走同一套契约，返回 (decorated_body, folded, bundle, theme_style)。
    """
    if mood not in MOODS:
        raise ValueError(f"EDITORIAL_MOOD_INVALID: {mood}（允许 {MOODS}）")
    theme_style = _theme_tokens_style(theme_tokens)
    if isinstance(data_bundle, str):
        data_bundle = json.loads(data_bundle)
    if data_bundle is None:
        data_bundle = {}
    if not isinstance(data_bundle, dict):
        raise ValueError("EDITORIAL_DATA_BUNDLE_INVALID: 数据束必须是 JSON 对象")
    live_sources = data_bundle.get("_liveSources")
    if live_sources is not None and not isinstance(live_sources, dict):
        raise ValueError("EDITORIAL_LIVE_SOURCES_INVALID: _liveSources 必须为对象")
    if isinstance(live_sources, dict):
        for role_id, cfg in live_sources.items():
            if not isinstance(cfg, dict):
                raise ValueError(f"EDITORIAL_LIVE_SOURCES_INVALID: _liveSources.{role_id} 必须为对象")
            unknown = set(cfg) - {"kind", "asset", "bind", "timeout_ms"}
            if unknown:
                raise ValueError(
                    f"EDITORIAL_LIVE_SOURCES_INVALID: _liveSources.{role_id} 含不支持的字段 {sorted(unknown)}"
                    "（凭证由编译器注入 window.__QB_CREDENTIALS__，禁止把签名写进数据束）")
            kind = str(cfg.get("kind") or "grant")
            if kind not in ("grant", "package"):
                raise ValueError(f"EDITORIAL_LIVE_SOURCES_INVALID: _liveSources.{role_id}.kind 仅允许 grant/package")
            bind = cfg.get("bind")
            if bind is not None and not (isinstance(bind, dict) and all(
                    isinstance(k, str) and isinstance(v, str) for k, v in bind.items())):
                raise ValueError(f"EDITORIAL_LIVE_SOURCES_INVALID: _liveSources.{role_id}.bind 必须为 {{数据束路径: 实时路径}} 字符串映射")

    body = _sanitize(body_html)
    body, folded = _decorate(body)
    if not re.search(r"<h1[\s>]", body):
        raise ValueError("EDITORIAL_H1_REQUIRED: 正文缺少 <h1> 主标题（编辑部顶栏契约）")
    for token in ("QB_SHARED_", "__PLACEHOLDER__", "replace_with_signature", "pkg_replace"):
        if token in body:
            raise ValueError(f"EDITORIAL_FORBIDDEN_TOKEN:{token}（发布占位符不得出现在正文）")
    return body, folded, data_bundle, theme_style


def _body_h1_text(body_html: str) -> str:
    match = re.search(r"<h1\b[^>]*>(.*?)</h1\s*>", str(body_html or ""), re.S | re.I)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", match.group(1))).strip() if match else ""


def _inline_scripts():
    """读底座资产并做 <script> 安全转义：返回 (runtime_js, loader_js)。"""
    ds_runtime = (ASSETS / "editorial-runtime.js").read_text(encoding="utf-8-sig")
    loader = chart_dependency.runtime_source()
    for name, js in (("runtime", ds_runtime), ("loader", loader)):
        if re.search(r"</script", js, re.I):
            js = re.sub(r"</script", r"<\\/script", js, flags=re.I)
        if name == "runtime":
            ds_runtime = js
        else:
            loader = js
    return ds_runtime, loader


def compose_editorial_page(body_html, data_bundle, *, title, out_file,
                           mood="precision-light", as_of="", theme_tokens=None):
    """语义 HTML + 数据束 → 单文件自包含预览页（静态预览模式，向下兼容）。

    :param body_html: 0 CSS / 0 JS 的 .qbe-* 语义正文
    :param data_bundle: dict（或 JSON 字符串），供 data-qbe-ref 引用取数
    :param title: 页面 <title>（正文须自带唯一 <h1>）
    :param out_file: 输出 HTML 路径
    :param mood: precision-light / warm-paper / terminal-dark
    :param as_of: 数据截止日（页脚展示）
    :param theme_tokens: 可选主题 Token 覆写 {canvas, surface, surface2, line, primary, navy, accent, radius}
    :return: {ok, out_file, bytes, charts, folded_tables, sparks, mood}
    """
    body, folded, data_bundle, theme_style = _validated_inputs(
        body_html, data_bundle, mood=mood, theme_tokens=theme_tokens)

    ds_css = (ASSETS / "editorial-ds.css").read_text(encoding="utf-8-sig")
    runtime_js, loader_js = _inline_scripts()

    data_json = json.dumps(data_bundle, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = _page_template(body, title=title, mood=mood, as_of=as_of,
                          ds_css=ds_css, loader_js=loader_js, runtime_js=runtime_js,
                          data_json=data_json, theme_style=theme_style)

    out_path = Path(out_file)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8", newline="\n")
    return {
        "ok": True,
        "out_file": str(out_path),
        "bytes": out_path.stat().st_size,
        "charts": len(re.findall(r'data-qbe-chart[\s>]', body)),
        "folded_tables": folded,
        "sparks": body.count("qbe-spark-svg"),
        "mood": mood,
    }


# ── 正式管线：compile_bespoke_page 装配通道（prepare_bespoke → ship_bespoke 主链路）──
RENDER_ENGINE = "editorial-v1"
PAGE_DESIGN = "bespoke-v1"
GUIDE = "guides/editorial-ui-prompt.md"
_TITLE_SUFFIX_RE = re.compile(r"(?:[\s·—\-｜|]+|\s*[\(（])\d{4}[-/.]\d{1,2}[-/.]\d{1,2}[\)）]?\s*$")


def build_editorial_fragment(body_html, data_bundle, *, title,
                             mood="precision-light", as_of="", theme_tokens=None):
    """语义正文 + 数据束 → compile_bespoke_page 标准中间业务片段（不落盘、不装配）。

    片段含：内联 editorial-ds.css 的 <style>、带 data-qb-render-engine="editorial-v1"
    / data-qbe-mood / theme_tokens 内联变量 / data-qb-page-design="bespoke-v1" 的
    <main> 正文容器、OSS ECharts 引导与 editorial-runtime.js 两个 <script> 块。
    数据束 JSON（含 _liveSources）由 compile_editorial_fragment 在装配完成后注入，
    因为片段管线会剥掉 <script> 属性（同 hybrid-v1 spec 注入策略）。

    :return: (fragment_html, summary_dict, validated_bundle)
    """
    body, folded, bundle, theme_style = _validated_inputs(
        body_html, data_bundle, mood=mood, theme_tokens=theme_tokens)
    title = str(title or "").strip()
    if not title:
        raise ValueError("EDITORIAL_TITLE_REQUIRED: 正式管线需要最终业务标题 title")
    h1_text = _body_h1_text(body)
    # 中文标题里空白无语义：全空白折叠后再比（容忍 " × " 与 "×" 这类排版差异）
    squash = lambda s: re.sub(r"\s+", "", _TITLE_SUFFIX_RE.sub("", s))
    if h1_text != title and squash(h1_text) != squash(title):
        raise ValueError(
            f"EDITORIAL_TITLE_MISMATCH: 正文 <h1>（“{h1_text[:60]}”）与最终标题（“{title}”）明显不一致；"
            "把 <h1> 改为最终标题（或仅保留日期/空白差异）后重试。")
    ds_css = (ASSETS / "editorial-ds.css").read_text(encoding="utf-8-sig")
    runtime_js, loader_js = _inline_scripts()
    style_attr = f' style="{escape(theme_style, quote=True)}"' if theme_style else ""
    fragment = "\n".join([
        "<style>",
        ds_css.strip(),
        "</style>",
        f'<main class="qbe-shell" data-qbe-mood="{mood}"{style_attr} '
        f'data-qb-render-engine="{RENDER_ENGINE}" data-qb-page-design="{PAGE_DESIGN}">',
        '<div class="qbe-body">',
        body,
        "</div>",
        "</main>",
        f"<script>\n{loader_js}\n</script>",
        f"<script>\n{runtime_js}\n</script>",
    ])
    summary = {
        "charts": len(re.findall(r'data-qbe-chart[\s>]', body)),
        "folded_tables": folded,
        "sparks": body.count("qbe-spark-svg"),
        "mood": mood,
        "live_sources": sorted(bundle.get("_liveSources") or {}),
    }
    return fragment, summary, bundle


def inject_editorial_data_script(compiled_html, data_bundle):
    """把 qb-editorial-data JSON script 注入装配完成的编译产物（tail 共享 JS 之前）。

    compile_bespoke_page 的片段管线会把内联 <script> 剥属性重包（丢失
    type="application/json"/id，裸 JSON 还会成语法错误），因此数据束必须在
    装配之后原样注入——与 hybrid_compiler.inject_spec_script 同一策略。
    """
    payload = json.dumps(data_bundle, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    script = f'<script type="application/json" id="qb-editorial-data">{payload}</script>'
    anchor = "<!-- QB_SHELL_JS_START -->"
    if anchor in compiled_html:
        return compiled_html.replace(anchor, script + "\n" + anchor, 1)
    match = re.search(r"</body\s*>", compiled_html, re.I)
    if match:
        return compiled_html[:match.start()] + script + "\n" + compiled_html[match.start():]
    return compiled_html + script


def compile_editorial_fragment(body_html, data_bundle, *, out_file, title,
                               mood="precision-light", as_of="", theme_tokens=None,
                               credentials=None, task_id=""):
    """路线A 正式入口：语义正文 + 数据束 → compile_bespoke_page 装配官网 ShareShell 完整页。

    产物含正式页头/收藏/分享海报/更新活页/页尾、QB_DATA_KERNEL、
    window.__QB_CREDENTIALS__、QBShareShell.init 守护与 OSS ECharts 双源引导；
    后续走 ship_bespoke 既有本地五视口验收与发布门禁，绝不绕过任何门禁。

    :param credentials: prepare_bespoke 注册的凭证列表（编译期注入，模型无需手抄签名）
    :param task_id: 独立 CLI 编译时按 task_id 自动读取 bespoke-build-context.json 凭证
    :return: {ok, code, out_file, size, render_engine, charts, folded_tables, sparks, mood, warnings}
             失败返回 {ok: False, code: 1, error: "EDITORIAL_COMPILE_FAILED", problems}
    """
    import compile_bespoke_page as CCP  # 延迟导入：静态预览路径不依赖装配器

    fragment, summary, bundle = build_editorial_fragment(
        body_html, data_bundle, title=title, mood=mood, as_of=as_of, theme_tokens=theme_tokens)
    out_path = Path(CCP._resolve(str(out_file)))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fragment_path = str(out_path.parent / (out_path.stem + ".editorial-fragment.html"))
    fragment_path_out = Path(fragment_path)
    fragment_path_out.write_text(fragment, encoding="utf-8", newline="\n")
    compile_params = {"template": fragment_path, "out_file": str(out_path),
                      "page_design": PAGE_DESIGN, "expected_title": str(title)}
    if task_id:
        compile_params["task_id"] = str(task_id)
    if isinstance(credentials, list) and credentials:
        compile_params["credentials"] = credentials
    compiled = CCP.cmd_compile(compile_params)
    if not (isinstance(compiled, dict) and compiled.get("code") == 0):
        problems = [str(item) for item in (compiled.get("problems") or [])] if isinstance(compiled, dict) else []
        if not problems:
            problems = [str((compiled or {}).get("message") or "compile_bespoke_page 编译失败")]
        return {"ok": False, "code": 1, "error": "EDITORIAL_COMPILE_FAILED",
                "problems": problems, "warnings": (compiled or {}).get("warnings") or [],
                "fragment_file": fragment_path}
    html = out_path.read_text(encoding="utf-8")
    html = inject_editorial_data_script(html, bundle)
    out_path.write_text(html, encoding="utf-8", newline="\n")
    return {
        "ok": True,
        "code": 0,
        "out_file": str(out_path),
        "size": len(html.encode("utf-8")),
        "fragment_file": fragment_path,
        "render_engine": RENDER_ENGINE,
        "page_design": PAGE_DESIGN,
        "charts": summary["charts"],
        "folded_tables": summary["folded_tables"],
        "sparks": summary["sparks"],
        "mood": mood,
        "warnings": (compiled.get("warnings") or [])[:6],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Stitch 级编辑部页面编排器（路线A）")
    ap.add_argument("--body", required=True, help="语义正文 HTML 文件")
    ap.add_argument("--data", default="", help="数据束 JSON 文件（可选）")
    ap.add_argument("--title", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--mood", default="precision-light", choices=list(MOODS))
    ap.add_argument("--as-of", dest="as_of", default="")
    args = ap.parse_args(argv)

    body_html = Path(args.body).read_text(encoding="utf-8-sig")
    bundle = {}
    if args.data:
        bundle = json.loads(Path(args.data).read_text(encoding="utf-8-sig"))
    summary = compose_editorial_page(body_html, bundle, title=args.title,
                                     out_file=args.out, mood=args.mood, as_of=args.as_of)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
