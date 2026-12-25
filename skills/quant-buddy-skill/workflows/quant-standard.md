# 量化标准流程（核心执行 Checklist）

量化选股/回测/因子/图表场景的唯一权威流程规范；细则、示例与长尾口径承接在 [quant-standard-appendix.md](quant-standard-appendix.md)，按文末「附录索引」触发条件加载，与本文件同等生效。筛选执行前必须先完成 [研究合同](research-contract-delivery.md) 的 freeze 并保存同任务合同（不能仅记在推理中）；微流程服从用户确认合同。日行情与季度财务联合选股先读 [发布日对齐与筛选合同](daily-financial-screen.md)。

> **路由排除**：单资产 + 2~4 个 `fast_query` 标准历史字段 + 明确同图 → `visual-page-fast-path.md`，禁止 `searchFunctions` 和公式引擎；最新时点/最近 N 日/最近报告期/单股画像/单次查数 → `quick-*.md`、`stock-profile.md`；行业近 N 日排名 → `recipes/industry-aggregation.md`；事件研究 → `event-study.md`、固定区间累计涨跌幅 → `period-return-compare.md`（leaf 禁止内联）。简单题进入本流程会增加自由度与失败率。

## 高频红线（真实性与降级）

- **缺数据优雅降级（M10 靶点）**：查无此公司/无任何有效标的数据时，直接纯文字说明已尝试的检索方式（本地资产库 grep、`confirmDataMulti`、公式与 readData 实际返回）并给出下一步建议，**严禁新建页面**；不得把缺数据写成零值或空表冒充结果。`effective_matches=0` 直接回答"当前无符合条件的标的"。目标公司/标的在平台不存在或无法唯一确认上市主体（如"无问西东"）时，直接纯文字如实说明未找到并提示用户提供准确名称或股票代码——即使宿主默认要求金融问题出页，也严禁为不存在的目标或臆测的关联/相似名称标的建页。
- **单股快速通道（M01 靶点）**：单只 A 股最新行情/估值并要求生成页面（无多股对比、无回测/自定义公式）时，先答后直接走 QBV `new_asset_page` 个股快轨（SKILL.md 路由 `single_a_stock_fast`），不要绕道 `prepare_bespoke` 手写自由页或 Compose；画像取证按 `stock-profile.md`。
- **字段日期口径**：多字段日期不一致按各字段自带实际日期展示，禁止用单一日期强行覆盖，不得把请求的 end_date 当作滞后字段的实际日期（global-rules 红线 12）。
- **首答真实性**（global-rules 红线 3）：首答以数据表格或结论开头——✅ `符合条件的股票共 8 只（数据截至 2026-04-14）：`；❌ "已成功获取数据。根据返回结果..."类开头。
- **单均线回测默认基准**（未指定参数时披露后采用）：收盘价高于均线持有否则空仓，收盘信号下一交易日生效，无杠杆不做空，费用先按 0 并说明，不得用当天收盘价信号获取当天收益；`信号不归一` 表示目标仓位/目标暴露，0-1 择时和 0.3 等目标仓位不得强制归一；极端单日收益先跑同一交易时机基准；开盘买入按开盘到开盘记账（其余口径见附录）。

## 会话与续传（global-rules 红线 0/16）

只读本轮 session 结果，不复用历史 session 的中间变量或结果 id；同 Session 追问先 `beginTurn`，独立任务才 `newSession`（`python scripts/call.py newSession` 生成 UUID 自动注入 task_id）。公式执行唯一 `runMultiFormulaBatchStream`；deferred/流中断仅允许 `resumeJob`（SSE 或 `call.py resumeJob`，必带 `task_id`+`trace_id`，缺则停止说明），禁止手拼 `/runMultiFormulaBatch/stream` 裸 GET（缺 SSE header 被拒且耗 RU）。上传 CSV → `recipes/upload-custom-data.md`。

## 选股范围冻结与资产宇宙先收敛

范围必须显式编码（全A股 → `板块(万得全A)`；沪深300 → 成分范围；银行 → 行业范围），未显式包含不得输出。"股票/个股/A股"全市场排名/TopN 必须**首先**施加 A 股宇宙掩码（`板块(万得全A)`）再排序/筛选（二维数据集含港美股/指数/基金），掩码在排序之前生效（`排序值="全市场每日回报率"*板块(万得全A)` → 再 `取前`），禁止先取前后过滤或 readData 后文本过滤；用户指定具体板块时用其掩码即可。⚠️ 全市场个股必须用二维数据集：✅ `A股收盘价 = "全市场每日收盘价" * 板块(万得全A)`；❌ `收盘价("万得全A")` 返回指数本身一维序列，后续公式全部崩溃。

## 条件冻结与阈值口径（global-rules 红线 1/9）

