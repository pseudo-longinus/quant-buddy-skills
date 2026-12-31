# CHANGELOG — quant-buddy-skill

按版本从新到旧排列；条目日期记录版本变更整理日期，测试及正式发布状态以对应 release-report.json 为准。
历史记录用于追溯；当前规则以 `SKILL.md`、`workflows/`、`tools/` 和 `references/troubleshooting.md` 为准。

---

## [4.25.90] — 2026-12-31

- 新增盘中快速选股标准工作流与多因子公式前置规范化能力，自动修正常见公式语法与盘中缺失估值字段兼容问题，显著提升盘中选股首轮出数成功率与响应速度。
- 在外部事实核验流程中新增金融快搜规范，支持权威信源并行检索、先结构化缩圈再补搜及样本口径透明声明，提升公告、研报与异动资讯的检索效率。

## [4.25.89] — 2026-12-29

- 同步更新 A 股、港股、美股及期货本地基础资产代码库，补齐近期新增标的并清理退市与长期失效合约，提升标的识别准确度。

## [4.25.88] — 2026-12-28

- 精简技能触发描述并下沉执行细节，降低常驻上下文占用并提升行情、估值、财报、选股与回测等场景的路由准确度。
- 明确单一 A 股分析入口归属，避免多技能重复触发，提升个股研究响应效率。

## [4.25.87] — 2026-12-25

- 精简主技能说明书与金融研究标准核查清单，大幅减轻常驻上下文占用并提升常规查数与研究响应速度。
- 新增本地字段目录、静态前置校验与不可变取数收据机制，提前拦截常见参数与字段误用，避免重复查数与无效重试。
- 优化大体积查询输出处理：超过阈值的原始数据自动落盘并返回紧凑摘要与 CSV 统计信息，降低上下文膨胀。
- 打通研究取数到活页生成的结构化交接与任务账本复用机制，研究阶段已验证的数据与指标可直接交接给活页复用，显著减少重复计算与等待时间。
- 强化缺失或未上市标的的处理边界：遇到查无数据或尚未上市的标的时直接如实说明，不再为其强行生成空白或占位活页。

## [4.25.86] — 2026-12-15

- `query_option_contracts` 增加 `daily_report` 并支持 COMEX 铜期权资产名及 `HG.CMX`，读取 8＋6 盘后日报、独立的下一开盘前决策快照及正式监控链接。

## [4.25.85] — 2026-12-11

- 新增金融资讯搜索 `search_financial_news`（成功每次 1 RU）和免费来源目录 `list_financial_news_sources`，支持原始发布时间窗口、语义及来源筛选。
- 同步 `昨天`、`前天`、`明天`、`后天`、`前几天`、`延迟` 的交易日历参数、严格取值与缺失填充规则；修正函数配置与函数索引，A 股日频突破基准改用显式交易日历，并列明 A 股、中国境内期货、港股、美股各自的日历数据名。

## [4.25.84] — 2026-12-10

- 更新美股、港股、A股、指数与期货本地资产库（`presets/assets_db`），补充近期新上市标的与新增别名，提升简称与代码识别的覆盖面。

## [4.25.83] — 2026-12-09

- 优化数据口径与计算逻辑的对外表达规范，统一使用自然语言与业务字段说明统计口径，提升可读性。
- 收紧数据返回与调试信息的展示边界，仅呈现面向研究的业务字段、数值、日期与单位。
- 细化实时数据配置的查询与管理边界，引导用户通过页面本身查看字段与更新状态。

## [4.25.82] — 2026-12-08

- `guard_calculation` 新增 `formulas` 参数：本批公式全部已在同一 `contract_hash` 下成功执行过（`record_formulas` 仅 `code==0` 后写入）即放行且不消耗探索预算；Formula Package 验证/注册不再被 `RESEARCH_CALCULATION_LIMIT` 连坐拦截，探索上限不变。`executor.py` / `quant_api.py` 调用点传入 `formulas`，QBV 副本 `research_contract.py` 同步。
- `live_page_routing.prepare_validated_page` 接受并透传 `source_skill_id_status`（此前经 `**params` 动态分发收到该字段会 TypeError）；`qbv_computation_capsule` 函数签名容错同步。
- 新增 `tests/test_quota_decoupling_signatures.py` 覆盖配额解耦与签名容错（QBS 315 passed）。

## [4.25.81] — 2026-12-07

- `live_page_routing` 新增 A 股唯一口语简称解析：精确官方全名/代码/别名优先命中，精确零命中后才按「尾部后缀剥离 + 全 A 股词表唯一 + 全目录前缀唯一」双重校验解析口语简称（如 `康盛` → `康盛股份 SZ002418`）；行业/停用词黑名单（`龙头/出版/交通/园林/未来/智慧/城市/券商/股票` 等）直接拒绝，`光明/石化` 等前缀歧义与 `TCL` 等 HK/US 精确命中不回退简称推导；A 股词表按路径缓存。与 WebAgent 宿主 `catalogAsset` 判定规则严格对齐，消除口语简称个股快页 `FAST_PAGE_REPLY_MISMATCH`。
- `index_info_catalog` 交易日目录名称修正与补充：`中国交易日` 更名 `A股交易日`、`美国交易日` 更名 `美股交易日`，原交易日记录拆分新增 `中国期货交易日`，新增 `港股交易日`；manifest 总条目同步至 2781，`SKILL.md` 索引条数同步。

## [4.25.80] — 2026-12-03

- `live_page_routing` 兼容 WebAgent 显式活页风格预设选择：选择固定预设风格时不再被固定模板单股快页劫持。
- A 股资产库补充 28 只场内 ETF 并修正 2 只 ETF 名称（`presets/assets_db/stock_a.yaml`）。

## [4.25.79] — 2026-12-02

- `live_page_routing` 新增 `independent_new` 显式声明：独立新建时仅认显式 page_reference，阻断问一问注入的前导参考页 URL 把建页劫持成原位更新；路由契约单测同步覆盖。
- 分钟数据能力补充：新增分钟聚快照契约与指数分钟频查询支持，分钟区间/多标的文档补齐复权因子返回与开始时间口径。

## [4.25.78] — 2026-11-28

- 新增宏观及一维时序指标快捷查询（`queryMacro`）与 `query_macro` 数据授权支持，同步工具文档与 RU 计费说明。
- 整理宏观核心指标目录并移除无效数据（`manifest.yaml` 总条目同步至 2745），修复对应目录契约单测。

## [4.25.77] — 2026-11-26

- `fast_query` 新增 A 股沪深场内 ETF 基金份额、净申购、参考净值（IOPV）与折溢价率查询支持，同步更新指标目录、工具文档及 `test_fast_query_etf_contract.py` 契约单测。
- 更新 A 股与美股资产库并修复部分资产名称，补充 `tests/test_update_assets_db.py`。
- 补充 `SKILL.md` `summary` frontmatter 字段以适配 SkillHub 展示。

## [4.25.76] — 2026-11-26

- `formula_package` 放开并适配分钟公式包（`use_minute_data: true`）：在登记入参中支持布尔值 `use_minute_data` 并原样透传落库。
- 同步取价函数盘中刷新与全市场分钟数据源映射合同规范，补充 `test_formula_package_mode_contract.py` 单测。

## [4.25.75] — 2026-11-24

- `fast_query` 新增千维全历史物化指标查询支持（历史快照、序列、与标准字段混查及数据授权），同步目录、文档与契约测试。
- 同步海外期货日频比例前复权覆盖至 54 个主力连续（纯日频 40 个，补充 `BP.CME` 别名与说明）。

## [4.25.74] — 2026-11-24

- 在 `research_contract.py` 新增面向 `selectByComposition`（`selection_source: "composition_select"`）的平台已物化 TopN 审计分支：保留样本总数、快照日期一致与排序/字段校验，不再强求全市场逐行 `coverage_rows`，同时继续拦截原始自定义条件滥用分数代理。

## [4.25.73] — 2026-11-24

- 对齐千维计算平台新语义指标目录（同步 `presets/dimensions.yaml` 及 24 项新 `screen` 指标标识），改为本地目录优先检索、命中直调 `selectByComposition`，并同步更新工具与工作流文档及契约测试。

## [4.25.72] — 2026-11-23

- 新增 `fast_query_option_minute` 工具，支持国内商品、股指及 ETF 期权槽位 1 分钟行情与自算 `self_iv`/`self_delta` 查询（含夜盘时段及可选 `include_contracts` 换约信息）。
- 支持海外期货 53 个主力连续日频比例前复权及 14 个自聚合外盘主力日频换月/合约信息（`future_context`），并同步更新分钟覆盖与换月口径说明。
- 移除回复中强制透出内部工具名和错误摘要的规则，并在 `call.py` 增加脱敏静默错误遥测，避免向用户暴露内部报错细节。
- 将选样、筛选、汇总和拼接数据的解释纳入全局回答规则，并同步至 `SKILL.md` 关键红线速查与 `global-rules-lite.md`，覆盖 Fast Path、窗口序列、排名与期权等场景；同时将具体期权标的清单收敛到 `workflows/cn-index-options.md`。
- 记录三个已可读的ETF期权日频槽位标的及查询路由，区分ETF现货、期权槽位行情、具体合约映射和完整期权链。
- `getIndicatorFormulas` 配合服务端移除 `batch_hint`：仅返回完整公式，执行时按原顺序每 20 条切批，统一任务与执行参数，并保留本批全部输出供后续批次复用。

## [4.25.71] — 2026-11-18

- 增加公司信息需求交接及漏传校验，贯穿准备、保存、校验与 Job 身份；普通选股和“不要网页”沿用原路由。
- 默认主营业务＋近期事件、约300字，也支持指定主题；引用已验证选股结果，由活页官方模块异步查询，不影响量化首答、筛选和排名。
- 交付回复说明异步加载及卡片积分入口，收费提示沿用 QBV 接口回执且只提醒一次；未生成不宣称成功。
- Test 验收通过，正式 Skill 包已发布。本次为发布后日志归档修正，已发布 tag 和 ZIP 保持不变。

## [4.25.70] — 2026-11-16

- 从资产数据库同步五类资产预设，共 10056 条；更新股票名称与别名，新增 41 条指数，按现有删除标记及半年有效期规则过滤记录。
- 配合发布器修复 SkillHub 渠道包：仅上传副本设置 `_channel=skillhub`，GitHub 发布目录保持 `_channel=github`；已有安装配置不自动迁移。

- query_kline指标输出统一四舍五入到最多3位小数，快捷查询与授权取数保持一致，原始OHLCV及缺失值语义不变。
- query_kline快捷查询改用asset，支持名称、简称和多种代码格式，复用fast_query资产匹配；旧ticker请求保留兼容，响应提供asset_resolution。授权继续只固定窗口和指标。
- 明确国内期货期权槽位行情包含沪深300、上证50、中证1000，补充数据列与期权品种代码映射及查询路由。
- 区分槽位行情、具体合约映射和完整期权链；股指合约映射接口限制不得推导为没有股指期权行情。

## [4.25.69] — 2026-11-13

- 日K线授权注册不再冻结ticker：只保存窗口与指标，页面每次传asset，兼容asset_info式可复用模板。
- QBS快捷查询仍传标准ticker；交给QBV的授权合同去除资产，验证样例与页面默认asset放合同外，切换资产无需重注册。

## [4.25.68] — 2026-11-13

- 新增query_kline工具注册、调用合同与日K线活页快路径；直接取得OHLCV和服务端MA/BOLL/MACD/RSI/成交量均线，省去自写公式和图片绕路。
- 与QBV的query_kline数据授权对接，保留先答后交接、实际数据日期与口径核验；基础2RU，含任意计算指标整次3RU。

## [4.25.67] — 2026-11-12

- 新增“按成分广播到个股”函数索引与示例，同步资产库和数据目录。
- 补充四类取价函数的末日分钟刷新、盘中口径及公式包登记规则。

## [4.25.66] — 2026-11-10

- 补充活页公式包/数据授权与页面 owner 一致的提交及复制规则；归属拒绝沿用原 `message` 给出正确注册身份、完整 ID/签名替换和重提步骤。
- 说明页面管理员预览并明确确认后转接原资源、共享引用及计费影响，以及沙箱实例的暂行边界；复制始终使用目标用户独立资源。

## [4.25.65] — 2026-11-04

- 页面优先宿主的路由结果不再同时返回 `reply_mode_after_visible_answer:"page_followup"`，避免与 `delivery_mode:"page_first_fast"` 冲突导致 `NEW_ASSET_PAGE_REPLY_MODE_CONFLICT`；旧宿主兼容字段保持原行为。

## [4.25.64] — 2026-11-04

- 单只 A 股快页路由新增 `delivery_strategy:"page_first"` 与 `delivery_mode:"page_first_fast"` 提示；页面优先仅在宿主开关启用时生效，要求直接消费紧凑 JSON 且禁止截断或重复读取证据文件，旧宿主继续使用先答后建页。
- 个股综合观察统一融合行情交易、盈利水平、增长与现金流、可靠公开背景；说明印证、矛盾、观察条件和证据缺口，不再另起“背景与关注点”。

## [4.25.63] — 2026-11-03

- 更新板块字典：来源扩充至 745 条记录，新增“国内期货”“境外期货”和“26三季报预增”，并校正常用申万二级行业名称。
- 外盘期货分钟数据支持主力换月事件；明确日频换月信息缺失时不使用分钟事件补齐，接口参数、授权、缓存和计费规则不变。

## [4.25.62] — 2026-10-29

- 同步资产库与数据目录预设；排除示例数据，并保持美股期权独立分类。

## [4.25.61] — 2026-10-27

- 补充CME Group外盘期货分钟支持、13个ticker逐品种起点、Chicago会话日及请求/授权示例；同步os_future客户端参数校验与多资产市场枚举。沿用既有缓存、导出、授权和计费，不改变既有分钟接口返回合同。

## [4.25.60] — 2026-10-23

- WebAgent 联合修复上线：评测器等待运行态与页面稳定、合并可见回复、按真实调用判定检索，并使用三票中位数评审（E1）。
- 宿主统一解析纯文字、不联网、不要网页约束，禁用对应工具与页面动作；续跑超限时保留业务首答和页面状态（E2/E3）。
- 页面恢复优先保留已验证数据，发布失败外显原因与下一步，废弃路径提示正确命令（E4/E5）。
- A0 消融开关默认保持正式行为；宿主单股快页资产 hint 与 QBS 路由一致，用户明确不要网页时不强制快页（F1/F3）。
- 页面构建加入有限修复预算，计划冲突自愈，公网验收限时重试并提供只读复核命令（F2/D1–D3）。
- QBS 快页路由接受宿主已判定的单股资产 hint；“今天的某股票怎么样”去除时间状语后仍按该股票快页处理。
- fast_query 活页读取统一使用 QBV `snapshotRows` 口径，LIVE 模块空数值进入发布验收失败（阶段 1 小修复）。
- 同步回测交易时机与“信号不归一”目标仓位语义说明，避免隔夜收益与暴露口径误判。

## [4.25.59] — 2026-10-21

- 明确回测交易时机同时决定成交时点与收益率记账口径：开盘买入按开盘到开盘收益记账并包含隔夜跳空，收盘买入按预物化日收益率记账；极端单日收益需先用同交易时机基准核验。
- 明确`信号不归一`的目标仓位/目标暴露语义：0-1择时、0.3等目标仓位和已处理持仓矩阵不得强制归一；多资产总暴露可大于1，float64溢出保留`+inf`/`-inf`。
- 同步`config_support_function`回测函数说明与示例，修正“板块等权+信号不归一”的矛盾示例；补充等权组合、目标仓位和次日开盘买入的区分规则。

## [4.25.58] — 2026-10-20

- 合约查询工具扩展国内商品期权，沿用asset、snapshot/window和option_contracts授权；补充真实标的期货、决策日、active/empty及空槽切换语义。
- 日期遵从市场时区及品种夜盘所属交易日；行情与合约按实际日期对齐。国内功能依赖新增dataServer任务及配套skill_server部署，本地维护不代表服务上线。

## [4.25.57] — 2026-10-14

- 对齐 LIVE / SNAPSHOT 兼容交接说明：查询类型 snapshot 不直接决定页面标签，复用已有来源、实际字段日期、render_mode 与已验证角色，不增加必填字段或查询。
- 页面标签覆盖为非阻断诊断；信息不足保留未识别状态，不为补标停止首答、重复取数或降低研究内容质量。补标相关改动只调整 QBS 工作流说明。
- 新增fast_query_minute_range_multi工具路由、宿主Schema、参数校验与场景入口，外部用assets/asset/market，沿用服务端资产匹配。
- 复用分钟读取器处理多资产JSON和url型CSV长表，保留交易日、ticker、UTC时间戳、空值及警告；不改变旧单资产接口合同。
- 文档明确交易日滚动、当前交易日、每日分钟筛选、历史/实时拆分及同名QBV数据授权；发布及部署状态以 release-report.json 为准。

## [4.25.56] — 2026-10-14

- 单只 A 股分类器识别“宿迁联盛个股分析”“个股分析宿迁联盛”等普通综合分析表达，供 QBV 数据交接与快页写入前复核；附加指标、历史窗口或定制展示仍走原有定制页路由。
- 对齐入口与先答后建页文档：保留显式 page_requested 建页意图，完整非终止首答后继续 QBV；明确不要网页优先，额外窗口不因不适用快页而退为纯文字。

## [4.25.55] — 2026-10-12

- 参数转换收敛到skill_server：Celery沿用ticker/日期/slots/mode五字段，dataServer不加query_type；snapshot复用已有baselines按实际日分组补查原任务。
- query_option_contracts使用asset/query_type：snapshot每槽最新已生效，window以lookback_days自然日滚动。
- 复用既有名称/简称/代码匹配，提示仅覆盖部分美股期权；保留实际trade_date及11项扁平字段，changes含去重首条基准，仅实际缺口返回notes。
- 支持QBV option_contracts数据授权，冻结标准资产/槽位/查询规则，不冻结日期；纯assignment及同表前序查询，无额外检查。
- 对齐宿主工具Schema、注册测试和使用说明；需部署新版skill_server，无需升级dataServer协议，未正式发布。

## [4.25.54] — 2026-10-10

- 在 CLI/Python API 保存 task/turn 计算次数，防止换会话绕过选股重算上限。
- 限制选股研究的反复调试；收尾时保留原策略和缺口，同轮交接部分研究或方法页。
- 最近涨停日基准先做交易日序列与量纲验证；缓存结果不可核实时停止，不使用 Unicode 空白绕缓存。

## [4.25.53] — 2026-10-09

- 冻结筛选条件并审计公式、名单与日期；缺失条件按部分研究交接，不宣称全部符合。
- 保留被用户确认的原文，核对严格比较符和单位换算；兼容明确的自然语言比较词与组合单位换算。完整筛选要求逐行股票池覆盖与字段实际日期证据。
- 增量传递 research_contract、research_status、delivery_kind；旧记录按 unknown 处理，保留实时要求。

