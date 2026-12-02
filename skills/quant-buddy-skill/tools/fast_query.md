# fast_query — 快速查询（单次合并接口）

一次调用完成资产解析 + 字段解析 + 公式执行 + 取值。  
适用：≤1000 资产，标准字段及**千维全历史物化指标**，行情/估值/财务标量、A 股所属行业基础信息、千维指标历史快照/历史走势/多资产对比（可与行情估值混查）、固定区间序列或窗口序列；期货仅尝试行情字段及期货千维指标，是否可得以工具返回为准。
**不适用**：选股、回测、行业聚合、事件研究、K线、开放式个股指标画像或全维度指标概览（此类走 `stockProfile`）；用户要求画像指标的“上一值 / 前值 / 前后两期对比”时也走 `stockProfile`，由其返回 `previous_value` / `previous_date`，不要用 `fast_query` 临时拼接；期货估值/财务/K线不在本接口承诺范围内。

## 参数

| 参数 | 必填 | 说明 |
|------|------|------|
| `assets` | ✅ | ≤1000 个资产，中文名/代码均可 |
| `query_type` | ✅ | `"snapshot"`最新行情 / `"window"`近N日或固定区间序列 / `"report"`最近报告期财务（A/US/HK 部分字段，以返回为准） |
| `fields` | ✅ | 字段意图数组，见下方白名单 |
| `window_days` | ❌ | 1~2500，`window` 模式可用；与 `start_date`/`end_date` 二选一（同时传时优先使用日期范围） |
| `start_date` | ❌ | 固定日期范围起始日，格式 `YYYYMMDD` / `YYYY-MM-DD`；三种 `query_type` 均可用 |
| `end_date` | ❌ | 固定日期范围结束日，同格式；不传时默认当天 |
| `result_mode` | ❌ | `"value"` / `"series"`，默认 `"value"`；`snapshot`/`report` 固定日期范围需要完整序列时传 `"series"`，`window` 固定返回序列无需传 |

`options.partial_ok` 默认 true（部分失败仍返回其余结果）。

日期范围规则：
- 三种 `query_type` 均可传 `start_date` + `end_date`；`window` 模式中与 `window_days` 二选一，同时传时优先使用日期范围。
- `snapshot`/`report` 仅传 `end_date` 时自动补齐 `start_date = end_date`；`result_mode=series` 且未传 `start_date` 时报 `MISSING_START_DATE`。
- 显式 `start_date`/`end_date` 没有独立的 2,500 交易日跨度拦截；仍校验日期合法性、顺序及最早数据日期。
- `start_date > end_date` 会返回 `INVALID_DATE_RANGE`。
- 日期早于系统最早数据日期 `20050104` 会返回 `DATE_BEFORE_SYSTEM_LIMIT`。
- `result_mode="value"` 默认返回指定区间内的最后有效值；`result_mode="series"` 返回区间完整序列。
- **日频行情/估值的显式日期对齐**：当 `result_mode="value"` 且同时传入 `start_date`、`end_date` 时，服务端会从 `start_date` 向前回看 10 个自然日。先严格选择指定区间内的数据；若某个日频字段（如 PE/PB）因刷新晚于行情而尚未覆盖该区间，才返回该字段最近有效值，并用字段自身日期标识。该行为是正常的刷新时点差异，不是 `DATA_UNAVAILABLE`。
- 不支持月采样或其他采样频率参数；需要月度序列应走完整公式链路。

## 日内刷新行为

- **`snapshot` 模式（不传 `start_date`）**：行情字段（收盘价/涨跌幅/成交额等）自动启用日内刷新（等效后端 `use_minute_data: true`）。  
  - 盘中：返回最后一分钟更新值（实时行情）  
  - 收盘后：返回当日收盘价（与日线一致）  
  - 历史数据不受影响
- **`snapshot` + `start_date` 模式** / **`window` 模式**：不启用分钟刷新，只取日线数据。
- 估值字段（PE/PB/市值等）及财务字段始终为日线口径，不受分钟刷新影响。

## fields 白名单（直接命中，零额外开销）

**行情**（snapshot/window）：`收盘价` `开盘价` `最高价` `最低价` `收盘价（不复权）` `涨跌幅` `成交额` `成交量`  
英文：`close` `open` `high` `low` `pct_change` `回报率` `amount` `volume`

