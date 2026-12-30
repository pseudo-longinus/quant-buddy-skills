# hybrid-v1 声明式规格直通发布（结构化研究与看板题型默认通道）

> **R6 组件索引**：`prepare_bespoke` 命中场景时 payload 附带 `r6_component_hints`。**BacktestChart**＝回测工作台（窗口/对数切换+绩效条+回撤副图）；**HeatmapChart**＝月度收益日历（`monthly_return`）/矩阵（`matrix`）；**TabGroup**＝多视图容器（单页 ≤2 组，结论卡与 LIVE 区块须在默认 Tab 或容器外）；**ValuationGauge**＝估值水位温度计（窗口 `3Y/5Y/10Y/ALL`）；**SignalBoard**＝信号监控板（每条必填 status/asOf/lag）；**ScenarioMatrix**＝情景决策矩阵；**EventStudyChart**＝事件研究 T=0 统计（offsets 升序含 0）；**KlineChart**＝K 线+价位/信号标注（`query_kline` LIVE 刷新）；**ScatterQuadrant**＝性价比象限/风险收益散点。被 `QB_HYBRID_DISABLED_COMPONENTS` 禁用时改用 QuantChart/PivotCompareTable。

新建 `unmatched` 自建研究页按**题型分层路由**，`prepare_bespoke` 按题意返回引擎建议：

- **看板题型默认 `hybrid-v1`**：选股筛选、多股对比、财报估值、盯盘监测、期货基差、市场状态、事件日历、复盘等——不手写 HTML/CSS/JS，把本轮已验证数据填入下方模板落盘 `spec.json`，调 `static_page.py ship_bespoke {"task_id":...,"turn_id":...,"title":...,"spec_file":"output/qbv_draft/spec.json"}` 一次直通发布；仅校验连续失败 2 次或极端交互无法表达时回退 `html_file`。
- **深度专题与交互实验室直接 `bespoke`**（勿塞原语网格）：策略复刻/多维归因/仓位反推、交互式压力测试/参数模拟器/投教实验室、长历史深度事件研究/专题研报。直接写 `content.html` 传 `html_file`（见 [bespoke 指南](../guides/bespoke-page.md)）。

> **红线**：严禁翻读 `scripts/` 或 `tests/`；写好的 `spec.json` 直接传 `ship_bespoke.spec_file`。快照数字必须来自本轮真实取数；`ResearchHeader.props.title` 必须与 `ship_bespoke.title` 完全一致。
> **自动适配 LIVE 响应**：适配器识别 `fast_query`（`results.{资产}.{字段}`）与公式包（`outputs`），按 `code`/`name` 刷新 `rows` 与观察日、保留未覆盖 `series`；`dataSources` 填 `credentialRole`、`snapshots` 填本轮已验证 `rows`/`series`。

## 关键字段速查

- `theme`：预设 `preset`（`clean-white`/`slate-terminal`/`emerald-value`/`crimson-macro`/`research-warm-navy`，默认纯白）或自定义 hex：`bg`（默认纯白）、`primary`、`accent`。
- `dataSources.<key>`：`mode` 为 `"LIVE"`/`"SNAPSHOT"`；`LIVE` 必填 `credentialRole`（= `prepare_bespoke` 返回的 role_id）、`asOf` 和 `fallbackSnapshotRef`（→ `snapshots` 同名快照自动降级）；计划要求的每个 role_id 必须绑到 LIVE 数据源（漏绑拦截）。
- `$ref`：点分路径引用当前区块 `dataSource` 快照字段（如 `rows.0.close`、`series.dates`），每段允许中文/字母/数字/`_`/`$`/`-`（原型污染键被拦截），也可直接填已验证常量数组/数值。
- `QuantChart.props.preset` 仅限 5 种：`nav_drawdown_dual`（净值+回撤双轴）、`bar_compare`（对比柱）、`pe_trend`（估值趋势+均值线）、`line_multi`（多折线）、`score_bar`（评分横条，自动降序）。`encode.y` 必须是 `{系列名: 数组或 $ref}` 对象。
- 表头 `label` 必须用中文业务列名，禁止裸内部字段名（`asset`/`close`/`pct_chg`/`ts_code` 等）。
- `RankedScreenerTable`：`rows` 缺省回退快照；`null`/空串渲染 `—`(严禁填 0)。名称取 name/名称/股票名称 回退，中文键同 `key` 列自动去重；`showRank:false` 隐藏排名列，`nameLabel` 改名称表头；代码列 `column.type:"text"`(代码/code/symbol 键名、前导零数字串)按文本渲染；整数列未给 `digits` 且全列皆整数按 0 位小数；可选 `dynamicCardinality:true` 声明动态基数（强制全宽）。

