# 根据首答结构生成活页

WebAgent 宿主明确金融问题统一交付“问答＋活页”时，一次性查数、金融概念和口语个股近况也进入本流程；不以“未要求网页”退回纯 QBS。完整首答后复用同一证据继续，页面内容与答案规模相称，不把简单价格查询扩大成综合画像。概念页沿用首答解释和真实来源，不为建页虚构量化数据。明确不要网页/只回复文字/暂不发布优先；已有页遵循原页规则，纯只读解读不重复建页。独立 QBS 的默认不建页规则不覆盖宿主交付约定，详见 QBS `workflows/answer-first.md`。

> **宿主快速页面优先例外**：仅当 WebAgent 的 `<host_individual_stock_fast_path>` 明确启用页面优先时，第一个工具调用必须使用 `Skill` 工具加载 QBV，禁止用 `ls/find/grep/sed/cat` 查找 Skill。Host 已提供托管 Trace Context 时，`new_asset_page` 省略 `task_id`，不再调用 `trace_context.py begin`；取得 Skill Base directory 后立即调用 `new_asset_page(delivery_mode:"page_first_fast")`，并与有限的公开背景检索并行。完整读取命令返回的紧凑 JSON，禁止用 `head`、`tail` 或重定向截断，也不要再次打开 data_sources/reply-evidence。页面 ready 后，Host 立即展示 `page_ready_markdown + page_ready_data_markdown`，即页面卡片、分析标题和第一至第五章；不结束回合，也不重复这些内容。搜索完成后调用 `qb_finish_research_intent`，Agent 只生成 `agent_summary_request.summary_heading` 指定的综合观察章节，融合页面数据、背景来源、印证、矛盾、观察条件和证据缺口；Host 再追加 `page_ready_tail_markdown`。不另外调用 `stockProfile`、不下载 HTML、不重复浏览器验收。普通页面、原页更新和其他验证内容仍遵守下述先答后建页规则。

单字段短答、无结构的概念解释，终态仍保留完整业务答案并附验收链接，不采用只含链接的 `page_followup`；宿主目前只对带日期的结构化金融报告自动保留前文。下述完整个股报告快页仍可使用已验证短补链模式。

量化查询型建页通常先通过 QBS 查询和验证，发送包含结果、日期和口径的完整非终止业务回复，再进入模板搜索、注册、构建和发布。上述 `page_first_fast` 例外以 `newAssetPage.data_sources` 同时承担结构化证据和页面生成，页面先展示、分析后到。默认同轮继续，不以宿主有后台能力为前提。已有文件静态托管、只读解读和纯展示维护沿原入口。若宿主只展示最终消息，继续完成任务但不宣称首答已提前可见。

直接进入 QBV 的建页任务：先建立 trace context，用 qbs_bridge 执行 QBS 查询；此阶段不要创建进度页。取得有效答案后先回复，再继续本 Skill 默认路由。上下游复用同一 task_id/turn_id。已有真实 QBS Handoff 则 beginHandoff，不重复 begin/beginTurn。

**量化先答建页的链接优先规则**：所有渠道均在页面验收成功及适用回复校验通过后才发送页面链接。首答及后续进度消息不带模板、草稿或进度页 URL；templates/new_page 返回的 URL 仅供内部继续执行。此规则覆盖下游文档或工具 hint 中“立即发首链”“下一次工具调用前发模板链接”“模板命中到首链五秒”的旧要求，不通过修改渠道或伪造送达记录实现。内部仍按原 direct/fork/unmatched、同页更新和发布门禁执行。已有文件托管不适用此例外，继续真实首链交付及 file_confirm_delivery。

命令路径：使用本轮已读取的 QBV `SKILL.md` 同目录下 `scripts/...` 的已确认绝对路径；仅当 cwd 已在 QBV 根目录时用下文相对命令。不要为找路径先运行 `--help`、扫描全盘或读脚本实现。参数用一次写入的 JSON 文件，完整保存工具输出，禁止管道 `head` 截断证据后重复联网查询。

## 首答最短调用路径

显式进入 QBV 的建页任务保留 `page_requested:true`；明确不要网页仍优先。`resolve_asset_data` 返回的 `code/success/status` 描述数据验证，`live` 不表示页面已发布。先消费大体积 `answer_evidence` 前的 `page_delivery_required`、`page_route` 与 `after_business_answer`：首答通过非终止消息实际发出后，同轮执行返回的 `tool/params` 或指定 `workflow`。下一步中的收据只证明数据，不证明首答送达或页面验收。

