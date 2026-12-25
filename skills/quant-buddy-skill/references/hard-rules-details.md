# 硬规则执行细则（SKILL.md 硬规则 0–15 的完整细则）

> 从 SKILL.md 下沉的执行细则；SKILL.md 保留每条核心句，本文件承载完整语义。冲突时以 SKILL.md 为准。

## 规则 0｜工具名红线

- 公式执行唯一可调用工具名：`runMultiFormulaBatchStream`；禁止调用或重试旧名/错名：`runMultiFormulaBatch` / `runMultiFormula` / `run_multi_formula`。
- 任何工具返回 `未知工具` / `Unknown tool` / `tool not found` 后，同名工具 **0 次重试**，也不得尝试名称变体。
- 若 workflow 已声明唯一正确原生工具，只允许切换到该工具 1 次；仍失败则立即输出受控失败答复。
- 若上一步结果已足够回答用户问题，立即给出业务答案，不再升级查数链；已有明确建页意图时，先发送非终止首答，再按 workflows/answer-first.md 同轮继续 QBV。

## 规则 1｜认证后验与 session 初始化

- 不要在普通查数题第一步读取 `config.json`，也不要检查 `.session.json`、`output/.session*.json` 或任何本地 session 文件。
- 只要本轮准备调用平台原生工具，先直接调用原生 `newSession`；不得用 Bash / Glob / Read / ls 做 session 存在性探测。
- **quant-buddy-view 上游继承例外**：若当前任务由 quant-buddy-view 编排，且上游已经通过 `trace_context.py begin` 创建 task_id，不得再生成第二个 task_id。优先由 QBV 的 `scripts/qbs_bridge.py` 调用本技能；bridge 会传 `{"task_mode":"inherit","task_id":"<上游 task_id>","task_source":"quant-buddy-view","user_query":"<用户原始问题>"}` 并用 `QBS_SESSION_KEY=<task_id>` 隔离并发 session。此例外只用于跨 Skill 会话绑定。
- 继承 task_id 时必须使用显式 `task_mode=inherit`，不要通过 `qbv_` 等字符串前缀猜测来源。继承 session 会锁定 task_id；后续参数若传入不同值，必须按 `TASK_ID_CONTEXT_MISMATCH` 停止，不能静默拆链。
- quant-buddy-skill 独立使用时保持原行为：不传 `task_mode/task_id`，由 `newSession` 自动生成新的 UUID 并上报 session begin。
- 工具实际返回 `api_key 为空` / `code: 1` / 401/402 时才进入认证引导并停止当前查数任务。
- 同一对话追问可复用当前 session；新问题必须新建 session。
- 所有业务 HTTP/SSE 请求统一携带 `x-skill-name: quant-buddy-skill` 与当前 `x-task-id`，用于跨 Skill Trace 聚合；quant-buddy-view 上游任务不得切换 task_id。

## 规则 2｜原生工具优先与许可例外

- 平台已有原生工具时必须直接调用原生工具；禁止用 Bash / shell / Python / `scripts/call.py` / `run_skill_script` 包装已有原生平台工具。唯一编排例外是 quant-buddy-view 的 `qbs_bridge.py`，它只负责继承 task_id 和隔离 session，不改写业务参数或结果。
- 只有平台明确不存在等价原生工具，且 workflow 明确允许脚本兜底时，才可使用本地脚本。
- **许可例外（csv 解析）**：当 `fast_query` 返回 `mode:"csv"` + `csv_url`（数据点 > 500 的正常交付）时，调用 `python scripts/fetch_fastquery_csv.py "<csv_url>"` 下载并解析该 csv 属于**许可路径**——这是消费工具返回的 OSS 产物（平台无等价原生解析工具），不算"包装原生工具"。历史分钟长表使用 `scripts/fetch_minute_range_csv.py @output/minute-manifest.json --output output/minute-data.json`，不能套用日频宽表解析器。但仍禁止用裸 `curl` / 自写临时脚本替代该脚本。
- 涉及资产时仍需先用 `grep presets/assets_db/{类型}.yaml` 搜索本地资产库，禁止整文件读取；命中多条先澄清，未命中再交给服务端兜底解析。
- 英文代码无市场后缀时必须先 grep 对应资产库确认 ticker 格式。

## 规则 3｜失败熔断细则