## 反凑数铁律（静态校验 + 浏览器验收双重拦截）

- **禁拆 1-item 重复单值 `KpiStrip` 凑 LIVE 绑定**：直接把主 KPI 条/主图表 `dataSource` 指向该数据源；孤立单值条与主条指标重复会被 `KPI_STRIP_PADDING` 拦截。
- **禁同数据三连展示**：同一份小表不在相邻模块用 `bar_compare`+`RankedScreenerTable`+`PivotCompareTable` 重复灌版面。
- **禁标题与数据量级不符**：宣称「近 N 个交易日」须给真实日频序列，否则标题写明「月度采样/关键节点」。

## 首屏黄金构图与自主编排原则

- **首屏图文并茂**：同屏呈现「紧凑标题 + 一句话核心结论 + 主视觉 QuantChart 与关键指标并排」。
- **自主编排**：模板只是骨架；按核心矛盾自选首屏主图 preset 与分栏（`8+4`/`6+6`），未指定官网风格时自选 `theme.preset`（默认纯白）；分栏受下方硬规则约束。
- **结论去同质化**：`ExecSummaryCard.variant` 按场景选（看板/监测 `minimal`、对比/财报 `banner`、策略/警示 `callout`/`accent`），可设 `span: 5` 与主图并排，或用带 `data-qb-summary` 的 `CustomSlot`。
- **CustomSlot 专属锚点**：单页 ≤2 个；纯语义 HTML/内联 SVG（须带 `viewBox`）+ `var(--qbh-*)`，禁 `<script>`/`on*`/`<style>`；`html ≤6KB`、`css ≤2KB`（自动作用域隔离）。详见 [设计微指南](hybrid-design-guide.md)。
- **协同分流**：命中 `quantbuddy-page-playbook` 建议时优先按其组织首屏；超出原语的特殊交互走 `html_file`。

## 确定性排版硬规则（编译层自动生效，SSR 与 LIVE 刷新同口径）

编译器把 `SectionGrid.children` 自动切分为 `SemanticBand -> ColumnSlot` 两级水平带（`.qbh-band[data-band-id] > .qbh-slot[data-slot-id]`，区块带 `data-block-id`）：
1. 绑 LIVE 数据源或 `dynamicCardinality:true` 的 `RankedScreenerTable` 一律独占全宽（span 12），与快照行数无关；
2. 榜单/透视表行数 >10 或列数 ≥7 → 全宽；榜单 >10 行默认 Top10 +「展开全部 N 条 / 收起」按钮（离线与 LIVE 均可用）；
3. `AccordionDetail`、`ResearchHeader` 一律独占全宽，禁止与常驻卡片并排；
4. 行末 span 和 <12 → 末块自动拉伸补满 12 列，不留孤儿半行。
动态榜单勿与单图 7+5 并排；长表/折叠面板直接写 `span:12`。

## 模板一：多股对比（`comparison-dense`）

