#!/usr/bin/env python3
"""R5 (M2) Track B：hybrid-v1 声明式 Spec <50ms 静态质量门禁（纯 Python 确定性）。

与 assets/hybrid-runtime.js（QB_HYBRID_RUNTIME_V1）和 tests/test_hybrid_runtime.py
的 M02_SPEC / M03_SPEC 夹具 100% 对齐。校验失败返回结构化 problems + fix_hints，
绝不阻塞 legacy-html 交付（回退由 bespoke_workflow.ship 的失败计数驱动）。

返回：{"ok": bool, "elapsed_ms": float, "problems": [...], "fix_hints": {...},
      "summary": {...}}。problems 形如 "CODE: 说明"，fix_hints 按 code 给可执行修复提示。

说明：区块 ID 硬校验采用安全 ID 形态 ^[A-Za-z][A-Za-z0-9_-]{0,63}$（HTML id 安全字符）；
`blk_` 前缀作为非阻塞建议写入 summary.notes —— 既有 M03 夹具使用 m3_* 键，
强约束 blk_ 前缀会误杀合法 spec。

CLI：python scripts/hybrid_spec_validator.py @spec.json   （或传 params JSON：
{"spec_file": "..."} / {"spec": {...}}），输出 JSON 结果，exit 0/1。
"""

import json
import math
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import hybrid_backtest_math as IBM

SCHEMA_VERSION = "1.0"
RENDER_ENGINE = "hybrid-v1"
LAYOUT_VARIANTS = ("comparison-dense", "screener-split")
COMPONENT_TYPES = {
    "ResearchHeader", "SectionGrid", "ExecSummaryCard", "ThesisList", "KpiStrip",
    "PivotCompareTable", "RankedScreenerTable", "QuantChart", "AccordionDetail",
    "CustomSlot", "BacktestChart", "HeatmapChart", "TabGroup", "ValuationGauge",
    "SignalBoard", "ScenarioMatrix", "EventStudyChart", "KlineChart", "ScatterQuadrant",
}
# R6-A/R6-B/R6-C/R6-D/R6-E 金融组件按需开关：默认启用；路由/校验层可用环境变量随时禁用单个组件
# （QB_HYBRID_DISABLED_COMPONENTS="HeatmapChart" 逗号分隔）而无需回滚代码。
DEFAULT_ENABLED_R6_COMPONENTS = {"BacktestChart", "HeatmapChart", "TabGroup", "ValuationGauge",
                                 "SignalBoard", "ScenarioMatrix", "EventStudyChart", "KlineChart",
                                 "ScatterQuadrant"}


def enabled_r6_components(env=None):
    """当前启用的 R6 组件集合（环境变量 QB_HYBRID_DISABLED_COMPONENTS 可裁剪）。"""
    source = os.environ if env is None else env
    raw = str((source or {}).get("QB_HYBRID_DISABLED_COMPONENTS") or "")
    disabled = {part.strip() for part in raw.split(",") if part.strip()}
    return set(DEFAULT_ENABLED_R6_COMPONENTS) - disabled
SNAPSHOT_BUDGET_BYTES = 800 * 1024
BACKTEST_MIN_DATES = 20
BACKTEST_RANGES = ("YTD", "1Y", "3Y", "5Y", "ALL")
BACKTEST_METRICS = ("ret", "annRet", "maxDD", "excess", "sharpe")
HEATMAP_MODES = ("monthly_return", "matrix")
CUSTOM_SLOT_LIMIT = 2
CUSTOM_SLOT_MAX_HTML_BYTES = 6144
CUSTOM_SLOT_MAX_CSS_BYTES = 2048
CHART_PRESETS = ("nav_drawdown_dual", "bar_compare", "pe_trend", "line_multi", "score_bar")
BLOCK_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
BLK_PREFIX = "blk_"
# R6-B：TabGroup / ValuationGauge 门禁常量
TAB_GROUP_LIMIT = 2
TAB_GROUP_MIN_TABS = 2
TAB_GROUP_MAX_TABS = 5
VALUATION_MIN_DATES = 20
VALUATION_MIN_VALUES = 5
# R6-C：SignalBoard / ScenarioMatrix 门禁常量
SIGNAL_BOARD_MAX_GROUPS = 4
SIGNAL_BOARD_MAX_ITEMS = 16
SIGNAL_LAGS = ("LIVE", "T0", "T-1", "T+1", "PERIOD")
SIGNAL_STATUSES = ("bullish", "bearish", "neutral", "warning", "triggered", "watching")
SCENARIO_MIN_COUNT = 2
SCENARIO_MAX_COUNT = 5
SCENARIO_TONES = ("bullish", "base", "bearish", "warning")
SCENARIO_REQUIRED_FIELDS = ("name", "trigger", "path", "action", "invalidation")
# R6-D：EventStudyChart / KlineChart 门禁常量
ES_MIN_OFFSETS = 3
KLINE_MIN_DATES = 10
KLINE_MAX_LEVELS = 8
KLINE_MAX_MARKERS = 16
KLINE_RANGES = ("60D", "120D", "250D", "ALL")
# R6-E：ScatterQuadrant（性价比象限/风险收益散点）门禁常量
SQ_MIN_POINTS = 3
SQ_MAX_POINTS = 120
SQ_MIN_VALID = 3
SQ_DIVIDERS = ("median", "mean")
SQ_FORMATS = ("number", "pct", "multiple")
# R6-A P0：$ref 段允许中文/字母/数字/_/$/-（Python3 \w 默认 Unicode 含中文，显式补 -），
# 与 hybrid-runtime.js parseSegments 的 /^[\p{L}\p{N}_$-]+$/u 保持完全同口径。
_PATH_SEG_RE = re.compile(r"^[\w$-]+$", re.UNICODE)
_FORBIDDEN_SEGMENTS = {"__proto__", "constructor", "prototype"}
# 表头禁止裸内部字段名（精确匹配、忽略大小写）；业务列名应为中文/自然语言。
# P0（2026-12-29）：金融通用估值/收益缩写（PB/PE/ROE 等）是合法业务列名，
# 一律放行 —— 见 FINANCE_STANDARD_HEADERS 白名单；只有内部管道字段名仍拦截。
INTERNAL_FIELD_HEADERS = {
    "asset", "close", "pct_chg", "ts_code", "code", "name", "value", "open", "high",
    "low", "pre_close", "change", "vol", "volume", "amount", "pe_ttm",
    "pb_mrq", "score", "gain", "turnover", "date", "trade_date", "ts_trade_date",
}
# 金融/投资通用标准缩写白名单：估值（PE/PB/PS/PCF）、盈利与回报（EPS/BPS/ROE/ROA/
# ROIC/NAV/DPS/FCF/EBIT/EBITDA）、固定收益（YTM/IV/HV/DIV）、规模与结构（EV/AUM/
# IOPV/ETF）、风险与业绩（BETA/ALPHA/CAGR）、区间与口径（YOY/QOQ/MOM/TTM/MRQ/LTM）。
# 命中白名单的表头/信号名永不判 INTERNAL_FIELD_HEADER（白名单优先于禁用表），
# 但复合内部字段（pb_mrq/pe_ttm 等）不在白名单内，仍按禁用表拦截。
FINANCE_STANDARD_HEADERS = frozenset({
    "pe", "pb", "ps", "pcf", "roe", "roa", "roic", "eps", "bps", "peg", "div",
    "ytm", "iv", "hv", "ev", "ebitda", "ebit", "nav", "iopv", "aum", "etf",
    "beta", "alpha", "cagr", "yoy", "qoq", "mom", "ttm", "mrq", "ltm", "dps", "fcf",
})


def is_internal_field_header(label):
    """True when a header/signal label is a bare internal pipeline field name.

    Finance-standard abbreviations (PB/PE/ROE/…) are business labels and never
    internal names; they win over the banned set."""
    token = str(label or "").strip().lower()
    if not token:
        return False
    return token not in FINANCE_STANDARD_HEADERS and token in INTERNAL_FIELD_HEADERS
_DATE_SUFFIX_RE = re.compile(r"(?:[\s·—\-｜|]+|\s*[\(（])\d{4}[-/.]\d{1,2}[-/.]\d{1,2}[\)）]?\s*$")

# ── CustomSlot（第 10 原语）安全硬门禁 ─────────────────────────────────────
_CS_HTML_FORBIDDEN = (
    (re.compile(r"<\s*/?\s*(?:script|iframe|object|embed|style)\b", re.I), "script/iframe/object/embed/style 标签"),
    (re.compile(r"\bon[a-z]+\s*=", re.I), "on* 事件属性（如 onclick=）"),
    (re.compile(r"(?:javascript|vbscript)\s*:", re.I), "javascript:/vbscript: 协议"),
    (re.compile(r"data:text/html", re.I), "data:text/html 载荷"),
)
_CS_SVG_RE = re.compile(r"<\s*svg\b", re.I)
_CS_VIEWBOX_RE = re.compile(r"viewbox\s*=", re.I)
# 裸 body/html/header/footer 选择器：字符边界断言，不误伤 .qbh-cs-header、#page-header 等复合类名
_CS_CSS_BARE_TAG_RE = re.compile(r"(?<![\w\-#.>\[\"'+~*])(?:body|html|header|footer)(?![\w\-])", re.I)
_CS_CSS_FIXED_RE = re.compile(r"position\s*:\s*fixed", re.I)
_CS_CSS_VW_RE = re.compile(r"100vw", re.I)
_CS_CSS_BIG_WIDTH_RE = re.compile(r"(?<!max-)(?:min-)?width\s*:\s*(?:[4-9]\d{2}|[1-9]\d{3,})px", re.I)
_CS_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
# 占位符 / NaN / undefined 扫描（与其余原语的数据造假防线同口径）
_CS_PLACEHOLDER_RE = re.compile(
    r"\bNaN\b|\bundefined\b|TODO|待填充|待补充|占位数据|lorem\s*ipsum", re.I)