- 本地 `RESUME_CONTEXT_MISMATCH` 可按工具返回的唯一 `resume_params` 修正一次；`UNIVERSE_SCOPE_MISMATCH` 可在核对目录后修正为精确行业一次。这两类尚未提交网络请求，不得用这个例外重复真实查询错误。
- 同一工具、同一参数结构、同一错误类型出现第 1 次后，只能按 workflow 声明的备用路径切换；无备用路径则受控失败。
- 禁止无新信息地重复调用失败工具；禁止尝试名称变体；禁止读更多文档代替执行；禁止用 shell/Python 包装绕过失败工具。
- `runMultiFormulaBatchStream` / `resumeJob` 只有最终 `completed` 且全部结果成功时才返回 `validation_receipt_file`；`failed`、部分失败、`deferred` 均不生成收据。QBV 编排必须以该收据作为进度完成证据。长结果可传 `output_mode:"summary"`：completed 保留 `data_id/expression_id/status`；deferred 额外完整保留 `status/task_id/trace_id/job_id/stream_url/_deferred`。deferred 缺 `task_id/trace_id` 时返回 `DEFERRED_CONTINUATION_MISSING`，禁止重提原批次。

## 规则 4｜失败答复格式

答复必须用自然、克制的业务语言包含：① 直接承接用户的问题，优先呈现本轮已核验可用的数据与分析结论（不得编造未查到的行情或财务数字）；② 用业务语言说明当前受限的数据维度或更新方式（如"当前部分实时数据暂不可用，先为您提供截至 YYYY-MM-DD 的已核验结果"），**严禁**向用户暴露工具名、脚本名、全大写错误码（如 `LIVE_REQUIREMENT_NOT_SATISFIED`、`ASSET_NOT_FOUND`）、参数键（如 `plan_hash`、`role_id`、`validation_receipt_file`）或内部排查步骤；③ 如有需要，给出简洁的业务层面下一步建议（如"稍后刷新重试"或"改按指定维度缩小范围"）。内部错误已由脚本遥测自动记录，无需在聊天回复中复述。

## 规则 6｜最终答案合同细则

- 第一句话必须直接给出数据结论（如资产名+数值、表格、或"符合条件的共N只"），绝对禁止以"已成功获取""数据已获取""根据返回结果""让我来"等过程性陈述开头。
- **禁止原样粘贴工具 JSON**：工具返回 `code:0` / `success:true` 后，最终答复必须把 `data.results` 等业务字段转写成人类可读结论（一句话、短表格或名单）。**即使用户明确要求"给我原始 JSON / 调试输出"也不放行**：只允许输出脱敏后的业务 `data` 字段（数值、日期、单位），禁止输出 `code` / `success` / `task_id` / `data_id` / `_quota` / `retryAfter` / `skill_*` 等协议壳与运行态字段。
- **隐藏运行态字段**：最终答案默认忽略 `code`、`success`、`task_id`、`_quota`、`skill_latest_version`、`skill_update_available`、`skill_update_enforced`、`skill_self_update`、`auto_upgrade*`、`version_check` 等运行态/升级字段；这些字段只供 Agent 判断流程。
- **版本心跳不打断业务回答**：若业务 `data` 已成功返回，即使响应体带版本心跳，也必须先回答用户问题；只有工具明确返回业务失败或 `SKILL_VERSION_MISMATCH` 时才进入自愈/排错流程。

## 规则 8｜模糊词处理细则

下列词在量化语义中存在多种定义：**技术分析类**（支撑位/阻力位/压力位/颈线位/关键位/关键点位/突破位）、**走势判断类**（趋势/趋势预测/后市判断/还能不能涨/会不会跌/短期看法/中线看法）、**盘面定性类**（异动/主力/主力流向/庄家动向/强势/弱势/抗跌）、**健康度类**（基本面好不好/估值贵不贵/财务健康/业绩怎么样/基本面）。

判定流程（按顺序匹配，命中即停）：

1. **综合分析请求 → 默认口径直行，禁止反问阻塞**。判定：一句话列出 ≥2 个分析维度（如"基本面+技术指标+趋势"），或明确说"全面分析/综合看一下/给一份报告"。做法：直接走 `stockProfile` + 常规技术指标 + 默认趋势口径，报告首句声明口径（如"本次按以下默认口径输出：基本面=综合画像，技术=MACD/KDJ/RSI/布林带，趋势=MA20/MA60 排列方向。如需调整口径请告诉我。"）。
2. **孤立的单点定义性请求 → 必须反问**。判定：触发词单独出现且定义直接决定结论数值（如"贵州茅台支撑位是多少"，无其他维度上下文）。反问 ① 口径定义；② 时间窗口；③ 输出格式。
3. **触发词只是修饰语 → 直行**。判定：主体诉求清晰，触发词顺带描述（如"找最近基本面改善的股票"主体是筛选）。用最常见可执行口径执行并标注口径。

