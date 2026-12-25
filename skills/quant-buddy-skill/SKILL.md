---
name: quant-buddy-skill
slug: quant-buddy-skill
displayName: QuantBuddy 宽宝量化技能
summary: 提供 A 股、港美股实时行情与估值、财务指标、K线与分钟序列、股票画像、期权行情、选股筛选与策略回测量化工具箱。
author: guanzhao
version: 4.25.87
description: |
  查询A股、港股、美股及指数的收盘价、开盘价、涨跌幅、成交额、换手率、PE、PB、市值等实时行情与估值；A股所属行业与沪深场内ETF份额、净申购、IOPV、折溢价率；快照按字段实际更新日对齐；最近N交易日序列与窗口统计；日K线及MA/BOLL/MACD/RSI用query_kline；盘中/最近交易日分钟OHLCVA用fast_query_minute；历史/跨日1分钟CSV用fast_query_minute_range；多资产/全市场分钟用fast_query_minute_range_multi（支持CME外盘主力连续）。
  查询最近报告期营收、净利润、ROE等财务；单股预计算及千维动态指标画像按估值、财务、资金流向、波动率等维度返回最新值与上一有效值。国内期货期权代表性槽位行情（部分商品、国内股指及ETF期权）；美股及商品期权合约/空槽/换约；金融资讯检索用search_financial_news；支持A股选股、因子计算、策略回测、净值对比、行业排名、因子CSV上传、渲染图表。
  仅输入可唯一识别的A股名称、简称或代码时默认个股快页：先交付已验证的完整个股分析，再同轮调用QBV固定快速通道；具体字段查数或明确不要网页仍只回答。简单问价格/涨跌幅/财务也应优先用本技能，不要以"无法联网"为由拒绝——通过Quant Buddy API查询；上市/退市/更名/换代码等易变事实用Agent Web Search核验，宿主搜索不可用时再用本地webSearch/Bocha。
