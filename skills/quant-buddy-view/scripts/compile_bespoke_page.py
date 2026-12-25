#!/usr/bin/env python3
"""Compile a bespoke template into a self-contained QuantBuddy landing page.

The compiler replaces shared-shell placeholders and inlines local runtime assets.
Input is JSON via @file, CB_PARAMS, command JSON, or stdin:

{
  "template": "output/templates/page_xxx.html",
  "out_file": "output/pages/demo.html",
  "inline_data_kernel": true,
  "inline_qr_mini": true
}
"""

import json
import os
import re
import sys
from urllib.parse import quote

import common as C
import share_shell_contract as SSC
import chart_dependency as CD


SHARED_DIR = os.path.join(C.SKILL_ROOT, "assets", "share-shell")
ASSETS_DIR = os.path.join(C.SKILL_ROOT, "assets")
MAX_PAGE_BYTES = 2 * 1024 * 1024


def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _resolve(path):
    # R3-A Fix 1：工作区相对路径（如 output/qbv_draft/content.html）优先按 cwd 解析，
    # 不再无条件拼 C.SKILL_ROOT 烧掉 ship_bespoke 失败计数；缺失时才回退 skill 根。
    if os.path.isabs(path):
        return path
    if os.path.exists(path):
        return os.path.abspath(path)
    return os.path.join(C.SKILL_ROOT, path)


def _script_inline(path):
    return "<script>\n" + _read(path).strip() + "\n</script>"


def _style_inline(path, marker_name=None):
    block = "<style>\n" + _read(path).strip() + "\n</style>"
    return _marked(marker_name, block) if marker_name else block


def _marked(name, value):
    if not name:
        return value
    return f"<!-- QB_SHELL_{name}_START -->\n{value.strip()}\n<!-- QB_SHELL_{name}_END -->"


# G3 L1: safe line-break fallback for bespoke pages. Long tokens wrap instead
# of overflowing 320px/390px viewports; R3 red line: wrapping and column
# shrink only — never a forced horizontal scrollbar on core content. The
# marker keeps the injection idempotent: _ensure_share_shell re-runs _compile
# on already-compiled pages and must not duplicate the block.
BESPOKE_SAFE_WRAP_MARK = "<!-- QB_SAFE_WRAP_CSS_V1 -->"
BESPOKE_SAFE_WRAP_CSS = (
    BESPOKE_SAFE_WRAP_MARK
    # html,body{margin:0;padding:0}：消除浏览器默认 body{margin:8px} 造成的整页四周白边。
    + "<style>html,body{margin:0;padding:0}main,body{min-width:0}main *,body *{overflow-wrap:anywhere}"
    + "td,th{overflow-wrap:anywhere;hyphens:auto}</style>"
)

# ── M2 固定活页标准外框（Fragment Mode）──────────────────────────────────
FOUNDATION_CSS_PATH = os.path.join(ASSETS_DIR, "bespoke-foundation.css")
FOUNDATION_CSS_MARK = "<!-- QB_BESPOKE_FOUNDATION_CSS_V1 -->"
_MAIN_SCOPE = ".qb-bespoke-main "

_STYLE_BLOCK_RE = re.compile(r"<style\b[^>]*>(.*?)</style\s*>", re.I | re.S)
_SCRIPT_BLOCK_RE = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.I | re.S)
_MAIN_OPEN_RE = re.compile(r"<main\b([^>]*)>", re.I)
_H1_BLOCK_RE = re.compile(r"<h1\b[^>]*>.*?</h1\s*>", re.I | re.S)
_TITLE_TAG_RE = re.compile(r"<title>(.*?)</title\s*>", re.I | re.S)
_DATE_SUFFIX_RE = re.compile(r"(?:[\s·—\-｜|]+|\s*[\(（])\d{4}[-/.]\d{1,2}[-/.]\d{1,2}[\)）]?\s*$")
_KERNEL_INLINE_MARK = "QB_DATA_KERNEL_START"
_QR_MINI_INLINE_MARK = "window.QRMini"

# 裸 body/header/footer/iframe 选择器会穿透官方页头/页尾；片段模式强制加
# .qb-bespoke-main 前缀隔离。@media/@keyframes 头不匹配规则正则，天然跳过。
# 前后均用字符级断言防止误伤复合标识符子串：.qbh-research-header、
# .qbh-accordion-body、#page-header、[data-body] 中的 header/body 不加前缀；
# 尾断言仍放行 . / : / # 等后缀（header.foo、header:hover 照常隔离）。
_FRAGMENT_BARE_SELECTOR_RE = re.compile(
    r"(^|(?<=[\s,>+~]))(body|header|footer|iframe)(?![A-Za-z0-9_-])")


