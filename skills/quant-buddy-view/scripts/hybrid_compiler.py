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
只对 QuantChart / BacktestChart 区块用 QBHybrid.renderElement 原位替换（补
__qbChartConfig 与交互绑定），随后 initCharts / hydrate 全部复用运行时既有链路。
R6-A 起允许修改 assets/hybrid-runtime.js（BacktestChart/HeatmapChart 等）：
修改运行时须同步维护本编译器 SSR 一致性与 tests/ 下的回归测试
（JS 运行时与 scripts/hybrid_backtest_math.py 参考实现 <1e-9 精度对照）。
"""

import json
import math
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import compile_bespoke_page as CCP
import hybrid_backtest_math as IBM
import hybrid_spec_validator as HSV
import page_blocks as PB
import page_style as PS

ASSETS_DIR = Path(CCP.ASSETS_DIR)
RUNTIME_JS_PATH = ASSETS_DIR / "hybrid-runtime.js"
COMPONENTS_CSS_PATH = ASSETS_DIR / "hybrid-components.css"
MAX_PAGE_BYTES = CCP.MAX_PAGE_BYTES

RENDER_ENGINE = "hybrid-v1"
_HTML_OPEN_RE = re.compile(r"<html\b[^>]*>", re.I)

# P0（2026-12-29）首屏证据口径对齐：图表与数据组件容器统一输出
# data-qb-chart-evidence="1"，浏览器 firstScreenEvidence 用同一选择器识别。
# 与 hybrid_spec_validator.FIRST_SCREEN_EVIDENCE_TYPES 保持同一来源；
# KpiStrip/RankedScreenerTable 已有 data-qb-metric / data-qb-rank-order 标记，
# 不重复输出，避免破坏已有 DOM/CSS/单测断言。
_CHART_EVIDENCE_TYPES = HSV.FIRST_SCREEN_EVIDENCE_TYPES - {"KpiStrip", "RankedScreenerTable"}


# ── 文本与数字格式（与 runtime fmtNumber / cellText 同口径） ──────────────
def _esc(text):
    return str(text if text is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _esc_attr(text):
    return _esc(text).replace('"', "&quot;")


def _finite(value):
    try:
        if isinstance(value, (dict, list, bool)):
            return None
        if isinstance(value, str) and not value.strip():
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


# ── RankedScreenerTable 代码/文本列判定（与 runtime isTextCol 逐项镜像一致） ──
_CODE_COL_TOKENS = ("代码", "股票代码", "证券代码", "合约代码",
                    "code", "symbol", "ticker", "ts_code")
_DECIMAL_COL_HINTS = ("%", "％", "率", "涨幅", "涨跌", "收益", "回撤", "价", "净值",
                      "pe", "pb", "roe", "roa", "sharpe", "pct", "ret", "price", "close", "nav")
_LEADING_ZERO_CODE_RE = re.compile(r"^0\d+$")


def _is_decimal_col_hint(col):
    if not isinstance(col, dict):
        return False
    text = f"{col.get('key') or ''} {col.get('label') or ''}".lower()
    return any(tok in text for tok in _DECIMAL_COL_HINTS)


def _is_code_col_token(value):
    return str(value if value is not None else "").strip().lower() in _CODE_COL_TOKENS


def _is_text_col(col):
    if not isinstance(col, dict):
        return False
    if col.get("type") == "text" or col.get("format") == "text":
        return True
    return _is_code_col_token(col.get("key")) or _is_code_col_token(col.get("label"))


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


# ── P0（2026-12-30）两级布局 IR：Page -> SemanticBand -> ColumnSlot ─────────
# 组件元数据注册表（声明式，避免散落硬编码 if）：
#   force_full_width        一律独占全宽 Band（ResearchHeader/AccordionDetail）
#   is_dynamic_cardinality  组件类型具备动态基数能力；实际动态 = 能力 ∧
#                           （绑定 LIVE 数据源 ∨ props.dynamicCardinality=true）
#   long_table_full_width   数据行数 >10 或渲染列数 ≥7 时强制全宽
#   can_live_in_sidebar     允许与主视觉并排（P1 ColumnStack 配平用）
#   min_width_px            组件可读最小宽度（P1 配平参考，P0 仅声明）
# 与 assets/hybrid-runtime.js LAYOUT_META/effectiveSpan 逐项镜像，保证
# Python SSR 与浏览器 LIVE 刷新/无 SSR mount 的布局判定绝不脑裂。
COMPONENT_LAYOUT_META = {
    "ResearchHeader":      {"force_full_width": True,  "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": False, "min_width_px": 280},
    "ExecSummaryCard":     {"force_full_width": False, "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": True,  "min_width_px": 260},
    "ThesisList":          {"force_full_width": False, "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": True,  "min_width_px": 280},
    "KpiStrip":            {"force_full_width": False, "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": True,  "min_width_px": 240},
    "PivotCompareTable":   {"force_full_width": False, "is_dynamic_cardinality": False, "long_table_full_width": True,  "can_live_in_sidebar": False, "min_width_px": 320},
    "RankedScreenerTable": {"force_full_width": False, "is_dynamic_cardinality": True,  "long_table_full_width": True,  "can_live_in_sidebar": False, "min_width_px": 360},
    "QuantChart":          {"force_full_width": False, "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": True,  "min_width_px": 320},
    "BacktestChart":       {"force_full_width": False, "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": False, "min_width_px": 360},
    "HeatmapChart":        {"force_full_width": False, "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": False, "min_width_px": 360},
    "ValuationGauge":      {"force_full_width": False, "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": True,  "min_width_px": 280},
    "SignalBoard":         {"force_full_width": False, "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": True,  "min_width_px": 300},
    "ScenarioMatrix":      {"force_full_width": False, "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": False, "min_width_px": 480},
    "EventStudyChart":     {"force_full_width": False, "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": False, "min_width_px": 360},
    "KlineChart":          {"force_full_width": False, "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": False, "min_width_px": 360},
    "ScatterQuadrant":     {"force_full_width": False, "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": False, "min_width_px": 360},
    "AccordionDetail":     {"force_full_width": True,  "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": False, "min_width_px": 280},
    "CustomSlot":          {"force_full_width": False, "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": True,  "min_width_px": 240},
    "SectionGrid":         {"force_full_width": False, "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": False, "min_width_px": 320},
    "TabGroup":            {"force_full_width": False, "is_dynamic_cardinality": False, "long_table_full_width": False, "can_live_in_sidebar": False, "min_width_px": 360},
}

LONG_TABLE_ROW_LIMIT = 10   # 行数 >10 → 全宽；榜单同时默认 Top10 折叠展开
WIDE_TABLE_COL_LIMIT = 7    # 渲染列数 ≥7 → 全宽
RANK_TOP_N = 10             # 长榜单默认展示前 10 行
_NAME_COL_KEYS = ("name", "名称", "股票名称")


def _layout_meta(node_type):
    return COMPONENT_LAYOUT_META.get(str(node_type or ""), {})


def _child_ref_span(child):
    """SectionGrid/TabGroup child（str 或 {ref, layout.span}）→ (ref, span)。"""
    child_id, span = None, 12
    if isinstance(child, str):
        child_id = child
    elif isinstance(child, dict):
        layout = child.get("layout") if isinstance(child.get("layout"), dict) else {}
        span = layout.get("span", 12)
        if isinstance(child.get("ref"), str):
            child_id = child["ref"]
    try:
        span = int(float(span))
    except (TypeError, ValueError):
        span = 12
    return child_id, max(1, min(12, span))


def _rank_table_shape(props, info):
    """榜单有效 (行数, 渲染列数)：rows 缺省回退快照、limit 截断、名称列去重、
    排名列计入渲染列数。与 runtime effectiveSpan 同口径。"""
    rows = props.get("rows")
    if not isinstance(rows, list) or not rows:
        snap_rows = info.get("data", {}).get("rows") if isinstance(info.get("data"), dict) else None
        rows = snap_rows if isinstance(snap_rows, list) else []
    limit_raw = _finite(props.get("limit"))
    limit = int(limit_raw) if limit_raw is not None and limit_raw > 0 else 0
    row_count = min(len(rows), limit) if limit > 0 else len(rows)
    cols = [c for c in (props.get("columns") if isinstance(props.get("columns"), list) else [])
            if isinstance(c, dict)]
    eff_cols = [c for c in cols if str(c.get("key") or "").strip().lower() not in _NAME_COL_KEYS]
    col_count = (1 if props.get("showRank") is not False else 0) + 1 + len(eff_cols)
    return row_count, col_count


def _pivot_table_shape(props):
    rows = props.get("rows") if isinstance(props.get("rows"), list) else []
    cols = props.get("columns") if isinstance(props.get("columns"), list) else []
    return len(rows), 1 + len(cols)


def _effective_span(spec, child_id, span):
    """4 条确定性排版硬规则中的强制全宽判定（规则 1/2/3）。"""
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    node = elements.get(child_id)
    if not isinstance(node, dict):
        return span
    node_type = str(node.get("type") or "")
    meta = _layout_meta(node_type)
    if meta.get("force_full_width"):
        return 12
    if node_type not in ("RankedScreenerTable", "PivotCompareTable"):
        return span
    props_raw = node.get("props") if isinstance(node.get("props"), dict) else {}
    ds_key = str(props_raw.get("dataSource") or "")
    info = _source_info(spec, ds_key)
    props = HSV._deref(props_raw, info["data"])
    if node_type == "RankedScreenerTable":
        sources = spec.get("dataSources") if isinstance(spec.get("dataSources"), dict) else {}
        cfg = sources.get(ds_key) if isinstance(sources.get(ds_key), dict) else {}
        dynamic = meta.get("is_dynamic_cardinality") and (
            cfg.get("mode") == "LIVE" or props_raw.get("dynamicCardinality") is True)
        if dynamic:
            return 12
        row_count, col_count = _rank_table_shape(props, info)
    else:
        row_count, col_count = _pivot_table_shape(props)
    if meta.get("long_table_full_width") and (
            row_count > LONG_TABLE_ROW_LIMIT or col_count >= WIDE_TABLE_COL_LIMIT):
        return 12
    return span


def build_layout_ir(spec, grid_id, children):
    """flat children → SemanticBand(band_id, layout_mode) -> ColumnSlot(slot_id,
    span, items) 两级 IR。P0 每槽 1 个组件；规则 4：行末 span 和 <12 的孤儿块
    由末槽拉伸补满 12 列，绝不留下半屏死白。P1 ColumnStack 直接在 items 上扩展。
    """
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    items = []
    for child in children if isinstance(children, list) else []:
        child_id, span = _child_ref_span(child)
        if not child_id or child_id not in elements:
            continue
        node = elements[child_id]
        node_type = str(node.get("type") or "") if isinstance(node, dict) else ""
        if node_type not in _SSR_BY_TYPE and node_type not in ("SectionGrid", "TabGroup"):
            continue
        items.append((child_id, _effective_span(spec, child_id, span)))
    bands, cur, total = [], [], 0
    for child_id, span in items:
        if span >= 12:
            if cur:
                bands.append(cur)
                cur, total = [], 0
            bands.append([(child_id, 12)])
            continue
        if total + span > 12:
            bands.append(cur)
            cur, total = [], 0
        cur.append((child_id, span))
        total += span
    if cur:
        bands.append(cur)
    ir = []
    for index, band in enumerate(bands, start=1):
        span_sum = sum(sp for _, sp in band)
        if span_sum < 12:
            last_id, last_span = band[-1]
            band = band[:-1] + [(last_id, last_span + 12 - span_sum)]
        band_id = f"{grid_id}-band-{index}"
        ir.append({
            "band_id": band_id,
            "layout_mode": "full" if len(band) == 1 and band[0][1] == 12 else "split",
            "slots": [{"slot_id": f"{band_id}-{cid}", "span": sp, "items": [cid]}
                      for cid, sp in band],
        })
    return ir


def _render_layout_bands(spec, grid_id, children):
    """IR → HTML：独立水平带 .qbh-band + 列槽 .qbh-slot（保留 .qbh-grid /
    .qbh-grid-item 旧类名兼容既有选择器/样式/单测）。"""
    parts = []
    for band in build_layout_ir(spec, grid_id, children):
        slots = []
        for slot in band["slots"]:
            block_html = _render_element(spec, slot["items"][0])
            if not block_html:
                continue
            slots.append(f'<div class="qbh-slot qbh-grid-item" '
                         f'data-slot-id="{_esc_attr(slot["slot_id"])}" '
                         f'style="--qbh-span: {slot["span"]}">{block_html}</div>')
        if not slots:
            continue
        parts.append(f'<div class="qbh-band qbh-grid" '
                     f'data-band-id="{_esc_attr(band["band_id"])}" '
                     f'data-band-layout="{band["layout_mode"]}">' + "".join(slots) + "</div>")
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


def _ssr_section_grid(props, spec, node, grid_id="grid"):
    children = props.get("children")
    if not isinstance(children, list):
        children = node.get("children") if isinstance(node.get("children"), list) else []
    return _render_layout_bands(spec, grid_id, children)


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
    show_rank = props.get("showRank") is not False
    # 无论行使用英文 name 还是中文 名称/股票名称，内置首名称列均已消费该字段，
    # 自动跳过 cols 中重复名称列（未显式传 nameLabel 时沿用被跳过列的自定义 label）。
    name_col_keys = ("name", "名称", "股票名称")
    dropped_name_col = next(
        (c for c in cols if str(c.get("key") or "").strip().lower() in name_col_keys),
        None,
    )
    name_label = str(
        props.get("nameLabel")
        or (dropped_name_col.get("label") if isinstance(dropped_name_col, dict) and dropped_name_col.get("label") else "")
        or "名称"
    )
    eff_cols = [c for c in cols if str(c.get("key") or "").strip().lower() not in name_col_keys]
    has_code_col = any(_is_code_col_token(c.get("key")) or _is_code_col_token(c.get("label")) for c in eff_cols)

    def _sort_value(row):
        return _finite((row or {}).get(rank_by))

    sorted_rows = sorted(rows_in, key=lambda r: (_sort_value(r) is None,
                                                 sign * (_sort_value(r) or 0) if _sort_value(r) is not None else 0))
    if limit > 0:
        sorted_rows = sorted_rows[:limit]
    bar_max = {}
    for col in eff_cols:
        peak = 0.0
        for row in sorted_rows:
            number = abs(_finite((row or {}).get(col.get("key"))) or 0)
            if number > peak:
                peak = number
        bar_max[col.get("key")] = peak

    # 列 digits：显式指定优先；未指定时，非率/价/净值/估值类列若全为整数默认 0 位（不补 .00）
    digits_list = []
    for col in eff_cols:
        explicit = col.get("digits")
        if isinstance(explicit, bool) or not isinstance(explicit, (int, float)) or not math.isfinite(explicit):
            if _is_decimal_col_hint(col):
                digits_list.append(2)
            else:
                values = [v for v in (_finite((row or {}).get(col.get("key"))) for row in sorted_rows)
                          if v is not None]
                digits_list.append(0 if values and all(float(v).is_integer() for v in values) else 2)
        else:
            digits_list.append(explicit)

    def _rank_label(key):
        for col in cols:
            if str(col.get("key")) == key:
                return str(col.get("label") or key)
        return key

    body_rows = []
    # P0 规则 2：>10 行长榜默认 Top10 折叠（其余行保留在 DOM 供离线展开/排序，
    # hidden 标记与 runtime applyCollapse 同口径），附零依赖展开/收起按钮。
    collapsed = len(sorted_rows) > RANK_TOP_N
    for rank, row_src in enumerate(sorted_rows, start=1):
        row = row_src if isinstance(row_src, dict) else {}
        row_name = row.get("name") or row.get("名称") or row.get("股票名称")
        rank_value = _finite(row.get(rank_by))
        attrs = (f' data-qb-rank-value="{_esc_attr("" if rank_value is None else rank_value)}"'
                 f' data-qb-rank-member="{_esc_attr("" if row_name is None else row_name)}"')
        if collapsed and rank > RANK_TOP_N:
            attrs += ' data-qb-rank-extra="" hidden=""'
        cells = []
        if show_rank:
            cells.append(f'<td class="qbh-rank-no">{rank}</td>')
        cells.append(f'<td class="qbh-rank-name"><span class="qbh-rank-name-text">'
                     f'{_esc("—" if row_name is None or row_name == "" else row_name)}</span>'
                     + (f'<span class="qbh-rank-code">{_esc(row["code"])}</span>' if row.get("code") and not has_code_col else "") +
                     "</td>")
        for col_index, col in enumerate(eff_cols):
            raw = row.get(col.get("key"))
            if _is_text_col(col):
                if raw is None or (isinstance(raw, str) and not raw.strip()):
                    cell = '<td class="qbh-text">—</td>'
                else:
                    cell = f'<td class="qbh-text">{_esc(raw)}</td>'
            elif isinstance(raw, str) and _LEADING_ZERO_CODE_RE.match(raw):
                # 前导零纯数字（股票代码等）按文本原样渲染，绝不走数值格式化
                cell = f'<td class="qbh-text">{_esc(raw)}</td>'
            else:
                number = _finite(raw)
                if number is not None:
                    td_class = "qbh-col-bar" if col.get("bar") else "qbh-num"
                    cell = f'<td class="{td_class}">{_esc(fmt_number(number, digits_list[col_index]))}</td>'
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
    head_cells = (['<th class="qbh-rank-no">排名</th>'] if show_rank else []) + [
        f"<th>{_esc(name_label)}</th>"] + [
        f"<th>{_esc(col.get('label') or col.get('key') or '')}</th>" for col in eff_cols]
    table = (f'<table class="qbh-table qbh-rank-table" data-qb-primary-ranking="1" '
             f'data-qb-rank-order="{order}" data-qb-rank-by="{_esc_attr(_rank_label(rank_by))}">'
             f'<thead><tr>{"".join(head_cells)}</tr></thead><tbody>{"".join(body_rows)}</tbody></table>')
    html = f'<div class="qb-table-scroll">{table}</div>'
    if collapsed:
        total = len(sorted_rows)
        html += ('<div class="qbh-rank-more"><button type="button" class="qbh-rank-toggle" '
                 f'data-qb-rank-toggle="" aria-expanded="false" data-qb-rank-total="{total}">'
                 f'展开全部 {total} 条</button></div>')
    return html


def _ssr_quant_chart(props):
    parts = []
    if props.get("readHint"):
        parts.append(f'<p class="qbh-read-hint">{_esc(props["readHint"])}</p>')
    parts.append('<div class="qbh-chart" data-qb-chart=""></div>')
    return "".join(parts)


# ── R6-A：BacktestChart / HeatmapChart SSR（DOM 结构与 runtime 组件一一对应） ──
_BT_RANGES_ALL = ["YTD", "3Y", "5Y", "ALL"]
_BT_RANGES_VALID = ("YTD", "1Y", "3Y", "5Y", "ALL")
_BT_METRIC_LABELS = {"ret": "区间收益", "annRet": "年化收益", "maxDD": "最大回撤",
                     "excess": "相对基准超额", "sharpe": "夏普比率"}


def _fmt_pct_js(value, digits=2):
    """与 runtime fmtPct 同口径：None→'—'，正数带 +，百分比 2 位。"""
    number = _finite(value)
    if number is None:
        return "—"
    scaled = number * 100.0
    sign = "+" if scaled > 0 else ""
    return f"{sign}{scaled:.{int(digits)}f}%"


def _fmt_ratio_js(value, digits=2):
    number = _finite(value)
    if number is None:
        return "—"
    sign = "+" if number > 0 else ""
    return f"{sign}{number:.{int(digits)}f}"


def _heat_cell_text(value, digits=2):
    """与 runtime heatCellText 同口径：缺失 '—'，正数带 +。"""
    number = _finite(value)
    if number is None:
        return "—"
    text = f"{number:.{int(digits)}f}"
    return f"+{text}" if number > 0 else text


def _heat_level(ratio):
    return 4 if ratio > 0.75 else 3 if ratio > 0.5 else 2 if ratio > 0.25 else 1


def _backtest_state(props):
    """计算 BacktestChart 默认窗口的完整渲染状态（与 runtime applyWindow 同口径）。"""
    encode = props.get("encode") if isinstance(props.get("encode"), dict) else {}
    x_raw = encode.get("x")
    dates = x_raw if isinstance(x_raw, list) else []
    y_raw = encode.get("y")
    names = [str(k) for k in y_raw] if isinstance(y_raw, dict) else []
    arrays = [y_raw[k] if isinstance(y_raw.get(k), list) else [] for k in names] \
        if isinstance(y_raw, dict) else []
    controls = props.get("controls") if isinstance(props.get("controls"), dict) else {}
    ranges = []
    for key in (controls.get("ranges") if isinstance(controls.get("ranges"), list)
                and controls.get("ranges") else _BT_RANGES_ALL):
        key = str(key)
        if key in _BT_RANGES_VALID and key not in ranges:
            ranges.append(key)
    if not ranges:
        ranges = list(_BT_RANGES_ALL)
    metric_keys = [str(m) for m in (props.get("metrics") if isinstance(props.get("metrics"), list)
                                    and props.get("metrics") else ["ret", "annRet", "maxDD", "excess"])]
    metric_keys = [m for m in metric_keys if m in _BT_METRIC_LABELS]
    rf = _finite(props.get("rf")) or 0.0
    mode = "return" if props.get("mode") == "return" else "nav"
    bench_idx = names.index(str(props.get("benchmark") or "")) if str(props.get("benchmark") or "") in names else -1
    strat_idx = -1
    for i in range(len(names)):
        if i != bench_idx:
            strat_idx = i
            break
    if strat_idx < 0:
        strat_idx = bench_idx if bench_idx >= 0 else 0
    wins = {key: IBM.slice_window(dates, key) for key in ranges}
    default_key = IBM.pick_default_range(wins, ranges, str(controls.get("defaultRange") or ""), dates)
    state = {"ok": False, "ranges": ranges, "wins": wins, "defaultKey": default_key,
             "metricKeys": metric_keys, "mode": mode, "benchIdx": bench_idx,
             "scale": "log" if str(controls.get("defaultScale") or "") == "log" else "linear",
             "logDisabled": False, "logTitle": ""}
    if not dates or not arrays:
        return state
    win = wins[default_key]
    if win.get("disabled"):
        return state
    alg = IBM.align_series(arrays, win)
    if not alg["aligned"]:
        return state
    order = alg["order"]

    def aligned_of(index):
        if index in order:
            return alg["aligned"][order.index(index)]
        return None

    rebased_strat = aligned_of(strat_idx) or []
    rebased_bench = aligned_of(bench_idx) if bench_idx >= 0 else None
    m_strat = IBM.compute_window_metrics(rebased_strat, rf)
    m_bench = IBM.compute_window_metrics(rebased_bench, rf) if rebased_bench else None
    values = {
        "ret": m_strat["ret"], "annRet": m_strat["ann_ret"], "maxDD": m_strat["max_dd"],
        "excess": (m_strat["ret"] - m_bench["ret"]) if (m_strat["ret"] is not None and m_bench and m_bench["ret"] is not None) else None,
        "sharpe": m_strat["sharpe"],
    }
    log_disabled = mode == "return" or any(IBM.has_non_positive(chunk) for chunk in alg["aligned"])
    state.update({
        "ok": True, "values": values, "note": IBM.window_note(win, alg, dates),
        "logDisabled": log_disabled,
        "logTitle": "对数轴仅适用于净值" if mode == "return" else "切片净值含非正值，已停用对数轴",
        "scale": "linear" if log_disabled else state["scale"],
        "commonBaseIndex": alg["commonBaseIndex"], "endIndex": win["endIndex"],
    })
    return state


def _ssr_backtest_chart(props):
    """BacktestChart SSR：工具条骨架 + 默认窗口绩效条 + 图注 + 图表容器。"""
    parts = []
    if props.get("readHint"):
        parts.append(f'<p class="qbh-read-hint">{_esc(props["readHint"])}</p>')
    state = _backtest_state(props)
    if not state["ok"] and not state["ranges"]:
        parts.append('<p class="qbh-bt-note">缺少可用的日期或净值序列，无法渲染回测图。</p>')
        return "".join(parts)
    # 工具条（窗口档位 + 线性/对数），与 runtime buildWindowToolbar+refresh 同构
    ranges_html = []
    for key in state["ranges"]:
        win = state["wins"][key]
        active = key == state["defaultKey"] and not win.get("disabled")
        cls = "qbh-bt-btn" + (" qbh-bt-btn-active" if active else "")
        title = f' title="{_esc_attr(win["reason"])}"' if win.get("disabled") and win.get("reason") else ""
        disabled = " disabled=\"\"" if win.get("disabled") else ""
        ranges_html.append(f'<button type="button" class="{cls}" data-qb-bt-range="{key}"{title}{disabled}>{_esc(win["label"])}</button>')
    scale = state["scale"]
    log_off = state["logDisabled"]
    log_cls = "qbh-bt-btn qbh-bt-scale-btn" + (" qbh-bt-btn-off" if log_off else (" qbh-bt-btn-active" if scale == "log" else ""))
    log_title = state["logTitle"] if log_off else "切换为对数坐标"
    linear_cls = "qbh-bt-btn qbh-bt-scale-btn" + (" qbh-bt-btn-active" if (log_off or scale != "log") else "")
    parts.append(
        '<div class="qbh-bt-controls" data-qb-bt-controls="">'
        f'<div class="qbh-bt-group" data-qb-bt-ranges="" role="group" aria-label="时间窗口">{"".join(ranges_html)}</div>'
        '<div class="qbh-bt-group" data-qb-bt-scales="" role="group" aria-label="坐标轴">'
        f'<button type="button" class="{linear_cls}" data-qb-bt-scale="linear">线性</button>'
        f'<button type="button" class="{log_cls}" data-qb-bt-scale="log" title="{_esc_attr(log_title)}">对数</button>'
        "</div></div>")
    # 默认窗口动态绩效条（数值由 hybrid_backtest_math 参考实现计算）
    metrics_html = []
    for mk in state["metricKeys"]:
        value = (state.get("values") or {}).get(mk)
        text = _fmt_ratio_js(value, 2) if mk == "sharpe" else _fmt_pct_js(value, 2)
        tone = "" if value is None else (" qbh-up" if value > 0 else " qbh-down" if value < 0 else " qbh-flat")
        metrics_html.append(
            f'<div class="qbh-bt-metric" data-qb-bt-metric="{mk}">'
            f'<span class="qbh-bt-metric-label">{_esc(_BT_METRIC_LABELS[mk])}</span>'
            f'<span class="qbh-bt-metric-value{tone}">{_esc(text)}</span></div>')
    parts.append(f'<div class="qbh-bt-metrics" data-qb-bt-metrics="">{"".join(metrics_html)}</div>')
    note = state.get("note")
    if note is None:
        win = state["wins"].get(state["defaultKey"]) or {}
        note = str(win.get("reason") or "")
    parts.append(f'<p class="qbh-bt-note" data-qb-bt-note="">{_esc(note)}</p>')
    parts.append('<div class="qbh-chart" data-qb-chart=""></div>')
    return "".join(parts)


def _ssr_heat_table(props):
    """HeatmapChart SSR：月度收益日历 / 通用矩阵语义表格（与 runtime buildHeatTable 同构）。"""
    mode = "matrix" if props.get("mode") == "matrix" else "monthly_return"
    digits = props.get("digits") if _finite(props.get("digits")) is not None else 2
    unit = "%" if props.get("unit") is None else str(props.get("unit"))

    def num_or_none(value):
        return _finite(value) if value is not None and value != "" else None

    if mode == "matrix":
        x_labels = [str(v) for v in props.get("xLabels")] if isinstance(props.get("xLabels"), list) else []
        raw_values = props.get("values") if isinstance(props.get("values"), list) else []
        values = [row if isinstance(row, list) else [row] for row in raw_values]
    else:
        x_labels = [f"{i}月" for i in range(1, 13)]
        raw_values = props.get("values") if isinstance(props.get("values"), list) else []
        values = [row[:12] if isinstance(row, list) else [] for row in raw_values]
        year_returns = props.get("yearReturns") if isinstance(props.get("yearReturns"), list) else []
        extra_col = []
        for row in values:
            provided = num_or_none(year_returns[len(extra_col)] if len(extra_col) < len(year_returns) else None)
            if provided is not None:
                extra_col.append(provided)
                continue
            cells = [num_or_none(v) for v in row]
            acc = 1.0
            ok = len(cells) == 12
            for cell in cells:
                if cell is None:
                    ok = False
                    break
                acc *= 1 + cell / 100
            extra_col.append((acc - 1) * 100 if ok else None)
        values = [row for row in values]
    y_labels = [str(v) for v in props.get("yLabels")] if isinstance(props.get("yLabels"), list) else []
    data_cols = 12 if mode == "monthly_return" else len(x_labels)
    flat = []
    for row in values:
        for v in row:
            number = num_or_none(v)
            if number is not None:
                flat.append(number)
    if mode == "monthly_return":
        for v in extra_col:
            number = num_or_none(v)
            if number is not None:
                flat.append(number)
    max_abs = max((abs(n) for n in flat), default=0.0)
    vmin = min(flat) if flat else None
    vmax = max(flat) if flat else None
    color_scale = "sequential" if mode == "matrix" and props.get("colorScale") == "sequential" else "diverging"

    def cell_class(number):
        if number is None:
            return "qbh-heat-miss"
        if color_scale == "sequential":
            span = (number - vmin) / (vmax - vmin) if (vmin is not None and vmax is not None and vmax > vmin) else 0.5
            return f"qbh-heat-seq-{_heat_level(span)}"
        if number == 0 or max_abs == 0:
            return "qbh-heat-zero"
        level = _heat_level(abs(number) / max_abs)
        return ("qbh-heat-pos-" if number > 0 else "qbh-heat-neg-") + str(level)

    head_cells = ['<th class="qbh-heat-rowlabel">年份</th>' if mode == "monthly_return" else '<th class="qbh-heat-rowlabel"></th>']
    head_cells += [f'<th class="qbh-heat-col">{_esc(xl)}</th>' for xl in x_labels]
    if mode == "monthly_return":
        head_cells.append('<th class="qbh-heat-col qbh-heat-yearcol">全年</th>')
    body_rows = []
    for r_index, row in enumerate(values):
        cells = [f'<th class="qbh-heat-rowlabel">{_esc(y_labels[r_index] if r_index < len(y_labels) else str(r_index + 1))}</th>']
        for c_index in range(data_cols):
            raw = num_or_none(row[c_index] if c_index < len(row) else None)
            cells.append(f'<td class="qbh-heat-cell {cell_class(raw)}">{_esc(_heat_cell_text(raw, digits))}</td>')
        if mode == "monthly_return":
            raw = num_or_none(extra_col[r_index] if r_index < len(extra_col) else None)
            cells.append(f'<td class="qbh-heat-cell qbh-heat-year {cell_class(raw)}">{_esc(_heat_cell_text(raw, digits))}</td>')
        body_rows.append("<tr>" + "".join(cells) + "</tr>")
    note_parts = []
    if color_scale == "sequential":
        span = f"（{_heat_cell_text(vmin, digits)} ~ {_heat_cell_text(vmax, digits)}）" if vmin is not None else ""
        note_parts.append(f"色越深数值越大{span}")
    else:
        note_parts.append("红=正 绿=负")
    note_parts.append(f"单位：{unit}")
    if mode == "monthly_return":
        note_parts.append("全年列未提供时按月度复利自动计算")
    table = (f'<table class="qbh-table qbh-heat-table" data-qb-heat-table="" data-qb-heat-mode="{mode}">'
             f'<thead><tr>{"".join(head_cells)}</tr></thead><tbody>{"".join(body_rows)}</tbody></table>')
    return ('<div class="qbh-heat-wrap"><div class="qb-table-scroll">' + table + "</div>"
            f'<p class="qbh-heat-note" data-qb-heat-note="">{_esc(" · ".join(note_parts))}</p></div>')


# ── R6-B：TabGroup / ValuationGauge SSR（DOM 结构与 runtime COMPONENTS 一致） ──
def _tab_children_grid(spec, children, prefix):
    """Tab 内 children 渲染（与 runtime appendBands 同构：两级 Band/Slot IR）。"""
    return _render_layout_bands(spec, prefix, children)


def _ssr_tab_group(props, spec, node, grid_id="tabgroup"):
    tabs = [t for t in (props.get("tabs") if isinstance(props.get("tabs"), list) else [])
            if isinstance(t, dict)]
    if not tabs:
        return ""
    variant = "segmented" if props.get("variant") == "segmented" else "tabs"
    ids = [str(t.get("id") or "") for t in tabs]
    default = str(props.get("defaultTab") or "")
    if default not in ids:
        default = ids[0]
    parts = ['<div class="qbh-tabgroup">']
    if props.get("title"):
        parts.append(f'<div class="qbh-tabs-title">{_esc(props["title"])}</div>')
    parts.append(f'<div class="qbh-tabs qbh-tabs-{variant}" role="tablist">')
    for tab, tid in zip(tabs, ids):
        active = tid == default
        badge = f'<span class="qbh-tab-badge">{_esc(tab["badge"])}</span>' if tab.get("badge") else ""
        parts.append(f'<button type="button" class="qbh-tab{" qbh-tab-active" if active else ""}" role="tab" '
                     f'data-qb-tab-id="{_esc_attr(tid)}" aria-selected="{"true" if active else "false"}">'
                     f'<span class="qbh-tab-label">{_esc(tab.get("label") or "")}</span>{badge}</button>')
    parts.append("</div>")
    for tab, tid in zip(tabs, ids):
        active = tid == default
        hidden = ' hidden=""' if not active else ""
        cls = "qbh-tab-panel" if active else "qbh-tab-panel qbh-tab-panel-hidden"
        parts.append(f'<div class="{cls}" role="tabpanel" data-qb-tab-panel="{_esc_attr(tid)}"{hidden}>')
        parts.append(_tab_children_grid(spec, tab.get("children"), f"{grid_id}-tab-{tid}"))
        parts.append("</div>")
    parts.append("</div>")
    return "".join(parts)


_VG_WINDOWS = ("3Y", "5Y", "10Y", "ALL")
_VG_TICKS = ((10, "P10"), (25, "P25"), (50, "P50"), (75, "P75"), (90, "P90"))


def _js_num(value):
    """与 JS String(number) 同口径：整值浮点去掉 .0（25.0 → '25'）。"""
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return int(value)
    return value


def _ssr_valuation_gauge(props):
    """ValuationGauge SSR：默认窗口统计直出（JS computeValuationStats 同口径）。"""
    encode = props.get("encode") if isinstance(props.get("encode"), dict) else {}
    dates = [str(d) for d in (encode.get("dates") if isinstance(encode.get("dates"), list) else [])]
    values = encode.get("values") if isinstance(encode.get("values"), list) else []
    zones = props.get("zones") if isinstance(props.get("zones"), list) and props.get("zones") \
        else list(IBM.VALUATION_ZONE_DEFAULTS)
    controls = props.get("controls") if isinstance(props.get("controls"), dict) else {}
    raw_windows = controls.get("windows") if isinstance(controls.get("windows"), list) \
        and controls.get("windows") else list(_VG_WINDOWS)
    wins_list = [str(w) for w in raw_windows if str(w) in _VG_WINDOWS]
    wins = {key: IBM.slice_window(dates, key) for key in wins_list}
    default_key = IBM.pick_default_range(wins, wins_list, str(controls.get("defaultWindow") or ""), dates)
    has_explicit = "current" in props
    st = IBM.compute_valuation_stats(dates, values, default_key,
                                     props.get("current") if has_explicit else IBM._CURRENT_UNSET, zones)
    if has_explicit and IBM._finite(props.get("current")) is None:
        # 与 runtime apply 同口径：显式 current 解析为非有限值时一律渲染 —
        st["current"] = None
        st["rankPct"] = None
        st["zone"] = None
    digits = props.get("digits")
    head = ['<div class="qbh-vg-head">']
    if props.get("metricLabel"):
        head.append(f'<span class="qbh-vg-metric">{_esc(props["metricLabel"])}</span>')
    head.append(f'<span class="qbh-vg-current" data-qb-vg-current="">{_esc(fmt_number(st["current"], digits))}</span>')
    if props.get("unit"):
        head.append(f'<span class="qbh-vg-unit">{_esc(props["unit"])}</span>')
    rank = "—" if st["rankPct"] is None else f"历史 {st['rankPct']:.1f}% 分位"
    head.append(f'<span class="qbh-vg-rank" data-qb-vg-rank="">{_esc(rank)}</span>')
    zone_label = st["zone"]["label"] if st["zone"] else "—"
    head.append(f'<span class="qbh-vg-zone" data-qb-vg-zone="">{_esc(zone_label)}</span>')
    meta = "" if st["rankPct"] is None and st["current"] is None and not st["sampleCount"] and st["asOf"] == "" \
        else f"样本 {st['sampleCount']} · 截至 {st['asOf'] or '—'}"
    head.append(f'<span class="qbh-vg-meta" data-qb-vg-meta="">{_esc(meta)}</span>')
    head.append("</div>")
    bar = ['<div class="qbh-vg-windows" role="group" aria-label="统计窗口">']
    for key in wins_list:
        win = wins[key]
        active = key == default_key and not win.get("disabled")
        title = f' title="{_esc_attr(win["reason"])}"' if win.get("disabled") and win.get("reason") else ""
        disabled = ' disabled=""' if win.get("disabled") else ""
        bar.append(f'<button type="button" class="qbh-vg-btn{" qbh-vg-btn-active" if active else ""}" '
                   f'data-qb-vg-window="{key}"{title}{disabled}>{_esc(win["label"] or key)}</button>')
    bar.append("</div>")
    band = ['<div class="qbh-vg-band">']
    prev_max = 0
    for zone in zones:
        zone = zone if isinstance(zone, dict) else {}
        z_raw = zone.get("max")
        z_max = z_raw if IBM._finite(z_raw) is not None else 100
        tone = str(zone.get("tone") or "mid")
        width = max(0, _js_num(z_max - prev_max))
        band.append(f'<span class="qbh-vg-seg qbh-vg-seg-{_esc(tone)}" style="width: {width}%"></span>')
        prev_max = z_max
    if wins[default_key].get("disabled"):
        # 与 runtime apply 同口径：默认窗口不可用时 apply 早退，指针保持初始形态
        band.append('<span class="qbh-vg-pointer"></span>')
        summary = ""
    else:
        rank_pct = st["rankPct"]
        off_cls = " qbh-vg-pointer-off" if rank_pct is None else ""
        left = _js_num(rank_pct) if rank_pct is not None else 0
        band.append(f'<span class="qbh-vg-pointer{off_cls}" style="left: {left}%"></span>')

        def fmt(value):
            return fmt_number(value, digits)

        summary = (f"P10 {fmt(st['p10'])} · P25 {fmt(st['p25'])} · 中位数 {fmt(st['p50'])} · "
                   f"均值 {fmt(st['mean'])} · P75 {fmt(st['p75'])} · P90 {fmt(st['p90'])}")
    band.append("</div>")
    ticks = ['<div class="qbh-vg-ticks">']
    for pct, label in _VG_TICKS:
        ticks.append(f'<span class="qbh-vg-tick" style="left: {pct}%">{label}</span>')
    ticks.append("</div>")
    parts = ['<div class="qbh-vg">', "".join(head), "".join(bar),
             '<div class="qbh-vg-gauge">', "".join(band), "".join(ticks), "</div>",
             f'<div class="qbh-vg-summary" data-qb-vg-summary="">{_esc(summary)}</div>']
    if props.get("readHint"):
        parts.append(f'<p class="qbh-read-hint">{_esc(props["readHint"])}</p>')
    parts.append("</div>")
    return "".join(parts)


# ── R6-C：SignalBoard / ScenarioMatrix SSR（DOM 结构与 runtime COMPONENTS 一致） ──
_SIG_STATUS = {"bullish": "偏多", "bearish": "偏空", "neutral": "中性",
               "warning": "警示", "triggered": "已触发", "watching": "观察中"}
_SIG_LAGS = {"LIVE": "实时", "T0": "当日", "T-1": "T-1", "T+1": "T+1", "PERIOD": "报告期"}
_SCENARIO_CELLS = (("trigger", "触发条件"), ("path", "推演路径"),
                   ("action", "应对焦点"), ("invalidation", "失效边界"))
_SCENARIO_TONES = ("bullish", "base", "bearish", "warning")


def _sig_value_text(value, digits=None):
    """与 runtime sigText 同口径：null/空串/布尔/非有限数一律 —，数值走 fmt_number。"""
    if value is None or value == "" or isinstance(value, bool):
        return "—"
    number = _finite(value)
    if number is not None and str(value).strip() != "":
        return fmt_number(number, digits)
    return _esc(value)


def _sig_groups(props):
    """与 runtime sigGroups 同口径：groups 分组优先，扁平 items 视为单组。"""
    raw = props.get("groups")
    if isinstance(raw, list) and raw:
        out = []
        for group in raw:
            group = group if isinstance(group, dict) else {}
            items = group.get("items") if isinstance(group.get("items"), list) else []
            out.append((str(group.get("title") or "") or None, items))
        return out
    flat = props.get("items") if isinstance(props.get("items"), list) else []
    return [(None, flat)]


def _ssr_signal_board(props):
    parts = ['<div class="qbh-signal-board">']
    if props.get("subtitle"):
        parts.append(f'<p class="qbh-sig-sub">{_esc(props["subtitle"])}</p>')
    for title, items in _sig_groups(props):
        if title:
            parts.append(f'<div class="qbh-sig-group-title">{_esc(title)}</div>')
        parts.append('<div class="qbh-sig-list">')
        for raw in items:
            item = raw if isinstance(raw, dict) else {}
            status = item.get("status")
            status = status if isinstance(status, str) and status in _SIG_STATUS else "neutral"
            digits = item.get("digits")
            value_html = _sig_value_text(item.get("value"), digits)
            lag = item.get("lag")
            lag_label = _SIG_LAGS.get(lag) if isinstance(lag, str) else None
            lag_html = _esc(lag_label if lag_label else (str(lag) if lag else ""))
            parts.append(f'<div class="qbh-sig-item qbh-sig-item-{status}">'
                         '<div class="qbh-sig-top">'
                         f'<span class="qbh-sig-label">{_esc(item.get("label") or "—")}</span>'
                         f'<span class="qbh-sig-status qbh-sig-st-{status}" data-qb-sig-status="{status}">'
                         '<span class="qbh-sig-dot"></span>'
                         f'<span class="qbh-sig-status-label">'
                         f'{_esc(item.get("statusLabel") or _SIG_STATUS[status])}</span></span></div>'
                         '<div class="qbh-sig-value-row">'
                         f'<span class="qbh-sig-value" data-qb-sig-value="">{value_html}</span>'
                         + (f'<span class="qbh-sig-unit">{_esc(item["unit"])}</span>' if item.get("unit") else "")
                         + '</div>'
                         '<div class="qbh-sig-meta">'
                         f'<span class="qbh-sig-lag">{lag_html}</span>'
                         + (f'<span class="qbh-sig-asof" data-qb-sig-asof="">{_esc(item["asOf"])}</span>'
                            if item.get("asOf") else "")
                         + (f'<span class="qbh-sig-threshold">阈值 {_sig_value_text(item.get("threshold"), digits)}</span>'
                            if item.get("threshold") not in (None, "") else "")
                         + '</div>'
                         + (f'<p class="qbh-sig-note">{_esc(item["note"])}</p>' if item.get("note") else "")
                         + '</div>')
        parts.append("</div>")
    parts.append("</div>")
    return "".join(parts)


def _ssr_scenario_matrix(props):
    parts = ['<div class="qbh-scenario-matrix">']
    if props.get("subtitle"):
        parts.append(f'<p class="qbh-sm-sub">{_esc(props["subtitle"])}</p>')
    if props.get("baselineNote"):
        parts.append('<p class="qbh-sm-baseline"><span class="qbh-sm-baseline-label">基准假设</span>'
                     f'{_esc(props["baselineNote"])}</p>')
    parts.append('<div class="qbh-sm-matrix" data-qb-sm-matrix="">'
                 '<div class="qbh-sm-heads">'
                 + "".join(f'<span class="qbh-sm-head">{label}</span>'
                           for label in ("情景", "触发条件", "推演路径", "应对焦点", "失效边界"))
                 + "</div>")
    for raw in props.get("scenarios") if isinstance(props.get("scenarios"), list) else []:
        scenario = raw if isinstance(raw, dict) else {}
        tone = scenario.get("tone")
        tone = tone if isinstance(tone, str) and tone in _SCENARIO_TONES else "base"
        hit = scenario.get("currentHit") is True
        card = f'<div class="qbh-sm-card qbh-sm-tone-{tone}{" qbh-sm-hit-card" if hit else ""}" data-qb-sm-scenario="">'
        card += f'<div class="qbh-sm-name-row"><span class="qbh-sm-name">{_esc(scenario.get("name") or "—")}</span>'
        if scenario.get("tag"):
            card += f'<span class="qbh-sm-tag">{_esc(scenario["tag"])}</span>'
        if scenario.get("probability"):
            card += f'<span class="qbh-sm-prob">{_esc(scenario["probability"])}</span>'
        if hit:
            card += '<span class="qbh-sm-hit">当前命中</span>'
        card += "</div>"
        for field, label in _SCENARIO_CELLS:
            card += (f'<div class="qbh-sm-cell"><span class="qbh-sm-cell-label">{label}</span>'
                     f'<span class="qbh-sm-cell-text">{_sig_value_text(scenario.get(field))}</span></div>')
        parts.append(card + "</div>")
    parts.append("</div></div>")
    return "".join(parts)


# ── R6-D：EventStudyChart / KlineChart SSR（DOM 结构与 runtime COMPONENTS 一致） ──
_KL_RANGES_VALID = ("60D", "120D", "250D", "ALL")
_KL_RANGE_DAYS = {"60D": 60, "120D": 120, "250D": 250}


def _js_fixed(value, digits):
    """与 JS toFixed 同口径（None → '—'，正数带 + 的场景由调用方处理）。"""
    number = _finite(value)
    if number is None:
        return "—"
    return f"{number:.{int(digits)}f}"


def _ssr_event_study_chart(props):
    """EventStudyChart SSR：样本数 N / 小样本警示 / T+K 胜率条直出（JS 同口径）。"""
    st = IBM.compute_event_study_stats(
        (props.get("encode") or {}).get("offsets") if isinstance(props.get("encode"), dict) else None,
        (props.get("encode") or {}).get("samples") if isinstance(props.get("encode"), dict) else None,
        props.get("winHorizons"))
    unit = "%" if props.get("unit") is None else str(props.get("unit"))
    parts = []
    if props.get("readHint"):
        parts.append(f'<p class="qbh-read-hint">{_esc(props["readHint"])}</p>')
    parts.append('<div class="qbh-es">')
    parts.append('<div class="qbh-es-head">'
                 f'<span class="qbh-es-n" data-qb-es-n="">样本数 N = {st["sampleCount"]}</span>'
                 f'<span class="qbh-es-unit">单位：{_esc(unit)}</span></div>')
    if st["smallSample"]:
        parts.append('<p class="qbh-es-warn" data-qb-es-small-sample="">'
                     "样本数不足 5，统计结论谨慎参考</p>")
    if props.get("subtitle"):
        parts.append(f'<p class="qbh-es-sub">{_esc(props["subtitle"])}</p>')
    if st["horizons"]:
        parts.append('<div class="qbh-es-winbar" data-qb-es-winbar="">')
        for hz in st["horizons"]:
            win_rate = "—" if hz["winRate"] is None else f"{hz['winRate']:.1f}%"
            median = "—" if hz["median"] is None else \
                ("+" if hz["median"] > 0 else "") + f"{hz['median']:.2f}%"
            parts.append(f'<div class="qbh-es-win" data-qb-es-win="{_esc_attr(hz["key"])}">'
                         f'<span class="qbh-es-win-key">{_esc(hz["key"])}</span>'
                         f'<span class="qbh-es-win-val">胜率 {win_rate}</span>'
                         f'<span class="qbh-es-win-med">中位 {median}</span>'
                         f'<span class="qbh-es-win-n">有效 {hz["validCount"]}</span></div>')
        parts.append("</div>")
    parts.append("</div>")
    offsets = st["offsets"]
    if not offsets or not st["sampleCount"]:
        parts.append('<p class="qbh-es-note">缺少可用的事件窗口或样本数据，无法渲染事件研究图。</p>')
        return "".join(parts)
    parts.append('<div class="qbh-chart" data-qb-chart=""></div>')
    return "".join(parts)


def _ssr_kline_chart(props):
    """KlineChart SSR：最新收盘 / 截至 / 区间控制条（默认窗口态）与图表容器直出。"""
    encode = props.get("encode") if isinstance(props.get("encode"), dict) else {}
    dates_raw = encode.get("dates") if isinstance(encode.get("dates"), list) else []
    dates = [IBM.normalize_date(d) for d in dates_raw]
    cols = {}
    for name in ("open", "high", "low", "close"):
        arr = encode.get(name)
        cols[name] = [_finite(v) for v in arr] if isinstance(arr, list) else None
    n = len(dates)
    ok = (n and all(d is not None for d in dates)
          and all(cols[name] is not None and len(cols[name]) == n
                  for name in ("open", "high", "low", "close"))
          and all(v is not None and v > 0
                  for name in ("open", "high", "low", "close") for v in cols[name]))
    parts = []
    if props.get("readHint"):
        parts.append(f'<p class="qbh-read-hint">{_esc(props["readHint"])}</p>')
    parts.append('<div class="qbh-kl">')
    if props.get("subtitle"):
        parts.append(f'<p class="qbh-kl-sub">{_esc(props["subtitle"])}</p>')
    if not ok:
        parts.append("</div>")
        parts.append('<p class="qbh-kl-note">缺少可用的 K 线数据，无法渲染 K 线图。</p>')
        return "".join(parts)
    controls = props.get("controls") if isinstance(props.get("controls"), dict) else {}
    ranges = []
    for r in (controls.get("ranges") if isinstance(controls.get("ranges"), list)
              and controls.get("ranges") else list(_KL_RANGES_VALID)):
        r = str(r)
        if r in _KL_RANGES_VALID and r not in ranges:
            ranges.append(r)
    if not ranges:
        ranges = ["ALL"]
    days_of = _KL_RANGE_DAYS
    insufficient = lambda r: r in days_of and n < days_of[r]  # noqa: E731
    starts = {r: (0 if r == "ALL" else max(0, n - days_of.get(r, n))) for r in ranges}
    scale = "log" if str(controls.get("defaultScale") or "") == "log" else "linear"
    default = str(controls.get("defaultRange") or "")
    if not default or default not in starts or insufficient(default):
        default = "ALL"
        for r in ranges:
            if not insufficient(r):
                default = r
                break
    start = starts[default]
    os_, cs_ = cols["open"][start:], cols["close"][start:]
    log_off = any(v is not None and v <= 0 for v in os_) or any(v is not None and v <= 0 for v in cs_)
    if log_off:
        scale = "linear"
    last_close = cs_[-1] if cs_ else None
    parts.append('<div class="qbh-kl-head">'
                 f'<span class="qbh-kl-close" data-qb-kl-close="">最新收盘 '
                 f'{fmt_number(last_close, 2)}</span>'
                 + (f'<span class="qbh-kl-unit">{_esc(props["unit"])}</span>' if props.get("unit") else "")
                 + f'<span class="qbh-kl-asof" data-qb-kl-asof="">截至 {dates[-1] or "—"}</span></div>')
    parts.append('<div class="qbh-kl-controls" data-qb-kl-controls="">'
                 '<div class="qbh-kl-group" data-qb-kl-ranges="" role="group" aria-label="K线窗口">')
    for r in ranges:
        active = r == default and not insufficient(r)
        cls = "qbh-kl-btn" + (" qbh-kl-btn-active" if active else "")
        disabled = ' disabled=""' if insufficient(r) else ""
        title = f' title="样本不足 {days_of[r]} 根"' if insufficient(r) else ""
        label = "全部" if r == "ALL" else r.replace("D", "日")
        parts.append(f'<button type="button" class="{cls}" data-qb-kl-range="{r}"{disabled}{title}>{label}</button>')
    parts.append('</div><div class="qbh-kl-group" data-qb-kl-scales="" role="group" aria-label="坐标轴">')
    log_cls = "qbh-kl-btn qbh-kl-scale-btn" + (" qbh-kl-btn-off" if log_off else
                                               (" qbh-kl-btn-active" if scale == "log" else ""))
    log_title = "价格序列含非正值，已停用对数轴" if log_off else "切换为对数坐标"
    linear_cls = "qbh-kl-btn qbh-kl-scale-btn" + (" qbh-kl-btn-active" if (log_off or scale != "log") else "")
    parts.append(f'<button type="button" class="{linear_cls}" data-qb-kl-scale="linear">线性</button>'
                 f'<button type="button" class="{log_cls}" data-qb-kl-scale="log" title="{_esc_attr(log_title)}">对数</button>')
    parts.append("</div></div></div>")
    parts.append('<div class="qbh-chart" data-qb-chart=""></div>')
    return "".join(parts)


# ── R6-E：ScatterQuadrant SSR（DOM 结构与 runtime COMPONENTS 一致） ─────────
def _sq_axis_cfg(props, name):
    axis = props.get(name) if isinstance(props.get(name), dict) else {}
    return axis


def _sq_div_name(axis):
    divider = axis.get("divider") if isinstance(axis, dict) else None
    if divider is not None and not isinstance(divider, bool):
        try:
            number = float(divider)
        except (TypeError, ValueError):
            number = None
        if number is not None and math.isfinite(number):
            return "指定值"
    return "均值" if divider == "mean" else "中位数"


def _sq_ax_label(axis):
    """轴语义名：label（unit）—— format=pct 时不重复拼 %。"""
    if not isinstance(axis, dict):
        return ""
    label = str(axis.get("label") or "")
    unit = str(axis.get("unit") or "")
    return f"{label}（{unit}）" if unit else label


def _sq_fmt(value, axis):
    """轴值展示：pct → 值%；multiple → 值x；默认 → 值 单位（runtime sqFmt 同口径）。"""
    number = _finite(value)
    if number is None:
        return "—"
    fmt = str(axis.get("format") or "") if isinstance(axis, dict) else ""
    unit = str(axis.get("unit") or "") if isinstance(axis, dict) else ""
    if fmt == "pct":
        return f"{number:,.2f}%"
    if fmt == "multiple":
        return f"{number:,.2f}x"
    return f"{number:,.2f}" + (f" {unit}" if unit else "")


def _ssr_scatter_quadrant(props):
    """ScatterQuadrant SSR：口径日期 / 轴语义 / 四象限分布与分界值摘要 / 跳过脚注直出。"""
    encode = props.get("encode") if isinstance(props.get("encode"), dict) else {}
    st = IBM.compute_scatter_quadrant_stats(encode,
                                            _sq_axis_cfg(props, "xAxis"),
                                            _sq_axis_cfg(props, "yAxis"))
    x_axis, y_axis = _sq_axis_cfg(props, "xAxis"), _sq_axis_cfg(props, "yAxis")
    parts = []
    if props.get("readHint"):
        parts.append(f'<p class="qbh-read-hint">{_esc(props["readHint"])}</p>')
    parts.append('<div class="qbh-sq" data-qb-scatter-quadrant="">')
    if props.get("subtitle"):
        parts.append(f'<p class="qbh-sq-sub">{_esc(props["subtitle"])}</p>')
    if not st["valid"]:
        parts.append("</div>")
        parts.append('<p class="qbh-sq-note">缺少可用的散点数据，无法渲染象限图。</p>')
        return "".join(parts)
    head = ('<div class="qbh-sq-head">'
            f'<span class="qbh-sq-asof" data-qb-sq-asof="">数据口径 {_esc(props.get("asOf") or "")}</span>'
            f'<span class="qbh-sq-axis">横轴 {_esc(_sq_ax_label(x_axis))} · '
            f'纵轴 {_esc(_sq_ax_label(y_axis))}</span></div>')
    parts.append(head)
    quadrants = props.get("quadrants") if isinstance(props.get("quadrants"), dict) else {}
    quad_html = []
    for key in ("topLeft", "topRight", "bottomLeft", "bottomRight"):
        label = str(quadrants.get(key) or "").strip()
        if label:
            quad_html.append(f'<span class="qbh-sq-quad" data-qb-sq-quad="{key}">{_esc(label)}</span>')
    if quad_html:
        parts.append('<div class="qbh-sq-quads" data-qb-sq-quads="">' + "".join(quad_html) + "</div>")
    summary = [f"有效标的 {len(st['valid'])}",
               f"右上 {st['counts']['topRight']}", f"左上 {st['counts']['topLeft']}",
               f"右下 {st['counts']['bottomRight']}", f"左下 {st['counts']['bottomLeft']}",
               f"X 分界 {_sq_fmt(st['xd'], x_axis)}（{_sq_div_name(x_axis)}）",
               f"Y 分界 {_sq_fmt(st['yd'], y_axis)}（{_sq_div_name(y_axis)}）"]
    if len(st["frontier"]) >= 2:
        summary.append(f"前沿 {len(st['frontier'])} 点")
    parts.append(f'<p class="qbh-sq-summary" data-qb-sq-summary="">{_esc(" · ".join(summary))}</p>')
    if st["skipped"]:
        parts.append(f'<p class="qbh-sq-skip" data-qb-sq-skip="">'
                     f'已跳过 {st["skipped"]} 个缺失坐标点的标的，未计入统计与图形</p>')
    highlights = [p["name"] for p in st["valid"] if p["highlight"]]
    if highlights:
        parts.append(f'<p class="qbh-sq-hl" data-qb-sq-hl="">高亮：{_esc("、".join(highlights))}</p>')
    parts.append("</div>")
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
    "BacktestChart": _ssr_backtest_chart,
    "HeatmapChart": _ssr_heat_table,
    "ValuationGauge": _ssr_valuation_gauge,
    "SignalBoard": _ssr_signal_board,
    "ScenarioMatrix": _ssr_scenario_matrix,
    "EventStudyChart": _ssr_event_study_chart,
    "KlineChart": _ssr_kline_chart,
    "ScatterQuadrant": _ssr_scatter_quadrant,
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
    if node_type not in _SSR_BY_TYPE and node_type not in ("SectionGrid", "TabGroup"):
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
        body = _ssr_section_grid(props, spec, node, grid_id=element_id)
    elif node_type == "TabGroup":
        body = _ssr_tab_group(props, spec, node, grid_id=element_id)
    else:
        body = _SSR_BY_TYPE[node_type](props)
    evidence_attr = ' data-qb-chart-evidence="1"' if node_type in _CHART_EVIDENCE_TYPES else ""
    return (f'<section id="{_esc_attr(element_id)}" data-qb-block="{_esc_attr(element_id)}" '
            f'data-block-id="{_esc_attr(element_id)}"'
            f'{evidence_attr} '
            f'class="qbh-block qbh-{_kebab(node_type)}">{head}{body}</section>')


# ── 引导脚本：QuantChart 原位换装 + 同数据回退表 + mount（不改 runtime） ────
BOOT_JS = """(function () {
'use strict';
function chartTable(opt) {
  /* QBCharts.render 要求 config.table（同数据完整回退表）；由已解析的 option 反推。 */
  try {
    var series = (opt.series || []).filter(function (s) { return Array.isArray(s.data); });
    if (!series.length) return null;
    /* R6-A P1：BacktestChart 双 grid 下 opt.xAxis 是数组，取第一支 x 轴 */
    var x0 = Array.isArray(opt.xAxis) ? opt.xAxis[0] : opt.xAxis;
    var xData = x0 && Array.isArray(x0.data) ? x0.data : null;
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
    /* R6-B：TabGroup / ValuationGauge / QuantChart / BacktestChart 需运行时换装；
       TabGroup 是容器，必须先换装顶层（按 DOM 深度排序），已被父级替换脱离
       文档的后代旧节点（isConnected=false）直接跳过，避免重复替换。 */
    var swapTypes = {TabGroup: 1, ValuationGauge: 1, QuantChart: 1, BacktestChart: 1, EventStudyChart: 1, KlineChart: 1, ScatterQuadrant: 1};
    var domDepth = function (el) {
      var d = 0;
      while (el && el.parentNode) { d++; el = el.parentNode; }
      return d;
    };
    var swapIds = Object.keys(spec.elements || {}).filter(function (id) {
      var node = spec.elements[id];
      return node && swapTypes[node.type];
    }).sort(function (a, b) {
      return domDepth(blocks[a]) - domDepth(blocks[b]);
    });
    swapIds.forEach(function (id) {
      var old = blocks[id];
      if (!old || !old.parentNode || old.isConnected === false) return;
      var fresh = window.QBHybrid.renderElement(spec, id);
      if (fresh) old.parentNode.replaceChild(fresh, old);
    });
    Array.prototype.forEach.call(root.querySelectorAll('[data-qb-chart]'), function (el) {
      var cfg = el.__qbChartConfig;
      if (cfg && !cfg.table) {
        var table = chartTable(cfg.option);
        if (table && table.rows.length) cfg.table = table;
      }
    });
  } catch (e) { /* 换装失败保留 SSR 静态快照，不阻塞 mount */ }
  /* P0 规则 2：SSR 长榜 Top10 折叠按钮零依赖绑定（LIVE 刷新后由 runtime 自带
     监听器的新按钮整体替换，不会重复绑定）。 */
  try {
    Array.prototype.forEach.call(root.querySelectorAll('[data-qb-rank-toggle]'), function (btn) {
      var section = btn.closest('[data-qb-block]');
      var tbody = section && section.querySelector('.qbh-rank-table tbody');
      if (!tbody || btn.__qbRankToggleBound) return;
      btn.__qbRankToggleBound = true;
      btn.addEventListener('click', function () {
        var expanded = btn.getAttribute('aria-expanded') !== 'true';
        btn.setAttribute('aria-expanded', expanded ? 'true' : 'false');
        var total = 0;
        Array.prototype.forEach.call(tbody.children, function (tr) {
          total += 1;
          if (tr.getAttribute('data-qb-rank-extra') !== null) {
            if (expanded) tr.removeAttribute('hidden');
            else tr.setAttribute('hidden', '');
          }
        });
        btn.textContent = expanded ? '收起' : '展开全部 ' + total + ' 条';
      });
    });
  } catch (e) { /* 绑定失败保留 Top10 静态展示 */ }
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


def _sources_section_html(spec):
    """spec 顶层 sources（公开来源清单）→ SSR 规范 <section data-qb-sources> 区块。

    researched_static 直通档要求页面带可见公开来源区；hybrid-v1 原生组件不含该
    区块，spec 带 sources 数组时在页尾主内容区自动渲染，供发布门禁与来源收据
    自动提取使用。无效条目（非 http(s) 链接）静默跳过，全无效返回空串。
    """
    raw = spec.get("sources") if isinstance(spec, dict) else None
    if not isinstance(raw, list):
        return ""
    rows = []
    for item in raw[:12]:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not re.match(r"^https?://", url):
            continue
        title = str(item.get("title") or url).strip()[:120]
        publisher = str(item.get("publisher") or "").strip()[:60]
        published_at = str(item.get("published_at") or "").strip()[:10]
        supports = str(item.get("supports") or "").strip()[:200]
        row = '<a href="%s" target="_blank" rel="noopener">%s</a>' % (_esc_attr(url), _esc(title))
        if supports:
            row += "：" + _esc(supports)
        meta = " · ".join(part for part in (publisher, published_at) if part)
        if meta:
            row += "（%s）" % _esc(meta)
        rows.append("<li>%s</li>" % row)
    if not rows:
        return ""
    return ('<section data-qb-sources class="qbh-sources"><h2>数据来源</h2>'
            '<ol>%s</ol><p class="qbh-sources-note">本页数据整理自上述公开来源，'
            '未经实时数据验证。</p></section>' % "".join(rows))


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
    sources_html = _sources_section_html(spec)
    if sources_html:
        root_html = root_html + "\n" + sources_html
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
