#!/usr/bin/env python3
"""QBV bespoke 两步原子化流水线：prepare_bespoke + ship_bespoke。

目标：把「验证收据复用 → 建页/复用 → 凭证注册 → 计划冻结 → 路由绑定 → 编译 →
本地五视口验收 → 发布 → 回复骨架」收敛为进程内确定性串联，模型每步只给精简参数，
产物为 ≤2.5KB 的紧凑 JSON。

- prepare_bespoke：收据/合同 → （免重算）凭证注册 → execution_plan 冻结 →
  runtime_route 绑定 → bespoke-build-context.json。
- ship_bespoke：读 context → compile_bespoke_page（占位符自愈）→ verify_page.mjs
  本地五视口验收（warnings 聚合）→ 命中本地验收收据后同进程
  cmd_publish_verified（免二次 Chromium）→ reply-draft / validated_markdown。

红线：本模块是加法门面（Additive Facade），不改变既有子命令与 publish_workflow
(fork 路线) 的任何行为；受 QBV_BESPOKE_PIPELINE_ENABLED（默认 1）保护。
"""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import common as C
import delivery_state as DS
import execution_plan as EP
import fork_runtime_contract as FRC
import research_contract as RCon
import runtime_credentials as RC
import static_page as SP

CONTEXT_FILE = "bespoke-build-context.json"
FAILURE_FILE = "bespoke-ship-attempts.json"
COMPILED_SUBDIR = "bespoke"
CONTEXT_VERSION = "qbv_bespoke_build_context_v1"
MAX_RESULT_BYTES = 4500  # 紧凑 JSON 预算；超限按字段优先级裁剪（凭证关键字段永不裁剪）
COMPACT_LIMIT = 240
# bespoke 侧范围词汇 → 执行计划 scope kind
_BESPOKE_KIND_BY_SCOPE = {"single_asset": "single_asset", "multi_asset": "basket",
                          "market_screen": "market",
                          "basket": "basket", "sector": "multi_asset",
                          "index": "market_screen", "market": "market"}

# 与 dashboard_design_checks.mjs 的 DESIGN_FIX_HINTS 同步维护（A4 Error-as-Documentation）。
VERIFY_FIX_HINTS = {
    "TABLE_FONT_TOO_SMALL": "表格文字小于可读下限：在页面样式里调大 th/td 的 font-size（非 compact 样式 ≥14px，financial_terminal ≥12px），不要用缩放或截断规避。",
    "TITLE_FONT_TOO_SMALL": "主标题 h1 字号过小：按样式预设放大 h1 字号（普通页 ≥28px 移动端 / 36px 桌面端）。",
    "MODULE_TITLE_FONT_TOO_SMALL": "模块标题（.card-head h2/h3 或 data-qb-module-title）字号过小：普通页 ≥18px、financial_terminal ≥12px。",
    "BODY_FONT_TOO_SMALL": "正文（.text-panel/[data-qb-prose]）字号过小：普通页 ≥18px、research_report ≥16px、financial_terminal ≥12px。",
    "DESIGN_ROOT_MISSING": "自建页缺少设计根节点：给正文容器加 data-qb-page-design=\"<设计名>\"（如 factor-watch / research-report）。",
    "RANK_PAGE_PRIMARY_ORDER_MISSING": "排名页缺少明确排序的主榜单：给主表加 data-qb-rank-order=\"desc|asc\"，并为每行补 data-qb-rank-value=\"<可核验数值>\"，或改用 .body.bar 强弱柱图。",
    "RANK_PAGE_STACKED_TABLES": "排名页堆叠了多张全量表：先呈现强弱柱图，完整对照表放进 <details> 折叠，只保留一张展开主表。",
    "RANK_BY_FIELD_MISSING": "排名表 rank_by 指向的列不存在：按页面实际列名或 read 输出的 output_labels 修正 data-qb-rank-by。",
    "RANK_VALUE_MISSING": "排名行缺少可核验排序数值：每行补 data-qb-rank-value=\"<数值>\"，值与显示单元格一致。",
    "INTERNAL_FIELD_HEADER": "表头暴露内部字段名（asset/value/close 等）：改成业务列名（名称、代码、观察日、数值），或用 output_labels 映射。",
    "FIRST_SCREEN_SUMMARY_MISSING": "首屏缺可见结论：加 <div data-qb-summary>（≥20 字真实结论）并保证首屏可见，不要垫到页尾。",
    "LONG_TABLE_FIRST_SCREEN": "首屏被长表格占据：把 >12 行的表格移出首屏或放进 <details open> 折叠，首屏留给结论/主图/TopN。",
    "LONG_TABLE_NOT_COLLAPSED": ">50 行的表格未折叠：包进 <details>，默认收起，展开保留全量数据。",
    "INTERACTIVITY_REQUIREMENT_LOST": "页面声明了交互要求（data-qb-interactivity-required=\"true\"）但没有可交互图表：补 QBCharts.render 图表或删掉该声明。",
    "METRIC_DATE_MISSING": "实时指标缺自身数据日期：给 [data-qb-metric] 文本附上数据返回日期（如 2026-12-19），不从系统时间反推。",
    "FACTOR_CADENCE_MISSING": "缺数据节奏分层声明：用 data-qb-fresh-cell=\"daily|weekly|snapshot\" 标注各数据层节奏。",
    "FACTOR_CONCLUSION_MISSING": "因子观察台缺主结论节点：加 data-qb-conclusion 且放首屏，写 ≥30 字完整判断。",
    "FACTOR_CONCLUSION_NOT_FIRST_SCREEN": "主结论不在首屏：压缩导语、上移结论节点。",
    "FACTOR_CONCLUSION_PLACEHOLDER": "主结论仍是占位文本：等数据绑定生成完整判断，或明确标注取数失败。",
    "FACTOR_NAV_NOT_FIRST_SCREEN": "因子导航/分组未整体进入首屏：调整移动端换行，避免横向截断。",
    "FULL_WIDTH_CHART_STACK": "非折叠 full-width 图表超过 3 张：改双列分组、页签或 <details> 折叠（研究长图最多保留 1 张全宽主图）。",
    "MARKDOWN_RESIDUE": "正文残留 **加粗** 或 Markdown 表格符号：正文节点加 data-qb-text-format=\"plain\" 或改写为 HTML。",
    "PRESET_H1_NOT_IN_MAIN": "预设活页的主标题须位于 <main> 正文内，使预设样式实际生效。",
    "INTERACTIVITY_MISSING": "页面缺可交互图表：用 QBCharts.render + QB_CHART_RUNTIME 接入，并配同数据完整表格。",
    "CHART_DRAWING_MISSING": "图表画布宽高为 0 或不可见：若图表位于多 Tab 页签或 <details> 折叠面板内，须提供可点击的 Tab 按钮或 <summary>（带 data-qb-tab-id/data-qb-tab-panel、aria-controls 或 data-tab 等可寻址属性），并在切换激活回调中调用 QBCharts.render 重画或 chart.resize() 确保展开后画布宽高 > 0；禁止把图表留在没有任何交互入口的 display:none 容器中。",
    "CHART_PRESENTATION_PENDING": "图表长期停留在加载态：确认取数回调最终调用了 QBCharts.render；若图表在多 Tab/折叠面板内，必须在页签激活回调中触发渲染，不要让面板停留在 pending。",
    "CHART_INSTANCE_OR_SERIES_MISSING": "图表实例缺失或 series 无有效数值：确认 QBCharts.render 的实例与容器正确绑定（不要复用旧实例），option.series 含有限数值；数据为空时先修正取数或回退数据表。",
    "CHART_PRESENTATION_FAILED": "图表渲染抛错：按面板 data-qb-render-error 的异常信息修正 option/draw 回调后重跑 ship_bespoke；不要把渲染失败伪装成成功。",
    "LAYOUT_ROW_HEIGHT_IMBALANCE": "同行并排槽位真实内容高度严重失衡（R_h>1.65 且差>260px）：把长表/动态榜单改为独占全宽 Band（span:12），或把矮组件移出该带。",
    "LAYOUT_BAND_DEAD_SPACE": "多列带大面积死白（V_dead>20%）：收口孤儿半行（让末块补满 12 列）或重排该带，避免半屏留白。",
}

# 已知验收问题码前缀：problem 行文本里出现大写 DOM ID/选择器干扰时，
# 仍能可靠提取标准错误码（与 VERIFY_FIX_HINTS 覆盖面同步维护）。
KNOWN_PROBLEM_CODE_PREFIXES = (
    "CHART_", "FALLBACK_", "PANEL_", "FIRST_SCREEN_", "LONG_TABLE_", "RANK_",
    "FACTOR_", "DESIGN_", "TABLE_", "TITLE_", "MODULE_", "BODY_",
    "INTERACTIVITY_", "METRIC_", "FULL_WIDTH_", "MARKDOWN_", "PRESET_",
)

HTML_CHECKLIST = {
    "required_placeholders": [
        "<!-- QB_SHARED_SHELL_CSS -->",
        "<!-- QB_SHARED_SHELL_HEADER -->",
        "<!-- QB_SHARED_SHELL_FOOTER -->",
        "<!-- QB_SHARED_SHELL_MODAL -->",
        "<!-- QB_SHARED_SHELL_JS -->",
    ],
    "self_heal": "缺失的共享壳占位符与 QBCharts 运行时会在编译时自动注入（幂等；soft gate: BESPOKE_PLACEHOLDER_AUTO_INJECTED）",
    "chart_runtime": "页面调用 QBCharts.render/prepare 前需要 <!-- QB_CHART_RUNTIME -->；缺失时编译器自动注入",
    "design_root": "自建页需要 <div data-qb-page-design=\"...\"> 根节点；首屏放可见结论 data-qb-summary 与核心指标 data-qb-metric",
    "rank_table": "主榜表加 data-qb-rank-order=\"desc|asc\" 且每行带 data-qb-rank-value；表头用业务列名，不用内部字段名",
    "asset_info": "接入公司信息须保留唯一的 <!-- QB_ASSET_INFO --> 占位符",
}

ROUTE_BIND_FIX_HINT = {
    "ROUTE_TURN_MISMATCH": "发现的验证收据属于同一任务的更早轮次；在验证收据的同一轮内运行 prepare_bespoke，或先 interpret 确认同页维护权限后显式走 reuse_verified_registrations。",
    "ROUTE_RECEIPT_MISMATCH": "注册与路由必须使用同一份原始验证收据；不要重新验证公式或手改收据，用注册返回的 plan_role_reference 里的 validation_receipt_file。",
    "PLAN_REVISION_CONFLICT": "计划在本轮被修订过：用返回的 current_plan_hash 重新执行 prepare_bespoke（它会自动读取当前计划修订版本）。",
}

# R5-v19 缺陷 3：valid=true 后禁止在最终回复首行追加校验/发布元话术。
# 文案与 validate_agent_reply._FINAL_REPLY_INSTRUCTION 保持一致，修改需同步。
FINAL_REPLY_INSTRUCTION = (
    "最终回复直接以 validated_markdown 的原文开头：第一行必须是页面业务标题或正文首句；"
    "严禁在开头或任何位置添加“校验通过 / valid=true / validated_markdown / 页面已通过验收 / "
    "以下是最终交付”等工程元说明，也不复述工具返回的字段值。"
)


def enabled():
    """Additive-facade feature flag; default on, opt-out via env."""
    return os.environ.get("QBV_BESPOKE_PIPELINE_ENABLED", "1").strip().lower() not in ("0", "false", "off", "no")


# ── R5 (M2) Track B：hybrid-v1 声明式 spec 通道（开关 + 失败 2 次自动回退） ──
HYBRID_ATTEMPTS_FILE = "hybrid-spec-attempts.json"
HYBRID_FALLBACK_AFTER = 2


def hybrid_enabled():
    """hybrid-v1 总开关；默认开启，QBV_HYBRID_V1_ENABLED=0 秒级回滚并拒绝 spec_file。"""
    return os.environ.get("QBV_HYBRID_V1_ENABLED", "1").strip().lower() not in ("0", "false", "off", "no")


def hybrid_skip_local_verify():
    """纯声明式 hybrid-v1 页过 <50ms 静态门禁后跳过本地重型五视口 Playwright；
    公网同步冒烟 _public_smoke_with_retry 始终保留为强制门禁，绝不受本开关影响。"""
    return os.environ.get("QBV_HYBRID_SKIP_LOCAL_VERIFY", "1").strip().lower() not in ("0", "false", "off", "no")


# ── 路线A editorial-v1：编辑部 Design System 通道（默认优先；QBV_EDITORIAL_V1_ENABLED=0 秒级回滚） ──
EDITORIAL_GUIDE = "guides/editorial-ui-prompt.md"


def editorial_enabled():
    """editorial-v1（路线A 编辑部版式）总开关；默认开启，QBV_EDITORIAL_V1_ENABLED=0 拒绝 editorial_* 参数。"""
    return os.environ.get("QBV_EDITORIAL_V1_ENABLED", "1").strip().lower() not in ("0", "false", "off", "no")


# ── R6-A：回测/多资产场景按需注入金融组件提示（防 Token 膨胀：默认不带，命中场景
# 且组件未被 QB_HYBRID_DISABLED_COMPONENTS 禁用时才在 prepare_bespoke payload 附带） ──
_R6_BACKTEST_QUERY_RE = re.compile(r"回测|策略|净值|定投|夏普|最大回撤|年化|基准对比|多资产", re.I)
_R6_HEATMAP_QUERY_RE = re.compile(r"月度收益|相关性|热力|矩阵|日历", re.I)
# R6-B：TabGroup（多视图/多合约切换）/ ValuationGauge（估值水位/分位/ERP）场景正则
_R6_TABGROUP_QUERY_RE = re.compile(
    r"多视图|视图切换|标签页|多合约|分市场|分指数|分板块|分品种|切换对比|多空切换|多方案|持有期|工作台|\b(?:IM|IC|IF|IH)\b",
    re.I,
)
_R6_VALUATION_QUERY_RE = re.compile(
    r"估值|分位|ERP|股债性价比|贵不贵|估值温度|水位计|温度计|历史水位|PE[\s_-]*TTM|PB[\s_-]*MRQ|市盈率|市净率",
    re.I,
)
# R6-C：SignalBoard（盯盘/混合口径信号监控）/ ScenarioMatrix（盘前剧本/多路径推演）场景正则
_R6_SIGNAL_QUERY_RE = re.compile(
    r"盯盘|信号|监测|监控|异动|突破|基差|升水|贴水|盘中|预警|触发|混合口径",
    re.I,
)
_R6_SCENARIO_QUERY_RE = re.compile(
    r"情景|剧本|推演|多路径|路径矩阵|应对策略|应对方案|盘前|失效边界|证伪",
    re.I,
)
# R6-D：EventStudyChart（事件研究 T=0 对齐统计）/ KlineChart（K 线与价位/信号点标注）场景正则
_R6_EVENT_STUDY_QUERY_RE = re.compile(
    r"T=0|事件对齐|事件窗口|历次.*后|公告后|财报后|加息后|降准后|胜率分布",
    re.I,
)
_R6_KLINE_QUERY_RE = re.compile(
    r"K线|日K|均线|支撑位|阻力位|压力位|突破点|价位标注|技术形态|query_kline",
    re.I,
)
# R6-E：ScatterQuadrant（性价比象限/风险收益前沿散点）场景正则
_R6_SCATTER_QUERY_RE = re.compile(
    r"性价比|四象限|象限|风险收益|有效前沿|前沿曲线|估值.{0,6}盈利|盈利.{0,6}估值|"
    r"PE.{0,4}ROE|ROE.{0,4}PE|PB.{0,4}ROE|ROE.{0,4}PB|散点|气泡",
    re.I,
)
_R6_COMPONENT_HINTS = {
    "BacktestChart": (
        "type=BacktestChart：回测曲线工作台。encode.x 必须为 ≥20 个真实交易日 YYYY-MM-DD，"
        "encode.y 为 {系列名: 净值数组}；props.benchmark 指基准系列名；"
        "controls.ranges 窗口档位统一文案「YYYY至今 / 近3年 / 近5年 / 全历史」"
        "（YTD 动态取最新年份、样本不足自动置灰；1Y 仅显式包含时展示）；"
        "切换窗口绩效条实时重算（区间收益/年化/最大回撤/相对基准超额，可选夏普 props.rf）；"
        "线性/对数只作用主图、回撤副图恒线性；收益率模式或切片含非正值自动禁对数。"
        "极简骨架（快照 series 键名与 $ref 均可中文，直接套用）："
        '{"type":"BacktestChart","props":{"dataSource":"snap_bt","benchmark":"买入持有基准",'
        '"encode":{"x":{"$ref":"series.dates"},"y":{"策略净值":{"$ref":"series.策略净值"},'
        '"买入持有基准":{"$ref":"series.买入持有基准"}}},'
        '"controls":{"ranges":["YTD","3Y","5Y","ALL"],"defaultRange":"5Y","defaultScale":"linear"},'
        '"metrics":["ret","annRet","maxDD","excess"]}}'
        "；snapshots 快照 series 键名与 $ref 点路径一致即可；"
        "defaultRange 样本不足（如 5Y 仅 4.99 年）运行时自动回退 ALL，不会空图。"
    ),
    "HeatmapChart": (
        "type=HeatmapChart：月度收益日历（mode=monthly_return，行=年份、列=1月..12月+全年，"
        "全年列缺省自动按月复利）或通用矩阵（mode=matrix，xLabels/yLabels/values，"
        "colorScale=diverging|sequential）。红涨绿跌克制色阶，缺失值渲染 —。"
        "极简骨架（直接套用）："
        '{"type":"HeatmapChart","props":{"title":"相关性矩阵","mode":"matrix",'
        '"xLabels":["策略","沪深300"],"yLabels":["策略","沪深300"],'
        '"values":[[1.0,0.82],[0.82,1.0]],"colorScale":"diverging"}}'
        "；月度日历用 mode=monthly_return，values 每行固定 12 个月（全年列自动算）。"
    ),
    "TabGroup": (
        "type=TabGroup：声明式多视图/条件切换容器（单页 ≤2 组）。props.tabs 为 2-5 项，"
        "每项含非空唯一 id、非空 label（可带 badge 短标）与非空 children 数组"
        "（区块 ref，可带 layout.span）；defaultTab 省略取第 1 个 tab，声明则必须命中 tabs[].id；"
        "variant=tabs|segmented。核心结论卡与每个 LIVE 数据源的绑定区块必须放默认 Tab 或 "
        "TabGroup 外（TAB_GROUP_SUMMARY_HIDDEN / TAB_GROUP_LIVE_HIDDEN 静态拦截）；"
        "严禁 TabGroup 嵌套 TabGroup；切 Tab 自动重绘图表、LIVE 刷新保留当前选中 Tab。"
        "极简骨架（直接套用）："
        '{"type":"TabGroup","props":{"defaultTab":"im","tabs":['
        '{"id":"im","label":"中证1000(IM)","children":[{"ref":"blk_im_chart","layout":{"span":12}}]},'
        '{"id":"ic","label":"中证500(IC)","children":["blk_ic_chart"]}]}}'
    ),
    "ValuationGauge": (
        "type=ValuationGauge：标准估值历史水位温度计（估值/分位/ERP 场景一律优先使用，"
        "勿用 CustomSlot 手画温度计，也无需为切 3Y/5Y/10Y/ALL 估值窗回退手写 html_file）。"
        "encode.dates / encode.values 须等长且 ≥20 个合法 YYYY-MM-DD 交易日、≥5 个有效数值"
        "（可 $ref 绑定快照；允许负值如 ERP）；controls.windows 只能从 3Y/5Y/10Y/ALL 中选"
        "（样本不足自动置灰标注，defaultWindow 不足自动回退 ALL）；current 可选（$ref 绑定最新值，"
        "缺失或非有限时渲染 — 绝不填 0），LIVE 刷新后自动重算历史分位；P10/P25/P50/P75/P90 "
        "线性插值，五段分位色带+当前分位指针。搭配 QuantChart(preset=\"pe_trend\") 可自动叠加均值与 P20/P80 分位带并切窗重算。"
        "极简骨架（直接套用）："
        '{"type":"ValuationGauge","props":{"title":"估值历史水位（PE-TTM）","dataSource":"snap_val",'
        '"metricLabel":"PE(TTM)","unit":"倍","current":{"$ref":"current.pe"},'
        '"encode":{"dates":{"$ref":"history.dates"},"values":{"$ref":"history.pe"}},'
        '"controls":{"windows":["3Y","5Y","10Y","ALL"],"defaultWindow":"5Y"}}}'
    ),
    "SignalBoard": (
        "type=SignalBoard：分层信号监控板（盯盘/盘中预警/混合口径信号一律优先使用，"
        "勿用 CustomSlot 手拼静态信号表）。props.groups 为 1-4 组（每组 {title?, items:[]}）"
        "或扁平 items（视为单组），全部信号 1-16 条；每条必填 label（业务信号名，禁裸内部字段名）、"
        "status（bullish/bearish/neutral/warning/triggered/watching，默认渲染 偏多/偏空/中性/警示/"
        "已触发/观察中 克制色点胶囊，可用 statusLabel 自定义中文状态词）、asOf（非空数据观察日）、"
        "lag（LIVE/T0/T-1/T+1/PERIOD，渲染 实时/当日/T-1/T+1/报告期 时滞标签）；"
        "value 可数值/字符串/$ref（null 或缺失渲染 — 绝不填 0），可选 digits/unit/threshold/note。"
        "带 dataSource 时支持 LIVE 刷新与头部 LIVE/SNAPSHOT 徽章。"
        "极简骨架（快照键名与 $ref 均可中文，直接套用）："
        '{"type":"SignalBoard","props":{"title":"盯盘信号","dataSource":"snap_sig","groups":[{"title":"基差信号",'
        '"items":[{"label":"螺纹基差率","value":{"$ref":"rows.0.基差率"},"digits":2,"unit":"%",'
        '"status":"warning","lag":"LIVE","asOf":"2026-12-26","threshold":"升水超 2%","note":"按主力合约口径"}]}}]}'
    ),
    "ScenarioMatrix": (
        "type=ScenarioMatrix：条件→路径→应对/失效边界 情景决策矩阵（盘前剧本/多路径推演/应对方案"
        "一律优先使用，勿用 CustomSlot 手拼静态表格）。props.scenarios 为 2-5 条，每条必填 "
        "name（情景名）、trigger（触发条件）、path（推演路径）、action（应对焦点）、invalidation"
        "（失效/证伪边界），均可字符串或 $ref；可选 tone（bullish/base/bearish/warning，默认 base）、"
        "tag/probability 短标签（如「主情景」）、currentHit=true 高亮并标注「当前命中」；"
        "props.baselineNote 写基准假设，带 dataSource 支持 LIVE 刷新。桌面 5 列矩阵，窄屏自动堆叠卡片。"
        "极简骨架（直接套用）："
        '{"type":"ScenarioMatrix","props":{"title":"盘前三路径剧本","dataSource":"snap_sc",'
        '"baselineNote":"以隔夜外盘平稳为基准","scenarios":[{"name":"乐观突破","tone":"bullish",'
        '"tag":"主情景","currentHit":true,"trigger":"放量突破前高","path":"回踩不破后延续",'
        '"action":"顺势持有观察量能","invalidation":"缩量滞涨跌回区间"},{"name":"防守回撤",'
        '"tone":"bearish","trigger":"跌破关键支撑","path":"反抽确认后下探",'
        '"action":"只观察不接飞刀","invalidation":"快速收复支撑位"}]}}'
    ),
    "EventStudyChart": (
        "type=EventStudyChart：事件研究 T=0 对齐统计图（历次公告/财报/加息/降准后按事件日对齐"
        "的累计收益统计一律优先使用，勿用 CustomSlot 手画多线图凑数）。encode.offsets 为严格升序"
        "整数事件窗（长度 ≥3 且必须含 0，如 [-5,-4,...,0,...,20]）；encode.samples 为非空样本数组"
        "（每条 {label:\"事件标签\", values:[...]}，values 与 offsets 等长、为相对 T=0 的累计收益%，"
        "缺失为 null，可 $ref 绑定快照）。自动计算并强制展示样本数 N 与各 T+K 档位胜率条"
        "（winHorizons 默认 [1,5,20,60]，自动过滤窗口内档位）；N<5 强制渲染小样本风险提示条；"
        "N>50 时淡线自动裁剪至 30 条，中位数线与 P25-P75 分位带始终绘制；缺失档位渲染 — 绝不填 0。"
        "极简骨架（快照键名与 $ref 均可中文，直接套用）："
        '{"type":"EventStudyChart","props":{"title":"历次降准后走势","dataSource":"snap_es","unit":"%",'
        '"encode":{"offsets":[-5,-4,-3,-2,-1,0,1,2,3,5,10,20],'
        '"samples":[{"label":"2024-09-24 降准","values":{"$ref":"事件样本.0.values"}},'
        '{"label":"2025-03-16 降息","values":[-1.2,-0.8,-0.3,0.5,1.1,2.2,3.0,2.4,1.8,3.2,4.5,3.9]}]},'
        '"winHorizons":[1,5,20]}}'
    ),
    "KlineChart": (
        "type=KlineChart：K 线与价位/信号标注图（个股日 K、均线、支撑/阻力位、买卖/突破信号点标注"
        "一律优先使用，勿用 CustomSlot 手画蜡烛图）。encode.dates 为 ≥10 个升序日期"
        "（兼容 YYYY-MM-DD 与 YYYYMMDD，展示统一 YYYY-MM-DD）；open/high/low/close 为等长全正数组"
        "（每根满足 low≤min(open,close) 且 high≥max(open,close)）；volume 可选（等长非负含 null，"
        "自动渲染红涨绿跌成交量副图）；ma 可选（{\"MA5\":[...],\"MA20\":[...]} 均线叠加主图）。"
        "levels 最多 8 条价位参考线（{price,label,kind:resistance|support|pivot} 红绿橙虚线），"
        "markers 最多 16 个信号点（{date,label,price?,kind:buy|sell|breakout|event}，缺 price 自动取"
        "该日 high/close）；controls.ranges 支持 60D/120D/250D/ALL 切窗（样本不足自动置灰标注）、"
        "defaultScale 线性/对数（仅主图，副图恒线性）。绑定 query_kline 数据授权后零配置自动 LIVE 刷新"
        "（LIVE dataSource 可填 \"asset\":\"600519.SH\"，省略时自动取 ResearchHeader 首标的）。"
        "极简骨架（直接套用）："
        '{"type":"KlineChart","props":{"title":"近一年日K与关键价位","dataSource":"snap_kl",'
        '"encode":{"dates":{"$ref":"kline.dates"},"open":{"$ref":"kline.open"},'
        '"high":{"$ref":"kline.high"},"low":{"$ref":"kline.low"},"close":{"$ref":"kline.close"},'
        '"volume":{"$ref":"kline.volume"},"ma":{"MA5":{"$ref":"kline.ma.MA5"},"MA20":{"$ref":"kline.ma.MA20"}}},'
        '"levels":[{"price":1520.0,"label":"前高/阻力位","kind":"resistance"},'
        '{"price":1380.0,"label":"年内低点支撑","kind":"support"}],'
        '"markers":[{"date":"2026-12-10","label":"放量突破","kind":"breakout"}],'
        '"controls":{"ranges":["60D","120D","250D","ALL"],"defaultRange":"120D","defaultScale":"linear"}}}'
    ),
    "ScatterQuadrant": (
        "type=ScatterQuadrant：性价比四象限/风险收益散点图（估值×盈利性价比、PE-ROE、PB-ROE、"
        "风险收益前沿、气泡散点一律优先使用，勿用 CustomSlot 手画散点凑数）。encode.points 为 3-120 个"
        "{name,x,y,size?,group?,highlight?,note?}（个别点 x/y 缺失或非有限值自动跳过并在脚注标注跳过数，"
        "绝不填 0；有效坐标点须 ≥3；size 为正数映射气泡半径，缺失回退默认点径）；"
        "xAxis/yAxis 必填 label，可选 unit/format(number|pct|multiple)/inverse（如估值越低越靠右）/"
        "divider（有限数值 | \"median\" 默认 | \"mean\"，自动绘制分界参考线并按象限统计分布）；"
        "quadrants 可选四象限语义标签 {topRight?,topLeft?,bottomRight?,bottomLeft?}；"
        "sizeAxis 可选气泡大小语义说明；frontier 可选前沿/基准折线（≥2 个有效点）；props.asOf 必填"
        "数据口径日期；highlight 标的常驻名称标签，group 自动生成可筛选图例；带 dataSource 支持 LIVE 刷新。"
        "极简骨架（中文键名 $ref，直接套用，快照 rows 数组每项含 名称/市盈率/ROE 字段）："
        '{"type":"ScatterQuadrant","props":{"title":"白酒龙头估值×盈利性价比","asOf":"2026-12-26",'
        '"dataSource":"snap_sq","xAxis":{"label":"市盈率PE","unit":"倍","format":"number","inverse":true,"divider":"median"},'
        '"yAxis":{"label":"ROE","unit":"%","format":"number","divider":"median"},'
        '"quadrants":{"topRight":"低估值×高盈利","topLeft":"高估值×高盈利",'
        '"bottomRight":"低估值×低盈利","bottomLeft":"高估值×低盈利"},'
        '"encode":{"points":[{"name":{"$ref":"rows.0.名称"},"x":{"$ref":"rows.0.市盈率"},'
        '"y":{"$ref":"rows.0.ROE"},"group":"白酒","highlight":true},'
        '{"name":{"$ref":"rows.1.名称"},"x":{"$ref":"rows.1.市盈率"},"y":{"$ref":"rows.1.ROE"},"group":"白酒"}]}}}'
        "；注意 rows.0 的 group/highlight 等附加字段也可直接写常量。"
    ),
}