def _safe_base_css_enabled():
    return os.environ.get("QBV_BESPOKE_SAFE_BASE_CSS", "1").strip().lower() not in ("0", "false", "off", "no")


def _is_fragment_html(source):
    """任务书 M2：不含 <!doctype 且不含 <html 的输入视为中间业务片段。"""
    head = source[:512].lstrip()
    if head.startswith("<"):
        head = re.sub(r"^<!--.*?-->", "", head, flags=re.S).lstrip()
    lower = head.lower()
    return not (lower.startswith("<!doctype") or lower.startswith("<html"))


_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)


def _isolate_fragment_css(css_text):
    """给裸 body/header/footer/iframe 选择器加 .qb-bespoke-main 前缀（防破坏官网壳）。

    CSS 注释段（/* ... */）原样保留、不参与规则改写：注释里的「裸 body」等说明
    文字不是选择器，改写会破坏文档并污染编译产物。
    """
    if not css_text.strip():
        return css_text

    def _prefix_rule(match):
        selector, body = match.group(1), match.group(2)
        parts = [part.strip() for part in selector.split(",")]
        fixed = []
        for part in parts:
            if part.startswith("@"):
                fixed.append(part)
                continue
            part = _FRAGMENT_BARE_SELECTOR_RE.sub(
                lambda m: m.group(1) + _MAIN_SCOPE + m.group(2), part)
            fixed.append(part)
        return ", ".join(fixed) + " {" + body + "}"

    def _prefix_rules(chunk):
        return re.sub(r"([^{}]+)\{([^{}]*)\}", _prefix_rule, chunk)

    # 按 CSS 注释切段：注释原样保留，仅对注释外的文本做规则前缀改写。
    segments = []  # (文本, 是否注释)
    pos = 0
    for match in _CSS_COMMENT_RE.finditer(css_text):
        if match.start() > pos:
            segments.append((css_text[pos:match.start()], False))
        segments.append((match.group(0), True))
        pos = match.end()
    if pos < len(css_text):
        segments.append((css_text[pos:], False))

    return "".join(seg if is_comment else _prefix_rules(seg) for seg, is_comment in segments)


def _split_fragment(fragment):
    """拆片段：返回 (正文 HTML, 隔离后的合并 <style>, 业务 <script> 块列表)。"""
    styles = []

    def _collect_style(match):
        styles.append(match.group(1))
        return ""

    body = _STYLE_BLOCK_RE.sub(_collect_style, fragment)
    inline_scripts = []
    kept_blocks = []

    def _collect_script(match):
        attrs, content = match.group(1) or "", match.group(2) or ""
        if re.search(r"\bsrc\s*=", attrs, re.I):
            kept_blocks.append(match.group(0))  # 外链脚本（CDN 图表等）保留在正文原位
        else:
            inline_scripts.append(content)
        return ""

    body = _SCRIPT_BLOCK_RE.sub(_collect_script, body)
    return body.strip(), "\n\n".join(styles), inline_scripts, "\n".join(kept_blocks)


def _align_fragment_heading(body_html, expected_title):
    """缺 <h1> 时插入；h1 与 expected_title 仅差日期后缀时自动对齐。返回 (html, aligned)。"""
    if not expected_title:
        return body_html, False
    match = _H1_BLOCK_RE.search(body_html)
    if not match:
        aligned = f"<h1>{_escape_html_text(expected_title)}</h1>\n" + body_html
        return aligned, True
    text = re.sub(r"<[^>]+>", "", match.group(0)).strip()
    norm_text = _DATE_SUFFIX_RE.sub("", text).strip()
    norm_expected = _DATE_SUFFIX_RE.sub("", expected_title).strip()
    if text != expected_title and norm_text and norm_text == norm_expected:
        start, end = match.span()
        open_match = re.match(r"<h1\b[^>]*>", match.group(0), re.I)
        escaped = _escape_html_text(expected_title)
        replacement = (open_match.group(0) + escaped + "</h1>") if open_match else f"<h1>{escaped}</h1>"
        return body_html[:start] + replacement + body_html[end:], True
    return body_html, False


