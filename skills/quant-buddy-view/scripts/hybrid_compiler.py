#!/usr/bin/env python3
"""R5 (M2) Track B：hybrid-v1 单文件自包含 + SSR 预渲染快照编译器。

compile_hybrid_spec(spec, out_file=...)：
1. 先过 hybrid_spec_validator.validate_spec <50ms 静态门禁；
2. 用纯 Python 把每个 blk_* 区块按 hybrid-runtime.js 的 DOM 结构预渲染成初始
   快照 HTML（首屏无 JS 延迟、公网冒烟立即可见真实数字）；
3. 内嵌 hybrid-components.css + hybrid-runtime.js + QBHybrid 引导脚本，交给现有
   compile_bespoke_page.cmd_compile 装配固定 ShareShell 外框、data-kernel.js、
   echarts-loader.js 与 window.__QB_CREDENTIALS__（package_id/grant_id 键序在
   signature 之前由既有 _credentials_bootstrap_object 保证）。

SSR 与水合的一致性：mount() 检测到 SSR 已产出 [data-qb-block] 时跳过重渲染，
只对 QuantChart 区块用 QBHybrid.renderElement 原位替换（补 __qbChartConfig），
随后 initCharts / hydrate 全部复用运行时既有链路——绝不修改 hybrid-runtime.js。
"""

import json
import math
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import compile_bespoke_page as CCP
import hybrid_spec_validator as HSV
import page_blocks as PB
import page_style as PS

ASSETS_DIR = Path(CCP.ASSETS_DIR)
RUNTIME_JS_PATH = ASSETS_DIR / "hybrid-runtime.js"
COMPONENTS_CSS_PATH = ASSETS_DIR / "hybrid-components.css"
MAX_PAGE_BYTES = CCP.MAX_PAGE_BYTES

RENDER_ENGINE = "hybrid-v1"
_HTML_OPEN_RE = re.compile(r"<html\b[^>]*>", re.I)