```json
{
"schemaVersion":"1.0",
"renderEngine":"hybrid-v1",
"theme":{"preset":"research-warm-navy","layoutVariant":"comparison-dense"},
"dataSources":{
"main_live":{
"mode":"LIVE",
"credentialRole":"<替换为 prepare_bespoke 返回的 role_id>",
"asOf":"2026-12-23",
"fallbackSnapshotRef":"snap_main"
}
},
"snapshots":{
"snap_main":{
"asOf":"2026-12-23",
"rows":[
{"name":"贵州茅台","code":"600519.SH","close":1530.10,"ret1y":13.14,"pe":22.84,"pb":6.92},
{"name":"五粮液","code":"000858.SZ","close":76.37,"ret1y":-28.36,"pe":23.92,"pb":2.46},
{"name":"泸州老窖","code":"000568.SZ","close":91.60,"ret1y":-18.69,"pe":22.23,"pb":2.71}
],
"series":{
"dates":["2025-12-23","2026-06-23","2026-12-23"],
"贵州茅台":[1.0,1.06,1.1314],
"五粮液":[1.0,0.85,0.7164],
"泸州老窖":[1.0,0.90,0.8131]
}
}
},
"root":"blk_page_grid",
"elements":{
"blk_page_grid":{
"type":"SectionGrid",
"props":{"columns":12},
"children":[
{"ref":"blk_header","layout":{"span":12}},
{"ref":"blk_summary","layout":{"span":12}},
{"ref":"blk_kpis","layout":{"span":5}},
{"ref":"blk_chart_line","layout":{"span":7}},
{"ref":"blk_pivot","layout":{"span":12}},
{"ref":"blk_chart_bar","layout":{"span":12}},
{"ref":"blk_thesis","layout":{"span":12}},
{"ref":"blk_accordion","layout":{"span":12}}
]
},
"blk_header":{
"type":"ResearchHeader",
"props":{
"title":"白酒三巨头近一年收益与估值对比",
"tags":["多股对比","白酒"],
"assets":[
{"name":"贵州茅台","code":"600519.SH"},
{"name":"五粮液","code":"000858.SZ"},
{"name":"泸州老窖","code":"000568.SZ"}
],
"asOf":"2026-12-23"
}
},
"blk_summary":{
"type":"ExecSummaryCard",
"props":{
"variant":"banner",
"summary":"近一年贵州茅台正收益并显著跑赢，五粮液与泸州老窖回撤较深；三家 PE(TTM) 均在 22-24 倍区间，估值分化主要源于盈利端。",
"riskNote":"历史行情与估值统计，不构成投资建议；各字段按各自最新交易日展示。",
"dataSource":"main_live"
}
},
"blk_kpis":{
"type":"KpiStrip",
"props":{
"title":"核心指标速览",
"dataSource":"main_live",
"items":[
{"label":"茅台最新价","value":{"$ref":"rows.0.close"},"change":{"$ref":"rows.0.ret1y"},"asOf":"2026-12-23"},
{"label":"五粮液最新价","value":{"$ref":"rows.1.close"},"change":{"$ref":"rows.1.ret1y"},"asOf":"2026-12-23"}
]
}
},
"blk_pivot":{
"type":"PivotCompareTable",
"props":{
"title":"收益与估值透视宽表",
"dataSource":"main_live",
"columns":[{"label":"贵州茅台"},{"label":"五粮液"},{"label":"泸州老窖"}],
"rows":[
{"label":"最新价（元）","values":[1530.10,76.37,91.60],"digits":2},
{"label":"近一年涨跌幅（%）","values":[13.14,-28.36,-18.69],"digits":2},
{"label":"市盈率TTM","values":[22.84,23.92,22.23],"digits":2},
{"label":"市净率PB","values":[6.92,2.46,2.71],"digits":2}
]
}
},
"blk_chart_line":{
"type":"QuantChart",
"props":{
"preset":"line_multi",
"title":"近一年归一化净值走势",
"readHint":"起点归一为 1.0。",
"dataSource":"main_live",
"encode":{
"x":{"$ref":"series.dates"},
"y":{"贵州茅台":{"$ref":"series.贵州茅台"},"五粮液":{"$ref":"series.五粮液"},"泸州老窖":{"$ref":"series.泸州老窖"}}
}
}
},
"blk_chart_bar":{
"type":"QuantChart",
"props":{
"preset":"bar_compare",
"title":"近一年累计涨跌幅对比（%）",
"dataSource":"main_live",
"encode":{"x":["贵州茅台","五粮液","泸州老窖"],"y":{"近一年涨跌幅":[13.14,-28.36,-18.69]}}
}
},
"blk_thesis":{
"type":"ThesisList",
"props":{
"title":"分标的观察要点",
"items":[
{"asset":"贵州茅台","code":"600519.SH","bull":"渠道现金流与品牌壁垒稳固","bear":"批价波动影响短期预期"}
]
}
},
"blk_accordion":{
"type":"AccordionDetail",
"props":{
"title":"数据口径与限制说明",
"text":"行情与估值分别按各自最新数据日展示；历史表现不代表未来收益。"
}
}
}
}
```