def _credentials_bootstrap_object(credentials):
    """compile_params['credentials'] → 只读运行时字典（模型无需手抄签名/endpoint）。"""
    roles = {}
    endpoint = ""
    for item in credentials or []:
        if not isinstance(item, dict):
            continue
        role_id = str(item.get("role_id") or "").strip()
        if not role_id:
            continue
        kind = str(item.get("kind") or "")
        cid = str(item.get("id") or "")
        # R3-A Fix（M02/M03 根因）：fork_runtime_contract.discover_credential_pairs
        # 依赖 _LONG_PAIR_RE 按 "package_id"/"grant_id" + "signature" 键对识别可执行
        # 凭证；只写 "id" 键会让 discover_credential_pairs 返回 []，触发
        # REGISTRATION_REMOTE_PROOF_REQUIRED 并把 verified 翻为 false。
        # 注意键序：正则自左向右把 id 键配到其后最近的 "signature"，因此长键名
        # 必须写在 "signature" 之前，否则会跨 role 错配签名。
        role = {"kind": kind, "id": cid}
        if kind == "package":
            role["package_id"] = cid
        elif kind == "grant":
            role["grant_id"] = cid
        role["signature"] = str(item.get("signature") or "")
        roles[role_id] = role
        endpoint = endpoint or str(item.get("public_skill_endpoint") or "")
    return {"endpoint": endpoint, "roles": roles}


_QB_SHELL_PREWRAP_JS = """(function(){
  var shell = window.QBShareShell;
  if (shell && typeof shell.init === "function" && !window.__QB_SHELL_INIT_WRAPPED__) {
    window.__QB_SHELL_INIT_WRAPPED__ = true;
    var orig = shell.init;
    shell.init = function(){ window.__QB_SHELL_INITED__ = true; return orig.apply(this, arguments); };
  }
})();"""

_QB_SHELL_AUTOWIRE_JS = """(function(){
  var shell = window.QBShareShell || {};
  function boot(){
    // R3-A Fix：壳初始化与 qbLoad 自动触发拆为两段独立判断——用户脚本自行调用
    // QBShareShell.init（置 __QB_SHELL_INITED__）不得短路 window.qbLoad()。
    if (!window.__QB_SHELL_INITED__) {
      window.__QB_SHELL_INITED__ = true;
      try {
        shell.init({ templateName: document.title || "",
                     onRefresh: window.qbLoad || window.load,
                     getPosterData: window.getPosterData });
      } catch (e) { /* 页头初始化失败不阻塞正文 */ }
    }
    if (typeof window.qbLoad === "function" && !window.__QB_QBLOAD_STARTED__) {
      window.__QB_QBLOAD_STARTED__ = true;
      try { window.qbLoad(); } catch (e) {}
    }
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function(){ setTimeout(boot, 0); });
  } else { setTimeout(boot, 0); }
})();"""