FIX_HINTS = {
    "SCHEMA_VERSION_INVALID": 'schemaVersion 必须为 "1.0"。',
    "RENDER_ENGINE_INVALID": 'renderEngine 必须为 "hybrid-v1"。',
    "LAYOUT_VARIANT_INVALID": 'theme.layoutVariant 只支持 "comparison-dense"（多股对比）或 "screener-split"（盘中/多因子选股）。',
    "ROOT_REQUIRED": "必须提供 root 字段指向根区块 ID。",
    "ROOT_NOT_IN_ELEMENTS": "root 指向的区块在 elements 中不存在；修正 root 或补齐该元素。",
    "ELEMENTS_EMPTY": "elements 必须是非空对象，至少包含 root 区块。",
    "BLOCK_ID_INVALID": "区块 ID 只能用字母开头的安全字符（字母/数字/下划线/连字符），建议加 blk_ 前缀。",
    "DANGLING_CHILD_REF": "SectionGrid children 引用了不存在的区块 ID；删除该引用或补齐元素。",
    "ORPHAN_NODE": "该区块未被 root 图遍历可达（孤儿节点）；挂到 SectionGrid children 或删除。",
    "CYCLE_DETECTED": "区块引用存在环；SectionGrid children 必须构成有向无环树。",
    "COMPONENT_UNKNOWN": "type 不在 hybrid-v1 组件白名单内（ResearchHeader/SectionGrid/ExecSummaryCard/ThesisList/KpiStrip/PivotCompareTable/RankedScreenerTable/QuantChart/AccordionDetail/CustomSlot，R6 另有 BacktestChart/HeatmapChart 可按需启用）。",
    "DATASOURCE_MODE_INVALID": 'dataSources[].mode 只能是 "LIVE" 或 "SNAPSHOT"。',
    "DATASOURCE_ASOF_MISSING": "dataSources[].asOf 必须是非空日期（如 2026-12-19）。",
    "LIVE_CREDENTIAL_ROLE_MISSING": 'mode="LIVE" 必须声明 credentialRole（对应 build_context 凭证 role_id）。',
    "LIVE_CREDENTIAL_ROLE_UNKNOWN": 'mode="LIVE" 的 credentialRole 不在 build_context 已注册角色中；按 fix_hint 列出的 role_id 原名绑定。',
    "LIVE_ROLE_NOT_BOUND": "计划要求的实时角色未被任何 LIVE 数据源绑定；把对应数据源 mode 设为 LIVE 并绑定该 credentialRole，否则浏览器验收必撞 LIVE_BINDING_NOT_OBSERVED 降级。",
    "LIVE_FALLBACK_SNAPSHOT_MISSING": 'mode="LIVE" 必须声明 fallbackSnapshotRef 且指向 snapshots 中已有快照（防接口漂移白屏）。',
    "SNAPSHOT_REF_DANGLING": "fallbackSnapshotRef 指向的快照不存在；补齐 snapshots 或修正引用。",
    "CHART_PRESET_INVALID": "QuantChart preset 只支持 nav_drawdown_dual / bar_compare / pe_trend / line_multi / score_bar。",
    "CHART_ENCODE_INVALID": "QuantChart.encode 必须含非空 x（字符串数组或 {$ref}）与非空 y（{系列名: 数组或 {$ref}}）。",
    "REF_UNRESOLVED": "$ref 路径在对应快照数据中解析不到；核对 dataSources[].fallbackSnapshotRef 快照的真实键路径。",
    "FIELD_NOT_IN_RECEIPTS": "表格绑定字段在快照行键与收据列（sample_columns/output_labels）中都不存在；改用真实返回字段。",
    "HEADER_REQUIRED": "研报硬合同：至少包含一个 ResearchHeader 区块。",
    "SUMMARY_CARD_REQUIRED": "研报硬合同：至少包含一个 ExecSummaryCard 首屏结论卡（或一个 props.html 含 data-qb-summary 的 CustomSlot）。",
    "SUMMARY_TOO_SHORT": "ExecSummaryCard.summary 首屏结论必须 ≥20 字完整业务判断。",
    "SCREENER_RANK_TABLE_REQUIRED": 'screener-split 蓝图必须包含 RankedScreenerTable 主榜。',
    "COMPARISON_PIVOT_REQUIRED": "comparison-dense 蓝图必须包含 PivotCompareTable 透视表或 QuantChart 图表。",
    "INTERNAL_FIELD_HEADER": "表头列 label 禁止裸内部字段名（如 asset/close/pct_chg/ts_code）；改成业务列名（如「今日涨跌幅（%）」）。",
    "FIRST_SCREEN_EVIDENCE_MISSING": "标题区后的前 2 个主区块必须至少含一个核心数据证据组件（KpiStrip/RankedScreenerTable/QuantChart/PivotCompareTable/BacktestChart/HeatmapChart 等图表类，或绑定数据源/带指标节点的 CustomSlot）；把 KPI 条、主图或榜单前移到标题区下方首屏位置，纯文字导语与口径说明后置。",
    "HYBRID_CUSTOM_SLOT_LIMIT": "单页 CustomSlot 最多 2 个；删减或把多余内容改用标准原语表达。",
    "HYBRID_CUSTOM_SLOT_HTML_REQUIRED": "CustomSlot.props.html 必须是非空字符串（纯语义 HTML + 内联 SVG）。",
    "HYBRID_CUSTOM_SLOT_HTML_TOO_LARGE": "CustomSlot.props.html 超过 6KB（UTF-8 ≤6144B）；精简结构或改用标准原语表达。",
    "HYBRID_CUSTOM_SLOT_CSS_TOO_LARGE": "CustomSlot.props.css 超过 2KB（UTF-8 ≤2048B）；精简样式并复用 var(--qbh-*) 变量。",
    "HYBRID_CUSTOM_SLOT_HTML_UNSAFE": "CustomSlot.props.html 含禁用内容：只允许安全语义 HTML + 内联 SVG（svg 必须带 viewBox 防移动端裁切）；严禁 <script>/<iframe>/<object>/<embed>/<style>、on* 事件属性、javascript:/vbscript:/data:text/html。",
    "HYBRID_CUSTOM_SLOT_CSS_UNSAFE": "CustomSlot.props.css 含禁用内容：严禁裸 body/html/header/footer 选择器、position:fixed、100vw、≥400px 固定像素宽；样式会自动按区块作用域隔离，直接写类选择器并用 var(--qbh-*) 变量即可。",
    "HYBRID_CUSTOM_SLOT_DATASOURCE_UNKNOWN": "CustomSlot.props.dataSource 在 dataSources 中不存在；删除该字段或补齐对应数据源。",
    "HYBRID_CUSTOM_SLOT_PLACEHOLDER": "CustomSlot 内容含占位符/NaN/undefined 等疑似未填数据；换成本轮已验证的真实数据。",
    "TITLE_MISMATCH": "ResearchHeader.title 与最终发布标题不一致（仅允许日期后缀差异）；对齐 title 后重试。",
    "RANK_TABLE_ROWS_MISSING": "RankedScreenerTable 既无 props.rows，绑定 dataSource 对应快照也无非空 rows，会渲染空榜单表；把已验证 rows 填入 fallbackSnapshotRef 快照或直接写 props.rows。",
    "RANK_TABLE_PROP_INVALID": "RankedScreenerTable 的 showRank 必须是 bool、nameLabel 必须是非空字符串、column.type 只能是 \"text\" 或 \"number\"（代码/前导零数字串列请用 type:\"text\" 按文本原样渲染）、dynamicCardinality（可选）必须是 bool。",
    "KPI_STRIP_PADDING": "禁止为满足 LIVE 数据源绑定校验额外拆出 1-item 重复单值 KpiStrip；把指标合并进主 KPI 条 items，或把主 KPI 条/主图表直接绑定该数据源（区块带 dataSource 即完成绑定，无需独立凑数区块）。",
    "COMPONENT_DISABLED": "该 R6 组件已被 QB_HYBRID_DISABLED_COMPONENTS 开关禁用；删除该区块改用 QuantChart/PivotCompareTable 等标准原语表达，或移除环境变量后重试。",
    "BACKTEST_DATES_INVALID": "BacktestChart.encode.x 必须是至少 20 个合法升序 YYYY-MM-DD 真实交易日（防 3 点假回测）；把已验证日频序列填入快照后用 $ref 绑定。",
    "BACKTEST_ENCODE_INVALID": "BacktestChart.encode 必须含非空 x（日期数组或 $ref）与非空 y（{系列名: 净值数组或 $ref}），且各系列与 x 等长。",
    "BACKTEST_RANGE_INVALID": "BacktestChart.controls.ranges 只能从 YTD/1Y/3Y/5Y/ALL 中选（默认 YTD/3Y/5Y/ALL；1Y 仅显式包含时展示）。",
    "BACKTEST_LOG_SCALE_NONPOSITIVE": 'controls.defaultScale="log" 但净值序列含 ≤0 的点；对数轴只适用于全正净值，改用 "linear" 或清洗数据。',
    "BACKTEST_METRICS_INVALID": "BacktestChart.metrics 只能从 ret/annRet/maxDD/excess/sharpe 中选（默认 ret/annRet/maxDD/excess）。",
    "HEATMAP_MODE_INVALID": 'HeatmapChart.mode 只支持 "monthly_return"（月度收益日历）或 "matrix"（通用矩阵）。',
    "HEATMAP_VALUES_REQUIRED": "HeatmapChart.values 必须是非空二维数组（每行一个年份/一行矩阵数据）。",
    "HEATMAP_DIMENSION_MISMATCH": "HeatmapChart 维度不对齐：matrix 要求 len(values)==len(yLabels) 且每行长度==len(xLabels)；monthly_return 每行固定 12 个月。",
    "SNAPSHOT_BUDGET_EXCEEDED": "单页 snapshots 合计超过 800KB（SNAPSHOT_BUDGET_EXCEEDED）；精简序列长度（如改月度采样）或拆分页面。",
    "TAB_GROUP_LIMIT": "单页 TabGroup 最多 2 组；删减或把次要视图合并进既有 Tab。",
    "TAB_GROUP_TABS_INVALID": "TabGroup.props.tabs 必须为 2-5 项数组，每项含非空唯一 id、非空 label 与非空 children 数组；声明 defaultTab 时必须命中 tabs[].id（省略则默认第 1 个 tab）。",
    "TAB_GROUP_NESTED": "TabGroup 内禁止再嵌套 TabGroup；把内层视图改为普通区块或并入外层 tabs。",
    "TAB_GROUP_SUMMARY_HIDDEN": "核心结论卡（ExecSummaryCard 或带 data-qb-summary 的 CustomSlot）不得藏在非默认 Tab；移到 TabGroup 区域外或默认 Tab 内。",
    "TAB_GROUP_LIVE_HIDDEN": "每个 LIVE 数据源必须至少有一个绑定区块位于默认可见区域（TabGroup 外或默认 Tab 内）；严禁把某个 LIVE 数据源全部藏进非默认 Tab。",
    "VALUATION_ENCODE_INVALID": "ValuationGauge 的 encode.dates 与 encode.values 须等长、≥20 个合法 YYYY-MM-DD 交易日且 ≥5 个有效有限数值（允许负值如 ERP，跳过 null/NaN）。",
    "VALUATION_WINDOW_INVALID": "ValuationGauge 的 controls.windows 只能从 3Y / 5Y / 10Y / ALL 中选。",
    "SIGNAL_BOARD_ITEMS_INVALID": "SignalBoard.props 须提供 groups（1-4 组，每组 {title?, items:[]}）或扁平 items（视为单组），全部信号条目总数 1-16 条。",
    "SIGNAL_BOARD_ASOF_REQUIRED": "SignalBoard 每条信号必须携带非空 asOf（数据观察日字符串或可解析为非空字符串的 $ref），严禁缺省。",
    "SIGNAL_BOARD_LAG_INVALID": "SignalBoard 每条信号必须携带 lag 且只能从 LIVE / T0 / T-1 / T+1 / PERIOD 中选（渲染为 实时 / 当日 / T-1 / T+1 / 报告期）。",
    "SIGNAL_BOARD_STATUS_INVALID": "SignalBoard 每条信号必须携带 status 且只能从 bullish / bearish / neutral / warning / triggered / watching 中选（可用 statusLabel 自定义中文状态词）。",
    "SCENARIO_MATRIX_ITEMS_INVALID": "ScenarioMatrix.props.scenarios 必须是 2-5 项数组（每条一个情景）。",
    "SCENARIO_MATRIX_FIELDS_REQUIRED": "ScenarioMatrix 每条情景必须含非空 name / trigger / path / action / invalidation（触发条件 / 推演路径 / 应对焦点 / 失效边界缺一不可，可为字符串或可解析为非空字符串的 $ref）。",
    "SCENARIO_MATRIX_TONE_INVALID": "ScenarioMatrix 的 tone 只能从 bullish / base / bearish / warning 中选（省略默认 base）。",
    "EVENT_STUDY_ENCODE_INVALID": "EventStudyChart.encode.offsets 必须为严格升序整数数组（长度 ≥3 且必须包含 0）；encode.samples 须为非空数组且每条 values 与 offsets 等长。",
    "KLINE_ENCODE_INVALID": "KlineChart.encode 需 dates（≥10 个升序合法日期，兼容 YYYYMMDD）与等长 open/high/low/close（全为正数；每根满足 low ≤ min(open,close) 且 high ≥ max(open,close)）；volume/ma 可选但须与 dates 等长。",
    "KLINE_LEVELS_INVALID": "KlineChart.levels 最多 8 条，每条须含正数 price（价位参考线）。",
    "KLINE_MARKERS_INVALID": "KlineChart.markers 最多 16 条，每条须含合法 date 与非空 label（信号点标注）。",
    "KLINE_RANGE_INVALID": "KlineChart.controls.ranges 只能从 60D/120D/250D/ALL 中选。",
    "SCATTER_PROPS_INVALID": "ScatterQuadrant 需非空 title / asOf / xAxis.label / yAxis.label；divider 只能是有限数值、\"median\"（默认）或 \"mean\"；format 只能从 number/pct/multiple 中选；quadrants（四象限标签）与 sizeAxis（气泡说明）为可选对象。",
    "SCATTER_ENCODE_INVALID": "ScatterQuadrant.encode.points 须为 3-120 项数组（每项含非空 name 与有限 x/y；个别点坐标缺失自动跳过，但有效坐标点须 ≥3，绝不填 0）；encode.frontier 可选，若提供须为 ≥2 个有效有限坐标点的前沿/基准折线。",
}