**估值**（snapshot/window）：
- A/US/HK 均支持（日频估值）：`PE` `PE_TTM` `市盈率TTM` `PB` `市净率` `PS_TTM` `市销率` `股息率` `PCF` `市现率` `PCF_现金净流量`（港美股按字段自动映射；PB 不带 TTM；精确数据名与 ID 沿用 presets 数据层）
- 仅 A 股：`总市值`（英文：`market_cap`，亿元）`流通市值` `换手率`（英文：`turnover`）——港股/美股查询这些字段返回 `FIELD_MARKET_MISMATCH`
- 历史兼容入口：`PE_单季` `PB_单季` `PS_单季` `股息率_单季` 在港美股实际映射日频估值，不代表季频；新调用使用 `PE_TTM` / `PB` / `PS_TTM` / `股息率`。
- **兼容字段元信息冲突**：若返回 `LEGACY_FIELD_UPGRADED`，仅对其 `upgraded` 显式列出的字段按映射后的标准字段解释；例如 `PE_单季 → PE_TTM` 是日频 TTM 估值，即使旧字段仍标为 `date_type="report_period"`，也不得称为报告期序列。日期仍取字段自身 `d` / `dates`，否则取与值数组对应的共享日期轴；单值无自身日期时取映射后标准字段的日期类型对应的公共日期，缺失则说明日期未提供，不猜测。已返回可用结果时不因元信息冲突重查。未明确升级的字段继续遵循原日期类型；用户真正要求单季口径时，须说明当前返回的日频标准估值不满足单季要求。
- PE（静态）：A 股用静态 PE，港美股自动映射到 TTM 版（HK/US 无静态 PE）

**所属行业基础信息**（仅 `snapshot` + `value`）：
- 仅 A 股股票：`所属行业`。资产必须满足 `type=stock` 且 `market_id=1/2`；港股、美股、指数及其他资产返回暂不支持。
- 返回结构化分类：`swl1`（申万一级）、`swl2`（申万二级）、`jqc`（概念列表）。无单位、无交易日/报告期；直接按 `swl1.name`、`swl2.name`、`jqc[].name` 展示，不能将整个对象作为文本或数值格式化。

**财务**（report，所有财务字段统一返回**单季**数据，A/US/HK 一致）：
- A/US/HK 均支持：`营业收入` `净利润` `归母净利润` `营业成本` `总资产` `净资产` `ROE`（`roe`）`净利率` `毛利率`（`gross_margin`）；现金流：`经营现金流`（`operating_cashflow`）`投资活动现金流`（`investing_cashflow`）`筹资活动现金流`（`financing_cashflow`）；英文：`revenue` `net_profit` `cogs` `total_assets` `equity`

**派生**（服务端自动计算，A/US/HK 均支持）：`资产负债率`（英文：`debt_ratio`，公式：`(总资产 - 净资产) / 总资产 × 100`）

**资金流向 / 南北向持股**（snapshot/window，股票×日期 日频；用 `snapshot` 或 `window`，**不是 `report`**）：
- 仅 A 股：`主力资金净额`（`主力净额`/`主力资金净流入`，万元）`主力资金净占比`（%）`超大单净额` `超大单净占比` `大单净额` `大单净占比` `中单净额` `中单净占比` `小单净额` `小单净占比`（主力 = 超大单 + 大单；净占比分母为当日全股成交额，各档之和≠100%）
- 仅 A 股：`北向持股比例`（`陆股通持股比例`，%）`北向持股市值`（亿元，RMB）——2024-08 后季频/稀疏，末值常落在季末
- 仅港股：`南向持股比例`（`港股南向持股比例`，%）`南向持股市值`（亿元，HKD）——日频
- A 股资金流向/北向字段查港美股返回 `FIELD_MARKET_MISMATCH`；港股南向字段查 A 股返回 `DATA_UNAVAILABLE`
- 以上为白名单专用短别名，仅白名单内命中（全称如 `A股中单资金当日流量净额`）
- **不支持**：北向/南向「资金成交额、成交量、净买入」（市场级一维序列，无个股维度，需走 confirmDataMulti + readData）；北向/南向「十大活跃股成交额」暂走动态解析（+2s，需用全称）