## [4.25.52] — 2026-10-08

- 新增 171 条宏观指标目录记录，并更新目录清单与说明。

## [4.25.51] — 2026-10-07

- 更新国内期货历史分钟覆盖起点为 2005-01-04，与正式分钟接口覆盖一致。
- 明确 30 分钟K线由原始 1 分钟数据受控派生，并保留来源间隔、交易日和时区元数据。

## [4.25.50] — 2026-10-07

- 排名任务分离全量计算范围与页面展示范围：未指定数量时默认只展示 Top20，参与全市场计算的数据仍保留用于覆盖率、百分位和排序。
- 排名活页默认使用动态 `Formula Package/Data Grant` 运行时，不因股票池较大而降级为静态快照；仅在明确要求快照或动态路由验证失败且已说明时使用快照。
- Handoff 新增并校验 `universe_count`、`display_count`、`rank_limit`、`render_mode` 和 `artifact_scope`，避免大样本计算阻断活页生成。

---

## [4.25.49] — 2026-10-03

- read_data 指引按场景补齐：质量检查使用 `signature` / `precheck`，最新完整截面使用 `last_column_full`，最新摘要使用 `last_day_stats`，连续区间使用 `range_data`，稀疏资产使用 `per_asset_sample` / `last_valid_per_asset`；新版指引不再展示旧的抽样模式。
- `signature` 质量查看结果补充 `recommended_read_modes` 场景提示，帮助 Agent 选择后续读取方式；提示不强制后续调用。

## [4.25.48] — 2026-09-30（已发布）

- 发布状态修正补丁：保留 QBS 4.25.47 的功能内容，补齐正式发布后的 Changelog 状态并提升补丁版本。

## [4.25.47] — 2026-09-29

- 个人持仓持久化前明确公开访问范围；不误承诺私有权限、定时执行或自动交易。
- 事件窗口改为原始日行情CSV独立验算，校验实际端点、完整观察数和分组样本；修正资产池数字权重错误示例与短窗漏值计数规则。
- 接收 WebAgent 默认建页策略并贯穿路由与交接，金融查数、近况与概念问题先完整回答，再同轮生成活页。
- 明确只回复文字或不要网页仍优先；未启用宿主默认建页策略时，保持独立 QBS 路由兼容。
- 统一快照、短窗、K线与通用量化的先答后建页顺序，移除旧委派/结束规则；保留首答时间窗，按真实观测数说明口径。
- 普通K线活页改走 QBS fast_query OHLCV → QBV candlestick 运行时面板；仅明确只要PNG/图片时保留 renderKLine 图片路径。
- K线首答窗口、预热裁剪、OHLCV完整性与均线日期对齐合同明确化。

---

## [4.25.46] — 2026-09-29

- 测试环境候选版本，待官网验证；保留后续文案质量回归。
- 简单单股综合分析延续快页；限制风险结论外推，合并重复日期，并明确可信脚本路径，减少无效重试。
- 个股综合分析恢复完整章节、核心财务口径与综合观察；脚本直接整理财务表以免遗漏变体，先答后建页不降低分析深度。
- 恢复唯一 A 股名称、简称和代码的快页入口：先回复 QBS 结果，再同轮生成个股页；具体字段查询和明确不要网页仍只回答。
- 修正画像查询后的收口规则，补充裸输入、重名、ETF 和禁止网页回归。

---

## [4.25.45] — 2026-09-29

- 量化建页先发送完整业务答案，再同轮继续 QBV；可选内部委派与同轮执行互斥。覆盖复盘、监控、画线、回测等意图，保留普通查询、禁止网页和原页追问的边界。
- 新增可选答案结构，复用已验证数据；旧胶囊继续兼容，结构异常不丢失有效证据。准备流程返回继续动作和失败收尾参数。
- 保留分钟执行合同，胶囊、adapter、bridge 区分分钟与日频；服务端不支持分钟公式包时明确拦截，不静默降频。
- 修复多行原始问题、宿主 task/turn 继承及续跑身份校验，避免收据不匹配和重复创建 Job。
- 加强 Top20 列读取、精度、截断和代码/日期对齐检查；行业查询不扩大到概念池，前五后五保留完整截面及字段日期。
- 修复 CSV 格式与编码、错误传播和真实图片路径；补充市场、行业及回测默认口径。
- 测试环境版本，需配套新版宿主 `CLAUDE.md` 与 `SKILLS_BUILD_VERSION`；不代表生产发布或分钟刷新已贯通，部分真实 Agent 用例仍有未通过项。

---

## [4.25.44] — 2026-09-23

- 刷新资产目录：A 股 5316、港股 2858、美股及境外 ETF 1069、指数 513、期货 239 条；沿用现有分类、排序和过滤规则。
- 新增“中国交易日”“期货同合约收盘涨跌幅”，指标目录由 2564 增至 2566 条。排除本次导出的 23 条示例数据，48 条已有期权数据不重复导入。
- 同步目录计数和校验基准，保留脱敏分类与精确 ID/数据名。
- 修正港美股估值兼容字段的解释规则：服务端明确升级为日频标准字段时，优先采用升级口径和实际返回日期，避免旧 `report_period` 元信息误导回答。

---

## [4.25.43] — 2026-09-22（并入 4.25.44）

- 补充 7 项美股及境外 ETF 资产；修正美股股息率在精选目录中的维度为 `two`。
- 纠正估值字段说明：PB 不带 TTM；港美股“单季”兼容字段实际为日频，报告期稀疏序列规则不再套用于这些字段。
- 移除入口及工作流中的资产特例和指标 ID 硬编码，继续使用数据目录检索；补充数据与字段契约测试。

---

## [4.25.42] — 2026-09-17～2026-09-22（并入 4.25.44）

- 对齐日频行情/估值的显式日期查询：单值优先取指定区间；区间无值时，服务端可从起始日向前回看 10 个自然日。
- `DATE_RANGE_FALLBACK` 按字段返回的 `v` 和 `d` 展示，不误报无数据、重试或切换完整链路。
- 新增 48 项美股期权数据目录，覆盖 E1/E2 的 ATM、25 Delta 合约价格、量仓、隐含波动率、到期日及行权价。
- 更新 Skill 规则、文档及离线测试；依赖服务端支持上述日期回看行为。

---

## [4.25.41] — 2026-09-15

- 全数字资产代码优先精确匹配股票；同号命中多个股票时先确认市场。无股票匹配时保留原有唯一匹配规则。
- 带市场前缀或后缀的代码仍须完整匹配；补充 snapshot/window 双入口回归。

---

## [4.25.40] — 2026-09-15

- 对齐服务端 `MINUTE_HISTORY_OUT_OF_RANGE`、部分覆盖警告及覆盖范围信息，适用于查询、授权注册和刷新。
- 不将越界错误当作空 CSV，不将市场覆盖起点当作单个资产首条数据；保留换月及覆盖警告，不写入冻结请求参数。

---

## [4.25.39] — 2026-09-15

- 增加市场与资产类型的分钟历史覆盖表：全窗口越界时不调用，部分覆盖时说明实际范围，不静默改日期。
- 区分单日查询与历史分钟工具的适用范围；覆盖起点不保证单个资产数据完整。

---

## [4.25.38] — 2026-09-15

- 接入 `fast_query_minute_range` 的工具声明、执行路由、参数校验和 CSV 读取；区分历史分钟、当日分钟及日频查询。
- 对齐期货合约、换月事件和附加警告的返回规则，保留旧工具的 `fields` 参数。
- 补充日行情与季度财务按发布日对齐的筛选示例，区分观察日、报告期和发布日；不修改计算引擎。
- 明确 QBS 批次证据与 QBV 包级发布校验的边界，分离 JSON 输出与进度日志，修正测试中的硬编码版本号。

---

## [4.25.37] — 2026-09-11

### 文件活页化先原样发布再研究

- 对齐QBV可恢复文件入口：file_prepare → 原始静态版托管与链接交付 → 自动继续已授权研究及同页QBS增强。
- 强调复合纠错/重做请求同样先发布原版；查数失败不影响已交付页面，纯分析和未授权发布不触发。不改变QBS查询能力或数据目录。

---

## [4.25.36] — 2026-09-11

### 用户侧数据目录与内部来源分离

- 数据目录按业务分类命名；内部来源标识、源文件名和校验信息不再随 Skill 发布。
- 保留数据记录的 ID、精确数据名和已有查询字段契约，不改变数据口径。
- 导入时先校验来源与完整性，再生成公开目录；本地打包和正式标签包发布均检查内部来源标识。
- 本次为公开目录与发布边界清理补丁，不包含回测功能修复或测试框架改动。

---

## [4.25.35] — 2026-09-10

### 已有文件转活页先静态交付

- 已有 JPG/PNG、HTML、PDF 等文件的活页化请求（含研究改造复合需求）优先静态转换、托管、验收和链接交付，再执行 QBS 数据接入，不等待查数、范式匹配或计算胶囊。
- 调整 QBS 入口和交接顺序：已有文件活页化不先进入查询 leaf、图表分类器或计算胶囊；复用任务身份交给 QBV 0.6.71 静态托管，交付后再查数增强。纯文件分析及明确暂不发布不触发，不改变一般查询场景。

---

## [4.25.34] — 2026-09-07

### K 线活页交接、公式链约束与运行时稳定性

- K 线 PNG 完成后统一通过 `prepare-validated-page` 原子生成计算胶囊、QBV handoff 与 Job，避免重复 handoff/prepare；宿主无法委派时将 Job 收敛为 `DELEGATION_UNAVAILABLE`，不再遗留 queued 状态。
- 已构建的完整 handoff 可由 `handoff` / `prepare` 命令直接重新校验，避免把 handoff JSON 误当构造参数后暴露 Python 参数错误。
- 均线回测示例明确只允许平台公式链计算，并要求多公式调用显式声明 `force_reusable_array`，禁止退化为 CSV 加临时 Python/Bash。
- Windows UTF-8 输出改为原地 `reconfigure()`，不再替换或关闭 pytest/宿主共享的 stdout、stderr；同时隔离 QBS/QBV 同名测试模块并限制测试发现目录。
- 更新回归运行器的受控 QBV 脚本、终态回复草稿/校验器和临时文件白名单，补充路由、委派降级、stdio 与 trace audit 回归。

## [4.25.33] — 2026-09-04

### 公式包指定日期读取与资产预设刷新

- `last_day_stats` / `last_column_full` 支持通过互斥的 `mode_params.date` 或 `offset` 读取指定截止日数据，并补充完整截面列 `last_column_full` 的参数与返回结构说明。
- 刷新 A 股、港股和指数资产预设：A 股标的由 5300 条增至 5303 条，港股维持 2858 条；同步指数名称及别名变更。

## [4.25.32] — 2026-09-01

### QBS→QBV 复数对象 ID 直传

- `validated_roles[].data_ids` 按服务端返回顺序确定性展开为唯一 role，原始 ID 不截断、不改写、不排序，并同步 `page_intent.required_roles`。
- Validation Receipt 自动发现同时识别单数 `data_id` 与复数 `data_ids`，避免多资产公式结果在 Handoff 阶段因缺少单数证据字段而失败。
- 回归数据中的回测图表问题改为自包含策略描述，不再依赖批处理不存在的上一轮上下文。

## [4.25.31] — 2026-08-31

### Turn 追踪非阻塞与公式对象 ID 直传

- Turn 登记失败统一返回 `code:0 + tracking_recorded:false + blocking:false`；attempted Turn 只写诊断日志，不保存为可信上下文，也不进入业务请求或 `x-turn-id`。
- 无可信 Turn 时继续携带真实 `task_id`、`user_query` 与 `agent_intent` 执行业务；内部工具调用和重试不因追踪降级生成新 User Turn。
- 公式结果支持从顶层/嵌套 `results` 提取 `data_id`、`indexinfo_id`、`expression_id` 与通用 ID，并提供按服务端原始字节顺序排列的 `ids` 供 `read_data` 直接消费。
- 增加 2026-08-31 事故脱敏 Trace Replay，锁定幽灵 Turn 不传播、正确对象 ID 不改写，以及全部 item 失败仍可由 Agent 继续修正。


### 对齐细分指标组合选股契约

- `selectByComposition` 的 QBS 路由不再把 `indicator_type:"综合"` 当作准入条件：已物化、当前可选的细分与综合指标均可进入选择器。
- 选股位置改为按 `output_type` 分配：score 用于 `composition` / `score_filters` / screen 模式排序，screen 用于 `screens`；在线目录的 `selection_ready`、`selection_mode`、`as_of` 用于预检，服务端选择器仍是最终校验。
- `dimensions.yaml` 明确为本地候选快照，不再被表述为选择器唯一来源或实时可选性证明；细分指标和本地未命中项可通过 `listDimensionIndicators` 在线发现。
- 同步更新组合选股工作流、工具说明和指标库说明，补充 `score_filters`、日期对齐、可选性错误及 compact/verbose 贡献拆解的当前接口契约。

## [4.25.30] — 2026-08-28

### 个股画像返回千维上一有效值

- `stockProfile` 契约补充千维动态维度：最新值来自 `qw_indicator`，`previous_value` / `previous_date` 来自 `qw_indicator_history` 中严格早于最新日期的上一有效记录。
- `fast_query` 路由边界补充“画像上一值 / 前后两期对比”场景，统一转 `stockProfile`，不再临时拼接历史或公式补算。
- 明确数值型千维指标保留 0、跳过空值，布尔型指标的 `previous_*` 表示上一次命中；历史不足时仅省略前值字段。

## [4.25.29] — 2026-08-26

### 自更新备份改为受管理目录

- 默认备份根目录改为 `<workbuddy-root>/backups/skills/quant-buddy-skill/`，不再向 `.workbuddy` 根目录新增 `quant-buddy-skill-backup-*`。
- 新备份以时间和被替换版本命名，写入受管理 metadata；完成原子替换和健康检查后才迁移经过 slug 校验的历史 root backup，并自动保留最近 3 个且不超过 30 天。
- 清理只接触 metadata/schema/slug 全部匹配的 QBS 备份；未知目录、活动 skill、lock、staging 和 trash 受保护。安装过程中任一 swap 或健康检查失败都会回滚活动目录，且不会触发迁移或清理。

## [4.25.28] — 2026-08-26

### 每个用户 Turn 增加可选 Agent Intent

- `newSession` / `beginTurn` 接受并返回规范化后的 `agent_intent`，本地 Session 分别保存首轮与当前轮 Intent；追问切换只更新当前轮，不覆盖首轮。
- QBS→QBV 的 `qbs_qbv_handoff_v1` 增加可选 Intent，旧 Handoff 继续兼容；Intent 不进入页面 Job 幂等键，也不要求普通行情、公式或业务工具重复上报。
- Skill 指令要求正常 Agent 展开追问指代，写清对象、动作、约束和产物；禁止复制用户原话、记录内部推理或提前编造结论。追踪或持久化失败继续 fail-soft。
- Turn 追踪失败的原始服务端/传输错误不再进入 Agent 可见 JSON；响应只保留 `tracking_recorded:false` 与可继续执行的中性提示，详细错误写入 Session 邻接 JSONL 诊断文件。
- 已显式提供完整 `task_id + turn_id + user_query` 的活页路由调用不再因缺少本地 Session 或可选 Intent 失败；Intent 上下文补充保持 fail-soft，兼容旧调用方。

### 同步最新资产和数据目录

- 在港股半年财务字段目录基础上补充 4 条港股/美股换手率字段，`guanzhao` 目录由 161 条增至 165 条，全量 `index_info_catalog` 由 2535 条增至 2539 条。
- 刷新 A 股和港股资产预设，纳入最新标的、简称及曾用名变化；保持既有五列格式和 ticker 唯一性约束。

## [4.25.27] — 2026-08-25

### 补齐港股半年财务字段目录

- 使用 `indexInfo_fmp_fa_1324.xlsx` 重新生成 `fmp_fa.yaml`，记录数由 1144 增至 1324。
- 新增 180 条港股“半年”财务字段，原有港股/美股单季、年度与 TTM 字段无删除。
- 全量 `index_info_catalog` 记录数由 2355 更新为 2535，并同步 manifest、SKILL 目录说明及导入脚本期望总数。

## [4.25.26] — 2026-08-24

### 同步 QBV 0.6.52 Card Runtime 通用化与故障隔离

- 默认 companion 同步到 `quant-buddy-view 0.6.52`，完整 Card Runtime 重建必须显式提供视觉合同，不再按真实 `page_id` 选择页面专属视觉。
- QBV retrofit 模块改为命令内懒加载；Renderer、合同、取数或验证失败只影响 `retrofit_card_runtime`，不阻断 QBS 数据查询及普通 QBV 页面流程。
- 页面专属迁移合同不进入正式 Skill 包，现有线上页面不会因升级被自动改写；QBS 数据工具、公式执行与 Handoff 合同保持不变。

## [4.25.25] — 2026-08-21

### 刷新正式资产预设并过滤半年以上未更新资产

- 从正式 `quanLiang.tkrsInfo` 刷新 `stock_a / stock_hk / stock_us / index / future` 五类资产快照，排除 `deleted=true` 的 13 条记录。
- 以 2026-08-21 为同步日，过滤 `last_date` 早于 2026-02-21 或有值但无法解析的 525 条资产；缺失 `last_date` 继续保留兼容。
- 五类最终收录 10062 条：A 股 5299、港股 2858、美股及境外 ETF 1061、指数 604、期货 240。
- 同步后再次 dry-run 为零新增、零删除；五列格式、必填字段、ticker 唯一性与排序校验通过。
- 同步修正 `SKILL.md` 中全量数据名目录数量为 manifest 已验证的 2355 条；`index_info_catalog` 内容未改写。

## [4.25.24] — 2026-08-20

### 修复 QBS 物化结果到 QBV 发布证据的确定性绑定

- `runMultiFormulaBatchStream / resumeJob` 的 compact 结果若只返回不透明 `expression_id`，仅在结果数量与已提交公式数量完全一致时，按后端保序合同恢复 `index_title`，并将可信原始公式写入 Validation Receipt；数量不一致时不猜测绑定。
- 当同一已验证角色同时具有 `data_id` 与本地 `artifact_file` 时，Computation Capsule 优先交付可被 QBV 发布链路消费的 `quant_buddy_data_id`，并用 Receipt、runtime formulas 与 reads 三方校验 `data_id / index_title / formula`。
- 缺少或冲突的绑定在 QBS `prepare-validated-page` 阶段以 `DATA_REFERENCE_BINDING_REQUIRED` 等受控错误快速失败，不再让 QBV 运行到发布证据阶段才报 `HANDOFF_DATA_REFERENCE_MISSING`。
- 新增真实 `A股低PE高ROE选股Top20` 响应形态的跨 Skill 合同回归，验证 QBS Handoff 能直接通过 QBV `build_publish_evidence`；该 QBS 修复不要求 QBV 重算已验证结果。