class _Problems:
    def __init__(self):
        self.items = []
        self.seen = set()

    def add(self, code, message):
        key = (code, message)
        if key not in self.seen:
            self.seen.add(key)
            self.items.append(f"{code}: {message}")

    def codes(self):
        return [str(item).split(":", 1)[0] for item in self.items]


def resolve_path(data, path):
    """与 hybrid-runtime.js resolvePath 同口径：点分数字段，拦截原型链。"""
    if data is None:
        return None
    raw = str(path if path is not None else "").strip()
    if not raw:
        return None
    cur = data
    for seg in raw.split("."):
        if not _PATH_SEG_RE.match(seg) or seg in _FORBIDDEN_SEGMENTS:
            return None
        if isinstance(cur, list):
            if not re.fullmatch(r"\d+", seg):
                return None
            idx = int(seg)
            cur = cur[idx] if idx < len(cur) else None
        elif isinstance(cur, dict):
            cur = cur.get(seg)
        else:
            return None
    return cur


def _snapshot_for(spec, ds_key):
    """元素 dataSource 对应的 fallback snapshot 数据（无则 None）。"""
    sources = spec.get("dataSources") if isinstance(spec.get("dataSources"), dict) else {}
    cfg = sources.get(ds_key) if isinstance(sources.get(ds_key), dict) else {}
    ref = cfg.get("fallbackSnapshotRef")
    snapshots = spec.get("snapshots") if isinstance(spec.get("snapshots"), dict) else {}
    snap = snapshots.get(ref) if isinstance(ref, str) and ref else None
    return snap if isinstance(snap, dict) else None


def _deref(value, data):
    """与 runtime deref 同口径：$ref 解析失败落 null，其余递归。"""
    if isinstance(value, list):
        return [_deref(v, data) for v in value]
    if isinstance(value, dict):
        ref = value.get("$ref")
        if isinstance(ref, str):
            resolved = resolve_path(data, ref)
            return None if resolved is None else resolved
        return {k: _deref(v, data) for k, v in value.items()}
    return value


def _children_of(node):
    """SectionGrid 的 children：props.children 优先，兼容元素级 children。

    R6-B：TabGroup 的图遍历子节点来自 props.tabs[].children（贯通
    DANGLING_CHILD_REF / ORPHAN_NODE / CYCLE_DETECTED）。
    """
    if not isinstance(node, dict):
        return []
    node_type = str(node.get("type") or "")
    props = node.get("props") if isinstance(node.get("props"), dict) else {}
    if node_type == "TabGroup":
        out = []
        for tab in props.get("tabs") if isinstance(props.get("tabs"), list) else []:
            if isinstance(tab, dict) and isinstance(tab.get("children"), list):
                out.extend(tab["children"])
        return out
    raw = props.get("children")
    if not isinstance(raw, list):
        raw = node.get("children")
    return raw if isinstance(raw, list) else []


def _check_graph(spec, problems, enabled_r6=None):
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    root = spec.get("root")
    notes = []
    for key in elements:
        if not isinstance(key, str) or not BLOCK_ID_RE.match(key):
            problems.add("BLOCK_ID_INVALID", f"区块 ID {key!r} 不合法")
        elif not key.startswith(BLK_PREFIX):
            notes.append(f"{key}: 建议使用 blk_ 前缀命名（非阻塞）")
        node = elements.get(key)
        if isinstance(node, dict):
            node_type = str(node.get("type") or "")
            if node_type and node_type not in COMPONENT_TYPES:
                problems.add("COMPONENT_UNKNOWN",
                             f"{key} 的 type={node_type!r} 不在组件白名单内")
            elif not node_type:
                problems.add("COMPONENT_UNKNOWN", f"{key} 缺少 type")
            elif (enabled_r6 is not None and node_type in DEFAULT_ENABLED_R6_COMPONENTS
                    and node_type not in enabled_r6):
                problems.add("COMPONENT_DISABLED",
                             f"{key} 的 type={node_type} 已被组件开关禁用")
        for child in _children_of(node):
            ref = child.get("ref") if isinstance(child, dict) else child
            if not (isinstance(ref, str) and ref in elements):
                problems.add("DANGLING_CHILD_REF", f"{key} 的 children 引用不存在区块 {ref!r}")
    if root not in elements:
        return notes
    # DFS 环检测（root 出发）+ 可达集
    state = {}
    reach = set()

    def dfs(key):
        if state.get(key) == 2:
            return
        if state.get(key) == 1:
            problems.add("CYCLE_DETECTED", f"区块引用环经过 {key}")
            state[key] = 2
            return
        state[key] = 1
        reach.add(key)
        for child in _children_of(elements.get(key)):
            ref = child.get("ref") if isinstance(child, dict) else child
            if isinstance(ref, str) and ref in elements and state.get(ref) != 2:
                dfs(ref)
        state[key] = 2

    dfs(root)
    for key in elements:
        if key not in reach:
            problems.add("ORPHAN_NODE", f"区块 {key} 从 root 不可达")
    return notes


def _check_data_sources(spec, problems):
    sources = spec.get("dataSources")
    if not isinstance(sources, dict):
        sources = {}
    snapshots = spec.get("snapshots") if isinstance(spec.get("snapshots"), dict) else {}
    for key, cfg in sources.items():
        if not isinstance(cfg, dict):
            continue
        mode = str(cfg.get("mode") or "").strip()
        if mode not in ("LIVE", "SNAPSHOT"):
            problems.add("DATASOURCE_MODE_INVALID", f"数据源 {key} 的 mode={cfg.get('mode')!r} 非法")
        as_of = str(cfg.get("asOf") or "").strip()
        if not as_of:
            problems.add("DATASOURCE_ASOF_MISSING", f"数据源 {key} 缺少非空 asOf")
        ref = cfg.get("fallbackSnapshotRef")
        if isinstance(ref, str) and ref and ref not in snapshots:
            problems.add("SNAPSHOT_REF_DANGLING", f"数据源 {key} 的 fallbackSnapshotRef={ref!r} 不在 snapshots 中")
        if mode == "LIVE":
            if not str(cfg.get("credentialRole") or "").strip():
                problems.add("LIVE_CREDENTIAL_ROLE_MISSING", f"数据源 {key} 为 LIVE 但缺 credentialRole")
            if not (isinstance(ref, str) and ref):
                problems.add("LIVE_FALLBACK_SNAPSHOT_MISSING", f"数据源 {key} 为 LIVE 但缺 fallbackSnapshotRef")


def _check_live_bindings(spec, problems, available_roles, required_roles):
    """计划要求 LIVE（runtime_roles 非空）时的 credentialRole 绑定门禁。

    - 每个 LIVE 数据源的 credentialRole 必须是 build_context 已注册的 role_id
      （拼错/编造时静态拦截，fix_hint 列出实际可用 role_id，避免带未绑定 Grant
      去跑浏览器撞 LIVE_BINDING_NOT_OBSERVED 后被降级）；
    - 计划要求的每个 role_id 必须至少被一个 LIVE 数据源绑定并消费（漏绑/写成
      SNAPSHOT 时静态拦截）。
    available_roles / required_roles 为空时检查自动跳过（保持纯 spec 校验语义）。
    """
    sources = spec.get("dataSources")
    if not isinstance(sources, dict):
        sources = {}
    available = [str(r or "").strip() for r in (available_roles or []) if str(r or "").strip()]
    required = [str(r or "").strip() for r in (required_roles or []) if str(r or "").strip()]
    if not required and not available:
        return
    bound = set()
    for key, cfg in sources.items():
        if not isinstance(cfg, dict) or str(cfg.get("mode") or "").strip() != "LIVE":
            continue
        role = str(cfg.get("credentialRole") or "").strip()
        if role and available and role not in available and len(available) != 1:
            # 单角色场景由编译器 _align_credential_roles 自动对齐，不在此拦截
            problems.add("LIVE_CREDENTIAL_ROLE_UNKNOWN",
                         f"数据源 {key} 的 credentialRole={role!r} 不在已注册角色 "
                         f"[{', '.join(available)}] 中")
        bound.add(role)
    for role in required:
        if role in bound:
            continue
        if len(available) == 1 and available[0] == role and bound:
            # 唯一已注册角色将被编译器自动对齐到唯一 LIVE 数据源，视为已绑定
            continue
        others = f"，已绑定的 credentialRole: [{', '.join(sorted(bound)) or '无'}]" if bound else ""
        problems.add("LIVE_ROLE_NOT_BOUND",
                     f"计划要求的实时角色 {role!r} 未被任何 LIVE 数据源绑定"
                     f"（可用角色: [{', '.join(available) or role}]{others}）")


def _known_fields(spec, receipts):
    fields = set()
    snapshots = spec.get("snapshots") if isinstance(spec.get("snapshots"), dict) else {}
    for snap in snapshots.values():
        rows = snap.get("rows") if isinstance(snap, dict) else None
        if isinstance(rows, list):
            for row in rows[:8]:
                if isinstance(row, dict):
                    fields.update(str(k) for k in row)
    if isinstance(receipts, dict):
        for key in ("sample_columns", "output_labels"):
            value = receipts.get(key)
            if isinstance(value, list):
                fields.update(str(v) for v in value if isinstance(v, str))
    return fields