def _escape_html_text(value):
    return (str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def assemble_managed_frame(fragment, params):
    """M2 Fragment Mode：中间业务片段 → 完整合规页面（固定页头/页尾/内核/凭证 + 守护）。

    返回 (完整 HTML, soft_warnings)。装配产物含全部共享壳 token，随后走常规 _compile 展开。
    """
    warnings = []
    expected_title = str(params.get("expected_title") or "").strip()
    design_id = str(params.get("page_design") or "bespoke-custom").strip() or "bespoke-custom"
    body, css_text, inline_scripts, kept_script_tags = _split_fragment(fragment)

    if css_text.strip():
        css_text = _isolate_fragment_css(css_text)
        warnings.append("片段样式已自动加 .qb-bespoke-main 前缀隔离（裸 header/footer/iframe/body 选择器不再穿透官网页头页尾）")

    body, heading_aligned = _align_fragment_heading(body_html=body, expected_title=expected_title)
    if heading_aligned:
        warnings.append("片段缺少与标题一致的主标题：已按最终标题补齐/对齐 <h1>")

    main_match = _MAIN_OPEN_RE.search(body)
    if main_match:
        attrs = main_match.group(1)
        if not re.search(r"\bclass\s*=", attrs):
            attrs += ' class="qb-bespoke-main"'
        elif "qb-bespoke-main" not in attrs:
            def _merge_class(m):
                existing = (m.group(1) if m.group(1) is not None else m.group(2) or "").strip()
                return 'class="' + " ".join(part for part in (existing, "qb-bespoke-main") if part) + '"'
            attrs = re.sub(r'class\s*=\s*(?:"([^"]*)"|\'([^\']*)\')', _merge_class, attrs, count=1)
        if not re.search(r"\bdata-qb-page-design\s*=", attrs, re.I):
            attrs += f' data-qb-page-design="{design_id}"'
        body = body[:main_match.start()] + f"<main{attrs}>" + body[main_match.end():]
    else:
        body = f'<main class="qb-bespoke-main" data-qb-page-design="{design_id}">\n{body}\n</main>'

    title = _escape_html_text(expected_title or "QuantBuddy 定制活页")
    head_extra = "\n"
    if _safe_base_css_enabled() and "data-qb-page-style" not in fragment:
        try:
            foundation = _read(FOUNDATION_CSS_PATH).strip()
            head_extra += (FOUNDATION_CSS_MARK + "\n<style data-qb-foundation>\n" + foundation + "\n</style>\n")
        except OSError:
            pass
    if css_text.strip():
        head_extra += "<style>\n" + css_text.strip() + "\n</style>\n"

    credentials = params.get("credentials")
    bootstrap = ""
    if isinstance(credentials, list) and credentials:
        bootstrap_json = json.dumps(_credentials_bootstrap_object(credentials),
                                    ensure_ascii=False, separators=(",", ":"))
        bootstrap = ('<script id="qb-credentials-bootstrap">'
                     f"window.__QB_CREDENTIALS__ = {bootstrap_json};</script>\n")

    chart_token = "<!-- QB_CHART_RUNTIME -->\n" if ("QBCharts." in fragment or "data-qb-chart" in fragment) else ""

    script_blocks = "\n".join(
        "<script>\n" + content.strip() + "\n</script>" for content in inline_scripts if content.strip())
    tail = (
        "<!-- QB_SHARED_QR_MINI -->\n<!-- QB_DATA_KERNEL -->\n"
        + chart_token
        + "<!-- QB_SHARED_SHELL_JS -->\n"
        + '<script id="qb-shell-prewrap">\n' + _QB_SHELL_PREWRAP_JS + "\n</script>\n"
        + bootstrap
        + (script_blocks + "\n" if script_blocks else "")
        + (kept_script_tags + "\n" if kept_script_tags else "")
        + '<script id="qb-shell-autowire">\n' + _QB_SHELL_AUTOWIRE_JS + "\n</script>"
    )

    frame = f"""<!doctype html>
<html lang="zh-CN" data-qb-page-blocks="1">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<!-- QB_SHARED_SHELL_CSS -->{head_extra}</head>
<body>
<!-- QB_SHARED_SHELL_HEADER -->
<!-- QB_SHARED_SHELL_RESEARCH_WAREHOUSE -->
{body}
<!-- QB_SHARED_SHELL_FOOTER -->
<!-- QB_SHARED_SHELL_MODAL -->
{tail}
</body>
</html>"""
    return frame, warnings


def _logo_data_uri():
    path = os.path.join(ASSETS_DIR, "logo.svg")
    raw = _read(path).strip()
    return "data:image/svg+xml;charset=utf-8," + quote(raw, safe="")


def _section(shell_html, name):
    m = re.search(
        rf"<!-- QB_SHELL_{name}_START -->(.*?)<!-- QB_SHELL_{name}_END -->",
        shell_html,
        flags=re.S,
    )
    if not m:
        raise ValueError(f"shell.html 缺少 {name} section")
    body = m.group(1).strip().replace("__QB_LOGO_SRC__", _logo_data_uri())
    return _marked(name, body)


def _replace(html, token, value):
    if token in html:
        return html.replace(token, value)
    return html


# A2 占位符幂等自愈：模板漏写共享壳占位符时按位置自动补齐，二编译不重复注入。
# 判重用双保险：注入 token 本身 + 已编译页的 QB_SHELL_*_START 标记，任一存在即跳过。
_CHART_RUNTIME_MARK = "/* QB_ECHARTS_RUNTIME_V1 */"

_SHELL_INJECTIONS = (
    # (token, 已编译标记, 锚点模式, 注入形态, 说明)
    ("<!-- QB_SHARED_SHELL_CSS -->", "QB_SHELL_CSS_START", re.compile(r"</head\s*>", re.I),
     "head", "共享壳样式"),
    ("<!-- QB_SHARED_SHELL_HEADER -->", "QB_SHELL_HEADER_START", re.compile(r"<body\b[^>]*>", re.I),
     "after_anchor", "共享壳页头"),
    ("<!-- QB_SHARED_SHELL_FOOTER -->", "QB_SHELL_FOOTER_START", re.compile(r"</body\s*>", re.I),
     "before_anchor", "共享壳页脚"),
    ("<!-- QB_SHARED_SHELL_MODAL -->", "QB_SHELL_MODAL_START", re.compile(r"</body\s*>", re.I),
     "before_anchor", "共享壳弹层（含研报仓库）"),
    ("<!-- QB_SHARED_SHELL_JS -->", "QB_SHELL_JS_START", re.compile(r"</body\s*>", re.I),
     "before_anchor", "共享壳运行时 JS"),
)


def _inject_before_anchor(html, snippet, anchor_token, fallback_pattern):
    """Idempotently place snippet just before anchor_token (or fallback anchor)."""
    idx = html.find(anchor_token)
    if idx >= 0:
        return html[:idx] + snippet + html[idx:]
    match = re.search(fallback_pattern, html, re.I)
    if not match:
        return html
    return html[:match.start()] + snippet + html[match.start():]


def _auto_inject_placeholders(html):
    """Inject missing share-shell placeholders and the chart runtime, idempotently.

    只在「token 缺失 且 已编译标记缺失 且 锚点存在」时注入一次；注入本身记录
    soft gate（BESPOKE_PLACEHOLDER_AUTO_INJECTED），随后同一轮 _compile 的常规
    替换逻辑把这些 token 展开成真实共享壳内容。已有完整占位符或已编译页零改动。
    M2：补齐两项缺失自愈——页面使用 QB. 内核但缺 <!-- QB_DATA_KERNEL -->、
    页面使用二维码分享但缺 <!-- QB_SHARED_QR_MINI -->。
    """
    try:
        import soft_gates as SG
    except Exception:
        SG = None
    for token, compiled_mark, anchor, mode, label in _SHELL_INJECTIONS:
        if token in html or compiled_mark in html:
            continue
        match = anchor.search(html)
        if not match:
            continue
        if mode == "head":
            html = html[:match.start()] + token + "\n" + html[match.start():]
        elif mode == "after_anchor":
            html = html[:match.end()] + "\n" + token + html[match.end():]
        else:
            html = html[:match.start()] + token + "\n" + html[match.start():]
        if SG is not None:
            SG.collect("BESPOKE_PLACEHOLDER_AUTO_INJECTED",
                       f"模板缺少{label}占位符，已在编译时自动注入 {token}（幂等，二编译不重复）",
                       placeholder=token)
    if ("QBCharts." in html and "<!-- QB_CHART_RUNTIME -->" not in html
            and _CHART_RUNTIME_MARK not in html):
        match = re.search(r"</head\s*>", html, flags=re.I)
        if match:
            html = html[:match.start()] + "<!-- QB_CHART_RUNTIME -->\n" + html[match.start():]
            if SG is not None:
                SG.collect("BESPOKE_PLACEHOLDER_AUTO_INJECTED",
                           "页面调用 QBCharts. 但缺少图表运行时占位符，已自动注入 <!-- QB_CHART_RUNTIME -->（幂等）",
                           placeholder="<!-- QB_CHART_RUNTIME -->")
    kernel_needed = re.search(r"\bQB\.(?:query|queryGrant|series|snapshotRows|lastValue|topValues|fmtDate|lastDate)\s*[(.]", html)
    kernel_missing = ("<!-- QB_DATA_KERNEL -->" not in html) and (_KERNEL_INLINE_MARK not in html)
    if kernel_needed and kernel_missing:
        injected = _inject_before_anchor(html, "<!-- QB_DATA_KERNEL -->\n",
                                         "<!-- QB_SHARED_SHELL_JS -->", r"</body\s*>")
        if injected != html:
            html = injected
            if SG is not None:
                SG.collect("BESPOKE_PLACEHOLDER_AUTO_INJECTED",
                           "页面调用 QB. 取数内核但缺少 <!-- QB_DATA_KERNEL -->，已自动注入（幂等）",
                           placeholder="<!-- QB_DATA_KERNEL -->")
    qr_missing = ("<!-- QB_SHARED_QR_MINI -->" not in html) and (_QR_MINI_INLINE_MARK not in html)
    if qr_missing and re.search(r"\bQBShareShell\b|\bopenSharePoster\b", html):
        injected = _inject_before_anchor(html, "<!-- QB_SHARED_QR_MINI -->\n",
                                         "<!-- QB_SHARED_SHELL_JS -->", r"</body\s*>")
        if injected != html:
            html = injected
            if SG is not None:
                SG.collect("BESPOKE_PLACEHOLDER_AUTO_INJECTED",
                           "页面使用分享壳但缺少 <!-- QB_SHARED_QR_MINI -->，已自动注入（幂等）",
                           placeholder="<!-- QB_SHARED_QR_MINI -->")
    return html


def _compile(html, params):
    html = _auto_inject_placeholders(html)
    if params.get('asset_info') is not None:
        import asset_info as AI
        if '<!-- QB_ASSET_INFO -->' not in html:
            raise ValueError('bespoke接入asset_info须在选股脚本前预留<!-- QB_ASSET_INFO -->')
        if html.count('<!-- QB_ASSET_INFO -->') != 1:
            raise ValueError('bespoke接入asset_info须保留唯一的<!-- QB_ASSET_INFO -->占位符')
        config = AI.resolve_config(params['asset_info'], params.get('task_id'))
        html = html.replace('<!-- QB_ASSET_INFO -->', AI.markup(config, C.endpoint_of(C.load_config())))
    replacements = params.get("replacements") if isinstance(params.get("replacements"), dict) else {}
    for old, new in replacements.items():
        html = html.replace(str(old), str(new))

    html = _replace(html, '<!-- QB_CHART_RUNTIME -->', '<script>\n' + CD.runtime_source() + '\n</script>')

    shell = _read(os.path.join(SHARED_DIR, "shell.html"))
    html = _replace(
        html,
        "<!-- QB_SHARED_SHELL_CSS -->",
        _style_inline(os.path.join(SHARED_DIR, "shell.css"), "CSS"),
    )
    html = _replace(html, "<!-- QB_SHARED_SHELL_HEADER -->", _section(shell, "HEADER"))
    html = _replace(html, "<!-- QB_SHARED_SHELL_FOOTER -->", _section(shell, "FOOTER"))
    if "</head>" in html and BESPOKE_SAFE_WRAP_MARK not in html:
        html = html.replace("</head>", BESPOKE_SAFE_WRAP_CSS + "\n</head>", 1)
        try:
            import soft_gates as SG
            SG.collect('SAFE_WRAP_CSS_INJECTED', '已注入安全折行兜底 CSS（仅折行与列宽收缩，不加横向滚动条）')
        except Exception:
            pass

    warehouse = _section(shell, "RESEARCH_WAREHOUSE")
    if "<!-- QB_SHARED_SHELL_RESEARCH_WAREHOUSE -->" in html:
        html = _replace(html, "<!-- QB_SHARED_SHELL_RESEARCH_WAREHOUSE -->", warehouse)
        html = _replace(html, "<!-- QB_SHARED_SHELL_MODAL -->", _section(shell, "MODAL"))
    else:
        html = _replace(
            html,
            "<!-- QB_SHARED_SHELL_MODAL -->",
            warehouse + "\n\n" + _section(shell, "MODAL"),
        )

    shared_js = "\n".join([
        _read(os.path.join(SHARED_DIR, "poster.js")).strip(),
        _read(os.path.join(SHARED_DIR, "shell.js")).strip(),
    ])
    html = _replace(
        html,
        "<!-- QB_SHARED_SHELL_JS -->",
        _marked("JS", "<script>\n" + shared_js + "\n</script>"),
    )

    if params.get("inline_qr_mini", True):
        html = _replace(html, "<!-- QB_SHARED_QR_MINI -->", _script_inline(os.path.join(ASSETS_DIR, "qr-mini.js")))
    if params.get("inline_data_kernel", True):
        html = _replace(html, "<!-- QB_DATA_KERNEL -->", _script_inline(os.path.join(ASSETS_DIR, "data-kernel.js")))

    # Backstop for older templates that still reference local assets.
    html = re.sub(
        r'<script\s+src=["\'][^"\']*assets/qr-mini\.js["\']\s*>\s*</script>',
        lambda _m: _script_inline(os.path.join(ASSETS_DIR, "qr-mini.js")),
        html,
    )
    html = re.sub(
        r'<script\s+src=["\'][^"\']*assets/data-kernel\.js["\']\s*>\s*</script>',
        lambda _m: _script_inline(os.path.join(ASSETS_DIR, "data-kernel.js")),
        html,
    )
    html = re.sub(r'src=["\'][^"\']*assets/logo\.svg["\']', 'src="' + _logo_data_uri() + '"', html)
    # 把 data-kernel 里的版本占位符替换成本次构建所用的 quant-buddy-view 版本，供实时取数上报 audit
    html = html.replace("__QBV_SKILL_VERSION__", C.SKILL_VERSION or "")
    import asset_info as AI
    required_info_error = AI.required_module_error(html, params)
    if required_info_error:
        raise ValueError(required_info_error['error'] + ': ' + required_info_error['message'])
    info_config = AI.config_from_html(html)
    if info_config is not None:
        AI.validate_panel_structure(html, info_config)
        AI.validate_literal_selection_columns(html, info_config)
    return html


# 硬编码数组字面量调用模式：形如 setBar($("valuationBars"), [ {label:..., value:...}, ... ])——
# 容器名+一整个行数据数组直接塞进函数调用参数，绑定关系锁死在这次调用文本里，不利于以后定点编辑。
# 只做非阻塞提醒（不拦截编译），推荐改成 guides/bespoke-page.md「列表/多行指标类组件」一节的
# data-qb-bar-row 属性驱动写法：容器+行都是 DOM 节点，渲染函数保持通用、不含具体业务绑定。
_HARDCODED_LIST_CALL_RE = re.compile(
    r'\b(?:set[A-Z]\w*|render[A-Z]\w*)\s*\(\s*\$\([^)]*\)\s*,\s*\['
)

# queryGrant(CONFIG.xxx) 形态：实参是只有 grant_id/signature 的子对象、缺 endpoint，
# 运行时会在发请求前抛错、页面静默降级为快照。只匹配「多级属性访问且不含 endpoint
# 字样」的单一实参——对象字面量（{ endpoint: ... }）与变量对象传参（cfg）不匹配，
# 保持零误报。左移为软警告：提醒而不阻断编译。
_QUERYGRANT_MISSING_ENDPOINT_RE = re.compile(
    r'\bQB\.queryGrant\(\s*[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)+\s*(?=[,)])'
)


def _querygrant_endpoint_warning(html):
    match = _QUERYGRANT_MISSING_ENDPOINT_RE.search(html)
    if not match or 'endpoint' in match.group(0):
        return None
    import soft_gates as SG
    message = ('检测到 QB.queryGrant(CONFIG.xxx) 形式的调用：实参是只有 grant_id/signature 的子对象，'
               '缺 endpoint，运行时会在发请求前抛错并静默降级为快照；应改为 '
               'QB.queryGrant({ endpoint: CONFIG.endpoint, ...CONFIG.snapshot })。非阻塞，仅提醒。')
    SG.collect('BESPOKE_QUERYGRANT_ENDPOINT_HINT', message)
    return message


def _check(html):
    problems = []
    warnings = []
    chart_error = CD.contract_error(html)
    if chart_error:
        problems.append(chart_error['message'])
    preview_error = SSC.public_preview_context_error(html)
    if preview_error:
        problems.append(preview_error["message"])
    if re.search(r'<script\s+src=["\'][^"\']*(qr-mini|data-kernel|_shared)', html):
        problems.append("仍包含未内联的本地 script src")
    if "QB_SHARED_" in html or "__QB_LOGO_SRC__" in html:
        problems.append("仍包含公共组件占位符")
    for token in ("__PLACEHOLDER__", "pkg_replace", "replace_with_signature"):
        if token in html:
            problems.append(f"仍包含模板占位符: {token}")
    size = len(html.encode("utf-8"))
    if size > MAX_PAGE_BYTES:
        problems.append(f"页面超过 2MB: {size} bytes")
    if _HARDCODED_LIST_CALL_RE.search(html):
        warnings.append(
            "检测到形如 setBar($(\"...\"), [...]) 的硬编码数组字面量调用：这一组件的行数据"
            "写死在了 JS 调用参数里，不利于以后定点编辑；建议改成 data-qb-bar-row 属性驱动写法"
            "（见 guides/bespoke-page.md「列表/多行指标类组件」一节）。非阻塞，仅提醒。"
        )
    querygrant_hint = _querygrant_endpoint_warning(html)
    if querygrant_hint:
        warnings.append(querygrant_hint)
    return problems, warnings, size


def _sync_full_document_title(html, expected_title):
    """Full-doc + expected_title：<title> 自动同步；首个可见 <h1> 不一致返回错误信息。"""
    match = _TITLE_TAG_RE.search(html)
    if match and match.group(1).strip() != expected_title:
        html = html[:match.start()] + "<title>" + _escape_html_text(expected_title) + "</title>" + html[match.end():]
    visible = re.sub(r"<(head|style|script|template)\b[^>]*>.*?</\1\s*>", "", html, flags=re.I | re.S)
    h1 = _H1_BLOCK_RE.search(visible)
    h1_text = re.sub(r"<[^>]+>", "", h1.group(0)).strip() if h1 else ""
    normalized = _DATE_SUFFIX_RE.sub("", h1_text).strip() if h1_text else ""
    if h1_text != expected_title and normalized != expected_title:
        return html, {
            "error": "BESPOKE_TITLE_MISMATCH",
            "message": f"页面首个可见 <h1>（“{h1_text[:80]}”）与最终标题（“{expected_title}”）明显不一致；"
                       "编译期拦截以避免白跑 32s 浏览器验收。把 <h1> 改为最终标题（或仅保留日期后缀差异）后重试。",
            "expected_title": expected_title,
            "h1_text": h1_text[:120],
            "problems": [f"首个可见 <h1> 与 expected_title 不一致: {h1_text[:80]!r} != {expected_title!r}"],
        }
    return html, None


def _autoload_credentials(params):
    """R3-A Fix 1：独立 CLI 编译按 task_id 自动读取 bespoke-build-context.json 的凭证。

    参数含 task_id 且未显式传 credentials 时，注入 context 里的凭证列表（否则模型要翻
    源码手抄签名）；找不到或解析失败静默忽略，不影响无 context 的普通编译。显式
    credentials 永远优先。
    """
    if isinstance(params.get("credentials"), list) and params["credentials"]:
        return params
    task_id = str(params.get("task_id") or "").strip()
    if not task_id:
        return params
    try:
        raw = C.task_temp_path(task_id, "bespoke-build-context.json").read_text(encoding="utf-8-sig")
        context = json.loads(raw)
    except (OSError, ValueError, TypeError):
        return params
    credentials = context.get("credentials") if isinstance(context, dict) else None
    if isinstance(credentials, list) and credentials:
        params = dict(params)
        params["credentials"] = credentials
    return params


def cmd_compile(params):
    params = _autoload_credentials(params if isinstance(params, dict) else {})
    src = params.get("template") or params.get("src") or params.get("html_file")
    if not src:
        return {"code": 1, "message": "缺少 template/src/html_file"}
    src_path = _resolve(src)
    out_file = params.get("out_file")
    if not out_file:
        base = os.path.splitext(os.path.basename(src_path))[0]
        out_file = os.path.join(C.SKILL_ROOT, "output", "pages", base + ".html")
    out_path = _resolve(out_file)
    source_html = _read(src_path)
    source_preview_error = SSC.public_preview_context_error(source_html)
    if source_preview_error:
        return {
            **source_preview_error,
            "message": source_preview_error["message"],
            "problems": [source_preview_error["message"]],
            "warnings": [],
            "size": len(source_html.encode("utf-8")),
        }
    frame_warnings = []
    fragment_mode = _is_fragment_html(source_html)
    if fragment_mode:
        # M2 Fragment Mode：模型只写中间业务片段 → 固定活页标准外框自动接管。
        source_html, frame_warnings = assemble_managed_frame(source_html, params)
    expected_title = str(params.get("expected_title") or "").strip()
    if expected_title and not fragment_mode:
        source_html, title_error = _sync_full_document_title(source_html, expected_title)
        if title_error:
            return {"code": 1, **title_error, "warnings": [], "size": len(source_html.encode("utf-8"))}
    html = _compile(source_html, params)
    chart_error = CD.contract_error(html)
    if chart_error:
        return {**chart_error, 'problems': [chart_error['message']], 'warnings': [], 'size': len(html.encode('utf-8'))}
    problems, warnings, size = _check(html)
    warnings = frame_warnings + list(warnings)
    preview_error = SSC.public_preview_context_error(html)
    if preview_error:
        return {**preview_error, "problems": [preview_error["message"]], "warnings": warnings, "size": size}
    if problems and not params.get("allow_placeholders"):
        import soft_gates as SG
        return SG.attach({"code": 1, "message": "编译后静态检查未通过", "problems": problems, "warnings": warnings, "size": size})
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    import soft_gates as SG
    result = SG.attach({"code": 0, "out_file": out_path, "size": size, "problems": problems, "warnings": warnings})
    if fragment_mode:
        result["fragment_mode"] = True
    return result


def main():
    params = C.read_params(sys.argv[1:], env_var="CB_PARAMS")
    try:
        result = cmd_compile(params)
    except Exception as e:
        result = {"code": 1, "message": str(e)}
    C.emit(result, out_name="compile_bespoke_out.txt")
    sys.exit(0 if result.get("code") == 0 else 1)


if __name__ == "__main__":
    main()