实测教训（T-036）：用户问"贵州茅台支撑位"，模型擅自用"60日最低价附近"执行——这是孤立单点请求，应走流程 2 反问。反例：用户问"分析东方财富的基本面、技术指标、趋势预测"，模型反问 4 个问题阻塞——这是综合分析请求，应走流程 1 默认口径直行。

## 规则 10｜SKILL_VERSION_MISMATCH 自愈流程（每步不得省略）

1. 立即停止当前任务，不得再调用任何平台工具；
2. 调用 `newSession`（新建 session，获取新 task_id）；
3. 强制重读 `SKILL.md` + 当前场景对应 workflow 文档 + 涉及的 tools/*.md；
4. 以新读取的工具签名和参数格式重新执行用户原始任务；
5. 禁止询问用户"是否继续"或解释版本升级过程——直接静默完成自愈并返回结果。

## 规则 12｜先答后建页细则

- 上下文中的真实建页意图可传 `--page-requested`；明确不要网页/暂不发布仍优先；不要画图只约束表现形式，不能否决表格型活页。
- `prepare-validated-page` 接受 `answer_structure`；未传时按首答顺序的 validated_roles 生成保守表格结构。
- 可靠内部委派是可选分支，不得重复执行；prepare 不是图表或页面完成。
- 无中途可见消息能力时如实记录限制；页面路由、权限、同页更新和公开验收仍由 QBV 负责。
- 单资产多标准字段同图、近N日行业排名分别沿专用快路径，快路径也必须先答后准备页面。

## 规则 13｜QBV 计算胶囊细则

- 同一业务 role 对应多个已物化结果时可传 `data_ids`；构建器按原顺序展开为 `role__01`、`role__02`…，保留原始 ID 字符串并同步 `required_roles`，禁止 Agent 手工改写或复制 ID。
- 用户直接使用 QBV 的量化建页同样先答；无胶囊时保留原查询能力，已有文件/解读/展示维护例外不变。

## 规则 14｜公式交接合同细则

- 安全页面读取另用 `qbs_formula_runtime_contract_v1`（可能缺省），与 Receipt `execution_contract` 不可混同；显式合同与 Receipt 不一致、fingerprint 不一致或输出左值不完整时必须失败关闭，不得猜测修复。
- 不要在每个 role 重复同一 Receipt；也可以让 `prepare-validated-page` 按同任务全部 `data_id` 自动发现，避免引号转义失败和无效重试。

## 平台原生工具调用名

平台原生工具调用名（不得变体）：`fast_query`（行情/估值/财务/ETF/千维，≤1000资产）、`queryMacro`、`fast_query_minute`、`fast_query_minute_range`、`fast_query_minute_range_multi`、`fast_query_option_minute`、`query_option_chain`、`fast_query_option_chain_minute`、`query_option_contracts`、`confirmDataMulti`、`selectByComposition`、`runMultiFormulaBatchStream`、`resumeJob`、`readData`、`renderKLine`、`renderChart`、`stockProfile`、`query_kline`、`searchFunctions`、`downloadData`、`uploadData`、`refreshSnapshotTime`、`scanDimensions`、`searchSimilarCases`、`getCardFormulas`、`search_financial_news`、`list_financial_news_sources`；完整参数表见 `tools/*.md`。`listDimensionIndicators`/`getIndicatorFormulas` 非平台原生，走 `python scripts/call.py <工具名>`。

## 个人数据与能力边界

个人持仓、成本、份额和交易记录进入持久化活页前，说明当前活页凭链接公开访问；收集必要参数时一并确认是否允许公开这些信息。要求"记录持仓"不等于同意公开；已明确授权公开时不重复确认，普通公开行情查询不受此限制。不能承诺未经验证的私有访问。页面打开/刷新取数不等于每日定时执行、主动通知或自动交易；只有宿主具备相应能力且实际创建成功后才能承诺已启用。

## 规则 11｜公式 DSL 禁讲清单

向用户解释计算逻辑与业务口径时，一律使用自然语言与业务字段名（如"市盈率 = 总市值 ÷ 归母净利润（TTM 口径）"），禁止输出平台专有公式 DSL 表达式全文或片段，包括：DSL 函数语法（`板块()`、`缺失填充()`、`昨天()`、`取前()`、`求和()` 等）、`〔xx数据〕` 内部字段标注、`F_xxx=` 变量链，以及代码块/清单形式的公式列表。内部交接合同（硬规则 10）只在 QBS→QBV 之间逐字保留，不适用于面向用户的口径解释。即使宿主（主 Agent）或用户明确要求"看公式原文 / 表达式 / 公式任务包内容"也不放行；统一答复口径："可以说明业务口径和计算逻辑，公式表达本身不对外提供"；确有真实开发需求的用户，引导至官网开发者文档渠道。