## [4.25.23] — 2026-08-20

### 委派合同显式传递 Job 文件并使用 QBV 自动终态回写

- 子 Agent 提示合同新增绝对 `job_file`，QBV Adapter 消费 Handoff 时自动进入 `running`，无需模型手改 Job JSON。
- 页面通过 `publish_verified` 的发布与公网验收后由 QBV 自动写回 `completed`；确定终止时统一调用 Adapter `fail-job`。
- QBS 独立回答、QBV 独立建页和页面 ownership SOP 均不改变；本次只收紧增值链路的审计闭环。

## [4.25.22] — 2026-08-20

### 修复低 PE 高 ROE Top20 的 Next10 资产对齐

- 将固定 11 条公式中的 `Next10Score` 改为 `Next10掩码 * 排序值`，与 `Next10PE`、`Next10ROE` 复用同一资产掩码，避免 `Top20 返回数值 - Top10 返回数值` 因资产轴不稳定而触发第二次修正计算。
- 保持六个物化输出、`last_day_stats` reads、Handoff 角色和 QBV Adapter 合同不变；QBV 继续使用 `covered / skip / register_exact`，不重复调用 QBS。
- 新增权威 workflow 回归断言，明确禁止恢复旧的差分数值公式；QBS/QBV 独立路径不变。

## [4.25.21] — 2026-08-20

### 保留 deferred 公式任务的精确页面运行合同

- `runMultiFormulaBatchStream` 返回 `deferred` 时，按 `task_id + trace_id` 原子保存已脱敏的 `qbs_formula_runtime_contract_v1` 草稿；只包含公式、执行参数、受支持 reads 与 fingerprint，不落盘 API Key 或 Authorization。
- `resumeJob` 成功后只从完全相同的 `task_id + trace_id` 恢复该合同并写入完成 Receipt，使 `prepare-validated-page` 能继续把 QBS 已验证公式交给 QBV `register_exact`，避免 QBV 重复计算。
- 不同 trace、缺失上下文、篡改 fingerprint 或无界输出继续失败关闭；QBS/QBV standalone 路径和 QBV `0.6.47` SOP 不变。

## [4.25.20] — 2026-08-20

### 修复低 PE 高 ROE Top20 的实时页面复用合同

- 将 `A股低PE高ROE选股Top20` 的可复用输出从单个无界 Top20 数组改为 `Top10 + Next10` 两段：11 条原始公式物化 Score、PE、ROE 共六个最多 10 行的输出，QBS 合并并按 Score 降序返回完整 20 行。
- Validation Receipt 只在公式结构可证明每个输出不超过 10 个资产时附加 `qbs_formula_runtime_contract_v1`；支持直接 `取前(...,10)`、同源 `Top20-Top10` 以及有界掩码乘指标。普通单输出 Top20 失败关闭，不伪造页面运行合同。
- QBV Formula Package 复用六个受支持的 `last_day_stats` reads，不再尝试服务端不支持的 `last_column_full`；QBV 主 SOP 与独立使用路径不变，版本保持 `0.6.47`。
- 页面交接固定使用 `ranking_top10/ranking_next10/pe_top10/pe_next10/roe_top10/roe_next10` 六个角色，避免把只有 10 行的结果误标为 Top20；标题与元数据必须为当前低 PE 高 ROE榜单，不得继承来源模板资产名。

## [4.25.19] — 2026-08-20

### 接受顶层 Receipt 文件路径，消除真实 Agent 的一次无效重试

- `prepare-validated-page` 的顶层 `validation_receipts` 现在同时接受内联 Receipt 对象与 Receipt 文件路径字符串；真实 Agent 可直接复用 `runMultiFormulaBatchStream` 返回的 `validation_receipt_file`，无需了解 Receipt 内部对象结构。
- 保持 Receipt 文件的 task/turn/query lineage、SHA256 与公式运行合同校验不变；Receipt 文件内部禁止继续嵌套引用其它文件，避免递归加载。
- 针对 `A股低PE高ROE选股Top20` 的真实 GPT-5.5 回放补齐相同输入形状的回归测试，避免首次 `INVALID_VALIDATION_RECEIPTS[0]` 后再删字段重试。

## [4.25.18] — 2026-08-20

### 补齐真实 Agent 路径的公式 Receipt 与自动交接

- 修复真实 Agent 通过 `QuantAPI._call()` 执行 `runMultiFormulaBatchStream` 时绕过 `call.py`、导致成功公式没有 Validation Receipt 的问题；compact SSE 结果会规范为统一信封、映射 `indexinfo_id → data_id` 并落盘脱敏后的精确运行合同。
- `prepare-validated-page` 在未显式传 Receipt 时，可按同一 `task_id` 与全部已验证 `data_id` 自动发现唯一匹配 Receipt；跨任务、输出不完整或多个不同运行合同同时命中时均拒绝复用。
- 真实问题 `A股低PE高ROE选股Top20` 已验证生成包含五条原始公式和三个读取合同的 Handoff；QBV Adapter 对三个角色返回 `coverage=covered`、`qbs_action=skip`、`formula_runtime_action=register_exact`。同时收紧交接请求为最小 JSON：Receipt 已含公式时不再手抄 `validated_roles[].formula` 或按 role 重复 Receipt，避免双引号转义失败造成额外重试。
- 保持 QBS 与 QBV standalone 路径不变；当前无子 Agent 委派能力的测试宿主仍以 `DELEGATION_UNAVAILABLE` 终止后台 Job，不伪造已生成页面。QBV 本轮不升级版本。

## [4.25.17] — 2026-08-20

### QBS → QBV 原样复用已验证公式执行合同

- `runMultiFormulaBatchStream` 成功 Receipt 新增 `qbs_formula_runtime_contract_v1`，只保存脱敏后的精确公式、执行参数、物化输出读取方式和 SHA256 fingerprint，不记录 API Key 或 Authorization。
- computation capsule 与 `prepare-validated-page` 可从 Receipt 自动提取该合同；显式合同与 Receipt 不一致、输出左值缺失或 fingerprint 被篡改时失败关闭。
- 修复 `A股低PE高ROE选股Top20` 交接时把五条已跑通平台公式缩写成不可解析单式的问题；QBV thin adapter 返回 `register_exact`，要求 Formula Package 原样注册，不再重复计算 covered 角色。
- 保持 QBS standalone 行为不变；没有公式运行时合同的旧 Handoff 继续兼容。

## [4.25.16] — 2026-08-19

### 同步 iter-017 的 A 股所属行业快照字段

- 合入 `iter-017` 提交 `76a63afa26751d687b7e05b5f95921e29591462b`：`fast_query(snapshot/value)` 新增 A 股股票 `所属行业`，仅支持 `type=stock` 且 `market_id=1/2`。
- 返回结构按申万一级 `swl1`、申万二级 `swl2` 和概念列表 `jqc` 展示；同步根路由、Fast Path 字段映射、工具说明及发布热更新文件清单。
- 保留 4.25.15 的低 PE 高 ROE TopN 活页路由、QBS→QBV Handoff 与 Job 终态合同；QBV 版本保持 0.6.45。

## [4.25.15] — 2026-08-19

### 支持低 PE 高 ROE TopN 的默认口径与活页增值路由

- 将线上高频自然语言 `A股低PE高ROE选股Top20` 识别为结构稳定的因子榜单，确定性路由为 `create`，同时保留“只要表格/不要网页”的显式退出。
- 为未指定阈值和主排序字段的“低PE高ROE TopN”定义默认执行口径：全A股、PE(TTM)>0、ROE>0、按 ROE/PE 降序，并展示代码、名称、PE、ROE、比值和数据日期，避免不必要的澄清轮次。
- 将该高频稳定榜单加入真实 Agent 的强制路由硬闸门：QBS 验证 TopN 后必须执行 route，并用 Score/PE/ROE 三个已物化 `data_id` 一次准备 Capsule、Handoff 与幂等 Job；无内部委派工具时写入 `DELEGATION_UNAVAILABLE`，不遗留假 queued 状态。
- 低 PE 高 ROE 首次公式窗口默认覆盖当前自然年，避免把报告期 ROE 按当天窗口查询而产生一次全 0 的无效计算。
- 普通一次性条件选股仍保持 `none`；本次只扩展已确认高频且页面 schema 稳定的榜单，不把所有 TopN 查询强制活页化。
- QBV 保持独立，版本仍为 `0.6.45`；QBS 只负责文本答案、结构化产物和 Handoff，页面构建/发布/验收继续由 QBV SOP 完成。

## [4.25.14] — 2026-08-19

### 收紧 QBS、图表产物与 QBS → QBV Job 终态合同

- 修复长任务恢复请求：`QuantAPI._call("resumeJob")` 改走专用 SSE 调用并发送正确的 `Accept` Header，避免普通 GET 路径触发 HTTP 406，同时保留 `task_id` / `turn_id`。
- 修复图表产物合同：`renderChart` / `renderKLine` 返回的 base64 会解码并写入 `quant-buddy-skill/output` 的真实文件；用户明确要求 PNG 时可传 `output_format=png` 并在本地完成真实格式转换，写入或转换失败返回 `artifact_error`，不再生成不存在的 `sandbox:/mnt/data/...` 路径。
- 修正公式频率路由：盘中、当前分钟和当日未收盘行情才启用分钟数据；历史收益、回测、净值、回撤、波动率、历史日线与财务计算默认保持日频或报告期频率，图表意图本身不再误开分钟模式。
- 将 QBS → QBV Job 升级为 `qbs_qbv_job_v2`，补充 `published`、`public_verified`、Worker 超时和终态时间字段；只有真实 `target_skill_id`、`target_page_id`、公开链接、发布成功及公网验收同时成立时才允许 `completed`。
- 新增 `expire-stale` watchdog，将超时的 `queued` / `running` Job 写为可重试失败，避免非终态永久悬挂；生产宿主仍须负责定时调用，本 Skill 不冒充后台调度器。
- QBV 未改动，版本保持 `0.6.45`；本版本只收紧 QBS standalone 与 QBS → QBV 增值交接边界。

## [4.25.13] — 2026-08-19

### 在 iter-017 基线上集成 QBS → QBV 快速并行交接

- 以 `iter-017` 的 QBS 4.25.10 与 QBV 0.6.44 为基线，合入活页路由、`qbs_computation_capsule_v1`、`qbs_qbv_handoff_v1`、幂等 Job 和已物化结果复用能力，不再依赖旧功能分支运行。
- 明确图表、排名、对比、回测等强活页场景可在 QBS 正常首答后交接 QBV；一次性查数、普通分析和弱图表表达继续停留在 QBS，高风险持久状态未确认时禁止入队。
- 行业排名和单资产多指标快路径继续复用 QBS 已验证的 `data_id`、公式合同、artifact 与 receipt；QBV 只补缺失角色，证据不可用时才回退独立 SOP。
- 保留当前 Agent 注册、单批最多 20 条公式和 Windows UTF-8/幂等保护，并增加合并后的合同与回归测试。
- 根据真实 Skill Trace 收紧单资产多指标快路径：CSV 脚本自行创建输出目录，紧凑 receipt 增加 `series_summaries`（首末值、区间收益与极值）；生成 Handoff 后禁止额外 `mkdir`、重复下载或重读 artifact，减少无效工具轮次并保持完整序列只在 QBS → QBV artifact 中复用。

## [4.25.12] — 2026-08-14

### 行业排名图直接复用已物化结果生成 QBV Handoff

- 新增 `industry-ranking-fast.md`，明确“申万一级行业最近 N 日涨跌幅排名图”只读窄流程，不再加载 `global-rules.md`、`quant-standard.md` 与 255 行行业 recipe。
- 固定为一次行业聚合公式、一次 `readData(last_column_full)`；强制使用 `indexinfo_id`，禁止误读 `expression_id`，也不再由 QBS 调用 `renderChart`。
- 新增 `prepare-industry-ranking-page`，从当前 Session 自动补齐 lineage，一次绑定已物化 `data_id`、实时刷新公式、横向排名图视觉合同、Handoff 与幂等 QBV Job。
- QBV 仍执行独立完整 SOP；本快路径只让 QBV 读取现有 `data_id`，不重复运行相同公式。
- 增加窄路由、公式/引用合同、CLI、幂等、宿主 Bash 白名单与文档预算回归测试；真实 Skill Trace 与页面质量验收留待打包后的端到端实测。

## [4.25.11] — 2026-08-14

### 通用已验证结果一键交接给 QBV

- 新增 `live_page_routing.py prepare-validated-page @request.json`，将排名、对比、回测、热力图等 QBS 结构化结果一次性转换为 hash-bound computation capsule、Handoff 和幂等 QBV Job。
- 输入改为面向业务 role 的紧凑合同；脚本自动生成 contract fingerprint、artifact SHA256、receipt SHA256，并校验 receipt 中的 task/turn/query lineage。
- 分类器结果不能被请求中的 `route` 强行覆盖；高风险持久状态未确认时禁止准备 Job。
- 更新测试宿主 Bash 白名单与说明，使真实 Skill Agent 可从 `skill/output` 安全调用新命令。
- 新增一键准备、UTF-8 无 BOM、幂等复用、route 冲突、高风险确认和 receipt lineage 回归测试；QBV 核心 SOP 与版本保持不变。

## [4.25.10] — 2026-08-14

### 修复用户主目录 Git 仓库误判开发 checkout

- 将 `.agents/skills`、`.claude/skills`、`.cursor/skills`、`.codex/skills` 明确认定为正常 Agent Skill 安装根，不再受更高层用户目录 `.git` 影响。
- 普通 `repo/skills/quant-buddy-skill` 仍保留开发 checkout 保护，避免自动安装污染源码仓库。
- 增加用户目录含 `.git`、canonical `.agents` 与 logical `.claude` 链接场景的 QBV 注册回归测试。

## [4.25.9] — 2026-08-14

### 收紧活页快路径的终态交接

- 消除测试宿主固定 cwd 与“必须先 cd”的冲突：宿主已定位 Skill 根目录时直接运行相对命令，避免一次无效 Bash 重试。
- `prepare-fast-query-page` 成功后明确禁止再次调用 `handoff` / `prepare`；新增 `mark-delegation-unavailable` 低自由度命令，委派能力缺失时写入可重试失败终态，不遗留 queued Job。
- 测试 Agent 的 `fast_query` Schema 增加 `user_query`，并强制子进程使用 UTF-8 stdout，避免 Windows 中文 receipt 乱码。
- 新版开发 checkout 高于服务端已发布版本时，忽略过期的 `update_required`，避免错误提示降级并继续正常处理 QBV companion。
- 收紧分析措辞：价格与 PE 高相关必须提示指标定义中的机械关系，禁止把同步性写成估值驱动价格的因果结论。
- 增加 cwd、重复交接、委派失败终态、Schema、中文 stdout、版本倒挂和因果措辞回归测试。

### 合入线上 QBV Agent 注册热修复

- canonical QBV 已是目标版本时仍检查当前 Agent 注册，不再因 `already_current` 提前结束。
- Windows symlink 权限不足时安全回退 Junction；正确链接保持 no-op，真实目录或错误链接不覆盖。
- QBV 安装或更新后继续注册当前 Agent；安装、更新或注册成功均返回 `reload_required=true` 并提示重新加载 Agent。
- Agent 注册失败作为旁路错误记录，不阻断 QBS 数据业务。


## [4.25.8] — 2026-08-14

### 单资产多指标活页快路径

- 新增 `visual-page-fast-path.md`：一个资产的 2～4 个标准历史字段明确要求同图时，路由提前到取数前，并固定为一次 `fast_query`；禁止进入 `quant-standard`、公式引擎、`renderChart` 或 `renderKLine`。
- `fetch_fastquery_csv.py` 支持把完整 CSV 序列安全写入 `skill/output` artifact，stdout 仅返回 SHA256、字段摘要和价格/估值对齐分析，避免完整时间序列占满模型上下文。
- `live_page_routing.py prepare-fast-query-page` 一次完成 hash-bound computation capsule、QBV Handoff 与幂等 Job，减少模型手工拼装和重复读取。
- 测试 Agent 放行上述两个受控入口，并限制 CSV URL 为 HTTPS、artifact 路径位于 `skill/output`；增加快路径、artifact、路径边界和真实用户表达回归测试。

## [4.25.7] — 2026-08-14

### QBS 计算胶囊复用到独立 QBV SOP

- 新增 `qbs_computation_capsule_v1` 构建/校验脚本，把用户核心问题、主图意图、资产映射、可复现合同、合同 fingerprint、结果 artifact SHA256、字段映射、结论和收据一起交给 QBV，禁止只传 PNG 或一句总结。
- `qbs_qbv_handoff_v1` 增加可选 `computation_capsule`，并校验 task/turn/query lineage 与 artifact hash；旧 Handoff 字段保持兼容。
- 明确 `covered/partial/unusable` 复用边界：只跳过已覆盖的资产识别、同字段取数和同公式计算；QBV 的页面路由、ownership、构建、运行时注册、发布及验收保持独立。
- 增加长鑫科技价格/成交量/PE 同图真实句式的胶囊合同、篡改检测和 Handoff 回归测试。

## [4.25.6] — 2026-08-13

### 修复 QBV 路由成功但未启动子 Agent

- 将 QBV 交接从写死的 OpenClaw `sessions_spawn` 改为宿主通用内部子 Agent 委派合同，优先使用 `spawn_agent`，兼容真实存在的等价委派工具；明确禁止用 `create_thread/fork_thread` 或口头声明代替真实工具调用。
- `source_skill_id` 调整为可空审计字段：有真实值时标记 `available`，缺失时记录 `unavailable + source_skill_name + source_skill_version`，不再阻断 Handoff、Job 和 QBV 委派。
- Job 增加通用 `delegation_tool/delegation_id` 回执字段；委派不可用或失败时必须写入 `DELEGATION_UNAVAILABLE` 可重试终态，不再静默留下未启动链路。
- 更新图表/K线工作流和合同测试，覆盖缺失运行时 Skill ID、真实子 Agent 委派提示、通用委派回执及用户可见新任务误用防护。

## [4.25.5] — 2026-08-13

### 修复真实图表表达漏触发 QBV

- 路由分类器支持“放在一张图里”“画成一张图”“同一个图里比较”“做成图”“绘制成图表”等真实自然表达，同时保持普通查数、表格输出、弱“看看走势”和明确 PNG-only 为 `none`。
- 图表工作流新增低自由度硬闸门：数据/图片验证后、QBS 首答前必须实际执行 `live_page_routing.py route` 并保留 JSON；新增 PowerShell 安全的 `route --user-query` 调用，避免内联 JSON 引号被 Shell 改写；不得只读规则、仅生成 PNG 或由 Agent 自行口头判定。
- `create|existing_page` 必须继续 handoff → prepare → 非阻塞 spawn，仅等待 `accepted`；路由或交接失败仍软降级，不阻断 QBS 首答。
- 增加宁德时代价格、成交量、PE 同图比较等真实用户句式及表格/不要图反例回归测试。