def _check_charts(spec, problems, receipts):
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    known = _known_fields(spec, receipts)
    receipt_columns = set()
    if isinstance(receipts, dict):
        for key in ("sample_columns", "output_labels"):
            value = receipts.get(key)
            if isinstance(value, list):
                receipt_columns.update(str(v) for v in value if isinstance(v, str))
    for key, node in elements.items():
        if not isinstance(node, dict) or node.get("type") != "QuantChart":
            continue
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        preset = str(props.get("preset") or "").strip()
        if preset not in CHART_PRESETS:
            problems.add("CHART_PRESET_INVALID", f"{key} 的 preset={props.get('preset')!r} 非法")
        encode = props.get("encode") if isinstance(props.get("encode"), dict) else None
        if not encode:
            problems.add("CHART_ENCODE_INVALID", f"{key} 缺少 encode")
            continue
        x = encode.get("x")
        x_ok = (isinstance(x, str) and x.strip()) or \
               (isinstance(x, list) and bool(x) and all(isinstance(v, (str, dict)) for v in x)) or \
               (isinstance(x, dict) and isinstance(x.get("$ref"), str))
        if not x_ok:
            problems.add("CHART_ENCODE_INVALID", f"{key} 的 encode.x 必须是非空字符串/字符串数组/{{$ref}}")
        y = encode.get("y")
        if not (isinstance(y, dict) and y):
            problems.add("CHART_ENCODE_INVALID", f"{key} 的 encode.y 必须是非空对象 {{系列名: 数组或{{$ref}}}}")
        # $ref 解析校验（数据源口径完整性）
        data = _snapshot_for(spec, str(props.get("dataSource") or ""))
        if data is not None:
            for path in _collect_refs(encode):
                if resolve_path(data, path) is None:
                    problems.add("REF_UNRESOLVED", f"{key} 的 $ref {path!r} 在快照中解析不到")
    # 收据列白名单：Rank 表绑定字段
    for key, node in elements.items():
        if not isinstance(node, dict) or node.get("type") != "RankedScreenerTable":
            continue
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        if not (receipt_columns and known):
            continue
        bound = [str(props.get("rankBy") or "")]
        for col in props.get("columns") or []:
            if isinstance(col, dict) and col.get("key"):
                bound.append(str(col["key"]))
        for field in bound:
            if field and field not in known and field not in receipt_columns:
                problems.add("FIELD_NOT_IN_RECEIPTS",
                             f"{key} 绑定字段 {field!r} 不在快照行键与收据列中")
    # RankedScreenerTable 扩展 props 类型门禁：showRank(bool) / nameLabel(str) / column.type(text|number)
    for key, node in elements.items():
        if not isinstance(node, dict) or node.get("type") != "RankedScreenerTable":
            continue
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        show_rank = props.get("showRank")
        if show_rank is not None and not isinstance(show_rank, bool):
            problems.add("RANK_TABLE_PROP_INVALID",
                         f"{key} 的 showRank={show_rank!r} 必须是 bool")
        name_label = props.get("nameLabel")
        if name_label is not None and (not isinstance(name_label, str) or not name_label.strip()):
            problems.add("RANK_TABLE_PROP_INVALID",
                         f"{key} 的 nameLabel={name_label!r} 必须是非空字符串")
        for col in props.get("columns") or []:
            ctype = col.get("type") if isinstance(col, dict) else None
            if ctype is not None and ctype not in ("text", "number"):
                problems.add("RANK_TABLE_PROP_INVALID",
                             f"{key} 的 column.type={ctype!r} 只支持 \"text\" / \"number\"")
        # P0（2026-12-30）：可选动态基数声明（true 时编译层强制榜单独占全宽 Band）
        dynamic = props.get("dynamicCardinality")
        if dynamic is not None and not isinstance(dynamic, bool):
            problems.add("RANK_TABLE_PROP_INVALID",
                         f"{key} 的 dynamicCardinality={dynamic!r} 必须是 bool")


def _collect_refs(value, out=None):
    out = [] if out is None else out
    if isinstance(value, dict):
        ref = value.get("$ref")
        if isinstance(ref, str):
            out.append(ref)
        for v in value.values():
            _collect_refs(v, out)
    elif isinstance(value, list):
        for v in value:
            _collect_refs(v, out)
    return out


_SUMMARY_VARIANTS = ("banner", "minimal", "callout", "accent")


def _check_research_contract(spec, problems, expected_title, notes=None):
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    layout = ""
    theme = spec.get("theme")
    if isinstance(theme, dict):
        layout = str(theme.get("layoutVariant") or "")
    types = set()
    summary_len = 0
    header_title = ""
    has_slot_summary = False
    for node in elements.values():
        if not isinstance(node, dict):
            continue
        ntype = str(node.get("type") or "")
        types.add(ntype)
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        if ntype == "ExecSummaryCard":
            variant = props.get("variant")
            if variant is not None and (not isinstance(variant, str)
                                        or variant.strip().lower() not in _SUMMARY_VARIANTS):
                if notes is not None:
                    notes.append("ExecSummaryCard.variant={!r} 非法（合法值 banner/minimal/callout/accent），"
                                 "编译与运行时会安全回退为 banner".format(variant))
            summary = props.get("summary")
            if isinstance(summary, dict) and isinstance(summary.get("$ref"), str):
                summary = _snapshot_for(spec, str(props.get("dataSource") or "")) and None
            text = str(summary or "")
            summary_len = max(summary_len, len(text.strip()))
        elif ntype == "CustomSlot":
            html = props.get("html")
            if isinstance(html, str) and "data-qb-summary" in html:
                has_slot_summary = True
        elif ntype == "ResearchHeader" and not header_title:
            header_title = str(props.get("title") or "")
    if "ResearchHeader" not in types:
        problems.add("HEADER_REQUIRED", "缺少 ResearchHeader 主标题区块")
    if "ExecSummaryCard" not in types:
        if not has_slot_summary:
            problems.add("SUMMARY_CARD_REQUIRED", "缺少 ExecSummaryCard 首屏结论卡（或带 data-qb-summary 的 CustomSlot）")
    elif summary_len < 20:
        problems.add("SUMMARY_TOO_SHORT", f"首屏结论仅 {summary_len} 字，必须 ≥20 字完整业务判断")
    if layout == "screener-split" and "RankedScreenerTable" not in types:
        problems.add("SCREENER_RANK_TABLE_REQUIRED", "screener-split 蓝图缺少 RankedScreenerTable 主榜")
    if layout == "comparison-dense" and not ({"PivotCompareTable", "QuantChart", "BacktestChart",
                                              "HeatmapChart", "ValuationGauge", "TabGroup",
                                              "SignalBoard", "ScenarioMatrix", "EventStudyChart",
                                              "KlineChart", "ScatterQuadrant"} & types):
        problems.add("COMPARISON_PIVOT_REQUIRED", "comparison-dense 蓝图缺少 PivotCompareTable 或 QuantChart")
    # 表头裸内部字段名
    for key, node in elements.items():
        if not isinstance(node, dict):
            continue
        ntype = str(node.get("type") or "")
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        labels = []
        if ntype in ("PivotCompareTable", "RankedScreenerTable"):
            for col in props.get("columns") or []:
                if isinstance(col, dict):
                    labels.append(col.get("label"))
        elif ntype == "AccordionDetail" and isinstance(props.get("table"), dict):
            labels.extend(props["table"].get("columns") or [])
        for label in labels:
            if is_internal_field_header(label):
                problems.add("INTERNAL_FIELD_HEADER", f"{key} 表头裸内部字段名 {label!r}")
    if expected_title and header_title:
        if header_title.strip() != str(expected_title).strip() and \
                _DATE_SUFFIX_RE.sub("", header_title).strip() != _DATE_SUFFIX_RE.sub("", str(expected_title)).strip():
            problems.add("TITLE_MISMATCH",
                         f"ResearchHeader.title {header_title[:60]!r} 与最终标题 {str(expected_title)[:60]!r} 不一致")


def _check_custom_slots(spec, problems):
    """第 10 原语 CustomSlot：数量/体积/HTML 安全/CSS 安全/占位符五重硬门禁。"""
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    sources = spec.get("dataSources") if isinstance(spec.get("dataSources"), dict) else {}
    slot_keys = [key for key, node in elements.items()
                 if isinstance(node, dict) and node.get("type") == "CustomSlot"]
    if len(slot_keys) > CUSTOM_SLOT_LIMIT:
        problems.add("HYBRID_CUSTOM_SLOT_LIMIT",
                     f"CustomSlot 数量 {len(slot_keys)} 超上限 {CUSTOM_SLOT_LIMIT}（{', '.join(slot_keys)}）")
    for key in slot_keys:
        node = elements.get(key) or {}
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        html = props.get("html")
        if not isinstance(html, str) or not html.strip():
            problems.add("HYBRID_CUSTOM_SLOT_HTML_REQUIRED", f"{key} 缺少非空 props.html")
            html = ""
        elif len(html.encode("utf-8")) > CUSTOM_SLOT_MAX_HTML_BYTES:
            problems.add("HYBRID_CUSTOM_SLOT_HTML_TOO_LARGE",
                         f"{key} 的 props.html {len(html.encode('utf-8'))}B 超过 {CUSTOM_SLOT_MAX_HTML_BYTES}B")
        for pattern, label in _CS_HTML_FORBIDDEN:
            if pattern.search(html):
                problems.add("HYBRID_CUSTOM_SLOT_HTML_UNSAFE", f"{key} 的 props.html 含 {label}")
        if _CS_SVG_RE.search(html) and not _CS_VIEWBOX_RE.search(html):
            problems.add("HYBRID_CUSTOM_SLOT_HTML_UNSAFE", f"{key} 的 props.html 内联 <svg> 缺少 viewBox 属性")
        css_text = props.get("css")
        if css_text is not None and not isinstance(css_text, str):
            problems.add("HYBRID_CUSTOM_SLOT_CSS_UNSAFE", f"{key} 的 props.css 必须是字符串")
            css_text = ""
        if isinstance(css_text, str) and css_text.strip():
            if len(css_text.encode("utf-8")) > CUSTOM_SLOT_MAX_CSS_BYTES:
                problems.add("HYBRID_CUSTOM_SLOT_CSS_TOO_LARGE",
                             f"{key} 的 props.css {len(css_text.encode('utf-8'))}B 超过 {CUSTOM_SLOT_MAX_CSS_BYTES}B")
            css_scan = _CS_CSS_COMMENT_RE.sub(" ", css_text)
            if _CS_CSS_BARE_TAG_RE.search(css_scan):
                problems.add("HYBRID_CUSTOM_SLOT_CSS_UNSAFE", f"{key} 的 props.css 含裸 body/html/header/footer 选择器")
            if _CS_CSS_FIXED_RE.search(css_scan):
                problems.add("HYBRID_CUSTOM_SLOT_CSS_UNSAFE", f"{key} 的 props.css 含 position:fixed")
            if _CS_CSS_VW_RE.search(css_scan):
                problems.add("HYBRID_CUSTOM_SLOT_CSS_UNSAFE", f"{key} 的 props.css 含 100vw")
            if _CS_CSS_BIG_WIDTH_RE.search(css_scan):
                problems.add("HYBRID_CUSTOM_SLOT_CSS_UNSAFE", f"{key} 的 props.css 含 ≥400px 固定像素宽（可用 max-width/% 或 var(--qbh-*) 布局）")
        ds_key = str(props.get("dataSource") or "").strip()
        if ds_key and ds_key not in sources:
            problems.add("HYBRID_CUSTOM_SLOT_DATASOURCE_UNKNOWN",
                         f"{key} 的 dataSource={ds_key!r} 不在 dataSources 中")
        if _CS_PLACEHOLDER_RE.search(html) or (isinstance(css_text, str) and _CS_PLACEHOLDER_RE.search(css_text)):
            problems.add("HYBRID_CUSTOM_SLOT_PLACEHOLDER", f"{key} 内容含占位符/NaN/undefined 疑似未填数据")


