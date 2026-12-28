# 金融研报设计微指南（hybrid-v1 配套，按需引用）

## 1. 先拆用户潜在意图

不止答表面问题，先挖背后决策矛盾：多股对比→看「分化原因与性价比」；估值查询→看「当前处于历史什么水位，是业绩跌出来的假贵还是真贵」；选股→看「龙头梯队与风险暴露」。首屏结论与主图必须回应这一矛盾。

## 2. 四类高频场景的首屏视觉锚点

- 对比类：结论 + KPI + 相对净值/估值背离双主图，可选 `ValuationGauge` 或 1 个 `CustomSlot`（性价比象限卡）。
- 估值/基本面类：结论 + KPI + 标准 `ValuationGauge` 历史分位温度计（支持 `3Y/5Y/10Y/ALL` 切窗与 LIVE 重算分位，勿再用 `CustomSlot` 手画温度计）+ `QuantChart(preset="pe_trend")` 分位带趋势图。
- 事件/周期类：结论 + CustomSlot 关键节点时间轴 + 区间收益主图；事件 T=0 对齐统计用 `EventStudyChart`，个股 K 线与支撑/阻力/信号点标注用 `KlineChart`。
- 选股/监控类：结论 + 筛选概况 KPI + 评分横条图与 TopN 主榜并排；盯盘/混合口径信号优先用标准 `SignalBoard`，盘前剧本/多路径应对优先用标准 `ScenarioMatrix`（勿用 `CustomSlot` 手拼静态表格）。

## 2.5 首屏结论样式禁止全站千篇一律

按场景选 `ExecSummaryCard.variant`（未知值安全回退 `banner`）：看板/监测用 `minimal`（极简无框导语）、对比/财报用 `banner`（清爽浅底）、策略复盘/强警示用 `callout`（主题色左竖条）或 `accent`（橙色强调竖条，仅显式选用）。也可把 `ExecSummaryCard` 设为 `span: 5` 与主图并排，或直接用带 `data-qb-summary` 的 `CustomSlot` 承载首屏决策摘要。

## 3. 主题色与视觉克制

未指定官网风格时默认纯白底 `#FFFFFF`，按行业/研究情绪自选克制主色与强调色（写 `theme.primary`/`accent`）。色板示例：金融科技/算力用深蓝 `#1E3A5F` + 信号橙 `#EA580C`；新能源/高端制造用墨绿 `#065F46` + 琥珀 `#D97706`；宏观/周期用深红 `#7F1D1D` + 土金 `#B45309`。严禁玻璃拟态、蓝紫霓虹、无语义装饰动画。CustomSlot 的 HTML/CSS 必用 `var(--qbh-*)` 变量，天然兼容默认纯白与官网双预设风格。

## 4. 三轨分流边界

常规结构化页面 → `hybrid-v1`；需 1–2 个吸睛专属视觉锚点 → `hybrid-v1 + CustomSlot`（单页 ≤2 个）；全页强交互/高度非标定制 → `html_file` 自由通道。