## [4.25.4] — 2026-08-13

### QBS → QBV 非阻塞活页触发合同

- 新增 `workflows/live-page-routing.md` 与 `scripts/live_page_routing.py`，QBS 统一输出 `none / suggest / create / existing_page`；明确 K 线、分时、收益/净值/回撤曲线、多资产对比、排名图、热力图和动态看板进入强活页路由，弱“看看走势”和只要 PNG 保持 QBS。
- 新增 `qbs_qbv_handoff_v1`，强制保留真实 `source_skill_id + task_id + turn_id`，复用已验证输出/收据，禁止把 ownership、direct/fork/unmatched 等 QBV SOP 泄漏到 QBS。
- 新增本地持久 QBV Job registry，按 `task_id + turn_id + route + normalized_page_reference` 幂等，支持 queued/running/completed/failed、终态链接和可重试失败，避免同一 Turn 重复建页。
- 明确 OpenClaw `sessions_spawn` 非阻塞交接：只有真实 accepted 才提示“正在生成”，QBS 不等待 QBV；spawn 或页面失败不影响第一条业务答案。
- 持仓、成本、股数、止损/减仓和自动化条件未经确认时仅 `suggest`，禁止入队或持久化。

## [4.25.3] — 2026-08-12

### 单次版本检查与 QBV companion 管理

- `newSession` 的一次 QBS 版本检查可接收服务端 `companions`，在 QBS 已最新时自动安装或更新 `quant-buddy-view`；QBS 自身需要更新时保持 QBS 优先，reload 后再处理 QBV，禁止旧进程同时替换两个 Skill。
- 新增标准库实现的 Companion Manager：支持 canonical skills root、copy/symlink/junction、SemVer 防降级、三次下载、SHA-512、确定性 ZIP 路径、traversal/symlink 防护、共享锁、staging、原子替换、备份回滚和运行时文件保留。
- QBV 安装写入 `.managed-install.json`，失败只记录 `output/.companion_state.json` 并旁路返回，不复制 QBS API Key，也不阻断行情、财务、公式、筛选和回测。
- `call.py` 与 `QuantAPI.newSession` 复用同一 QBS-first companion 状态机，并增加环境禁用、显式 skills root 和强制 reconcile 开关。

## [4.25.2] — 2026-08-12

### Turn 追踪改为旁路软降级

- Turn 只用于审计与分析：普通工具遇到 `turn_id` 串号、问题上下文漂移或服务端 Turn 记录失败时，不再抛出 `TURN_CONTEXT_MISMATCH` 阻断业务。
- 不安全的 `turn_id` 会被取消，调用方本轮真实 `user_query` 继续随业务请求发送；诊断通过 warning / `tracking_recorded=false` 保留，禁止错误关联到其他 Session。
- `newSession` / `beginTurn` 的服务端记录失败时仍提交本地 Session/Turn 上下文，后续行情、公式、取数和页面工具可继续执行；真正的业务参数、权限和锁定 `task_id` 错误仍保持硬失败。

## [4.25.1] — 2026-08-11

### 清理未支持的数据源

- 移除不再支持的 `旧版财务数据类` 数据源，避免继续推荐无法使用的旧 旧版 财务字段。
- 同步系统数据名目录、导入总数和 Provider 使用规则。

## [4.25.0] — 2026-08-07

### 原生日内分钟行情工具

- 新增原生工具 `fast_query_minute`，调用单资产分钟行情接口；使用常规 API Key、trace 透传与共享 `ratePerMinute` 配额链路。
- 工具契约严格限制为 `asset + fields`：不支持多资产、历史日期、区间、window 或分钟聚合；支持 OHLCVA canonical 字段与中文别名。
- 返回共享 `dates[]` 与列式 `fields.<name>[]`，明确 `current_session` / `latest_completed`、交易日和市场时区语义。
- 同步测试 Agent 的 executor/tool schema/tool contract/local-tool registry，防止用脚本包装原生接口。
- 场景路由新增“单资产分钟/分时/逐分钟序列”优先分支；最新单点行情仍走 `fast_query(snapshot)`。

**变更文件**：`SKILL.md`、`CHANGELOG.md`、`scripts/executor.py`、`tools/fast_query_minute.md`、`tests/test_fast_query_minute_contract.py`、`../agent/tools_schema.py`、`../agent/tool_contracts.py`、`../agent/local_tools.py`。

## [4.24.5] — 2026-08-07

更新资产、系统数据名和板块预设。

- 清理已下线的期货资产。
- 新增 `创业板指指数成分股` 和 `上证50`。

## [4.24.4] — 2026-08-07

更新资产、系统数据名和板块预设，版本升至 `4.24.4`。

- A 股资产增至 5,565 条，新增 4 个资产并同步证券简称变化。
- 系统数据名增至 2,357 条，新增中证 A500、创业板指数成分股数据。
- 板块预设增至 741 条，新增中证 A500、创业板指、MLCC 和开盘啦题材。

## [4.24.3] — 2026-08-06

### 多轮追问 Turn 追踪

- `newSession` 创建 Session 与首个不可覆盖的 Turn；新增 `beginTurn`，同一 Session 的每条用户追问独立登记。
- 普通工具自动透传当前 `task_id + turn_id + user_query`；显式问题与当前 Turn 不一致时返回 `TURN_CONTEXT_MISMATCH`。
- `QuantAPI.begin_turn()` 与请求头 `x-turn-id` 支持多工具共享同一 Turn，服务端成功前不切换本地上下文。

## [4.24.2] — 2026-08-01

### 时效性事实核验门禁

- 新增 `workflows/external-fact-verification.md`，在最新上市/退市/更名/换代码、知识冲突，以及“本地资产库命中但平台返回 `ASSET_NOT_FOUND`”时强制核验外部事实。
- 明确区分 `external_fact_status` 与 `quant_buddy_data_status`；平台接口未识别资产不得推导为公司未上市，网页搜索结果也不得冒充 Quant Buddy 行情、公式、Grant 或验证收据。
- `stock-profile.md`、`quick-lookup.md` 接入 `asset_catalog_conflict` 分支；`event-study.md` 复用统一的搜索工具与来源优先级，同时保留事件研究专用的日期和收益计算门禁。
- 复用现有 Agent Web Search 与本地 `webSearch` / Bocha，不新增搜索接口、不修改配置优先级；增加 SpaceX 原故障回放契约测试和 Bocha 无网络 mock 测试。

**变更文件**：`SKILL.md`、`CHANGELOG.md`、`scripts/call.py`、`scripts/event_study_local.py`、`workflows/external-fact-verification.md`、`workflows/global-rules.md`、`workflows/stock-profile.md`、`workflows/quick-lookup.md`、`workflows/event-study.md`、`tests/test_external_fact_verification_contract.py`、`tests/test_web_search_fallback.py`、`tests/fixtures/spacex-asset-catalog-conflict.json`、`../docs/更新skill版本数据库sql语句.md`

---

## [4.24.1] — 2026-08-01

**变更文件**：`SKILL.md`、`CHANGELOG.md`、`presets/assets_db/stock_a.yaml`、`presets/assets_db/stock_hk.yaml`、`presets/assets_db/stock_us.yaml`、`../docs/更新skill版本数据库sql语句.md`

从 MongoDB `quanLiang.tkrsInfo` 刷新本地资产名称、ticker 与行业映射快照。本次数据库共 10,568 条文档，跳过 6 条无法分类或必要字段为空的记录；同步后再次 dry-run 为零差异，五类资产文件格式和 ticker 唯一性校验通过。

- **A 股资产库**：`stock_a.yaml` 保持 5,561 条，共刷新 227 个 ticker 的资料；其中 3 个名称更新（`SZ000793`：`*ST华闻` → `ST华闻`，`SZ000820`：`*ST节能` → `神雾节能`，`SZ301677`：`欣兴工具` → `C欣兴工具`），225 个 ticker 的行业字段按源库更新。
- **港股资产库**：`stock_hk.yaml` 从 3,067 条增至 3,068 条，新增 `HK2261 拿森科技`。
- **美股资产库**：`stock_us.yaml` 从 1,068 条增至 1,070 条，新增 `SPCX.N SpaceX`、`SKHY.N 海力士`。
- **指数与期货**：`index.yaml` 保持 606 条、`future.yaml` 保持 257 条，内容与源库一致，本次无 Git 差异。
- **发布配套**：`SKILL.md` 两处版本号升至 `4.24.1`；数据库版本 SQL 同步到 `4.24.1`，继续采用软升级策略。GitHub `v4.24.1` tag 和 zip 尚未生成时，SHA-512 必须保留为占位符，发布后使用真实归档哈希替换再执行。

---

## [4.24.0] — 2026-07-31

**变更文件**：`SKILL.md`、`tools/dimension_indicators.md`（新增）、`scripts/executor.py`、`workflows/composition-select.md`、`CHANGELOG.md`、`../docs/更新skill版本数据库sql语句.md`

新增「维度指标库」能力：以前 skill 只能通过 `presets/dimensions.yaml` 看到**综合指标**（维度分）并拿去 `selectByComposition` 选股，看不到细分指标，也拿不到任何指标的口径公式。本次接入两个服务端只读接口，把整套指标库和公式定义打开。

- **新增工具 `listDimensionIndicators`**：按维度返回指标目录，细分 + 综合都有（当前 17 个维度 / 163 个指标）。支持 `dimension` / `asset_scope` / `indicator_type` / `output_type` / `keyword` 过滤。默认档只回答「用哪个指标」：维度层 3 个字段（名字/说明/指标数），每条指标 6 个字段（口径细节去 `getIndicatorFormulas` 拿）；`status` 和 `has_formula:false` 是例外字段，只在不正常时出现。四档详略：`with_indicators:false` 仅目录（约 1.6KB）、`compact` 4 字段（约 20KB）、默认 6 字段（约 29KB）、`verbose` 全字段（约 58KB）。⚠️ 默认档不含 `indicator_type`，要拿去喂 `selectByComposition` 时必须带 `indicator_type:"综合"` 查（该接口只接受综合指标）。
- **新增工具 `getIndicatorFormulas`**：按指标名返回该指标的完整公式组。`name` / `ind_id` / `index_title` 三种写法都认，精确优先，歧义返回 `candidates` 不猜。返回的 `formulas` **依赖在前、目标在最后，可原样传给 `runMultiFormulaBatchStream`**；超 20 条时带 `batch_hint.layers` 分批方案和每批的 `force_reusable_array`。
- **SKILL.md 新增「维度指标库」概念段**（在「平台数据覆盖范围」下）：讲清 维度 → 指标 → 公式 三层、`细分`/`综合` 的区别、`name` 与 `index_title` 从不相同这一坑，以及「选股走 dimensions.yaml，问口径走新工具」的分流。
- **场景路由新增一行**：「维度指标库查询 / 指标口径与公式」→ `tools/dimension_indicators.md`。
- **`presets/dimensions.yaml` 定位澄清**：目录树里标明它是本地快照、**只含综合指标**，要细分指标或公式需在线查。两者并存，选股路径不变。
- **`composition-select.md`**：补充「问口径不是选股题」的出口，以及 `INDICATOR_NOT_FOUND` 时用 `listDimensionIndicators` 核对服务端当前可用综合指标，区分本地快照过期与指标下线。
- **`executor.py`**：两个工具进 `TOOL_ROUTES`（`call.py` 白名单随之自动生效）与 `TOOL_TIMEOUTS`（各 120s，纯 DB 查询）。
- **发布配套**：数据库版本 SQL 同步到 `4.24.0`，继续采用软升级策略；GitHub `v4.24.0` tag 和 zip 尚未生成时，SHA-512 必须保留为占位符，发布后用真实归档哈希替换再执行。

---

## [4.23.4] — 2026-07-15

- `output_mode:"summary"` 保留 deferred 的完整续传契约；缺少 `task_id/trace_id` 时返回 `DEFERRED_CONTINUATION_MISSING`，禁止重提原批次。
- QBV 编排通过 task-scoped `QBS_SESSION_KEY` 继承上游 task_id，避免并发 Agent 共用默认 session 导致 Trace 拆链。
- failed、部分失败和 deferred 继续不生成 `validation_receipt_file`。

---

## [4.23.1] — 2026-07-07

**变更文件**：`SKILL.md`、`CHANGELOG.md`、`presets/functions.yaml`、`presets/assets_db/*.yaml`、`presets/index_info_catalog/*.yaml`、`presets/index_info_catalog/manifest.yaml`、`presets/index_info_catalog/README.md`、`dev-tools/import_index_info_catalog.py`

本次刷新本地预设快照，并把 `index_info_catalog` 的真实维护方式写入文档：全量系统数据名目录来自后台 `indexInfo` 页面人工筛选下载的 Excel，而不是直接从数据库或 `全部` Provider 导出。

- **函数库刷新**：`presets/functions.yaml` 从 `config_support_function.json` 更新为 170 条常用函数。
- **资产库刷新**：`presets/assets_db/` 从 `tkrsInfo` 更新，当前数量为 A 股 5557 条、港股 3067 条、美股及境外 ETF 1068 条、指数 604 条、期货 257 条。
- **系统数据名目录刷新**：`presets/index_info_catalog/` 用 7 个手工导出的 `indexInfo_*.xlsx` 重新生成，范围固定为旧版财务、行业分类、境外财务、宏观策略、龙虎榜、A 股财务和期权波动率七类数据，合计 2355 条，`warnings: []`。
- **新增数据名**：`guanzhao` 新增 `中证红利指数成分股`、`创业板50指数成分股`；`A 股财务数据类` 新增 `A股融券余额〔融资融券信息〕`、`A股融资融券融券资格〔融资融券信息〕`。
- **维护口径同步**：`README.md` 记录后台手工筛选下载地址与 Provider 选择规则；`dev-tools/import_index_info_catalog.py` 的期望总数同步为 2355，避免下次维护误报旧总数。
- `SKILL.md`：版本号升至 `4.23.1`，目录树中的函数库、资产库、系统数据名目录数量同步更新。

---

## [4.23.0] — 2026-06-25

**变更文件**：`SKILL.md`、`presets/data_catalog.yaml`、`presets/index_info_catalog/*.yaml`、`presets/index_info_catalog/manifest.yaml`、`presets/index_info_catalog/README.md`、`tools/search_functions.md`、`tools/run_multi_formula.md`、`dev-tools/import_index_info_catalog.py`

本次把系统支持数据名目录沉淀为随 skill 发布的 YAML 预设，并同步收紧公式数据名与回测示例文档。`quant-buddy-skill` 不新增公式诊断中枢；公式真实出数验证仍以现有 `runMultiFormulaBatchStream` 流程为准。

- **新增系统支持数据名全量索引**：新增 `presets/index_info_catalog/`，按当时的数据分类拆分为 7 个 YAML 文件，覆盖期权波动率、A 股财务、龙虎榜、境外财务、宏观策略、行业分类和旧版财务数据，合计 2351 条系统支持 `index_title`。
- **新增导入审计清单**：`manifest.yaml` 记录来源 Excel、记录数、sha256、列名校验与总条数；`README.md` 说明全量目录的检索方式。原始 `.xlsx` 不进入 skill 发布包。
- **开发导入工具外置**：新增 `dev-tools/import_index_info_catalog.py`，只作为开发维护工具，不放进 `quant-buddy-skill/scripts/`，避免被误认为 skill 运行时能力。
- **明确数据目录分工**：`data_catalog.yaml` 定位为高频精选字段，新增港/美股 EBITDA、营业收入、龙虎榜净买额、GICS 所属指数等常用条目；全量系统数据名用 `rg "关键词" presets/index_info_catalog` 检索后，在公式中使用精确 `index_title`。
- **修正文档示例**：`tools/search_functions.md` 将旧 `MA("数据", N)` 示例改为 `平均("数据", N)`，避免引用平台不存在的 `MA()` 函数。
- **补充标准回测写法**：`tools/run_multi_formula.md` 增加单因子 TopN、多因子综合分 TopN、等权基准、指数基准/超额净值与交易成本签名确认说明，强调数据名必须来自 preset 中的精确 `index_title`。
- `SKILL.md`：版本号升至 `4.23.0`，目录树与 `presets/` 使用规则同步更新。

---

## [4.22.2] — 2026-06-18

**变更文件**：`SKILL.md`、`scripts/executor.py`、`scripts/call.py`、`references/troubleshooting.md`、`tools/run_multi_formula.md`、`tools/resume_job.md`、`workflows/global-rules.md`

给批量公式接口（`runMultiFormulaBatchStream` / `resumeJob`）的错误处理加上统一的 `category` 标签 + 分层指引，让 Agent 分清「该改公式 / 后端超时 / 连接断了 / 后端崩」，不再瞎改公式或空转重试。新增字段向后兼容，缺字段有兜底。

- **修 bug**：服务端真错误码放在 `errorCode`，旧代码只读 `code` 永远拿到笼统 `"FATAL"`；现优先读 `errorCode`（`scripts/executor.py`）。
- **四类标签**：`input_error`（改公式）/ `server_timeout`（别改公式别马上重试）/ `server_error`（隔会儿试一次）/ `transport_recoverable`（唯一该 `resumeJob` 续传的），每个带 `retryable` + `guidance`。关键区分：`server_timeout`（任务多半已死）≠ `transport_recoverable`（任务还活着、线断了）。
- **客户端只透传不覆盖**：以服务端给的 `category` 为准，仅在服务端没给时补默认、给客户端自产码贴标签（`scripts/executor.py`、`scripts/call.py`）。权威分类表在服务端仓库，不在本包。
- **文档指引**：`references/troubleshooting.md`、`tools/run_multi_formula.md`、`tools/resume_job.md`、`workflows/global-rules.md` 各加按 `category` 写动作的对照表。
- **顺带修**：实时进度行（`✓`/`✗`）此前按提交顺序猜公式名、把报错贴错公式，改为按事件自带身份标注（`scripts/executor.py`）。
- `SKILL.md`：版本号升至 `4.22.2`。

---

## [4.22.1] — 2026-06-17

**变更文件**：`SKILL.md`、`scripts/executor.py`、`scripts/call.py`

本次小版本修复 `runMultiFormulaBatchStream` 的一类**接口接收错位**：客户端把后端的报错吞掉、误报成"流中断"，且成功结构与文档承诺不一致。纯客户端接收层修复，工具参数与 Agent 用法不变。