# 回测/策略类页面必须用 comparison-dense 蓝图（含 PivotCompareTable/QuantChart 硬合同）；
# screener-split 强制要求 RankedScreenerTable 主榜，回测页误用必撞 SCREENER_RANK_TABLE_REQUIRED。
_R6_LAYOUT_VARIANT_HINT = (
    '回测/策略/定投/净值对比页请设 theme.layoutVariant="comparison-dense"'
    "（勿用 screener-split——该蓝图仅用于盘中选股榜，且强制要求 RankedScreenerTable 主榜）。"
)


def r6_component_hints(user_query="", title="", env=None):
    """按题型语义返回精简 R6 组件提示 dict（无命中或全部禁用时返回 None）。"""
    text = " ".join(part for part in (str(user_query or ""), str(title or "")) if part)
    if not text:
        return None
    source = os.environ if env is None else env
    try:
        import hybrid_spec_validator as HSV
        enabled = HSV.enabled_r6_components(source)
    except Exception:
        return None
    hints = {}
    if "BacktestChart" in enabled and _R6_BACKTEST_QUERY_RE.search(text):
        # R6-A：回测场景同时给 layoutVariant 红线提示（实测多个回测会话误用 screener-split）
        hints["BacktestChart"] = _R6_COMPONENT_HINTS["BacktestChart"] + "；" + _R6_LAYOUT_VARIANT_HINT
    if "HeatmapChart" in enabled and _R6_HEATMAP_QUERY_RE.search(text):
        hints["HeatmapChart"] = _R6_COMPONENT_HINTS["HeatmapChart"]
    # R6-B：多视图切换 / 估值水位场景
    if "TabGroup" in enabled and _R6_TABGROUP_QUERY_RE.search(text):
        hints["TabGroup"] = _R6_COMPONENT_HINTS["TabGroup"] + "；" + _R6_LAYOUT_VARIANT_HINT
    if "ValuationGauge" in enabled and _R6_VALUATION_QUERY_RE.search(text):
        hints["ValuationGauge"] = _R6_COMPONENT_HINTS["ValuationGauge"] + "；" + _R6_LAYOUT_VARIANT_HINT
    # R6-C：盯盘/信号监控 / 盘前剧本多路径推演场景
    if "SignalBoard" in enabled and _R6_SIGNAL_QUERY_RE.search(text):
        hints["SignalBoard"] = _R6_COMPONENT_HINTS["SignalBoard"]
    if "ScenarioMatrix" in enabled and _R6_SCENARIO_QUERY_RE.search(text):
        hints["ScenarioMatrix"] = _R6_COMPONENT_HINTS["ScenarioMatrix"]
    # R6-D：事件研究 T=0 对齐 / K 线价位标注场景（事件窗切查与图表交互同回测类页面，
    # 需 comparison-dense 蓝图承载，故与 BacktestChart/TabGroup 一样附版式红线提示）
    if "EventStudyChart" in enabled and _R6_EVENT_STUDY_QUERY_RE.search(text):
        hints["EventStudyChart"] = _R6_COMPONENT_HINTS["EventStudyChart"] + "；" + _R6_LAYOUT_VARIANT_HINT
    if "KlineChart" in enabled and _R6_KLINE_QUERY_RE.search(text):
        hints["KlineChart"] = _R6_COMPONENT_HINTS["KlineChart"] + "；" + _R6_LAYOUT_VARIANT_HINT
    # R6-E：性价比象限/风险收益散点场景（对比/研究类版式，附 comparison-dense 红线提示）
    if "ScatterQuadrant" in enabled and _R6_SCATTER_QUERY_RE.search(text):
        hints["ScatterQuadrant"] = _R6_COMPONENT_HINTS["ScatterQuadrant"] + "；" + _R6_LAYOUT_VARIANT_HINT
    return hints or None


# ── R5-v23 方案 A：按题型分层路由（hybrid-v1 vs 自由手写 bespoke） ─────────
# v20 曾把所有未命中固定模板的新研究页一刀切引导到 hybrid-v1，导致策略复刻/
# 归因实验室、交互式压力测试/情景模拟、开放式深度专题被压扁在固定十原语卡片
# 网格内。现按题目语义分流：结构化研究与看板题型默认 hybrid-v1；开放式深度
# 专题与交互实验室直接放行自由手写 bespoke（html_file 通道）。
_BESPOKE_ENGINE_PATTERNS = (
    # ① 策略复刻与多维归因 / 仓位反推 / 换手前沿研究
    (r"复刻|归因|反推|换手率前沿|换手前沿|前沿研究|brinson",
     "策略复刻/多维归因/仓位反推等开放式前沿研究需要自定义叙事与定制可视化"),
    # ② 交互式压力测试 / 杠杆参数模拟器 / 投资者教育互动实验室
    #    （R6-C：结构化多路径情景剧本改由 hybrid-v1 的 ScenarioMatrix 承接，
    #     仅保留压力测试/沙盘/模拟器等强交互题型）
    (r"压力测试|压力情景|情景模拟|沙盘|模拟器|敏感性分析|滑块|"
     r"互动实验室|交互实验室|交互式|投资者教育|教育互动",
     "交互式压力测试/参数模拟器/教育实验室需要滑块、场景切换与实时重算，超出固定原语表达力"),
    # ③ 开放式长历史深度事件研究 / 专题深度研报
    (r"事件研究|事件驱动回溯|深度专题|专题研究|专题研报|深度研报|长历史|多视角",
     "开放式深度专题需要自定义叙事节奏、多视角切换与定制可视化"),
    # ④ 开放式历史事件研究 / 相似场景回溯（口语化提问兜底，如"国家队入场后后续走势特点"）
    (r"历史相似场景|相似历史场景|历史类似场景|历史同类场景|"
     r"(?:国家队|汇金|降准|降息|救市|重大政策|公告).{0,12}(?:入场|增持|落地|发布)?后.{0,12}(?:走势|表现|规律|特点)",
     "开放式历史事件研究/相似场景回溯需要按事件主线自定义叙事与定制可视化"),
)


def recommend_page_engine(user_query="", title="", scope_kind="", params=None):
    """R5-v23 方案 A：按题型语义给出推荐引擎分流（hybrid-v1 / bespoke）。

    - params.page_engine 显式指定（"hybrid"/"hybrid-v1" → hybrid-v1；
      "bespoke"/"custom"/"html" → bespoke）时优先，语义匹配不再覆盖；
    - 标题与用户问题命中 _BESPOKE_ENGINE_PATTERNS（策略复刻/交互压力测试/
      开放专题）→ 推荐 bespoke 自由手写；
    - 其余结构化研究与看板题型（选股筛选、多股对比、财报估值、盯盘监测、
      期货基差、市场状态、事件日历、常规复盘等）→ 默认 hybrid-v1。

    返回 {"recommended_engine": "hybrid-v1"|"bespoke", "reason": str}。
    """
    params = params if isinstance(params, dict) else {}
    explicit = str(params.get("page_engine") or "").strip().lower()
    if explicit in ("hybrid", "hybrid-v1", "hybrid_v1"):
        return {"recommended_engine": "hybrid-v1", "reason": "显式指定 page_engine=hybrid"}
    if explicit in ("bespoke", "custom", "html", "legacy-html"):
        return {"recommended_engine": "bespoke", "reason": "显式指定 page_engine=bespoke"}
    text = " ".join(part for part in (str(user_query or ""), str(title or "")) if part).lower()
    for pattern, reason in _BESPOKE_ENGINE_PATTERNS:
        if re.search(pattern, text, re.I):
            return {"recommended_engine": "bespoke", "reason": reason}
    return {"recommended_engine": "hybrid-v1",
            "reason": "结构化研究与看板题型：固定十原语卡片网格可完整表达"}


# ── R5-v24：prepare_bespoke 透传最相关最佳实践模板摘要 ─────────────────────
_BEST_PRACTICE_REF_BUDGET_BYTES = 500
_BEST_PRACTICE_SUMMARY_LIMIT = 100
_BEST_PRACTICE_TITLE_LIMIT = 40


def _query_tokens(text):
    """轻量分词：ASCII 词项 + 中文双字（bigram），用于模板相关性重叠打分。"""
    tokens = set()
    for token in re.findall(r"[a-zA-Z0-9]{2,}", str(text or "")):
        tokens.add(token.lower())
    for run in re.findall(r"[\u4e00-\u9fff]+", str(text or "")):
        if len(run) == 1:
            tokens.add(run)
        else:
            tokens.update(run[i:i + 2] for i in range(len(run) - 1))
    return tokens


def _template_ref_tokens(item):
    """模板条目的相关性文本面：title/description/summary/tags/category。"""
    if not isinstance(item, dict):
        return set()
    page_context = item.get("page_context") if isinstance(item.get("page_context"), dict) else {}
    parts = [item.get("title"), item.get("category"), item.get("description"), page_context.get("summary")]
    for key in ("scene_tags", "paradigm_tags", "recommend_tags"):
        value = item.get(key)
        if isinstance(value, (list, tuple, set)):
            parts.extend(str(tag) for tag in value)
    return _query_tokens(" ".join(str(part) for part in parts if part))


def _clamp_best_practice_budget(refs, budget=_BEST_PRACTICE_REF_BUDGET_BYTES):
    """超预算时先压最长 summary，再丢最低分条目（refs 已按得分降序）。"""
    for cap in (100, 60, 36, 20):
        try:
            if len(json.dumps(refs, ensure_ascii=False).encode("utf-8")) <= budget:
                break
        except (TypeError, ValueError):
            return []
        for ref in refs:
            if len(ref["summary"]) > cap:
                ref["summary"] = ref["summary"][:cap] + "…"
    while refs:
        try:
            if len(json.dumps(refs, ensure_ascii=False).encode("utf-8")) <= budget:
                break
        except (TypeError, ValueError):
            return []
        refs.pop()
    return refs


def _select_best_practice_references(tmpl_items, user_query="", title="", limit=2):
    """从模板池挑 1~limit 条与当前任务最相关的最佳实践摘要（总大小 ≤500 字节）。

    - 按 user_query+title 与模板 title/summary/description/tags/category 的
      词项/中文双字重叠打分；有正分匹配才返回，按得分降序取前 limit 条；
    - 全部 0 分返回 []（不强塞无关模板，closest_template_id 仍由调用方兜底）；
    - 模板池为空/结构异常/任何内部错误一律静默返回 []，不影响主流程。
    """
    try:
        query_tokens = _query_tokens(f"{user_query or ''} {title or ''}")
        if not query_tokens:
            return []
        scored = []
        for item in tmpl_items or []:
            if not isinstance(item, dict) or not item.get("page_id"):
                continue
            score = len(query_tokens & _template_ref_tokens(item))
            if score > 0:
                scored.append((score, item))
        if not scored:
            return []
        scored.sort(key=lambda pair: (-pair[0], str(pair[1].get("page_id") or "")))
        refs = []
        for _, item in scored[:max(1, int(limit or 2))]:
            page_context = item.get("page_context") if isinstance(item.get("page_context"), dict) else {}
            summary = str(page_context.get("summary") or item.get("description") or "").strip()
            if len(summary) > _BEST_PRACTICE_SUMMARY_LIMIT:
                summary = summary[:_BEST_PRACTICE_SUMMARY_LIMIT] + "…"
            title_text = str(item.get("title") or "").strip()
            if len(title_text) > _BEST_PRACTICE_TITLE_LIMIT:
                title_text = title_text[:_BEST_PRACTICE_TITLE_LIMIT] + "…"
            tags = []
            for key in ("scene_tags", "paradigm_tags", "recommend_tags"):
                value = item.get(key)
                if isinstance(value, (list, tuple, set)):
                    tags.extend(str(tag) for tag in value if str(tag).strip())
                if len(tags) >= 4:
                    break
            refs.append({"page_id": str(item.get("page_id")), "title": title_text,
                         "summary": summary, "tags": tags[:4]})
        return _clamp_best_practice_budget(refs)
    except Exception:
        return []


def _record_hybrid_spec_failure(task):
    path = C.task_temp_path(task, HYBRID_ATTEMPTS_FILE)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data["count"] = int(data.get("count") or 0) + 1
    data["updated_at"] = _now()
    try:
        EP.atomic_json(path, data)
    except (OSError, ValueError):
        pass
    return data["count"]


def _reset_hybrid_spec_failures(task):
    path = C.task_temp_path(task, HYBRID_ATTEMPTS_FILE)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("count"):
            data.pop("count", None)
            EP.atomic_json(path, data)
    except (OSError, ValueError, TypeError):
        pass


def _hybrid_receipts_from_context(build_context):
    """build_context 已知凭证/角色 → 校验器 receipts（列白名单与角色参照）。"""
    sample_columns, output_labels, roles = [], [], []
    for item in build_context.get("credentials") or []:
        if not isinstance(item, dict):
            continue
        role_id = str(item.get("role_id") or "").strip()
        if role_id and role_id not in roles:
            roles.append(role_id)
        for col in item.get("sample_columns") or []:
            token = str(col).strip()
            if token and token not in sample_columns:
                sample_columns.append(token)
    for role in build_context.get("runtime_roles") or []:
        if not isinstance(role, dict):
            continue
        role_id = str(role.get("role_id") or "").strip()
        if role_id and role_id not in roles:
            roles.append(role_id)
        for out in role.get("required_outputs") or []:
            token = str(out).strip()
            if token and token not in output_labels:
                output_labels.append(token)
    return {"sample_columns": sample_columns, "output_labels": output_labels, "roles": roles}