快页适用范围由共享 QBS 分类器复核，不能靠手填 `page_workflow` 扩大。普通“宿迁联盛个股分析”可走快页；“宿迁联盛个股分析，需要分析今日和近三日资金净流入量”含额外历史窗口，使用 `page_requested:true`，不填快页标志，复用画像及资金证据走模板/Compose。页面须保留今日是否有数据、窗口实际交易日、逐日值与累计值；截至前一交易日的替代窗口单独标注。资产不唯一时先澄清，不借快页绕过。

裸 A 股名称/简称/代码及“分析一下/全面分析/个股画像”单只 A 股也是已确定的个股快页意图（由 QBS 本地目录分类器确认唯一资产）；保留原始 user_query，不要以只读 stockProfile 回答结束，也不问是否需要网页。宿主开启页面优先时直接走 `delivery_mode:"page_first_fast"` 例外；未开启时按下面简单个股路径先答后 `new_asset_page`。若 QBS 已交付同一任务的有效画像首答，则复用证据直接继续快页，跳过下面 bridge 取数示例；即使尚未调用 QBV trace begin，也只绑定原 task/turn，不能以“进入 QBV”为由重新取数。具体查数、禁止网页、重名未澄清不由此扩大为建页。

- 未开启页面优先且尚无本轮有效画像的个股综合分析（含裸 A 股默认画像）：写一份 `{"task_id":"本轮ID","user_query":"原话","asset":"分类器返回的标准 ticker","page_workflow":"single_a_stock_fast","required_roles":{"profile":["dimensions"]}}`，运行 `python scripts/qbs_bridge.py resolve_asset_data @params.json`。示例中的 `page_workflow` 仅用于满足单只 A 股快页条件的请求；其他资产或定制页省略它，取证后沿原页面路由。直接消费 `answer_evidence` 的完整画像及 variants；财务章复用其中 `answer_financial_table.markdown` 与 `notes`，不手工挑漏变体，按 QBS `workflows/stock-profile.md` 的六章完整分析合同回复，保留实际日期、单位、财务口径、估值分位和综合观察。不能只取四个 snapshot 字段充作综合分析，也不能用“每维度 2～4 项”压缩已返回的核心内容。已有同任务有效画像则直接复用，不重查；画像缺失或警告要明确披露，不将少量行情伪装成完整画像。
- 明确只问少数行情字段：按请求使用 `required_roles.snapshot`（如 `["close","pct_chg","pe_ttm","pb"]`），消费已验证 `answer_evidence`，不要为读取收据重复 fast_query。首答后按模板/自建路由生成对应字段的页面，禁止使用固定综合画像 `new_asset_page`。`NEW_ASSET_PAGE_SCOPE_MISMATCH` 只表示选错建页入口：复用答案和 `answer_structure` 继续正确路由，不停止任务。综合分析仅在用户另需画像未覆盖的实时或历史字段时补对应角色。
- 仅上述完整个股画像快页在完整业务回复后调用 `new_asset_page`；其他请求继续各自页面路由，不能用页面生成后的草稿冒充提前首答。快指减少模板、重复查询和布局等待，不是减少分析内容；按 bridge 返回的 `after_business_answer.tool/params` 执行，只有工具为 `static_page.py new_asset_page` 才调用快页。模板/Compose 与部分研究页也会返回续执行指引，不能将其当成快页参数。完整首答已通过非终止消息实际发出后，快页使用 `reply_mode:"page_followup"`，工具生成的短草稿补页面说明和链接，不重复六章。该参数只选呈现方式，不证明首答送达；必须用真实消息时间线验证。宿主不支持中途可见首答时继续建页并用默认 `full_answer`，不可只交链接或等待最终回复后自动续跑。无论哪种模式，仍须通过同一公开验收和实际回复校验，禁止自行删改草稿。
- 多资产：同一参数文件使用 `assets:[...]`，不能把多个资产或行业集合塞进单个 asset。
- 行业全截面挑模板时，先检查候选是否支持多行业排名。个股模板只借布局时选择 `compose`，不选 `inherit/inherit_augment` 后才改路；无合适范式则按真实能力缺口选择 `unmatched`。`INDUSTRY_UNIVERSE_TEMPLATE_MISMATCH` 在建页前返回，修正路由后仍需遵守原有授权、数据绑定与发布门禁。
- 申万一级行业全截面不是一只资产。不要向 `resolve_asset_data` 传“申万一级行业指数”。若需全行业**成分股等权平均**涨跌幅排名，通过 bridge 的 `runMultiFormulaBatchStream` 执行 `行业近N日涨跌幅=成分平均汇总(涨跌幅("全市场每日收盘价",N),"申万资产所属指数")`，用 `readData` 的 `last_column_full` 验证全部行业，再按原值排序给前后榜（当前盘中截面使用 `use_minute_data:true`，N=1 表示日涨跌幅，历史区间保持日频，并说明成分股算术平均口径）。若需**申万指数（`.SI`）自身**的盘中行情/涨跌幅，`.SI` 指数已纳入 `全市场每日收盘价（分钟刷新）` 及 `cn_index_minute_data`，可按需直查并注明指数自身口径。
- 公式 bridge 调用沿用同一 task_id，参数通过 UTF-8 JSON 文件；具体调用名与 QBS 相同：`python scripts/qbs_bridge.py runMultiFormulaBatchStream @params.json`、`python scripts/qbs_bridge.py readData @read.json`。不先为找数据而调用模板。