**商品期货：行情 / 现货价格 / 库存**（snapshot/window，按品种单位，仅 A 股期货品种，约 60 个商品）：
- 期货行情 `收盘价`/`开盘价`/`最高价`/`最低价`：单位**按品种**（白银元/千克、螺纹元/吨、黄金元/克、原油元/桶、鸡蛋元/500千克…）；成交额仍为元
- `现货价格`（`商品现货价格`/`现货价`）：基差/现货，多为元/吨，约 50 品种有数据
- `商品库存`（`库存`）/ `库存按发布日`：单位**按品种推测**（万吨/吨/千克/克/万重量箱/万立方米/头），带 `STOCK_UNIT_INFERRED` 警告
- 直接用期货 ticker（如 `RB.SHF`、`AG.SHF`）查询即可；查港美股返回 `FIELD_MARKET_MISMATCH`

**A股场内 ETF：份额 / 净申购 / IOPV / 折溢价率**（`snapshot`/`window`，基金×日期 二维日频，仅沪深场内 ETF，当前覆盖约 91 只主流宽基/行业/主题 ETF）：
- `ETF基金份额`（`ETF份额`/`基金份额`/`etf_shares`，份）：登记结算机构披露的每日总份额
- `ETF净申购`（`ETF净申赎`/`基金净申购`/`净申购`，份）：相邻交易日官方份额精确差分（折算日已按比例还原，上市首日为空值；正值=净申购，负值=净赎回；停牌日仍可计算）
- `ETF参考净值(IOPV)`（`ETF参考净值`/`参考净值`/`IOPV`/`iopv`，元）：交易所披露的参考净值日收盘值；部分跨市场（QDII）及货币类 ETF 可能缺失
- `ETF折溢价率`（`折溢价率`/`ETF溢价率`/`溢价率`，%）：`(不复权收盘价 / IOPV − 1) × 100`，**返回值已是百分数**（如 `1.23` 表示 `1.23%`，直接加 `%` 不再乘 100）；正值=溢价、负值=折价，IOPV 缺失或为 0 时为空
- **更新与错位**：份额与净申购在 **T+1** 更新入库（T 日数据建议 T+1 开盘后使用）；与当日行情混查时日期可能落后 1 个交易日，按字段自身 `d` 展示（触发 `DATE_RANGE_FALLBACK` 属正常刷新错位）
- **范围限制**：仅支持 A 股沪深场内 ETF；对 A 股普通个股、指数、期货或港美股 ETF 查询这些字段返回 `FIELD_MARKET_MISMATCH`；不含场外基金持仓/分红等数据

**全市场分钟快照（50 字段）**（`snapshot`/`window`，股票/期货×日期 二维日频矩阵，支持标准全称及不带 `全市场` 前缀的短别名）：
- **10 个北京时间固定时刻**：`09:31`、`10:00`、`10:30`、`11:00`、`11:30`、`13:01`、`13:30`、`14:00`、`14:30`、`14:50`
- **5 类字段**：`全市场{HH:MM}价格`（短别名 `{HH:MM}价格`）、`全市场{HH:MM}最高价`（`{HH:MM}最高价`）、`全市场{HH:MM}最低价`（`{HH:MM}最低价`）、`全市场{HH:MM}成交量`（`{HH:MM}成交量`）、`全市场{HH:MM}成交额`（`{HH:MM}成交额`）
- **口径定义**：`价格` 为该时刻（含）之前最后一根已入库分钟 K 线收盘价（股票/港股 `元`，指数 `点`，商品期货按品种单位）；`最高价`/`最低价` 为当日交易时段起点到该时刻极值；`成交量`（`股`）/`成交额`（`元`）为当日交易时段起点到该时刻累计值（**期货计入昨日夜盘**）
- **市场与历史边界**：覆盖 **A 股 / 港股 / 期货**，**不含美股**（查美股返回 `FIELD_MARKET_MISMATCH`）；**股票历史仅有几个月**（勿当作多年回测或长历史窗口数据源），非适用市场或未上市日期值为空/`NaN`
- **盘中阶跃更新与缓存**：一天只在 10 个固定时刻各自突变一次。`fast_query` 使用独立的 `SnapshotResolver` 按 `snapshot_time` 版本化缓存（到点前版本为 0，到点后切为整数时刻如 `931`/`1000`/`1450`），**盘中过点重查不会出现 session 旧缓存粘滞**；但到点前查询会回退到上一交易日，且 `09:31` / `13:01` 刚到点瞬间若首根分钟 K 线尚未入库可能拿到空值或回退到上一交易日，**必须核对返回日期 `d` / `dates.trade_date`**，不可把昨日值误报为今日盘中快照