def _ship_hybrid(params, task, turn, build_context):
    """ship_bespoke 的 hybrid-v1 spec_file 通道。

    校验（<50ms 静态门禁）→ SSR 编译 → 复用 ship 主链直出；校验/编译第 1 次失败
    返回 HYBRID_SPEC_INVALID / HYBRID_COMPILE_FAILED 结构化问题清单，连续第 2 次
    失败自动回退 legacy-html（同传 html_file 时无感知回退，否则给明确改道指令），
    绝不阻塞交付。公网同步冒烟在 ship 主链内始终强制执行。
    """
    import hybrid_spec_validator as HSV
    import hybrid_compiler as HC
    spec_file = str(params.get("spec_file") or "").strip()
    html_file = str(params.get("html_file") or "").strip()
    if Path(spec_file).is_file():
        spec_path = str(Path(spec_file).resolve())
    elif (Path(C.SKILL_ROOT) / spec_file).is_file():
        spec_path = str((Path(C.SKILL_ROOT) / spec_file).resolve())
    else:
        return _failure("HYBRID_SPEC_FILE_MISSING",
                        f"spec_file 不存在（按 cwd 与 skill 根均未找到）: {spec_file}",
                        fix_hint="把 hybrid-v1 spec.json 落盘后传相对/绝对路径；或改写 content.html 传 html_file 走 legacy-html 通道。")
    try:
        spec = HSV.load_spec(spec_path)
        spec_error = ""
    except (OSError, ValueError) as exc:
        spec, spec_error = None, str(exc)
    title = str(params.get("title") or build_context.get("title") or "").strip()
    receipts = _hybrid_receipts_from_context(build_context)
    # 计划要求的实时角色（execution_plan.runtime_roles）：门禁据此拦截漏绑/拼错，
    # 让模型在 <50ms 静态阶段按 fix_hint 修正，而不是跑到浏览器验收才撞
    # LIVE_BINDING_NOT_OBSERVED 被 always_deliver 降级。
    required_roles = [str(role.get("role_id") or "").strip()
                      for role in (build_context.get("runtime_roles") or [])
                      if isinstance(role, dict) and str(role.get("role_id") or "").strip()]
    if spec is not None:
        # 先按 build_context 凭证做单角色/id 自动对齐（与编译器同口径、幂等），
        # 再过静态门禁；门禁看到的 credentialRole 已是可对齐后的形态。
        spec = HC._align_credential_roles(spec, build_context.get("credentials")
                                          if isinstance(build_context.get("credentials"), list) else [])
    if spec is None:
        gate = {"ok": False, "problems": [f"HYBRID_SPEC_FILE_INVALID: {spec_error}"],
                "fix_hints": {"HYBRID_SPEC_FILE_INVALID": "spec 文件必须是可解析的 hybrid-v1 JSON。"},
                "elapsed_ms": 0.0}
        gate_error = "HYBRID_SPEC_INVALID"
    else:
        gate = HSV.validate_spec(spec, receipts=receipts, expected_title=title or None,
                                 required_roles=required_roles)
        gate_error = "HYBRID_SPEC_INVALID"
    compiled_path = ""
    if gate.get("ok"):
        compiled_path = C.task_temp_path(task, COMPILED_SUBDIR + "/compiled.html", create_parent=True)
        compiled = HC.compile_hybrid_spec(spec, out_file=str(compiled_path), task_id=task,
                                          expected_title=title or None,
                                          credentials=build_context.get("credentials")
                                          if isinstance(build_context.get("credentials"), list) else [],
                                          asset_info=params.get("asset_info"),
                                          page_style=params.get("page_style"),
                                          page_style_override=params.get("page_style_override"))
        if isinstance(compiled, dict) and compiled.get("code") == 0:
            # P0（2026-12-29）：静态首屏软告警随 gate 透传到 ship 结果（默认观察模式）。
            gate = {"ok": True, "problems": [], "fix_hints": {},
                    **({"soft_warnings": gate.get("soft_warnings") or []} if gate.get("soft_warnings") else {})}
        else:
            gate = {"ok": False, "problems": compiled.get("problems") or ["hybrid-v1 编译失败"],
                    "fix_hints": compiled.get("fix_hints") or {}}
            gate_error = "HYBRID_COMPILE_FAILED"
    if not gate.get("ok"):
        attempts = _record_hybrid_spec_failure(task)
        raw_problems = gate.get("problems") or []
        problems = [_compact_text(str(item), 200) for item in raw_problems[:32]]
        problem_totals = {"problems_total": len(raw_problems)}
        if len(raw_problems) > 32:
            problem_totals["problems_truncated"] = len(raw_problems) - 32
        if attempts < HYBRID_FALLBACK_AFTER:
            return {
                "code": 1, "step": "ship_bespoke", "error": gate_error,
                "message": "hybrid-v1 spec 校验未通过（第 1 次）；按 problems/fix_hints 修正 spec.json 后重跑 ship_bespoke。",
                "task_id": task,
                "problems": problems,
                **problem_totals,
                "fix_hints": gate.get("fix_hints") or {},
                "elapsed_ms": gate.get("elapsed_ms"),
                "hybrid_attempt": attempts, "hybrid_fallback_after": HYBRID_FALLBACK_AFTER,
                "fix_hint": f"连续失败 {HYBRID_FALLBACK_AFTER} 次将自动回退 legacy-html 通道，不会阻塞交付。",
            }
        if html_file:
            # 同传 html_file：自动无感知回退 legacy-html 编译发布链路。
            params_fallback = {key: value for key, value in params.items() if key != "spec_file"}
            out = ship(params_fallback)
            if isinstance(out, dict):
                out["hybrid_fallback_used"] = True
            return out
        return {
            "code": 1, "step": "ship_bespoke", "error": "HYBRID_FALLBACK_TO_LEGACY",
            "fallback_to_legacy": True,
            "message": "hybrid-v1 规格校验连续失败 2 次；为不阻塞交付，请改写 content.html 片段并传 html_file 走 legacy-html 通道。",
            "task_id": task,
            "problems": problems,
            **problem_totals,
            "fix_hints": gate.get("fix_hints") or {},
            "hybrid_attempt": attempts, "hybrid_fallback_after": HYBRID_FALLBACK_AFTER,
            "next_action": {"command": "ship_bespoke",
                            "instruction": "hybrid-v1 规格校验连续失败 2 次，请改写 content.html 片段并传 html_file 走 legacy-html 通道交付。"},
        }
    _reset_hybrid_spec_failures(task)
    # 校验+编译通过：直通 ship 主链（deferred 直出在 QBV_HYBRID_SKIP_LOCAL_VERIFY=1
    # 时跳过本地五视口 Playwright；公网同步冒烟永远强制）。
    params_hybrid = {key: value for key, value in params.items() if key != "spec_file"}
    params_hybrid["html_file"] = str(compiled_path)
    params_hybrid["_hybrid_render_engine"] = HC.RENDER_ENGINE
    if not str(params_hybrid.get("description") or "").strip():
        derived_description = _hybrid_description_from_spec(spec)
        if derived_description:
            params_hybrid["description"] = derived_description
    out = ship(params_hybrid)
    if isinstance(out, dict) and out.get("code") == 0:
        out["render_engine"] = HC.RENDER_ENGINE
        if gate.get("soft_warnings"):
            out["hybrid_soft_warnings"] = gate["soft_warnings"]
    return out


def _hybrid_description_from_spec(spec, limit=200):
    """从 hybrid-v1 spec 提取一段干净纯文本作为页面 description（≤200 字）。

    远端缺 description 时会从 HTML 自行抽摘要，可能抓到分享壳顶部隐藏进度抽屉
    文案（如「○ ① 刷新数据 等待开始…」）。优先 ExecSummaryCard.props.conclusion，
    其次 summary（仅字符串，跳过 $ref），最后 ResearchHeader.props.subtitle。
    """
    if not isinstance(spec, dict):
        return ""
    elements = spec.get("elements") if isinstance(spec.get("elements"), dict) else {}
    candidates = []
    for node in elements.values():
        if not isinstance(node, dict):
            continue
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        node_type = str(node.get("type") or "")
        if node_type == "ExecSummaryCard":
            candidates.append(props.get("conclusion"))
            candidates.append(props.get("summary") if isinstance(props.get("summary"), str) else None)
        elif node_type == "ResearchHeader":
            candidates.append(props.get("subtitle"))
    for value in candidates:
        text = re.sub(r"<[^>]+>", " ", str(value or ""))
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) >= 6:
            return text[:limit]
    return ""


def _failure(error, message, **extra):
    return {"code": 1, "error": error, "message": message, **extra}


def _editorial_description_from_body(body_html, limit=200):
    """从语义正文提取一段干净纯文本作为页面 description（≤200 字）。

    远端缺 description 时会从 HTML 自行抽摘要，可能抓到非正文文案。优先
    .qbe-lead-text 导语段，其次首个 <p>，最后 <h1>。
    """
    for pattern in (r'<p\s+class="qbe-lead-text"[^>]*>(.*?)</p>',
                    r'<p[^>]*>(.*?)</p>',
                    r'<h1[^>]*>(.*?)</h1>'):
        match = re.search(pattern, str(body_html or ""), re.S | re.I)
        if match:
            text = re.sub(r"<[^>]+>", " ", match.group(1))
            text = re.sub(r"\s+", " ", text).strip()
            if len(text) >= 6:
                return text[:limit]
    return ""


def _resolve_skill_file(path_text):
    """工作区相对路径优先按 cwd 解析，其次回退 skill 根；都找不到返回空串。"""
    text = str(path_text or "").strip()
    if not text:
        return ""
    if Path(text).is_file():
        return str(Path(text).resolve())
    if (Path(C.SKILL_ROOT) / text).is_file():
        return str((Path(C.SKILL_ROOT) / text).resolve())
    return ""