def _check_anti_padding(spec, problems):
    """v23 反凑数静态防护（实测 Agent 为过 LIVE 消费校验/凑版面产生的两类凑数）：

    1. RANK_TABLE_ROWS_MISSING：RankedScreenerTable 既无 props.rows、其绑定
       dataSource 对应快照也无非空 rows —— 必然渲染空 <tbody>（浏览器验收会被
       EMPTY_TABLE_BODY 硬拦），静态阶段直接拦截；
    2. KPI_STRIP_PADDING：为满足 LIVE 数据源绑定校验额外拆出的 1-item 单值
       KpiStrip，且与页面已有 KpiStrip 指标重复、或与其他 1-item 条指标重复、
       或标题含「读数速览」类凑数词 —— 引导合并进主模块。
    """
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    rank_keys = []
    kpi_singles = []  # (key, title, labels, other_multi_labels|None)
    kpi_multi_labels = set()
    for key, node in elements.items():
        if not isinstance(node, dict):
            continue
        ntype = str(node.get("type") or "")
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        if ntype == "RankedScreenerTable":
            rank_keys.append(key)
            rows = props.get("rows")
            if isinstance(rows, list) and rows:
                continue
            snap = _snapshot_for(spec, str(props.get("dataSource") or ""))
            snap_rows = snap.get("rows") if isinstance(snap, dict) else None
            if not (isinstance(snap_rows, list) and snap_rows):
                problems.add("RANK_TABLE_ROWS_MISSING",
                             f"{key} 既无 props.rows，其绑定数据源对应快照也无非空 rows，会渲染空榜单表")
        elif ntype == "KpiStrip":
            items = props.get("items") if isinstance(props.get("items"), list) else []
            labels = {str((it or {}).get("label") or "").strip()
                      for it in items if isinstance(it, dict)} - {""}
            if len(items) <= 1:
                kpi_singles.append((str(key), str(props.get("title") or ""), labels))
            else:
                kpi_multi_labels |= labels
    for key, title, labels in kpi_singles:
        reasons = []
        if labels & kpi_multi_labels:
            reasons.append("指标与已有主 KPI 条重复")
        if any(labels & other[2] for other in kpi_singles if other[0] != key):
            reasons.append("与其他 1-item 单值 KpiStrip 指标重复")
        if "速览" in title or "凑数" in title:
            reasons.append(f"标题「{title}」疑似凑数")
        if reasons:
            problems.add("KPI_STRIP_PADDING",
                         f"{key} 疑似为凑 LIVE 数据源绑定拆出的孤立 1-item KpiStrip（{'；'.join(reasons)}）")


# 静态首屏数据证据门禁（P0，2026-12-29）：hybrid-v1 新建页默认跳过本地五视口
# 浏览器验收（QBV_HYBRID_SKIP_LOCAL_VERIFY=1），公网发布冒烟也不再因设计底线
# 独立阻断——首屏"核心数据证据"必须在 <50ms 静态阶段拦截。规则与
# dashboard_design_checks.mjs firstScreenEvidence 同口径（结构版）：跳过开头的
# ResearchHeader 标题区后，前 2 个主区块（主区块总数 ≤2 时全部）内必须至少含
# 一个数据证据组件；全部前排区块都是纯文字导语（ExecSummaryCard/Accordion
# 连续堆叠把主数据挤出首屏）时静态拦截。无任何数据源/快照的纯说明研究页
# （方法研究、口径梳理，本身没有数据证据可放）按现有口径豁免。
FIRST_SCREEN_EVIDENCE_TYPES = frozenset({
    "KpiStrip", "RankedScreenerTable", "QuantChart", "PivotCompareTable",
    "BacktestChart", "HeatmapChart", "ValuationGauge", "SignalBoard",
    "EventStudyChart", "KlineChart", "ScatterQuadrant", "ScenarioMatrix",
})


def _first_screen_block_has_evidence(spec, key, hidden_tabs, depth=0):
    """区块（含一层子区块 / TabGroup 默认 Tab）是否携带核心数据证据。"""
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    node = elements.get(key)
    if not isinstance(node, dict) or key in hidden_tabs:
        return False
    ntype = str(node.get("type") or "")
    if ntype in FIRST_SCREEN_EVIDENCE_TYPES:
        return True
    props = node.get("props") if isinstance(node.get("props"), dict) else {}
    if ntype == "CustomSlot":
        # 含真实数据的 CustomSlot：绑定数据源，或 html 携带指标节点/数据表。
        if str(props.get("dataSource") or "").strip():
            return True
        html = str(props.get("html") or "")
        return "data-qb-metric" in html or "<table" in html.lower()
    if ntype == "TabGroup":
        tabs = [t for t in (props.get("tabs") if isinstance(props.get("tabs"), list) else [])
                if isinstance(t, dict) and str(t.get("id") or "").strip()]
        if not tabs:
            return False
        ids = [str(t.get("id")) for t in tabs]
        default = str(props.get("defaultTab") or "")
        if default not in ids:
            default = ids[0]
        for tab in tabs:
            if str(tab.get("id")) != default:
                continue
            for child in tab.get("children") or []:
                ref = child.get("ref") if isinstance(child, dict) else child
                child_node = elements.get(ref) if isinstance(ref, str) else None
                if isinstance(child_node, dict) \
                        and str(child_node.get("type") or "") in FIRST_SCREEN_EVIDENCE_TYPES:
                    return True
        return False
    if ntype == "SectionGrid" and depth < 1:
        return any(_first_screen_block_has_evidence(
            spec, (c.get("ref") if isinstance(c, dict) else c), hidden_tabs, depth + 1)
            for c in _children_of(node))
    return False


def _check_first_screen_evidence(spec, problems):
    """标题区之后的前排主区块必须至少含一个核心数据证据组件（结构级静态检查）。

    P0（2026-12-29）渐进式门禁：默认记录为软告警（validate_spec 返回 soft_warnings，
    观察真实历史 spec 误杀率，不直接把合法页面打回 legacy）；环境变量
    QBV_HYBRID_FIRST_SCREEN_HARD_GATE=1 时升级为硬阻断 problems。返回软告警文本
    （默认模式）或 None（硬门禁模式 / 未触发）。"""
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    root_node = elements.get(spec.get("root"))
    if not isinstance(root_node, dict) or str(root_node.get("type") or "") != "SectionGrid":
        return None  # root 缺失/非法已由 ROOT_* 门禁覆盖
    data_sources = spec.get("dataSources") if isinstance(spec.get("dataSources"), dict) else {}
    snapshots = spec.get("snapshots") if isinstance(spec.get("snapshots"), dict) else {}
    if not data_sources and not snapshots:
        return None  # 纯说明研究页（无任何数据绑定）豁免：没有数据证据可放首屏
    children = [(c.get("ref") if isinstance(c, dict) else c) for c in _children_of(root_node)]
    index = 0
    while index < len(children) and str(
            (elements.get(children[index]) or {}).get("type") or "") == "ResearchHeader":
        index += 1  # 跳过开头的标题区
    leads = [key for key in children[index:index + 2] if key in elements]
    if not leads:
        return None
    hidden_tabs = _tab_hidden_ids(spec)
    if any(_first_screen_block_has_evidence(spec, key, hidden_tabs) for key in leads):
        return None
    message = (f"标题区后的前 {len(leads)} 个主区块（{'、'.join(str(k) for k in leads)}）均为纯文字/导语，"
               "首屏没有可读的核心数据证据")
    if os.environ.get("QBV_HYBRID_FIRST_SCREEN_HARD_GATE", "").strip() == "1":
        problems.add("FIRST_SCREEN_EVIDENCE_MISSING", message)
        return None
    return message


def _resolved_array(spec, props, key, node_key):
    """BacktestChart encode 子字段解析：直接数组或 $ref（按 dataSource 快照解析）。"""
    encode = props.get("encode") if isinstance(props.get("encode"), dict) else {}
    raw = encode.get(key)
    if isinstance(raw, dict) and isinstance(raw.get("$ref"), str):
        data = _snapshot_for(spec, str(props.get("dataSource") or ""))
        resolved = resolve_path(data, raw["$ref"]) if data is not None else None
        return (resolved if isinstance(resolved, list) else None,
                True if resolved is not None else False)
    return (raw if isinstance(raw, list) else None), False


def _tab_hidden_ids(spec):
    """位于任一 TabGroup 非默认 Tab 内（含其子孙）的区块 ID 集合。

    默认 Tab 取 props.defaultTab（未命中 tabs[].id 时回退第 1 个 tab）。
    """
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    hidden = set()
    for node in elements.values():
        if not isinstance(node, dict) or node.get("type") != "TabGroup":
            continue
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        tabs = [t for t in (props.get("tabs") if isinstance(props.get("tabs"), list) else [])
                if isinstance(t, dict) and str(t.get("id") or "").strip()]
        if not tabs:
            continue
        ids = [str(t.get("id")) for t in tabs]
        default = str(props.get("defaultTab") or "")
        if default not in ids:
            default = ids[0]
        stack = []
        for tab in tabs:
            if str(tab.get("id")) == default:
                continue
            for child in tab.get("children") or []:
                stack.append(child.get("ref") if isinstance(child, dict) else child)
        while stack:
            ref = stack.pop()
            if ref in hidden or ref not in elements:
                continue
            hidden.add(ref)
            stack.extend(
                (c.get("ref") if isinstance(c, dict) else c)
                for c in _children_of(elements[ref]))
    return hidden


def _summary_block_ids(spec):
    """核心结论区块：ExecSummaryCard 或 props.html 含 data-qb-summary 的 CustomSlot。"""
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    out = set()
    for key, node in elements.items():
        if not isinstance(node, dict):
            continue
        if node.get("type") == "ExecSummaryCard":
            out.add(key)
        elif node.get("type") == "CustomSlot":
            html = (node.get("props") if isinstance(node.get("props"), dict) else {}).get("html")
            if isinstance(html, str) and "data-qb-summary" in html:
                out.add(key)
    return out