**千维全历史物化指标**（`snapshot`/`window`，服务端动态匹配千维在线目录，不维护静态表）：
- `fields` 直接传 `presets/dimensions.yaml` 或 `listDimensionIndicators` 返回的完整语义名 `indicator_id`（如 `A股_趋势结构维度分`、`A股_短期高低点抬升得分`、`港股_趋势结构维度分`、`美股_价格反馈`、`期货_低库存得分`）或上游明确别名 `name`；禁止传平台数字 ID 或自造名称。
- 支持最新/指定历史日期快照（`snapshot`）、近 N 日或指定 `start_date`/`end_date` 历史序列（`window` / `result_mode="series"`），支持与收盘价/估值等标准字段同次混查，也支持 `fast_query` 数据授权（`registerDataGrant`）。
- 按在线目录 `asset_scope` 校验市场归属（跨市场返回 `FIELD_MARKET_MISMATCH`）；`A股_市场情绪维度` 下指标针对宽基/申万指数（如 `SH000300`/`801010.SI`）；少数指标历史物化起点晚于 2005 年，早于起点返回明确起点提示。
- 盘后日频物化更新（与盘中行情混查时日期可能差 1~2 天，按字段自身日期展示）；`fields_meta[字段].output_type` 区分 `score`（连续分）与 `screen`（`0`/`1` 布尔命中）。
- 超过 500 数据点同样自动切 CSV 模式（`mode: "csv"`，含 `csv_fields[].csv_url` 与 `output_type`），与标准字段保持一致。

> **单位按品种下沉**：同一字段多品种单位不一致时，`fields_meta[字段].unit_per_asset=true`，单位下沉到每个资产值：value 模式 `{v, unit}`，series 模式 `{unit, values}`（主轴）。单位一致时仍在 `fields_meta`、值为标量/数组。读值时优先看资产内联 `unit`，没有再读 `fields_meta.unit`。

除 `所属行业` 与千维在线目录已物化指标外，不在白名单 → 报 `FIELD_NOT_WHITELISTED`（如需探索或自算自定义公式，走 `confirmDataMulti` / `listDimensionIndicators` + 公式链路）。

## 限流

| 维度 | 上限 | 错误码 |
|------|------|--------|
| 最大资产数 | 1,000 | `ASSETS_EXCEED_LIMIT` |
| `window_days` 最大交易日数 | 2,500 | `WINDOW_DAYS_EXCEED_LIMIT` |
| 单次最大数据点 | 200,000 | `DATA_POINTS_EXCEED_LIMIT` |
| 每日数据点（用户级） | 1,000,000 | `DAILY_DATA_POINTS_EXCEEDED` |
| 每日 CSV 下载 | 50 次 | `DAILY_CSV_DOWNLOADS_EXCEEDED` |

数据点 = 资产数 × (日频字段数 × 日频日期数 + 季频字段数 × 季频日期数)。显式日期范围的日频日期数按 UTC 自然日差 × 0.7 估算；超过 500 数据点自动切换 CSV 格式返回，但港股财报因服务端多来源合并仍返回 JSON。

## 返回结构（compact 格式，默认）

顶层公共信息：
```
success / query_type
fields_meta: { 字段名: {unit, date_type} }   ← 每个字段的单位和日期类型，只声明一次
meta: query_time_ms / latest_trade_date / partial_ok
```

> **单位按品种下沉**：当同一字段多资产单位不一致（商品按品种）时，`fields_meta[字段]` 改为 `{unit_per_asset:true, date_type}`（无统一 unit），单位下沉到每资产值：value 模式 `字段:{v, unit}`，series 模式主轴字段 `字段:{unit, values}`、非主轴 `{dates, values, unit}`。读值优先看资产内联 `unit`，没有再读 `fields_meta.unit`。