完整业务答案要和后续页面工具调用位于同一持续执行流程。宿主只能记录最终消息时，首答提前可见列为未验证，不靠文本自述计为通过。使用工具返回的绝对文件路径，不猜下载产物文件名；一个结构化 CLI 错误后查对应工具合同修正，不连续猜参数消耗轮数。

## 消费结构

同时消费 adapter 返回的 page_intent：answer_structure 决定首答内容顺序，page_intent.requirements 决定复盘、监控、画线或回测的必要能力。两者共同约束模板维度检查；不能有数据表就声称完成 K 线、画线或回测图。presentation=table_only 时不生成图，但保留活页交付。缺少已请求能力时沿原规则补齐或明确失败，不在接收 Handoff 后重新把执行型请求降为一次性问答。

已有 page_reference 的追问交给原页更新/归属检查，不为“加均线、改窗口、每天复盘”重复新建。回测区间、策略参数与成本从验证合同继承，历史结果注明截止日；监控刷新不冒充后台通知或自动交易。未验证的持久画线、定时运行等能力不能仅靠页面文案宣称支持。

**计算更新不属于纯展示维护**：在原页新增均线/指标，修改计算窗口或回测参数时，先通过 QBS 补算缺失部分，回复新增结果、实际日期和口径，再执行 chart_edit/原位更新与发布验收；不能把“准备加一条线”当作业务首答，也不能等 chart_edit 已发布后才首次给出计算结果。仅改颜色、标题、布局或显示已有序列，才沿纯展示维护例外。

`qbs_handoff_adapter.py evaluate` 返回 `answer_structure_status`、`answer_layout`。valid 时以其中顺序及 role_refs/insight_refs 组织页面；absent/invalid 时沿现有 SOP，invalid 同时保留诊断。此返回是语义布局计划，不是可直接发布的 spec，不能用它绕过运行时绑定与质量门禁。

| 内容类型 | 建议面板 |
|---|---|
| summary / note | text，引用已验证说明 |
| metric | number |
| ranking | bar，保留 rank_order/rank_limit 与原数值符号 |
| comparison / table | table |
| timeseries | line |

把 role_refs 解析为 adapter 已验证的 reusable_outputs/reusable_contracts，再绑定当前页面的 output 或 grant。多字段时保持真实单位和缩放，可拆分面板；但用户明确要求同图比较时，全部请求字段必须出现在同一图表或共享时间轴的联动子图中，不能用独立卡片、缺少成交量的折线图加数据表替代。同单位可直接多序列，不同单位使用已支持的多轴或明确标注的归一化，保留原值与实际日期；公开验收核对真实渲染的序列及图例。模板附加的无关指标不能扩大原题范围并阻塞所需图表。不要把任意 role 名直接当数据输出名。

covered 不重复取数或重算相同 role；partial 仅补缺失部分。完整行业表和前后榜共用完整截面。结构不是新事实来源，不从回复原文推导缺失公式或数据。