def _check_tab_groups(spec, problems):
    """R6-B TabGroup 静态门禁：数量 / tabs 结构 / 嵌套 / 结论与 LIVE 隐藏。"""
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    group_keys = [k for k, node in elements.items()
                  if isinstance(node, dict) and node.get("type") == "TabGroup"]
    if not group_keys:
        return
    if len(group_keys) > TAB_GROUP_LIMIT:
        problems.add("TAB_GROUP_LIMIT",
                     f"TabGroup 数量 {len(group_keys)} 超上限 {TAB_GROUP_LIMIT}（{', '.join(group_keys)}）")
    for key in group_keys:
        node = elements.get(key) or {}
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        tabs = props.get("tabs")
        ok_tabs = isinstance(tabs, list) and TAB_GROUP_MIN_TABS <= len(tabs) <= TAB_GROUP_MAX_TABS
        ids = set()
        if ok_tabs:
            for tab in tabs:
                tab_id = str((tab or {}).get("id") or "").strip() if isinstance(tab, dict) else ""
                if not tab_id or tab_id in ids or not str((tab or {}).get("label") or "").strip() \
                        or not (isinstance((tab or {}).get("children"), list) and (tab or {}).get("children")):
                    ok_tabs = False
                    break
                ids.add(tab_id)
        if not ok_tabs:
            problems.add("TAB_GROUP_TABS_INVALID",
                         f"{key} 的 tabs 必须为 {TAB_GROUP_MIN_TABS}-{TAB_GROUP_MAX_TABS} 项，"
                         "每项含非空唯一 id、非空 label 与非空 children 数组")
        elif props.get("defaultTab") is not None and str(props.get("defaultTab")) not in ids:
            problems.add("TAB_GROUP_TABS_INVALID",
                         f"{key} 的 defaultTab={props.get('defaultTab')!r} 不在 tabs[].id 中")
        for tab in tabs if isinstance(tabs, list) else []:
            for child in (tab.get("children") or []) if isinstance(tab, dict) else []:
                ref = child.get("ref") if isinstance(child, dict) else child
                child_node = elements.get(ref) if isinstance(ref, str) else None
                if isinstance(child_node, dict) and child_node.get("type") == "TabGroup":
                    problems.add("TAB_GROUP_NESTED", f"{key} 的 Tab 内嵌套了 TabGroup {ref!r}")
    hidden = _tab_hidden_ids(spec)
    for key in sorted(_summary_block_ids(spec) & hidden):
        problems.add("TAB_GROUP_SUMMARY_HIDDEN",
                     f"核心结论区块 {key} 藏在非默认 Tab 中；移到 TabGroup 外或默认 Tab 内")
    sources = spec.get("dataSources") if isinstance(spec.get("dataSources"), dict) else {}
    live_keys = {k for k, cfg in sources.items()
                 if isinstance(cfg, dict) and str(cfg.get("mode") or "") == "LIVE"}
    for ds_key in sorted(live_keys):
        bound = [k for k, node in elements.items() if isinstance(node, dict)
                 and str((node.get("props") if isinstance(node.get("props"), dict) else {}).get("dataSource") or "") == ds_key]
        if bound and all(b in hidden for b in bound):
            problems.add("TAB_GROUP_LIVE_HIDDEN",
                         f"LIVE 数据源 {ds_key} 的所有绑定区块都藏在非默认 Tab；"
                         "至少保留一个绑定区块在默认可见区域")


def _check_valuation_gauges(spec, problems):
    """R6-B ValuationGauge 静态门禁：encode 等长/最少交易日与有效值、窗口档位白名单。"""
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    for key, node in elements.items():
        if not isinstance(node, dict) or node.get("type") != "ValuationGauge":
            continue
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        encode = props.get("encode") if isinstance(props.get("encode"), dict) else {}
        if not encode.get("dates") and not encode.get("values"):
            problems.add("VALUATION_ENCODE_INVALID", f"{key} 缺少 encode.dates / encode.values")
            continue
        dates, dates_ref = _resolved_array(spec, props, "dates", key)
        values, values_ref = _resolved_array(spec, props, "values", key)
        if dates is None or values is None or not dates or not values:
            problems.add("VALUATION_ENCODE_INVALID",
                         f"{key} 的 encode.dates / encode.values 必须是非空数组或可解析的 {{$ref}}")
            continue
        if len(dates) != len(values):
            problems.add("VALUATION_ENCODE_INVALID",
                         f"{key} 的 encode.dates（{len(dates)}）与 encode.values（{len(values)}）不等长")
            continue
        if len(dates) < VALUATION_MIN_DATES or not all(IBM.is_valid_date(d) for d in dates[:400]):
            problems.add("VALUATION_ENCODE_INVALID",
                         f"{key} 的 encode.dates 仅 {len(dates)} 点或含非法日期"
                         f"（需 ≥{VALUATION_MIN_DATES} 个合法 YYYY-MM-DD 交易日）")
            continue
        finite_count = 0
        for v in values[:400]:
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                finite_count += 1
        if finite_count < VALUATION_MIN_VALUES:
            problems.add("VALUATION_ENCODE_INVALID",
                         f"{key} 的 encode.values 有效数值仅 {finite_count} 个（需 ≥{VALUATION_MIN_VALUES}；"
                         "允许负值如 ERP，跳过 null/NaN）")
            continue
        controls = props.get("controls") if isinstance(props.get("controls"), dict) else {}
        windows = controls.get("windows")
        if windows is not None:
            if not (isinstance(windows, list) and windows
                    and all(isinstance(w, str) and w in IBM.VALUATION_WINDOWS for w in windows)):
                problems.add("VALUATION_WINDOW_INVALID",
                             f"{key} 的 controls.windows={windows!r} 非法"
                             f"（只能从 {'/'.join(IBM.VALUATION_WINDOWS)} 中选）")


def _sig_groups(props):
    """SignalBoard 归一化分组：groups（1..4）或扁平 items（视为单组）。

    返回 (groups, ok)；groups 为 [(title_or_None, items_list)]。
    """
    raw_groups = props.get("groups")
    if raw_groups is not None:
        if not isinstance(raw_groups, list) or not raw_groups:
            return [], False
        out = []
        for group in raw_groups:
            group = group if isinstance(group, dict) else {}
            items = group.get("items") if isinstance(group.get("items"), list) else []
            out.append((str(group.get("title") or "") or None, items))
        return out, True
    flat = props.get("items")
    if not isinstance(flat, list):
        return [], False
    return [(None, flat)], True


def _sig_text(spec, props, item, key):
    """SignalBoard/ScenarioMatrix 字段解析：字符串或按 dataSource 快照解析的 $ref。

    返回 (文本或 None, 是否 $ref)。$ref 解析失败或解析为空 → (None, True)。
    """
    raw = item.get(key)
    if isinstance(raw, dict) and isinstance(raw.get("$ref"), str):
        data = _snapshot_for(spec, str(props.get("dataSource") or ""))
        resolved = resolve_path(data, raw["$ref"]) if data is not None else None
        if resolved is None or not isinstance(resolved, (str, int, float)) \
                or not str(resolved).strip():
            return None, True
        return str(resolved), True
    if not isinstance(raw, str) or not raw.strip():
        return None, False
    return raw, False


def _check_signal_boards(spec, problems):
    """R6-C SignalBoard 静态门禁：分组/数量 / asOf / lag / status / 裸内部字段名。"""
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    for key, node in elements.items():
        if not isinstance(node, dict) or node.get("type") != "SignalBoard":
            continue
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        groups, ok = _sig_groups(props)
        total = sum(len(items) for _, items in groups)
        if not ok or not (1 <= len(groups) <= SIGNAL_BOARD_MAX_GROUPS) \
                or not (1 <= total <= SIGNAL_BOARD_MAX_ITEMS):
            problems.add("SIGNAL_BOARD_ITEMS_INVALID",
                         f"{key} 的分组结构非法（groups 须 1-{SIGNAL_BOARD_MAX_GROUPS} 组或扁平 items，"
                         f"信号总数 1-{SIGNAL_BOARD_MAX_ITEMS} 条，当前 {total} 条）")
            continue
        for _, items in groups:
            for item in items:
                item = item if isinstance(item, dict) else {}
                label = str(item.get("label") or "").strip()
                if not label:
                    problems.add("SIGNAL_BOARD_ITEMS_INVALID",
                                 f"{key} 存在缺非空 label（业务信号名）的信号条目")
                elif is_internal_field_header(label):
                    problems.add("INTERNAL_FIELD_HEADER",
                                 f"{key} 信号名裸内部字段名 {label!r}；改成业务信号名（如「基差升水幅度」）")
                as_of, _ = _sig_text(spec, props, item, "asOf")
                if as_of is None:
                    problems.add("SIGNAL_BOARD_ASOF_REQUIRED",
                                 f"{key} 信号 {label!r} 缺非空 asOf（数据观察日）")
                lag = item.get("lag")
                if not (isinstance(lag, str) and lag in SIGNAL_LAGS):
                    problems.add("SIGNAL_BOARD_LAG_INVALID",
                                 f"{key} 信号 {label!r} 的 lag={lag!r} 非法"
                                 f"（只能从 {'/'.join(SIGNAL_LAGS)} 中选）")
                status = item.get("status")
                if not (isinstance(status, str) and status in SIGNAL_STATUSES):
                    problems.add("SIGNAL_BOARD_STATUS_INVALID",
                                 f"{key} 信号 {label!r} 的 status={status!r} 非法"
                                 f"（只能从 {'/'.join(SIGNAL_STATUSES)} 中选）")


def _check_scenario_matrices(spec, problems):
    """R6-C ScenarioMatrix 静态门禁：情景数量 / 四要素 / tone 白名单。"""
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    for key, node in elements.items():
        if not isinstance(node, dict) or node.get("type") != "ScenarioMatrix":
            continue
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        scenarios = props.get("scenarios")
        if not (isinstance(scenarios, list)
                and SCENARIO_MIN_COUNT <= len(scenarios) <= SCENARIO_MAX_COUNT):
            problems.add("SCENARIO_MATRIX_ITEMS_INVALID",
                         f"{key} 的 scenarios 必须是 {SCENARIO_MIN_COUNT}-{SCENARIO_MAX_COUNT} 项数组"
                         f"（当前 {len(scenarios) if isinstance(scenarios, list) else '非数组'}）")
            continue
        for scenario in scenarios:
            scenario = scenario if isinstance(scenario, dict) else {}
            name = str(scenario.get("name") or "").strip()
            missing = []
            for field in SCENARIO_REQUIRED_FIELDS:
                text, _ = _sig_text(spec, props, scenario, field)
                if text is None:
                    missing.append(field)
            if missing or not name:
                problems.add("SCENARIO_MATRIX_FIELDS_REQUIRED",
                             f"{key} 情景 {name or '?'} 缺非空字段：{', '.join(missing or ['name'])}")
            tone = scenario.get("tone")
            if tone is not None and not (isinstance(tone, str) and tone in SCENARIO_TONES):
                problems.add("SCENARIO_MATRIX_TONE_INVALID",
                             f"{key} 情景 {name} 的 tone={tone!r} 非法"
                             f"（只能从 {'/'.join(SCENARIO_TONES)} 中选）")