`result_mode="value"`（默认）— 表格化字典：
```
dates: { trade_date: "YYYY-MM-DD", report_period: "YYYY-MM-DD" }   ← 公共日期按 date_type 提升
results: {
  "资产名": { ticker, 字段1: 值, 字段2: 值, ... }   ← 日期已提升时直接是数字
}
```
若字段日期与公共日期不同（例如日频行情/估值刷新错位触发 `DATE_RANGE_FALLBACK`），该字段值为 `{v: 数值, d: "日期", fallback: true}`。此时使用 `v`，并按该字段的 `d` 展示真实日期；不要因其晚于公共日期而报缺失、重试或升级到完整链路。

`result_mode="series"` 或 `query_type="window"` — 列式存储：
```
results: {
  "资产名": {
    ticker,
    dates: ["YYYY-MM-DD", ...],           ← 共享日期轴（多数字段共用）
    字段1: [值, 值, ...],                   ← 与 dates 等长的值数组
    字段2: [值, 值, ...],
    字段3: { dates: [...], values: [...] }  ← 日期轴不同的字段各自带 dates+values
  }
}
```

非空时才出现的字段：`asset_errors[]` / `field_errors[]` / `warnings[]`（空时省略）。

## 返回结构 — CSV 模式（数据点 > 500 时自动触发）

当数据点超过 500，服务端自动切换 CSV 格式；但港股财报因服务端多来源合并仍返回 JSON。返回结构变为：

```
success: true
query_type / mode: "csv"
csv_fields: [
  { intent: "收盘价", index_title: "...", csv_url: "https://...", csv_expires_at: "...", tickers: [...], unit: "元" },
  // 商品多品种：unit:null + unit_per_asset:true + units:{ "RB.SHF":"元/吨", "AG.SHF":"元/千克" }
  ...
]
summary: {
  total_data_points: 156468,
  assets: ["贵州茅台", ...],
  fields: ["收盘价", ...],
  csv_count: 5
}
asset_errors / field_errors / warnings
```

处理规则：
- 检查 `mode` 字段：若为 `"csv"`，按 CSV 模式处理
- 向用户汇报 `summary`（资产数、字段数、总数据点数）
- 展示 `csv_fields[].csv_url` 供用户下载（链接有过期时间）
- **禁止**在对话中逐行展开 CSV 内容
- 若用户追问具体数值，建议下载 CSV 查看

## 错误处理

| Layer | 触发 | 处理 |
|---|---|---|
| 1 | 参数不合法（整体拒绝） | 退出 fast path，走完整链路 |
| 1 ASSETS_EXCEED_LIMIT | 资产数超过 1000 | 告知用户分批查询 |
| 1 WINDOW_DAYS_EXCEED_LIMIT | `window_days` 超过 2500 | 告知用户缩小范围 |
| 1 DATA_POINTS_EXCEED_LIMIT | 预估数据点超过 200,000 | 告知用户减少资产/字段/日期 |
| 1 DAILY_DATA_POINTS_EXCEEDED | 今日累计数据点超过 1,000,000 | 告知用户明天再试 |
| 1 DAILY_CSV_DOWNLOADS_EXCEEDED | 今日 CSV 下载次数超过 50 | 告知用户明天再试或缩小查询 |
| 1 MISSING_START_DATE | `result_mode=series`（非 window）且未传 `start_date` | 补传 `start_date` 或改用 `window` 模式 |
| 1 INVALID_DATE_RANGE | `start_date > end_date` | 告知用户日期范围无效 |
| 1 DATE_BEFORE_SYSTEM_LIMIT | 日期早于 `20050104` | 告知用户调整日期范围 |
| 1 INVALID_RESULT_MODE | `result_mode` 非 `value/series` | 修正为合法值后再调用 |
| 2 | 资产无法识别 | 告知，其余资产继续 |
| 3 FIELD_UNRESOLVABLE | 字段不可解析 | 见下方恢复策略 |
| 3 FIELD_MARKET_MISMATCH | 字段不支持该市场（如港/美股请求总市值/流通市值/换手率等仅 A 股字段） | 告知用户该字段仅支持 A 股；其余字段继续 |
| Warning DATE_RANGE_FALLBACK | 日频字段在指定日期/范围内暂未更新，已返回最近有效值 | 按字段 `d` 标注日期并正常作答，**不得**把它当作 `DATA_UNAVAILABLE`、重试或升级完整链路 |
| 4 DATA_UNAVAILABLE | 字段经过日期对齐回看后仍无数据，或公式/派生字段计算失败（`DERIVED_COMPUTE_FAILED`） | 告知该字段暂无数据；按当前 workflow 的恢复规则处理 |

