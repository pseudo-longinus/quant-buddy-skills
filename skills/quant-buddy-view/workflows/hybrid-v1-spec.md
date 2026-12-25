# hybrid-v1 声明式规格直通发布（结构化研究与看板题型默认通道）

新建 `unmatched` 自建研究页按**题型分层路由**（R5-v23 方案 A），`prepare_bespoke` 按题意返回引擎建议：

- **看板题型默认 `hybrid-v1`**：选股筛选、多股/多资产对比、财报估值、盯盘/信号监测、期货基差、市场状态、事件日历、常规复盘等——不手写 HTML/CSS/JS，把本轮已验证数据填入下方模板落盘 `spec.json`，调 `static_page.py ship_bespoke {"task_id":...,"turn_id":...,"title":...,"spec_file":"output/qbv_draft/spec.json"}` 一次直通发布（`<50ms` 静态门禁 → SSR 快照 → 直出 `v1` → 公网冒烟 → 轻量回复）；仅校验连续失败 2 次或极端交互无法表达时回退 `html_file`（legacy-html）。
- **深度专题与交互实验室直接 `bespoke`**（`engine_recommendation.recommended_engine="bespoke"`，勿塞十原语网格）：① 策略复刻与多维归因/仓位反推/换手前沿研究；② 交互式压力测试、参数模拟器、投资者教育互动实验室（滑块、场景切换、实时重算）；③ 长历史深度事件研究/专题深度研报（自定义叙事、多视角、定制可视化）。直接写 `content.html` 传 `html_file`（见 [bespoke 指南](../guides/bespoke-page.md)）。

> **红线**：严禁翻读 `scripts/` 或 `tests/`；写好的 `spec.json` 直接传 `ship_bespoke.spec_file`。快照数字必须来自本轮真实取数，绝不伪造；`ResearchHeader.props.title` 必须与 `ship_bespoke.title` 完全一致。
> **自动适配 LIVE 响应**：适配器自动识别 `fast_query`（`results.{资产}.{字段}`）与公式包（`outputs`），按 `code`/`name` 刷新 `rows` 与观察日并保留未覆盖的 `series`；只需在 `dataSources` 填 `credentialRole`、在 `snapshots` 填本轮已验证 `rows`/`series`。

## 关键字段速查

- `theme`：预设 `preset`（`clean-white`/`slate-terminal`/`emerald-value`/`crimson-macro`/`research-warm-navy`，默认纯白）或自定义 hex：`bg`（默认 `#FFFFFF`）、`primary`、`accent`。
- `dataSources.<key>`：`mode` 为 `"LIVE"`/`"SNAPSHOT"`；`LIVE` 必填 `credentialRole`（= `prepare_bespoke` 返回的 role_id）、`asOf`（YYYY-MM-DD）和 `fallbackSnapshotRef`（→ `snapshots` 同名快照自动降级）；计划要求的每个 role_id 必须绑定到某个 LIVE 数据源（漏绑/拼错静态拦截并列出可用角色）。
- `$ref`：点分路径引用当前区块 `dataSource` 对应快照字段（如 `rows.0.close`、`series.dates`），也支持直接填已验证常量数组/数值。
- `QuantChart.props.preset` 仅限 5 种：`nav_drawdown_dual`（净值+回撤双轴）、`bar_compare`（对比柱）、`pe_trend`（估值趋势+均值线）、`line_multi`（多折线）、`score_bar`（评分横条，自动降序）。`encode.y` 必须是 `{ "系列名": [数值...] 或 {"$ref": "..."} }` 对象。
- 表头 `label` 必须用中文业务列名，禁止裸内部字段名（`asset`/`close`/`pct_chg`/`ts_code` 等）。
- `RankedScreenerTable.props.rows` 可省略：缺省时自动回退 `dataSource` 快照 `rows`（LIVE 成功后同源刷新）；列值可解析为数字按数值/进度条渲染，非空字符串（多/空、行业等）按文本渲染，`null`/空串渲染 `—`；快照也无 `rows` 会被 `RANK_TABLE_ROWS_MISSING` 拦截。

## 反凑数铁律（静态校验 + 浏览器验收双重拦截）