def _check_event_studies(spec, problems):
    """R6-D EventStudyChart 静态门禁：offsets 严格升序整数含 0 且长度 ≥3、samples 非空等长。"""
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    for key, node in elements.items():
        if not isinstance(node, dict) or node.get("type") != "EventStudyChart":
            continue
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        encode = props.get("encode") if isinstance(props.get("encode"), dict) else {}
        data = _snapshot_for(spec, str(props.get("dataSource") or ""))
        encode_r = _deref(encode, data) if data is not None else encode
        offsets = encode_r.get("offsets") if isinstance(encode_r, dict) else None
        ok_offsets = isinstance(offsets, list) and len(offsets) >= ES_MIN_OFFSETS
        if ok_offsets:
            prev = None
            for o in offsets:
                number = _num(o)
                if number is None or number != int(number):
                    ok_offsets = False
                    break
                value = int(number)
                if prev is not None and value <= prev:
                    ok_offsets = False
                    break
                prev = value
            else:
                ok_offsets = ok_offsets and any(o == 0 or _num(o) == 0 for o in offsets)
        samples = encode_r.get("samples") if isinstance(encode_r, dict) else None
        ok_samples = isinstance(samples, list) and bool(samples)
        if ok_samples:
            for s in samples:
                values = s.get("values") if isinstance(s, dict) else None
                if not isinstance(values, list) or len(values) != len(offsets or []):
                    ok_samples = False
                    break
        if not ok_offsets or not ok_samples:
            problems.add("EVENT_STUDY_ENCODE_INVALID",
                         f"{key} 的 encode.offsets / encode.samples 非法"
                         f"（offsets 须 ≥{ES_MIN_OFFSETS} 个严格升序整数且含 0，"
                         "samples 非空且每条 values 与 offsets 等长）")


def _num(value):
    """数值解析：bool/NaN/inf 一律 None（与 IBM._finite 同口径，避免循环导入直接复用）。"""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _kline_encode(spec, node):
    """KlineChart encode 解析（$ref 按 dataSource 快照解引用），返回 (props_r, encode_r)。"""
    props = node.get("props") if isinstance(node.get("props"), dict) else {}
    encode = props.get("encode") if isinstance(props.get("encode"), dict) else {}
    data = _snapshot_for(spec, str(props.get("dataSource") or ""))
    if data is not None:
        props = _deref(props, data)
        encode = props.get("encode") if isinstance(props.get("encode"), dict) else {}
    return props, encode


def _check_kline_charts(spec, problems):
    """R6-D KlineChart 静态门禁：日期/OHLC 结构、levels、markers、ranges 档位白名单。"""
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    for key, node in elements.items():
        if not isinstance(node, dict) or node.get("type") != "KlineChart":
            continue
        props, encode = _kline_encode(spec, node)
        dates_raw = encode.get("dates") if isinstance(encode.get("dates"), list) else []
        dates = [IBM.normalize_date(d) for d in dates_raw]
        ok_dates = all(d is not None for d in dates) and len(dates) >= KLINE_MIN_DATES
        if ok_dates and any(dates[i] <= dates[i - 1] for i in range(1, len(dates))):
            ok_dates = False
        cols = {}
        for name in ("open", "high", "low", "close"):
            arr = encode.get(name)
            cols[name] = [v for v in arr] if isinstance(arr, list) else None
        ok_cols = ok_dates and all(cols[name] is not None and len(cols[name]) == len(dates)
                                   for name in ("open", "high", "low", "close"))
        if ok_cols:
            for i in range(len(dates)):
                values = {}
                for name, arr in cols.items():
                    number = _num(arr[i])
                    if number is None or number <= 0:
                        ok_cols = False
                        break
                    values[name] = number
                if not ok_cols:
                    break
                if values["low"] > min(values["open"], values["close"]) or \
                        values["high"] < max(values["open"], values["close"]):
                    ok_cols = False
                    break
        volume = encode.get("volume")
        if volume is not None:
            if not isinstance(volume, list) or len(volume) != len(dates) or \
                    any(v is not None and (not isinstance(v, (int, float)) or isinstance(v, bool)
                                           or not math.isfinite(v) or v < 0) for v in volume):
                problems.add("KLINE_ENCODE_INVALID", f"{key} 的 encode.volume 须与 dates 等长的非负数组（允许 null）")
        ma = encode.get("ma")
        if ma is not None:
            if not isinstance(ma, dict) or not ma or \
                    any(not isinstance(v, list) or len(v) != len(dates) for v in ma.values()):
                problems.add("KLINE_ENCODE_INVALID", f"{key} 的 encode.ma 须为非空 {{名称: 与 dates 等长数组}} 字典")
        if not ok_dates or not ok_cols:
            problems.add("KLINE_ENCODE_INVALID",
                         f"{key} 的 encode 非法：dates 需 ≥{KLINE_MIN_DATES} 个严格升序合法日期"
                         "（兼容 YYYYMMDD），open/high/low/close 与 dates 等长且全为正数"
                         "（每根满足 low ≤ min(open,close) 且 high ≥ max(open,close)）")
        levels = props.get("levels")
        if levels is not None:
            ok_levels = isinstance(levels, list) and len(levels) <= KLINE_MAX_LEVELS
            if ok_levels:
                for lv in levels:
                    price = _num(lv.get("price")) if isinstance(lv, dict) else None
                    if price is None or price <= 0:
                        ok_levels = False
                        break
            if not ok_levels:
                problems.add("KLINE_LEVELS_INVALID",
                             f"{key} 的 levels 非法（最多 {KLINE_MAX_LEVELS} 条，每条须含正数 price）")
        markers = props.get("markers")
        if markers is not None:
            ok_markers = isinstance(markers, list) and len(markers) <= KLINE_MAX_MARKERS
            if ok_markers:
                for mk in markers:
                    label = str(mk.get("label") or "").strip() if isinstance(mk, dict) else ""
                    if not label or IBM.normalize_date(mk.get("date")) is None:
                        ok_markers = False
                        break
            if not ok_markers:
                problems.add("KLINE_MARKERS_INVALID",
                             f"{key} 的 markers 非法（最多 {KLINE_MAX_MARKERS} 条，"
                             "每条须含合法 date 与非空 label）")
        controls = props.get("controls") if isinstance(props.get("controls"), dict) else {}
        ranges = controls.get("ranges")
        if ranges is not None:
            if not (isinstance(ranges, list) and ranges
                    and all(isinstance(r, str) and r in KLINE_RANGES for r in ranges)):
                problems.add("KLINE_RANGE_INVALID",
                             f"{key} 的 controls.ranges={ranges!r} 非法"
                             f"（只能从 {'/'.join(KLINE_RANGES)} 中选）")


def _check_scatter_quadrants(spec, problems):
    """R6-E ScatterQuadrant 静态门禁：必填字段 / divider / format 白名单、
    points 3-120 且有效坐标点 ≥3、frontier 若传则有效点 ≥2（缺失坐标点跳过绝不填 0）。"""
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    for key, node in elements.items():
        if not isinstance(node, dict) or node.get("type") != "ScatterQuadrant":
            continue
        props, encode = _kline_encode(spec, node)
        bad_props = not (str(props.get("title") or "").strip()
                         and str(props.get("asOf") or "").strip())
        for axis_name in ("xAxis", "yAxis"):
            axis = props.get(axis_name) if isinstance(props.get(axis_name), dict) else {}
            if not str(axis.get("label") or "").strip():
                bad_props = True
            divider = axis.get("divider")
            if divider is not None and not (
                    (isinstance(divider, (int, float)) and not isinstance(divider, bool)
                     and math.isfinite(divider))
                    or (isinstance(divider, str) and divider in SQ_DIVIDERS)):
                bad_props = True
            fmt = axis.get("format")
            if fmt is not None and (not isinstance(fmt, str) or fmt not in SQ_FORMATS):
                bad_props = True
            inverse = axis.get("inverse")
            if inverse is not None and not isinstance(inverse, bool):
                bad_props = True
        quadrants = props.get("quadrants")
        if quadrants is not None:
            if not isinstance(quadrants, dict):
                bad_props = True
            else:
                for label in quadrants.values():
                    if not str(label or "").strip():
                        bad_props = True
                        break
        size_axis = props.get("sizeAxis")
        if size_axis is not None and not (
                isinstance(size_axis, dict) and str(size_axis.get("label") or "").strip()):
            bad_props = True
        height = props.get("height")
        if height is not None and not (
                isinstance(height, (int, float)) and not isinstance(height, bool)
                and math.isfinite(height) and height > 0):
            bad_props = True
        if bad_props:
            problems.add("SCATTER_PROPS_INVALID",
                         f"{key} 的 props 非法：title / asOf / xAxis.label / yAxis.label 必填非空，"
                         f"divider 只能是有限数值或 {'/'.join(SQ_DIVIDERS)}（默认 median），"
                         f"format 只能从 {'/'.join(SQ_FORMATS)} 中选，quadrants/sizeAxis 可选")
        points = encode.get("points") if isinstance(encode.get("points"), list) else None
        ok_points = isinstance(points, list) and SQ_MIN_POINTS <= len(points) <= SQ_MAX_POINTS
        valid_count = 0
        if ok_points:
            for p in points:
                item = p if isinstance(p, dict) else {}
                name = str(item.get("name") or "").strip()
                x, y = _num(item.get("x")), _num(item.get("y"))
                if name and x is not None and y is not None:
                    valid_count += 1
        if not ok_points or valid_count < SQ_MIN_VALID:
            problems.add("SCATTER_ENCODE_INVALID",
                         f"{key} 的 encode.points 非法：长度须 {SQ_MIN_POINTS}-{SQ_MAX_POINTS}"
                         f"（当前 {len(points) if isinstance(points, list) else '非数组'}），"
                         f"有效坐标点（非空 name 且 x/y 为有限数值）须 ≥{SQ_MIN_VALID}"
                         f"（当前 {valid_count}；缺失坐标点运行时跳过并在脚注标明，绝不填 0）")
        frontier = encode.get("frontier")
        if frontier is not None:
            ok_frontier = isinstance(frontier, list)
            if ok_frontier:
                frontier_valid = 0
                for f in frontier:
                    item = f if isinstance(f, dict) else {}
                    if _num(item.get("x")) is not None and _num(item.get("y")) is not None:
                        frontier_valid += 1
                ok_frontier = frontier_valid >= 2
            if not ok_frontier:
                problems.add("SCATTER_ENCODE_INVALID",
                             f"{key} 的 encode.frontier 非法：若提供须为 ≥2 个有效有限坐标点"
                             "（每项 {x, y, label?}）")