**FIELD_UNRESOLVABLE 恢复**（partial_ok: true）：保留已成功字段，仅对失败字段补 `confirmDataMulti` → `runMultiFormulaBatchStream`（公式：`"字段全名"*取出(资产名)`，**禁止 LAST() 语法**），不得重读任何 workflow .md。若 field_error 带 `fallback_hint`，按其操作。

## ⚠️ 注意

- **须先建立 Turn**：首次问题调 `newSession`；同一 Session 的追问调 `beginTurn`。后续 `fast_query` 自动复用当前 `turn_id/user_query`
- **涨跌幅**：返回值已是百分比数（如 `-2.74`），直接加 `%`，不再乘 100
- **总市值/流通市值**：单位已是亿元
- **result_mode**：默认 `value`；需要固定区间完整序列时才传 `result_mode="series"`
- **window series**：已按日期升序；`window` 可传 `window_days`，也可传 `start_date/end_date` 固定日期范围（二选一）。`window` 固定返回序列，不需要传 `result_mode`。

## 连续期货附加返回（4.25.38 / 2026-11-20 对齐外盘日频）

不增加请求字段，原 fields 保留。服务结果对国内期货主连/次主连及 **14 个自有分钟聚合外盘主力连续**（`ES/NQ/MES/MNQ/RTY.CME`、`GC/HG/SI/MGC.CMX`、`CL/NG.NYM`、`TY/FV/TU.CBT`）自动增加 `future_context`，按连续 ticker 分组；verbose、compact 和 CSV 均须保留该元信息。

- window/series：`future_context[ticker].roll_events` 是实际返回窗口内事件；JSON 按最终序列日期，CSV 按导出日期轴（`scope=csv_date_axis`），不是为了取数扩大的 `begin_date`。对 14 个自聚合外盘品种：早于各自自聚合起点（外部源拼接段）无换月记录，**日频行情数据仍按请求区间正常完整返回，只是不提供该时间段的换月信息**（整段早于起点时不返回 `future_context`；跨起点窗口仍返回全段行情，仅 `roll_events.start_date` 截齐至起点并标注 `partial_coverage: true`、`unavailable_before`）。其余 40 个纯日频及未迁移外盘同样正常返回行情，仅不附 `future_context`。
- snapshot/value：`future_context[ticker].contract_info.contracts[]` 按各字段**实际有效值日期**分别匹配具体合约，含历史 fallback 日期。外盘早于自聚合起点的日期**行情值照常返回**，仅省略合约信息（全部早于起点时不返回 `future_context`，部分省略时附 `unavailable_before`）。不要把某个字段较新的合约套给较旧值。`status=inferred` 是事件推导，`unavailable`/null 是不确定，不是无合约。
- 新版事件列为 `decision_trade_date,effective_trade_date,old_contract,new_contract,old_close,new_close`，按 `columns` 解析并保留双日期。决策日盘后确定换月，生效日切换；`old_close/new_close` 是**决策日**新旧具体合约各自未复权参考收盘价，不是生效日收盘或分钟成交价。外盘同一 `effective_trade_date` 可能返回多条不同换月事件，须保留顺序。窗口按生效日过滤，首条决策日可能在窗口之前。旧版事件 `trade_date` 仅兼容为生效日，不覆盖新版字段。
- 国内及已迁移的 54 个海外主力连续日频价格字段均为**比例前复权**，显式 `收盘价（不复权）` 为原始价；不能把事件未复权 close 直接与复权日价判等。跨频、复权派生和局部对账处理见 [连续期货口径](../references/continuous-futures.md)，原行情保持不变。
- `future_context[ticker].error` / warnings 仅表示附加信息缺失；即使 `partial_ok=false` 也不应丢掉已成功行情。主行情错误仍按原规则处理。
- 内部合约检索按需回看 6/12/24 个月（外盘不回看早于自聚合起点），不从 1900 年全量查、不暴露 `lookup_start_date`；Agent 无需额外请求。日内当前分钟用 `fast_query_minute`，历史跨日分钟用 `fast_query_minute_range`，不把日频窗口误当分钟数据。
