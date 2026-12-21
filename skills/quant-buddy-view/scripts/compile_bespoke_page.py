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
    if os.path.isabs(path):
        return path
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
    + "<style>main,body{min-width:0}main *,body *{overflow-wrap:anywhere}"
    + "td,th{overflow-wrap:anywhere;hyphens:auto}</style>"
)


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


def _compile(html, params):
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


def cmd_compile(params):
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
    html = _compile(source_html, params)
    chart_error = CD.contract_error(html)
    if chart_error:
        return {**chart_error, 'problems': [chart_error['message']], 'warnings': [], 'size': len(html.encode('utf-8'))}
    problems, warnings, size = _check(html)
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
    return SG.attach({"code": 0, "out_file": out_path, "size": size, "problems": problems, "warnings": warnings})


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