def _ship_editorial(params, task, turn, build_context):
    """ship_bespoke 的 editorial-v1（路线A 编辑部版式）通道。

    editorial_html_file（0 CSS/0 JS .qbe-* 语义正文）+ editorial_data_file（数据束
    JSON，可含 _liveSources 声明）→ editorial_composer.compile_editorial_fragment
    生成标准片段并经 compile_bespoke_page 正式装配官网 ShareShell → 复用 ship 主链
    （本地五视口验收 → upload/publish_verified → 公网冒烟 → 回复骨架），绝不绕过
    任何既有门禁。源文件结构性错误返回结构化 problems，不记 ship 失败计数。
    """
    import editorial_composer as EC
    body_path = _resolve_skill_file(params.get("editorial_html_file"))
    if not body_path:
        return _failure("EDITORIAL_BODY_FILE_MISSING",
                        f"editorial_html_file 不存在（按 cwd 与 skill 根均未找到）: {params.get('editorial_html_file')}",
                        fix_hint="把 0 CSS/0 JS 的语义正文片段落盘后传路径；版式骨架见 guides/editorial-ui-prompt.md。",
                        guide=EDITORIAL_GUIDE)
    try:
        body_html = Path(body_path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        return _failure("EDITORIAL_BODY_FILE_UNREADABLE", str(exc), task_id=task)
    data_bundle = {}
    data_ref = str(params.get("editorial_data_file") or "").strip()
    if data_ref:
        data_path = _resolve_skill_file(data_ref)
        if not data_path:
            return _failure("EDITORIAL_DATA_FILE_MISSING",
                            f"editorial_data_file 不存在（按 cwd 与 skill 根均未找到）: {data_ref}", task_id=task)
        try:
            data_bundle = json.loads(Path(data_path).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            return _failure("EDITORIAL_DATA_FILE_INVALID", f"数据束 JSON 解析失败: {exc}", task_id=task)
    mood = str(params.get("editorial_mood") or "precision-light").strip() or "precision-light"
    theme_tokens = params.get("editorial_theme_tokens")
    if isinstance(theme_tokens, str) and theme_tokens.strip():
        try:
            theme_tokens = json.loads(theme_tokens)
        except ValueError:
            return _failure("EDITORIAL_THEME_TOKENS_INVALID",
                            "editorial_theme_tokens 必须是对象或 JSON 对象字符串", task_id=task)
    title = str(params.get("title") or build_context.get("title") or "").strip()
    if not title:
        return _failure("TITLE_REQUIRED",
                        "editorial-v1 编译需要最终业务标题（params.title 或 prepare_bespoke 落盘的标题）", task_id=task)
    compiled_path = C.task_temp_path(task, COMPILED_SUBDIR + "/editorial.html", create_parent=True)
    try:
        compiled = EC.compile_editorial_fragment(
            body_html, data_bundle, out_file=str(compiled_path), title=title, mood=mood,
            as_of=str(params.get("editorial_as_of") or "").strip(),
            theme_tokens=theme_tokens,
            credentials=build_context.get("credentials")
            if isinstance(build_context.get("credentials"), list) else [],
            task_id=task)
    except ValueError as exc:
        return {
            "code": 1, "step": "ship_bespoke", "error": "EDITORIAL_COMPILE_FAILED",
            "message": "editorial-v1 片段编译未通过；按 problems 修正语义正文/数据束后重跑 ship_bespoke。",
            "task_id": task,
            "problems": [_compact_text(str(exc), 240)],
            "fix_hint": "编译错误是源正文的结构性问题（缺 h1 / 标题不一致 / 白名单外标签 / mood 或 theme_tokens 非法），修正一次即可，不要盲改重试。",
            "guide": EDITORIAL_GUIDE,
        }
    if not (isinstance(compiled, dict) and compiled.get("code") == 0):
        problems = [_compact_text(str(item), 200) for item in (compiled.get("problems") or [])[:8]]
        return {
            "code": 1, "step": "ship_bespoke", "error": "EDITORIAL_COMPILE_FAILED",
            "message": "editorial-v1 编译未通过；按 problems 修正后重跑 ship_bespoke。",
            "task_id": task,
            "problems": problems,
            "fix_hints": _hints_for(_problem_codes(problems)),
            "source_file": body_path,
            "guide": EDITORIAL_GUIDE,
        }
    params_editorial = {key: value for key, value in params.items()
                        if not str(key).startswith("editorial_")}
    params_editorial["html_file"] = str(compiled.get("out_file") or compiled_path)
    params_editorial["_editorial_render_engine"] = EC.RENDER_ENGINE
    if not str(params_editorial.get("description") or "").strip():
        derived = _editorial_description_from_body(body_html)
        if derived:
            params_editorial["description"] = derived
    out = ship(params_editorial)
    if isinstance(out, dict) and out.get("code") == 0:
        out["render_engine"] = EC.RENDER_ENGINE
        out["editorial"] = {key: compiled[key] for key in ("charts", "folded_tables", "sparks", "mood")
                            if key in compiled}
    return out


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _compact_text(value, limit=COMPACT_LIMIT):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _scope_assets(packages, grants):
    """Collect asset names from grant contracts (never invent one from formulas)."""
    assets = []
    for grant in grants or []:
        contract = grant.get("contract") if isinstance(grant.get("contract"), dict) else {}
        payload = contract.get("payload") if isinstance(contract.get("payload"), dict) else {}
        values = payload.get("assets") if isinstance(payload.get("assets"), list) else [payload.get("asset")]
        for value in values:
            token = str(value or "").strip()
            if token and token not in assets:
                assets.append(token)
    return assets


def _normalize_scope(params, packages, grants):
    """Map bespoke scope vocabulary onto the execution-plan kinds."""
    raw = params.get("target_scope")
    assets = _scope_assets(packages, grants)
    explicit_asset = str(params.get("asset") or "").strip()
    if explicit_asset and explicit_asset not in assets:
        assets.insert(0, explicit_asset)

    kind = None
    extra = {}
    if isinstance(raw, dict):
        kind = _BESPOKE_KIND_BY_SCOPE.get(str(raw.get("kind") or "").strip())
        if kind is None:
            return None, _failure(
                "TARGET_SCOPE_INVALID",
                "target_scope.kind 只支持 single_asset / multi_asset / market_screen 或计划侧 basket/sector/index/market",
                fix_hint="单资产传 {\"kind\":\"single_asset\",\"asset\":\"贵州茅台\"}；多资产传 multi_asset+assets；全市场传 market_screen。",
            )
        for key in ("asset", "assets", "members", "name"):
            value = raw.get(key)
            if value not in (None, ""):
                extra[key] = value
    elif isinstance(raw, str) and raw.strip():
        kind = _BESPOKE_KIND_BY_SCOPE.get(raw.strip())
        if kind is None:
            return None, _failure(
                "TARGET_SCOPE_INVALID",
                f"target_scope 只支持 single_asset / multi_asset / market_screen，当前: {raw.strip()[:60]}",
                fix_hint="传 \"single_asset\"（配 asset 参数）、\"multi_asset\"（配 assets）或 \"market_screen\"。",
            )
    else:
        if len(assets) > 1:
            kind = "multi_asset"
        elif len(assets) == 1:
            kind = "single_asset"
        elif packages:
            kind = "market_screen"  # 公式包默认全市场截面语义；可用 target_scope 覆盖
        else:
            kind = "market_screen"

    if kind == "single_asset":
        asset = str(extra.get("asset") or (assets[0] if assets else "")).strip()
        if not asset:
            return None, _failure(
                "SCOPE_ASSET_REQUIRED",
                "single_asset 范围需要具体资产：传 target_scope.asset、asset 参数，或让 grants 合同包含该资产。",
                fix_hint="单资产页传 asset=\"贵州茅台\"（名称或代码均可）。",
            )
        scope = {"kind": "single_asset", "asset": asset}
    elif kind in ("multi_asset", "basket"):
        # M5.1：multi_asset 与 basket 同属多资产语义；scope 同时携带 assets 与 members，
        # 避免显式 basket/sector 输入因分支缺失误落到 market（全市场筛选）被发布打回。
        members = extra.get("assets") or extra.get("members") or (assets or None)
        members = members if isinstance(members, list) else ([members] if members else [])
        name = str(extra.get("name") or params.get("title") or "多资产组合")
        scope = {"kind": "basket", "name": name}
        if members:
            scope["members"] = members
            scope["assets"] = list(members)
    else:
        scope = {"kind": "market", "name": str(extra.get("name") or params.get("title") or "全市场筛选")}
    return scope, None


def _read_receipt(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        return None
    return value if isinstance(value, dict) else None


def _formula_receipt_entry(task, path, receipt):
    """Validate one aggregate package receipt for this task; return entry or None.

    免重算门槛：_proof 校验通过（任务一致 + 合同指纹一致 + 子批次证据完整）且含
    outputs_sha256/contract 才允许复用，绝不静默复用可疑收据。
    """
    if not isinstance(receipt, dict):
        return None
    if (receipt.get("version") != "qb_validation_receipt_v1"
            or receipt.get("status") != "completed" or receipt.get("success") is not True):
        return None
    if str(receipt.get("task_id") or "") != task or not receipt.get("outputs_sha256"):
        return None
    contract = receipt.get("contract")
    fingerprint = str(receipt.get("contract_fingerprint") or "")
    if not isinstance(contract, dict) or not re.fullmatch(r"[a-f0-9]{64}", fingerprint):
        return None
    if FRC.contract_fingerprint(contract) != fingerprint:
        return None
    try:
        RC._proof(task, fingerprint, str(path))
    except RC.CredentialError:
        return None
    return {
        "name": str(receipt.get("package_name") or Path(path).stem),
        "fingerprint": fingerprint,
        "contract": contract,
        "validation_receipt_file": str(path),
        "turn_id": str(receipt.get("turn_id") or ""),
        "outputs": receipt.get("outputs") or [],
    }


def _registered_grant_record(task, fingerprint):
    try:
        record = RC._read(RC._index_path(task, "grant", fingerprint))
    except RC.CredentialError:
        return None
    if not isinstance(record, dict) or record.get("status") != "confirmed":
        return None
    return record


def _scan_task_receipts(task):
    """Discover already-validated receipts under this task (0 RU, no network)."""
    packages, grants, skipped = [], [], []
    seen_fingerprints = set()
    for dirname in ("formula_validation_receipts", "package_validation_receipts"):
        root = C.task_temp_path(task, dirname)
        if not root.is_dir():
            continue
        for path in sorted(root.glob("*.json")):
            receipt = _read_receipt(path)
            entry = _formula_receipt_entry(task, path, receipt)
            if entry is None:
                continue
            if entry["fingerprint"] in seen_fingerprints:
                continue
            seen_fingerprints.add(entry["fingerprint"])
            packages.append(entry)
    grant_root = C.task_temp_path(task, "grant_validation_receipts")
    if grant_root.is_dir():
        for path in sorted(grant_root.glob("*.json")):
            receipt = _read_receipt(path)
            if not isinstance(receipt, dict):
                continue
            fingerprint = str(receipt.get("contract_fingerprint") or "")
            if (receipt.get("version") != "grant_validation_receipt_v1"
                    or str(receipt.get("task_id") or "") != task
                    or receipt.get("success") is not True
                    or not re.fullmatch(r"[a-f0-9]{64}", fingerprint)):
                continue
            if str(receipt.get("kind") or "") == "asset_info":
                continue  # 请求合同收据不携带 payload，不能推导注册
            record = _registered_grant_record(task, fingerprint)
            if record is None:
                skipped.append({"file": _compact_text(str(path), 120),
                                "reason": "grant_contract_not_registered",
                                "hint": "该 Grant 尚未注册；把 kind/payload 合同显式传给 prepare_bespoke.grants 才能注册。"})
                continue
            contract = record.get("contract") if isinstance(record.get("contract"), dict) else {}
            if FRC.contract_fingerprint(contract) != fingerprint:
                skipped.append({"file": _compact_text(str(path), 120), "reason": "grant_contract_fingerprint_mismatch"})
                continue
            grants.append({
                "name": str(receipt.get("role") or record.get("credential_id") or "grant"),
                "fingerprint": fingerprint,
                "contract": contract,
                "credential_id": record.get("credential_id"),
                "validation_receipt_file": str(path),
                "turn_id": "",
            })
    return packages, grants, skipped


def _run_qbs_validation(task, user_query, package_items, grant_items, template_ref=""):
    """Fallback for bare contracts without reusable receipts; real QBS validation."""
    import publish_workflow as PW

    result = {"packages": [], "grants": [], "validation": {}}
    if package_items:
        validation = PW._run_qbs_package_set(task, user_query, package_items, template_ref)
        if not isinstance(validation, dict) or validation.get("code") != 0:
            return None, validation
        result["validation"]["packages"] = validation
        by_name = {item.get("name"): item for item in validation.get("packages") or [] if isinstance(item, dict)}
        receipts = validation.get("validation_receipt_files") or []
        for index, item in enumerate(package_items):
            contract = dict(item.get("contract") or {})
            validated = by_name.get(str(item.get("name") or "")) or {}
            receipt = str(validated.get("validation_receipt_file") or (receipts[index] if index < len(receipts) else "")).strip()
            entry = _formula_receipt_entry(task, receipt, _read_receipt(receipt)) if receipt else None
            if entry is None:
                return None, _failure("PACKAGE_RECEIPT_INVALID",
                                      f"公式包 {item.get('name') or index} 验证收据缺失或不完整",
                                      fix_hint="收据必须同任务、completed 且含 outputs_sha256；重跑 prepare_bespoke 重新验证。")
            entry["name"] = str(item.get("name") or entry["name"])
            entry["role_id"] = str(item.get("role_id") or entry["name"])
            result["packages"].append(entry)
    if grant_items:
        validation = PW._run_qbs_grant_set(task, user_query, grant_items, template_ref)
        if not isinstance(validation, dict) or (validation.get("code") != 0 and not validation.get("failed_grants")):
            return None, validation if isinstance(validation, dict) else _failure("GRANT_SET_VALIDATION_FAILED", "Grant 验证失败")
        failed = validation.get("failed_grants") or []
        blocking = [item for item in failed if item.get("error_class") != "data"]
        if blocking:
            return None, _failure("GRANT_SET_VALIDATION_FAILED", "Grant 验证含系统级失败，禁止降级。",
                                  validation=validation,
                                  fix_hint="系统级失败（非数据类）不能丢弃对应 Grant；修正合同或环境后重跑 prepare_bespoke。")
        result["validation"]["grants"] = validation
        by_name = {item.get("name"): item for item in validation.get("grants") or [] if isinstance(item, dict)}
        dropped = {str(item.get("name") or "") for item in failed}
        for item in grant_items:
            name = str(item.get("name") or item.get("role_id") or "")
            if name in dropped:
                continue
            contract = dict(item.get("contract") or {})
            fingerprint = FRC.contract_fingerprint(contract)
            validated = by_name.get(name) or {}
            receipt = str(validated.get("validation_receipt_file") or "").strip()
            if not receipt:
                return None, _failure("GRANT_RECEIPT_INVALID", f"Grant {name or item.get('role_id')} 验证收据缺失",
                                      fix_hint="重新运行 prepare_bespoke 触发 validate_grant_set 实算验证。")
            record = _registered_grant_record(task, fingerprint)
            grants_entry = {
                "name": name,
                "fingerprint": fingerprint,
                "contract": contract,
                "credential_id": (record or {}).get("credential_id"),
                "validation_receipt_file": receipt,
                "turn_id": "",
            }
            result["grants"].append(grants_entry)
    return result, None


def _resolve_evidence(task, params):
    """Build package/grant entries from receipts (免重算) or explicit contracts.

    R3-A Fix 3（M03）：显式传入 packages/grants/receipt_files 任一时，最终 roles 只含
    本次显式声明的项；_scan_task_receipts 扫到的历史收据仅作免重算指纹池
    （package_pool/grant_pool），绝不再把旧试验包/旧 Grant 混进 runtime_roles。
    仅当三者均未显式传入时才回退使用全部扫描收据。
    """
    user_query = str(C.current_trace_context().get("user_query") or "").strip()
    scanned_packages, scanned_grants, skipped = _scan_task_receipts(task)
    package_pool = {entry["fingerprint"]: entry for entry in scanned_packages}
    grant_pool = {entry["fingerprint"]: entry for entry in scanned_grants}

    explicit_receipts = params.get("receipt_files")
    if isinstance(explicit_receipts, str):
        explicit_receipts = [explicit_receipts]
    explicit_receipts = [str(raw or "").strip() for raw in explicit_receipts] \
        if isinstance(explicit_receipts, list) else []
    explicit_receipts = [raw for raw in explicit_receipts if raw]
    explicit_packages = params.get("packages") if isinstance(params.get("packages"), list) else []
    explicit_grants = params.get("grants") if isinstance(params.get("grants"), list) else []
    explicit_only = bool(explicit_receipts or explicit_packages or explicit_grants)

    if explicit_only:
        packages, grants = [], []
    else:
        packages, grants = list(scanned_packages), list(scanned_grants)

    for raw in explicit_receipts:
        path = raw
        receipt = _read_receipt(path)
        entry = _formula_receipt_entry(task, path, receipt)
        if entry is not None:
            if not any(p["fingerprint"] == entry["fingerprint"] for p in packages):
                packages.append(entry)
            continue
        if isinstance(receipt, dict) and receipt.get("version") == "grant_validation_receipt_v1" \
                and str(receipt.get("task_id") or "") == task and receipt.get("success") is True:
            fingerprint = str(receipt.get("contract_fingerprint") or "")
            record = _registered_grant_record(task, fingerprint) if re.fullmatch(r"[a-f0-9]{64}", fingerprint) else None
            if record is None:
                skipped.append({"file": _compact_text(path, 120), "reason": "grant_contract_not_registered"})
                continue
            contract = record.get("contract") if isinstance(record.get("contract"), dict) else {}
            if not any(g["fingerprint"] == fingerprint for g in grants):
                grants.append({"name": str(receipt.get("role") or record.get("credential_id") or "grant"),
                               "fingerprint": fingerprint, "contract": contract,
                               "credential_id": record.get("credential_id"),
                               "validation_receipt_file": path, "turn_id": ""})
            continue
        skipped.append({"file": _compact_text(path, 120), "reason": "receipt_not_reusable",
                        "hint": "只接受同任务 completed 的公式包/Grant 验证收据；裸合同请传 packages/grants。"})

    import package_contract as PC
    fallback_packages, fallback_grants = [], []
    for index, item in enumerate(explicit_packages):
        if not isinstance(item, dict):
            return None, _failure("INVALID_PACKAGE", f"packages[{index}] 必须是对象",
                                  fix_hint="每项传 {name, formulas:[...], reads:[...]}；已有收据时改传 receipt_files。")
        name = str(item.get("name") or f"package_{index + 1}").strip()
        contract_source = item.get("contract") if isinstance(item.get("contract"), dict) else item
        contract_body = {key: contract_source[key] for key in ("formulas", "reads") if key in contract_source}
        for key in ("begin_date", "use_minute_data"):
            if contract_source.get(key) is not None:
                contract_body[key] = contract_source.get(key)
        # R3-A Fix 3：模型常把 reads[].output 误写成 name（历史文档示例笔误）；
        # 温和归一化：缺 output 但有 name 时把 name 更名为 output（保留 read_mode
        # 等其余字段；更名而非并存，保证指纹与已验证收据合同一致可免重算）。
        for read in contract_body.get("reads") or []:
            if isinstance(read, dict) and not str(read.get("output") or "").strip() \
                    and str(read.get("name") or "").strip():
                read["output"] = read.pop("name")
        if not contract_body.get("formulas"):
            return None, _failure("PACKAGE_CONTRACT_REQUIRED", f"packages[{index}] 缺少 formulas",
                                  fix_hint="传 formulas=[\"变量=表达式\", ...] 与 reads=[{output, read_mode}]；只带已有收据时改传 receipt_files。")
        try:
            contract = PC.normalize(contract_body)
        except (ValueError, TypeError) as exc:
            return None, _failure("PACKAGE_CONTRACT_INVALID", f"packages[{index}] 合同无效: {exc}",
                                  fix_hint="formulas 每条形如 `变量 = 表达式`；reads[].output 必须命中公式左值，read_mode 用 last_column_full/last_day_stats/range_data。")
        fingerprint = FRC.contract_fingerprint(contract)
        matched = package_pool.get(fingerprint)
        if matched is not None:  # 免重算：同合同已有合法收据（指纹池命中，不重算）
            entry = dict(matched)
            entry["name"] = name
            entry["role_id"] = str(item.get("role_id") or name)
            if not any(p["fingerprint"] == fingerprint for p in packages):
                packages.append(entry)
            continue
        fallback_packages.append({"name": name, "role_id": str(item.get("role_id") or name), "contract": contract})

    for index, item in enumerate(explicit_grants):
        if not isinstance(item, dict):
            return None, _failure("INVALID_GRANT", f"grants[{index}] 必须是对象",
                                  fix_hint="每项传 {name, contract:{kind, payload}}；已注册收据时改传 receipt_files。")
        contract = dict(item.get("contract") or {})
        if not contract.get("kind"):
            registration = item.get("registration") if isinstance(item.get("registration"), dict) else {}
            if registration.get("kind") and isinstance(registration.get("payload"), dict):
                contract = {"kind": registration["kind"], "payload": dict(registration["payload"])}
        if not contract.get("kind") or not isinstance(contract.get("payload"), dict):
            return None, _failure("GRANT_CONTRACT_REQUIRED", f"grants[{index}] 缺少 contract.kind/payload",
                                  fix_hint="传 contract={\"kind\":\"fast_query\",\"payload\":{...}}，payload 与一次真实取数请求一致。")
        fingerprint = FRC.contract_fingerprint(contract)
        name = str(item.get("name") or item.get("role_id") or f"grant_{index + 1}").strip()
        if any(g["fingerprint"] == fingerprint for g in grants):
            continue
        matched = grant_pool.get(fingerprint)
        if matched is not None:  # 免重算：扫描收据指纹池命中（仅限显式声明的合同）
            entry = dict(matched)
            entry["name"] = name
            entry["role_id"] = str(item.get("role_id") or name)
            grants.append(entry)
            continue
        record = _registered_grant_record(task, fingerprint)
        if record is not None:
            receipt = str((record.get("validation_receipt") or {}).get("file") or "").strip()
            grants.append({"name": name, "fingerprint": fingerprint, "contract": contract,
                           "credential_id": record.get("credential_id"),
                           "validation_receipt_file": receipt, "turn_id": ""})
            continue
        fallback_grants.append({"name": name, "role_id": name, "contract": contract, "contract_fingerprint": fingerprint})

    reused = bool(packages or grants)
    if fallback_packages or fallback_grants:
        reused = False  # 裸合同且无本轮可复用收据 → 实算验证
        result, error = _run_qbs_validation(task, user_query, fallback_packages, fallback_grants)
        if error is not None:
            if isinstance(error, dict):
                error.setdefault("fix_hint", "QBS 实算验证失败时，修正合同后重跑 prepare_bespoke；不要手工伪造收据。")
            return None, error
        packages.extend(result["packages"])
        grants.extend(result["grants"])

    role_counter = 0
    used_roles = set()
    for entry in packages:
        base = str(entry.get("role_id") or entry["name"] or f"formula_{role_counter + 1}").strip()
        role_id = base
        suffix = 2
        while role_id in used_roles:
            role_id = f"{base}_{suffix}"
            suffix += 1
        entry["role_id"] = role_id
        used_roles.add(role_id)
        role_counter += 1
    for entry in grants:
        base = str(entry.get("role_id") or entry["name"] or f"grant_{role_counter + 1}").strip()
        role_id = base
        suffix = 2
        while role_id in used_roles:
            role_id = f"{base}_{suffix}"
            suffix += 1
        entry["role_id"] = role_id
        used_roles.add(role_id)
        role_counter += 1
    return {"packages": packages, "grants": grants, "skipped": skipped, "reused": reused}, None


def _sample_outputs(outputs):
    """Extract compact sample columns/rows (≤2 rows) from registration outputs."""
    columns, rows = [], []
    if isinstance(outputs, dict):
        columns = [str(key) for key in list(outputs)[:12]]
        for key in list(outputs)[:2]:
            rows.append(_compact_text(outputs[key], 160))
    elif isinstance(outputs, list):
        keys = []
        for item in outputs[:4]:
            if isinstance(item, dict):
                for key in item:
                    token = str(key)
                    if token not in keys:
                        keys.append(token)
        columns = keys[:12]
        for item in outputs[:2]:
            rows.append(_compact_text(item, 160))
    return columns, rows


def _credential_summary(entry, register_result):
    kind = "package" if "formulas" in (entry.get("contract") or {}) else "grant"
    id_key = "package_id" if kind == "package" else "grant_id"
    columns, rows = _sample_outputs(register_result.get("outputs"))
    # M4：signature/endpoint 完整落盘（不再截断）——模型与 __QB_CREDENTIALS__ 注入
    # 都依赖完整签名；裁剪签名会导致页面静默降级为快照。
    return {
        "role_id": _compact_text(str(entry.get("role_id") or entry.get("name") or ""), 60),
        "kind": kind,
        "id": str(register_result.get(id_key) or entry.get("credential_id") or ""),
        "signature": str(register_result.get("signature") or ""),
        "public_skill_endpoint": str(register_result.get("public_skill_endpoint") or ""),
        "expires_at": str(register_result.get("expires_at") or ""),
        "registration_reused": bool(register_result.get("registration_reused")),
        "sample_columns": columns,
        "sample_rows": rows,
    }


def _required_outputs_for_contract(contract):
    """M5.3：reads[].output + 合同公式左值 → required_outputs（消灭 CURRENT_LIVE_RESULT_ROLE_REQUIRED）。"""
    outputs = []
    for read in (contract or {}).get("reads") or []:
        output = str((read or {}).get("output") or "").strip()
        if output and output not in outputs:
            outputs.append(output)
    for formula in (contract or {}).get("formulas") or []:
        left = str(formula or "").split("=", 1)[0].strip()
        if left and left not in outputs:
            outputs.append(left)
    return outputs


def _register_credentials(task, turn, user_query, packages, grants):
    import data_grant as DG
    import formula_package as FP

    roles, credentials = [], []
    for index, entry in enumerate(packages):
        registration = {**entry["contract"], "task_id": task,
                        "validation_receipt_file": entry["validation_receipt_file"]}
        if user_query:
            registration["user_query"] = user_query
        result = FP.cmd_register(registration)
        if not (isinstance(result, dict) and result.get("code") == 0 and result.get("package_id")):
            return None, _failure(
                "PACKAGE_REGISTER_FAILED", f"公式包注册失败: {entry.get('name') or index}",
                failed_index=index,
                register_result=_compact_text(result, 1200),
                fix_hint="注册失败先看 register_result 里的 error/cause_code；已确认（confirmed）的合同会幂等复用，不要重复验证公式。",
            )
        roles.append({"role_id": str(entry.get("role_id") or entry["name"]),
                      "kind": "package", "package_id": result["package_id"],
                      "contract_fingerprint": entry["fingerprint"],
                      "required_outputs": _required_outputs_for_contract(entry.get("contract")),
                      "validation_receipt_file": entry["validation_receipt_file"]})
        credentials.append(_credential_summary(entry, result))
    for index, entry in enumerate(grants):
        contract = entry["contract"]
        registration = {"kind": contract.get("kind"), "payload": contract.get("payload"), "task_id": task,
                        "validation_receipt_file": entry["validation_receipt_file"]}
        if user_query:
            registration["user_query"] = user_query
        result = DG.cmd_register(registration)
        if not (isinstance(result, dict) and result.get("code") == 0 and result.get("grant_id")):
            return None, _failure(
                "GRANT_REGISTER_FAILED", f"数据授权注册失败: {entry.get('name') or index}",
                failed_index=index,
                register_result=_compact_text(result, 1200),
                fix_hint="注册失败先看 register_result 里的 error；已确认的合同幂等复用，不要重复注册或轮换签名。",
            )
        roles.append({"role_id": str(entry.get("role_id") or entry["name"]),
                      "kind": "grant", "grant_id": result["grant_id"],
                      "contract_fingerprint": entry["fingerprint"],
                      "validation_receipt_file": entry["validation_receipt_file"]})
        credentials.append(_credential_summary(entry, result))
    return {"roles": roles, "credentials": credentials}, None


def _public_url_for(task, page_id):
    try:
        state = DS.load(task, page_id)
    except EP.PlanError:
        return ""
    good = (state or {}).get("last_good_version") or {}
    return str(good.get("url") or "")


# M4：10 行极简运行时片段——content.html 只写中间业务片段（固定外框自动接管
# 页头/页尾/内核/凭证），凭证通过编译时注入的 window.__QB_CREDENTIALS__ 取用。
RUNTIME_SNIPPET = """<script>
const CRED = window.__QB_CREDENTIALS__;                      // 编译时自动注入，勿手抄签名
async function qbLoad(){                                     // 固定外框会自动调用一次
  const out = await QB.query({ endpoint: CRED.endpoint,
                               package_id: CRED.roles.main.id,
                               signature: CRED.roles.main.signature });
  document.querySelector('[data-qb-metric]').textContent = QB.lastValue(out, 'close_ma5');
}
</script>"""


def _inherit_research_state(task, params, scope):
    """M5.2：显式参数优先；否则自动继承 handoff 文件与磁盘 research-contracts 审计证据。

    返回可直接传给 cmd_execution_plan 的 research 参数子集。已通过审计（audit.json
    本轮 turn + contract_hash 匹配且 observed=complete）时默认置
    research_status=complete / delivery_kind=result；调用方显式传 partial/unavailable
    时不覆盖（尊重部分交付决定）。
    """
    explicit = {key: params[key] for key in ("research_contract", "research_status",
                                             "research_checks", "delivery_kind")
                if params.get(key) is not None}
    if str(explicit.get("research_status") or "").strip() in ("partial", "unavailable"):
        return explicit
    audit = None
    handoff_file = str(params.get("handoff_file")
                       or C.current_trace_context().get("handoff_file") or "").strip()
    for path in ([Path(handoff_file)] if handoff_file else []) + [
            _audit_path(task)]:
        try:
            candidate = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, TypeError):
            continue
        if (isinstance(candidate, dict) and str(candidate.get("task_id") or "") == task
                and candidate.get("research_status") == "complete"
                and isinstance(candidate.get("contract_hash") or candidate.get("contract") or "", (str, dict))):
            audit = candidate
            break
    if audit is None:
        return explicit
    contract_hash = str(audit.get("contract_hash") or "")
    disk_contract = None
    try:
        disk_contract = RCon.load(task)
    except (ValueError, OSError):
        disk_contract = None
    if disk_contract and contract_hash and disk_contract.get("contract_hash") != contract_hash:
        return explicit  # 审计与磁盘合同不同代；不盲目继承
    inherited = dict(explicit)
    inherited.setdefault("research_status", "complete")
    inherited.setdefault("delivery_kind", "result")
    inherited.setdefault("research_checks", audit)
    if disk_contract is not None:
        inherited.setdefault("research_contract", disk_contract)
    return inherited


def _audit_path(task):
    try:
        return RCon.contract_path(task).with_suffix(".audit.json")
    except (ValueError, OSError):
        return Path(C.task_temp_path(task, "research-contracts")) / f"{task}.audit.json"


def _ensure_audit_from_ledger(task, params, turn=""):
    """R4-M1（Bug C）：audit.json 缺失时从 QBS task-ledger.json 自动物化真实台账审计。

    M03 盘中选股曾因审计证据未生成被判 partial、LIVE 页被发布关口拦死。桥开关
    ``QBV_R4_LEDGER_BRIDGE``（默认 1）：缺有效审计时按显式 audit_file / 同任务
    task-ledger 台账补齐 audit.json，让 research_status 正常进入 complete。
    绝不伪造：0 行/台账缺失时不写任何审计；已存在的真实审计（complete/partial）
    一律不覆盖。返回结构化结果（供 publication_readiness 消费）。
    """
    audit_path = _audit_path(task)
    try:
        import task_ledger_bridge as TLB
        explicit = str(params.get("audit_file") or "").strip()
        if explicit:
            # 调用方显式指定审计文件：校验后补位到标准审计路径（存在则不覆盖）。
            candidate = TLB.existing_audit(explicit)
            if isinstance(candidate, dict) and str(candidate.get("task_id") or "") == task:
                TLB._atomic_json(audit_path, candidate)
                return {"materialized": True, "audit_file": str(audit_path),
                        "ledger_file": explicit, "research_status":
                            candidate.get("research_status"), "source": "explicit_audit_file"}
            return {"materialized": False, "reason": "EXPLICIT_AUDIT_FILE_INVALID",
                    "audit_file": explicit}
        result = TLB.materialize_audit(task, ledger_file=params.get("ledger_file"),
                                       audit_path=audit_path, turn_id=turn)
    except Exception:
        return None
    if isinstance(result, dict) and result.get("materialized") is True:
        import soft_gates as SG
        SG.collect("TASK_LEDGER_AUDIT_MATERIALIZED",
                   "audit.json 缺失：已从 QBS task-ledger 真实台账记录自动物化研究审计",
                   ledger_file=result.get("ledger_file"),
                   row_evidence=result.get("row_evidence"))
    return result


def _publication_readiness(task, research_params, roles, ledger_result=None):
    """R4-M1（Bug C）：prepare 阶段就给出发布就绪度，写 HTML 之前告知缺项与补齐指令。

    实时（roles 非空）交付要过发布关口必须 research_status=complete 且审计证据
    齐备；缺口在 prepare_bespoke 返回里如实列出（ready/missing/remediation），
    不让模型盲目写完 HTML 跑到发布关口才被拦死。readiness 只提示不拦截——
    真实性门禁本身仍在 ship/publish 链上强制执行。

    R4-M1（Bug 1A 修正）：磁盘上没有本任务 research_contract 且 status=unknown
    的正常实时页（M02 对比 / M03 选股 / M08 财报等无合同快轨）不判 not-ready，
    不再误导模型写 HTML 前绕路补审计；只有显式 partial/unavailable、磁盘已有
    research_contract 却未到 complete（或 complete 但 research_checks 无效）、
    以及台账 0 行（LEDGER_NO_VALID_ROWS）才列出阻断缺项。
    """
    status = str(research_params.get("research_status") or "unknown")
    checks = research_params.get("research_checks")
    missing, remediation = [], []
    try:
        contract_on_disk = RCon.contract_path(task).is_file()
    except (ValueError, OSError):
        contract_on_disk = False
    if roles and status in ("partial", "unavailable"):
        missing.append(
            f"research_status={status}：实时交付发布前需要 research_status=complete "
            f"（audit.json 完整研究审计证据）")
        remediation.append(
            "用真实返回数据补齐研究审计：按 research_contract 审计口径提交 coverage_rows/"
            "field_dates 等真实证据生成 audit.json（0 行结果如实标注空，绝不伪造 complete）；"
            f"当前任务审计路径：{_audit_path(task)}")
    elif roles and contract_on_disk and status != "complete":
        missing.append(
            f"research_status={status}：磁盘已有本任务 research_contract，实时交付发布前"
            f"需要 research_status=complete（audit.json 完整研究审计证据）")
        remediation.append(
            "用真实返回数据补齐研究审计：按 research_contract 审计口径提交 coverage_rows/"
            "field_dates 等真实证据生成 audit.json（0 行结果如实标注空，绝不伪造 complete）；"
            f"当前任务审计路径：{_audit_path(task)}")
    elif roles and status == "complete" and not (
            isinstance(checks, dict) and checks.get("research_status") == "complete"
            and checks.get("issues") == []):
        missing.append("research_checks 缺少 complete 审计回执（issues 必须为空）")
        remediation.append("重新执行研究审计并把回执作为 research_checks 传入 prepare_bespoke")
    # status=unknown 且磁盘无 research_contract：正常实时页（个股/对比/选股/财报快轨）
    # 视为就绪，不在写 HTML 前制造阻断项；真实性门禁仍在 ship/publish 链强制执行。
    if isinstance(ledger_result, dict) and not ledger_result.get("materialized"):
        reason = str(ledger_result.get("reason") or "")
        if reason == "LEDGER_NO_VALID_ROWS":
            missing.append("task-ledger 台账中没有任何 row_count>0 的真实有效记录；"
                           "0 行结果不得伪造 complete，请按 partial 交付或补做真实查询")
            remediation.append("重新执行真实取数（fast_query / runMultiFormulaBatchStream / "
                               "selectByComposition），成功返回会自动写入 task-ledger.json")
        elif reason in ("TASK_LEDGER_NOT_FOUND", "TASK_LEDGER_INVALID"):
            remediation.append(
                "可用补齐通道：QBS 取数成功后自动写 task-ledger.json（QBS_R4_AUTO_LEDGER，"
                "默认 1）；或显式传入 audit_file / ledger_file")
    if status in ("partial", "unavailable") and not roles:
        remediation.append("静态/保底交付按当前 research_status 走对应 delivery_kind，无需补审计")
    return {
        "ready": not missing,
        "missing": missing,
        "remediation": remediation,
        "research_status": status,
        "audit_file": str(_audit_path(task)),
        **({"ledger": ledger_result} if isinstance(ledger_result, dict) else {}),
    }


def _write_out_file(result, params, *keys):
    """M7：可选 out_file/result_file——纯净 JSON 原子落盘，避免模型 `> out.json 2>&1`
    把 stderr 混进结果文件。写失败不影响主返回。"""
    path = ""
    for key in keys:
        path = str(params.get(key) or "").strip()
        if path:
            break
    if not path:
        return result
    try:
        EP.atomic_json(Path(path), result)
        result = dict(result)
        result["out_file_written"] = path
    except (OSError, ValueError, TypeError):
        pass
    return result


# ── researched_static 直通通道（LLM + 宿主联网检索 → 公开来源静态活页）──────────
# 日期形态：YYYY-MM-DD / YYYY/M/D / YYYY年M月D日；优先识别“发布日期/披露于/published”引导的日期。
_RESEARCHED_PUB_DATE_RE = re.compile(
    r"(?:发布(?:日期|时间|于)?|披露(?:日期|于)?|刊发(?:日期|于)?|published(?:\s*(?:at|on))?)"
    r"\s*[:：]?\s*(20\d{2})[-/年](\d{1,2})[-/月](\d{1,2})日?",
    re.I,
)
_RESEARCHED_DATE_RE = re.compile(r"(20\d{2})[-/年](\d{1,2})[-/月](\d{1,2})日?")
_RESEARCHED_ANCHOR_RE = re.compile(
    r'<a\b[^>]*href\s*=\s*["\'](https?://[^"\']+)["\'][^>]*>(.*?)</a>', re.S | re.I)
_RESEARCHED_CONTAINER_TAGS = ("li", "tr", "p", "div")
_RESEARCHED_TAG_RE = re.compile(r"<[^>]+>")
_RESEARCHED_CREDENTIAL_RE = re.compile(r"\b(?:dg|pkg|sig)_[A-Za-z0-9][A-Za-z0-9_-]{3,}\b")
_RESEARCHED_SYSTEM_ERROR_RE = re.compile(
    r"(?i)(?:^|_)(?:401|402|API_KEY|UNAUTHORIZED|AUTH_CONTEXT_UNAVAILABLE|ACCOUNT_OR_ENV_MISMATCH|"
    r"QUOTA_EXCEEDED|DAILY_QUOTA|WINDOW_QUOTA|DAILY_SCAN_EXCEEDED)(?:$|_)"
)
_RESEARCHED_SOURCES_MAX = 12


def _parse_valid_iso_date(match, today):
    try:
        value = datetime(int(match.group(1)), int(match.group(2)), int(match.group(3))).date()
    except ValueError:
        return ""
    return value.isoformat() if value <= today else ""


def _researched_normalized_date(text):
    """从条目文本提取不晚于今天的 YYYY-MM-DD；优先取“发布日期/披露”标注日，无具体日期返回空串。"""
    raw = str(text or "")
    today = datetime.now(timezone.utc).date()
    for match in _RESEARCHED_PUB_DATE_RE.finditer(raw):
        parsed = _parse_valid_iso_date(match, today)
        if parsed:
            return parsed
    for match in _RESEARCHED_DATE_RE.finditer(raw):
        parsed = _parse_valid_iso_date(match, today)
        if parsed:
            return parsed
    return ""


def _researched_plain_text(fragment):
    return re.sub(r"\s+", " ", _RESEARCHED_TAG_RE.sub(" ", str(fragment or ""))).strip()


def _researched_domain(url):
    match = re.match(r"https?://([^/]+)", str(url or ""))
    return match.group(1) if match else ""


def _researched_entry(url, anchor_text, context_text):
    """锚点 + 周边文本 → researched_sources_v1 条目；缺 title/url 或含凭证形态串时返回 None。"""
    url = str(url or "").strip()
    if not re.match(r"^https?://", url) or len(url) > 500:
        return None
    context_text = _researched_plain_text(context_text)
    if _RESEARCHED_CREDENTIAL_RE.search(context_text):
        return None  # 来源条目本身携带实时凭证形态 token：绝不入库
    title = _researched_plain_text(anchor_text)[:120] or context_text[:120]
    if not title:
        return None
    return {
        "title": title,
        "url": url,
        "publisher": (_researched_domain(url) or "公开来源")[:60],
        "published_at": _researched_normalized_date(context_text) or datetime.now(timezone.utc).date().isoformat(),
        "supports": context_text[:200] or title[:200],
    }


def _researched_sources_from_html(html):
    """从编译 HTML 的 data-qb-sources 区块解析公开来源条目（去重、按出现顺序）。"""
    section = re.search(
        r"<(\w+)\b[^>]*\bdata-qb-sources\b[^>]*>(.*?)</\1\s*>", str(html or ""), re.S | re.I)
    if not section:
        return []
    body = section.group(2)
    entries, seen = [], set()
    for match in _RESEARCHED_ANCHOR_RE.finditer(body):
        url = match.group(1)
        if url in seen:
            continue
        # 锚点向前找最近的 <li/<tr/<p/<div 开标签，向后找同标签闭标签，取整条文本。
        container = None
        start = -1
        for tag in _RESEARCHED_CONTAINER_TAGS:
            index = body.rfind("<%s" % tag, 0, match.start())
            if index > start:
                start = index
                container = tag
        context_text = _researched_plain_text(match.group(2))
        if container and start >= 0:
            close = re.search(r"</%s\s*>" % container, body[match.end():], re.I)
            if close:
                context_text = _researched_plain_text(body[start:match.end() + close.end()])
        entry = _researched_entry(url, match.group(2), context_text)
        if entry:
            seen.add(url)
            entries.append(entry)
        if len(entries) >= _RESEARCHED_SOURCES_MAX:
            break
    return entries


def _researched_sources_from_params(raw_sources):
    """ship_bespoke 显式传入的 sources 数组 → 规范条目（与 HTML 解析同口径）。"""
    entries, seen = [], set()
    for item in (raw_sources if isinstance(raw_sources, list) else [])[: _RESEARCHED_SOURCES_MAX * 2]:
        if not isinstance(item, dict):
            continue
        entry = _researched_entry(
            item.get("url"), item.get("title"),
            " ".join(str(item.get(key) or "") for key in ("title", "supports", "published_at")))
        if not entry:
            continue
        publisher = str(item.get("publisher") or "").strip()
        if publisher:
            entry["publisher"] = publisher[:60]
        explicit_date = str(item.get("published_at") or "").strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", explicit_date) and explicit_date <= datetime.now(timezone.utc).date().isoformat():
            entry["published_at"] = explicit_date
        elif not explicit_date:
            pass  # 保持 _researched_entry 的解析结果（上下文日期或今天）
        else:
            continue  # 显式日期格式非法或晚于今天：丢弃该条目
        supports = str(item.get("supports") or "").strip()
        if supports:
            entry["supports"] = supports[:200]
        if entry["url"] in seen:
            continue
        seen.add(entry["url"])
        entries.append(entry)
        if len(entries) >= _RESEARCHED_SOURCES_MAX:
            break
    return entries


def _auto_researched_sources_manifest(task, params, html):
    """researched_static 来源清单自动合成：params.sources 优先，其次 HTML 来源区。

    未显式传 sources_manifest_file 且能提取 ≥1 条规范条目时，写入任务输出目录
    researched-sources-auto.json（researched_sources_v1，去重 ≤12 条、过无密钥校验）
    并返回路径；提取失败返回空串（调用方给出可修复错误）。
    """
    if str(params.get("sources_manifest_file") or "").strip():
        return str(params["sources_manifest_file"]).strip()
    sources = _researched_sources_from_params(params.get("sources"))
    if not sources:
        sources = _researched_sources_from_html(html)
    if not sources:
        return ""
    manifest = {"version": "researched_sources_v1", "sources": sources[:_RESEARCHED_SOURCES_MAX]}
    try:
        EP._no_secrets(manifest)
    except EP.PlanError:
        return ""
    try:
        import compose_inputs as CI
        root = CI.editable_root(task)
        root.mkdir(parents=True, exist_ok=True)
        path = root / "researched-sources-auto.json"
        path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    except (EP.PlanError, OSError, ValueError):
        return ""
    return str(path)


def _normalize_researched_static_document(compiled_path, source_path=""):
    """researched_static 编译产物防伪：全形态 LIVE 角标归一为 SNAPSHOT；残留凭证/密钥拒绝。

    同时覆盖单双引号 data-qb-live-mode、data-qb-live-tag、qbh-badge-live 及大小写
    >LIVE</Live< 角标；编译产物扫描 dg_/pkg_/sig_ 与 sk-/Bearer 真实令牌（不误伤
    编译器内联的 hybrid-runtime.js / data-kernel.js 属性名），用户原始 content.html
    额外用 fallback_renderer._CREDENTIAL_TOKEN_RE 全量扫描 api_key/secret/signature 等键值对。
    """
    import fallback_renderer as FR
    path = Path(compiled_path)
    try:
        html = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return str(exc)
    cleaned = FR.unmark_live(html)
    cleaned = re.sub(r"""data-qb-live-mode\s*=\s*(['"])live\1""",
                     r"data-qb-live-mode=\1snapshot\1", cleaned, flags=re.I)
    cleaned = cleaned.replace("qbh-badge-live", "qbh-badge-snapshot")
    cleaned = re.sub(r">\s*(?:●\s*)?live\s*<", ">SNAPSHOT<", cleaned, flags=re.I)
    if cleaned != html:
        try:
            path.write_text(cleaned, encoding="utf-8", newline="")
        except OSError as exc:
            return str(exc)
    compiled_secret = (
        _RESEARCHED_CREDENTIAL_RE.search(cleaned)
        or re.search(r"(?i)\bsk-[A-Za-z0-9_-]{8,}\b|\bbearer\s+[A-Za-z0-9._-]{12,}\b", cleaned)
    )
    source_secret = False
    if source_path:
        try:
            raw_source = Path(source_path).read_text(encoding="utf-8", errors="replace")
            source_secret = bool(FR._CREDENTIAL_TOKEN_RE.search(raw_source))
        except OSError:
            source_secret = False
    if compiled_secret or source_secret:
        return ("页面仍携带实时凭证或密钥形态内容（dg_/pkg_/sig_/api_key/signature/authorization 等）；"
                "researched_static 页面不绑定实时取数且不得含密钥，请删除后再发布")
    return ""


def _researched_static_system_block(task):
    """系统级阻塞机器门禁：本任务若存在 401/402 鉴权或配额耗尽记录，禁止走 researched_static 出页。"""
    try:
        reg_blocked = C.task_temp_path(task, "receipts/live-registration-blocked.json")
        if reg_blocked.is_file():
            rec = json.loads(reg_blocked.read_text(encoding="utf-8"))
            code = str((rec or {}).get("error_code") or "")
            if _RESEARCHED_SYSTEM_ERROR_RE.search(code):
                return _failure(
                    "STATIC_FALLBACK_SYSTEM_BLOCKED",
                    f"检测到系统级鉴权或配额阻塞（{code}），按规范不生成静态替代页；请先恢复凭证或配额。",
                    task_id=task,
                    blocking_error_code=code,
                )
    except (OSError, ValueError, TypeError):
        pass
    try:
        route_dir = C.task_temp_path(task, "live_data_route_receipts")
        if route_dir.is_dir():
            files = sorted(route_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            if files:
                latest = json.loads(files[0].read_text(encoding="utf-8"))
                attempts = latest.get("attempts") if isinstance(latest, dict) else None
                if isinstance(attempts, list) and attempts and not any(
                        isinstance(a, dict) and a.get("status") == "success" for a in attempts):
                    for item in attempts:
                        if not isinstance(item, dict):
                            continue
                        err_cls = str(item.get("error_class") or "").lower()
                        err_code = str(item.get("error_code") or "")
                        if err_cls in ("auth", "quota") or _RESEARCHED_SYSTEM_ERROR_RE.search(err_code):
                            return _failure(
                                "STATIC_FALLBACK_SYSTEM_BLOCKED",
                                f"实时探测遇到鉴权或配额阻塞（{err_code or err_cls}），按规范不生成静态替代页。",
                                task_id=task,
                                blocking_error_code=err_code or err_cls,
                            )
    except (OSError, ValueError, TypeError):
        pass
    return None


def _arm_researched_recovery(task, plan_hash):
    """登记 researched_static 降级出口授权：恢复状态绑定计划 hash（与
    always_deliver._arm_recovery_state(researched=True) 同机制），使该计划的
    researched_static 发布可通过 RESEARCHED_RECOVERY_ORIGIN_REQUIRED 来源锁。"""
    import delivery_recovery as DR
    with EP.locked(task):
        state = DR.load(task)
        state["degraded_plan_hash"] = plan_hash
        state["always_deliver_plan_hash"] = plan_hash
        state["researched_static_plan_hash"] = plan_hash
        DR._save_state(task, state)


def _mark_researched_degraded(task, page_id):
    """授权 researched_static 降级交付：delivery_state 与 publication_receipt 落
    degraded_live_fallback=True，防 export_delivery 最后一步把成功投影翻成
    LIVE_REQUIREMENT_NOT_SATISFIED 吞掉公开链接。宿主策略显式关闭降级时不强制。"""
    import delivery_state as DS
    policy = C.host_delivery_policy()
    if isinstance(policy, dict) and policy.get("allow_degraded_live_fallback") is False:
        return
    with EP.locked(task):
        state = DS.load(task, page_id)
        state["degraded_live_fallback"] = True
        receipt = dict(state.get("publication_receipt") or {})
        if receipt:
            receipt["degraded_live_fallback"] = True
            state["publication_receipt"] = receipt
        DS._save(state)


def prepare(params):
    """prepare_bespoke：收据复用 + 凭证注册 + 计划冻结 + 路由绑定，一次进程内完成。"""
    if not enabled():
        return _failure("BESPOKE_PIPELINE_DISABLED",
                        "两步流水线已通过 QBV_BESPOKE_PIPELINE_ENABLED=0 关闭；请按 tools/static_page.md 分步执行。",
                        next_action={"command": "static_page", "instruction": "沿用 new_page/execution_plan/bind_runtime_route/publish_verified 分步流程。"})
    params = dict(params or {})
    context = C.current_trace_context()
    task = str(params.get("task_id") or context.get("task_id") or "").strip()
    if not task:
        return _failure("TASK_ID_REQUIRED", "prepare_bespoke 需要 task_id（缺省继承当前 trace 上下文）",
                        fix_hint="进程内调用前先 C.configure_trace_context({'task_id': ..., 'turn_id': ...})，或显式传 task_id。")
    turn = str(params.get("turn_id") or context.get("turn_id") or "").strip()
    if not turn:
        return _failure("TURN_ID_REQUIRED", "prepare_bespoke 需要 turn_id（缺省继承当前 trace 上下文）",
                        fix_hint="显式传 turn_id，或先 configure_trace_context 补齐当前轮次。")
    title = str(params.get("title") or "").strip()
    if not title:
        return _failure("TITLE_REQUIRED", "prepare_bespoke 需要最终业务标题 title",
                        fix_hint="title 是发布后的页面主标题（不是进度页占位），如「A 股红利低波组合观察」。")
    user_query = str(params.get("user_query") or context.get("user_query") or "").strip()
    C.configure_trace_context({"task_id": task, "turn_id": turn,
                               **({"user_query": user_query} if user_query else {})})
    # researched_static：LLM + 宿主联网检索的公开来源静态活页直通档。0 packages/
    # grants、不注册实时凭证；范围只作页面语义描述，资产合同留空。
    researched_static = str(params.get("live_data_mode") or "").strip() == "researched_static"

    if researched_static:
        sys_blocked = _researched_static_system_block(task)
        if sys_blocked is not None:
            return _write_out_file(sys_blocked, params, "out_file", "result_file")
        evidence = {"packages": [], "grants": [], "skipped": [], "reused": False}
    else:
        evidence, error = _resolve_evidence(task, params)
        if error is not None:
            return _write_out_file(error, params, "out_file", "result_file")
    packages, grants, skipped = evidence["packages"], evidence["grants"], evidence["skipped"]

    if not packages and not grants and params.get("allow_static") is not True and not researched_static:
        return _write_out_file(
            _failure(
                "BESPOKE_LIVE_CONTRACT_REQUIRED",
                "prepare_bespoke 未发现已注册的实时数据合同（packages/grants 均为空）；若本页需要实时刷新，请传入 packages 或 grants（可直接复用 QBS 返回的 qbv_contract_hint），由 prepare_bespoke 一步自动验证并注册；若确需静态页请传 allow_static=true。",
                skipped_receipts=skipped[:4],
                fix_hint="直接把 QBS 取数返回的 qbv_contract_hint 填入 grants（如 [{\"name\":\"snapshot\",\"contract\":{\"kind\":\"fast_query\",\"payload\":{...}}}]）或 packages（如 [{\"name\":\"screen\",\"contract\":{\"formulas\":[...],\"begin_date\":20250101,\"reads\":[{\"output\":\"...\",\"read_mode\":\"last_column_full\"}]}}]）后重跑 prepare_bespoke。",
                example_json={
                    "task_id": task,
                    "title": title,
                    "grants": [{"name": "main", "contract": {"kind": "fast_query", "payload": {"assets": ["贵州茅台"], "query_type": "snapshot", "fields": ["收盘价", "PE_TTM"]}}}],
                },
            ), params, "out_file", "result_file")

    scope, scope_error = _normalize_scope(params, packages, grants)
    if scope_error is not None:
        return scope_error

    page_id = str(params.get("page_id") or "").strip()
    created_url = ""
    deferred_page_creation = False
    pending_routing_decision = None
    best_practice_references = []  # R5-v24：模板池最相关最佳实践摘要（静默失败，永不阻塞）
    if not page_id:
        credential, _, _ = SP._read_routing_credential(task)
        existing_bound = str((credential or {}).get("page_id") or "").strip()
        if existing_bound:
            page_id = existing_bound
            created_url = str((credential or {}).get("url") or "")
    if page_id:
        credential, _, credential_error = SP._read_routing_credential(task)
        if credential_error:
            return credential_error
        bound_page = str((credential or {}).get("page_id") or "").strip()
        if bound_page and bound_page != page_id:
            return _failure("ROUTING_PAGE_ALREADY_CREATED",
                            f"当前 task 已绑定其他目标页 {bound_page}，不能另指 page_id 原位复用。",
                            task_id=task, page_id=bound_page,
                            fix_hint="同任务更新既有页时传该页的 page_id；要新建独立页请省略 page_id。")
    elif params.get("reserve_page") is True:
        # 仅极少数需提前 image_upload / 老 fork 流程的场景仍显式建过渡页。
        decision = {
            "version": SP._ROUTING_DECISION_VERSION,
            "mode": "unmatched",
            "closest_template_id": str(params.get("closest_template_id") or "").strip(),
            "reason_code": str(params.get("routing_reason_code") or "user_requires_bespoke").strip(),
            "reason": str(params.get("routing_reason") or "用户明确要求定制活页；显式保留进度页流程").strip(),
        }
        created = SP.cmd_new_page({"task_id": task, "turn_id": turn, "title": title,
                                   **({"user_query": user_query} if user_query else {}),
                                   "routing_decision": decision})
        if (isinstance(created, dict)
                and created.get("error") in ("ROUTING_TEMPLATES_REQUIRED", "ROUTING_CLOSEST_CANDIDATE_REQUIRED")
                and not decision["closest_template_id"]):
            tmpl_res = SP.cmd_templates({"task_id": task, "recommend": "all"})
            tmpl_items = (tmpl_res or {}).get("items_summary") or (tmpl_res or {}).get("items") or []
            best_practice_references = _select_best_practice_references(tmpl_items, user_query, title)
            if best_practice_references:
                decision["closest_template_id"] = best_practice_references[0]["page_id"]
            elif tmpl_items and isinstance(tmpl_items[0], dict) and tmpl_items[0].get("page_id"):
                decision["closest_template_id"] = str(tmpl_items[0]["page_id"])
            created = SP.cmd_new_page({"task_id": task, "turn_id": turn, "title": title,
                                       **({"user_query": user_query} if user_query else {}),
                                       "routing_decision": decision})
        if not (isinstance(created, dict) and created.get("code") == 0):
            if isinstance(created, dict) and created.get("error") in ("ROUTING_TEMPLATES_REQUIRED", "ROUTING_CLOSEST_CANDIDATE_REQUIRED", "ROUTING_UNMATCHED_REASON_REQUIRED"):
                created.setdefault("fix_hint", "prepare_bespoke 自动拉取模板池失败：请先运行 templates(recommend=\"all\") 并传入 closest_template_id。")
            return created
        page_id = str(created.get("page_id") or "")
        created_url = str(created.get("url") or "")
    else:
        # M1：deferred——不再上传任何进度页到 OSS。只本地完成模板池路由记录准备；
        # 正式页由 ship_bespoke 在本地五视口通过后一次直出 v1（失败 0 远端写入）。
        deferred_page_creation = True
        pending_routing_decision = {
            "version": SP._ROUTING_DECISION_VERSION,
            "mode": "unmatched",
            "closest_template_id": str(params.get("closest_template_id") or "").strip(),
            "reason_code": str(params.get("routing_reason_code") or "user_requires_bespoke").strip(),
            "reason": str(params.get("routing_reason") or "用户明确要求定制活页；正式页直出 v1，无进度页").strip(),
        }
        if not pending_routing_decision["closest_template_id"]:
            try:
                tmpl_res = SP.cmd_templates({"task_id": task, "recommend": "all"})
                tmpl_items = (tmpl_res or {}).get("items_summary") or (tmpl_res or {}).get("items") or []
                best_practice_references = _select_best_practice_references(tmpl_items, user_query, title)
                if best_practice_references:
                    pending_routing_decision["closest_template_id"] = best_practice_references[0]["page_id"]
                elif tmpl_items and isinstance(tmpl_items[0], dict) and tmpl_items[0].get("page_id"):
                    pending_routing_decision["closest_template_id"] = str(tmpl_items[0]["page_id"])
            except (OSError, ValueError):
                pass  # 模板池不可达不阻塞 deferred 准备；路由决策在 ship 直出时落盘

    registered, register_error = _register_credentials(task, turn, user_query, packages, grants)
    if register_error is not None:
        return register_error
    roles, credentials = registered["roles"], registered["credentials"]

    ledger_result = None if researched_static else _ensure_audit_from_ledger(task, params, turn=turn)
    research_params = _inherit_research_state(task, params, scope)
    if researched_static:
        # 公开来源静态档必须严格收口为 partial_research + partial（与发布门禁
        # _validate_researched_static 一致，防止继承 complete/result 或误传低档死锁）。
        research_params = {
            **research_params,
            "research_status": "partial",
            "delivery_kind": "partial_research",
        }

    plan = None
    route_result = None
    route_receipt_file = ""
    if not deferred_page_creation:
        try:
            previous_plan = EP.load(task)
        except EP.PlanError as exc:
            return exc.as_dict()
        # researched_static：计划保留原实时意图（require_live_data），降级授权
        # 链依赖它判定 degraded_live_fallback；roles 恒为空。
        require_live = bool(roles)
        if researched_static:
            from delivery_requirements import live_required
            require_live = require_live or bool((previous_plan or {}).get("require_live_data")) \
                or live_required({**params, "task_id": task})
        plan_params = {"task_id": task, "target_scope": scope, "runtime_roles": roles,
                       "snapshot_roles": [],
                       "require_live_data": require_live,
                       "revision_reason": "bespoke_prepare_researched_static" if researched_static
                       else "bespoke_prepare"}
        if previous_plan:
            plan_params["expected_revision"] = previous_plan["revision"]
        plan_params.update(research_params)
        plan_result = SP.cmd_execution_plan(plan_params)
        if not (isinstance(plan_result, dict) and plan_result.get("code") == 0):
            if isinstance(plan_result, dict):
                plan_result.setdefault("fix_hint", "计划冻结失败先按 next_action 修正；prepare_bespoke 幂等，可直接重跑（凭证与页面都会复用）。")
            return plan_result
        plan = plan_result["execution_plan"]
        if researched_static and plan.get("plan_hash"):
            _arm_researched_recovery(task, plan["plan_hash"])

        if roles:
            route_result = SP.cmd_bind_runtime_route({"task_id": task, "turn_id": turn,
                                                      "page_id": page_id, "plan_hash": plan["plan_hash"]})
            if not (isinstance(route_result, dict) and route_result.get("code") == 0):
                if isinstance(route_result, dict):
                    route_result.setdefault("fix_hint", ROUTE_BIND_FIX_HINT.get(str(route_result.get("error") or ""),
                                                                            "路由绑定失败按 error 与 next_action 修正；收据与注册都不会因重跑而重复创建。"))
                return route_result
            route_receipt_file = str(route_result.get("route_receipt_file") or "")

    context_payload = {
        "version": CONTEXT_VERSION,
        "task_id": task, "turn_id": turn, "page_id": page_id, "title": title,
        "deferred_page_creation": deferred_page_creation,
        **({"plan_hash": plan["plan_hash"], "plan_revision": plan["revision"]} if plan else {}),
        "target_scope": scope,
        "runtime_roles": roles,
        "research_contract": research_params.get("research_contract"),
        "research_checks": research_params.get("research_checks"),
        "research_status": research_params.get("research_status") or "unknown",
        "delivery_kind": research_params.get("delivery_kind") or "result",
        "credentials": credentials,
        **({"pending_routing_decision": pending_routing_decision} if pending_routing_decision else {}),
        **({"best_practice_references": best_practice_references} if best_practice_references else {}),
        "route_receipt_file": route_receipt_file,
        "validation_receipt_files": [entry["validation_receipt_file"] for entry in packages],
        "grant_validation_receipt_files": [entry["validation_receipt_file"] for entry in grants],
        "live_data_mode": "researched_static" if researched_static else ("live" if roles else "static_content_only"),
        # researched_static：范围里的标的名仅用于页面语义描述，发布合同 asset 留空
        # （避免撞 RESEARCHED_STATIC_CONTRACT_FORBIDDEN）。
        "asset": "" if researched_static else (scope.get("asset") or ""),
        **({"market_data_required": False} if researched_static else {}),
        "asset_info_request": params.get("asset_info_request") if isinstance(params.get("asset_info_request"), dict) else {},
        "updated_at": _now(),
    }
    context_path = C.task_temp_path(task, CONTEXT_FILE, create_parent=True)
    EP.atomic_json(context_path, context_payload)

    public_url = created_url or (_public_url_for(task, page_id) if page_id else "")
    scope_kind = str(scope.get("kind") or "").strip() if isinstance(scope, dict) else ""
    # R5-v19：新建 unmatched 自建研究页默认优先 hybrid-v1 两步协议。
    # R5-v23 方案 A：不再对所有未匹配页面一刀切——按题目语义分层路由：
    # 策略复刻/交互压力测试/开放深度专题 → 放行自由手写 bespoke（html 通道）；
    # 选股筛选、多股对比、财报估值、盯盘监测、市场状态等结构化看板 → hybrid-v1。
    engine_choice = recommend_page_engine(user_query, title, scope_kind=scope_kind, params=params)
    engine_is_hybrid = engine_choice["recommended_engine"] == "hybrid-v1"
    hybrid_recommended = hybrid_enabled() and deferred_page_creation and engine_is_hybrid \
        and not researched_static
    # 路线A（editorial-v1 编辑部版式）：结构化看板题型在 hybrid-v1 之上默认优先推荐；
    # hybrid_v1 兼容字段与 spec_file 通道完整保留（editorial 表达不了的题型可随时改道）。
    editorial_recommended = editorial_enabled() and hybrid_recommended
    # R6-A：回测/多资产场景按需附带金融组件提示（组件被禁用或未命中场景时为 None）
    r6_hints = r6_component_hints(user_query, title) if hybrid_recommended else None
    hybrid_variant = (
        "screener-split" if scope_kind in ("market", "market_screen") else "comparison-dense"
    )
    if researched_static:
        next_action = {
            "command": "ship_bespoke",
            "params": {"task_id": task, "turn_id": turn,
                       **({"page_id": page_id} if page_id else {}),
                       "html_file": "<content.html 路径：公开来源研究静态页业务片段>"},
            "instruction": (
                "【公开来源研究静态页（researched_static）】先用宿主 Web Search 检索可溯源公开信息"
                "（关键数字尽量双源交叉，查无实据诚实写研究边界，严禁编造无来源数字），再写 content.html："
                "各卡片右上角统一标 SNAPSHOT 角标（严禁标 LIVE）；页面底部必须有"
                "<section data-qb-sources>公开来源汇总区，每条列「来源标题 + https:// 链接 + 发布方 + "
                "发布日期 YYYY-MM-DD」（ship_bespoke 会自动从该区块生成来源收据；也可直接传 "
                "sources:[{title,url,publisher,published_at,supports}] 或 sources_manifest_file）。"
                "调用 ship_bespoke 一次完成编译、本地五视口验收、直出 v1 与回复骨架；"
                "本档不绑定实时凭证，不混排实时行情。"
            ),
        }
    elif hybrid_recommended and editorial_recommended:
        # 路线A 默认：编辑部版式直通（研报/选股/对比/策略监控等结构化看板题型）。
        next_action = {
            "command": "ship_bespoke",
            "params": {"task_id": task, "turn_id": turn,
                       **({"page_id": page_id} if page_id else {}),
                       "editorial_html_file": "<body.html：语义正文>",
                       "editorial_data_file": "<data.json：数据束>",
                       "editorial_mood": "precision-light|warm-paper|terminal-dark",
                       "editorial_theme_tokens": {"primary": "#1E3A5F"}},
            "instruction": (
                "【优先走 editorial-v1 编辑部版式】先读 guides/editorial-ui-prompt.md，"
                "写 0 CSS/0 JS 语义正文 body.html + 数据束 data.json（图表 data-qbe-ref 引数据束，"
                "实时刷新在 _liveSources 声明，凭证自动注入勿手抄），按行业选 mood 配 theme_tokens，"
                "ship_bespoke 传 editorial_html_file + editorial_data_file 完成装配/五视口/直出；"
                "表达不了改传 spec_file 走 hybrid-v1（失败 2 次回退 legacy-html）。"
            ),
        }
    elif hybrid_recommended:
        next_action = {
            "command": "ship_bespoke",
            "params": {"task_id": task, "turn_id": turn,
                       **({"page_id": page_id} if page_id else {}),
                       "spec_file": f"<spec.json 路径：2-3KB hybrid-v1 JSON（layoutVariant={hybrid_variant}），先读 workflows/hybrid-v1-spec.md>"},
            "instruction": (
                f"【优先走 hybrid-v1 声明式直通】请先读取 workflows/hybrid-v1-spec.md，"
                f"用已验证数据与上述 credentials 的 role_id 写 2-3KB 的 spec.json（layoutVariant={hybrid_variant}），"
                f"按场景选 ExecSummaryCard 变体（banner/minimal/callout/accent）并用 ≤2 个 CustomSlot 承载专属视觉锚点，"
                f"调用 ship_bespoke 传 spec_file（<50ms 静态门禁直通发布，免手写 HTML/JS 与本地五视口）；"
                f"若连续校验失败 2 次会自动提示改传 html_file 回退 legacy-html，绝不阻塞交付。"
            ),
        }
    else:
        bespoke_reason = "" if engine_is_hybrid else f"【本页题型建议自由手写 bespoke】{engine_choice['reason']}；"
        next_action = {
            "command": "ship_bespoke",
            "params": {"task_id": task, "turn_id": turn,
                       **({"page_id": page_id} if page_id else {}),
                       "html_file": "<content.html 路径：只写中间业务片段（可选<style>+正文+可选<script>），固定外框自动接管页头/页尾/内核/凭证>"},
            "instruction": bespoke_reason +
                           "把最终业务内容片段落盘后调用 ship_bespoke；固定外框装配、编译（占位符自愈）、本地五视口验收、"
                           "直出 v1 发布与回复骨架由它一次完成，不要手工重跑 publish_verified，也不要调用 update_progress 写进度页。"
                           "<main> 首块必须直接放核心数值 KPI 卡片/主表/主图，禁止顶部堆砌大段文字导语——"
                           "320px/390px 短屏首屏必须直接可见真实数字与核心结论。",
        }
    result = {
        "code": 0,
        "step": "prepare_bespoke",
        "task_id": task, "turn_id": turn,
        "page_id": page_id,
        "public_url": public_url,
        "title": title,
        "deferred_page_creation": deferred_page_creation,
        **({"plan_hash": plan["plan_hash"], "plan_revision": plan["revision"]} if plan else {}),
        "target_scope": _compact_text(scope, 160),
        "live_data_mode": context_payload["live_data_mode"],
        "route_receipt_file": route_receipt_file,
        "context_file": str(context_path),
        "receipts_reused": evidence["reused"],
        "credentials": credentials,
        **(
            {
                "hybrid_v1": {
                    "recommended": True,
                    "spec_guide": "workflows/hybrid-v1-spec.md",
                },
                **(
                    {
                        "editorial_v1": {
                            "recommended": True,
                            "guide": EDITORIAL_GUIDE,
                            "ship_params_example": {"editorial_html_file": "body.html",
                                                    "editorial_data_file": "data.json",
                                                    "editorial_theme_tokens": {"primary": "#065F46"}},
                        },
                    } if editorial_recommended else {}
                ),
                "runtime_snippet": (
                    "优先 editorial-v1，凭证自动注入 window.__QB_CREDENTIALS__；表达不了走 hybrid-v1。"
                ),
                "engine_recommendation": {"recommended_engine": "hybrid-v1",
                                          "reason": "看板题型默认声明式"},
                **({"r6_component_hints": r6_hints} if r6_hints else {}),
            }
            if hybrid_recommended
            else {
                "runtime_snippet": RUNTIME_SNIPPET,
                "html_checklist": HTML_CHECKLIST,
                **({"engine_recommendation": {"recommended_engine": engine_choice["recommended_engine"],
                                              "reason": engine_choice["reason"],
                                              "html_guide": "guides/bespoke-page.md"}}
                   if deferred_page_creation else {}),
            }
        ),
        "next_action": next_action,
        **(
            {
                "best_practice_references": best_practice_references,
                "best_practice_note": "以上参考仅作版面结构与研究视角参考，须按当前任务真实数据创作，严禁照抄旧数据。",
            }
            if best_practice_references else {}
        )
    }
    # R4-M1（Bug C）：prepare 阶段即输出发布就绪度（ready/missing/remediation）；
    # 路由绑定通道的 readiness（如 CURRENT_LIVE_* 门禁）合并进同一结构，缺项在
    # 写 HTML 之前就告知，不让模型盲目写完 HTML 跑到发布关口才被拦死。
    if researched_static:
        # 公开来源静态档无实时就绪度概念：来源清单在 ship 阶段自动合成/校验。
        readiness = {"ready": True, "missing": [], "remediation": [],
                     "note": "公开来源静态档：先联网检索再写 HTML，来源区由 ship_bespoke 自动校验"}
    else:
        readiness = _publication_readiness(task, research_params, roles, ledger_result=ledger_result)
    route_readiness = (route_result or {}).get("publication_readiness") if route_result else None
    if isinstance(route_readiness, dict):
        route_error = str(route_readiness.get("error") or "").strip()
        if route_error and route_error not in readiness["missing"]:
            readiness = dict(readiness)
            readiness["missing"] = readiness["missing"] + [route_error]
            message = str(route_readiness.get("message") or route_readiness.get("instruction") or "").strip()
            if message:
                readiness["remediation"] = readiness["remediation"] + [message]
            readiness["ready"] = readiness["ready"] and route_readiness.get("ready") is not False
        readiness.update({key: value for key, value in route_readiness.items()
                          if key not in ("ready", "missing", "remediation")})
    result["publication_readiness"] = readiness
    resume = (route_result or {}).get("resume_action") if route_result else None
    if resume:
        result["next_action"] = resume if isinstance(resume, dict) and resume.get("command") else result["next_action"]
        result["research_note"] = "实时交付还需完成研究核验（research_status=complete + 审计证据）后才能 ship_bespoke 发布；凭证、页面与路由已就绪且可复用。"
    if skipped:
        result["skipped_receipts"] = skipped[:5]
    import soft_gates as SG
    if evidence["reused"]:
        SG.collect("RECEIPTS_AUTO_ASSEMBLED", "prepare_bespoke 复用同任务已验证收据，未重算公式包",
                   groups={"packages": len(packages), "grants": len(grants)})
    if deferred_page_creation:
        SG.collect("BESPOKE_DEFERRED_PAGE_CREATION",
                   "新建页未上传进度页；ship_bespoke 将在本地五视口通过后一次直出 v1 正式页")
    return SG.attach(_enforce_compact(_write_out_file(result, params, "out_file", "result_file")))


def _enforce_compact(result, budget=MAX_RESULT_BYTES):
    """Keep the prepare/ship JSON within the compact budget without lying.

    M4：credentials[*] 的 role_id/kind/id/signature/public_skill_endpoint/sample_columns
    永不裁剪——签名或 endpoint 被截断会让页面静默降级为快照。
    """
    try:
        encoded = json.dumps(result, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return result
    if len(encoded.encode("utf-8")) <= budget:
        return result
    trimmed = dict(result)
    credentials = trimmed.get("credentials")
    if isinstance(credentials, list):
        keep = ("role_id", "kind", "id", "signature", "public_skill_endpoint", "sample_columns")
        trimmed["credentials"] = [{key: item.get(key) for key in keep}
                                  for item in credentials if isinstance(item, dict)]
    checklist = trimmed.get("html_checklist")
    if isinstance(checklist, dict):
        trimmed["html_checklist"] = {"self_heal": checklist.get("self_heal"), "rank_table": checklist.get("rank_table")}
    for key in ("runtime_snippet", "skipped_receipts", "publication_readiness",
                "best_practice_references", "best_practice_note"):  # R5-v24：参考摘要属低优先级，先裁
        trimmed.pop(key, None)
    try:
        encoded = json.dumps(trimmed, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return trimmed
    if len(encoded.encode("utf-8")) > budget:
        # 最后手段：丢掉非核心的大体积字段（核心身份/凭证/路径/错误与下一步保留）。
        keep_keys = {"code", "error", "message", "step", "task_id", "turn_id", "page_id",
                     "public_url", "title", "plan_hash", "plan_revision", "target_scope",
                     "live_data_mode", "route_receipt_file", "context_file", "receipts_reused",
                     "credentials", "hybrid_v1", "editorial_v1", "deferred_page_creation",
                     "next_action", "compact_notice",
                     "r6_component_hints",
                     "published", "verified", "compiled_file", "version_no", "status",
                     "result_url", "progress_url", "one_shot_upload", "reply",
                     "smoke_problems", "verify_report_file"}
        for key in sorted(trimmed):
            if key in keep_keys:
                continue
            try:
                size = len(json.dumps(trimmed.get(key), ensure_ascii=False, default=str).encode("utf-8"))
            except (TypeError, ValueError):
                size = 0
            if size > 200:
                trimmed.pop(key, None)
    trimmed["compact_notice"] = "结果超预算，已裁剪清单与示例片段；credentials 关键字段（含签名/endpoint）保持完整。"
    return trimmed


def _record_ship_failure(task, page_id, code):
    path = C.task_temp_path(task, FAILURE_FILE)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    key = str(page_id or "unknown")
    entry = data.get(key) if isinstance(data.get(key), dict) else {}
    entry["count"] = int(entry.get("count") or 0) + 1
    entry["last_code"] = code
    entry["updated_at"] = _now()
    data[key] = entry
    try:
        EP.atomic_json(path, data)
    except (OSError, ValueError):
        pass
    return entry["count"]


def _reset_ship_failures(task, page_id):
    path = C.task_temp_path(task, FAILURE_FILE)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and str(page_id) in data:
            data.pop(str(page_id), None)
            EP.atomic_json(path, data)
    except (OSError, ValueError, TypeError):
        pass


def _record_verified_html(task, build_context, compiled_path):
    """R4-M1：本地五视口验收通过的完整编译 HTML 登记进 build context。

    always_deliver 触发时据此复用完整页生成 Level 1 verified_snapshot 静态快照，
    绝不丢弃已过检完整页退化成极简骨架页。登记失败静默（不影响 ship 主链）。
    """
    try:
        import hashlib
        path = Path(compiled_path)
        raw = path.read_bytes()
        if not raw:
            return build_context
        # 独立副本避免后续重试覆写 compiled.html 导致 always_deliver Level 1 sha256 失配。
        snapshot_copy = path.parent / "verified-snapshot-source.html"
        snapshot_copy.write_bytes(raw)
        record = {"file": str(snapshot_copy),
                  "sha256": hashlib.sha256(raw).hexdigest(),
                  "verified_at": _now(),
                  "verify_profile": "verify_page code=0"}
        return update_build_context_identity(task, build_context, verified_html=record)
    except (OSError, ValueError, TypeError):
        return build_context


def _record_last_compiled(task, build_context, compiled_path):
    """登记最近一次编译成功的完整 HTML（未必过五视口），供 always_deliver 兜底复用。

    五视口细节微调耗尽预算进入 always_deliver 时，build_context 的 verified_html
    不存在（verify_page 未跑过 code=0），但本地已有无编译错误的完整业务页；
    登记后 always_deliver 可复用它做静态保底，不再退化成空骨架页。失败静默。
    """
    try:
        import hashlib
        path = Path(compiled_path)
        raw = path.read_bytes()
        if not raw:
            return build_context
        record = {"file": str(path), "sha256": hashlib.sha256(raw).hexdigest(),
                  "compiled_at": _now()}
        return update_build_context_identity(task, build_context, last_compiled_html=record)
    except (OSError, ValueError, TypeError):
        return build_context


def update_build_context_identity(task, build_context, **fields):
    """R3-A Fix 4：把关键身份字段原子合并回 bespoke-build-context.json。

    ship 直出拿到 page_id/public_url、计划冻结与路由绑定完成后必须立刻写回，避免
    后续重试或 always_deliver 丢掉 page_id 在公网留下孤儿页。合并失败不影响主流程，
    返回原 context；deferred_page_creation=False 是合法更新值（False is not None）。
    """
    if not isinstance(build_context, dict):
        return build_context
    merged = dict(build_context)
    merged.update({key: value for key, value in fields.items() if value is not None})
    merged["updated_at"] = _now()
    try:
        EP.atomic_json(C.task_temp_path(task, CONTEXT_FILE, create_parent=True), merged)
    except (OSError, ValueError, TypeError):
        return build_context
    return merged


def read_build_context(task):
    """读取任务的 bespoke-build-context.json；缺失或损坏返回 None（供 always_deliver 复用）。"""
    try:
        context = json.loads(
            C.task_temp_path(task, CONTEXT_FILE).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        return None
    return context if isinstance(context, dict) else None


def _problem_codes(entries):
    """Extract known standard problem codes, tolerating uppercase DOM ids or
    selectors in the same line. Prefer every token that is a documented fix
    hint or starts with a known code prefix; fall back to the last uppercase
    token only when a line matches none of them."""
    codes = []
    for entry in entries or []:
        found = re.findall(r"[A-Z][A-Z0-9_]{4,}", str(entry or ""))
        known = [token for token in found
                 if token in VERIFY_FIX_HINTS or token.startswith(KNOWN_PROBLEM_CODE_PREFIXES)]
        picked = known or found[-1:]
        for code in picked:
            if code not in codes:
                codes.append(code)
    return codes


def _hints_for(codes):
    return {code: VERIFY_FIX_HINTS[code] for code in codes if code in VERIFY_FIX_HINTS}


def _ship_verify_failure(task, turn, page_id, verify, compiled_file, params):
    raw_problems = verify.get("problems") or []
    # 完整回传上限 32 条；超过时用 problems_total/problems_truncated 标注总量，
    # 保证 mobile390 首屏设计项和 mobile320 图表错误不被静默截断。
    problems = [_compact_text(str(item), 200) for item in raw_problems[:32]]
    codes = _problem_codes(problems)
    warnings_summary = verify.get("warnings_summary") if isinstance(verify.get("warnings_summary"), list) else []
    attempts = _record_ship_failure(task, page_id, verify.get("code"))
    out = {
        "code": 1,
        "step": "ship_bespoke",
        "error": "BESPOKE_VERIFY_FAILED",
        "message": "本地五视口验收未通过；按 problems 逐项修复 HTML 后重跑 ship_bespoke。",
        "task_id": task, "page_id": page_id,
        "compiled_file": compiled_file,
        "problems": problems,
        "problems_total": len(raw_problems),
        "fix_hints": _hints_for(codes),
        "warnings_summary": warnings_summary[:8],
        "verify_report_file": str(verify.get("report_file") or ""),
        "verification_profile": str(verify.get("verification_profile") or "self-built"),
        "attempt": attempts, "attempts_allowed": 3,
        "fix_hint": "每次修复聚焦 problems 里的具体项；这是第 %d 次失败，最多再修复 %d 次。" % (
            attempts, max(0, 3 - attempts)),
    }
    if len(raw_problems) > 32:
        out["problems_truncated"] = len(raw_problems) - 32
    if attempts >= 3 and params.get("allow_fallback", True):
        out["fallback_exit"] = {
            "command": "always_deliver",
            "params": {"task_id": task, "page_id": str(page_id or ""), "turn_id": turn},
            "instruction": "三次验收未过且允许降级：调用 always_deliver 在同一链接保底交付（或 recover_delivery 恢复最近良好版本），不要第四次盲改重试。",
            "alt_command": "recover_delivery",
            "alt_params": {"task_id": task, "page_id": str(page_id or "")},
        }
    import soft_gates as SG
    return SG.attach(out)


def _build_reply_deliverable(task, turn, published, title=""):
    """Reply skeleton / validated reply from the sealed reply-validate.json."""
    try:
        import finish_research_delivery as FRD
        try:
            plan = EP.load(task)
        except EP.PlanError:
            plan = None
        page_id = str(published.get("page_id") or "")
        if plan is not None:
            finished = FRD._finish_verified_reply(task, turn, plan, DS.load(task, page_id))
            if isinstance(finished, dict) and finished.get("code") == 0:
                return {"mode": "validated_markdown", "validated_markdown": finished["validated_markdown"],
                        "final_reply_instruction": FINAL_REPLY_INSTRUCTION}
        params_file = published.get("reply_validation_params_file")
        if not params_file:
            return {"mode": "unavailable", "message": "发布结果未封存回复校验参数；回复按交付合同手工整理。"}
        validator = json.loads(Path(params_file).read_text(encoding="utf-8"))
        contract_bytes = Path(str(validator.get("contract_file") or "")).read_bytes()
        contract = json.loads(contract_bytes.decode("utf-8"))
        contract = contract.get("agent_reply_contract") or contract
        if plan is not None:
            import always_deliver as AD
            live_mode = published.get("live_data_mode") or contract.get("delivery_data_mode")
            draft = AD.contract_reply(plan, contract, live_mode)
        else:
            url = str(contract.get("public_url") or "")
            draft = (f"**{contract.get('page_title') or title or '研究活页'}**\n\n"
                     f"公开链接：[{url}]({url})\n\n"
                     "（补齐核心结论、模块说明与能力边界后运行校验，再原样发送）")
        draft_file = str(validator.get("draft_file") or "")
        if draft_file:
            Path(draft_file).write_text(draft, encoding="utf-8", newline="\n")
        action = FRD.reply_validation_action(task, turn, plan, DS.load(task, page_id)) if plan is not None else None
        if not action:
            action = {"command": "validate_agent_reply",
                      "params_file": str(params_file),
                      "instruction": "读取封存合同与 reply-draft.md，按真实数据补齐后运行 python scripts/validate_agent_reply.py @%s；"
                                     "valid=true 后把 validated_markdown 原文作为最终回复发送，第一行必须是业务标题或正文，"
                                     "不得在任何位置附加校验状态、发布状态或交付说明等元话术。" % Path(params_file).as_posix()}
        return {"mode": "reply_draft_file", "reply_draft_file": draft_file,
                "reply_validation_params_file": str(params_file),
                "next_action": action,
                "message": "已按封存合同生成回复骨架；补齐真实数据后校验发送。"}
    except (OSError, ValueError, TypeError, KeyError, EP.PlanError) as exc:
        return {"mode": "unavailable", "message": _compact_text(f"回复骨架生成失败: {exc}", 200)}


# ── R4-M1 (H2/轨道4)：首答后轻量 page_followup 直出（QBV_R4_LIGHT_FOLLOWUP，默认 1）──
_LIGHT_FOLLOWUP_MAX_CHARS = 600
_LIVE_PAGE_UPGRADE_HINT = "若效果不满意，页面可进一步升级"
_DATA_MODE_LINK_LABEL = {
    "verified_snapshot": "可分享静态研究页",
    "mixed": "可分享活页（部分实时、部分静态）",
    "static_content_only": "策略与核验方法研究页",
    "researched_static": "可分享研究静态页（公开来源）",
}


def light_followup_enabled():
    """Feature flag；默认开启，设 QBV_R4_LIGHT_FOLLOWUP=0/false/off/no 一键回退。"""
    return os.environ.get("QBV_R4_LIGHT_FOLLOWUP", "1").strip().lower() not in ("0", "false", "off", "no")


def is_first_answer_followup(params, build_context, contract=None):
    """本轮是否属于「业务首答后的建页收尾」：page_followup 或已有首答上下文。"""
    for source in (params, build_context):
        if not isinstance(source, dict):
            continue
        if str(source.get("reply_mode") or "").strip() == "page_followup":
            return True
        if source.get("first_answer_delivered") is True:
            return True
    if isinstance(contract, dict) and contract.get("reply_mode") == "page_followup_v1":
        return True
    return False


def _light_followup_note(live_mode, data_date):
    mode = str(live_mode or "live")
    if mode in ("verified_snapshot", "researched_static"):
        date_part = f"（数据截至 {data_date}）" if data_date else ""
        return f"页面为收盘后静态口径{date_part}，打开即可查看，盘中变化不会自动更新。"
    if mode == "static_content_only":
        return "页面为静态内容页，展示本轮已核验的研究内容，不含实时行情。"
    return "页面为实时活页：打开后按最新数据自动刷新。"


def compose_light_followup(contract, *, title="", user_query="", modules=None,
                           live_mode="live", data_date="", url=""):
    """组装 ≤600 字的 page_followup 交付文案（一句话结论/导览 + 模块列表 + 链接 + 口径）。

    纯函数：输入 contract（取 public_url / label / page_id 要求），输出 markdown 草稿。
    不做任何校验——调用方负责用 validate_agent_reply 校验后再采用。
    """
    url = str(url or (contract or {}).get("public_url") or "").strip()
    if not url:
        return None
    contract = contract if isinstance(contract, dict) else {}
    label = str(contract.get("delivery_link_label") or "").strip() or \
        _DATA_MODE_LINK_LABEL.get(str(contract.get("delivery_data_mode") or live_mode or ""),
                                  "可分享实时活页")
    query = str(user_query or "").strip()
    lead = (f"已按「{query[:40]}」完成分析并生成交互活页：核心结论与明细可在页面查看。"
            if query else
            "分析已完成并生成交互活页：核心结论与明细可在页面查看。")
    parts = []
    if title:
        parts.append(f"**{title}**")
    parts.append(lead)
    cleaned_modules = [str(item).strip()[:24] for item in (modules or []) if str(item).strip()]
    if cleaned_modules:
        parts.append("核心模块：" + "、".join(cleaned_modules[:8]))
    parts.append(_light_followup_note(live_mode, data_date))
    page_id = str(contract.get("page_id") or "").strip()
    if contract.get("require_page_id_in_reply") is True and page_id:
        parts.append(f"页面编号：{page_id}")
    # 公开链接必须是自然的最终 Markdown 块：链接行 + 升级提示行（单换行紧邻）。
    link_block = f"{label}：[{url}]({url})\n{_LIVE_PAGE_UPGRADE_HINT}"
    body = "\n\n".join(p for p in parts if p)
    draft = f"{body}\n\n{link_block}" if body else link_block
    if len(draft) > _LIGHT_FOLLOWUP_MAX_CHARS:
        return None  # 超预算宁可不直出，也不截断链接或口径说明
    return draft


def _load_sealed_contract(published):
    """Read the sealed reply contract from the publish result (same as reply skeleton)."""
    params_file = published.get("reply_validation_params_file") if isinstance(published, dict) else None
    if not params_file:
        return None
    try:
        validator = json.loads(Path(params_file).read_text(encoding="utf-8"))
        contract_bytes = Path(str(validator.get("contract_file") or "")).read_bytes()
        contract = json.loads(contract_bytes.decode("utf-8"))
        return contract.get("agent_reply_contract") or contract
    except (OSError, ValueError, TypeError):
        return None


def _light_followup_deliverable(params, build_context, published, fallback_reply):
    """首答后收尾：默认组装精简 page_followup 文案，进程内校验通过后直接返回
    validated_markdown，避免模型再花 30–60 秒重写 2,800 字重复报告。

    校验未通过（模板要求完整章节等）则静默回退到原回复骨架，绝不降级交付质量。
    """
    if not light_followup_enabled():
        return fallback_reply
    contract = _load_sealed_contract(published)
    if not isinstance(contract, dict):
        return fallback_reply
    if not is_first_answer_followup(params, build_context, contract):
        return fallback_reply
    try:
        from validate_agent_reply import validate_reply
        draft = compose_light_followup(
            contract,
            title=str(params.get("title") or build_context.get("title") or ""),
            user_query=str(params.get("user_query") or build_context.get("user_query") or ""),
            modules=params.get("modules") or build_context.get("modules"),
            live_mode=str(published.get("live_data_mode") or build_context.get("live_data_mode") or "live"),
            data_date=str(params.get("data_date") or build_context.get("data_date") or ""),
            url=str(published.get("public_url") or contract.get("public_url") or ""),
        )
        if not draft:
            return fallback_reply
        checked = validate_reply(contract, draft)
        if checked.get("valid") is True and checked.get("validated_markdown"):
            return {"mode": "validated_markdown",
                    "validated_markdown": checked["validated_markdown"],
                    "final_reply_instruction": FINAL_REPLY_INSTRUCTION,
                    "light_followup": True}
        return {**fallback_reply, "light_followup_skipped":
                _compact_text("; ".join(item.get("code", "") for item in checked.get("errors") or []) or "invalid", 200)}
    except (OSError, ValueError, TypeError, KeyError, EP.PlanError):
        return fallback_reply


def _ship_compile(task, params, build_context, title):
    """Compile the source HTML with credential bootstrap + expected title wired in."""
    import compile_bespoke_page as CCP
    compiled_path = C.task_temp_path(task, COMPILED_SUBDIR + "/compiled.html", create_parent=True)
    compile_params = {"template": str(params.get("html_file") or ""), "out_file": str(compiled_path), "task_id": task}
    if title:
        compile_params["expected_title"] = title
    credentials = build_context.get("credentials")
    if isinstance(credentials, list) and credentials:
        compile_params["credentials"] = credentials
    if params.get("asset_info") is not None:
        compile_params["asset_info"] = params["asset_info"]
    try:
        return CCP.cmd_compile(compile_params), compiled_path
    except (ValueError, OSError) as exc:
        return {"code": 1, "problems": [str(exc)]}, compiled_path


def _ship_deferred(params, task, turn, title, compiled_path, build_context, compiled, live_mode,
                   skip_local_verify=False, sources_manifest_file=""):
    """M1 deferred 直出：本地五视口（唯一一次）→ 一次 upload 直出 v1 → 计划冻结 →
    路由绑定 → 公网 2 视口验收 → mark_verified → 回复封存。本地验收失败时远端 0 写入。

    新建页全程只调用 1 次 /skill/uploadStaticPage（v1 正式页），绝不先写进度页再覆盖成 v2。
    R5 hybrid-v1：skip_local_verify=True（QBV_HYBRID_SKIP_LOCAL_VERIFY=1 且纯声明式页
    已过 <50ms 静态门禁）时跳过本地重型 Playwright，但仍执行 _record_verified_html，
    且公网同步冒烟 _public_smoke_with_retry 绝不跳过。
    researched_static：upload 带自动合成的 sources_manifest_file + market_data_required
    =False、asset 留空；计划冻结后登记 researched_static_plan_hash 授权，公网验收通过
    后补写 degraded_live_fallback（delivery_state + publication_receipt）。
    """
    if skip_local_verify:
        verify = {"code": 0, "verification_profile": "hybrid-v1-static-gate",
                  "problems": [], "warnings": [], "skipped_local_playwright": True}
    else:
        verify_timeout = int(os.environ.get("QBV_BESPOKE_VERIFY_TIMEOUT", "300") or "300")
        verify = SP._run_page_verifier(str(compiled_path), "self-built", expected_title=title or None,
                                       timeout_sec=verify_timeout,
                                       **({"require_live_data": True} if live_mode in ("live", "mixed") else {}))
    if not (isinstance(verify, dict) and verify.get("code") == 0):
        # 本地验收未过：远端 0 写入、0 脏页。
        return _ship_verify_failure(task, turn, "", verify if isinstance(verify, dict) else {},
                                    str(compiled_path), params)
    # R4-M1：完整编译页已通过本地五视口验收 → 登记 build context；
    # 后续任何 always_deliver 触发都优先复用该完整页做静态快照。
    build_context = _record_verified_html(task, build_context, compiled_path)

    roles = build_context.get("runtime_roles") if isinstance(build_context.get("runtime_roles"), list) else []
    scope = build_context.get("target_scope") if isinstance(build_context.get("target_scope"), dict) else {}
    upload_params = {
        "task_id": task, "turn_id": turn,
        "html_file": str(compiled_path),
        **({"title": title} if title else {}),
        "live_data_mode": live_mode,
        "_deferred_route_binding": SP._DEFERRED_ROUTE_BINDING_SENTINEL,
    }
    # 官网预设风格（QB_HOST_PAGE_STYLE / page_style）：安全透传，保证下游
    # _page_style_error 的 selected_style 候选门禁与编译产物标记一致、不丢风格。
    for key in ("page_style", "page_style_override"):
        value = str(params.get(key) or "").strip()
        if value:
            upload_params[key] = value
    if live_mode == "researched_static":
        # 公开来源静态直出：无实时合同；asset 留空（范围语义在 target_scope），
        # 来源清单由 ship 阶段自动合成后随 upload 登记。
        upload_params["market_data_required"] = False
        if sources_manifest_file:
            upload_params["sources_manifest_file"] = sources_manifest_file
    if roles:
        upload_params.update({
            "require_live_data": True,
            "target_scope": scope,
            "validation_receipt_files": build_context.get("validation_receipt_files") or [],
            "grant_validation_receipt_files": build_context.get("grant_validation_receipt_files") or [],
        })
    for key in ("research_status", "delivery_kind", "asset", "user_query"):
        if live_mode == "researched_static" and key == "asset":
            continue  # researched_static 不得携带 asset 合同
        value = build_context.get(key) or params.get(key)
        if value:
            upload_params[key] = value
    research_keys = ("research_contract", "research_checks")
    for key in research_keys:
        if build_context.get(key) is not None:
            upload_params[key] = build_context[key]
    uploaded = SP.cmd_upload(upload_params)
    if not (isinstance(uploaded, dict) and uploaded.get("code") == 0):
        attempts = _record_ship_failure(task, "", uploaded.get("code"))
        import soft_gates as SG
        return SG.attach({
            "code": 1, "step": "ship_bespoke", "error": "BESPOKE_UPLOAD_FAILED",
            "message": "本地验收已通过，但正式页 v1 一次直出未完成（未创建任何页面，远端 0 写入）；按 upload.error 修正后重跑 ship_bespoke。",
            "task_id": task, "page_id": "",
            "upload": {key: uploaded.get(key) for key in
                       ("error", "message", "next_action", "failure_summary", "recoverable", "terminal") if uploaded.get(key)},
            "attempt": attempts, "attempts_allowed": 3,
        })
    page_id = str(uploaded.get("page_id") or "")
    public_url = str(uploaded.get("url") or uploaded.get("public_url") or "")
    if not page_id or not public_url:
        return _failure("BESPOKE_UPLOAD_RECEIPT_INVALID",
                        "正式页 v1 上传响应缺少 page_id 或公开链接；不要重复上传，先 delivery_status 核对。",
                        task_id=task)
    # R3-A Fix 4（M03）：页面身份先落盘——即便后续计划冻结/路由绑定失败，重试与
    # always_deliver 也不会丢 page_id 在公网留下孤儿页。
    build_context = update_build_context_identity(task, build_context, page_id=page_id,
                                                  public_url=public_url,
                                                  deferred_page_creation=False)

    # 计划冻结：direct-upload 登记已按 target_scope 建立计划；这里补齐 runtime_roles
    # 与研究证据（一次 revision bump），随后绑定实时路由。
    try:
        plan = EP.load(task)
    except EP.PlanError as exc:
        return exc.as_dict()
    # snapshot_roles=[]：bespoke 自建页的快照数据由 spec.snapshots / 验证收据承载，
    # 不依赖计划级快照角色；显式清空可防止跨轮次遗留的 snapshot_roles 与本轮
    # live/static 发布声明撞 PLAN_DATA_MODE_CONFLICT（页面含已冻结数据）。
    # researched_static：保留 direct-upload 登记计划上的实时意图（本轮降级授权
    # 链依赖它写 degraded_live_fallback，export 才不会吞掉公开链接）。
    require_live = bool(roles)
    if live_mode == "researched_static":
        require_live = require_live or bool((plan or {}).get("require_live_data"))
    plan_params = {"task_id": task, "target_scope": scope, "runtime_roles": roles,
                   "snapshot_roles": [],
                   "require_live_data": require_live, "expected_revision": plan["revision"],
                   "revision_reason": "bespoke_deferred_ship"}
    for key in ("research_contract", "research_status", "research_checks", "delivery_kind"):
        value = build_context.get(key)
        if value is not None:
            plan_params[key] = value
    plan_result = SP.cmd_execution_plan(plan_params)
    if not (isinstance(plan_result, dict) and plan_result.get("code") == 0):
        if isinstance(plan_result, dict):
            plan_result.setdefault("fix_hint", "计划冻结失败先按 next_action 修正；页面 v1 已存在且不会被覆盖。")
        return plan_result
    plan = plan_result["execution_plan"]
    if live_mode == "researched_static" and plan.get("plan_hash"):
        # 计划冻结后立即登记 researched_static_plan_hash：首次上传（deferred 路由
        # 绑定）不被来源锁前置拦死，公网验收后的降级授权判定也以该 hash 为准。
        _arm_researched_recovery(task, plan["plan_hash"])
    researched_receipt_params = {}
    if live_mode == "researched_static" and sources_manifest_file:
        src_params = {"task_id": task, "sources_manifest_file": sources_manifest_file}
        sources_error = SP._validate_researched_sources(src_params, plan)
        if sources_error:
            return sources_error
        for key in ("researched_sources_file", "researched_sources_sha256"):
            if src_params.get(key):
                researched_receipt_params[key] = src_params[key]

    route_result = None
    route_receipt_file = ""
    if roles:
        route_result = SP.cmd_bind_runtime_route({"task_id": task, "turn_id": turn,
                                                  "page_id": page_id, "plan_hash": plan["plan_hash"]})
        if not (isinstance(route_result, dict) and route_result.get("code") == 0):
            if isinstance(route_result, dict):
                route_result.setdefault("fix_hint", ROUTE_BIND_FIX_HINT.get(str(route_result.get("error") or ""),
                                                                            "路由绑定失败按 error 与 next_action 修正；页面 v1 已存在。"))
            return route_result
        route_receipt_file = str(route_result.get("route_receipt_file") or "")
    # R3-A Fix 4：计划冻结 + 路由绑定完成后补写计划与路由身份（原子合并回 context）。
    build_context = update_build_context_identity(task, build_context, plan_hash=plan["plan_hash"],
                                                  plan_revision=plan["revision"],
                                                  route_receipt_file=route_receipt_file)

    # 公网 2 视口验收（require_live_data 时带实时取数证明）。
    smoke, smoke_attempts = SP._public_smoke_with_retry(
        public_url, expected_title=title or None,
        require_live_data=bool(roles and live_mode in ("live", "mixed")))
    stages = {"publish_final": uploaded, "public_smoke": smoke,
              "page_title": {"title": title, "code": 0} if title else None}
    confirm_params = {"task_id": task, "page_id": page_id, "title": title,
                      "live_data_mode": live_mode, "require_live_data": bool(roles)}
    verified, failure_kind = SP._confirm_public_publication(confirm_params, stages, uploaded)
    try:
        DS.mark_verified(plan, uploaded, complete=verified, failure_kind=failure_kind,
                         params=confirm_params)
    except EP.PlanError as exc:
        return exc.as_dict()
    if live_mode == "researched_static" and verified:
        # 授权降级出口：delivery_state + publication_receipt 双写 degraded_live_fallback，
        # export_delivery 不会把 succeeded 翻成 LIVE_REQUIREMENT_NOT_SATISFIED 吞链接。
        _mark_researched_degraded(task, page_id)
    result = {
        "code": 0 if verified else 1,
        "step": "ship_bespoke",
        "task_id": task, "page_id": page_id,
        "public_url": public_url,
        "result_url": public_url,
        "progress_url": public_url,
        "published": True,
        "verified": verified,
        "version_no": uploaded.get("version_no") if uploaded.get("version_no") is not None else uploaded.get("current_version_no"),
        "status": "succeeded" if verified else "public_verification_failed",
        "compiled_file": str(compiled_path),
        "compile_soft_warnings": (compiled.get("soft_warnings") or [])[:6],
        "live_data_mode": live_mode,
        "route_receipt_file": route_receipt_file,
        "one_shot_upload": True,
    }
    if smoke_attempts > 1:
        result["public_smoke_attempts"] = smoke_attempts
    if not verified:
        # R3-A Fix 4（M03）：公网验收失败必须暴露 public_smoke 的精简问题清单，
        # 调用方一眼看清失败原因，不必翻完整报告。
        result.update({
            "error": "BESPOKE_PUBLIC_VERIFY_FAILED",
            "failure_kind": failure_kind or "content",
            "smoke_problems": [_compact_text(str(item), 200)
                               for item in ((smoke.get("problems") if isinstance(smoke, dict) else None) or [])[:8]],
            "message": "正式页 v1 已直出，但公网验收未通过；不要重复上传，按 next_action 复验或修复。",
            "next_action": {"command": "verify_published",
                            "params": {"task_id": task, "page_id": page_id},
                            "instruction": "只复验已写入页面，不改计划、不重新发布。"},
        })
        report_file = str(smoke.get("report_file") or "") if isinstance(smoke, dict) else ""
        if report_file:
            result["verify_report_file"] = report_file
        import soft_gates as SG
        return SG.attach(_enforce_compact(result))

    # R3-A Fix（M02）：deferred 直出的 upload 契约默认非 terminal；公网验收通过后
    # 显式置 terminal=True，_write_agent_reply_artifacts 才能持久化最终回复合同
    # （否则已通过公网验收的页会被 ValueError 翻成 code=1, verified=False）。
    if isinstance(uploaded.get("agent_reply_contract"), dict):
        uploaded = {**uploaded,
                    "agent_reply_contract": {**uploaded["agent_reply_contract"], "terminal": True}}
        stages["publish_final"] = uploaded
    finalize_params = {"task_id": task, "page_id": page_id, "title": title, "live_data_mode": live_mode}
    if live_mode == "researched_static":
        finalize_params.update({
            "research_status": plan.get("research_status") or "partial",
            "delivery_kind": plan.get("delivery_kind") or "partial_research",
            **researched_receipt_params,
        })
    result = SP._finalize_public_publication(finalize_params, stages, result, public_url, verified)
    if result.get("code") == 0:
        _reset_ship_failures(task, page_id)
    reply = _build_reply_deliverable(task, turn, {**result, "page_id": page_id}, title)
    reply = _light_followup_deliverable(params, build_context, {**result, "page_id": page_id}, reply)
    result["reply"] = reply
    result.setdefault("next_action", {
        "command": "deliver_reply",
        "instruction": "最终回复直接使用 reply.validated_markdown 原文（或按 reply.next_action 校验后发送）：" + FINAL_REPLY_INSTRUCTION,
    })
    import soft_gates as SG
    return SG.attach(_enforce_compact(result))


def ship(params):
    """ship_bespoke：编译（占位符自愈）→ [deferred] 一次直出 v1 / [原位] publish_verified
    （本地五视口验收仅 1 次，由 publish_verified 内部执行）→ 回复骨架。"""
    if not enabled():
        return _failure("BESPOKE_PIPELINE_DISABLED", "两步流水线已关闭（QBV_BESPOKE_PIPELINE_ENABLED=0）。",
                        next_action={"command": "publish_verified", "instruction": "沿用 publish_verified / publish_workflow 分步发布。"})
    params = dict(params or {})
    context = C.current_trace_context()
    task = str(params.get("task_id") or context.get("task_id") or "").strip()
    if not task:
        return _failure("TASK_ID_REQUIRED", "ship_bespoke 需要 task_id（缺省继承当前 trace 上下文）")
    turn = str(params.get("turn_id") or context.get("turn_id") or "").strip()
    C.configure_trace_context({"task_id": task, "turn_id": turn} if turn else {"task_id": task})

    context_file = str(params.get("context_file") or "").strip() or str(C.task_temp_path(task, CONTEXT_FILE))
    build_context = _read_receipt(context_file)
    if not isinstance(build_context, dict) or build_context.get("version") != CONTEXT_VERSION:
        return _failure("BESPOKE_CONTEXT_REQUIRED", "缺少 bespoke-build-context.json；先运行 prepare_bespoke。",
                        context_file=context_file,
                        next_action={"command": "prepare_bespoke",
                                     "params": {"task_id": task, "title": "<最终业务标题>"},
                                     "instruction": "先 prepare_bespoke 准备凭证与路由记录（deferred 直出无进度页），再 ship_bespoke。"})
    deferred_creation = build_context.get("deferred_page_creation") is True
    page_id = str(params.get("page_id") or build_context.get("page_id") or "").strip()
    if not page_id and not deferred_creation:
        return _failure("PAGE_ID_REQUIRED", "ship_bespoke 需要 page_id（context 或参数提供）")
    # R5 hybrid-v1：spec_file 通道（校验 → SSR 编译 → 直出；失败 2 次自动回退 legacy）。
    spec_file = str(params.get("spec_file") or "").strip()
    if spec_file:
        if not hybrid_enabled():
            if not str(params.get("html_file") or "").strip():
                return _failure(
                    "HYBRID_V1_DISABLED",
                    "hybrid-v1 通道已通过 QBV_HYBRID_V1_ENABLED=0 关闭，spec_file 被拒绝。",
                    fix_hint="改写 content.html 中间业务片段并传 html_file 走 legacy-html 通道交付。",
                    next_action={"command": "ship_bespoke",
                                 "params": {"html_file": "<content.html 路径>"},
                                 "instruction": "请传 html_file 走 legacy-html 通道交付。"})
            params.pop("spec_file", None)  # 同传 html_file 时静默走 legacy
        else:
            return _ship_hybrid(params, task, turn, build_context)
    # 路线A editorial-v1：editorial_html_file 通道（编辑部版式；优先于 spec_file/html_file）。
    editorial_html = str(params.get("editorial_html_file") or "").strip()
    if editorial_html:
        if not editorial_enabled():
            if not str(params.get("html_file") or "").strip():
                return _failure(
                    "EDITORIAL_V1_DISABLED",
                    "editorial-v1 通道已通过 QBV_EDITORIAL_V1_ENABLED=0 关闭，editorial_html_file 被拒绝。",
                    fix_hint="改写 content.html 中间业务片段并传 html_file 走 legacy-html 通道交付。",
                    next_action={"command": "ship_bespoke",
                                 "params": {"html_file": "<content.html 路径>"},
                                 "instruction": "请传 html_file 走 legacy-html 通道交付。"})
            params.pop("editorial_html_file", None)  # 同传 html_file 时静默走 legacy
        else:
            return _ship_editorial(params, task, turn, build_context)
    html_file = str(params.get("html_file") or "").strip()
    if not html_file:
        return _failure("HTML_FILE_REQUIRED", "ship_bespoke 需要 html_file（未编译的 content.html 片段或已编译 HTML）",
                        fix_hint="把最终业务内容写盘后传路径；新建页只需写中间业务片段，固定外框自动接管页头/页尾/内核/凭证。")
    # R3-A Fix 1：工作区相对路径优先按 cwd 解析，其次回退 skill 根；解析成绝对路径
    # 传给编译器，避免 _resolve 无条件拼 C.SKILL_ROOT 导致 FileNotFoundError 白烧失败计数。
    if Path(html_file).is_file():
        html_file = str(Path(html_file).resolve())
    elif (Path(C.SKILL_ROOT) / html_file).is_file():
        html_file = str((Path(C.SKILL_ROOT) / html_file).resolve())
    else:
        # 缺失文件是参数问题，不是验收失败：不记 ship 失败计数。
        return _failure("HTML_FILE_MISSING", f"html_file 不存在（按 cwd 与 skill 根均未找到）: {html_file}")
    params["html_file"] = html_file  # 绝对路径写回 params，供 _ship_compile 使用
    title = str(params.get("title") or build_context.get("title") or "").strip()

    compiled, compiled_path = _ship_compile(task, params, build_context, title)
    if not (isinstance(compiled, dict) and compiled.get("code") == 0):
        problems = [_compact_text(str(item), 200) for item in (compiled.get("problems") or [])[:8]]
        _record_ship_failure(task, page_id, compiled.get("code"))
        return {
            "code": 1, "step": "ship_bespoke", "error": "BESPOKE_COMPILE_FAILED",
            "message": "编译未通过；按 problems 修正源 HTML 后重跑 ship_bespoke。",
            "task_id": task, "page_id": page_id,
            "problems": problems,
            "fix_hints": _hints_for(_problem_codes(problems)),
            "source_file": html_file,
            "fix_hint": "编译错误是源 HTML 的结构性问题（占位符重复/外部脚本/资产信息占位符/标题失配），修正一次即可，不要盲改重试。",
        }

    live_mode = str(build_context.get("live_data_mode") or "live")
    roles = build_context.get("runtime_roles") if isinstance(build_context.get("runtime_roles"), list) else []
    # 登记最近一次编译成功的完整 HTML（未必过五视口），always_deliver 兜底复用候选。
    _record_last_compiled(task, build_context, compiled_path)
    # researched_static：编译产物 LIVE 角标归一为 SNAPSHOT、残留实时凭证拒绝；
    # 公开来源清单自动合成（params.sources → HTML data-qb-sources）。
    sources_manifest_file = ""
    if live_mode == "researched_static":
        # 声明式引擎（hybrid/editorial）的编译产物即最终文档：不做源文件归一化。
        declarative_engine = bool(params.get("_hybrid_render_engine") or params.get("_editorial_render_engine"))
        user_source = "" if declarative_engine else html_file
        normalize_error = _normalize_researched_static_document(compiled_path, source_path=user_source)
        if normalize_error:
            return _failure("RESEARCHED_STATIC_ARTIFACT_INVALID", normalize_error, task_id=task)
        try:
            compiled_html = Path(compiled_path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            compiled_html = ""
        sources_manifest_file = _auto_researched_sources_manifest(task, params, compiled_html)
        if not sources_manifest_file:
            return _failure(
                "RESEARCHED_SOURCES_AUTO_REQUIRED",
                "researched_static 发布需要公开来源清单：在 HTML 内补 <section data-qb-sources> 区块"
                "（每条含 https:// 链接与 YYYY-MM-DD 发布日期），或在 ship_bespoke 传 "
                "sources:[{title,url,publisher,published_at,supports}] 数组，或直接传 sources_manifest_file。",
                task_id=task,
                fix_hint="来源条目缺发布日期时可统一补今天之前的 YYYY-MM-DD；查无实据的数字直接删除，不要编造来源。",
            )
        # 远端 0 写入前置门禁：在 deferred cmd_upload / publish_verified 触网之前先完成
        # 来源清单路径/格式/无密钥校验，并在 HTML 缺 data-qb-sources 时按已校验清单补齐。
        pre_src_params = {"task_id": task, "sources_manifest_file": sources_manifest_file}
        pre_sources_error = SP._validate_researched_sources(pre_src_params, None)
        if pre_sources_error:
            return pre_sources_error
        if "data-qb-sources" not in compiled_html:
            try:
                import always_deliver as AD
                receipt_data = json.loads(Path(pre_src_params["researched_sources_file"]).read_text(encoding="utf-8"))
                injected = AD._inject_researched_sources(compiled_html, receipt_data.get("sources") or [])
                if "data-qb-sources" in injected:
                    Path(compiled_path).write_text(injected, encoding="utf-8", newline="")
                    compiled_html = injected
            except (OSError, ValueError, KeyError):
                pass
        if "data-qb-sources" not in compiled_html:
            return _failure(
                "RESEARCHED_SOURCES_SECTION_REQUIRED",
                "researched_static 页面必须包含 data-qb-sources 公开来源汇总区，逐条列来源与发布日期",
                task_id=task,
            )
    if deferred_creation and not page_id:
        skip_local = bool(params.get("_hybrid_render_engine")) and hybrid_skip_local_verify() \
            and params.get("_hybrid_render_engine") == "hybrid-v1"
        return _write_out_file(
            _ship_deferred(params, task, turn, title, compiled_path, build_context, compiled, live_mode,
                           skip_local_verify=skip_local, sources_manifest_file=sources_manifest_file),
            params, "result_file", "out_file")

    # M3：不再前置单独跑一遍本地五视口；验收由 cmd_publish_verified 内部在写 OSS 前
    # 唯一执行一次（带 managed_policy + require_live_data + expected_title）。
    try:
        plan = EP.load(task)
    except EP.PlanError as exc:
        return exc.as_dict()
    scope = build_context.get("target_scope") if isinstance(build_context.get("target_scope"), dict) else {}
    publish_params = {
        "task_id": task, "page_id": page_id,
        "html_file": str(compiled_path),
        **({"title": title} if title else {}),
        **({"plan_hash": plan["plan_hash"]} if plan else {}),
        "_via_publish_workflow": SP._VIA_PUBLISH_WORKFLOW_SENTINEL,
    }
    # 官网预设风格（QB_HOST_PAGE_STYLE / page_style）：安全透传给 publish_verified。
    for key in ("page_style", "page_style_override"):
        value = str(params.get(key) or "").strip()
        if value:
            publish_params[key] = value
    # 同轮原位更新：显式透传并发基线，避免第二次 ship 撞自己造出的 VERSION_CHANGED。
    expected_version_id = str(params.get("expected_current_version_id") or "").strip()
    if expected_version_id:
        publish_params["expected_current_version_id"] = expected_version_id
    # description 透传：避免远端缺摘要时从分享壳隐藏进度抽屉抽错文案。
    description = str(params.get("description") or "").strip()
    if description:
        publish_params["description"] = description
    # 发布前的远端版本状态决定 version_no 兜底口径：本任务此前已有已确认写入/
    # last_good_version 即为原位更新，缺版本号时绝不假报 1。
    try:
        prior_delivery = DS.load(task, page_id)
    except EP.PlanError:
        prior_delivery = {}
    first_own_version = not (prior_delivery.get("last_good_version")
                             or ((prior_delivery.get("last_write") or {}).get("remote")))
    if roles:
        publish_params.update({
            "live_data_mode": live_mode,
            **({"route_receipt_file": build_context.get("route_receipt_file")} if build_context.get("route_receipt_file") else {}),
            **({"validation_receipt_files": build_context.get("validation_receipt_files")} if build_context.get("validation_receipt_files") else {}),
            **({"grant_validation_receipt_files": build_context.get("grant_validation_receipt_files")} if build_context.get("grant_validation_receipt_files") else {}),
            **({"asset": scope.get("asset") or build_context.get("asset")} if (scope.get("asset") or build_context.get("asset")) else {}),
        })
    elif live_mode == "researched_static":
        # 原位 researched_static 发布：恢复链来源锁已在 prepare 计划冻结时登记；
        # 不带 asset/实时收据，来源清单随发布参数交给 _validate_researched_sources。
        publish_params["live_data_mode"] = "researched_static"
        publish_params["market_data_required"] = False
        if sources_manifest_file:
            publish_params["sources_manifest_file"] = sources_manifest_file
        for key in ("research_status", "delivery_kind"):
            value = build_context.get(key)
            if value:
                publish_params[key] = value
    else:
        publish_params["live_data_mode"] = "static_content_only"
    published = SP.cmd_publish_verified(publish_params)
    if not (isinstance(published, dict) and published.get("code") == 0):
        local = (published.get("stages") or {}).get("local_browser") if isinstance(published.get("stages"), dict) else None
        if isinstance(local, dict) and local.get("code") not in (0, None):
            # M3：本地五视口失败 → 提取 problems/fix_hints/warnings/report 走原失败通道；
            # publish_verified 未写 OSS，远端 0 写入。
            return _ship_verify_failure(task, turn, page_id, local, str(compiled_path), params)
        compact_published = SP._publish_verified_cli_result(published, task)
        attempts = _record_ship_failure(task, page_id, published.get("code"))
        out = {
            "code": 1, "step": "ship_bespoke", "error": "BESPOKE_PUBLISH_FAILED",
            "message": "本地验收通过但发布未完成；按 publish.error 与 next_action 处理。",
            "task_id": task, "page_id": page_id,
            "compiled_file": str(compiled_path),
            "publish": {key: compact_published.get(key) for key in
                        ("error", "message", "next_action", "failure_summary", "recoverable", "terminal") if compact_published.get(key)},
            "attempt": attempts, "attempts_allowed": 3,
        }
        if attempts >= 3 and params.get("allow_fallback", True):
            out["fallback_exit"] = {
                "command": "always_deliver",
                "params": {"task_id": task, "page_id": page_id, "turn_id": turn},
                "instruction": "三次 ship 失败且允许降级：always_deliver 在同一链接保底交付，或 recover_delivery 恢复最近良好版本。",
            }
        import soft_gates as SG
        return SG.attach(out)
    _reset_ship_failures(task, page_id)
    # R4-M1：publish_verified 内部本地五视口已通过 → 登记完整编译页供 always_deliver 复用。
    _record_verified_html(task, build_context, compiled_path)
    if live_mode == "researched_static" and published.get("verified") is True:
        # 授权降级出口：delivery_state + publication_receipt 双写 degraded_live_fallback，
        # export_delivery 不会把 succeeded 翻成 LIVE_REQUIREMENT_NOT_SATISFIED 吞链接。
        _mark_researched_degraded(task, page_id)

    reply = _build_reply_deliverable(task, turn, published, title)
    reply = _light_followup_deliverable(params, build_context, published, reply)
    compact_published = SP._publish_verified_cli_result(published, task)
    # 版本号：优先 CLI 摘要，其次 publish_final 阶段（两种字段名）。仅明确新建首版
    # 才回退 1；原位更新缺版本号时省略字段，绝不假报 1。
    publish_final_stage = (published.get("stages") or {}).get("publish_final")
    if not isinstance(publish_final_stage, dict):
        publish_final_stage = {}
    version_no = compact_published.get("version_no")
    if not isinstance(version_no, int) or isinstance(version_no, bool):
        version_no = publish_final_stage.get("version_no")
    if not isinstance(version_no, int) or isinstance(version_no, bool):
        version_no = publish_final_stage.get("current_version_no")
    if not isinstance(version_no, int) or isinstance(version_no, bool):
        version_no = 1 if first_own_version else None
    result = {
        "code": 0,
        "step": "ship_bespoke",
        "task_id": task,
        "page_id": page_id,
        "public_url": compact_published.get("public_url") or "",
        "published": True,
        "verified": True,
        "compiled_file": str(compiled_path),
        "compile_soft_warnings": (compiled.get("soft_warnings") or [])[:6],
        "live_data_mode": publish_params.get("live_data_mode"),
        "reply": reply,
        "next_action": {
            "command": "deliver_reply",
            "instruction": "最终回复直接使用 reply.validated_markdown 原文（或按 reply.next_action 校验后发送）：" + FINAL_REPLY_INSTRUCTION,
        },
    }
    if version_no is not None:
        result["version_no"] = version_no
    import soft_gates as SG
    return SG.attach(_enforce_compact(_write_out_file(result, params, "result_file", "out_file")))