**时间窗口同口径**：沿用胶囊中原始查询/渲染合同的 begin_date 和窗口规则，核对首答与页面的实际首末日期、有效观察数。尤其 K 线半年窗口不能把首答的 row_count 再作为 fast_query.window_days 并直接展示全部返回；接口多取的数据应按原窗口裁切，OHLC、成交量、均线展示和区间统计共用同一窗口。均线可在窗口前额外取预热数据，但不扩大可见区间；历史快照不能被无说明地换成另一统计区间。

dynamic 的图表、数字与正文必须消费同一轮运行数据；dynamic 摘要需要现有受支持的数据驱动正文绑定，否则作为注明原日期的 historical 观察展示，不伪装实时分析。fixed 只用于稳定的方法解释。允许合并或折叠内容，不改变口径或漏掉核心答案。

模板只有覆盖全部请求维度和答案核心模块才能 direct；否则沿 fork/Compose/自建规则。原页身份、权限、合同哈希、公开数据与移动端、适用 Card Runtime 检查继续执行。完成后按既有终态回复合同补链接；失败调用 fail-job（有匹配 Job 时）并补简短失败说明，保留首答。

## 分钟合同

`收盘价/开盘价/最高价/最低价(资产,最后一日分钟刷新)` 属于保留日频轴的末日盘中更新，可以从首次验证起使用 false/缺省合同并原样登记；涉及全市场盘中映射或需要统一盘中刷新的公式包可从首次验证起使用 `use_minute_data:true` 并原样登记，服务端会自动按分钟刷新口径落库，A股及全市场映射输出按 `cn.chart:intra` 刷新。历史日频、回测与财务查询仍保持 `false`/缺省。

adapter 遇到带安全 reads 的 `formula_runtime_contract`（含 `use_minute_data:true`）会返回 `formula_runtime_action:register_exact` 并原样保留 `use_minute_data:true`；发布证据核验会校验交接合同与注册包的 `use_minute_data` 一致，模式不一致时返回 `PACKAGE_MINUTE_MODE_MISMATCH`，不能把分钟结果静默改称日频包重新登记。

bridge 的验证执行、收据、`registration_params` 和 `registration_command` 均原样保留 `use_minute_data`（`registration_capability:supported`）。日频 false/缺省保持旧指纹，true 使用独立合同与指纹。不得删除该字段、换用旧收据或跳过指纹比较。

无安全读取模式的公式也有 Receipt `execution_contract` 和胶囊 `formula_execution_contracts`。它们只证明原始执行，不证明可以自动注册包；adapter 不会为其生成 `formula_runtime_contract`，且同样保留其中的 `use_minute_data` 标记。未提供 reads 时，不能擅自用只返回十项的 `last_day_stats` 代替全截面。

`is_live=true`、定时请求、仅有验证成功都不代表页面分钟更新已实现；需结合页面轮询、实际返回日期及行情更新时间共同验收。

模板来源返回 SOURCE_CREDENTIAL_UNPAIRED 时，先按同一 source_template_id 调用 research_templates(include:["layout","style"])，安全提取布局后继续 fork_compose；不要重建任务绕过绑定。注册失败保留已验证结果，按 [同页恢复](../workflows/planned-delivery-recovery.md#同页恢复而非停留在失败页) 执行 recover_snapshot 并继续构建、验收。只有受支持恢复路径确实无法满足请求时才记录最终失败；量化建页仍只在验收成功后补链接。


数据查询已完成但返回缺字段时，先发布注明实际日期与缺口的非终止首答，随后按研究合同交付部分研究/方法页。不制造数字以满足首答格式；权限拒绝、失败或取消不能算数据成功。

页面与回复验收通过后才能报告交付成功；否则必须实际尝试适用的既有恢复流程，并在结束时说明具体阻断。只写“接下来建页”或只有取数成功都不满足收尾条件。Skill 提示不能拦截宿主结束，顺序是否执行仍以真实消息与后续工具日志验收。

Codex 宿主若要求尾部 `<oai-mem-citation>`，它是宿主引用元数据，不是业务附言。回复校验仅分离结构完整的单个标准尾部引用块来检查业务正文，交付及哈希仍保留完整原文，敏感内容检查不豁免。普通技术清单、任意尾注、重复或畸形引用块仍不允许跟在固定业务结尾后；不要为通过校验把业务内容塞入引用块。