- 已给条件（阈值/排名/TopN 任一）时不得增删任何过滤（非ST/市值/流动性/板块二次过滤/行业黑白名单等）；`PE<20` 不改写 `0<PE<20`；未说排除 ST/负PE/北交所默认不排除；仅用户明确要求或先说明获确认时允许增加；用户明确不要求排除以用户为准；提交前逐项核对用户条件 vs 公式实际条件；最终回答默认满足"以下结果仅按你给出的条件筛选，未额外加入其他过滤条件"。
- **百分数阈值归一**：平台涨跌幅/回报率统一小数口径（0.05=5%），"超过5%"写 `0.05`、"跌幅超过3%"写 `-0.03`，禁止整数百分数（命中恒假或全命中）；自然语言百分比默认按展示口径（3/10/20），结果异常再回看口径。
- **区间收益语义**："月涨幅/近N日涨幅/区间涨幅/阶段涨幅/表现最好"默认窗口累计涨跌幅：`涨跌幅("全市场每日收盘价", N)`；行业聚合用 `成分平均汇总(涨跌幅(...), "申万资产所属指数")`；禁止 `平均("每日回报率", N)` 回答月涨幅；算平均日回报须写"近N日平均回报"。
- `confirmDataMulti` 的 `index_title` 是公式唯一合法数据名，公式 result id 是 readData 唯一合法输入；条件确认后不得增删、口径选定不得更改；`delivery_ready: false` 禁止输出最终答案；复杂条件可选 `write_skill_file` 冻结 `filter_spec.json`。

## 公式语法强制规范（硬规则，示例见附录）

1. 数据集与前序变量必须双引号引用，禁止裸变量；仅 `=` 左侧新变量名不需引号。
2. 函数名必须验证：presets 已列直接用，否则先 `searchFunctions`；`取前` 排序仅 `从大到小`（默认）/`从小到大`/`desc`/`asc`；**`LOAD()` 不存在禁止使用**；变量名不得与数据集同名。
3. 左侧禁止与右侧数据集同名（循环依赖 500 → 停止重试，查 dimension：one-row 直接 readData / two 改名重试）；布尔筛选用乘法 `"掩码"*("数据集">阈值)`；嵌套 ≤ 3 层。
4. 禁止为数据集名创建无谓中间变量；变量名 session 内唯一；每条公式独占数组一个元素，禁止逗号拼接；`PARTIAL_SUCCESS` 最小增量重试。
5. 回测硬规则：第一参数必须二维矩阵（一维转二维 `("一维条件")*板块(万得全A)`）；一维 0-1 乘法前 `缺失填零`；必须含信号处理标签。

## 高频默认口径：低 PE + 高 ROE TopN（强制）

用户只说"低PE高ROE选股TopN"未给阈值时**不是歧义场景**，直接执行：`板块(万得全A)`；`PE(TTM)>0` 且 `ROE>0` 排除缺失，不追加非ST/市值/流动性/行业条件；`ROE/PE(TTM)` 从高到低取 TopN；展示排名、代码、名称、PE(TTM)、ROE、ROE/PE、数据日期；披露 ROE 为百分比展示值及未附加其它过滤；用户给定口径时完全按用户。**首次公式调用的 `begin_date` 不得设为当天**：ROE 是报告期数据，默认至少覆盖当前自然年（如 `begin_date=20260101`）；跨年后无有效 ROE 只把窗口扩到最近 12～18 个月重试一次。完整 10 条口径、11 条公式与 readData/Receipt 细则见附录；核心公式：

```text
低PE高ROE_排序值="低PE高ROE_条件"*("A股净资产收益率ROE"/"A股市盈率（PE, TTM）〔估值数据〕")
低PE高ROE_Top10Score=取前("低PE高ROE_排序值",10,返回数值)
低PE高ROE_Next10Score="低PE高ROE_Next10掩码"*"低PE高ROE_排序值"
```

Top20 固定拆 Top10 + Next10；`force_reusable_array` 只含六个最终输出。

## 最终回答合同（强制）

**路由硬闸门**：本轮要求回测、复盘、监控、画线或任何图表 artifact（"放在一张图里""同图比较""绘制成图表"），或命中"低 PE + 高 ROE + 选股/排名 + TopN"，在验证完成后、输出第一条回答前必须：1. 读 `live-page-routing.md`；2. 实际执行 `python scripts/live_page_routing.py route --user-query "用户本轮原话"` 并保留 route JSON（不得仅凭模型判断或因已生成 PNG 跳过）；3. create/existing_page 时先发送完整非终止业务答案，再将最小 page_intent + validated_roles（可选 answer_structure）写入请求执行一次 prepare-validated-page；成功后不重复 handoff/prepare，默认 should_continue 同轮进入 QBV；可选 delegated 只执行一次真实委派；页面失败保留首答并写终态。详见 answer-first.md。