- **修复误报 `STREAM_INTERRUPTED`（`scripts/executor.py`，主修复）**：`_consume_sse` 此前默认所有响应都是 SSE 流，对后端用普通 JSON（HTTP 200）回的参数/格式校验错误（`INVALID_FORMULA` / `TASK_ID_REQUIRED` / `FORMULAS_REQUIRED` / `INVALID_FORCE_REUSABLE` / 公式数超限等**一整类**）逐行解析时匹配不到任何 SSE 帧，被当噪音丢弃，最终落到兜底分支误报"SSE 流中断，3 次续传仍失败"。现进入 SSE 循环前先按 `Content-Type` 分流：非 `text/event-stream` 的响应直接当 fatal **原样透出**后端 `error`（含 `code` / `message` / `usage` 用法提示），不再吞错。
- **兜底文案不再撒谎（`scripts/executor.py`）**：从未收到 `ready` 事件（续传循环根本没进）时，错误码改为 `NO_READY_EVENT`、文案改为"未收到 ready 事件即结束；请先检查公式格式/载荷与网络，再怀疑传输"；已握手后续传耗尽才报 `STREAM_INTERRUPTED`，且续传次数用真实计数（`call_run_multi_formula_batch_stream` 与 `call_resume_job` 此前写死"3 次"）。
- **成功/失败结构归一化成文档结构（`scripts/call.py`）**：SSE `done` 事件返回的是 compact 负载（顶层 `status`+`summary`+`results`、无 `code`/`data` 外壳、字段叫 `indexinfo_id`），与 `tools/run_multi_formula.md` 承诺的同步版结构不一致——`_process_run_multi_formula_batch` 此前因键名错配在 SSE 路径上是死代码。现重写为三态：fatal 透出 / compact 包成 `{code:0, success, data:{status,summary,results}, task_id}` 信封（注入 `data_id = indexinfo_id` 供 `readData` 串联、保留 `indexinfo_id` 向后兼容；失败/部分失败时顶层补 `message` 与 `errors[]`）/ 旧同步形态维持原失败提升逻辑。
- **`trace_id` 不再泄露给 LLM（`scripts/call.py`）**：除顶层/`data` 层外，部分失败时 `trace_id` 还会出现在 `results[]` 失败条目里。现一并从 `data.results[]`（及兼容旧 `results[]`）收集首个非空 `trace_id` 写入 session 供后续续传/调试，再从所有层级剥离；`deferred`（research_24h）响应按 spec 例外保留。
- `SKILL.md`：版本号升至 `4.22.1`。

---

## [4.22.0] — 2026-06-12

**变更文件**：`SKILL.md`、`scripts/executor.py`、`presets/dimensions.yaml`（新增）、`tools/select_by_composition.md`（新增）、`workflows/composition-select.md`（新增）

新增「已物化维度组合选股」能力：对"某个已上线维度分 TopN / 排名 / 名单 / 推荐"类问题，直接读取 `presets/dimensions.yaml` 选择 `indicator_id`，调用 `selectByComposition` 完成横截面组合选股/筛选，不走公式引擎，响应更快。

- **新增 `selectByComposition` 工具**（`scripts/executor.py`）：注册 `selectByComposition -> POST /selectByComposition`，超时 120s（轻量 DB 查询，无需按公式任务长时间等待）。
- **新增已物化维度目录**（`presets/dimensions.yaml`）：从 `qw_indicator` / `qw_dimension` 导出，包含 A 股动量与反转、基本面质量、异动监控、形态健康、趋势结构、相对强度等 score/screen 指标，每条记录含 `indicator_id`、`direction`、`output_type`、`asset_scope`、`calculation` 说明；`selectByComposition` 直接用 `indicator_id` 查库。
- **新增工具文档**（`tools/select_by_composition.md`）：说明 `selectByComposition` 的参数（`mode`/`universe`/`composition`/`screens`/`sort_by`/`top_n`/`with_breakdown`）、典型调用、输出要点与失败处理（`INDICATOR_NOT_FOUND` / 404 时退回 `quant-standard.md`）。
- **新增 leaf workflow**（`workflows/composition-select.md`）：命中条件（当前截面 TopN + 语义匹配 `dimensions.yaml` + 不要求回测/历史/IC/下载）、执行步骤（`newSession` → 读 `dimensions.yaml` → `selectByComposition`）、失败退回 `quant-standard.md` 规则。
- **SKILL.md 路由与目录更新**：
  - 原生工具优先列表新增 `selectByComposition`；
  - `newSession` 前置工具列表新增 `selectByComposition`；
  - 目录树新增 `workflows/composition-select.md`、`tools/select_by_composition.md`、`presets/dimensions.yaml`；
  - 场景路由表新增「已物化维度选股 / 维度分 TopN / 推荐股票」行，路由至 `composition-select.md`；原「量化选股 / 回测」行补充"或目录无匹配维度、需要临时构造指标"的说明。
- `SKILL.md`：版本号升至 `4.22.0`。

---

## [4.21.2] — 2026-06-11

**变更文件**：`SKILL.md`、`scripts/call.py`、`scripts/self_update.py`、`references/troubleshooting.md`

本次小版本完成「强拦截 → 软升级」闭环：旧版本用户不再因为服务端版本配置被业务接口硬拦截；普通接口成功响应携带版本心跳，客户端仅记录待更新状态，并在下一次 `newSession` 时再静默安装与激活新版，避免影响当前任务上下文。

- **成功响应版本心跳**（`scripts/call.py`）：普通业务接口成功返回时识别 `skill_latest_version` / `skill_update_available` / `skill_update_enforced:false` / `skill_self_update`；命中新版时写入 `output/.self_update_state.json`，状态为 `pending`，激活策略为 `next_newSession`，当前业务结果照常返回。
- **长 session 不强制切换**（`scripts/call.py`）：如果用户正在同一个 session 里连续使用，后台只沉淀待更新信息，不在当前上下文中替换文件或要求重读文档；等下一次 `newSession` 时再执行更新，并让新会话使用新版规则。
- **`newSession` 版本检查降频**（`scripts/call.py`）：`/version/check` 仍作为主动检查与诊断入口，但默认按 TTL 去重，避免每次新建会话都重复触发远端检查；可通过 `QBS_FORCE_VERSION_CHECK` 强制检查。
- **禁止自动降级**（`scripts/call.py`、`scripts/self_update.py`）：当服务端 `latest_version` 低于或等于本地版本时，客户端会忽略该更新信号并标注 `skill_update_ignored_reason`；`self_update.py` 直跑也会 no-op 跳过，避免测试/灰度环境配置滞后时把新版覆盖回旧版。
- **自更新更稳妥**（`scripts/self_update.py`）：下载超时提升到 5 分钟，新增至少 3 次重试；安装流程使用 staging / lock / 原子替换思路，并保留 `config.json`、`config.local.json`、`output/`、`logs/` 等用户配置与运行态数据。
- **调用入口更健壮**（`scripts/call.py`）：工具白名单运行时从 `executor.TOOL_ROUTES` 源解析，避免在 `call.py` 二次硬编码漂移；同时优化 stdin 读取，减少无输入或输入不规范时的挂起风险。
- **排错文档同步**（`references/troubleshooting.md`）：补充软升级、业务 `code:-1`、版本心跳与待更新状态的判断口径，帮助 Agent 区分 HTTP 成功、业务错误与升级提示。
- **最终答案呈现补强**（`SKILL.md`、`workflows/fast-snapshot.md`）：成功查数后必须把工具 JSON 转写成人类可读结论；默认隐藏 `task_id`、`_quota`、`skill_update_available`、`skill_self_update` 等运行态/升级字段，避免简单查询被原样 JSON 淹没。
- `SKILL.md`：版本号升至 `4.21.2`。

---

## [4.21.1] — 2026-06-09

**变更文件**：`SKILL.md`、`scripts/formula_package.py`、`presets/assets_db/stock_a.yaml`、`presets/assets_db/stock_us.yaml`

本次小版本两件事：把公式任务包的调用流程并入与其它工具一致的统一规范；并扩充本地资产库支持的境内外 ETF。

- **公式任务包调用流程对齐统一规范**（`scripts/formula_package.py`）：此前该脚本独立于 `call.py`，注册/取数/管理会绕过「先 newSession + 版本检查」前置，且请求不带 `task_id` / `user_query`。现复用 `call.py` 的 session 读取与版本守卫——
  - 调用前统一做**版本守卫**：session 创建版本与当前 skill 版本不一致时返回 `SKILL_VERSION_MISMATCH`，提示先 `newSession` 再继续；
  - 每个请求自动注入 **`task_id` / `user_query`**（连同既有的 `x-skill-version` 头），与其它工具「每个请求带当前版本 + user_query」的固定口径一致；
  - `register` / `list` / `revoke` / `refresh` 等需 api_key 的管理类操作，未建 session 时直接返回 `SESSION_REQUIRED`，强制先 `newSession`；
  - 对外取数 `query` 仍保持**无凭证、无版本门禁**（浏览器 / 第三方只读直连行为不变），从 skill 内调用时附带 session 上下文供服务端审计。
  > 配套：服务端 `registerFormulaPackage` / `refreshFormulaPackage` / `listFormulaPackages` / `revokeFormulaPackage` 同步要求 `task_id`（缺失返回 `TASK_ID_REQUIRED`）；该改动在服务端仓库，不在本 skill 内。

- **新增支持资产：境内外 ETF**（`presets/assets_db/stock_a.yaml`、`presets/assets_db/stock_us.yaml`）：
  - **A 股场内 ETF**：宽基（上证50 `SH510050` / 沪深300 `SH510300` / 中证500 `SH510500` / 中证1000 `SH512100` / 中证A500 `SZ159361` / 创业板 `SZ159915` / 科创50 `SH588000` / 科创芯片 `SH588990`）、行业（有色 `SH512400` / 钢铁 `SH515210` / 煤炭 `SH515220` / 化工 `SH516120` / 建材 `SZ159745` / 养殖 `SZ159865` / 半导体设备 `SZ159516` / 红利低波 `SH512890`）、跨境（恒生 `SH513210` / 恒生科技 `SH513180` / 中概互联 `SH513050` / 港股科技 `SH513010` / 港股通互联网 `SZ159792` / 中韩半导体 `SH513310`）、商品与债券（黄金 `SH518880` / 石油 `SH561360` / 十年国债 `SH511260` / 城投债 `SH511220`）。
  - **美股及境外 ETF**：SPDR 系列（`SPY.A` / `XLF.A` / `XLE.A` / `XLK.A` / `XLV.A` / `KRE.A` / `KBE.A` / `FEZ.A`）、iShares 安硕系列（`SOXX.O` / `LQD.A` / `HYG.A` / `EWT.A` / `EWZ.A` / `EWJ.A` / `EWU.A`）、VanEck `SMH.O`、KraneShares `KWEB.A`、全球X `ARGT.A`，以及 `JETS.A` / `MAGS.BAT` / `IGV.BAT` / `DWPP.O` 等。
  - ⚠️ ETF 仍按所在市场口径：A 股场内 ETF 行情正常，估值/财务以工具返回为准；境外 ETF **仅支持行情价格**，不支持估值/财务。
- `SKILL.md`：版本号升至 `4.21.1`；目录树资产计数同步为 `stock_a.yaml` 5540 条、`stock_us.yaml` 1068 条。

---

## [4.21.0] — 2026-06-05

**变更文件**：`SKILL.md`、`scripts/formula_package.py`（新增）、`tools/formula_package.md`（新增）、`recipes/formula-package.md`（新增）、`config.json`

新增「公式任务包（Formula Package）」对外取数能力：把一组公式注册成长期任务包，得到 `package_id` + `signature`，之后**无需 API Key**即可凭凭证流式取数（SSE），底层数据更新自动重算。适合前端页面 / 第三方只读接入。

- `scripts/formula_package.py`（新增）：公式包客户端，子命令 `register` / `query` / `list` / `revoke` / `refresh`；复用 `executor.py` 的 `load_config` / 无代理 opener / skill 版本头；`query` 走 SSE 解析并组装为 `outputs` dict，签名可由本地凭证自动补全；注册/轮换成功后凭证落盘 `output/formula_packages/<package_id>.json`。
- `tools/formula_package.md`（新增）：端点、注册参数、三种 `read_mode`（`last_day_stats` / `last_valid_per_asset` / `range_data`）的 `result.data` 结构、错误码、与 `runMultiFormulaBatchStream` 的选型对照。
- `recipes/formula-package.md`（新增）：使用说明（设计公式组 → 注册 → 取数 → 前端用 `fetch` 读 SSE 直连渲染 → 管理），含一个页面型用法的参考写法，但不在 skill 内附带成品页。
- `SKILL.md`：版本号升至 `4.21.0`；场景路由新增「对外发布公式组 / 做取数页面 / 注册任务包」一行；目录树补充 `scripts/formula_package.py` 与 `tools/formula_package.md`；frontmatter `networkEndpoints` 增列公式包注册/取数端点。
- `config.json`：`endpoint` 协议修正为 `http://`（该部署 :3010 端口为明文 HTTP，`https://` 会 SSL 握手失败）。

---

## [4.20.22] — 2026-06-03

**变更文件**：`SKILL.md`、`tools/fast_query.md`、`workflows/fast-window.md`、`workflows/render-kline.md`、`workflows/quick-lookup.md`

修复“螺纹钢最近走势”被静态判定为期货不支持的问题：将可识别期货行情/窗口序列改为有条件支持，普通“看走势”优先走数值走势，只有明确要求 K 线图片时才进入 K 线渲染流程。

- `SKILL.md`：版本号升至 `4.20.22`；数据覆盖范围中将“期货”从“完全不支持”拆为“行情/窗口序列有条件支持”，保留期权不支持；快速查数路由新增“最近走势/看走势”默认走 `fast-window.md`、未给 N 时按最近 20 个交易日；仅“画图 / K线 / 图片 / 带成交量图”进入 `render-kline.md`；新增命中 `future.yaml` 后禁止静态输出“平台不支持期货”的红线。
- `workflows/fast-window.md`：资产解析跨市场检索加入 `future.yaml`；期货主连/次主连同时命中且用户未指定时默认主连（如“螺纹钢”→“沪螺纹钢主连 / RB.SHF”）；期货仅尝试行情字段；`fast_query(window)` 不可用时转完整链路尝试 `收盘价(资产名)` / `涨跌幅("收盘", 1)`，仍失败则按工具证据受控说明。
- `workflows/render-kline.md`：适用范围收窄为明确可视化 artifact 请求；期货命中时禁止调用 `renderKLine`，普通“看走势”转数值走势，明确要求期货 K 线图时说明当前 K 线渲染工具只支持 A 股。
- `tools/fast_query.md` / `workflows/quick-lookup.md`：同步期货行情“尝试支持、以工具返回为准”的边界，不承诺期货估值、财务或 K 线图。

---

## [4.20.21] — 2026-06-01

**变更文件**：`SKILL.md`、`tools/fast_query.md`、`scripts/fetch_fastquery_csv.py`（新增）、`workflows/fast-snapshot.md`、`workflows/fast-window.md`、`workflows/fast-report-period.md`、`workflows/event-study.md`、`workflows/period-return-compare.md`、`workflows/quant-standard.md`、`workflows/quick-lookup.md`、`workflows/quick-snapshot.md`、`workflows/global-rules.md`

`fast_query` 接口大幅扩容（≤3 资产 → ≤1000 资产），同时新增 CSV 自动降级模式与限流说明；相关 workflow 中的资产数量限制描述全部同步更新。

- `tools/fast_query.md`：
  - 资产数上限从 1~3 扩至 ≤1000，`window_days` 上限从 1~60 扩至 1~2500；删除"≥4 资产"的不适用限制。
  - 新增**限流表**：最大资产数 1,000（`ASSETS_EXCEED_LIMIT`）、最大交易日数 2,500（`WINDOW_DAYS_EXCEED_LIMIT` / `DATE_RANGE_EXCEED_LIMIT`）、单次最大数据点 200,000（`DATA_POINTS_EXCEED_LIMIT`）、每日用户级数据点 1,000,000、每日 CSV 下载 50 次；数据点计算公式同步说明。
  - 新增 **CSV 模式返回结构**：数据点 > 500 时服务端自动切换 CSV 格式，`mode:"csv"` + `csv_fields[].csv_url` + `summary`；处理规则包括汇报 `summary`、展示下载链接、禁止在对话中展开 CSV 内容。
  - 错误码表新增 6 条限流错误。
- `scripts/fetch_fastquery_csv.py`（新增）：下载并解析 `fast_query` CSV 模式返回的 `csv_url`，支持宽表格式（`ticker,name,<日期1>,<日期2>…`），对每个资产计算首值/末值/最高/最低/区间涨跌幅，输出 JSON；仅依赖 Python 标准库（`urllib`/`csv`/`json`），支持 `--full` 全序列输出与 `--max-points` 截断。
- `workflows/global-rules.md` / `workflows/quick-lookup.md` / `workflows/quick-snapshot.md`：资产数量描述从"1~3 个"统一改为"≤1000 个（明确列出的资产）"。
- 其余 workflow（`fast-snapshot.md`、`fast-window.md`、`fast-report-period.md`、`event-study.md`、`period-return-compare.md`、`quant-standard.md`）：细节描述与新接口规格对齐。

---

## [4.20.20] — 2026-05-26

**变更文件**：`SKILL.md`、`tools/fast_query.md`、`workflows/quant-standard.md`

修正 `fast_query` 字段市场范围：总市值仅 A 股（之前版本误标为 A/US/HK）；财务字段 ROE/毛利率统一扩展至 A/US/HK；`stock_us.yaml` 注释更正为"美股及境外ETF"。

- `tools/fast_query.md`：
  - `总市值`：从"A/US/HK 均支持"改回"仅 A 股"（亿元）；港美股查询返回 `FIELD_MARKET_MISMATCH`。
  - 财务字段：`ROE` 从"仅 A 股"升为"A/US/HK 均支持"；`毛利率` 显式加入 A/US/HK 均支持列表；派生字段 `资产负债率` 同步注明公式 `(总资产 - 净资产) / 总资产 × 100`。
  - 财务字段说明头部注明"所有财务字段统一返回**单季**数据，A/US/HK 一致"。
  - `FIELD_MARKET_MISMATCH` 错误描述更新为"港/美股查总市值/流通市值/换手率等仅 A 股字段"。
- `SKILL.md`：目录树注释 `stock_us.yaml` 说明改为"美股及境外ETF"。
- `workflows/quant-standard.md`：资产确认表格"美股 → `stock_us.yaml`"备注同步为"美股及境外ETF"。

---

## [4.20.19] — 2026-05-25

**变更文件**：`scripts/call.py`

扩展流式进度转发：`resumeJob` 工具与 `runMultiFormulaBatchStream` 共享实时 stderr 转发路径，用户在终端可逐条看到后台任务进度。