# ── 文本与数字格式（与 runtime fmtNumber / cellText 同口径） ──────────────
def _esc(text):
    return str(text if text is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _esc_attr(text):
    return _esc(text).replace('"', "&quot;")


def _finite(value):
    try:
        if isinstance(value, (dict, list)):
            return None
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _digits(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return 2
    return max(0, min(6, int(value)))


def fmt_number(value, digits=None):
    number = _finite(value)
    if number is None:
        return "—"
    d = _digits(digits)
    return f"{number:,.{d}f}"


def _cell_text(cell, digits=None):
    if cell is None or cell == "":
        return "—"
    number = _finite(cell)
    if number is not None and str(cell).strip() != "":
        return fmt_number(cell, digits)
    return _esc(cell)


def _kebab(name):
    return re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", str(name or "")).lower()


def _source_info(spec, key):
    """与 runtime makeCtx.source 初始（无 LIVE）路径同口径。"""
    if not key:
        return {"data": None, "mode": None, "asOf": ""}
    sources = spec.get("dataSources") if isinstance(spec.get("dataSources"), dict) else {}
    cfg = sources.get(key) if isinstance(sources.get(key), dict) else {}
    ref = cfg.get("fallbackSnapshotRef")
    snapshots = spec.get("snapshots") if isinstance(spec.get("snapshots"), dict) else {}
    snap = snapshots.get(ref) if isinstance(ref, str) and ref and isinstance(snapshots.get(ref), dict) else None
    as_of = ""
    if isinstance(snap, dict) and snap.get("asOf"):
        as_of = str(snap["asOf"])
    elif cfg.get("asOf"):
        as_of = str(cfg["asOf"])
    return {"data": snap, "mode": "SNAPSHOT", "asOf": as_of}


def _badge(info):
    parts = ['<span class="qbh-badge qbh-badge-snapshot">',
             '<span class="qbh-badge-mode">SNAPSHOT</span>']
    if info.get("asOf"):
        parts.append(f'<span class="qbh-badge-date">{_esc(info["asOf"])}</span>')
    parts.append("</span>")
    return "".join(parts)


# ── 十原语 SSR（DOM 结构与 hybrid-runtime.js COMPONENTS 一一对应） ─────────
def _ssr_research_header(props):
    parts = [f'<h1 class="qbh-title">{_esc(props.get("title") or "")}</h1>']
    if props.get("subtitle"):
        parts.append(f'<p class="qbh-subtitle">{_esc(props["subtitle"])}</p>')
    tags = props.get("tags")
    if isinstance(tags, list) and tags:
        parts.append('<div class="qbh-tag-row">' +
                     "".join(f'<span class="qbh-tag">{_esc(t)}</span>' for t in tags) + "</div>")
    assets = props.get("assets")
    if isinstance(assets, list) and assets:
        badges = []
        for asset in assets:
            asset = asset if isinstance(asset, dict) else {}
            badge = f'<span class="qbh-asset-name">{_esc(asset.get("name") or asset.get("asset") or "")}</span>'
            if asset.get("code"):
                badge += f'<span class="qbh-asset-code">{_esc(asset["code"])}</span>'
            badges.append(f'<span class="qbh-asset-badge">{badge}</span>')
        parts.append('<div class="qbh-asset-row">' + "".join(badges) + "</div>")
    if props.get("asOf"):
        parts.append(f'<div class="qbh-title-meta"><span class="qbh-asof">观察日 {_esc(props["asOf"])}</span></div>')
    return "".join(parts)


def _ssr_section_grid(props, spec, node):
    children = props.get("children")
    if not isinstance(children, list):
        children = node.get("children") if isinstance(node.get("children"), list) else []
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    items = []
    for child in children:
        child_id = None
        span = 12
        if isinstance(child, str):
            child_id = child
        elif isinstance(child, dict):
            layout = child.get("layout") if isinstance(child.get("layout"), dict) else {}
            span = layout.get("span", 12)
            if isinstance(child.get("ref"), str):
                child_id = child["ref"]
        block_html = _render_element(spec, child_id) if child_id and child_id in elements else ""
        if not block_html:
            continue
        try:
            span = int(float(span))
        except (TypeError, ValueError):
            span = 12
        span = max(1, min(12, span))
        items.append(f'<div class="qbh-grid-item" style="--qbh-span: {span}">{block_html}</div>')
    return '<div class="qbh-grid">' + "".join(items) + "</div>"


_SUMMARY_VARIANTS = ("banner", "minimal", "callout", "accent")


def _ssr_exec_summary_card(props):
    variant = str(props.get("variant") or "banner").strip().lower()
    if variant not in _SUMMARY_VARIANTS:
        variant = "banner"
    parts = [f'<div class="qbh-summary-card qbh-summary-{variant}" data-qb-summary="">',
             f'<p class="qbh-summary-text">{_esc(props.get("summary") or "")}</p>']
    if props.get("riskNote"):
        parts.append(f'<p class="qbh-risk-note">风险与边界：{_esc(props["riskNote"])}</p>')
    parts.append("</div>")
    return "".join(parts)


_THESIS_LABELS = {"bull": "多", "bear": "空", "catalyst": "催化", "risk": "风险"}


def _ssr_thesis_list(props):
    items = props.get("items") if isinstance(props.get("items"), list) else []
    cards = []
    for item in items:
        item = item if isinstance(item, dict) else {}
        head = f'<span class="qbh-thesis-asset">{_esc(item.get("asset") or item.get("name") or "")}</span>'
        if item.get("code"):
            head += f'<span class="qbh-thesis-code">{_esc(item["code"])}</span>'
        rows = []
        for kind in ("bull", "bear", "catalyst", "risk"):
            text = item.get(kind)
            if text is None or text == "":
                continue
            rows.append(f'<div class="qbh-thesis-row qbh-tone-{kind}">'
                        f'<span class="qbh-thesis-label">{_THESIS_LABELS[kind]}</span>'
                        f'<span class="qbh-thesis-text">{_esc(text)}</span></div>')
        cards.append(f'<div class="qbh-thesis"><div class="qbh-thesis-head">{head}</div>'
                     f'<div class="qbh-thesis-rows">{"".join(rows)}</div></div>')
    return '<div class="qbh-thesis-grid">' + "".join(cards) + "</div>"


def _ssr_kpi_strip(props):
    items = props.get("items") if isinstance(props.get("items"), list) else []
    kpis = []
    for item in items:
        item = item if isinstance(item, dict) else {}
        value = item.get("value")
        if _finite(value) is not None:
            value_html = _esc(fmt_number(value, item.get("digits")))
        else:
            value_html = _esc("—" if value is None else value)
        change = _finite(item.get("change"))
        change_html = ""
        if change is not None:
            tone = "qbh-up" if change > 0 else ("qbh-down" if change < 0 else "qbh-flat")
            sign = "+" if change > 0 else ""
            change_html = f'<span class="qbh-kpi-change {tone}">{sign}{_esc(fmt_number(change, 2))}%</span>'
        date_html = f'<span class="qbh-kpi-date">{_esc(item["asOf"])}</span>' if item.get("asOf") else ""
        kpis.append(f'<div class="qbh-kpi" data-qb-metric="">'
                    f'<span class="qbh-kpi-label">{_esc(item.get("label") or "")}</span>'
                    f'<div class="qbh-kpi-value">{value_html}</div>{change_html}{date_html}</div>')
    return '<div class="qbh-kpis">' + "".join(kpis) + "</div>"


def _ssr_pivot_compare_table(props):
    cols = props.get("columns") if isinstance(props.get("columns"), list) else []
    head = '<th class="qbh-pivot-label">指标</th>' + "".join(
        f"<th>{_esc((c or {}).get('label') if isinstance(c, dict) else c)}</th>" for c in cols)
    rows_html = []
    for row_src in props.get("rows") if isinstance(props.get("rows"), list) else []:
        row = row_src if isinstance(row_src, dict) else {}
        cells = [f'<th class="qbh-pivot-label">{_esc(row.get("label") or "")}</th>']
        values = row.get("values") if isinstance(row.get("values"), list) else []
        for index in range(len(cols)):
            cells.append(f"<td>{_cell_text(values[index] if index < len(values) else None, row.get('digits'))}</td>")
        rows_html.append("<tr>" + "".join(cells) + "</tr>")
    table = f'<table class="qbh-table qbh-pivot-table"><thead><tr>{head}</tr></thead><tbody>{"".join(rows_html)}</tbody></table>'
    return f'<div class="qb-table-scroll">{table}</div>'


def _ssr_ranked_screener_table(props):
    cols = [c for c in (props.get("columns") if isinstance(props.get("columns"), list) else [])
            if isinstance(c, dict)]
    rows_in = props.get("rows") if isinstance(props.get("rows"), list) else []
    rank_by = str(props.get("rankBy") or (cols[0].get("key") if cols and cols[0].get("key") else "score"))
    limit_raw = _finite(props.get("limit"))
    limit = int(limit_raw) if limit_raw is not None and limit_raw > 0 else 0
    order = "asc" if props.get("rankOrder") == "asc" else "desc"
    sign = 1 if order == "asc" else -1

    def _sort_value(row):
        return _finite((row or {}).get(rank_by))

    sorted_rows = sorted(rows_in, key=lambda r: (_sort_value(r) is None,
                                                 sign * (_sort_value(r) or 0) if _sort_value(r) is not None else 0))
    if limit > 0:
        sorted_rows = sorted_rows[:limit]
    bar_max = {}
    for col in cols:
        peak = 0.0
        for row in sorted_rows:
            number = abs(_finite((row or {}).get(col.get("key"))) or 0)
            if number > peak:
                peak = number
        bar_max[col.get("key")] = peak

    def _rank_label(key):
        for col in cols:
            if str(col.get("key")) == key:
                return str(col.get("label") or key)
        return key

    body_rows = []
    for rank, row_src in enumerate(sorted_rows, start=1):
        row = row_src if isinstance(row_src, dict) else {}
        rank_value = _finite(row.get(rank_by))
        attrs = (f' data-qb-rank-value="{_esc_attr("" if rank_value is None else rank_value)}"'
                 f' data-qb-rank-member="{_esc_attr(row.get("name") or "")}"')
        cells = [f'<td class="qbh-rank-no">{rank}</td>',
                 f'<td class="qbh-rank-name"><span class="qbh-rank-name-text">{_esc(row.get("name") or "—")}</span>'
                 + (f'<span class="qbh-rank-code">{_esc(row["code"])}</span>' if row.get("code") else "") +
                 "</td>"]
        for col in cols:
            raw = row.get(col.get("key"))
            number = _finite(raw)
            if number is not None:
                td_class = "qbh-col-bar" if col.get("bar") else "qbh-num"
                cell = f'<td class="{td_class}">{_esc(fmt_number(number, col.get("digits")))}</td>'
                if col.get("bar"):
                    peak = bar_max.get(col.get("key")) or 1
                    pct = max(2, int(abs(number) / peak * 100 + 0.5))
                    tone = " qbh-bar-neg" if number < 0 else ""
                    cell = cell[:-len("</td>")] + (f'<div class="qbh-bar{tone}">'
                                                   f'<span class="qbh-bar-fill" style="width: {pct}%"></span></div></td>')
            elif isinstance(raw, str) and raw.strip():
                # v23：非空字符串文本列（如 多/空、行业、标签）原样转义渲染，
                # 不再被 _finite 洗成 —（qbh-text 左对齐，不套 qbh-num）。
                cell = f'<td class="qbh-text">{_esc(raw)}</td>'
            else:
                cell = '<td class="qbh-num">—</td>'
            cells.append(cell)
        body_rows.append(f"<tr{attrs}>" + "".join(cells) + "</tr>")
    head_cells = ['<th class="qbh-rank-no">排名</th>', "<th>名称</th>"] + [
        f"<th>{_esc(col.get('label') or col.get('key') or '')}</th>" for col in cols]
    table = (f'<table class="qbh-table qbh-rank-table" data-qb-primary-ranking="1" '
             f'data-qb-rank-order="{order}" data-qb-rank-by="{_esc_attr(_rank_label(rank_by))}">'
             f'<thead><tr>{"".join(head_cells)}</tr></thead><tbody>{"".join(body_rows)}</tbody></table>')
    return f'<div class="qb-table-scroll">{table}</div>'


def _ssr_quant_chart(props):
    parts = []
    if props.get("readHint"):
        parts.append(f'<p class="qbh-read-hint">{_esc(props["readHint"])}</p>')
    parts.append('<div class="qbh-chart" data-qb-chart=""></div>')
    return "".join(parts)


def _ssr_accordion_detail(props):
    open_attr = ' open=""' if props.get("open") is True else ""
    body = []
    if props.get("text"):
        body.append(f'<p class="qbh-accordion-text">{_esc(props["text"])}</p>')
    table = props.get("table")
    if isinstance(table, dict) and isinstance(table.get("columns"), list) and isinstance(table.get("rows"), list):
        head = "".join(f"<th>{_esc(c)}</th>" for c in table["columns"])
        rows_html = []
        for row in table["rows"]:
            cells = "".join(f"<td>{_cell_text(cell, 2)}</td>" for cell in (row if isinstance(row, list) else []))
            rows_html.append(f"<tr>{cells}</tr>")
        inner = (f'<table class="qbh-table"><thead><tr>{head}</tr></thead>'
                 f"<tbody>{''.join(rows_html)}</tbody></table>")
        body.append(f'<div class="qb-table-scroll">{inner}</div>')
    return (f'<details class="qbh-accordion"{open_attr}>'
            f'<summary class="qbh-accordion-summary">{_esc(props.get("title") or "详细说明")}</summary>'
            f'<div class="qbh-accordion-body">{"".join(body)}</div></details>')


def _ssr_custom_slot(props):
    """CustomSlot SSR：可选副标题 + 受控 HTML 原文（已过校验器安全门禁）。"""
    parts = []
    if props.get("subtitle"):
        parts.append(f'<p class="qbh-custom-slot-sub">{_esc(props["subtitle"])}</p>')
    html = props.get("html")
    parts.append(f'<div class="qbh-custom-slot-body">{html if isinstance(html, str) else ""}</div>')
    return "".join(parts)


_SSR_BY_TYPE = {
    "ResearchHeader": _ssr_research_header,
    "ExecSummaryCard": _ssr_exec_summary_card,
    "ThesisList": _ssr_thesis_list,
    "KpiStrip": _ssr_kpi_strip,
    "PivotCompareTable": _ssr_pivot_compare_table,
    "RankedScreenerTable": _ssr_ranked_screener_table,
    "QuantChart": _ssr_quant_chart,
    "AccordionDetail": _ssr_accordion_detail,
    "CustomSlot": _ssr_custom_slot,
}


def _scope_custom_slot_css(css_text, element_id):
    """把 CustomSlot 的 props.css 逐条规则前缀为 [data-qb-block="<id>"] 作用域。

    必须用 data-qb-block 属性选择器而非 #blk_xxx：官网预设风格模式下
    _wrap_page_block 会把嵌套 blk_* DOM id 重命名为 qbhe-*，而 data-qb-block
    属性永远保留原 id（runtime mount/hydrate 契约不变）。跳过 @media/@keyframes
    头与 CSS 注释；@keyframes 内部步进不作用域化，@media 内层规则逐条作用域化。
    """
    if not isinstance(css_text, str) or not css_text.strip():
        return ""
    text = css_text
    n = len(text)
    prefix = f'[data-qb-block="{_esc_attr(element_id)}"] '

    def _close_of(start):
        depth = 0
        for i in range(start, n):
            ch = text[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return i
        return -1

    out = []
    pos = 0
    while pos < n:
        if text[pos].isspace():
            pos += 1
            continue
        if text.startswith("/*", pos):
            end = text.find("*/", pos + 2)
            end = n if end == -1 else end + 2
            out.append(text[pos:end])
            pos = end
            continue
        brace = text.find("{", pos)
        if brace == -1:
            out.append(text[pos:])
            break
        header = text[pos:brace].strip()
        close = _close_of(brace)
        if close == -1:
            out.append(text[pos:])
            break
        body = text[brace + 1:close]
        if header.startswith("@"):
            if re.match(r"@keyframes", header, re.I):
                out.append(text[pos:close + 1])
            else:
                out.append(header + "{" + _scope_custom_slot_css(body, element_id) + "}")
        else:
            selectors = ", ".join(prefix + sel.strip() for sel in header.split(",") if sel.strip())
            out.append(selectors + "{" + body + "}")
        pos = close + 1
    return "".join(out)


def _custom_slot_css(spec):
    """收集整页所有 CustomSlot 的作用域化 CSS（components css 之后、theme 之前拼接）。"""
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    chunks = []
    for key, node in elements.items():
        if isinstance(node, dict) and node.get("type") == "CustomSlot":
            props = node.get("props") if isinstance(node.get("props"), dict) else {}
            css_text = props.get("css")
            if isinstance(css_text, str) and css_text.strip():
                chunks.append(_scope_custom_slot_css(css_text, str(key)))
    return "\n".join(chunks)


def _render_element(spec, element_id):
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    node = elements.get(element_id)
    if not isinstance(node, dict):
        return ""
    node_type = str(node.get("type") or "")
    if node_type not in _SSR_BY_TYPE and node_type != "SectionGrid":
        return ""
    props_raw = node.get("props") if isinstance(node.get("props"), dict) else {}
    ds_key = str(props_raw.get("dataSource") or "")
    info = _source_info(spec, ds_key)
    props = HSV._deref(props_raw, info["data"])
    if node_type == "RankedScreenerTable":
        # v23：props.rows 缺失/为空时自动回退 dataSource 对应快照（或 LIVE 初始
        # SNAPSHOT 径）的 rows —— 与 runtime COMPONENTS.RankedScreenerTable 同口径，
        # 避免只绑数据源未复制行数据时 SSR 渲染空 <tbody>（verify_page 已拦截）。
        rows_bound = props.get("rows")
        if not isinstance(rows_bound, list) or not rows_bound:
            snap_rows = info["data"].get("rows") if isinstance(info.get("data"), dict) else None
            if isinstance(snap_rows, list) and snap_rows:
                props = dict(props)
                props["rows"] = snap_rows
    own_title = node_type in ("ResearchHeader", "AccordionDetail")
    show_head_title = (not own_title) and bool(props.get("title"))
    head = ""
    if show_head_title or ds_key:
        head_html = ""
        if show_head_title:
            head_html += f'<h2 class="qbh-block-title">{_esc(props["title"])}</h2>'
        if ds_key:
            head_html += _badge(info)
        head = f'<div class="qbh-block-head">{head_html}</div>'
    if node_type == "SectionGrid":
        body = _ssr_section_grid(props, spec, node)
    else:
        body = _SSR_BY_TYPE[node_type](props)
    return (f'<section id="{_esc_attr(element_id)}" data-qb-block="{_esc_attr(element_id)}" '
            f'class="qbh-block qbh-{_kebab(node_type)}">{head}{body}</section>')


# ── 引导脚本：QuantChart 原位换装 + 同数据回退表 + mount（不改 runtime） ────
BOOT_JS = """(function () {
'use strict';
function chartTable(opt) {
  /* QBCharts.render 要求 config.table（同数据完整回退表）；由已解析的 option 反推。 */
  try {
    var series = (opt.series || []).filter(function (s) { return Array.isArray(s.data); });
    if (!series.length) return null;
    var xData = opt.xAxis && Array.isArray(opt.xAxis.data) ? opt.xAxis.data : null;
    var yCats = !xData && opt.yAxis && Array.isArray(opt.yAxis.data) ? opt.yAxis.data : null;
    if (xData && xData.length) {
      var cols = ['类别'].concat(series.map(function (s) { return s.name || '系列'; }));
      var rows = xData.map(function (c, i) {
        return [c].concat(series.map(function (s) { return s.data[i] == null ? '—' : s.data[i]; }));
      });
      return {columns: cols, rows: rows};
    }
    if (yCats && yCats.length) {
      var head = [series[0].name || '数值', '名称'];
      var body = yCats.map(function (name, i) {
        var v = series[0] ? series[0].data[i] : null;
        return [v == null ? '—' : v, name];
      });
      return {columns: head, rows: body};
    }
    var len = 0;
    series.forEach(function (s) { if (s.data.length > len) len = s.data.length; });
    var idxCols = ['序号'].concat(series.map(function (s) { return s.name || '系列'; }));
    var idxRows = [];
    for (var i = 0; i < len; i++) {
      idxRows.push([i + 1].concat(series.map(function (s) {
        return s.data[i] == null ? '—' : s.data[i];
      })));
    }
    return {columns: idxCols, rows: idxRows};
  } catch (e) { return null; }
}
function boot() {
  var root = document.querySelector('[data-qb-hybrid-root]');
  var specEl = document.getElementById('qb-hybrid-spec');
  if (!root || !specEl || !window.QBHybrid) return;
  var spec;
  try { spec = JSON.parse(specEl.textContent); } catch (e) { return; }
  if (typeof window.qbLoad !== 'function') {
    window.qbLoad = function () { try { window.QBHybrid.hydrate(root, spec); } catch (e) {} };
  }
  try {
    var blocks = {};
    Array.prototype.forEach.call(root.querySelectorAll('[data-qb-block]'), function (el) {
      blocks[el.getAttribute('data-qb-block')] = el;
    });
    Object.keys(spec.elements || {}).forEach(function (id) {
      var node = spec.elements[id];
      if (!node || node.type !== 'QuantChart') return;
      var fresh = window.QBHybrid.renderElement(spec, id);
      var old = blocks[id];
      if (fresh && old && old.parentNode) old.parentNode.replaceChild(fresh, old);
    });
    Array.prototype.forEach.call(root.querySelectorAll('[data-qb-chart]'), function (el) {
      var cfg = el.__qbChartConfig;
      if (cfg && !cfg.table) {
        var table = chartTable(cfg.option);
        if (table && table.rows.length) cfg.table = table;
      }
    });
  } catch (e) { /* 换装失败保留 SSR 静态快照，不阻塞 mount */ }
  window.QBHybrid.mount(root, spec);
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
else boot();
})();"""


def _spec_script_html(spec):
    payload = json.dumps(spec, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f'<script type="application/json" id="qb-hybrid-spec">{payload}</script>'


_THEME_PRESETS = {
    "clean-white": {"bg": "#FFFFFF", "primary": "#1E3A5F", "accent": "#EA580C"},
    "research-warm-navy": {"bg": "#FFFFFF", "primary": "#1E3A5F", "accent": "#EA580C"},
    "slate-terminal": {"bg": "#FFFFFF", "primary": "#0F172A", "accent": "#2563EB"},
    "emerald-value": {"bg": "#FFFFFF", "primary": "#065F46", "accent": "#D97706"},
    "crimson-macro": {"bg": "#FFFFFF", "primary": "#7F1D1D", "accent": "#B45309"},
}
_SAFE_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _theme_style_override(theme):
    """按 spec.theme（preset + 可选 hex 色值）生成安全 CSS 变量，默认纯白底 #FFFFFF。"""
    if not isinstance(theme, dict):
        return ""
    preset = _THEME_PRESETS.get(str(theme.get("preset") or "").strip(), {})
    bg = str(theme.get("bg") or preset.get("bg") or "#FFFFFF").strip()
    primary = str(theme.get("primary") or preset.get("primary") or "").strip()
    accent = str(theme.get("accent") or preset.get("accent") or "").strip()
    surface = str(theme.get("surface") or "").strip()
    border = str(theme.get("border") or "").strip()
    decls = []
    page_bg = bg if _SAFE_HEX_RE.match(bg) else "#FFFFFF"
    decls.append(f"--qbh-bg:{page_bg}")
    if _SAFE_HEX_RE.match(primary):
        decls.append(f"--qbh-navy:{primary}")
    if _SAFE_HEX_RE.match(accent):
        decls.append(f"--qbh-orange:{accent}")
    if _SAFE_HEX_RE.match(surface):
        decls.append(f"--qbh-card:{surface}")
    if _SAFE_HEX_RE.match(border):
        decls.append(f"--qbh-border:{border}")
    return (f".qb-bespoke-main{{--qbh-page-bg:{page_bg};background:{page_bg}}}"
            f".qbh-root,[data-qb-hybrid-root]{{{';'.join(decls)}}}")


# ── 官网预设风格（QB_HOST_PAGE_STYLE / page_style）锚点区块 ────────────────
# page_style.apply 要求产物满足 page_blocks.inspect（html 启用 data-qb-page-blocks
# 后须有 1-48 个顶级 blk_* 区块）。hybrid-v1 的 SSR section id 是 spec 元素 id
# （可嵌套、可带 blk_ 前缀），因此套用预设风格时：
# 1. 给首个 h1（缺省回退 .qbh-block-title）加锚 id，并把整个 .qbh-root 包进唯一
#    顶级 <section id="blk_hybrid_page"> 区块（aria-labelledby + data-block-purpose）；
# 2. DOM 上其余 id 若以 blk_ 开头则改名 qbhe-<原id>（data-qb-block 保留原 id，
#    runtime mount/hydrate 契约不受影响），避免嵌套业务区块被 page_blocks 拒绝。
HYBRID_PAGE_BLOCK_ID = "blk_hybrid_page"
HYBRID_PAGE_HEADING_ID = "qbh_page_heading"
HYBRID_PAGE_BLOCK_PURPOSE = "hybrid-v1 研报主体内容：官网预设风格与定点修改的自动锚点区块"
_BLK_DOM_ID_RE = re.compile(r'id="(blk_[a-z0-9][a-z0-9_-]{0,59})"')


def _wrap_page_block(root_html):
    """active_style 非空时把 .qbh-root 包成唯一顶级合法业务区块，返回包装后的 HTML。"""
    heading_id = ""
    h1 = re.search(r"<h1\b[^>]*>", root_html)
    if h1 and 'id="' not in h1.group(0):
        heading_id = HYBRID_PAGE_HEADING_ID
        root_html = (root_html[:h1.start()] + h1.group(0)[:-1] + f' id="{heading_id}">'
                     + root_html[h1.end():])
    if not heading_id:
        h2 = re.search(r'<h2 class="qbh-block-title"[^>]*>', root_html)
        if h2 and 'id="' not in h2.group(0):
            heading_id = HYBRID_PAGE_HEADING_ID
            root_html = (root_html[:h2.start()] + h2.group(0)[:-1] + f' id="{heading_id}">'
                         + root_html[h2.end():])
    root_html = _BLK_DOM_ID_RE.sub(r'id="qbhe-\1"', root_html)
    labelled = f' aria-labelledby="{heading_id}"' if heading_id else ""
    return (f'<section id="{HYBRID_PAGE_BLOCK_ID}" class="qbh-page-block"{labelled} '
            f'data-block-purpose="{HYBRID_PAGE_BLOCK_PURPOSE}">{root_html}</section>')


def build_fragment(spec, active_style=None):
    """spec → 中间业务片段（root div + SSR 快照 + CSS + runtime + 引导）。

    active_style 非空（用户显式选择官网预设风格）时：跳过 _theme_style_override
    （不让 Agent 的 spec.theme 覆盖官网风格配色），并把内容包成唯一顶级合法业务
    区块以满足 page_style.apply 的 page_blocks 契约。
    """
    layout = ""
    theme = spec.get("theme")
    if isinstance(theme, dict):
        layout = str(theme.get("layoutVariant") or "")
    root_html = _render_element(spec, str(spec.get("root") or ""))
    if active_style:
        root_html = _wrap_page_block(root_html)
    css = COMPONENTS_CSS_PATH.read_text(encoding="utf-8").strip()
    custom_css = _custom_slot_css(spec)
    theme_css = "" if active_style else _theme_style_override(theme)
    runtime = RUNTIME_JS_PATH.read_text(encoding="utf-8").strip()
    parts = [
        f'<div class="qbh-root" data-qb-hybrid-root="1" data-qb-page-design="{RENDER_ENGINE}" '
        f'data-qb-layout-variant="{_esc_attr(layout)}">',
        root_html,
        "</div>",
        "<style>\n" + css + ("\n" + custom_css if custom_css else "")
        + ("\n" + theme_css if theme_css else "") + "\n</style>",
        "<script>\n" + runtime + "\n</script>",
        "<script>\n" + BOOT_JS + "\n</script>",
    ]
    return "\n".join(parts)


def _align_credential_roles(spec, credentials):
    """若 LIVE dataSource 的 credentialRole 与已注册 credentials 仅有单角色或按 id 匹配，自动对齐。"""
    if not isinstance(spec, dict) or not isinstance(credentials, list) or not credentials:
        return spec
    valid_roles = [str(c.get("role_id") or "").strip() for c in credentials if isinstance(c, dict) and c.get("role_id")]
    id_to_role = {str(c.get("id") or "").strip(): str(c.get("role_id") or "").strip()
                  for c in credentials if isinstance(c, dict) and c.get("id") and c.get("role_id")}
    sources = spec.get("dataSources")
    if not isinstance(sources, dict) or not valid_roles:
        return spec
    patched = dict(spec)
    new_sources = {}
    for k, cfg in sources.items():
        if not isinstance(cfg, dict) or cfg.get("mode") != "LIVE":
            new_sources[k] = cfg
            continue
        role = str(cfg.get("credentialRole") or "").strip()
        if role in valid_roles:
            new_sources[k] = cfg
        elif role in id_to_role:
            new_sources[k] = {**cfg, "credentialRole": id_to_role[role]}
        elif len(valid_roles) == 1:
            new_sources[k] = {**cfg, "credentialRole": valid_roles[0]}
        else:
            new_sources[k] = cfg
    patched["dataSources"] = new_sources
    return patched


def compile_hybrid_spec(spec, *, out_file, task_id="", expected_title=None,
                        credentials=None, asset_info=None,
                        page_style=None, page_style_override=None):
    """校验 → SSR 预渲染 → cmd_compile 装配 ShareShell 固定外框 → 单文件 HTML。

    page_style / page_style_override：官网「选风格」透传（QB_HOST_PAGE_STYLE 环境变量
    或参数）；生效的官网预设风格（financial_terminal / research_report）优先于
    spec.theme 配色，并在装配完成后由 page_style.apply 注入受控样式表。
    """
    spec = _align_credential_roles(spec, credentials)
    validation = HSV.validate_spec(spec, expected_title=expected_title or None)
    if not validation.get("ok"):
        return {"code": 1, "error": "HYBRID_SPEC_INVALID",
                "problems": validation.get("problems") or [],
                "fix_hints": validation.get("fix_hints") or {},
                "elapsed_ms": validation.get("elapsed_ms")}
    active_style = PS.selected_style({
        "page_style": None if str(page_style or "").strip() == "custom" else page_style,
        "page_style_override": page_style_override,
    }) or ""
    if active_style:
        try:
            PS.latest(active_style)
        except PS.StyleError as exc:
            return {"code": 1, "error": "HYBRID_PAGE_STYLE_INVALID",
                    "problems": [str(exc)],
                    "fix_hints": {"HYBRID_PAGE_STYLE_INVALID":
                                  "page_style 仅支持 financial_terminal 或 research_report；"
                                  "传 page_style_override=custom 可跳过官网预设风格。"}}
    out_path = CCP._resolve(str(out_file))
    fragment_path = str(Path(out_path).parent / (Path(out_path).stem + ".hybrid-fragment.html"))
    Path(fragment_path).parent.mkdir(parents=True, exist_ok=True)
    Path(fragment_path).write_text(build_fragment(spec, active_style=active_style),
                                   encoding="utf-8", newline="\n")
    compile_params = {"template": fragment_path, "out_file": str(out_path),
                      "page_design": RENDER_ENGINE}
    if task_id:
        compile_params["task_id"] = str(task_id)
    if expected_title:
        compile_params["expected_title"] = str(expected_title)
    if isinstance(credentials, list) and credentials:
        compile_params["credentials"] = credentials
    if asset_info is not None:
        compile_params["asset_info"] = asset_info
    try:
        compiled = CCP.cmd_compile(compile_params)
    except (ValueError, OSError) as exc:
        return {"code": 1, "error": "HYBRID_COMPILE_FAILED",
                "problems": [str(exc)], "fix_hints": {}}
    if not (isinstance(compiled, dict) and compiled.get("code") == 0):
        problems = [str(item) for item in (compiled.get("problems") or [])] if isinstance(compiled, dict) else []
        if not problems:
            problems = [str((compiled or {}).get("message") or "compile_bespoke_page 编译失败")]
        return {"code": 1, "error": "HYBRID_COMPILE_FAILED", "problems": problems,
                "fix_hints": {}, "warnings": (compiled or {}).get("warnings") or []}
    # 装配后注入 qb-hybrid-spec JSON script（fragment 管线会剥掉 script 属性，
    # 裸 JSON 若作为普通 <script> 会成语法错误，必须在装配完成后原样注入）。
    html = inject_spec_script(Path(out_path).read_text(encoding="utf-8"), spec)
    # <html> 保留 data-qb-render-engine="hybrid-v1"（data-qb-page-blocks 由固定外框自带）
    match = _HTML_OPEN_RE.search(html)
    if match and "data-qb-render-engine" not in match.group(0):
        html = html[:match.start()] + match.group(0)[:-1] + f' data-qb-render-engine="{RENDER_ENGINE}">' \
            + html[match.end():]
        Path(out_path).write_text(html, encoding="utf-8", newline="\n")
    # 官网预设风格：装配完成后注入受控样式表与根标记（保留 render-engine 与
    # page-blocks 声明），并回写产物。apply 内部已校验 page_blocks 语义区块完整。
    if active_style:
        try:
            html = PS.apply(html, active_style)
            PS.validate_candidate(html, expected=active_style)
        except (PS.StyleError, PB.BlockError, ValueError) as exc:
            return {"code": 1, "error": "HYBRID_PAGE_STYLE_FAILED",
                    "problems": [f"page_style={active_style} 应用或校验失败：{exc}"],
                    "fix_hints": {"HYBRID_PAGE_STYLE_FAILED":
                                  "检查 spec 根部是否含 1-50 字的主标题 h1 与合法结构；"
                                  "必要时传 page_style_override=custom 跳过官网预设风格。"}}
        Path(out_path).write_text(html, encoding="utf-8", newline="\n")
    size = len(html.encode("utf-8"))
    if size > MAX_PAGE_BYTES:
        return {"code": 1, "error": "HYBRID_COMPILE_FAILED",
                "problems": [f"页面超过 2MB: {size} bytes"], "fix_hints": {}}
    result = {"code": 0, "out_file": str(out_path), "fragment_file": fragment_path,
            "render_engine": RENDER_ENGINE, "size": size,
            "validation_elapsed_ms": validation.get("elapsed_ms"),
            "warnings": (compiled.get("warnings") or [])[:6],
            "soft_warnings": (compiled.get("soft_warnings") or [])[:6]}
    if active_style:
        result["page_style"] = active_style
        result["page_style_revision"] = PS.latest(active_style)[1]
    return result


def inject_spec_script(compiled_html, spec):
    """把 qb-hybrid-spec JSON script 注入编译产物（tail 共享 JS 之前）。

    cmd_compile 的 fragment 管线会剥掉内联 <script> 的属性重包 <script>，
    会丢 id/type 且裸 JSON 会成语法错误，因此 spec 注入放在装配之后。
    """
    anchor = "<!-- QB_SHELL_JS_START -->"
    script = _spec_script_html(spec)
    if anchor in compiled_html:
        return compiled_html.replace(anchor, script + "\n" + anchor, 1)
    match = re.search(r"</body\s*>", compiled_html, re.I)
    if match:
        return compiled_html[:match.start()] + script + "\n" + compiled_html[match.start():]
    return compiled_html


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(json.dumps({"code": 1, "message": "USAGE: python hybrid_compiler.py @spec.json [out.html] [expected_title]"},
                         ensure_ascii=False))
        return 1
    try:
        spec = HSV.load_spec(argv[0])
    except (OSError, ValueError) as exc:
        print(json.dumps({"code": 1, "error": "HYBRID_SPEC_FILE_INVALID", "problems": [str(exc)]},
                         ensure_ascii=False))
        return 1
    out_file = argv[1] if len(argv) > 1 else str(Path(CCP.C.SKILL_ROOT) / "output" / "pages" /
                                                 (Path(argv[0]).stem + "-hybrid.html"))
    result = compile_hybrid_spec(spec, out_file=out_file,
                                 expected_title=(argv[2] if len(argv) > 2 else "") or None)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("code") == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