## 模板二：盘中/多因子选股（`screener-split`）

动态榜单自动全宽：`blk_rank`（LIVE）与 `blk_score_chart` 各独占一行，不再 7+5 并排。

```json
{
"schemaVersion":"1.0",
"renderEngine":"hybrid-v1",
"theme":{"preset":"research-warm-navy","layoutVariant":"screener-split"},
"dataSources":{
"screener_live":{
"mode":"LIVE",
"credentialRole":"<替换为 prepare_bespoke 返回的 role_id>",
"asOf":"2026-12-23",
"fallbackSnapshotRef":"snap_screener"
}
},
"snapshots":{
"snap_screener":{
"asOf":"2026-12-23",
"rows":[
{"name":"示例龙头A","code":"002017.SZ","score":92.5,"gain":10.03,"turnover":21.99},
{"name":"示例龙头B","code":"002197.SZ","score":89.1,"gain":9.95,"turnover":30.06}
],
"names":["示例龙头A","示例龙头B"],
"scores":[92.5,89.1]
}
},
"root":"blk_page_grid",
"elements":{
"blk_page_grid":{
"type":"SectionGrid",
"props":{"columns":12},
"children":[
{"ref":"blk_header","layout":{"span":12}},
{"ref":"blk_summary","layout":{"span":12}},
{"ref":"blk_filter","layout":{"span":12}},
{"ref":"blk_score_chart","layout":{"span":12}},
{"ref":"blk_rank","layout":{"span":12}},
{"ref":"blk_accordion","layout":{"span":12}}
]
},
"blk_header":{
"type":"ResearchHeader",
"props":{
"title":"沪深主板盘中评分 Top10 实时筛选",
"subtitle":"流通市值<300亿 · 盘中涨幅>5%",
"asOf":"2026-12-23"
}
},
"blk_summary":{
"type":"ExecSummaryCard",
"props":{
"variant":"minimal",
"summary":"盘中四条件严格筛选命中候选并按综合评分取前 10；头部标的兼具动量与换手活跃度，短线关注筹码承接。",
"riskNote":"筛选名单随实时行情变化，不构成买卖建议。",
"dataSource":"screener_live"
}
},
"blk_filter":{
"type":"KpiStrip",
"props":{
"title":"筛选概况",
"dataSource":"screener_live",
"items":[
{"label":"股票池","value":"沪深主板","asOf":"2026-12-23"},
{"label":"榜首评分","value":{"$ref":"rows.0.score"},"digits":1,"asOf":"2026-12-23"},
{"label":"榜首涨幅","value":{"$ref":"rows.0.gain"},"asOf":"2026-12-23"}
]
}
},
"blk_rank":{
"type":"RankedScreenerTable",
"props":{
"title":"综合评分主榜 Top10",
"dataSource":"screener_live",
"rankBy":"score",
"rankOrder":"desc",
"limit":10,
"columns":[
{"key":"score","label":"综合评分","digits":1,"bar":true},
{"key":"gain","label":"盘中涨幅（%）","digits":2},
{"key":"turnover","label":"换手率（%）","digits":2}
]
}
},
"blk_score_chart":{
"type":"QuantChart",
"props":{
"preset":"score_bar",
"title":"Top10 综合评分分布",
"dataSource":"screener_live",
"encode":{"x":{"$ref":"names"},"y":{"综合评分":{"$ref":"scores"}}}
}
},
"blk_accordion":{
"type":"AccordionDetail",
"props":{
"title":"评分口径与风险说明",
"text":"评分基于横截面排序分位加权；盘中数据有延迟，不构成投资建议。"
}
}
}
}
```

## 校验失败与自动回退

- 第 1 次失败：返回 `HYBRID_SPEC_INVALID` + `problems/fix_hints`，按提示修正重跑；连续第 2 次失败：返回 `HYBRID_FALLBACK_TO_LEGACY`，改传 `html_file` 走 legacy。