- `scripts/call.py`：`_run_executor()` 中将流式进度工具集合从单个 `runMultiFormulaBatchStream` 扩为 `{"runMultiFormulaBatchStream", "resumeJob"}`，注释从"runMultiFormulaBatchStream：实时转发 stderr"改为"流式进度工具：实时转发 stderr"；逻辑不变，仅扩展触发范围。

---

## [4.20.18b] — 2026-05-22

**变更文件**：`SKILL.md`、`workflows/render-kline.md`、`workflows/fast-snapshot.md`、`workflows/fast-window.md`、`workflows/global-rules.md`、`recipes/download-data.md`

补充 K 线工作流的 `newSession` 前置门禁规则；新增模糊词处理规则，明确综合分析请求直行与单点定义性请求反问的分支。

- `SKILL.md`：新增**模糊词处理规则**——技术分析类/走势判断类/盘面定性类/健康度类词的判定流程：①综合分析请求（≥2 维度或明确说"全面/综合分析"）→ 走 `stockProfile` 直行，报告首句告知口径；②孤立的单点定义性请求 → 必须反问澄清。
- `workflows/render-kline.md`：新增 **K-1 门禁**（`newSession 已建立`）——调用任何平台工具前本轮必须已有 `newSession` 记录，未通过则 MISSING_NEW_SESSION（HIGH 级）；Step 0 同步补充 `newSession` 前置步骤。

---

## [4.20.18a] — 2026-05-21

**变更文件**：`tools/fast_query.md`、`workflows/fast-report-period.md`、`workflows/fast-snapshot.md`、`workflows/fast-window.md`、`workflows/period-return-compare.md`

将所有 workflow 中对 `fast_query` 返回结构的描述从旧版嵌套数组（`results[].fields[]`）更新为新版 compact 格式（顶层提升 `dates`/`fields_meta`，`results.{资产名}.{字段名}` 直接是数值）。

- `tools/fast_query.md`：返回结构重写——新增顶层 `fields_meta`（单位+日期类型，只声明一次）；`value` 模式改为字典 `results.{资产名}.{字段名}` 直接是数值，公共日期提升至 `dates.{date_type}`；日期 fallback 时字段值为 `{v, d, fallback: true}`；`series` 模式改为列式 `dates` 共享日期轴 + 等长值数组，日期轴不同时为 `{dates, values}` 对象。
- `workflows/fast-snapshot.md` / `fast-window.md` / `fast-report-period.md` / `period-return-compare.md`：取值规则、首句模板、统计规则全部对齐 compact 格式；删除所有 `results[i].fields[j]` 写法，改为 `results.{资产名}.{字段名}`；日期字段从 `fields[j].date` 改为 `dates.trade_date` / `dates.report_period`；单位从 `fields[j].unit` 改为 `fields_meta.{字段名}.unit`。

---

## [4.20.18] — 2026-05-20

**变更文件**：`SKILL.md`、`tools/fast_query.md`、`workflows/fast-snapshot.md`、`workflows/fast-window.md`、`workflows/quick-snapshot.md`、`presets/assets_db/stock_hk.yaml`、`presets/assets_db/stock_us.yaml`、`presets/data_catalog.yaml`

统一 A 股/港股/美股估值白名单：港美股新增 TTM〔估值数据〕（日频），PE_TTM/PB/PS_TTM/股息率/PCF 三市场全部支持，不再需要替换为单季版。

- `tools/fast_query.md`：估值白名单从"仅 A 股"改为"A/US/HK 均支持（TTM〔估值数据〕）"，新增 PCF/市现率/PCF_现金净流量；FIELD_MARKET_MISMATCH 错误描述缩减为仅提及流通市值/换手率/ROE。
- `workflows/fast-snapshot.md`：字段映射表 PE_TTM/PB/PS_TTM/股息率从"仅 A 股"改为"A/US/HK"，新增 PCF 两行；市场范围警告同步更新。
- `workflows/fast-window.md`：参数提取规则中估值字段市场范围同步更新。
- `workflows/quick-snapshot.md`：估值类公式模板注释从"仅适用 A 股"改为"A 股 index_title 模板，港美股走 fast_query"。
- `SKILL.md`：Fast Path 白名单判断从"自动替换为单季版"改为"TTM 估值已统一支持"；港美股数据范围限制同步更新，估值类改为 A/US/HK 全市场支持。
- `presets/assets_db/stock_hk.yaml` / `stock_us.yaml`：头部注释从"仅支持行情价格数据"改为"支持行情价格 + TTM 估值 + 财务"。
- `presets/data_catalog.yaml`：新增 A 股 PCF 两条（经营活动现金流/现金净流量），港股 TTM 估值 6 条，美股 TTM 估值 6 条。

---

## [4.20.17] — 2026-05-20

**变更文件**：`SKILL.md`、`tools/stock_profile.md`、`tools/fast_query.md`、`workflows/stock-profile.md`、`workflows/quick-lookup.md`、`workflows/quant-standard.md`、`scripts/executor.py`、测试台 `agent/tools_schema.py`、`agent/local_tools.py`、`agent/tool_contracts.py`

新增 `stockProfile` 个股预计算指标画像能力，承接“分析一下 XX 个股 / 个股画像 / 指标概览 / 估值财务资金走势综合看一下”等开放式单股综合分析请求，同时保留简单查数走 `fast_query`、IC 预测力走 `scanDimensions` 的边界。

- `SKILL.md`：版本号升至 `4.20.17`；description 新增单股预计算指标画像能力；目录树、工具清单和场景路由新增 `stock-profile.md` / `stockProfile`；快速查数路由新增开放式单股指标画像分支，并将 `stockProfile` 纳入“读取 leaf workflow 前禁止直接调用”的红线。
- `tools/stock_profile.md`：新增 `stockProfile` 工具文档，明确实际工具名、参数、返回结构、维度口径、日内 `close_price` 刷新注意事项、错误处理和输出规则。
- `workflows/stock-profile.md`：新增单股指标画像 leaf workflow，规定 `newSession`、资产确认、`stockProfile` 调用、按维度输出事实摘要，以及禁止买卖建议、目标价和价格预测。
- `tools/fast_query.md` / `workflows/quick-lookup.md` / `workflows/quant-standard.md`：同步防误路由说明，开放式个股画像走 `stockProfile`，单字段行情/估值/财务、窗口序列和量化任务仍走原有路径。
- `scripts/executor.py`：注册 `stockProfile -> POST /stockProfile`，并配置 900s 工具超时。
- 测试台 `agent/tools_schema.py`、`agent/local_tools.py`、`agent/tool_contracts.py`：同步暴露 `stockProfile` schema 和平台工具名集合，确保 agent 可调用、审计识别并禁止 Bash 包装原生工具。

---

## [4.20.16] — 2026-05-19

**变更文件**：`scripts/call.py`

修复 `version/check` 调用缺少追踪参数 + 空串 `user_query` 注入失效两个小问题，提升服务端 audit 的追踪完整度。

- `scripts/call.py`：
  - `newSession` 在调用 `GET /skill/version/check` 时，将本次生成的 `task_id` 与 `user_query`（如有）拼入 query string，服务端 audit 中间件可通过 `req.query` 读取并落库，userHistory 可见完整 trace。
  - 业务工具自动注入 `user_query` 时，条件从 `"user_query" not in params` 改为 `not params.get("user_query")`，Agent 误传空串时同样从 `.session.json` 恢复，避免 `user_query` 大量为空导致后台无法追踪原始问题。

---

## [4.20.15] — 2026-05-15

**变更文件**：`SKILL.md`、`tools/fast_query.md`、`workflows/global-rules.md`、`workflows/period-return-compare.md`、`workflows/event-study.md`、`workflows/fast-window.md`、`workflows/fast-report-period.md`、`workflows/quick-report-period.md`、`workflows/quant-standard.md`、`scripts/executor.py`、`scripts/call.py`、`scripts/quant_api.py`、测试台 `agent/*.py`

收敛公式执行工具契约与高频 fast path：统一使用 `runMultiFormulaBatchStream`，减少 fixed-window / 单事件窗口 / 港美股财务查询误入公式链或静态拒答的问题；同时保留 5/14 的 SSE 必填参数与 session 上报修复。

- `SKILL.md`：版本号升至 `4.20.15`；首屏改为短路径优先，新增工具名与 unknown-tool 红线，明确公式执行唯一工具名为 `runMultiFormulaBatchStream`，旧名 `runMultiFormulaBatch` / `runMultiFormula` / `run_multi_formula` 0 次重试；移除普通查数前的 `.session` 本地探测，禁止 Bash / shell / Python / `scripts/call.py` 包装已有原生工具。
- `tools/fast_query.md`：同步说明 `window` 支持 `window_days` 或 `start_date`/`end_date`，固定返回序列且无需传 `result_mode`；`report` 财务字段说明改为 A/US/HK 部分字段以工具返回为准。
- `workflows/global-rules.md`：在关键规则速查顶部新增工具名与错误恢复红线，防止 unknown tool 后重复试错。
- `workflows/period-return-compare.md`：固定区间累计涨跌幅对比改为 `fast_query(query_type="window")` 日期范围模式，禁止再走公式链、`readData`、`force_reusable_*` 或分钟频参数。
- `workflows/event-study.md`：新增单事件单资产窗口收益 Fast Path，一次 `fast_query(window)` 拉取事件日后序列，再在返回 `series` 内定位 T+N/T+M；固定起止区间收益改路由至 `period-return-compare.md`。
- `workflows/fast-window.md`：新增 `report_period` 稀疏序列收敛规则；报告期/单季口径字段返回稀疏 series 时可直接回答，不因稀疏升级到公式链。
- `workflows/fast-report-period.md` / `workflows/quick-report-period.md`：港股/美股财务不再静态拒答，先尝试 `fast_query(query_type="report")`，仅按工具返回说明不支持或字段缺失；FIELD_UNRESOLVABLE fallback 复用当前 session。
- `scripts/executor.py`：在网络调用前新增 `runMultiFormulaBatchStream` 必填参数校验；缺 `task_id` 或 `formulas` 时本地返回结构化错误并退出，不再向服务端发送空 body 或不完整请求。
- `scripts/call.py`：在包装层增加同类前置校验，避免无 `GZQ_PARAMS` / 空参数时静默使用 `{}`；同时修正 `@file` 模式下自动注入 session 后未回写参数文件的问题。
- `scripts/quant_api.py` + `agent/test_agent.py`：直连 `QuantAPI` 创建 `newSession` 时，同步向 `/skill/session/begin` fire-and-forget 上报 `task_id` 与当前题目 `user_query`；上报失败不阻断本地 session 创建。
- 测试台 `agent/tools_schema.py`、`agent/tool_contracts.py`、`agent/trace_audit.py`、`agent/local_tools.py`、`agent/check_force_reusable_full.py`：同步可见工具、契约校验与审计口径为 `runMultiFormulaBatchStream`，将旧名纳入 deprecated 识别；补齐 `resumeJob` 工具定义。

---

## [4.20.14] — 2026-05-13

**变更文件**：`SKILL.md`、`tools/fast_query.md`、`workflows/fast-window.md`、`workflows/fast-snapshot.md`

两类独立修改：① 认证体验改进；② 同步 `fastQuery` 接口最新规格（`window` 模式支持日期范围 + 估值/财务字段市场范围扩展）。

### 认证体验改进

- `SKILL.md` 硬规则 0：检查时机列表从 3 条扩展为 4 条，新增 ④**首次使用检测**——
  - 在本对话中准备调用第一个平台工具**之前**，先检查 `output/` 下是否存在任何 `.session*.json` 文件。
  - **不存在**（从未建立过 session）：主动读取 `config.json` 检查 `api_key`；为空则立即输出新用户引导消息并停止，非空则继续执行，后续不再重复检查。
  - **存在**（已有 session 文件）：跳过此检查，走原有后验路径，行为与 4.20.13 完全一致。
  - 说明：此条仅作为新用户体验保障（单次豁免），不影响正常使用路径；已有 Key 的老用户完全不受影响。

### fastQuery 接口规格同步

`window` 模式原生支持 `start_date`/`end_date`（此前只支持 `window_days`），估值/财务字段市场范围由"仅A股"扩展至 A/US/HK（部分字段仍仅A股）。

- `tools/fast_query.md`：
  - 参数表：`window_days` 改为可选，说明与 `start_date`/`end_date` 二选一；`start_date`/`end_date` 移除"仅 snapshot/report 可用"限制，三种 `query_type` 均可传。
  - 日期规则：删除 `DATE_RANGE_WINDOW_CONFLICT`（已移除）；新增 `DATE_BEFORE_SYSTEM_LIMIT`（日期早于 `20050104`）；修正 `MISSING_START_DATE` 触发条件（仅 `result_mode=series` 且未传 `start_date` 时）。
  - fields 白名单：估值字段 PE/PE_TTM/PB/PS_TTM/总市值/股息率 → A/US/HK 均支持；流通市值/换手率仍仅A股；财务字段除 ROE 外扩展至 A/US/HK。
  - 错误表 Layer 4：新增 `DERIVED_COMPUTE_FAILED`。
- `workflows/fast-window.md`：
  - 标题/描述：改为"最近N日序列 / 固定区间序列"，移除"固定日期范围不属于本 workflow"限制。
  - 执行步骤 ①④：允许传 `start_date`/`end_date`，删除日期范围禁止说明。
  - 参数表：新增 `start_date`/`end_date` 行；删去"禁止参数"中"日期范围与 window 互斥"项。
  - 调用示例：新增固定日期区间示例。
  - 错误表：删 `DATE_RANGE_WINDOW_CONFLICT`；`MISSING_WINDOW_DAYS` → `MISSING_WINDOW_PARAMS`。
- `workflows/fast-snapshot.md`：
  - 字段映射表顶部警告改为精确说明：PE/PB/PS_TTM/总市值/股息率 → A/US/HK；流通市值/换手率 → 仅A股。
  - 字段表中各估值行的"仅A股"备注同步更新。

---

## [4.20.13] — 2026-05-09

**变更文件**：`scripts/executor.py`、`scripts/call.py`、`scripts/quant_api.py`、`tools/run_multi_formula.md`

`runMultiFormulaBatch` 内部切换为 SSE 主路径（spec：`docs/runMultiFormulaBatch-sse-spec.md`）。LLM 可见工具名与返回结构**完全保持不变**，本次升级不需要清空旧 session。

- `scripts/executor.py`：新增 `call_run_multi_formula_batch_stream()`，逐行解析 SSE（`ready` / `progress` / `result` / `formula_error` / `done` / `fatal` / `: keepalive`）；在 `main()` 主分发处为 `runMultiFormulaBatch` 特判走 SSE。
  - **Idempotency-Key**：基于 `task_id+formulas+begin_date+use_minute_data+force_reusable_array` 哈希派生，跨子进程重调仍一致；避免重复扣费。
  - **断线续传**：拿到 `trace_id` 后按 `task_id+trace_id+last_event_id` 重连，最多 3 次，退避 1s/3s/9s。
  - **可控 fallback**：仅在首次 POST 且尚未读到任何事件且 HTTP 返回 404/405/406 时，才回退到同步老接口 `/skill/runMultiFormulaBatch`；中途断线一律走 resume，不重复提交。
  - `TOOL_TIMEOUTS["runMultiFormulaBatch"]` 900s → 1800s，与服务端取消 5min 网关超时对齐。
- `scripts/call.py`：subprocess 外层超时参数化，`runMultiFormulaBatch` 1800s，其余工具仍为 900s，避免与内层 SSE 超时互相打架；响应中的 `trace_id` 持久化到 `.session.json` 后从输出中剥离，不暴露给 LLM。
- `scripts/quant_api.py`：同步特判 `runMultiFormulaBatch` 走 SSE，避免 Python API 划过 SSE 继续打同步。
- `tools/run_multi_formula.md`：底部新增「实现说明（无需 LLM 关心）」一节，明确不允许 LLM 直调 `runMultiFormulaBatchStream`。
- 后续按最新接口说明补齐 `research_24h` / `deferred` 行为：`ready` 事件额外记录 `job_id` / `execution_profile` / `queue` / `stream_url`；收到 `deferred` 时直接返回 job ack；`execution_profile` 纳入幂等键；deferred 响应保留 `trace_id` / `stream_url` 给后续 resume。
- 日志名修订：走 SSE 主路径时 `logs/*.jsonl` 中 `tool` 字段记录为 `runMultiFormulaBatchStream`，仅在回退到同步老接口时才记 `runMultiFormulaBatch`，便于审计/计费区分两条路径。

> 封面保证：工具名、参数、同步 JSON 返回与 v4.20.12 完全一致；公式上限、计费表未变。

---

## [4.20.12] — 2026-05-09

**变更文件**：`SKILL.md`、`scripts/call.py`

针对 claude-sonnet-4.6 等不会主动加载 `tools/*.md` 的模型，加固执行端参数容错与入口处的 schema 显眼提示，避免同类 schema 错误重复消耗工具调用预算。

- `scripts/call.py` `_normalize_params`：
  - `confirmDataMulti`：自动把 `queries` / `query` / `descriptions` / `names` 等常见错误参数名归一化为 `data_desc`（list 自动逗号合并）。
  - `readData`：自动把 `variable_names` / `variable_name` / `index_title` / `index_titles` 归一化为 `ids`；并新增 hex `_id` 客户端校验，传入中文变量名等非法 id 时立即返回结构化错误，**不再发出无效远程调用**。
- `scripts/call.py` 新增 `_maybe_abort_on_client_validation`，让客户端校验错误在调用 executor 之前阻断。
- `SKILL.md`：硬规则之前新增**「平台工具参数速查」**段，用 ✅/❌ 表格列出三个最高频的 schema 错误（`confirmDataMulti.data_desc` 字符串、session 中间变量必须双引号引用、`readData.ids` 必须是 hex `_id`）。前置位置确保即便模型不读 `tools/*.md` 也能命中。

---

## [4.20.11] — 2026-05-09

**变更文件**：`SKILL.md`、`workflows/global-rules.md`、`workflows/quant-standard.md`、`workflows/event-study.md`、`workflows/regime-segmentation.md`

修复 v4.20.10 中因规则过硬导致的过度工具调用问题：字段确认改为保留用户口径但优先使用平台中文规范查询词，TopN 数值读取不再强制 `precheck`，工具清单自检不再诱导 Agent 搜索或读取 checklist 文件。

- `SKILL.md`：版本号升至 `4.20.11`；工具调用前清单改为三条心内自检，明确禁止为执行清单而搜索、加载或读取 `recipes/tool-call-checklist.md`。
- `workflows/global-rules.md`：指标口径规则从“查询词必须包含用户原始表达”改为“用户口径即需求，不等于查询词原样照抄”；用户要 `PE(TTM)` 时首选 `confirmDataMulti("市盈率 TTM")` 并回检 TTM 口径。
- `workflows/quant-standard.md`：当前截面 TopN 读取中，`precheck` 降级为大表保护；已通过 `取前(..., 返回数值)` 收敛的 TopN 展示值直接用 `readData(mode="last_column_full")`，且 `precheck` 不支持时禁止围绕它重试。
- `workflows/event-study.md` / `workflows/regime-segmentation.md`：修正 `PE(TTM)` 作为 `confirmDataMulti` 示例时的说明，避免事件研究和区间识别路径继续把 `PE(TTM)` 原样当查询词。