def _check_r6_components(spec, problems):
    """R6-A 组件静态门禁（<50ms）：假回测拦截 / 对数非正拦截 / 热力图维度对齐。"""
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    for key, node in elements.items():
        if not isinstance(node, dict):
            continue
        node_type = str(node.get("type") or "")
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        if node_type == "BacktestChart":
            encode = props.get("encode") if isinstance(props.get("encode"), dict) else {}
            if not encode:
                problems.add("BACKTEST_ENCODE_INVALID", f"{key} 缺少 encode")
                continue
            dates, ref_used = _resolved_array(spec, props, "x", key)
            if dates is None or not dates:
                if not ref_used:
                    problems.add("BACKTEST_DATES_INVALID",
                                 f"{key} 的 encode.x 必须是日期数组或可解析的 {{$ref}}")
                else:
                    problems.add("BACKTEST_DATES_INVALID", f"{key} 的 encode.x $ref 解析不到日期数组")
                continue
            if len(dates) < BACKTEST_MIN_DATES or \
                    not all(IBM.is_valid_date(d) for d in dates[:400]):
                problems.add("BACKTEST_DATES_INVALID",
                             f"{key} 的 encode.x 仅 {len(dates)} 点或含非法日期"
                             f"（需 ≥{BACKTEST_MIN_DATES} 个合法 YYYY-MM-DD 交易日）")
                continue
            y = encode.get("y")
            if not (isinstance(y, dict) and y):
                problems.add("BACKTEST_ENCODE_INVALID", f"{key} 的 encode.y 必须是非空对象")
                continue
            series_lengths = []
            non_positive = False
            data = _snapshot_for(spec, str(props.get("dataSource") or ""))
            for name, values in y.items():
                arr = values
                if isinstance(values, dict) and isinstance(values.get("$ref"), str):
                    resolved = resolve_path(data, values["$ref"]) if data is not None else None
                    arr = resolved if isinstance(resolved, list) else None
                if not isinstance(arr, list) or not arr:
                    problems.add("BACKTEST_ENCODE_INVALID",
                                 f"{key} 的系列 {name!r} 不是非空数组且 $ref 解析不到")
                    continue
                series_lengths.append((name, len(arr)))
                for v in arr[:400]:
                    if isinstance(v, (int, float)) and not isinstance(v, bool) and v <= 0:
                        non_positive = True
                        break
            for name, length in series_lengths:
                if length != len(dates):
                    problems.add("BACKTEST_ENCODE_INVALID",
                                 f"{key} 的系列 {name!r} 长度 {length} 与日期数 {len(dates)} 不等长")
            controls = props.get("controls") if isinstance(props.get("controls"), dict) else {}
            ranges = controls.get("ranges")
            if ranges is not None:
                if not (isinstance(ranges, list) and ranges
                        and all(isinstance(r, str) and r in BACKTEST_RANGES for r in ranges)):
                    problems.add("BACKTEST_RANGE_INVALID", f"{key} 的 controls.ranges={ranges!r} 非法")
            default_scale = str(controls.get("defaultScale") or "").strip()
            if default_scale == "log" and non_positive:
                problems.add("BACKTEST_LOG_SCALE_NONPOSITIVE",
                             f"{key} 声明 defaultScale=log 但净值序列含 ≤0 的点")
            metrics = props.get("metrics")
            if metrics is not None:
                if not (isinstance(metrics, list) and metrics
                        and all(isinstance(m, str) and m in BACKTEST_METRICS for m in metrics)):
                    problems.add("BACKTEST_METRICS_INVALID", f"{key} 的 metrics={metrics!r} 非法")
        elif node_type == "HeatmapChart":
            mode = str(props.get("mode") or "monthly_return").strip()
            if mode not in HEATMAP_MODES:
                problems.add("HEATMAP_MODE_INVALID", f"{key} 的 mode={props.get('mode')!r} 非法")
                mode = "monthly_return"
            values = props.get("values")
            if not (isinstance(values, list) and values
                    and all(isinstance(row, list) for row in values)):
                problems.add("HEATMAP_VALUES_REQUIRED", f"{key} 的 values 必须是非空二维数组")
                continue
            if mode == "monthly_return":
                for r_index, row in enumerate(values):
                    if not (1 <= len(row) <= 12):
                        problems.add("HEATMAP_DIMENSION_MISMATCH",
                                     f"{key} 第 {r_index + 1} 行月度值长度 {len(row)} 不在 1-12 之间")
                        break
            else:
                x_labels = props.get("xLabels")
                y_labels = props.get("yLabels")
                if not (isinstance(x_labels, list) and x_labels
                        and isinstance(y_labels, list) and y_labels):
                    problems.add("HEATMAP_DIMENSION_MISMATCH",
                                 f"{key} 的 matrix 模式必须提供非空 xLabels 与 yLabels")
                    continue
                if len(values) != len(y_labels):
                    problems.add("HEATMAP_DIMENSION_MISMATCH",
                                 f"{key} 的 values 行数 {len(values)} 与 yLabels 数 {len(y_labels)} 不一致")
                for r_index, row in enumerate(values):
                    if len(row) != len(x_labels):
                        problems.add("HEATMAP_DIMENSION_MISMATCH",
                                     f"{key} 第 {r_index + 1} 行长度 {len(row)} 与 xLabels 数 {len(x_labels)} 不一致")
                        break


def _check_snapshot_budget(spec, problems):
    """单页 snapshots JSON 字节预算（合计 > 800KB 报 SNAPSHOT_BUDGET_EXCEEDED）。"""
    snapshots = spec.get("snapshots")
    if not isinstance(snapshots, dict) or not snapshots:
        return
    size = len(json.dumps(snapshots, ensure_ascii=False, default=str).encode("utf-8"))
    if size > SNAPSHOT_BUDGET_BYTES:
        problems.add("SNAPSHOT_BUDGET_EXCEEDED",
                     f"snapshots 合计 {size}B 超过 {SNAPSHOT_BUDGET_BYTES}B 预算")


def validate_spec(spec, *, receipts=None, expected_title=None, required_roles=None):
    """hybrid-v1 spec 静态质量门禁；纯确定性校验，单次 <50ms。

    receipts["roles"] / required_roles：build_context 已注册角色（role_id 列表）。
    required_roles 是计划要求必须绑定的实时角色（execution_plan.runtime_roles），
    非空时启用 credentialRole 绑定门禁（LIVE_CREDENTIAL_ROLE_UNKNOWN /
    LIVE_ROLE_NOT_BOUND），在 <50ms 静态阶段拦住漏绑/拼错，避免带未绑定 Grant
    去跑浏览器撞 LIVE_BINDING_NOT_OBSERVED 后被 always_deliver 降级。
    """
    started = time.perf_counter()
    problems = _Problems()
    notes = []
    if not isinstance(spec, dict):
        problems.add("ELEMENTS_EMPTY", "spec 必须是 JSON 对象")
        spec = {}
    if str(spec.get("schemaVersion")) != SCHEMA_VERSION:
        problems.add("SCHEMA_VERSION_INVALID", f"schemaVersion={spec.get('schemaVersion')!r}，必须为 {SCHEMA_VERSION!r}")
    if str(spec.get("renderEngine") or "") != RENDER_ENGINE:
        problems.add("RENDER_ENGINE_INVALID", f"renderEngine={spec.get('renderEngine')!r}，必须为 {RENDER_ENGINE!r}")
    theme = spec.get("theme")
    layout = str(theme.get("layoutVariant") or "") if isinstance(theme, dict) else ""
    if layout not in LAYOUT_VARIANTS:
        problems.add("LAYOUT_VARIANT_INVALID", f"theme.layoutVariant={layout!r} 非法")
    elements = spec.get("elements")
    root = spec.get("root")
    if not isinstance(elements, dict) or not elements:
        problems.add("ELEMENTS_EMPTY", "elements 必须是非空对象")
        elements = {}
    if not (isinstance(root, str) and root):
        problems.add("ROOT_REQUIRED", "缺少 root 根区块 ID")
    elif root not in elements:
        problems.add("ROOT_NOT_IN_ELEMENTS", f"root={root!r} 不在 elements 中")
    notes.extend(_check_graph(spec, problems, enabled_r6=enabled_r6_components()))
    _check_data_sources(spec, problems)
    _receipts_roles = [str(r) for r in ((receipts or {}).get("roles") or [])] \
        if isinstance(receipts, dict) else []
    required_role_ids = [str(r) for r in (required_roles or [])]
    available_roles = list(dict.fromkeys(_receipts_roles + required_role_ids))
    _check_live_bindings(spec, problems, available_roles, required_role_ids)
    _check_charts(spec, problems, receipts)
    _check_r6_components(spec, problems)
    _check_valuation_gauges(spec, problems)
    _check_tab_groups(spec, problems)
    _check_signal_boards(spec, problems)
    _check_scenario_matrices(spec, problems)
    _check_event_studies(spec, problems)
    _check_kline_charts(spec, problems)
    _check_scatter_quadrants(spec, problems)
    _check_snapshot_budget(spec, problems)
    _check_research_contract(spec, problems, expected_title, notes)
    _check_custom_slots(spec, problems)
    _check_anti_padding(spec, problems)
    soft_warnings = []
    first_screen_warning = _check_first_screen_evidence(spec, problems)
    if first_screen_warning:
        soft_warnings.append(first_screen_warning)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
    codes = problems.codes()
    fix_hints = {code: FIX_HINTS[code] for code in dict.fromkeys(codes) if code in FIX_HINTS}
    # 绑定类问题给出带实际 role_id 的动态修复提示，模型可 1 秒对齐后重跑
    if available_roles:
        roles_text = ", ".join(available_roles)
        if "LIVE_CREDENTIAL_ROLE_UNKNOWN" in fix_hints:
            fix_hints["LIVE_CREDENTIAL_ROLE_UNKNOWN"] = \
                f"credentialRole 只能使用 build_context 已注册的 role_id：[{roles_text}]；按原名修正后重跑。"
        if "LIVE_ROLE_NOT_BOUND" in fix_hints:
            fix_hints["LIVE_ROLE_NOT_BOUND"] = \
                f"把计划要求的每个角色（[{roles_text}]）绑定到一个 mode=LIVE 数据源的 credentialRole，" \
                f"并声明 fallbackSnapshotRef 快照兜底；漏绑会在浏览器验收撞 LIVE_BINDING_NOT_OBSERVED 降级。"
    summary = {
        "blocks": len(elements),
        "components": sorted({str((node or {}).get("type")) for node in elements.values()
                              if isinstance(node, dict) and node.get("type")}),
        "layout_variant": layout,
        "problem_codes": list(dict.fromkeys(codes)),
    }
    if notes:
        summary["notes"] = notes
    result = {
        "ok": not problems.items,
        "elapsed_ms": elapsed_ms,
        "problems": problems.items,
        "fix_hints": fix_hints,
        "summary": summary,
    }
    if soft_warnings:
        result["soft_warnings"] = soft_warnings
    return result


def load_spec(source):
    """CLI/集成共用：路径或 @路径 → spec dict；解析失败抛 ValueError。"""
    path = str(source or "").strip()
    if path.startswith("@"):
        path = path[1:].strip()
    raw = Path(path).read_text(encoding="utf-8-sig")
    spec = json.loads(raw)
    if not isinstance(spec, dict):
        raise ValueError("spec 文件顶层必须是 JSON 对象")
    return spec


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(json.dumps({"ok": False, "problems": ["USAGE: python hybrid_spec_validator.py @spec.json"],
                          "fix_hints": {}, "summary": {}}, ensure_ascii=False))
        return 1
    arg = argv[0]
    try:
        if arg.startswith("@") or arg.endswith(".json"):
            spec = load_spec(arg)
        else:
            spec = json.loads(arg)
        result = validate_spec(spec, expected_title=(argv[1] if len(argv) > 1 else None) or None)
    except (OSError, ValueError) as exc:
        result = {"ok": False, "elapsed_ms": 0.0, "problems": [f"HYBRID_SPEC_FILE_INVALID: {exc}"],
                  "fix_hints": {"HYBRID_SPEC_FILE_INVALID": "spec 文件必须是可解析的 hybrid-v1 JSON。"},
                  "summary": {}}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