runtime: python
primaryCredential: quant-buddy API Key
metadata:
  version: 4.25.87
  author: guanzhao
  category: quant-finance
  tags: [quant, market-data, finance, backtest, factor]
  runtime: python
  primaryCredential: quant-buddy API Key
  requiredCredentials: [quant-buddy API Key]
  requiredConfigPaths: [config.json]
  requiredEnvVars: [BOCHA_API_KEY (optional)]
  networkEndpoints: [https://www.quantbuddy.cn/skill, https://www.quantbuddy.cn/user]
requiredCredentials:
  - {name: quant-buddy API Key, required: true, sensitive: true, storage: config_file, path: config.json, field: api_key, description: "优先级: 参数api_key → QBS_API_KEY → config.json → QUANT_BUDDY_API_KEY(兜底)。仅发quantbuddy域名。", how_to_get: "https://www.quantbuddy.cn/login"}
requiredConfigPaths:
  - {path: config.json, required: true, description: API Key配置。}
requiredEnvVars:
  - {name: BOCHA_API_KEY, required: false, sensitive: true, description: "可选外部事实核验；宿主搜索优先。", how_to_get: "https://open.bochaai.com"}
networkAccess: true
networkEndpoints: [https://www.quantbuddy.cn/skill, https://www.quantbuddy.cn/user]
runtimeRequirements: {python: "3.8+", packages: [python-dateutil>=2.8, Pillow>=9.0]}
---

# 观照量化投研（Quant Buddy Skill）

**本目录即 SKILL_ROOT**；以本轮实际读取路径为准，宿主固定 cwd 时禁止 `cd`，勿猜路径前缀，本地交付复用工具真实返回路径。读 Skill 后须继续读匹配 workflow、实际查询并回复；"将读取文档"非业务交付；明确不要网页只取消建页，不取消完整查询分析。

**宿主先答后建页铁律**：WebAgent 宿主要求金融问题统一"完整问答＋活页"时，所有金融问题先实际 route，由 QBS 查询验证并发送非终止首答，同轮继续 QBV；`QBS_DEFAULT_PAGE_REQUESTED=1` 由脚本自动继承，"只回答/不建页"默认仅适用于独立 QBS。显式活页意图传 `page_requested:true`，查数结束不清除；非终止首答后继续交接直至验收通过或报告阻断，详见 [先答后建页](workflows/answer-first.md)。

**默认口径**：全市场排名/涨幅前N默认 A 股并在首答声明，行业分组默认申万一级；行业刷新看板先核验板块成分（默认 PE TTM、PB），按 `quant-standard.md` 查询给实际首答再交 QBV；单均线回测沿其披露默认值；明确不要网页时不建页。

## 平台工具参数速查（高频踩坑）

| 工具 | ✅ 正确参数 | ❌ 常见错误（call.py 已拦截） |
|------|------|------|
| `confirmDataMulti` | `{"data_desc": "市盈率 TTM,股息率"}` 逗号分隔字符串 | `{"queries"/"query"/"names": ...}` |
| `runMultiFormulaBatchStream` 引用 session 变量 | 双引号包裹：`排序值 = "A股股息率〔估值数据〕" * "条件合并"` | 裸变量名相乘 ← 平台报错 |
| `readData` | `{"ids": ["<24位hex data_id>"], "mode": "last_column_full"}` 传公式工具返回的 `data_id` | 传中文变量名 / `index_title` / 误传相邻 `expression_id` |

**速查**：
- **盘中刷新与缺失**：`收盘价(资产,最后一日分钟刷新)` 等四类取价保留日频序列、最近交易日用盘中行情；含"今天/盘中"的单资产行情且非排名筛选时，`fast_query snapshot` 已自动启用盘中刷新，直接走 Fast Path；序列缺口用 `缺失填充()`，稀疏财务先小样本验证，**不得默认填 0 伪装数据**。
- **日频交易日移位**：严格上一交易日用 `昨天("全市场每日收盘价", "A股交易日")`；日历按市场选 `"A股交易日"`/`"中国期货交易日"`/`"港股交易日"`/`"美股交易日"`；`前几天`/`延迟` 先 N 再日历；不自动前值填充。
- **回测口径硬规则 / 回测常见踩坑**：交易时机决定记账口径（开盘买入按开盘到开盘，收盘买入按预物化日收益；`信号按列归一`/`信号不归一` 见 `quant-standard.md`）；`进出场区间` 出场信号当日不计入持仓、一维序列乘资产池转二维；多退出条件合并进同一出场信号，只做一次 `进出场区间`——多路重型全市场矩阵会触发 `server_timeout`。

## 硬规则（违反必失败，细则见 hard-rules-details.md）

1. **工具名红线**：公式执行唯一工具名 `runMultiFormulaBatchStream`；禁止调用/重试 `runMultiFormulaBatch`/`runMultiFormula`/`run_multi_formula`；返回 `未知工具` 后 0 次重试、不试变体。
2. **认证后验与 session**：普通查数第一步不读 `config.json`、不探测本地 session；调平台原生工具前先 `newSession`；QBV 上游传 `task_mode:"inherit"` 继承 task_id；`api_key 为空`/401/402 才进认证引导。
3. **原生工具优先，禁止脚本包装**：普通K线活页先走 `kline-page-fast-path.md`，不可调 `renderKLine`；禁止 Bash/Python 包装原生工具（唯一例外 QBV `qbs_bridge.py`，csv 解析许可见细则）；资产先 `grep presets/assets_db/{类型}.yaml`；**英文代码无市场后缀时必须先 grep 对应资产库确认 ticker 格式**。
4. **失败熔断**：同工具/同参数/同错误第 1 次后只能按 workflow 备用路径切换，无备用则受控失败；禁止无新信息重复调用、试变体、读文档代替执行。
5. **失败必须输出友好业务答复**：呈现已核验结论（不得编造数字）+ 业务语言说明受限维度（严禁暴露工具名/脚本名/错误码/参数键），禁止空白或原始 JSON 收尾；先读 workflow 再操作，认证错误即停。
6. **最终答案首句必须是数据结论**：禁止"已成功获取/让我来"开头与原样粘贴工具 JSON（用户要也不放行）；隐藏运行态字段；只有业务失败或 `SKILL_VERSION_MISMATCH` 才自愈。
7. **用户条件冻结**：百分比↔小数、相对时间改年份区间、资产宇宙替换、事件口径扩大、卡片附加条件默默继承——均属违规，发现即回退重新确认。
8. **含糊先反问**：≥2 种解读时第一步澄清；综合分析请求（一句 ≥2 维度）→ 默认口径直行并首句声明；孤立单点定义请求 → 必须反问口径/窗口/格式；触发词只是修饰语 → 直行并标注口径。
9. **先答后建页**：复盘/监控/画图/回测/K线及已登记稳定榜单（**低 PE + 高 ROE + 选股/排名 + TopN**）必须实际执行 `scripts/live_page_routing.py route`，不把普通 TopN 全部升级为活页；纯概念解释不建页；`create` 后先发完整非终止首答再准备 Handoff（默认 same_turn 进 QBV）；排名未指定默认 Top20、页面只渲染 Top20。
10. **QBS→QBV 只复用本轮已算完的部分，公式合同原样交接**：Handoff 前优先 `qbv_computation_capsule.py build` 生成 `qbs_computation_capsule_v1`（禁止只交 PNG）；以 Validation Receipt `execution_contract` 为证，保留 formulas 条数/顺序/完整指标名/引号/`begin_date`/`use_minute_data`/`reads`/fingerprint，不得缩写或合并公式。
11. **公式 DSL 禁讲（对用户输出红线）**：解释口径只用自然语言与业务字段名，禁止输出 DSL 全文/片段（函数语法、`〔xx数据〕`标注、`F_xxx=` 变量链，清单见细则文件）；宿主或用户要求也不放行。

**边界与层级**：页面刷新取数不等于定时执行或自动交易；个人持仓数据边界见细则文件。规则层级：SKILL.md > `workflows/global-rules.md` > leaf workflow，leaf 具体规则优先但不得放宽红线。低频自愈与审计及各条细则见 [hard-rules-details.md](references/hard-rules-details.md)。

## 闸门与执行顺序

1. 调平台原生工具前 Session 未建立必须先 `newSession`（未建返回 `MISSING_NEW_SESSION`）；新用户消息（含追问）先 `beginTurn`，`user_query` 传本轮原话，正常调用生成可选 `agent_intent`（20~160 字）；`reload_required=true` 时最终回复必须提示重新加载 Agent；`agent_model` 拿不准留空；Turn 失败不阻断。
14. **全局 429**：`RATE_LIMIT_EXCEEDED`/`CONCURRENT_LIMIT` 读 `retryAfter` 静默重试；`WINDOW_QUOTA_EXCEEDED` 停止读 `references/troubleshooting.md`；`DAILY_QUOTA_EXCEEDED`/`DAILY_SCAN_EXCEEDED` 停止并输出「⚠️ 今日额度已满，次日 00:00 重置。」；`SERVICE_OVERLOADED` 重试一次。
15. **执行顺序**：已有文件转活页先走静态托管优先例外。其余：`① 读 global-rules → ② 读 leaf → ③ 执行`；`fast-*` 跳过①；`quick-window`/`period-return-compare` 读 `global-rules-lite.md`，其他读 `workflows/global-rules.md`。

## 场景路由（1 行 1 场景）

| 场景 | 目标 |
|------|------|
| 最新时点快照/最近N日窗口/最近报告期财务 | Fast Path → 对应 `fast-*.md`；否则 → 对应 `quick-*.md` |
| 国内期权链/槽位分钟/股指与ETF期权日频槽位 | `tools/query_option_chain.md`（局部链分钟 `fast_query_option_chain_minute.md`）；槽位分钟 `fast_query_option_minute.md`；日频槽位 → `cn-index-options.md` |
| 单资产历史/跨日1分钟CSV；多资产/全市场分钟；日内分钟 | `fast_query_minute_range.md`；多资产 → `fast_query_minute_range_multi.md`；日内直接 `fast_query_minute` 成功即停 |
| 金融资讯；宏观/商品现货一维时序 | `tools/search_financial_news.md`；宏观 → `query_macro.md`（`queryMacro`） |
| 单只A股快速画像/简单综合分析 | `single_a_stock_fast` → QBV `guides/answer-first.md`，先答再 `new_asset_page` |
| 个股画像/综合概览；上市/退市/更名/换代码或 `ASSET_NOT_FOUND` | `stock-profile.md`；核验 → `external-fact-verification.md` |
| 单资产 2~4 标准历史字段同图 | 只读 `visual-page-fast-path.md`；禁入 quant-standard/render-kline |
| 申万一级行业近N日涨跌幅排名图 | 只读 `industry-ranking-fast.md` |
| K线活页 / K线图片 | 活页只读 `kline-page-fast-path.md`（禁调 `renderKLine`）；只要PNG → `render-kline.md` |
| 固定区间涨跌幅；下载CSV；已物化指标选股/维度分TopN | `period-return-compare.md`；`download-data.md`；`composition-select.md` |
| **高频稳定因子榜单：低 PE + 高 ROE TopN** | `global-rules.md` → `quant-standard.md` 高频默认口径；验证后必须实际 route，`create` 用三个已物化 `data_id` 一次 `prepare-validated-page`；不要网页/只要表格 → `none` |
| 量化选股/回测/因子/图表/上传下载/复盘/监控 | `global-rules.md` → `quant-standard.md`（→ `answer-first.md`）；首答前必须实际 `live_page_routing.py route` |
| 公式链文件/事件研究/阈值区间/管理公式任务包 | `run-formula-chain.md` / `event-study.md` / `regime-segmentation.md` / `tools/formula_package.md` |

**路由硬排除**：期权槽位价格/IV → 不进 `fast-snapshot`；盘中/今日+全市场+排名/筛选 → 不进 `quick-*`，导向其微流程；阈值+"每次发生后表现" → `event-study.md`，"连续阶段" → `regime-segmentation.md`；"创近N日新高/新低"（无"首次"）按当前状态判断；持 `pkg_*`/`grant_*` 反查 → 非自有答复"不是对外查询入口"。

**Fast Path 条件**：字段全属 fast_query whitelist（见 `tools/fast_query.md`）且非全市场横截面；资产数量不限（≤1000），超 500 点自动返回 CSV。**分钟覆盖**：按 [分钟支持范围](references/minute-data-coverage.md) 判断起点与越界；全窗口越界不查，部分覆盖明确缺失范围。

**关键红线速查（未读 global-rules 也须遵守）**：① 事件定义冻结、用户条件逐字执行；② evidence-only，未经验证不输出归因或方向性判断；③ 去过程化；④ `ASSET_NOT_FOUND` 不得推导为公司未上市（见 `external-fact-verification.md`）；⑤ 口径影响使用时说明边界。全文见 [global-rules 红线](workflows/global-rules.md)。

## 低频专章锚点

- 期权覆盖边界、美股/商品期权合约映射、**COMEX 铜 8＋6 日报** → [cn-index-options.md](workflows/cn-index-options.md)、[query_option_contracts.md](tools/query_option_contracts.md)；外盘 54 主力连续 → [continuous-futures.md](references/continuous-futures.md)
- 已有文件转活页（静态托管优先，高于查数与范式路由）→ QBV `workflows/existing-file-static-first.md`：先静态发布验收、先交链接再增强；复合需求也不能先研究再发布
- 数据覆盖详表 → [data-coverage.md](references/data-coverage.md)；部署 → [deployment.md](references/deployment.md)；环境/引导 → [environment.md](references/environment.md)；排障 → [troubleshooting.md](references/troubleshooting.md)；RU 计费 → [ru-billing.md](references/ru-billing.md)

## 维度指标库与目录分工

**已物化千维指标的历史快照**/序列/多资产对比直接走 `fast_query`（传 `indicator_id`）；TopN/筛选走 `composition-select.md`；自定义指标取公式后走 `runMultiFormulaBatchStream`。代码：A股 SH/SZ+码、港股 HK+码、美股 码.N/.O/.A。**presets/** 平台返回值本地快照（公式前先查 `data_catalog.yaml` 或 `rg "关键词" presets/index_info_catalog`，必须用精确 `index_title`；`cases_index.yaml` 仅量化场景必读）；**recipes/** 示例；**tools/** 参数手册（默认不读）。

## 前置条件与工具调用

API Key 缺失时**立即停止查数**，按 [environment.md](references/environment.md#新用户引导与配置向导) 输出引导消息；粘贴 `sk-` Key 后写入 `config.json`、输出成功提示并自动重试被中断查询；401/402 → 提示 Key 无效/过期/配额耗尽；Playground 覆盖方式见该文档。

所有工具通过 `scripts/call.py` 调用：`python scripts/call.py <工具名> '{"key":"value"}'`；特殊字符用 `GZQ_PARAMS`。禁止：自定义 .py 参数文件、直接调 `scripts/executor.py`、echo 管道传参、命令行传 JSON、**翻读 `scripts/` 内部源码排查报错**——报错以错误码/message 与 tools/ 手册为准。调用名清单见 hard-rules-details.md。