---

## [4.20.10] — 2026-05-07

**变更文件**：`SKILL.md`、`tools/fast_query.md`、`workflows/fast-snapshot.md`、`tools/get_card_formulas.md`、`presets/cases_index.yaml`、`workflows/quant-standard.md`、`tools/run_multi_formula.md`、`scripts/quant_api.py`、`recipes/value-pe-strategy.md`、`recipes/ma-crossover-backtest.md`、`recipes/industry-aggregation.md`

修复 Fast Path 今日行情查询被错误排除、`getCardFormulas` 接口参数变更为名称搜索、全市场公式写法和 readData 参数两处高频错误；另修复工具名混淆导致的高频 `未知工具` 死循环，新增失败熔断与受控失败答复两条硬规则。

- `SKILL.md` + `tools/fast_query.md` + `workflows/fast-snapshot.md`：Fast Path 条件 #4 去除对"今天/今日/当日/当前/实时/盘中"的过度排除，仅保留"排名/筛选/全市场"语义的拦截；新增"日内刷新行为"说明——`snapshot` 模式不传 `start_date` 时服务端自动启用盘中刷新（等效 `use_minute_data: true`），无需在参数中额外声明。
- `tools/get_card_formulas.md`：接口参数由 `card_ids`（MongoDB ObjectId 数组）变更为 `card_names`（卡片名称数组），支持服务端大小写不敏感的子串模糊匹配；移除单张兼容写法 `card_id`；更新示例、错误码说明。
- `presets/cases_index.yaml`：头部注释同步更新为 `getCardFormulas(card_names=["卡片名称"])`。
- `workflows/quant-standard.md`：
  - 资产宇宙收敛规则新增 ⚠️ 警告：`收盘价("万得全A")` 返回指数一维序列，**禁止**用于全市场筛选，必须改用 `"全市场每日收盘价" * 板块(万得全A)`；
  - 公式引用预确认表"全市场数据集"示例区同步补充相同反例；
  - 工具速查表 Step6 `readData` 行内新增提示：`ids` 必须是 hex `_id`，不能传中文变量名。
- `tools/run_multi_formula.md`：文件顶部新增 `⛔` 警告框，明确 LLM 可调用的唯一工具名为 `runMultiFormulaBatch`，禁止使用 `runMultiFormula` 或 `run_multi_formula`（均为无效名），收到 `未知工具` 后禁止以任何名称变体重试。
- `SKILL.md`（续）：原硬规则 3–8 整体后移为 5–10，插入两条新规则：
  - 规则 3（**工具失败熔断**）：同一工具名 + 同类错误最多重试 1 次；`runMultiFormula`/`run_multi_formula` 是无效旧名，收到 `未知工具` 后禁止再次调用同名；第 2 次仍失败必须切换备用路径或输出受控失败答复。
  - 规则 4（**受控失败答复**）：任何 workflow 失败退出时禁止空白结束，必须输出含"①问题复述 ②失败步骤 ③原因说明"的结构化答复。
  - 文档层级说明中"硬规则 4 条"同步更新为"硬规则 10 条"。
- `scripts/quant_api.py`：`get_card_formulas()` 函数签名及内部 payload 由 `card_ids` → `card_names`，与接口变更对齐。
- `recipes/value-pe-strategy.md` / `recipes/ma-crossover-backtest.md` / `recipes/industry-aggregation.md`：bash 调用示例中 `'{"card_ids": ["<相关卡片id>"]}'` 统一改为 `'{"card_names": ["<相关卡片名称>"]}'`。

---

## [4.20.9] — 2026-05-07

**变更文件**：`SKILL.md`、`workflows/fast-snapshot.md`、`workflows/fast-window.md`、`workflows/fast-report-period.md`、`workflows/quick-snapshot.md`

强制任何涉及资产的操作在调用远程工具前都先查本地资产库，消除服务端 `asset_resolve` 耗时并在歧义时主动澄清用户。

- `SKILL.md`：硬规则 #2 中"确认资产也必须先查本地库"扩展为**任何场景**——不再局限于用户显式说「确认资产/找代码」的情况；凡是出现资产名称、简称或代码，均须先 `grep presets/assets_db/{类型}.yaml`；命中唯一则用 ticker 替换中文名传参，命中多条则向用户澄清，未命中才保留原始名由服务端兜底；禁止绕过本地库直接把中文名传给远程工具。
- `workflows/fast-snapshot.md`：执行步骤 3→4，在 ① 和 ② 之间插入步骤 ①.5（本地 grep 资产确认）。
- `workflows/fast-window.md`：执行步骤 3→4，在 ① 和 ② 之间插入步骤 ①.5（本地 grep 资产确认）。
- `workflows/fast-report-period.md`：执行步骤 3→4，在 ① 和 ② 之间插入步骤 ①.5（本地 grep 资产确认）。
- `workflows/quick-snapshot.md`：Step 1 资产确认范围由「2~3 个资产才查本地库」改为「**含单资产在内**均须先查本地库」。

---

## [4.20.8] — 2026-05-06

**变更文件**：`SKILL.md`、`agent/tools_schema.py`、`scripts/executor.py`、`scripts/call.py`、`scripts/quant_api.py`、`presets/assets_db/*.yaml`、`presets/sectors.yaml`、`presets/themes.yaml`、`tools/read_data.md`、`tools/download_data.md`、`workflows/*.md`、`recipes/download-data.md`、`references/troubleshooting.md`、`datasets/**/*.json`

将资产确认默认路径切换为本地全量资产库 `presets/assets_db/`，移除旧的 `presets/assets.yaml` 与远程 `confirmMultipleAssets` 工具入口；资产未唯一命中时直接报错/澄清，不再远程兜底。

- `presets/assets.yaml`：物理删除，所有有效 workflow 改为 grep `presets/assets_db/{类型}.yaml`。
- `scripts/executor.py` / `scripts/call.py` / `scripts/quant_api.py` / `agent/tools_schema.py`：删除 `confirmMultipleAssets` 路由、参数归一化、Python wrapper 和工具 schema。
- `SKILL.md` / `workflows/*.md` / `references/troubleshooting.md`：资产确认规则改为本地 `assets_db` 唯一命中；未命中或多命中时停止并说明/澄清。
- `tools/read_data.md` / `agent/tools_schema.py`：按新版 `POST /skill/readData` 接口更新 mode 与参数说明，新增 `mode="range_data"` 及 `assets` / `max_cells` / `nan_handling` 参数。
- `workflows/*.md` / `tools/download_data.md` / `recipes/download-data.md`：将连续区间原始数据、下载 403 替代路径和短窗序列读取切换为受限日期区间的 `readData(mode="range_data")`，移除旧 `full` / `last_n_rows` 指引。
- `datasets/**/*.json`：从有效 `expected_tools` 中移除 `confirmMultipleAssets`。

---

## [4.20.7] — 2026-05-06

**变更文件**：`SKILL.md`、`scripts/self_update.py`、`references/troubleshooting.md`、`tools/fast_query.md`、`workflows/fast-snapshot.md`、`workflows/fast-window.md`、`workflows/fast-report-period.md`

强化服务端强制版本拦截后的更新恢复链路，将单一 npx 更新路径扩展为 `npx update` → `npx add` → `Python Zip Fallback`，降低无 Node、无 npx、网络失败、Windows 权限失败场景下的用户卡死率。

> 📌 **后续已反转**：本条所述「npx 优先」顺序已在更晚版本被改回「Python Zip 优先」，详见当前 `references/troubleshooting.md` 与服务端协议块 `try_order` 字段。本段保留仅作历史审计。

- `SKILL.md`：版本号从 `4.20.6` 升至 `4.20.7`；硬规则 #8 (B) 新增 `[QBS:SKILL_UPDATE_REQUIRED]` 协议块解析，支持读取 `required_version` / `update_cmd` / `add_cmd` / `python_zip_available` / `zip_url` / `zip_sha512` / `zip_root` / `github_zip_skill_path`。
- `SKILL.md`：服务端要求升级时的处理顺序改为先 `npx skills update`，仅在明确未安装时执行 `npx skills add`；npx/node/权限/symlink/网络失败时进入 Python Zip Fallback，不再把 `add --copy` 作为默认分支。
- `SKILL.md`：Python Zip Fallback 要求下载官方 zip 后先流式校验 SHA-512；不一致时放弃该 zip 包，禁止解压或替换正式 skill 目录；解压必须走 staging，拒绝路径穿越，并保留 `config.json` / `config.local.json`。
- `scripts/self_update.py`：新增标准库自更新脚本，支持 `--url` / `--zip-path`、`--sha512`、`--version`、`--zip-skill-path`、`--dry-run`；执行下载、SHA-512 校验、安全解压、必要文件检查、版本校验、备份、保留配置和替换安装。
- `references/troubleshooting.md`：版本不匹配表格同步新的三段更新链路，补充 Python Zip、SHA-512 不一致、包版本不匹配、全部路径失败等处理方式。
- `tools/fast_query.md`：补充 `start_date`、`end_date`、`result_mode` 参数与返回结构，明确 `value` 默认返回最后有效值、`series` 返回完整序列，`window` 与固定日期范围互斥。
- `workflows/fast-snapshot.md` / `workflows/fast-report-period.md`：支持固定日期范围下的最后有效值与完整序列取值规则，补充 `result_mode="series"` 示例。
- `workflows/fast-window.md` + `SKILL.md`：明确 `fast-window.md` 只处理最近 N 日，不处理固定起止日期；固定日期范围行情/估值序列路由到 `fast-snapshot.md`，财务序列路由到 `fast-report-period.md`。

---

## [4.20.6] — 2026-04-30

**变更文件**：`scripts/call.py`、`SKILL.md`、`workflows/run-formula-chain.md`、`workflows/global-rules.md`、`tools/run_multi_formula.md`

修复 Windows GBK 终端下终端打印失败的问题，以及 `runMultiFormulaBatch` 返回 `code=0` 但 `data.success=false` 时未能识别失败的问题（接 `r4alpha_qbs_runmultiformula_empty_stdout_repro_20260430` 复盘）；同步将服务端切批硬上限更新为 10 条/批。

- `scripts/call.py`：
  - 新增 `_configure_parent_stdio()`：`main()` 启动时把 `sys.stdout/stderr` 重设为 `UTF-8 + errors='replace'` 的 `TextIOWrapper`，从源头消除 GBK 终端打印 emoji/中文的编码异常。best-effort 实现，失败不抛。
  - 新增 `_safe_print(text, *, is_stderr=False)`：三层兜底——① 正常 `print`；② 捕获 `UnicodeEncodeError` 后用 `buffer.write(... encode(replace))`；③ 仍失败时打印纯 ASCII 提示，告知结果已存入 `gzq_out.txt`。
  - 主 executor 路径（`_run_executor` 后 stdout/stderr 打印）的 `except UnicodeEncodeError: pass` 改为 buffer 直写 + `errors='replace'`；原有行为是静默跳过，Agent 得到空 stdout 却无法感知需要回读 `gzq_out.txt`。
  - 替换三处裸 `print()` 路径为 `_safe_print()`：`newSession` 结果、`webSearch / buildEventStudy` 结果、`SKILL_VERSION_MISMATCH` 错误信封（三处在主 executor 修复时被遗漏）。
  - 新增 `_process_run_multi_formula_batch()` 后处理钩子，触发条件：`code=0` 且 `data.success=false`；在顶层注入 `success: false`；将 `data.errors[]` 提升至顶层并精简为 `formula / leftName / error / errorType` 四字段；注入区分「全部失败」/「部分成功」的可读 `message`；不篡改服务端 `code` 与进程退出码。
  - `import io` 一同补入。
- `SKILL.md`（工具调用方式章节）：`gzq_out.txt` 回读路径从硬写 `/tmp/` 改为跨平台说明——Linux/macOS 用 `cat /tmp/gzq_out.txt`，Windows PowerShell 用 `Get-Content "$env:TEMP\gzq_out.txt" -Encoding UTF8`。原文 `/tmp/` 在 Windows 上实际为 `%TEMP%`，路径错误导致回读彻底失效。
- `workflows/run-formula-chain.md`（失败处理表）：
  - 「stdout 截断」行：补充 Windows PowerShell 回读路径，与 SKILL.md 保持一致。
  - 新增「stdout 完全为空（exit code=0）」行：明确指引 ① 先查 `%TEMP%\gzq_out.txt`；② 再查 `quant-buddy-skill/logs/<task_id>.jsonl`；只要其一含 `code=0`、`success:true`、`index_info._id`，可直接进入 `readData`，不必重跑公式。来自复盘文档 Section 12 实测结论：服务端结果已落盘，仅终端打印失败。
- `tools/run_multi_formula.md` + `workflows/global-rules.md`（切批上限）：服务端对单次 `runMultiFormulaBatch` 的公式数硬上限由 20 调整为 **10**，本 skill 切批阈值与服务端对齐（原“保守收紧为 10”的说法同步去除，两者已一致）。限制表中各 tier 的服务端上限一列由 20 改为 10。

---

## [4.20.5] — 2026-04-30

**变更文件**：`SKILL.md`、`references/troubleshooting.md`、`workflows/run-formula-chain.md`

强化版本不匹配场景的自愈流程，堵住"Agent 改本地版本号字符串伪造一致"的欺骗式修复路径。

- `SKILL.md`：硬规则 #8 重写——区分两类版本不匹配信号：
  - (A) 本地 session ↔ 本地 SKILL.md 版本不一致（`SKILL_VERSION_MISMATCH`）：保留原 `newSession` + 重读 + 重跑流程；
  - (B) 服务端要求版本高于本地（响应文案提示 `npx skills update` / `skill 版本过低` 等）：默认 `npx skills update pseudo-longinus/quant-buddy-skills -y`；若 `update` 报 `not installed` 则回落到 `npx skills add pseudo-longinus/quant-buddy-skills -g --all`（`--all` = `--skill '*' --agent '*' -y`，CLI 内部展开，cmd/PowerShell/bash 都通用，规避 Windows cmd 把 `'*'` 当字面量传入而报 `Invalid agents: '*'` 的坑）；Windows 上 symlink/`EPERM` 报错时末尾追加 `--copy` 重试；用户拿不准装在哪可让其执行 `npx skills list -g --json` 自检。
  - 新增 **P0 红线**：禁止用 `replace_string_in_file` / `multi_replace_string_in_file` / 终端 `sed` / `echo >` 等任何方式，修改本地 `SKILL.md` / `config.json` / `scripts/*.py` / `CHANGELOG.md` 中的 `version` 字段，或改写 `.session.json` 的 `skill_version_at_creation`，企图蒙混版本校验——这种做法会让本地工具签名继续过时，后续调用必然继续失败，且服务端审计日志记录真实上报版本，伪造无效。
- `references/troubleshooting.md`：「版本不匹配」表格扩展为 7 行，覆盖「老用户更新 / 新用户首装回落 / Windows --copy / 不确定装在哪自检 / npx 命令失败」全部分支。
- `workflows/run-formula-chain.md`：失败处理表中新增服务端要求升级一行，明确指向硬规则 #8 (B)。

## [4.20.4] — 2026-04-30

**变更文件**：`tools/run_multi_formula.md`、`workflows/global-rules.md`、`workflows/quant-standard.md`、`workflows/run-formula-chain.md`、`recipes/tool-call-checklist.md`、`SKILL.md`

跟随服务端契约更新：`/skill/runMultiFormulaBatch` 的复用标记参数由布尔位对齐数组 `force_reusable_flags`（`boolean[]`，与 `formulas` 下标一一对应）改为变量名数组 `force_reusable_array`（`string[]`，写入需要保留/复用的公式左侧变量名）。

语义换算：
- 旧：`"force_reusable_flags": [false, false, false, true]`，`formulas = [MA5, MA20, Signal, TOP10]`
- 新：`"force_reusable_array": ["TOP10"]`（未列出的变量默认不复用；不传则全部复用）

服务端校验新规：
- 数组元素必须严格匹配 `formulas` 中某条公式的左侧变量名（前后空格自动忽略，大小写敏感）
- 不存在的变量名 → `code: -1`
- 当前 `formulas` 出现重复左值 → `code: -1`
- 多输出公式（如 `"净值, 持仓 = 回测(...)"`）任写一个变量名即可标记整条公式复用

> 三问法、跨批保活、被动拆批、`all-true = 规则退化` 等硬规则全部保留，仅把"`true`/`false` 标记"重新表述为"是否写入 `force_reusable_array`"。CHANGELOG 4.20.0 ~ 4.20.3 中保留了 `force_reusable_flags` 的历史描述以保持版本追溯一致。

---

## [4.20.3] — 2026-04-29

**变更文件**：`scripts/call.py`、`scripts/quant_api.py`、`SKILL.md`

修复多会话并行下 `output/.session.json` 被互相覆盖的问题。原实现把 SESSION 文件路径硬编码为单一固定路径，多个 chat 同时调用 `newSession` 时后者会覆盖前者，导致后续工具调用注入错误的 task_id（session 漂移）。`scan_dimensions.md` 第 114 行那条「扫描期间不要并发执行其他 API 调用」的限制就是这个 bug 的下游症状。

- `scripts/call.py`：新增 `_resolve_session_file()`，按优先级 `QBS_SESSION_FILE` 环境变量 → `QBS_SESSION_KEY` 派生 `.session.<key>.json` → 默认 `.session.json` 解析路径；KEY 经过 `re.sub(r"[^A-Za-z0-9_\-]", "_", key)[:64]` 清洗防止路径注入。
- `scripts/call.py`：`newSession` 调用前 best-effort 清理 `output/` 下超过 7 天未访问的 `.session.*.json`，避免长期累积垃圾文件。
- `scripts/quant_api.py`：同步引入 `_resolve_session_file()`，与 call.py 走同一套优先级。
- `SKILL.md` 硬规则 #1：新增「多会话隔离」子条款——多 chat / 共享开发机 / 并行 trace 场景下，必须在 chat 第一条 bash 命令 `export QBS_SESSION_KEY=$(python -c "import uuid;print(uuid.uuid4().hex[:12])")`，之后所有 `python scripts/call.py` 必须在同一 terminal 会话里执行。未设置时退化到默认 `.session.json`，向后兼容单会话场景。
- `SKILL.md` 目录树注释：`.session.json` → `.session.<key>.json`。
- `SKILL.md` / `metadata.version`：4.20.2 → 4.20.3