命中 `create` 时优先复用本轮三个已验证 `data_id`。`task_id`/`turn_id`/`user_query`/`source_skill_version` 同时写入请求；同一 role 返回多个 ID 时用 `"data_ids"` 保持顺序和字符串原样。请求至少含 `page_intent`（`recommended_page_type: "equity_factor_screening_ranking"`、`required_roles: ["factor_screening_ranking", "pe_values", "roe_values"]`）与对应 `validated_roles`（完整 JSON 见附录）；run 返回 `validation_receipt_file` 时顶层只写 `"validation_receipts"` 一次。**不要把 Receipt 中含双引号的原始公式再手抄进 `validated_roles[].formula`，也不要把同一 Receipt 重复塞进三个 role**；请求写成合法 JSON，解析失败只修正该文件一次。

用户明确"只要 PNG / 不要网页 / 暂不发布"保持 `none`；只要表格仅是展示约束，不能覆盖回测/复盘/监控/明确建页意图；纯概念解释只回答；弱"看看走势"无明确图表 artifact 保持 `none`。仅无建页意图时答后结束本轮；否则完整非终止首答后同轮继续 QBV，验收后补链接。

## TopN 执行与证据门禁（强制）

固定步骤：①确定资产池；②`confirmDataMulti` 一次性确认指标；③二维数据集与中间结果统一双引号引用；④公式至少生成条件掩码、排序值、TopN 掩码、展示值；⑤只读 TopN 相关数据；⑥核对有效数 = N、排序方向、剔除 0/NaN；⑦拿到明细立即组织答案，不再读大表。

**readData 决策（description 优先）**：含 `全部名称:` 且 ≤ 20 只即最终名单；只问"有哪些"不调 readData；绝不对布尔掩码或 `effective_matches=0` 掩码调 `last_column_full`；已生成 ≤N 行结果直接 `last_column_full`，不要 precheck；大表只保留 TopN 非零行（细则见附录）。

**TopN 证据门禁**：输出榜单前必须满足其一——已 readData 到 TopN 明细，或已读排序字段最后一列可重建榜单；不满足只能说明"筛选公式已执行，但最终明细读取失败，暂不能给出可信榜单"，不得包装半成品；含"TopK/前K"必须验证已按目标方向有序。表格完整性门禁与展示规模合同见附录。

## 窗口比较与频率口径（硬规则）

**窗口比较**："截至昨日的近 N 日统计值"与当日比较判断突破/创新高/低，**必须**用显式日历 `昨天(统计结果, "A股交易日")` 取上一交易日基准并排除当日；跨市场按标的换日历：

```text
基准 = 昨天(最大("全市场每日最高价", 60), "A股交易日")   # ✅ A 股上一交易日基准
```

今日突破 → `最大(...)`、跌破 → `最小(...)`、均线偏离 → `平均(...)`；近N日累计涨跌幅排名（不比当日）→ `涨跌幅(...)`。

**频率口径**：频率决定卡片匹配和 `use_minute_data`，两者必须一致；**分钟频传 `true`，历史日频计算传 false 或省略**；盘中公式仍优先日频数据名由服务端映射；历史与财务计算不开启；实时横截面 TopN 必须显式 `use_minute_data: true`；结果日期含"现在/当前/今天/盘中/实时"时必须是当前交易日。完整频率表与分钟卡片路由见附录。

## 查找链与速查

公式模板：① `recipes/`（免 RU）→ ② `presets/cases_index.yaml`（场景开始必读一次；**卡片条件不继承、命中即用收到即停**）→ ③ `searchSimilarCases`（12 RU 最后 fallback）。`getCardFormulas` 骨架必做中间量标注与条件对齐检查，禁止把 `action_steps` 直接传公式工具。预设资源表、工具参数速查表（参数名错直接 400）、图表与下载、故障排查均见附录。

## 附录索引（quant-standard-appendix.md，按触发条件加载）

| 附录章节 | 触发条件 |
|----------|----------|
| 核心原则与输出定义 / 简单查数不适用 / 直达模式 | 首次进入本流程；1~3 阈值简单选股 |
| 高频默认口径全量 | 命中低PE高ROE TopN（完整口径、11 条公式、readData/Receipt） |
| TopN 全量（结果表/微流程/完整性/再过滤/盘中名单） | 任何 TopN/条件选股；缺列缺行补查；排名后再筛选 |
| 会话/宇宙收敛/条件冻结/参数防漂移（全量） | 本清单对应条目不足以判断细节、或需原文口径与示例时 |
| 预设资源 / Step 0 / Step 0.5 频率全量 | 资产字典/函数/数据集/卡片目录；分钟卡片路由、维度不对齐 |
| 公式语法全量含示例 / 三级查找链 | 公式报错、财务指标公式、取前返回类型、模板选择 |
| 窗口比较全量 / 工具参数速查 / 图表与下载 / 故障排查 | 对应任务或报错排查时 |
