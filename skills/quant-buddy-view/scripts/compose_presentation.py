"""Safe model-authored presentation layer for controlled Compose pages.

The presentation file owns narrative and layout only.  Data panels are mounted
into whitelist-safe containers and remain rendered by the standard QBV engine,
so custom prose/layout cannot bypass runtime, snapshot, or publication gates.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from html import escape as html_escape
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import compose_inputs as CI
import execution_plan as EP
import soft_gates as SG

VERSION = 1
DESIGN = "compose-bespoke-v1"
MAX_PRESENTATION_BYTES = 1024 * 1024
ALLOWED_TAGS = {
    "main", "section", "article", "div", "header", "h1", "h2", "h3", "p", "span",
    "strong", "em", "b", "i", "small", "a", "ul", "ol", "li", "figure", "figcaption", "details", "summary",
    "table", "thead", "tbody", "tr", "th", "td", "style", "h4", "br",
}
# <b>/<i> are preserved verbatim so authored CSS like `.cmp-metric b` keeps
# matching after sanitization; no alias rewriting is applied any more.
TAG_ALIASES = {}
# <br> is the only void element; it is emitted self-closed and never pushed on the stack.
VOID_TAGS = {"br"}
ALLOWED_ATTRS = {"class", "id", "open", "style", "aria-label", "aria-labelledby", "role", "target", "rel"}
# target/rel exist only for the citation links inside a data-qb-sources section and
# accept exactly one safe value each; any other placement or value is rejected.
ALLOWED_ROLES = {"img", "list", "listitem", "region", "group", "figure", "table", "row", "cell", "columnheader", "rowheader", "note", "status", "presentation", "none"}
ALLOWED_DATA_ATTRS = {
    "data-block-purpose", "data-qb-panel", "data-qb-summary", "data-qb-metric", "data-qb-page-design",
    "data-qb-page-title", "data-qb-sources", "data-qb-bar-list", "data-qb-bar-row",
    "data-qb-delivery-kind", "data-qb-research-status",
    # self-build-quality.md requires these prose markers on authored modules.
    "data-qb-prose", "data-qb-module-title",
}
ALLOWED_CSS_PROPERTIES = {
    "align-items", "background", "background-color", "border", "border-collapse",
    "border-color", "border-radius", "border-spacing", "border-width", "border-style",
    "bottom", "box-shadow", "box-sizing", "color", "display", "flex", "flex-direction",
    "flex-wrap", "font-family", "font-size", "font-weight", "gap", "grid", "grid-area",
    "grid-auto-flow", "grid-column", "grid-row", "grid-template", "grid-template-areas",
    "grid-template-columns", "grid-template-rows", "height", "justify-content", "left",
    "letter-spacing", "line-height", "margin", "margin-bottom", "margin-left",
    "margin-right", "margin-top", "max-height", "max-inline-size", "max-width",
    "min-height", "min-width", "opacity", "overflow", "overflow-wrap", "overflow-x",
    "overflow-y", "padding", "padding-bottom", "padding-left", "padding-right",
    "padding-top", "position", "border-top", "border-bottom", "border-left", "border-right",
    "border-top-color", "border-bottom-color", "border-left-color", "border-right-color",
    "border-top-width", "border-bottom-width", "border-left-width", "border-right-width",
    "border-top-style", "border-bottom-style", "border-left-style", "border-right-style",
    "border-top-left-radius", "border-top-right-radius", "border-bottom-left-radius",
    "border-bottom-right-radius", "text-decoration", "text-transform", "text-overflow",
    "font-style", "list-style", "list-style-type", "align-self", "justify-items", "place-items",
    "row-gap", "column-gap", "flex-grow", "flex-shrink", "flex-basis", "order", "aspect-ratio",
    "min-inline-size", "inline-size", "object-fit", "writing-mode", "font-variant-numeric", "right", "table-layout", "text-align", "top",
    "vertical-align", "white-space", "width", "word-break", "word-wrap", "text-wrap", "z-index",
}
FORBIDDEN_HTML_PATTERN = re.compile(
    r"(?i)(api[_-]?key|authorization|access[_-]?token|secret|signature|grant_id|package_id|\bdg_[a-z0-9_-]+\b|\bpkg_[a-z0-9_-]+\b)"
)
ID_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,79}$")


class PresentationError(EP.PlanError):
    pass


def _error(code: str, message: str, **details: Any) -> PresentationError:
    return PresentationError(code, message, **details)


_AT_RULE_HEADER_RE = re.compile(r"@([A-Za-z][A-Za-z0-9-]*)(.*)", re.S)
# @media 条件只允许无副作用的查询字符；括号/冒号/百分号覆盖常用响应式断点。
_MEDIA_CONDITION_RE = re.compile(r"[A-Za-z0-9\s(),.:_%-]+")


def _safe_css_rule(selector_text: str, body: str) -> str:
    selectors = [item.strip() for item in selector_text.split(",") if item.strip()]
    # Token-wise validation avoids nested-quantifier backtracking.
    # Standalone pseudo-class/element tokens (`:hover`, `::before`) are allowed;
    # parameterized forms like `:nth-child(2)` stay rejected (parentheses are not token-safe).
    compound = r"(?:\*|[.#]?[A-Za-z_][A-Za-z0-9_.:-]*|::?[A-Za-z_][A-Za-z0-9-]*)"
    def selector_ok(item: str) -> bool:
        tokens = [t for t in re.split(r"\s*([>+~])\s*|\s+", item) if t]
        if not tokens or tokens[0] in ">+~" or tokens[-1] in ">+~":
            return False
        return all(t in (">", "+", "~") or re.fullmatch(compound, t) for t in tokens)
    if not selectors or any(not selector_ok(item) for item in selectors):
        raise _error("PRESENTATION_CSS_SELECTOR_INVALID",
                     "Presentation CSS 选择器必须使用简单 class/id/tag/伪类/伪元素及它们的后代/兄弟组合（如 .lede strong、a:hover）")
    if ">" in body:
        raise _error("PRESENTATION_CSS_FORBIDDEN", "Presentation CSS 声明中禁止 > 字符")
    declarations = []
    for declaration in body.split(";"):
        key, sep, value = declaration.partition(":")
        key, value = key.strip().lower(), value.strip()
        if not sep or not key or not value:
            continue
        # Soft gate: an unsupported CSS property is inert — drop the single
        # declaration and keep the rest instead of rejecting the page.
        if key not in ALLOWED_CSS_PROPERTIES:
            SG.collect("PRESENTATION_CSS_PROPERTY_DROPPED",
                       f"Presentation CSS 不支持属性 {key}，该条声明已丢弃", selector=",".join(selectors), property=key)
            continue
        if key == "position" and value.lower() not in ("static", "relative", "sticky", "absolute"):
            raise _error("PRESENTATION_CSS_FORBIDDEN", "Presentation CSS 禁止 fixed 定位")
        declarations.append(f"{key}:{value}")
    if not declarations:
        return ""
    return ",".join(selectors) + "{" + ";".join(declarations) + "}"


def _safe_css_blocks(text: str) -> str:
    """Brace-depth block scan instead of a flat selector/body regex.

    Only a safe @media wrapper is preserved with its inner rules nested;
    any other @-block (@keyframes/@font-face/…) is rejected as a whole —
    its inner rules must never be flattened into global scope.
    """
    output_blocks = []
    index = 0
    while index < len(text):
        brace = text.find("{", index)
        if brace < 0:
            # 尾部游离的 `}` 或残缺语句不得静默忽略。
            if text[index:].strip():
                raise _error("PRESENTATION_CSS_SELECTOR_INVALID",
                             "Presentation CSS 存在无法归位的残余内容（如多余的 } 或残缺语句）")
            break
        header = text[index:brace].strip()
        depth, cursor = 1, brace + 1
        while cursor < len(text) and depth:
            if text[cursor] == "{":
                depth += 1
            elif text[cursor] == "}":
                depth -= 1
            cursor += 1
        if depth:
            raise _error("PRESENTATION_CSS_SELECTOR_INVALID", "Presentation CSS 大括号未闭合")
        body = text[brace + 1:cursor - 1]
        index = cursor
        at = _AT_RULE_HEADER_RE.fullmatch(header)
        if at:
            name, prelude = at.group(1).lower(), at.group(2).strip()
            if name != "media" or not _MEDIA_CONDITION_RE.fullmatch(prelude):
                raise _error("PRESENTATION_CSS_AT_RULE_UNSUPPORTED",
                             f"Presentation CSS 不支持 at 规则 @{name or header}；已整块拒绝，不剥壳平铺")
            inner = _safe_css_blocks(body)
            if inner:
                output_blocks.append("@media " + prelude + "{" + inner + "}")
            continue
        rule = _safe_css_rule(header, body)
        if rule:
            output_blocks.append(rule)
    return "\n".join(output_blocks)


def _safe_css(text: str) -> str:
    lowered = text.lower()
    if any(token in lowered for token in ("@import", "url(", "expression", "<", "\\", "!important", "position:fixed")):
        raise _error("PRESENTATION_CSS_FORBIDDEN", "Presentation CSS 禁止外部引用、fixed 定位或高风险声明")
    if "position" in lowered and re.search(r"position\s*:\s*fixed", text, re.I):
        raise _error("PRESENTATION_CSS_FORBIDDEN", "Presentation CSS 禁止 position:fixed")
    # 剥离 CSS 注释，避免 `/* mobile */ @media …` 之类被误判为非法选择器；
    # 未闭合的 /* 显式拒绝，不做猜测性补全。
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    if "/*" in text:
        raise _error("PRESENTATION_CSS_SELECTOR_INVALID", "Presentation CSS 存在未闭合的 /* 注释")
    return _safe_css_blocks(text)


def _safe_style_attribute(value: str) -> str:
    declarations = []
    for declaration in value.split(";"):
        key, sep, raw = declaration.partition(":")
        key, raw = key.strip().lower(), raw.strip()
        if not sep or not key or not raw:
            continue
        # Soft gate: unsupported inline-style properties are inert; drop the
        # declaration instead of rejecting the whole presentation.
        if key not in ALLOWED_CSS_PROPERTIES or key == "position":
            SG.collect("PRESENTATION_CSS_PROPERTY_DROPPED",
                       f"Presentation style 属性不支持 {key}，该条声明已丢弃", property=key)
            continue
        if any(token in raw.lower() for token in ("url(", "@", "expression", "!important", "<", ">", "\\")):
            raise _error("PRESENTATION_CSS_FORBIDDEN", "Presentation style 属性包含高风险值")
        declarations.append(f"{key}:{raw}")
    return ";".join(declarations)


class _SafePresentationParser(HTMLParser):
    def __init__(self, known_mounts: set[str] | None = None) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.main_depth = 0
        self.main_parts: list[str] = []
        self.style_parts: list[str] = []
        self.current_style = False
        self.counts: dict[str, int] = {}
        self.mounts: list[dict[str, Any]] = []
        self.all_mounts: list[str] = []
        self.unknown_mounts: list[str] = []
        self.ids: list[str] = []
        self.emitted_ids: set[str] = set()
        self.link_targets: set[str] = set()
        self.details_depth = 0
        self.node_index = 0
        self.mount_h1_count = 0
        self.summary_count = 0
        self.mount_summary_count = 0
        self.metric_count = 0
        self.mount_metric_count = 0
        self.main_design: str | None = None
        self.known_mounts = known_mounts
        # Citation links: inside a data-qb-sources section an <a href> may point
        # to an https:// public source; anywhere else only in-page #id is allowed.
        self.sources_depth = 0
        self._sources_stack: list[bool] = []
        self.external_links: list[str] = []
        # Skip-subtree mode: inline <svg> (and any unknown data-qb-panel mount)
        # is dropped from the emitted output instead of rejecting the page.
        self.skip_tag: str | None = None
        self.skip_depth = 0

    def _attr(self, attrs: list[tuple[str, str | None]], tag: str) -> str:
        allowed = ALLOWED_ATTRS | ALLOWED_DATA_ATTRS
        pieces = []
        external_href = False
        has_target = has_rel = False
        for raw_key, raw_value in attrs:
            key = str(raw_key or "").strip()
            value = str(raw_value or "")
            if key == "href" and tag == "a" and self.main_depth:
                if value.startswith("#"):
                    if not ID_PATTERN.fullmatch(value[1:]):
                        raise _error("PRESENTATION_ATTRIBUTE_FORBIDDEN", "Presentation 链接只允许页内 #id 或 data-qb-sources 区内的 https 引用链接")
                    self.link_targets.add(value[1:])
                elif self.sources_depth and value.lower().startswith("https://"):
                    external_href = True
                else:
                    raise _error("PRESENTATION_ATTRIBUTE_FORBIDDEN",
                                 "Presentation 链接只允许页内 #id；https 公开来源引用链接仅允许在 data-qb-sources 来源区内（严禁 javascript:/data:/http 明文）")
            elif key.startswith("on") or key.lower() in {"href", "src", "srcset", "action", "formaction", "xlink:href"}:
                raise _error("PRESENTATION_ATTRIBUTE_FORBIDDEN", f"Presentation 禁止属性 {key}")
            if key == "style":
                value = _safe_style_attribute(value)
            if key == "role" and value.strip().lower() not in ALLOWED_ROLES:
                raise _error("PRESENTATION_ATTRIBUTE_FORBIDDEN", f"role 不支持取值 {value}")
            if key == "target":
                if tag != "a" or value != "_blank":
                    raise _error("PRESENTATION_ATTRIBUTE_FORBIDDEN", "target 只允许在引用链接 <a> 上取 _blank")
                has_target = True
            if key == "rel":
                if tag != "a" or set(value.lower().split()) != {"noopener", "noreferrer"}:
                    raise _error("PRESENTATION_ATTRIBUTE_FORBIDDEN", "rel 只允许在引用链接 <a> 上取 noopener noreferrer")
                has_rel = True
            # a 的页内 #id 链接在上方已单独校验；其余 href/src 类属性一律禁止。
            if key not in allowed and not (key.startswith("data-qb-") and key in ALLOWED_DATA_ATTRS) \
                    and not (key == "href" and tag == "a"):
                raise _error("PRESENTATION_ATTRIBUTE_FORBIDDEN", f"标签 <{tag}> 不支持属性 {key}")
            if FORBIDDEN_HTML_PATTERN.search(value):
                raise _error("PRESENTATION_CREDENTIAL_FORBIDDEN", "Presentation HTML 不能包含凭据或运行时标识")
            pieces.append(f'{key}="{html_escape(value, quote=True)}"')
            if key == "id":
                self.ids.append(value)
                if self.main_depth and tag not in {"main", "style"}:
                    self.emitted_ids.add(value)
            if key == "data-qb-panel":
                self.node_index += 1
                self.all_mounts.append(value)
                self.mounts.append({"id": value, "index": self.node_index, "collapsed": self.details_depth > 0})
            if key == "data-qb-summary":
                self.summary_count += 1
                if any(raw_key == "data-qb-panel" for raw_key, _ in attrs): self.mount_summary_count += 1
            if key == "data-qb-metric":
                self.metric_count += 1
                if any(raw_key == "data-qb-panel" for raw_key, _ in attrs): self.mount_metric_count += 1
        # Citation external links must always open safely in a new tab.
        if external_href:
            if not has_target: pieces.append('target="_blank"')
            if not has_rel: pieces.append('rel="noopener noreferrer"')
            self.external_links.append("external")
        return (" " + " ".join(pieces)) if pieces else ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = TAG_ALIASES.get(tag.lower(), tag.lower())
        if self.skip_tag:
            if tag == self.skip_tag:
                self.skip_depth += 1
            return
        # Soft gate: inline <svg> is presentation-only artwork; dropping the
        # whole subtree is safe (nothing inside is emitted) and unblocks pages
        # that used svg decor. Other forbidden tags (script/iframe/…) stay hard.
        if tag == "svg":
            SG.collect("PRESENTATION_SVG_DROPPED", "Presentation 内联 <svg> 已剥离，不进入交付 HTML")
            if tag not in VOID_TAGS:
                self.skip_tag, self.skip_depth = "svg", 1
            return
        if tag not in ALLOWED_TAGS:
            raise _error("PRESENTATION_TAG_FORBIDDEN", f"Presentation 不允许标签 <{tag}>")
        # Soft gate: a mount for an unknown panel id would render as an empty
        # box. Drop its subtree and keep the authored page aligned with panels.
        mount_value = next((str(v or "") for k, v in attrs if k == "data-qb-panel"), None)
        if mount_value is not None and self.known_mounts is not None \
                and mount_value not in self.known_mounts and tag not in VOID_TAGS:
            self.unknown_mounts.append(mount_value)
            self.skip_tag, self.skip_depth = tag, 1
            return
        self.counts[tag] = self.counts.get(tag, 0) + 1
        attr_text = self._attr(attrs, tag)
        carries_sources = any(str(raw_key or "").strip() == "data-qb-sources" for raw_key, _ in attrs)
        if tag == "h1" and not any(key == "data-qb-page-title" for key, _ in attrs):
            attr_text += ' data-qb-page-title=""'
        if tag == "style":
            if self.main_depth:
                raise _error("PRESENTATION_STYLE_LOCATION_INVALID", "style 必须位于 main 顶层")
            self.current_style = True
            self.stack.append(tag)
            self._sources_stack.append(carries_sources)
            return
        if tag == "h1" and any(key == "data-qb-panel" for key, _ in attrs):
            self.mount_h1_count += 1
        if tag == "main":
            if self.main_depth:
                raise _error("PRESENTATION_MAIN_INVALID", "Presentation 不允许嵌套 main")
            self.main_depth = 1
            designs = [str(v or "") for k, v in attrs if k == "data-qb-page-design"]
            self.main_design = designs[0] if designs else ""
            if self.main_design != DESIGN:
                raise _error("PRESENTATION_DESIGN_INVALID", f"main 必须声明 data-qb-page-design=\"{DESIGN}\"")
            # The outer research-v1 main already exists in the generated page.
            self.main_parts.append('<div class="qb-compose-presentation">')
            self.stack.append(tag)
            self._sources_stack.append(carries_sources)
            return
        if tag in VOID_TAGS:
            if self.main_depth:
                self.main_parts.append(f"<{tag}{attr_text}>")
            return
        if self.main_depth:
            self.main_parts.append(f"<{tag}{attr_text}>")
        self.stack.append(tag)
        self._sources_stack.append(carries_sources)
        if carries_sources:
            self.sources_depth += 1
        if tag == "details":
            self.details_depth += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag.lower() not in VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        tag = TAG_ALIASES.get(tag.lower(), tag.lower())
        if self.skip_tag:
            if tag == self.skip_tag:
                self.skip_depth -= 1
                if self.skip_depth <= 0:
                    self.skip_tag = None
            return
        if tag in VOID_TAGS:  # stray </br>: harmless, ignore
            return
        if tag not in self.stack:
            raise _error("PRESENTATION_HTML_INVALID", f"Presentation 标签未正确闭合: <{tag}>")
        while self.stack:
            current = self.stack.pop()
            if self._sources_stack:
                if self._sources_stack.pop():
                    self.sources_depth = max(0, self.sources_depth - 1)
            if current == "details":
                self.details_depth = max(0, self.details_depth - 1)
            if current == "main":
                self.main_parts.append("</div>")
            elif self.main_depth and current != "style":
                self.main_parts.append(f"</{current}>")
            if current == "main":
                self.main_depth = 0
            if current == tag:
                break
        if tag == "style":
            self.current_style = False

    def handle_data(self, data: str) -> None:
        if FORBIDDEN_HTML_PATTERN.search(data):
            raise _error("PRESENTATION_CREDENTIAL_FORBIDDEN", "Presentation HTML 不能包含凭据或运行时标识")
        if self.skip_tag:
            return
        if self.current_style:
            self.style_parts.append(data)
        elif self.main_depth:
            self.main_parts.append(html_escape(data, quote=False))


def validate_panel_ids(panels: list[dict[str, Any]], *, require_mounts: bool = False) -> list[str]:
    ids: list[str] = []
    for index, panel in enumerate(panels):
        value = str(panel.get("id") or "").strip()
        if require_mounts and not value:
            raise _error("PRESENTATION_PANEL_ID_REQUIRED", f"panels[{index}] 在 Presentation Mode 必须提供 id")
        if value:
            if not ID_PATTERN.fullmatch(value):
                raise _error("PRESENTATION_PANEL_ID_INVALID", f"panels[{index}].id 只能使用字母开头的字母数字_.-")
            if value in ids:
                raise _error("PRESENTATION_PANEL_ID_DUPLICATE", f"panels[{index}].id 重复: {value}")
            ids.append(value)
    return ids


def load(task: str, presentation: Any, panels: list[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(presentation, dict):
        raise _error("PRESENTATION_INVALID", "presentation 必须是对象")
    if presentation.get("version") != VERSION:
        raise _error("PRESENTATION_VERSION_INVALID", "presentation.version 当前只支持 1")
    if presentation.get("mode") != "bespoke":
        raise _error("PRESENTATION_MODE_INVALID", "presentation.mode 当前只支持 bespoke")
    if presentation.get("design") not in (None, DESIGN):
        raise _error("PRESENTATION_DESIGN_INVALID", f"presentation.design 只支持 {DESIGN}")
    raw_file = presentation.get("html_file")
    if not isinstance(raw_file, str) or not raw_file.strip():
        raise _error("PRESENTATION_FILE_REQUIRED", "presentation.html_file 必填")
    root = CI.editable_root(task).resolve()
    path = Path(raw_file).expanduser().resolve()
    if not path.is_relative_to(root):
        raise _error("PRESENTATION_PATH_INVALID", "presentation 文件必须位于当前任务输出目录")
    if not path.is_file():
        raise _error("PRESENTATION_FILE_INVALID", "presentation 文件不存在")
    raw = path.read_text(encoding="utf-8")
    encoded = raw.encode("utf-8")
    if len(encoded) > MAX_PRESENTATION_BYTES:
        raise _error("PRESENTATION_TOO_LARGE", "presentation HTML 超过 1MB")
    if FORBIDDEN_HTML_PATTERN.search(raw):
        raise _error("PRESENTATION_CREDENTIAL_FORBIDDEN", "Presentation HTML 不能包含凭据或运行时标识")

    ids = validate_panel_ids(panels, require_mounts=True)

    parser = _SafePresentationParser(known_mounts=set(ids))
    try:
        parser.feed(raw)
        parser.close()
    except PresentationError:
        raise
    except Exception as exc:
        raise _error("PRESENTATION_HTML_INVALID", f"Presentation HTML 解析失败: {exc}") from exc
    if parser.stack:
        raise _error("PRESENTATION_HTML_INVALID", "Presentation HTML 存在未闭合标签")
    if parser.counts.get("main", 0) != 1:
        raise _error("PRESENTATION_MAIN_REQUIRED", "Presentation 必须且只能包含一个 main")
    if parser.counts.get("h1", 0) != 1 or parser.mount_h1_count:
        raise _error("PRESENTATION_TITLE_REQUIRED", "Presentation 必须包含一个不作为数据面板挂载点的 h1 作为页面主标题")
    # Soft gates: first-screen summary/metric nodes are presentation quality
    # guidance, not publication blockers. Record and continue.
    if parser.summary_count <= parser.mount_summary_count:
        SG.collect("PRESENTATION_SUMMARY_MISSING", "Presentation 缺少数据面板挂载点外的 data-qb-summary 首屏结论节点")
    if parser.metric_count <= parser.mount_metric_count:
        SG.collect("PRESENTATION_METRIC_MISSING", "Presentation 缺少数据面板挂载点外的 data-qb-metric 核心指标节点")

    mounts = parser.all_mounts
    if len(mounts) != len(set(mounts)):
        raise _error("PRESENTATION_MOUNT_DUPLICATE", "data-qb-panel 挂载点重复")
    missing = [panel_id for panel_id in ids if panel_id not in mounts]
    unknown = sorted(set(parser.unknown_mounts))
    if parser.unknown_mounts:
        SG.collect("PRESENTATION_PANEL_MOUNT_AUTOFIXED",
                   "Presentation 存在未知面板挂载点，对应子树已剔除",
                   unknown_mounts=unknown)
    body = "".join(parser.main_parts)
    if missing:
        # Soft gate: inject an inert mount per missing panel before the authored
        # fragment closes, so every panel stays visible without rejecting the
        # page (same recovery semantics as ensure_mount).
        SG.collect("PRESENTATION_PANEL_MOUNT_AUTOFIXED",
                   "Presentation 缺少面板挂载点，已自动注入只读挂载容器",
                   missing_panels=missing)
        # 可读标题优先；没有可读标题时省略 <h3>，内部 panel_id 不进可见标题。
        panel_titles = {str(panel.get("id") or "").strip(): str(panel.get("title") or "").strip()
                        for panel in panels if isinstance(panel, dict)}
        def _injected_section(panel_id: str) -> str:
            title = panel_titles.get(panel_id, "")
            heading = f'<h3>{html_escape(title, quote=True)}</h3>' if title else ''
            return (f'<section class="qb-recovered-panel">{heading}'
                    f'<div data-qb-panel="{html_escape(panel_id, quote=True)}"></div></section>')
        injected = "".join(_injected_section(str(panel_id)) for panel_id in missing)
        close = body.rfind("</div>")
        body = (body[:close] + injected + body[close:]) if close >= 0 else body + injected
    if parser.ids and len(parser.ids) != len(set(parser.ids)):
        raise _error("PRESENTATION_ID_DUPLICATE", "Presentation id 重复")
    if missing_targets := parser.link_targets - parser.emitted_ids:
        raise _error("PRESENTATION_LINK_TARGET_MISSING", "Presentation 链接必须指向本片段内的实际节点",
                     missing_targets=sorted(missing_targets))

    css = _safe_css("".join(parser.style_parts))
    return {
        "version": VERSION,
        "mode": "bespoke",
        "design": DESIGN,
        "file": str(path),
        "file_sha256": hashlib.sha256(encoded).hexdigest(),
        "body_html": body,
        "css": css,
        "mounts": copy.deepcopy(parser.mounts),
        "summary_present": parser.summary_count > parser.mount_summary_count,
        "metric_present": parser.metric_count > parser.mount_metric_count,
    }


def ensure_mount(task: str, presentation: Any, panel_id: str, title: str) -> dict[str, Any]:
    """Append a safe mount before the authored main closes (recovery only).

    The inserted node is inert and contains no executable content; the standard
    renderer still owns all data display inside it.
    """
    if not isinstance(presentation, dict):
        raise _error("PRESENTATION_INVALID", "presentation 必须是对象")
    raw_file = presentation.get("html_file")
    root = CI.editable_root(task).resolve()
    path = Path(str(raw_file or "")).expanduser().resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise _error("PRESENTATION_PATH_INVALID", "presentation 文件必须位于当前任务输出目录")
    if not ID_PATTERN.fullmatch(panel_id):
        raise _error("PRESENTATION_PANEL_ID_INVALID", "恢复挂载点id非法")
    raw = path.read_text(encoding="utf-8")
    marker = f'data-qb-panel="{panel_id}"'
    parser = _SafePresentationParser()
    parser.feed(raw)
    parser.close()
    if panel_id not in parser.all_mounts:
        close = raw.rfind("</main>")
        if close < 0:
            raise _error("PRESENTATION_MAIN_REQUIRED", "presentation 缺少 main")
        safe_title = html_escape(title or panel_id, quote=True)
        block = (f'<section class="qb-recovered-panel"><h3>{safe_title}</h3>'
                 f'<div {marker}></div></section>')
        raw = raw[:close] + block + raw[close:]
        path.write_text(raw, encoding="utf-8")
    return {**presentation, "html_file": str(path)}