> 💡 **设计取舍**：保留默认 `.session.json` 而不是强制要求 KEY，是为了不破坏已有的单 chat 调用流程（包括平台 MCP 调用方）；只有在用户/测试台显式 `export QBS_SESSION_KEY` 时才启用隔离。Agent 端通过硬规则约束在多 chat 场景主动 export，达到「默认安全 + 显式并行」的平衡。

---

## [4.20.2] — 2026-04-29

**变更文件**：`SKILL.md`、`workflows/run-formula-chain.md`（新增）

修复一类真实场景失败：用户用 `/quant-buddy-skill 直接运行 ...md 文件里的全部公式，选出股票给我` 这种 prompt 时，Agent 会写 `python - <<'PY' ... subprocess.run(['python','scripts/call.py','runMultiFormulaBatch',...]) ... PY` 这种 inline heredoc + subprocess 多批循环驱动脚本，连锁触发 task_id 漂移、stdout 阻塞、`/tmp/gzq_out.txt` 在 Windows 不存在等问题。trace 见 `1777454879452.json`。

- `SKILL.md` 硬规则 #2：明文禁止以下"自写 driver 脚本"反模式（无论批次多少、依赖多复杂）：
  - `python - <<'PY' ... subprocess.run(['python','scripts/call.py',...]) ... PY`
  - `python -c "import subprocess; subprocess.run(['python','scripts/call.py',...])"`
  - `node -e "...child_process.execSync('python scripts/call.py ...')..."`
  - 任何在 inline 脚本里 `for/while` 循环驱动多批 `runMultiFormulaBatch` 的写法
- `SKILL.md` 硬规则 #2：补充多批 `runMultiFormulaBatch` 的合规模板——切批与编排必须由 LLM 自己在工具调用之间完成，参数预处理在推理中完成，中间产物用 `create_file` 落盘到 `output/tmp_batches/batch_K.json`，每批一条独立 shell：`GZQ_PARAMS="$(cat output/tmp_batches/batch_K.json)" python scripts/call.py runMultiFormulaBatch`
- `SKILL.md` 场景路由表新增条目：「直接运行用户给定的公式链文件」→ `global-rules.md` → `run-formula-chain.md`
- 新增 `workflows/run-formula-chain.md` leaf workflow：明确 6 步合规路径（读文件 → LLM 推理解析公式 → LLM 推理生成 force_reusable_flags → create_file 切批落盘 → 逐批独立 shell 调用 → readData 取最终输出），并在文档顶部列出违规反例。
- `SKILL.md` / `metadata.version`：4.20.1 → 4.20.2

> 💡 **设计取舍**：之所以坚持"每批一条独立 shell"而不让 Agent 写一次性 driver 脚本，是因为这条 hard rule 同时保障了 (a) call.py 的 session 注入只发生一层；(b) LLM 能看到每批返回再决定下一批；(c) 错误定位能落到具体批次；(d) token 用量可控。

---

## [4.20.1] — 2026-04-29

**变更文件**：全仓（`SKILL.md`、`workflows/*.md`、`tools/*.md`、`recipes/*.md`、`references/troubleshooting.md`、`scripts/executor.py`、`scripts/call.py`、`scripts/quant_api.py` 等）

将 LLM 可见的工具名 `runMultiFormula` 全量重命名为 `runMultiFormulaBatch`，与新端点路径同名，避免 LLM 受历史训练记忆影响仍调用旧名。

- `scripts/executor.py`：`TOOL_ROUTES` key 由 `"runMultiFormula"` → `"runMultiFormulaBatch"`；line 681 的 `tool_name == "runMultiFormulaBatch"` 同步
- `scripts/call.py`：line 460-461 的 formulas 字符串数组校验分支 `tool_name == "runMultiFormulaBatch"` 同步
- `scripts/quant_api.py`：line 280 `self._call("runMultiFormulaBatch", params)` 同步
- 所有 workflow / tool 文档 / recipe CLI 示例（`python scripts/call.py runMultiFormulaBatch '{...}'`）一并更名
- 注：`tools/run_multi_formula.md` 文件名按 snake_case 约定保留，未改名为 `run_multi_formula_batch.md`

> ⚠️ 4.20.0 条目里"工具名对 LLM 不变"的说法**已作废**——4.20.1 起工具名亦统一为 `runMultiFormulaBatch`。参数/返回结构仍与旧端点完全一致。

---

## [4.20.0] — 2026-04-29

**变更文件**：`scripts/executor.py`、`tools/run_multi_formula.md`、`SKILL.md`

切换公式执行后端到 `/skill/runMultiFormulaBatch`：

- `scripts/executor.py`：`TOOL_ROUTES` 中 `runMultiFormula` 的 HTTP 路径由 `/skill/runMultiFormula` → `/skill/runMultiFormulaBatch`（工具名对 LLM 不变；参数/返回结构与旧端点完全一致）
- `tools/run_multi_formula.md`：
  - 端点行同步 `/skill/runMultiFormulaBatch`
  - 顶部新增"后端切换说明"段：解释新端点底层用 `task.process.batch_evaluate`，公式间共享 Worker 内存，整批超时 10 分钟；服务端对单次公式数有 20 条硬上限，超出即 `code=-1` 不扣费
  - 单次公式数限制表更新为"所有 tier 后端原始上限均为 20"，硬规则文案同步说明这是服务端强制
> ⚠️ 注：服务端硬上限后于本版本在 4.20.6 调整为 10，参见 `[4.20.6]`。- `SKILL.md`：版本升级 4.19.0 → 4.20.0

> 💡 **效果预期**：对依赖链密集的批次（如评分链、回测链），由于公式间在同一 Worker 内存中传递，相比旧端点的 N 次独立 fire-and-forget 应有更稳定的耗时和更低的跨任务超时风险（参考 r2 测试中 21-83 一次提交超时、同批次重跑 8s→43s 等问题）。

---

## [4.19.0] — 2026-04-29

**变更文件**：`tools/run_multi_formula.md`、`workflows/global-rules.md`、`workflows/quant-standard.md`、`SKILL.md`

依据 `datasets/test/force_reusable_flags-参数标注测试/{场景1,场景2}/r2/eval_report.md` 的诊断改进：

- **统一 20 条保守上限**（与服务端确认）：所有 tier（free/plus/pro/ultra）单次 `runMultiFormula` 一律按 20 条切批，不再按 tier 动态调整
  - `tools/run_multi_formula.md`：tier 上限表新增"实际必须遵守"列，全部 20，并加硬规则警告
  - `workflows/global-rules.md`：tier 感知段同步说明
- **强化 `force_reusable_flags` 跨调用保活语义**（`global-rules.md §13`）：
  - 把"一问"改为"三问"：是否被 `readData` / 是否被后续 batch / 是否被用户后续追问引用
  - 明确"末批最终评分变量（如 `*_Score`）即使语义像中间量也必须 `true`"——P0 防错
  - 新增"缓存兜底 ≠ flag 标对"提示，避免误判
  - 重申禁止为"保险"一律 all-true
- **新增"未来未知场景"修正语义**（`quant-standard.md`）：首批可保守标 `false`；后续轮次回引到首批早期变量时**必须先调修正接口**再继续；接口缺失时不得默默兜底
- `SKILL.md`：版本升级 4.18.0 → 4.19.0

---

## [4.18.0] — 2026-04-29

**变更文件**：`scripts/call.py`、`workflows/global-rules.md`、`workflows/quant-standard.md`、`SKILL.md`

- `scripts/call.py`：`_run_executor()` 的子进程超时阈值从 300s 调整到 900s；新增 `subprocess.TimeoutExpired` 捕获，超时时返回稳定错误码与明确提示，避免异常上抛导致调用链中断
- `workflows/global-rules.md`：补充 `runMultiFormula` 多批次场景规则，明确跨批引用变量必须保活（`true`），并将 all-true 标记为规则退化信号
- `workflows/quant-standard.md`：补充 `force_reusable_flags` 的单批/多批判定对照与分批切点原则，统一为通用依赖分析表述，移除特定案例命名
- `SKILL.md`：版本号升级至 `4.18.0`

---

## [4.17.0] — 2026-04-29

**变更文件**：`SKILL.md`、`scripts/call.py`、`scripts/quant_api.py`

- `SKILL.md`：硬规则从 7 条扩为 8 条；新增第 8 条"版本不匹配自愈"——工具返回 `SKILL_VERSION_MISMATCH` 时，LLM 须立即停止、newSession、强制重读 SKILL.md + workflow + 相关 tools/*.md、重新执行，禁止询问用户；版本号升至 4.17.0
- `scripts/call.py`：新增模块级 `_read_skill_version()`；`_write_session()` 写入 `skill_version_at_creation`；非 newSession 工具调用前添加版本守卫（不匹配则打印 `SKILL_VERSION_MISMATCH` 并退出）；`newSession` 响应新增 `skill_version`、`version_changed_from_last_session`、`previous_skill_version` 字段
- `scripts/quant_api.py`：同步上述改动；新增模块级 `_read_skill_version()`；`_write_session()` 写入 `skill_version_at_creation`；`_call()` 加版本守卫（版本不匹配时抛 `RuntimeError`）；`newSession` 分支响应扩展三个新字段

---

## [4.16.0] — 2026-04-29

**变更文件**：`SKILL.md`、`scripts/call.py`、`scripts/quant_api.py`

- `SKILL.md`：新增"版本自检"硬规则——收到 `SKILL_VERSION_MISMATCH` 错误时，自动 newSession + 强制重读 SKILL.md 及当前 workflow 后重试
- `scripts/call.py`：`newSession` 分支写入 `skill_version_at_creation` 字段到 `.session.json`；非 newSession 工具调用前置版本守卫，版本不一致时返回 `SKILL_VERSION_MISMATCH`
- `scripts/quant_api.py`：同等版本守卫逻辑；`newSession` 响应扩展 `version_changed_from_last_session` 与 `previous_skill_version` 字段

---

## [4.15.1] — 2026-04-（内部补丁，无 iter 记录）

---

## [4.14.0] — 2026-04-22 _(iter-014)_

**变更文件**：`SKILL.md`、`workflows/fast-snapshot.md`、`workflows/fast-window.md`、`workflows/global-rules-lite.md`、`recipes/tool-call-checklist.md`、`workflows/quick-report-period.md`

- `SKILL.md`：新增盘中/实时 TopN 与阈值筛选路由条目；第 5 条硬规则"最终答案首句必须是数据结论"
- `workflows/fast-snapshot.md` / `fast-window.md`：结果合同写死停止条件与输出模板
- `workflows/global-rules-lite.md`：去掉强制 RU/quota 外露，与去过程化方向统一
- `recipes/tool-call-checklist.md`：新增 `runMultiFormula` 调用前财务查询严禁 `use_minute_data: true` 检查项
- `workflows/quick-report-period.md`：财务查询严禁 `use_minute_data: true` 声明

---

## [4.10.0] — 2026-04-15 _(iter-013)_

**变更文件**：`workflows/event-study.md`、`workflows/quant-standard.md`、`workflows/render-kline.md`、`workflows/industry-aggregation.md`、`workflows/global-rules.md`

- `workflows/event-study.md`：阈值筛选必须在公式层生成布尔掩码（禁止取回完整序列后人工扫描）；新增反例说明（`last_column_full` 序列截断导致遗漏事件）
- `workflows/quant-standard.md`：变量名循环依赖禁止规则 + 正反例说明（`=` 左侧不得与右侧引用的数据集名相同）
- `workflows/render-kline.md`：`show_volume` 必须显式传参
- 回滚了 `quant-standard.md` / `read_data.md` / `cases_index.yaml` 中引发一致性下降的改动，仅保留已验证有效的 29 行规则

---

## [4.9.1] — 2026-04-14 _(iter-012)_

**变更文件**：`SKILL.md`、`workflows/event-study.md`、`workflows/global-rules.md`

- `SKILL.md`：第 5 条硬规则（最终答案首句数据结论）早期版本
- `workflows/event-study.md`：accepted candidate 最低证据字段要求（`label_evidence_quote` 等不得为空）；锚点一致性校验规则；写后必读（`write_skill_file` 后必须 `read_skill_file` 回读校验）
- `workflows/global-rules.md`：`evidence-only` 规则；去过程化文本级硬禁令（"已成功获取""让我来"等过程话术一律禁止出现在最终答案中）

---

## [4.8.1] — 2026-04-13 _(iter-011)_

**变更文件**：`SKILL.md`、`workflows/event-study.md`

- `SKILL.md`：新增"盘中/实时全市场 TopN 排名"路由条目，强制进入 `quant-standard.md` 专用微流程
- `workflows/event-study.md`：事件日期获取优先级硬规则（用户已给出明确时间锚点时，禁止先 webSearch）；`event_candidates.json` 新增 `subject_evidence_quote` / `policy_evidence_quote` / `evidence_consistency_check` 字段；新增 Step 1.8 强制生成 `event_selection.json`；`buildEventStudy.dates` 只能来自 `event_selection.accepted_dates`

---

## [4.7.1] — 2026-04-10 _(iter-010)_

**变更文件**：`SKILL.md`、`workflows/event-study.md`、`workflows/quick-snapshot.md`、`workflows/quick-window.md`、`workflows/quick-report-period.md`、`workflows/period-return-compare.md`、`workflows/render-kline.md`、`workflows/event-study.md`、`workflows/quant-standard.md`、`workflows/regime-segmentation.md`

- `SKILL.md`：新增 `period-return-compare.md` 路由条目；leaf workflow 最终回答合同优先级说明
- `workflows/event-study.md`：事件锚点优先级硬规则（公告日首选）；`event_candidates.json` 所需字段全部列出（含 `anchor_basis`、`label_confidence` 等 20+ 字段）；完成候选表后必须持久化为 `event_candidates.json`
- 10 个文件全文本规则强化（evidence-only 场景门禁、量化排名结果表证据门禁、资产歧义确认最小化模板等）

---

## [4.6.0] — 2026-04-09 _(iter-009)_

**变更文件**：`SKILL.md`、`workflows/event-study.md`、`workflows/regime-segmentation.md`、`workflows/period-return-compare.md`（新增）、`scripts/executor.py`

- `SKILL.md`：新增 `period-return-compare.md`、`regime-segmentation.md` 路由条目；路由判断口诀更新；leaf 不再声明"自包含"，改为"必读 global-rules.md 为全局合同基底"
- `workflows/event-study.md`：阈值触发模式执行步骤（可量化阈值 vs 不可量化阈值分支）
- `workflows/period-return-compare.md`：新建，专门处理固定区间累计涨跌幅对比
- `scripts/executor.py`：公式中双重转义引号防御性修复（`\"` → `"` 防 HTTP 500）

---

## [4.5.0] — 2026-04-08 _(iter-008)_

**变更文件**：`SKILL.md`、`workflows/event-study.md`、`workflows/global-rules.md`

- `SKILL.md`：路由硬排除表（固定区间/行业聚合/阈值触发强制改道）；文档层级说明（SKILL.md > global-rules.md > leaf workflow）；`quick-lookup.md` 定位重新声明（仅作路由入口和规则参考，leaf 执行时无需回读）
- `workflows/event-study.md`：完整 Checkpoint 协议（E0–E5）；Abstract Target 定义
- `workflows/global-rules.md`：leaf 必须先读 global-rules.md 的强制要求

---

## [4.4.0] — 2026-04-07 _(iter-007)_

**变更文件**：`SKILL.md`、`workflows/global-rules.md`

- `SKILL.md`：硬规则重写——原生工具优先（禁止用 `run_skill_script`/shell 命令/`GZQ_PARAMS=...` 包装原生工具）；事件研究前置证据门禁（三选一条件，均不满足则停止计算）；配置/认证错误立即停止规则
- `workflows/global-rules.md`：原生工具优先规则独立章节；`scripts/call.py` 允许用途限定为 3 类（newSession / workflow 指定脚本步骤 / 无原生等价能力时兜底）

---

## [4.2.0] — 2026-04-01 _(iter-006)_

**变更文件**：`SKILL.md`（及多个 workflow 文件，详见 `skill-changelog/iter-006-post-diff.md`）

- `SKILL.md`：全局最终交付硬规则（leaf 满足停止条件后，必须当轮立即输出最终答案，禁止继续读文档/追加分析）
- K线路由入口独立为 `workflows/render-kline.md`，路由表更新

---

## [4.1.0] — 2026-03-31 _(iter-005)_

**变更文件**：`SKILL.md`、`workflows/quick-snapshot.md`（及其他 workflow，详见 `skill-changelog/iter-005-post-diff.md`）

- `SKILL.md`：新增 `render-kline.md` 路由条目；证据分级中 `description` 最后值受控文本抽取的例外条款精确化
- `workflows/quick-snapshot.md`：受控文本抽取条件（仅 quick-snapshot 场景且满足 4 个前置条件时允许）

---

## [4.0.0] — 2026-03-30 _(iter-004)_

**变更文件**：`SKILL.md`

- 路由表重构：K线入口改为 `render-kline.md`；新增第 3 条路由（用户明确要画图时直接加载 `render-kline.md`）
- 版本号升至 4.x（major 重构）

---

## [3.5.0] — 2026-03-27 _(iter-003)_

**变更文件**：`SKILL.md`

- leaf workflow 自包含声明（读完 leaf workflow 即可直接执行，不需要回到 `quick-lookup.md`）
- 全局证据分级章节新增（A 级证据 / B 级证据 / 受控文本抽取例外规则）

---

## [3.3.0] — 2026-03-27 _(iter-002)_

**变更文件**：`SKILL.md`、`workflows/quick-lookup.md`（及 `quick-snapshot.md`、`quick-window.md`、`quick-report-period.md`）

- `SKILL.md` description 重写——面向用户可读（"查询A股收盘价…"），去掉内部实现描述
- 路由从单一 `quick-lookup.md` 拆分为三个 leaf workflow（snapshot / window / report-period）
- 禁止以"无法联网"或"无法获取实时数据"拒绝查数请求

---

## [3.2.0] — 2026-03-27 _(iter-001 post)_

**变更文件**：`SKILL.md`

- 路由描述从"优先走 quick-lookup.md"改为"按时间锚点分流到三个 leaf workflow"
- 目录树新增 `quick-snapshot.md` 条目

---

## [3.1.0] — 2026-03-26 _(iter-001)_

**变更文件**：`SKILL.md`、`workflows/quick-lookup.md`

- `SKILL.md`：新增高优先级路由规则区块（简单查数任务必须走 `quick-lookup.md`，禁止先调 `scanDimensions`/`renderKLine`）
- `SKILL.md` description：首行增加"简单查数任务优先走 quick-lookup.md"
- `workflows/quick-lookup.md`：扩展为快查强制路由 + 基础规则模板（169 行 → 499 行）

---

## [3.0.0] — 2026-03-26（初始版本）

- 首次发布，基础路由框架，支持选股 / 回测 / 因子 / 图表 / 小红书图文生成