- **禁拆 1-item 重复单值 `KpiStrip` 凑 LIVE 绑定**：要绑定的模块直接把主 KPI 条/主图表 `dataSource` 指向该数据源；孤立单值条与主条指标重复、或标题含「读数速览」类凑数词会被 `KPI_STRIP_PADDING` 拦截。
- **禁同数据三连展示**：同一份小表不在相邻模块用 `bar_compare`+`RankedScreenerTable`+`PivotCompareTable` 重复灌版面；截图审阅会打回。
- **禁标题与数据量级不符**：宣称「近 N 个交易日」须给真实日频序列，否则标题写明「月度采样/关键节点」。

## 首屏黄金构图与自主编排原则

- **首屏图文并茂**：同屏呈现「紧凑标题 + 一句话核心结论 + 主视觉 QuantChart 与关键指标/Top 榜单并排」；图表不埋在长宽表之后。
- **自主编排**：模板只是骨架；按核心矛盾自选首屏主图 preset、自设 12 栅格分栏（`7+5`/`8+4`/`6+6`），未指定官网风格时自选 `theme.preset` 或自定义 hex（默认纯白）。
- **结论去同质化**：`ExecSummaryCard.variant` 按场景选（看板/监测 `minimal`、对比/财报 `banner`、策略/警示/市场状态 `callout`/`accent`），可设 `span: 5` 与主图并排，或用带 `data-qb-summary` 的 `CustomSlot` 承载。
- **CustomSlot 专属锚点**：单页 ≤2 个；纯语义 HTML/内联 SVG（须带 `viewBox`）+ `var(--qbh-*)`，禁 `<script>`/`on*`/`<style>`；`html ≤6KB`、`css ≤2KB`（自动作用域隔离）。按场景做 1 个（利润桥/温度计/信号时间线等）；详见 [设计微指南](hybrid-design-guide.md)。
- **协同分流**：命中 `quantbuddy-page-playbook` 建议时优先按其组织首屏；超出 10 原语的特殊交互改写 `content.html` 走 `html_file`，不强塞。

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
        {"ref":"blk_chart_bar","layout":{"span":6}},
        {"ref":"blk_thesis","layout":{"span":12}},
        {"ref":"blk_accordion","layout":{"span":12}}
      ]
   },
    "blk_header":{
      "type":"ResearchHeader",
      "props":{
        "title":"白酒三巨头近一年收益与估值对比",
        "subtitle":"前复权收盘价收益与估值分位横向对照",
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
        "summary":"近一年贵州茅台实现正收益并显著跑赢，五粮液与泸州老窖回撤较深；当前三家 PE(TTM) 均在 22-24 倍区间，估值分化主要源于盈利端变化。",
        "riskNote":"以上为历史行情与估值统计，不构成投资建议；各字段按各自最新交易日/估值日展示。",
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
        "readHint":"起点归一为 1.0，直观比较三家相对强弱。",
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
        "readHint":"红柱为正收益，绿柱为负收益。",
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
        {"ref":"blk_score_chart","layout":{"span":5}},
        {"ref":"blk_rank","layout":{"span":7}},
        {"ref":"blk_accordion","layout":{"span":12}}
      ]
   },
    "blk_header":{
      "type":"ResearchHeader",
      "props":{
        "title":"沪深主板盘中评分 Top10 实时筛选",
        "subtitle":"流通市值<300亿 · 股价<30元 · 盘中涨幅>5%",
        "tags":["盘中选股","多因子评分"],
        "asOf":"2026-12-23"
     }
   },
    "blk_summary":{
      "type":"ExecSummaryCard",
      "props":{
        "variant":"minimal",
        "summary":"今日盘中按四项条件严格筛选，沪深主板共命中候选标的并按综合因子评分排序取前 10；头部标的兼具动量与换手活跃度，短线需关注筹码承接。",
        "riskNote":"盘中筛选名单随实时行情动态变化，不构成买卖建议。",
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
          {"label":"榜首涨幅","value":{"$ref":"rows.0.gain"},"change":{"$ref":"rows.0.gain"},"asOf":"2026-12-23"}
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
        "readHint":"条形越长代表得分越高。",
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

- 第 1 次校验失败：返回 `HYBRID_SPEC_INVALID` + `problems/fix_hints`，按提示修正 `spec.json` 重跑；连续第 2 次失败：返回 `HYBRID_FALLBACK_TO_LEGACY`，改传 `html_file` 走 legacy 通道，绝不阻塞交付。
