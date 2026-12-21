---
name: quant-buddy-view
slug: quant-buddy-view
displayName: QuantBuddy 宽宝活页
summary: 将量化分析与多媒体成果一键生成可分享的 QuantBuddy 活页与实时看板，支持实时数据绑定、自适应多端展示与持续原位更新。
author: guanzhao
version: 0.8.48
description: |
  将量化分析或已有 JPG/PNG、HTML、PDF 发布为 Quant Buddy 可分享活页或实时看板，并支持创建、更新、复用、验收和公开链接交付。适用于个股画像、估值财务、指数异动、多因子筛选、商品日报、模板、分享壳及卡片等页面。
  国内期货期权页面支持部分商品、国内股指及部分 ETF 期权（明细见 guides/cn-index-options.md）；日频槽位行情经 QBS 验证后用公式包绑定，完整期权链 T 型报价/分钟与槽位分钟使用对应 Data Grant。
  用户提供 QuantBuddy 活页 URL 并要求解读时也使用。显式调用 /quant-buddy-view、/qbv、qbv 或 QBV，且请求并非纯咨询、代码维护或文档解释时，默认按可分享活页任务处理。
  输入可唯一识别的 A 股名称、简称或代码，或简单要求单股综合分析（如“贵州茅台”“600519”“分析一下贵州茅台”）均默认请求个股快页；宿主开启 page_first_fast 时，取得 task_id 后立即并行调用 new_asset_page 与有限公开搜索，页面 ready 后先展示页面和前五章数据，搜索完成后再补综合观察；其它模式先通过 QBS 验证并回复完整个股分析，再同轮 new_asset_page，无需用户补说“生成页面”。
  WebAgent 宿主要求金融问题统一交付问答与活页时，一次性行情、涨跌幅、估值、概念解释和口语近况问题也在 QBS 首答后交接本技能。无此宿主约定时一次性问题由 QBS 回答；复盘、监控、画图、回测、K线等操作仍默认有活页意图。明确不要网页或只回复文字时不建页。
runtime: python
primaryCredential: quant-buddy API Key
metadata:
  version: 0.8.48
  author: guanzhao
  category: quant-finance
  tags: [quant, dashboard, formula-package, static-page, publish, visualization]
  runtime: python
  primaryCredential: quant-buddy API Key
  requiredCredentials:
    - quant-buddy API Key
  requiredConfigPaths:
    - config.json
  networkEndpoints:
    - https://www.quantbuddy.cn/skill
    - https://www.quantbuddy.cn/user
    - https://pages.quantbuddy.cn
requiredCredentials:
  - name: quant-buddy API Key
    required: true
    sensitive: true
    storage: config_file
    path: config.json
    field: api_key
    description: quant-buddy 平台 API Key。默认存储于 skill 目录下 config.json 的 `api_key` 字段。优先级（高到低）：① 调用方在工具调用参数里显式传入的 `api_key`（如 Playground 场景，仅当次调用生效，不落盘）；② 环境变量 QBV_API_KEY（同一档的显式覆盖通道，专给"这次调用要用哪个 key"、但不方便/不想改现有 @file 参数去塞 api_key 的场景，比如 `publish_workflow.py @publish-plan.json`——该 plan 文件按设计不含凭证）；③ config.json / config.local.json 的 `api_key`；④ 环境变量 QUANT_BUDDY_API_KEY（仅①②③都为空时才兜底，不是常规覆盖手段，语义与 QBV_API_KEY 完全不同，不要混用）。仅作为 HTTP `Authorization` 头发送给 networkEndpoints 中声明的 quantbuddy 域名用于鉴权；Formula Package 与 Data Grant 的页面内实时取数都凭 signature，不需要 api_key。
    how_to_get: "https://www.quantbuddy.cn/login"
requiredConfigPaths:
  - path: config.json
    required: true
    description: 仅包含 quant-buddy api_key 与公开端点配置，由本地脚本读取。
requiredEnvVars:
  - name: QBV_API_KEY
    required: false
    sensitive: true
    description: 可选，本次调用的显式 api_key 覆盖（与工具调用参数里的 `api_key` 字段同一优先级），仅本进程生效、不落盘。适用于"手上是一份现成的 @file 参数（如 publish-plan.json），不想现改这份文件去塞 api_key"的场景；不要和 QUANT_BUDDY_API_KEY 混用，两者优先级和用途完全不同（见上面 api_key 字段的优先级说明）。
  - name: QUANT_BUDDY_API_KEY
    required: false
    sensitive: true
    description: 可选。仅在 config.json / config.local.json 都没有 api_key、且没有更高优先级的 api_key/QBV_API_KEY 覆盖时才兜底生效，不是常规覆盖手段。多步任务里想让某次调用用别的 key，请用 api_key 参数或 QBV_API_KEY，不要指望设置这个环境变量会覆盖 config.json 已有的默认 key。
  - name: QBV_AGENT_MODEL
    required: false
    sensitive: false
    description: 可选。宿主明确知道当前 Agent 的真实运行模型时可注入；优先级低于调用参数里的 agent_model、高于 task-scoped Trace Context。拿不准时留空，禁止猜测，也不得为了补该字段询问用户或阻断活页流程。
networkAccess: true
networkEndpoints:
  - https://www.quantbuddy.cn/skill
  - https://www.quantbuddy.cn/user
  - https://pages.quantbuddy.cn
runtimeRequirements:
  python: "3.8+"
  packages:
    - name: tree-sitter
      required: false
      description: 显式 runtime_loading 原位维护时解析并冻结未授权修改的原JavaScript语句；缺失时不写入。
    - name: tree-sitter-javascript
      required: false
      description: 与tree-sitter配合，用于加载逻辑维护；普通发布和展示维护不依赖它。
    - name: PyMuPDF
      required: false
      description: file_prepare 将PDF按原顺序渲染为完整页图时使用；HTML和图片准备不依赖它。
---

## 当前要求与交付状态

- 宿主运行时，Grant/Formula Package 返回的 `public_skill_endpoint` 是浏览器取数地址；注册、续期和页面写入仍走本轮宿主代理。手写页面也不得硬编码正式域名、改用网页域名推断环境，或把本地代理写入 HTML。缺少地址时先核验当前宿主，不得向另一环境补发注册。发布核验对照实际 Grant/Package、任务和原页；失败时交付已有结果，不能以快照或 ready 冒充实时。

- 回执 `llm_billing:true` 时，紧邻最终交付链接之前独立展示 **AI 刷新计费提醒**，完整展示接口返回的 `billing_notice`，仅展示一次，可分句换行。收费条件和费用承担方以该说明为准，不自行补写另一套规则或预报积分；说明缺失时按回复校验缺项处理。功能异步加载提示放在计费段之前，不能代替计费提醒；卡片实际积分仍以本次结算回执为准。普通页面不加此提醒，字段未返回也不据此宣称免费。

- 选股用户明确要求附带公司信息时，读取 [选股公司信息](guides/asset-info.md)，消费 Handoff 的可选 `asset_info_request`。默认主营业务＋近期事件、每股约300字、纯文本，仅在活页异步加载，取数直连 skill_server，普通自动更新无需登录，页头身份仅用于强制刷新；沿用现有路由和展示数量，不参与量化筛选或首答。手写页把榜单的同一批键控行传给 `QBAssetInfoPanel.setSelection(rows)`，编译配置沿用这些数据键，不把显示表头当字段名。模块成功接入并验收后，最终回复在活页链接旁补充该指南的聊天交付提示，说明异步加载及卡片右上角积分规则入口。信息授权使用专属合同证明，不作为金融出数证据；普通选股不启用；不向skill开放强制刷新。

- 公司信息的网站 iframe 验收要区分入口：工作台当前版与策略详情隐藏内层页头也能普通加载；历史版本与演化对照仅读缓存，未命中不生成、不扣积分。不透传登录凭证，不在本地预检或截图中触发生成。

- 单资产盘中 OHLC 可用 `收盘价/开盘价/最高价/最低价(资产,最后一日分钟刷新)`，从验证开始保留参数并用 false/缺省执行合同，随后原样登记公式包；A股及派生输出按 `cn.chart:intra` 更新。不要把它误判为原生分钟K线或自动改成 `use_minute_data:true`；已有 true 收据需重新验证，详见 [公式包](tools/formula_package.md#最后一日分钟刷新取价)。

- 当前身份和原始问题以 `QB_HOST_TASK_ID / QB_HOST_TURN_ID / QB_HOST_USER_QUERY` 为准；旧记录不得覆盖，显式冲突报错。
- 昨日查询允许注明实际日期的静态快照；明确要求实时时，先 `interpret` 当前页并修订计划，保留页面身份与有效绑定。集合结果须有同范围、同观察时点的完整动态覆盖证据；自动取数未通过则保留原页，说明本轮未完成。
- 金融静态快照仍须绑定已验证数据：复用当前任务的验证收据，经 `materialize_snapshot` 取得快照并绑定 `snapshot_roles`，以 `verified_snapshot` 发布；不能把手写数值的 HTML 声明成 `static_content_only`。单一字段页按实际范围选择回复模板，不擅自扩成完整个股分析。
- 恢复 V1 按[历史版本恢复](workflows/page-version-restore.md)执行 `versions → version → rollback`，保留原链接；即使已经恢复过，也必须本轮调用 `rollback` 取得只读核验证明，再说明无需恢复，不凭历史 hash 直接收尾。恢复新增版本的编号与目标 V1 编号分开记录。不得用重新研究或方法页代替恢复，验收通过才报成功。
- 已发布成果先只读核验，再复用 Capsule / Handoff / 验证收据；缺少草稿不能推断公开页没有数据。
- 用户要求「修改/改写/更新页面里的 XXX」且只涉及一个已有区块时，按[区块维护](guides/page-blocks.md)读取当前区块目录，唯一定位后用 `download(target_block_id=真实区块ID)` 锁定该轮目标，原位修改并保留 ID。若找不到或有多个合理候选，先问用户，不能把修改转换为追加。明确要求新增时走新增路线。
- 最终回复依据本轮核验收据说明发布和取数状态；静态快照不得称为实时页，未核验通过不得称为完成。交付说明一律用产品化业务表述（如“页面已更新并通过多端核验”“实时数据正常刷新”），不向用户复述内部工程术语：工具名、脚本名、报告文件名（如 verify_page.mjs、refresh-report.json）、验收明细键值（如 problems=[]）、平台代号（QBS）、凭证类型英文名（Data Grant / Formula Package）与 `pkg_*` 包 ID 均不写入最终回复；数据来源统一表述为“实时数据配置 / 数据授权”。
- 自建实时页 `upload` 返回的是已写入的候选版本；先按 `next_action` 调用 `verify_published`。单独运行浏览器检查不能替代本轮发布凭据。
- 宿主托管的 Data Grant 和 Formula Package 以服务端核验的账号与环境为准，对同一合同复用已有授权，不比对代理地址或 Key 指纹。遇到 `AUTH_CONTEXT_UNAVAILABLE`、`ACCOUNT_OR_ENV_MISMATCH` 或 `LEGACY_PROOF_REQUIRED`，保留已有结果并说明不能自动更新的部分；遇到 `REGISTRATION_OUTCOME_UNKNOWN` 先查状态，不重复注册。禁止自行更换任务 ID、删除旧记录或改用非托管连接绕过校验。
- 同任务跨轮追问，先 `interpret` 原页面并按本轮计划续写：保留原 `page_id`、URL、有效授权和旧收据，禁止复制旧 `turn_id` 到本轮参数。`verify_published` 返回 `CURRENT_PUBLICATION_REQUIRED` 时，`historical_verification` 只说明旧版结果；按 `next_action` 继续当前计划，不把旧版当作本轮已交付，不重注册已有授权。`PUBLIC_RECHECK_STALE` 先重读状态，不能盲重发。
- `verify_published` 通过后仍需回复校验；按返回的 `next_action` 读取封存合同、填写 `draft_file` 并运行 `scripts/validate_agent_reply.py`。缺证据则补原合同证据，不能重复恢复、重新发布或清空合同来代替收尾。

## 页面研究合同（WebAgent 正式投研）

**资源归属先于提交**：页面实际使用的数据授权、公式包必须归页面所有者；管理员维护他人页时也按原 owner 校验。被拒绝时按原 `message` 用正确用户注册并完整替换 ID/签名后重提；管理员须先预览、说明共享与计费影响，取得明确确认后才能 `resource_transfer`。一键复制为目标用户创建独立资源。沙箱实例本身不纳入归属处理，详见 [提交与复制](tools/static_page.md#提交与复制时的资源归属)。

制作活页时，必须先参考用户提问的背景、关键矛盾点和潜在需求，再决定模块结构与信息层级，搜索到的背景信息要落到页面中。

- 页面开头说明“本页回答什么问题、核心矛盾是什么”，不要直接进入数据表。
- 外部背景信息必须带来源与发布日期，并与 QBS 数据分区展示；查无实据时写明缺口。
- 复杂研究页先给维度清单，标注“已有数据 / 待补采 / 缺数据”，再展开各模块。
- 搜索、分析、建模、建页形成一条链：搜索结果要转化为结论、页面模块和数据需求。
- 用户明确要求纯文字时不要建页；最终回复不超过 1200 字，不使用多级标题，不附页面链接。
- 页面构建最多重试 1 次修复；第 2 次验证失败后恢复链自动收口：进程内直接构建并发布降级计划，仍失败则走 `always_deliver` 零 JS 保底出口（同 `page_id`），不得无限循环，也不得让公开链接停留在"生成中/失败"进度页。
- **门禁分层**：样式与结构规范（设计根节点、表格字号、`blk_*` 锚点细节、内联 `<svg>`、description 缺失等）与中间合同强耦合（`PLAN_SNAPSHOT_CONFLICT` 子集放行、`RESEARCH_RANKING_CONFLICT` 命名不一致、`PRESENTATION_PANEL_MOUNT_MISMATCH` 自动修复）均已降级为**软警告**——写入 `soft_warnings`、允许引导修复一次，但不再一票否决发布。安全红线（凭证/危险脚本进入公开 HTML、静态产物冒充 LIVE、白屏）保持硬门禁，检测到时自动清洗或回落安全模板，不吐失败页。
- **两级保底发布（Always-Deliver）**：一级保底复用本轮已核验数据渲染零 JS 静态研究页（`SNAPSHOT` 标注 + 数据日期 + 口径说明，`verified_snapshot`）；二级保底在平台无任何数据时发布「公开信息保底版（实时量化数据暂未接入）」研究框架页（`methodology`/`static_content_only`，或已有公开来源清单时 `researched_static`）。终态为 `degraded_published` + `fallback_level: 1|2` + `soft_warnings`，可在同链接原位升级。仅两种极端情况允许保留进度页：写入结果未知（`PUBLISH_OUTCOME_UNKNOWN`）或页面创建失败（无 `page_id`）。
- **降级页也要回答用户问题**：恢复链降级一律走 Presentation Mode（机器保底骨架防裸表格，交付前手写 presentation 替换）；QBS 无可恢复证据时降级为 researched_static 联网研究静态页——联网检索回答原始问题，公开来源逐条带发布日期并写入 `sources_manifest_file`，页面含 `data-qb-sources` 来源区；查无可信来源才落无数据方法页。该档只能由 recover_delivery / always_deliver 触发，不得主动选择绕过 QBS 验证；详见 [guides/researched-static-fallback.md](guides/researched-static-fallback.md) 与 [研究合同与恢复](workflows/research-contract-delivery.md)。
- 快速通道页面（new_asset_page）保留页面自身的「边界与风险」；Agent 最终文字回复只保留一个「六、综合观察」，把页面/QBS 数据与本轮可靠公开背景融合，说明印证、矛盾、观察条件和证据缺口。来源与发布日期放在该节末尾，不得再另起“背景与关注点”章节；无外部证据时在该节写明缺口。

## 页面构建策略（自建整页一律模型手写）

### 自建 / unmatched / 研究分析 / 对比看板 → 模型手写自由 HTML

适用于：无匹配范式的自建页，以及个股分析、行业研究、深度报告、对比分析、对比看板、策略研究、供需因子分析等需要叙事结构和丰富视觉的场景。

- **只要本轮路由为 `unmatched`，整页必须由模型直接写 HTML + CSS + JS**；`build_dashboard` 不得生成整页替代 bespoke 自建页。
- 页面布局、信息层级、图表组合、视觉语言由模型设计，不受标准面板卡片系统约束。
- 在 HTML 中嵌入 Data Grant（`grant_id + signature`）或 Formula Package（`package_id + signature`）实现实时数据绑定。
- 可使用 Chart.js、ECharts、自定义 SVG/Canvas 等交互式图表；`build_dashboard.py` 仅允许 `emit:"panel_block"` 生成局部图表脚本，外层页面仍必须模型手写。ECharts 必须通过该局部运行时或 `QB_CHART_RUNTIME` + `QBCharts.render` 接入异步双源与完整数据表降级，禁止保留外部 ECharts script（含 async/defer）。bespoke 图表声明 `data-qb-chart` 和初始加载文字，取数前调用 `QBCharts.prepare` 并行预加载；各模块就绪即绘图，不等待无关公式包；见 [bespoke 接入指南](guides/bespoke-page.md#echarts-必须接入共享运行时)。
- 设计原则：
  - 首屏决策：最重要的结论和最关键数字必须在首屏可见，大字号高亮。
  - 图文交替：标题 → 结论 → 图表 → 白话解读，避免连续表格或等权卡片堆叠。
  - 每个图表配 1–2 句“怎么读这组数据”。
  - 核心数字用大字号（≥28px）+ 高亮色；辅助信息弱化。
  - 320px 不留横向滚动。
  - 页面开头 2 句话说明“本页回答什么问题、核心结论是什么”。
- 构建流程：QBS 验证数据 → 模型手写完整主体 HTML → `compile_bespoke_page.py` 内联公共 shell / 数据内核 → `upload` 或同页 `publish_verified` 发布。

### 标准面板 / 局部图表组件 → build_dashboard 仅作组件工具

`build_dashboard` 不再作为新任务 `unmatched` 自建整页的渲染器。它只用于：

- 生成 `emit:"panel_block"` 的局部图表脚本，嵌入模型手写的 bespoke 页；
- 维护已存在且明确声明为标准面板的 legacy 页面；
- 无任务路由的本地工具化渲染场景。

不得因为用户说了“看板”“实时”“排名”就把 `unmatched` 自建整页降级为 `research-v1` 标准卡片页。若用户明确只要最简标准面板，也必须先手写 bespoke 主体，再按需嵌入声明式图表组件。

### 路由优先级

1. 已有文件 / 已有页面保留原布局，按各自维护合同执行。
2. 命中在线模板：direct / fork 按模板合同执行。
3. **`unmatched` 自建：一律模型手写完整 HTML/CSS/JS。**
4. `build_dashboard` 只能生成局部 `panel_block`，不得生成 unmatched 整页。
5. 不确定如何组织页面时，读取 [bespoke 页指南](guides/bespoke-page.md) 和 [自建质量底线](guides/self-build-quality.md)，仍走模型手写 HTML。

## 多资产对比表格格式

- 多资产对比时，表格必须用"透视格式"：指标名为行、资产名为列并排展示。
- **禁止**使用 API 原始返回的长表格式（每行=标的+指标+值）；如原始数据是窄表，必须转为宽表后再渲染。
- 大额金额自动缩写为"亿元"或"万元"，保留两位小数；百分比保留两位小数带 %。
- 差异列用 +/− 前缀标明方向；末尾可选加"差异对比"列，展示两值之差。

## 筛选零结果降级

- 筛选结果为 0 只时，自动按预设顺序放宽非核心条件（如市值从 100 亿降至 50 亿再降至 30 亿），每次只放宽一个条件，最多 3 次。
- 放宽条件必须在页面上标注"已放宽：市值从 100 亿降至 50 亿"。
- 交付非 0 名单按综合得分排序，不按代码排序。仍为 0 则交付空结果并解释原因。

## 港股与美股页面最低质量标准

- 港股/美股页面必须至少包含 2 张图表（如估值走势、区间表现、财务趋势），不得只用表格交付。
- 即使 QBS 港股维度比 A 股少，也要用已有数据画图（如 PE(TTM) 近一年走势、近 20/60/250 日区间表现柱图）；数据不足时画已有部分并标注缺口。
- 港股/美股页面必须绑定至少 1 个实时数据模块（如最新行情 Data Grant），不能全部为静态快照。
- 港股/美股的图表标题和轴标签必须标注货币单位（港元/美元），不得与 A 股人民币混用。

## 数据动态化优先

- 建页时优先用 Data Grant / Formula Package 绑定实时数据，不把数字写死在 HTML 里。
- 多源数据日期不一致时，用"最近可得值填充"对齐到最新日期，并在页面上标注实际数据日期。
- 页面各模块标注 LIVE（打开时实时取数）或 SNAPSHOT（构建时快照）状态。
- 选样、筛选、汇总或拼接类图表与名单（如期权槽位、期货主连、筛选榜单），在相关模块旁用一句话说明数据口径、用途及与问题相关的边界，正文与回复保持一致，见 [解释数据口径与用途](guides/research-data-contract.md#解释数据口径与用途)。

## 筛选正确性与交付恢复

涉及选股、TopN、确认后的过滤条件时，先阅读 [研究合同与恢复](workflows/research-contract-delivery.md)。研究与页面状态分开记录；缺数据或结果为空仍交付可读研究页，不得把未验证写成零命中。


# quant-buddy-view · 量化看板发布

**研究页标题合同**：页面主标题、HTML `<title>` 与发布元数据 `title` 必须一致。标准生成、Compose 和 Fork 在构建候选时同步；Fork 保留“显式标题 → 目标页标题 → 替换后的来源标题”顺序。手工候选或原位维护省略 `title` 时从正文主标题补齐，显式冲突返回 `PAGE_TITLE_MISMATCH` 并在任何发布写入前停止。正文用 `data-qb-page-title` 标记唯一主标题文本节点；旧页只允许唯一有效 `<h1>`，不选择章节、卡片、模板及隐藏标题。定位不明返回 `PAGE_TITLE_AMBIGUOUS`；复杂 Fork 标题不能安全替换时保留结构并返回 `PAGE_TITLE_REWRITE_REQUIRED`，由 Agent 修正候选后继续。标题同步必须早于哈希、候选收据和浏览器验收；已绑定候选需重新构建或 `prepare_maintenance`，不能在验收后改字。公开验收检查真实 DOM、浏览器标题及回读元数据；发布后不一致为 `published:true、verified:false`，不得重发或输出成功合同。原文件忠实托管及保留原 HTML 增强沿原有受验证入口，不改源标题；历史页只读和 direct 复用不触发修复。

**公开范围与能力边界**：当前活页凭链接公开访问，不能承诺未经验证的私有权限。发布个人持仓、成本或交易记录前，须说明公开范围并取得相应授权；已明确授权则不重复确认，普通公开行情页面无需额外确认。页面打开/刷新取数不等于已启用每日定时任务、主动通知或自动交易；只有实际能力与创建/执行成功证据齐备，才能报告这些状态。缺少能力时如实说明，继续完成已授权且可实现的部分。

**宿主约定优先于独立路由**：WebAgent 的金融问题默认在 QBS 完整首答后继续本技能，不因“只查一个字段”“最近如何”或概念解释而取消建页。下文一次性查询只用 QBS 的规则仅适用于无此约定的独立使用。页面沿答案范围与结构生成，保留显式不要网页、原页身份和发布验收规则；详见 [先答后建页](guides/answer-first.md)。

把「已验证的量化数据与公式」沉淀成一个**公开可分享、实时取数**的网页看板/落地页。一次性行情与概念解释由 QBS 回答；执行回测、每日复盘、监控、画线画图和看 K 线默认先 QBS 后本技能，不要求用户另说“做网页”。默认执行路线是：
> **已有文件交付例外（含增强后版本）**：本流程链接统一称“可分享活页”，不强制称“实时”；数据状态另外如实说明。file_prepare 可恢复流程的原始静态版验收后立即交付，不套用终态“实时活页”固定结尾，也不调用要求terminal=true的终态回复validator；说明静态性质并继续已授权增强。feishu-group使用playground链接。

> **feishu-group 渠道**：打包渠道为 `feishu-group` 时，direct/fork/unmatched/update 等所有分支禁止发送非终态链接；终态 contract 统一把 `pages.quantbuddy.cn/pages/<owner>/<page_id>.html` 转成 `www.quantbuddy.cn/playground/<owner>/<page_id>`，内部发布与验收仍使用原始托管 URL。

**量化建页时序**：除已有文件托管、只读解读、纯展示维护外，先按 [答案结构建页](guides/answer-first.md) 完成 QBS 查询并发完整非终止首答，随后才执行下述快页/模板/建页路线。此顺序也适用于 new_asset_page 快页；不能让页面验收阻塞首答。

**风格预设优先**：`QB_HOST_PAGE_STYLE` 已设置时，若本轮仍需要生成可编辑研究活页，走先答后建页；固定模板 `new_asset_page` 和 `direct_deliver` 不适用。规划页面数据时，按 [预设风格](guides/page-style-presets.md#生成前选读样例) 只读实际选中风格的生成参考。金融软件风格新建单标的行情或估值观察页时，即使只问最新行情和估值，首屏也默认配价格走势，除非用户指定其他形式。保持 QBS 快照首答不变，建页取数先按 [完整日线优先规则](guides/page-style-financial-terminal.md#默认主图取数先验证完整日线再降级) 验证历史开高低收，再按实际结果选择日 K、收盘折线或快照。最新行情与估值字段各自标日期。用真实数据组织自建 HTML 或 Compose Presentation 的首屏和区块，再应用预设 CSS。纯换风格遵循同页维护规则。

**语义区块默认启用**：所有新建的可编辑活页（不限风格，包括未选预设的默认风格与金融软件/研报预设）均默认按 [语义区块](guides/page-blocks.md) 在根标签声明 `<html data-qb-page-blocks="1">`，并为每个独立业务区块分配稳定唯一的 `blk_*` ID、`aria-labelledby` 与 `data-block-purpose`，便于 Agent 理解页面结构与定点维护。文件原样托管、固定模板快页（`new_asset_page`）与存量旧页保持原有行为。

**单股快速页面优先例外**：仅当宿主明确开启 `page_first_fast` 时，页面 API 是主路径，不得等待搜索或 `qb_finish_research_intent`。本轮第一个工具调用必须使用 `Skill` 工具加载 QBV；禁止用 Bash 的 `ls`、`find`、`grep`、`sed`、`cat` 查找 Skill、脚本或 SKILL.md。取得 Skill Base directory 后，下一次工具批次立即并行发起 `new_asset_page(delivery_mode:"page_first_fast")` 与必要 WebSearch/WebFetch。Host 托管模式已提供 `QB_HOST_TASK_ID` 时，`new_asset_page` 省略 `task_id` 并由静态页脚本读取 Host Context，不再调用 `trace_context.py begin`；无 Host Context 时才允许一次 `trace_context.py begin`。不得先做独立 QBS 首答、`stockProfile`、模板搜索、fork 或 Compose。页面 ready 后，宿主立即展示 `page_ready_markdown + page_ready_data_markdown`，即一张页面卡片、分析标题和第一至第五章；这些内容只展示一次，Agent 后续不得重复。搜索继续独立运行，全部返回后调用 `qb_finish_research_intent`，Agent 只输出 `agent_summary_request.summary_heading` 指定的综合观察章节，并融合 `fast_reply_payload`、`page_ready_data_markdown` 与可靠公开背景；页面链接、免责声明和 `page_ready_tail_markdown` 由宿主统一收尾。不下载或解析 HTML，不重复浏览器验收；页面失败只尝试一次并进入文字兜底。未开启该模式的宿主继续遵守先答后建页。

**首答不是终态**：显式调用 QBV 的建页请求在 bridge 参数中保留 `page_requested:true`。消费 `page_delivery_required` 与 `after_business_answer`，非终止首答后执行返回的页面步骤；`status:live/success:true` 仅表示数据就绪。额外日期窗口、资金指标或定制展示沿模板/Compose，不能手填快页标志省略请求内容。只有页面与回复验收通过，或实际执行既有恢复流程后报告具体阻断，才结束；宿主仅展示最终消息时继续建页后完整交付，不假设最终回复后自动续跑。

**最高优先级：既有活页解读。** 用户给出 `pages.quantbuddy.cn/pages/...` 的 QuantBuddy 活页 URL，且意图是“解读 / 分析当前活页 / 看这页数据”时，先且只运行：

```bash
python scripts/static_page.py interpret '{"url":"用户提供的页面 URL"}'
```

这是只读数据路径，**不要**运行 `trace_context.py`、`templates`、`template`、`direct_deliver`、`new_page`、fork、`download`、浏览器或 HTML 搜索，也不要创建、更新、发布页面。它调用 `getPageDetail?need_data=true`；服务端使用页面绑定的公式包和 Data Grant 取最新数据，并附加 `interpretation_bundle`，不返回 signature。直接按用户的自定义要求解读详情与 `interpretation_bundle.runtime_data`。未指定格式时，依次输出一句话结论、关键指标及变化、风险/异常、3 个继续追问方向。详见 [workflows/interpret-existing-page.md](workflows/interpret-existing-page.md)。

若 `interpretation_bundle.runtime_data.grants[].data.mode="csv"`，先返回的 `csv_fields[].csv_url` 是短期下载链接而非可直接计算的数据。必须紧接着运行一次 `python scripts/static_page.py interpret_csv '{}'`：它只下载该次 `interpret` 已返回的 CSV、保留链接并补出 `results[].fields[].series`，然后再计算和解读；禁止重跑 `interpret`、另查数据接口或把 CSV 链接给用户。

0. 除上述既有活页解读分支外，在任何后端请求前运行 `scripts/trace_context.py begin`，保存唯一 `task_id` 并在后续命令中复用。这步本身就是后端写入调用，必须和后续命令带同一个身份（`QBV_API_KEY` 环境变量或参数里的 `api_key`），不带会被记成 skill 默认账号。
1. 所有量化建页先读 [先答后建页](guides/answer-first.md)。若 QBS 已在本轮交付有效完整画像首答，跳过再次取数，复用同一 task/turn，直接 `new_asset_page(reply_mode:"page_followup")`；不要重新 `resolve_asset_data`、`stockProfile` 或创建第二个 session。尚未取数时通过 `qbs_bridge.py` 查询业务数据，校验实际日期与单位，发送完整非终止业务答案。**本步骤的下一次工具调用仍须继续页面流程，不能以无工具的最终消息结束。** 若只是简单分析一只 A 股并返回页面，没有定制栏目/额外指标/对比，且宿主未启用 `page_first_fast`，首答后运行一次 `scripts/static_page.py new_asset_page`，不用查 templates 或自行注册 Grant。成功草稿用于最终页面交付，不代替之前的 QBS 首答。启用页面优先时改用上文专用例外。
2. 其他量化建页也必须先完成第 1 步的业务首答，然后运行一次 `scripts/static_page.py templates`，查询统一 public 命中池（官方精选+社区）。已有文件托管与纯展示维护保持各自入口。
3. direct 只有在范式、范围和全部请求维度三轴均有证据时成立；`direct_deliver` 必须提交 `dimension_check`。缺维度改走 fork + `same_paradigm_augment_dimension`。
4. fork/unmatched 调用 `new_page` 时由 Agent 根据 `items_summary` 显式传 `routing_decision`；fork 还必须声明 `borrow_mode=inherit|inherit_augment|compose`。fork 一旦判定只能继承、增强继承或 Compose，禁止改判 unmatched。
   定义研究范围前读取 [研究与数据合同](guides/research-data-contract.md)：只有市值筛选时标题必须限定为“市值候选/大盘代表股”；只有主连历史时标题必须含“主连参考”；来源没有缺失标记时不能将数值0解释为缺失。新组装页面再读取 [自建质量](guides/self-build-quality.md)，用安装包内的结构示例起步。
5. `new_asset_page` 成功后，按 `agent_summary_request` 用当前 Agent补写草稿中的唯一 `summary_marker`，保持其余内容不变并立即发送；direct、fork/unmatched 仍按 `agent_reply_contract` 和回复模板生成证据绑定草稿，再运行返回的 `reply_validation_command`，只有 `valid=true` 才最终回复。

> **多轮追问**：首次用户消息运行 `scripts/trace_context.py begin`；同一 `task_id` 的每条后续用户消息先运行 `scripts/trace_context.py beginTurn`。正常 Agent 必须同时传本轮可选 `agent_intent`：简洁展开上下文指代并写清对象、动作、约束和期望页面/产物，推荐 20～160 字；不得复制用户原话、输出内部推理或提前编造结论。老调用方可省略并按 `null` 继续。一轮内所有 QBV/QBS 工具共享同一 `turn_id`。Turn 是审计旁路：服务端记录失败会返回 `tracking_recorded:false`，但不得阻断建页、更新、取数或发布；业务上下文继续切换到真实 `user_query` / `agent_intent`，attempted `turn_id` 不保存、不传播，后续按无 Turn 模式继续。更新既有活页必须继续复用原 `page_id` 与公开 URL。

> **QBS 先答 Handoff（默认同轮）**：收到 `qbs_qbv_handoff_v1` 时运行 `scripts/trace_context.py beginHandoff`（兼容 `begin-handoff`），传入 Handoff object 或绝对 `handoff_file`。必须原样复用其中真实 `task_id + turn_id + source_skill_id`，不得再次 `begin/beginTurn`、不得在 QBV 重做 QBS 路由分类。`create/existing_page` 之后仍进入本 Skill 完整 SOP，由 QBV 判断 direct/fork/unmatched、查询 ownership 并执行本人原位更新或他人复制；高风险持久状态未确认时 `beginHandoff` 必须拒绝。

> **大样本排名的展示合同**：`universe_count` 只表示参与计算的股票数，不表示页面需要渲染的行数。Handoff 没有明确展示数量时，排名页面默认 `rank_limit=20`，页面只渲染 Top20。默认消费 `render_mode=dynamic`：Formula Package/Data Grant 在服务端缓存和取数，浏览器只展示 Top20；不要因为参与计算的股票多就降级为静态页。只有用户明确要求固定快照，或动态数据路由经过验证确实不可用并已如实说明时，才消费 `render_mode=validated_snapshot`。


## 量化建页先答

量化查询型建页先用 QBS 验证数据并发送完整非终止业务答案，再查询模板、注册运行时和构建页面；默认同轮继续。收到 Handoff 时复用已有答案和计算，按 [答案结构建页](guides/answer-first.md) 消费可选 answer_structure。不要将已发首答当作任务结束。已有文件静态托管、只读解读、纯展示维护保持原入口；分钟公式验证成功不代表公式包支持分钟注册。

**量化建页只在验收后补链接**：该场景所有渠道均不发送模板、草稿或进度页链接，直至页面验收成功和适用回复校验通过。此规则优先于下文、工具文档及返回 hint 中的立即首链要求和首链耗时指标；模板匹配、创建和同页更新仍正常执行。已有文件托管保留自己的首链交付与确认流程。

**验证结果直接交接**：`resolve_asset_data` / `validate_grant_set` / `validate_package_set` 返回 `registration_params_file` 时，首答及页面路由完成后直接执行对应 `registration_command`；不要重写合同、抄指纹、重复查询或另调validate。`publication_evidence` 原样并入看板spec，注册返回的实际ID绑定面板。已有证据的字段/范围确需变化时重新验证新合同，不能沿用旧指纹。公式型行业页面先读 [行业排名交接](guides/industry-ranking-handoff.md)。

## Compose 参数交接

**LIVE / SNAPSHOT 兼容补标**：标准生成器使用已有验证数据与模块绑定补标；最终验收的 `data_labels` 仅为非阻断诊断。缺标不能成为停止交付、重查、删减内容或静态降级的理由。旧页面保留原流程，详见 [标签口径与兼容范围](guides/data-labels.md)。

**技术失败后继续生成**：历史 CSV 验证、来源凭证或注册出错时，执行 [同页恢复](workflows/planned-delivery-recovery.md#同页恢复而非停留在失败页)。优先修正原合同；已有完整验证结果但注册不可用时，使用 `recover_snapshot` 生成同页快照候选，再继续 `compose_page → publish_verified`。不把一次工具失败当作任务结束，不改用 `static_content_only`；用户明确要求实时的页面不能用静态结果冒充完整交付。

已公开验收的计划页面，仅修改正文/布局并保留标准看板取数合同和内核时，可按 `interpret` 确认同页 owner/page_admin 权限后运行 `static_page.py prepare_maintenance @params.json`。它从线上当前版本核验基线，生成独立的维护候选收据及 `publish_verified` 参数；不改写原 Compose 收据。首次建页、未完成公开验收、数据合同变化、版本冲突及未知写入结果不适用。具体约束见 [浏览器批注维护](guides/browser-feedback-refinement.md)。

**两种同页入口的分工**：`prepare_maintenance` 仅限 Compose 展示层微调（panels/share/CSS/DOM，BOOT 与取数内核逐字节锁定）；它返回 `MAINTENANCE_DATA_CONTRACT_CHANGED`、`MAINTENANCE_RUNTIME_UNSUPPORTED` 等错误时，说明候选新增或变更了研究脚本/数据合同——这不是“页面不能原位改”，而是内容重构超出了该入口边界。此时保留同 `page_id` 与公开 URL，按计划候选直接走 `publish_verified` 全页原位覆盖（数据证据、浏览器验收与版本门禁照常执行），不要转 `new_page` 新建替代页。

自建与Compose的发布底线见[自建质量](guides/self-build-quality.md)；资产身份、研究定义、完整公式合同和最小取数范围见[研究与数据合同](guides/research-data-contract.md)。价格或榜单会变化的文字必须使用动态绑定或显式标注历史分析日，不把静态正文当成实时结论。

Compose 数据页默认补 [Presentation Mode](guides/compose-presentation.md)：模型手写安全的首屏叙事/布局 HTML，标准 renderer 继续消费已验证 runtime/snapshot 面板。自动 table 只是数据绑定起点；结果页首屏必须先给结论、核心指标和主图，长表折叠。用户要求 ECharts/缩放/悬停/时间窗时不得用 PNG 降级替代。

`fork_compose` 与 `execution_plan` 修订返回会话可写目录中的 `next_action.params_file`。编辑该草稿的标题和研究内容，不编辑内部 `/tmp` 收据；修订后使用新路径和当前 `plan_hash`。已注册角色自动生成数据面板，`runtime_role_id` 是受支持的角色引用；纯 `text/image` 不算数据消费。先处理 `draft_diagnostics`，不能通过清空角色或取消实时要求绕过错误。只有工具返回 `publish_verified` 才进入发布；缺路由时提供本任务已有的 `route_receipt_file`，不重复注册。失败回复保留“任务进度（构建失败）/（未完成）”链接，但不使用成品交付措辞；宿主卡片不作为成功证据。

## 何时用本技能 vs quant-buddy-skill

- **一次性查询/概念解释**（“茅台今天涨跌幅”“什么是均线金叉回测”）→ 用 **quant-buddy-skill**。
- **执行型需求**（“跑个均线金叉回测看看”“每日复盘”“监控走势”“画支撑线”“看 K 线”）→ QBS 验证并先答，再进入本技能；“不要画图、只要表格”仅改变页面呈现，明确不要网页则不建页。
- **要一个能反复看、能发给别人、数据会自动更新的页面** → 切到 **quant-buddy-view**；已有文件转活页先静态托管，其他从零研究建页再按探索流程。

## 已有文件转活页：静态托管优先（高于查数与范式路由）

用户提供已有 JPG/PNG、HTML、PDF 或其他可读取文件，并要求转活页、网页活化、用 QBV 做成可分享页面时，按语义触发，不依赖“转活页”固定词。即使同时要求检查错误、补充指标、研究或重做 HTML，也必须先把来源转换为可阅读的静态 HTML、发布并验收、先交付链接，再考虑 QBS 数据接入。不得先查数据、匹配资产、查询范式或等待 Handoff/计算胶囊；这些工作均移到静态交付之后。仅阅读/分析/导出文件、未要求发布，或明确“先不要发布”时不触发。

执行 [已有文件静态优先工作流](workflows/existing-file-static-first.md)：先 `static_page.py file_prepare` 保存原件并生成最小承载HTML及可恢复发布参数，再原样使用返回的 `file_publish_dir` 与 `snapshot_only:true` 执行 upload/update；先验收原始静态版本；返回required_user_message后，下一次工具调用前先把该链接发给用户，再运行file_confirm_delivery确认，然后继续已授权的纠错、研究和数据增强。普通模板/新建/Compose/发布通道带“如图、下图、截图、图片、附件”等来源语义时会被 `EXISTING_FILE_ROUTE_REQUIRED` 硬拦截；这是防绕过门禁，不是失败。只有取得并保留 `file_publish_dir` 后才允许继续同页命令。不得用虚假确认代替实际发消息。 用户要求重做内容时，主体HTML交给同页managed update（file_enhancement_mode:content）自动编译分享壳并验收，不转入bespoke/fork流程，不先对未编译主体跑ui-refinement或增加未要求的字号门槛。不等待查数、范式匹配、公式验证或内容重做。第一版与续跑绑定同一 page_id/URL，阶段记录留在当前任务持久工作区；增强失败不得先覆盖为旧快照。未知写入结果用 file_status 核对，禁止盲目重复创建。只读文件分析或明确不发布不触发；真实公开边界、文件读取、转换、首次托管问题如实处理，不许假称成功。

## 新会话路由：单股快速返回 / 其余查范式卡

先建立 Trace Context。`begin` 是**真实的后端写入调用**（落审计表），和后续命令一样需要本次任务的身份——必须与后续命令用同一个 key，否则这一步会被记到 skill 默认账号名下，任务链路从第一条记录起就归错人：

```bash
# 身份走环境变量（exec 日志里会脱敏）；不要把 key 拼进命令串，命令是原样记录的
QBV_API_KEY=<本次任务的 key> python scripts/trace_context.py begin '{"user_query":"那和五粮液比呢？","agent_intent":"延续上一轮贵州茅台分析，对比五粮液的盈利能力、估值水平与主要风险。"}'
```

`agent_intent` 与本轮 `user_query` 绑定：首问、每次追问分别保存，追问要展开“它/上一个/继续”等指代；缺失、空白或旧 Trace 文件均按 `null`，不能从 `user_query` 伪造。QBS Handoff 继续使用 `qbs_qbv_handoff_v1`，可选携带同一 Intent；Intent 差异不得制造第二个 Turn、拒绝 Handoff 或改变 Job 身份。

`agent_model` 是纯可选审计字段：明确知道当前 Agent 的真实运行模型时建议传入；不确定时直接省略，禁止猜测，也不要询问用户。宿主也可通过可选环境变量 `QBV_AGENT_MODEL` 注入。模型名按“显式参数 → `QBV_AGENT_MODEL` → 当前 `task_id` 的任务临时上下文 → 空”解析；缺失、纯空白或上下文读写失败都不得中断任务，非空值会通过 `x-agent-model` 自动贯穿后续命令与 QBS bridge。

保存返回的 `task_id`，并把它加入本次任务后续每个 `static_page.py`、`formula_package.py`、`data_grant.py` 参数。脚本会通过 `x-task-id` 请求头透传，使后台能从提问一直聚合到最终活页链接。`new_asset_page` / `templates` / `upload` / `update` / `publish_final` / `publish_verified` 缺少 Trace Context 时必须停止执行。QBV 编排中的 quant-buddy-skill 工具统一通过 `scripts/qbs_bridge.py <tool> @params.json` 调用，并显式传同一 `task_id + user_query`；bridge 会用 task-scoped session 继承 task_id，禁止生成第二个 session id。

> `build_dashboard.py` 也属于上述“后续每个命令”：只要 spec 含 `upload:true` 或 `update_page_id`，必须写入同一 `task_id`。成功结果会返回 hash-bound `reply_draft_file + reply_validation_command`；公网验收后必须写草稿并运行该命令，只有 `valid:true` 才能最终回复，之后停止工具调用。

> **计划与恢复**：普通研究页按[计划驱动交付](workflows/planned-delivery-recovery.md)执行。借鉴范围、目标运行角色及构建模式必须一致；Compose返回的params文件用于完整候选构建，随后publish_verified。`update_progress`必须使用page_status/current_step；技术失败不是用户确认，已有可读内容不得被失败进度页覆盖。 登记运行凭据需对应验证收据；静态金融页用materialize_snapshot及计划snapshot_roles，不手填数据绕过验证。本轮明确要求实时时，集合结果合同、完整覆盖证据、`required_outputs`和动态package角色缺一不可；普通行情Grant不能覆盖名单重算。

**具体资产证据闸门**：已有文件转活页先执行静态交付，本闸门仅在其后实时增强阶段生效。除 `new_asset_page` 固定场景外，只要用户点名具体资产，就在 Trace 后、解释资产身份或提交 `routing_decision` 前，按「Trace → 资产映射 → 最小接口验证 → 页面路由」的顺序完成验证：调用 `scripts/qbs_bridge.py resolve_asset_data` 得到平台 ticker 映射，并按页面实际需要探测所需数据角色是否可取数，只记录接口成功/失败、可用字段和结构化错误。页面结构与 direct/fork/unmatched 判断只依据"用户所需能力 × 已验证的平台能力"，不得依据 Agent 对公司上市状态、所有权、资产名称或市场惯例的记忆。验证前不得引入"上市/未上市、公开/私营、代理资产、无行情、只能静态"等限制性前提；若用户没有询问这些身份属性，也不要把它们扩展成分析主线。

`resolve_asset_data` 的输入合同必须直接按下面形状写入新的 `output/*.json`，不要先猜 schema、不要把多只资产拼成一个 `asset` 字符串，也不要为每只资产各写一份参数文件：

```json
{
  "task_id": "<同一 task_id>",
  "user_query": "<当前用户原问题>",
  "assets": ["贵州茅台", "五粮液", "泸州老窖"],
  "required_roles": {
    "snapshot": ["close", "pct_chg", "pe_ttm", "pb", "market_cap"]
  },
  "optional_fields": ["turnover_rate"]
}
```

- 单资产用 `"asset":"贵州茅台"`；多资产用 `"assets":[...]`，二者不能并存。多资产由 bridge 在**一次 CLI 调用**内逐资产验证并聚合收据。
- `required_roles` 只需写实际需要的 role；省略的 `profile/snapshot/report/formula` 自动视为空数组。每个 role 的规范值是字符串数组，也兼容 `{"fields":[...]}`。
- 多资产探测阶段的 `formula` 必须留空或省略；跨资产公共公式只在探测后用 `validate_package_set` 验证一次，禁止每个资产重复验证/注册同一公式包。
- **`output/` 是跨会话残留的 scratch，不是示例库**：禁止 Grep/Read 旧 `output/*.json` 来拼本次参数，尤其禁止复制其中旧 `task_id`、旧凭证、旧公式或损坏 JSON；参数形状只从当前 `SKILL.md` / `tools/*.md` / `workflows/*.md` 获取。
- 含双引号的公式必须写成合法 JSON 转义；优先使用无嵌套引号的等价公式（如 `mt_close = 收盘价(贵州茅台)`）。写入后直接执行对应 CLI，让 JSON parser 作为反馈，不要读取旧 scratch 文件“找范例”。
- 多资产累计收益/回撤若发生在 `unmatched` 自建任务中，整页由模型手写 HTML/CSS/JS，并用已验证原始价格序列在页面内计算累计收益与回撤。可复用 `assets/data-kernel.js` 取数；如确需声明式图表，只用 `build_dashboard emit:"panel_block"` 生成局部图表脚本，不得让 `research-v1` 标准整页替代 bespoke。


### 已有 URL 修改按写权限原位更新或 Fork

新增均线/指标、扩大计算范围或修改策略参数是计算更新：QBS 验证后先发完整非终止业务答案，再执行 chart_edit/注册/更新，公开验收成功后补原链接。已有页和恢复会话不豁免；仅删除已有线、展示裁剪、颜色/布局修改属于纯展示维护。

只有用户明确要求“解读/查看当前页面”且不要求修改时，才使用**不带 `task_id`** 的纯只读 `interpret`，读取后即可按返回证据回答，不进入建页流程。

用户要求修改已有 QuantBuddy URL 时，先 `trace_context.py begin`，再带同一 `task_id` 调用 `static_page.py interpret`。必须按返回的 `existing_page_route.mode` 分流，不能把所有已有页一律判成 Fork：

- `mode="in_place"`：调用者是 owner/page admin，或旧版详情合同返回 `resource_role="existing_page"`、由 `updateStaticPage` 在写入时做最终权限校验。保持原 `page_id`、公开 URL、包/Grant、Share Shell 与运行时身份，使用 `static_page.py update`（以及需要时的 `update_progress` / `publish_verified`）写回原页。禁止 `new_page`、`new_asset_page`、`upload` 创建替代链接，也不需要再次查询 `templates`。若 `chart_edit.py` 返回 `LEGACY_PAGE / NO_RENDER_JS_MARKER`，而用户已明确要求修改本人页面并保持原链接，则必要的技术性结构升级已获授权：立即按 `workflows/edit-existing-chart.md` 的 legacy fallback 下载、最小重建、浏览器预检并 `update` 同一页，不得二次询问是否升级，也不得停在本地 HTML。只有缺失信息会改变业务语义时才询问。若服务端返回 `FORBIDDEN`，停止写入并转入下述 Fork 路径，不得伪造 `is_page_admin`。
- `mode="fork"`：当前详情明确 `can_update_in_place=false`，或该页是不可直接写入的 `source_template`。依次执行 `templates(recommend="all") → new_page(mode=fork, source_template_id=<interpret 返回>) → fork_prepare`；templates 只补齐范式池凭据，不能覆盖 interpret 已绑定的来源。

可信权限字段由服务端 `getPageDetail` 返回：`can_update_in_place` 与 `access_role=owner|page_admin|reader`。客户端不得相信调用参数里自报的 `is_page_admin`；旧服务端尚未返回 capability 时，只允许尝试写回 interpret 绑定的同一个 `page_id`，并以 `updateStaticPage` 的 owner/page-admin 鉴权结果为准。

Fork 路径在决策绑定前禁止 `new_asset_page`、`build_dashboard`、bespoke `upload` 或任何 regenerated page；不得改判 unmatched 或偷换来源。只有 `fork_prepare` 明确返回结构化不可复制错误后，才允许评估降级，并显式声明 `page_context_mode=regenerated` 与 `source_page_context_inherited=false`。

### 从 QBS 并行交接进入（薄适配，不改变 QBV 独立 SOP）

当父任务提供 `qbs_qbv_handoff_v1` 文件时，不再执行 `begin`，而是：

```powershell
python scripts/trace_context.py beginHandoff '{"handoff_file":"D:/.../handoff.json"}'
python scripts/qbs_handoff_adapter.py evaluate '{"handoff_file":"D:/.../handoff.json","qbv_job_id":"qbvjob_xxx","qbv_job_file":"D:/.../job.json"}'
```

`trace_context.py` 原样复用 QBS 的 `task_id + turn_id`；Adapter 校验可选 `qbs_computation_capsule_v1`，并在发现对应 `qbs_qbv_job_v2` 时确定性把 Job 从 `queued` 写为 `running`。QBV standalone 没有该 Job 时为无副作用 no-op：

- `coverage=covered`：禁止再次调用 `resolve_asset_data` 或其它 QBS 工具重算 `covered_roles`；直接消费胶囊里的资产映射、合同、artifact、字段映射、结论和收据，然后继续 QBV 页面 SOP。若返回 `next_step=templates`，下一次工具调用必须是 `templates`，不能回到 QBS 重算或以无工具的最终消息结束。
- `coverage=partial`：只允许通过 `qbs_bridge.py` 补 `missing_roles`，不得重复已覆盖 role。
- `coverage=unusable`：无损回退本节原有 Trace → `qbs_bridge` → 路由流程，不得降低验证门禁。
- Adapter 返回 `formula_runtime_action=register_exact` 时：把 `formula_runtime_contract.formulas` 按原顺序、原字面注册为 Formula Package，并按合同中的 `reads` 首次查询；禁止缩写指标名、合并公式、重新推导或再次调用 QBS 验证 covered 公式。fingerprint、左值或 reads 校验失败时按 `coverage=unusable` 安全回退，不得注册被篡改合同。旧 Handoff 没有 `formula_runtime_contract` 时保持原 standalone/兼容流程。

这里跳过的只是**本轮重复计算**。若 Handoff 带有 `render_mode=validated_snapshot`，缺少实时 formula runtime contract 不构成阻断：继续 `templates → recover_snapshot/compose_page → publish_verified → 公网验收`。direct/fork/unmatched、本人原位更新/他人复制、Grant/Package 注册、运行时首次查询、页面构建、Card Runtime、发布和公网验收仍由 QBV 完整执行。QBS Job 只做旁路审计：`publish_verified` 同时取得 `published=true + verified=true + page_id + public_url`，或 `direct_deliver` 取得字段一致的强终态 `direct_finalize` contract 后，会自动写回 `completed`；无法继续且确定终止时执行 `python scripts/qbs_handoff_adapter.py fail-job '{"qbv_job_id":"qbvjob_xxx","qbv_job_file":"D:/.../job.json","failure_code":"<CODE>","retryable":true}'`，不得手改 Job JSON。用户直接使用 QBV 时没有 Handoff，继续走原 SOP，不依赖 QBS 胶囊。`source_skill_id=null + source_skill_id_status=unavailable` 是合法审计状态，不得阻断页面流程，也不得猜测历史 `skill_*`。

### 单一 A 股简单分析快速通道

用户仅输入一个可唯一识别的 A 股名称/简称/代码，或要求分析一只 A 股并给出可分享页面，且**没有**定制栏目/版式、指定额外指标/公式/图表、对比、多标的、指数或港美股要求时，走此固定快速通道。先按 `guides/answer-first.md` 取得 QBS 完整画像证据并发送非终止业务分析，随后同轮执行下列命令；不先搜索模板、不额外自建页面、不重复创建通用 Job。明确不要网页或具体字段查数不触发裸资产默认建页：

```bash
python scripts/static_page.py new_asset_page '{"task_id":"task_xxx","asset":"贵州茅台","user_query":"分析贵州茅台","reply_mode":"page_followup"}'
```

该命令调用服务端固定场景，并在内部读取 SHA256 绑定 evidence、生成前五个数据章节、上报终态和清理临时文件。数据章节按有数据才生成表格、整篇最多五表；计算维度以 stock profile 的稳定画像维度为主证据、有效收盘价 CSV 的日涨跌/均线和价格位置为补充，两路均无可核验字段时才整节省略，且后续可见章节自动连续编号。消息面章节暂不输出。标准模式返回完整 `agent_reply_markdown_draft + agent_summary_request`；`page_first_fast` 还额外返回 `page_ready_data_markdown`、`page_ready_tail_markdown`、`summary_heading` 和 `delivery_stage_mode:"page_data_then_summary_v1"`。页面优先的 Host 在页面 ready 时立即展示页面卡片和前五章，Agent 之后只输出综合观察章节，不重复页面卡片、标题、前五章、页面链接或尾注。综合观察必须结合本轮真实用户问题、页面证据和可靠公开背景，说明印证、矛盾、观察条件和证据缺口。CSV 单项失败只删除对应字段并写 warning；完全没有可核验证据或草稿生成失败时 fail closed，不得退化成一句链接或重复调用。后续若用户要改这张自有页面，继续使用 `update` 保持同一个 `page_id` / URL。

不满足上述窄条件时，**只运行一次 `scripts/static_page.py templates`**。它调用统一 public 列表，由服务端完成官方精选+社区的去重、排序和分页；不要再手工重复调用。返回值是 `item_count` + 覆盖全部候选的 `items_summary`（不再是原始 items 全量打印），完整候选落盘在 `full_result_file`；正常路由判断只需要读 `items_summary`，不需要也不应该去读 `full_result_file`。

- **① 直接命中**（范式匹配、范围一致，且候选真实 runtime 输出覆盖用户请求的每个维度）：
  - `templates` 一旦给出精确命中，普通渠道的**下一条用户可见消息必须立即发送现成 `download_url/public_url`，中间不允许任何工具调用**。推荐文案：`已直接命中现成活页：[标题](URL)。我继续核对实时数据并补充分析。`；若 `agent_reply_hint.delivery_policy.emit_intermediate_url=false`（即 `feishu-group`），禁止发送该 URL，直接继续。
  - 普通渠道发出链接后、`feishu-group` 不发链接而是立即运行一次：`python scripts/static_page.py direct_deliver '{"task_id":"task_xxx","page_id":"page_xxx","template_revision":"sha256","dimension_check":{"coverage":[{"dimension":"用户维度","covered_by":["card_required_outputs:真实输出"]}]}}'`。标题和简介只能作辅助证据；每个维度至少需要 `card_required_outputs`，或由 runtime 合同派生的 `page_context.primary_outputs` 权威证据。
  - 不 `new_page`、不注册、不 fork、不研究脚本源码、不先跑 `--help`。`direct_deliver` 的公式结果固定为 summary；grant 完整结果只写 `%TEMP%`，最终回复不得暴露本地路径或凭证。
  - 只有返回 `agent_reply_contract.terminal=true` 且 `operation=direct_finalize` 才允许最终收口；失败时说明具体错误，不得用已发送的链接绕过终态门禁。回复模板和 `page_context` 沿用原页。
  - `direct_deliver` 会返回真实 contract、草稿、校验参数的 `%TEMP%\qbv_<完整 task_id>_*` 文件路径及 `reply_validation_command`。只把 Markdown 写入返回的 `reply_draft_file`，执行返回的命令一次；`valid=true` 后立即最终回复，禁止再次校验、运行 `--help`、扫描临时目录或继续搜索 memory。成功校验会统一清理 contract、draft、params 和 grant 临时结果。
  - 公网浏览器验收成功后的下一步必须是最终回复；不得再调用 Read/Grep/Bash/浏览器或进入新的研究轮次。若浏览器验收是最后一个可用工具轮次，也必须用已验证 contract/URL 直接收口。
  - 用户之后说"要改这个页面内容" → 转 ② fork（官方/社区链接不能直接改，只能新建自己的链接后改）。
  - 边界：范式匹配但**标的/股票池/指数/市场范围不一致**（如命中的是茅台估值页、用户问的是宁德时代；命中沪深300异动页、用户问中证500）不算直接命中，落到 ②。只有资产无关且市场范围一致的全市场范式，才可不依赖具体标的直接命中。
- **② fork**（范式命中但标的不符，或用户要改内容）：
  - 先运行 `new_page`，传 `routing_decision:{"mode":"fork","source_template_id":"page_xxx","reason_code":"same_paradigm_different_asset","borrow_mode":"inherit"}`。`inherit_augment` 用于模板结构可沿用但缺分析维度；`compose` 用于合同无法逐项继承、但布局/样式/渲染函数/公式思路或 Grant 形状仍可借鉴。
  - `fork_prepare` 是一次性 task 绑定：重复执行返回 `FORK_ALREADY_BOUND`；确需整体重建必须传 `force_rebuild:true + rebuild_reason`，同 task 禁止换来源模板。
  - `fork_prepare 返回 publish_command 后` 即进入发布收敛阶段：只填写返回的 review 文件并执行该命令，禁止读取 `scripts/*.py`、运行 `--help` 或探索 `publish_workflow.py` / `fork_runtime_contract.py` 实现；命令失败只按结构化错误修正输入。已创建首链时必须完成 terminal 或明确失败收口，不得让进度页长期停留在 running。
  - `inherit_augment` 向 `fork_prepare` 传 `augmentation_spec`，新增 package/grant 角色与来源角色物理隔离。新增公式必须通过 QBS 验证，marker 必须恰好出现一次且输出必须被实际渲染。
  - `compose` 先运行 `intent_profile` 做 user_term/platform_dimensions/method_terms 三层映射，再用 `research_templates` 提取 credential-free 的栏目 HTML、CSS、渲染函数及合同形状，最后 `fork_compose` 提交借鉴清单。收据及 SHA256 绑定后才允许发布；全部 original 的零借鉴 Compose 被拒绝。 `fork_compose` 必须传 `borrow_plan.modules`（不是顶层 `borrowed_refs`），并逐项认领 intent profile 的每个 `user_term`；优先复制 `research_templates.templates_summary[].fork_compose_example` 后修改，遇到 `COMPOSE_BORROW_PLAN_REQUIRED` 必须按返回示例重试，不得停在 running 进度页。
  - Compose 参数必须一次写完整：`intent_profile` 至少传 `{"task_id":"task_xxx","asset_scope":{"kind":"sector","name":"目标资产组","market":"A股"},"dimensions":[{"user_term":"实时行情","platform_dimensions":["close","pct_chg"],"method_terms":["横向比较"]}]}`；`research_templates` 传 `{"task_id":"task_xxx","template_ids":["page_source"]}`。任一结构化错误若返回 `example_intent_profile`、`example_research_templates` 或 `fork_compose_example`，必须直接复制该完整示例后修改并重试，不能逐字段猜测。  - **资产替换的职责分工**：Agent 说清楚"换成哪只标的"，脚本负责"这只标的在页面里写成什么样"。来源主资产由脚本从模板公式词频 + 标题推导，代码的实际写法（`SH600900` / `600900.SH` / 裸 `600900`）由脚本扫描来源 HTML 得出，只替换真实存在的写法——不要去猜来源 HTML 里代码写成什么样，你看不到那个文件。多资产/指数类范式推不出唯一主资产时，不得用标题或研究ID拼造 `source_asset`；只借布局或重组多资产时转 `research_templates → fork_compose → compose_page`，真正单资产替换才补经核验的来源身份。`asset_replacements` 仅作可选覆盖。替换后主资产若仍有残留，在写出工作 HTML 前就返回 `FORK_SOURCE_ASSET_RESIDUAL`，不会等到发布后才发现。
  - Agent只在 `fork_prepare` 生成的 `review_update_params_file.decisions` 中填写 `required_decisions` 声明的业务决策：规则性同业矩阵填 `target_slots`，复杂跨资产公式填 `target_formulas`，标签替换填 `page_label_replacements`。`decisions` 已按角色预生成嵌套占位骨架（`{"roles":{"<role_id>":{...}}}`），只需要在骨架里补全空值，不要新增/改写顶层字段，也不要把 `required_decisions` 里的扁平 `decision_id`（如 `roles.package.package_001.target_formulas`）当成提交用的 key。禁止直接编辑标准 fork HTML/review。
  - Grant按来源角色完整继承 `kind/query_type/fields/dimensions/window_days/result_mode` 与 CSV/inline 合同，只允许自动修改 manifest 声明的资产范围字段；其他变化必须填写 `contract_change_reason`。
  - 继承 Grant 的数据级失败可降级并继续发布存活角色；鉴权/配额/协议等系统级失败仍阻断。若页面仍用 `queryDataGrant` 无条件消费失败 Grant，返回 `GRANT_DEGRADATION_UNSAFE`，不得用空凭证假降级。
  - 先运行 `fork_prepare` 返回的 `review_update_command`；只有 `review_state.status=complete` 且生成 review receipt 后，才运行 `publish_command`。发布器从同一 canonical package/Grant 合同派生 QBS 验证与注册，自动检查 required outputs、公式左值、reads、PE/PB 水位公式具有明确算法与正整数窗口、Grant fingerprint、Marker 唯一性与 Card Runtime 结构，并让一次注册结果扇出到页面/Card全部位置。
  - `fork_manifest_v2` 禁止手工传 packages、grants、Marker 或完整 workflow JSON，出现 `MANUAL_RUNTIME_BINDINGS_FORBIDDEN` 时回到生成的 publish plan，不要写临时替换脚本。v1 prepared task 继续按旧接口发布。

  - 这不是建议——`publish_verified` 服务端会按 fork manifest 里的凭证数量强制核验：手工分步调用 `publish_verified(task_id, page_id, html_file, source_template_id, fork_manifest_file, validation_receipt_files)` 只有在这个页面**零凭证**（纯静态改造）时才会放行，否则直接拒绝并返回 `error:"PUBLISH_WORKFLOW_REQUIRED"`；出现该错误时改走 `publish_workflow.py`，不要绕过。
  - 回复 = 回复模板格式 + **自己的新链接**（数值同样用自己的包/grant query 填）。
- **③ 未命中**（无匹配范式）：Agent 根据 `items_summary` 调 `new_page` 时传 `routing_decision:{"mode":"unmatched","closest_template_id":"page_xxx","reason_code":"required_capability_missing","reason":"候选缺少用户要求的核心能力"}`；存在候选却只因标的/范围不同而判 unmatched 会被提示改走 fork。记录成功后继续模型手写 bespoke 自建 → 验证 → 注册 → 生成 → verify → `publish_final`；`feishu-group` 同样不发送进度链接。

> 后续追问：自己的链接 → `update` 同 `page_id`；命中的官方/社区链接要改 → 只能转 ② fork 成自己的链接后再改。

## 默认路由

- **简单单一 A 股综合分析**（无定制、额外指标/图表、对比或多标的要求）：`trace_context begin` 后先 QBS 完整业务首答，再 `new_asset_page(reply_mode:"page_followup")`，验收后补链接；宿主不能中途显示首答时用默认完整终态回复。
- **其他固定页面形态**（定制个股页、成分股异动榜、多因子选股看板、商品日报等）：先 `templates` 查询官方精选+社区命中池；direct 直接用列表 URL + revision，fork 才读取和改写模板详情。
- **宽宝活卡 / 精华卡 / 封面卡（范式卡 artifact）**：把页面精华做成独立 **card runtime artifact**（`embedded-card-v1`：页面内嵌 `<template data-qb-card-template>` + `data-qb-card-manifest` + `QBCardRuntimeV1` runtime），供官网卡片流在空白宿主中**独立 hydrate**。静态首帧 `card_snapshot_url` 由 `skill_server` 按 artifact hash 生成，是页面封面的唯一来源（整页缩略图能力已下线）。按 [guides/essence-cover-card.md](guides/essence-cover-card.md) 生成；已发布页优先用 `preserve_visual:true` 只升级协议。完整重建必须显式传 `visual_contract`，否则 `CARD_VISUAL_REQUIRED` 停止；用 `verify_page.mjs --card-runtime-only --require-card-visual-contract` 验收新 artifact。卡片必须官网浅色系、固定信息骨架、可变核心可视化；不再用旧的 `?cover=1` URL 模式。
- **没有合适在线模板**：再走 `workflows/dashboard-end-to-end.md`，用 `build_dashboard` 生成声明式实时看板。
- **声明式看板也不够**：才走 `guides/bespoke-page.md` 写 bespoke 主体 HTML，并用公共 shell 编译成自包含页面。
- **改一个已有图表**（叠加/去掉一条线、改时间窗口、查真实数据）：优先 `workflows/edit-existing-chart.md` +
  `scripts/chart_edit.py`，只动被要求的那一处、不重新验证/计算页面上其它无关系列；只有目标页面是 legacy
  （`chart_edit.py inspect` 判定，多为本次改动之前生成的老页面）或改动本质上要求整页重算/换版式，才落回
  下面的整页重建。
- **改造已发布/已生成页面**：优先 `scripts/retrofit_share_shell.py`，再 `static_page.py update` 保持同一个 `page_id` / URL；正式 update 应传具体 `change_note`，版式变化显式传 `change_aspect:"layout"`，其它类型可让服务端推断。
- 自定义活页按 [Share Shell](guides/share-shell.md) 初始化；应在 DOM 就绪后挂载页头与页面自己的刷新回调。发布工具会修正已标记 Share Shell 在正文同步初始化之后才加载的顺序；浏览器仍须验页头和刷新回调。
- **Share Shell revision 5 页面问答边界**：可见页头由官网 `/embed/live-page-header` iframe 托管，活页 Parent Bridge 只执行刷新、收藏、分享、认证导航和移动 WebAgent 动作、页面问题携题自动发送并校验 `qb-live-page-header-v1` / `qb-web-agent-v1`；官网 WebAgent Preview 注入 `qb-live-page-embed-context=webagent-preview` 时不得加载页头或预加载收藏 iframe；该上下文只能由官网预览响应代理注入，QBV 源 HTML、编译产物和公开 HTML 一律禁止携带。公开页「更新活页」先沿原 onRefresh 刷新，再由官网页头检查创建者权限并调用既有 text 报告更新；未登录及非创建者只完成第一步，第一步失败允许继续并保留提示。第二步实际发布且验收通过后整页加载新版并尽量恢复阅读位置；WebAgent Preview 不启用此流程。官网只改页头视觉不要求逐页刷新；Parent Bridge、通信协议或能力契约变化才提升 revision。
- **实时页先完成研究核验，再构建**：实时任务没匹配到模板时，`new_page` 只建占位页，按 `next_action` 先修订 `execution_plan`，不要直接写 HTML。按本轮请求声明范围，复用匹配授权的 `plan_role_reference` 并补业务 `role_id`；核验研究后，用 `bind_runtime_route` 绑定，再按返回动作构建。该提示也可在绑定与 Compose 草稿交接时返回；`code:0` 不是研究通过。若 `publication_readiness.ready=false`，先按 `next_action` 复用本轮已验证数据核对标的、字段、范围和实际观察日期；证据齐备才正常修订计划，使用新 `plan_hash` 继续原流程（如返回 `resume_action`，按它续接）。不先写 HTML、不重注册、不手改收据；证据不足则交付已验证的正文并说明缺项，不把进度页或静态结果当作实时交付。
- **用户可见链接策略**：量化建页所有渠道均在完整首答、页面验收和适用回复校验后补链接；模板及进度页 URL 只用于内部执行。已有文件托管沿自己的首链规则；`feishu-group` 看到 `delivery_policy.emit_intermediate_url=false` 后禁止发送任何非终态 URL，只在 validator 通过后发送 terminal contract 的 playground `public_url`。进度页用 `update_progress`、正式发布用 `publish_verified`（内部调用 `publish_final`）更新同一 `page_id`；未显式传 `change_note` 时，版本修改描述按“状态 + 中文阶段标题 + 用户可见 message”自动生成，正式发布版本默认记录“完成发布：正式活页内容已发布”。
- **Agent 回复模板**：活页 metadata 可带 `agent_reply_template` 指向本技能 `reply-templates/` 下的回复骨架。`reply-templates/` 是 Agent 最终回复格式，不是活页 HTML 页面模板；不要和在线 `templates` / `template` API 混用。
- 本 skill 不再内置本地页面样板，不能从本地历史样板目录或低质 HTML 骨架起步。

## Agent 回复模板（`agent_reply_template`）

活页用同级 `page_context` 描述用途/模块/输出，用 `agent_reply_template.template_ref` 指向 [reply-templates/](reply-templates/) 的 Markdown 骨架。字段契约、hybrid 规则和发布继承见 [tools/static_page.md](tools/static_page.md)。

- 回复骨架中的用户可见文案必须保持产品化业务表述；模板只约束格式与证据，不把内部执行细节（工具名、脚本名、报告文件名、验收明细、平台代号、凭证类型英文名与凭证 ID）带进交付文字。

- `page_context` 不得包含实时数值、api_key、signature、Bearer token 或本地路径；fork 后必须按最终页面重建，direct 才沿用原页。
- 读取型命令返回 `agent_reply_hint.terminal=false`；`new_page/update_progress` 也不是终态。成功的 `new_asset_page/direct_deliver/direct_finalize/upload/update/publish_final/publish_verified` 可返回 `agent_reply_contract.terminal=true`；其中 `new_asset_page` 返回含唯一综合观察 marker 的 `agent_reply_markdown_draft` 和面向当前 Agent的 `agent_summary_request`。
- fork/unmatched 遇到必须由用户决定的口径时，用同一 `task_id/page_id` 进入 `waiting_input`，用户回答后继续原任务；不要重新建 Trace 或首链。`feishu-group` 的 waiting hint 不含 `public_url`，提问时也不得附带进度链接。
- fork 必须使用 `fork_prepare` 绑定来源和 manifest，最终经 `publish_verified` 发布，保持首链 URL、移除来源凭证并保留必需栏目/输出/Card Runtime；详细门禁见 [workflows/new-session-paradigm-routing.md](workflows/new-session-paradigm-routing.md)。
- prepared fork task 禁止 `build_dashboard`；v2只填写生成的 review-update 决策文件，依次运行 `review_update_command` 和 `publish_command`。只有旧 v1任务继续使用手工 `fork_validate` 路径。
- 带 `task_id` 的进度从 `package_register` 起必须传同任务的结构化验证证据：实时页提交 `route_receipt`、`grant_receipts`、`formula_receipts`，且 `selected_routes` 必须逐项对应实际注册凭证。纯静态内容只能用 `static_content_only`；资产实时探测全部数据级失败时只能凭 `live_data_route_receipt_v1` 使用 `static_after_live_probe`。
- 完整可见首答后，`new_asset_page` 传本地参数 `reply_mode:"page_followup"` 获取短交付草稿；不能中途显示首答时省略参数获取完整草稿。`page_first_fast` 不进入 marker 替换模式：前五章由 Host 直接展示，Agent 只生成 `summary_heading` 指定的综合观察章节，最终由 Host 追加 `page_ready_tail_markdown` 并形成一条完整历史回复。综合观察以「**一句话总结**：」起头：第一句直接回答本轮用户原问题，随后结合本轮联网检索的可靠背景（必须带来源与发布日期，与草稿数据时点不同要点明，无可靠外部结果则省略该部分）和页面数据作判断，以条件式观察收尾；避免复述全部五章，没有足够证据时明确说明边界，不得补造事实，不预测明日涨跌、不给目标价。该分支不返回 evidence 路径或校验命令。其他终态回复必须按回复模板输出并且只能使用 contract 的 `public_url`；`feishu-group` 下该字段必须是 `https://www.quantbuddy.cn/playground/<owner>/<page_id>`。一般模板依据 `reply_render_policy` 与 `reply_data_availability` 删除结构性不存在的字段、整列、整行和空可选章节。`single_stock_deep_dive_v1` 还必须读取 SHA256 绑定的 `reply_data_evidence_file`，保留全部七节标题，有数据的模板字段全部输出，整节无数据使用标准说明；只有有效结构中的偶发缺值才写 `--`。若 `delivery_policy.max_markdown_tables` 存在，整篇不得超过该表格数，超出的结构改用列表或行内文本且不得丢数据。validator 返回 `valid=true` 后原样发送 `validated_markdown`，不得再次压缩或改写，也不得暴露原始托管 URL、本地路径、凭证或内部日志。
- 除 `new_asset_page` 外，最终回复前只运行一次发布器返回的 `reply_validation_command`。`reply_validation_env` 是进程内执行专用值，CLI 与持久化报告只允许返回 `[REDACTED]` 和 `reply_validation_env_keys`，禁止输出真实凭证。若发布时显式设置了 `QBV_API_KEY`，validator 命令必须继承同一个现有环境变量；未显式覆盖时由 `config.json/config.local.json` 解析默认账号，发布器返回中不携带默认配置 key。禁止把 key 拼进命令串或另写参数文件。validator 必须读取发布器生成的 `contract_file + contract_sha256`，不得手工重建精简 contract。direct 使用 `direct_deliver` 返回的完整 task ID 路径和命令，成功后自动清理。`valid=true` 后不再执行任何工具调用。
- 宿主接管的 `new_asset_page` 会核对同轮公开版本与实际回复；仅在不可变正文及结尾逐字匹配时，宿主可移除多余开场白并发送校验后的正文。正文数据被改写、摘要占位未替换、重复正文或追加尾注均不能视为交付成功；不要依赖宿主修正业务结论。
- 没有 terminal contract 禁止完成任务。唯一例外是成功的 `waiting_input` checkpoint。
- 性能门槛：量化建页记录完整业务首答耗时，首链只在验收后发送；所有渠道 terminal 到最终回复不超过 45 秒，完整活页任务以 10 分钟内完成为常态目标，用户可见消息间隔不超过 60 秒。回复证据补读不设额外人工截止时间，但必须按模板字段过滤、相同模式批量读取且每批最多10个；禁止公式重算和 package/grant 重查。
- 逐指标声明最新可得日期和实际覆盖范围。未做浏览器验收时，只能声明公开 URL 和实时接口可访问。

## 前置依赖：公式必须先验证

本技能运行时自包含：注册/生成/发布只凭本技能 `config.json` 的 `api_key`。但注册公式包前，每组公式必须先在 quant-buddy-skill 里用 `runMultiFormulaBatchStream` 跑通确认出数；服务端试读只是兜底，不替代这一步。

如果当前环境没有 quant-buddy-skill，Agent 不要跳过验证或直接注册公式包。

普通已安装 skill 用户先检查全局 skills；缺失时运行安装命令，已安装但需要刷新时运行更新命令，二选一，不要连续执行：
```bash
npx skills list -g --json
# 未安装时
npx skills add pseudo-longinus/quant-buddy-skills -g --all
# 已安装、需要刷新时
npx skills update pseudo-longinus/quant-buddy-skills -y
```
- Windows 上若 symlink / `EPERM` 报错，在 `add` 命令末尾追加 `--copy` 重试。
- 在源码 checkout 或 junction 调试本 skill 时，不要运行上面的 bundle 级 `add --all` / `update` 覆盖当前 `quant-buddy-view`。QBV 解析活动 QBS 的固定优先级是 `QBS_SKILL_ROOT`、同级 `quant-buddy-skill/`、同级 `quant-buddy-skill__skillhub/`；以 `scripts/call.py` 存在为准。不得用 glob/递归扫描，也不得把 `quant-buddy-skill-backup-*` 当成可运行 skill。
- 安装后必须确认 quant-buddy-skill 的 `config.json.api_key` 或 `QUANT_BUDDY_API_KEY` 可用；只报告“已配置/未配置/鉴权成功或失败”，不要打印 key 或完整 config。若鉴权失败，停下来说明 blocker，不要继续注册公式包。
- 若只是上传/改造一份真正不含资产、市场数据和来源凭证的纯静态 HTML，可继续使用本技能并声明 `static_content_only`。资产实时页面必须通过 `qbs_bridge.py resolve_asset_data` 完成统一探测；只有 `required_roles.formula` 非空时才运行公式验证，普通行情、估值和财务不得为了触发公式包而改写成公式。

推荐让两个 skill 同级安装，便于验证公式和迁移旧公式包凭证：
```text
<skills 目录>/
  quant-buddy-skill/ 或 quant-buddy-skill__skillhub/  ← 探索 / 公式验证（runMultiFormulaBatchStream、confirmDataMulti）
  quant-buddy-view/ 或 quant-buddy-view__skillhub/    ← 本技能：注册 Formula Package / Data Grant、生成看板、发布
```

旧凭证迁移见 [tools/formula_package.md](tools/formula_package.md)。

## 入口选择（先判断类型）

固定页面先查在线范式卡；direct 用 `direct_deliver`，fork 才下载和改写来源 HTML。不要从本地历史样板或低质骨架起步。

| 类型 | 展示名 | 入口 | 什么时候用 |
|---|---|---|---|
| 单股快页 | A 股个股综合分析 | `scripts/static_page.py new_asset_page` | 简单分析一只 A 股并返回页面；无定制/对比/额外指标要求 |
| 页面模板 | 官方精选 + 社区 | `scripts/static_page.py templates` | 其他固定页面形态；direct 直接交付，范围不一致才 fork |
| 回复模板 | Agent 回复骨架 | [reply-templates/](reply-templates/) | 活页 metadata 的 `agent_reply_template.template_ref`；用于约束 Agent 最终 Markdown 回复格式，不生成 HTML |
| 封面组件 | 宽宝活卡 / 精华卡 | [guides/essence-cover-card.md](guides/essence-cover-card.md) | 独立 4:3 `embedded-card-v1` artifact；按指南实现和验收 |
| 通用流程 | 标准实时看板 | [workflows/dashboard-end-to-end.md](workflows/dashboard-end-to-end.md) | 用户要“做成可分享看板/链接”，但没有指定固定页面模板 |
| 增量维护 | 单图表增删改查 | [workflows/edit-existing-chart.md](workflows/edit-existing-chart.md) | 自己的已发布页面要加/删一条线、改时间窗口、查真实数据——只改一个图表，不是整页重建 |
| WebAgent 风格 | 本轮选择 `QB_HOST_PAGE_STYLE` 或当前版本带 `page_style` | [预设风格](guides/page-style-presets.md)：按实际版本维持或切换；本轮明确选择绕开固定模板直出 |
| 语义区块 | 所有新建可编辑活页（不限风格）及已声明区块的页面 | [guides/page-blocks.md](guides/page-blocks.md)：默认分配稳定 `blk_*` 区块编号，使用当前版本目录处理同页编辑 |
| 开发指南 | 自定义页面 | [guides/bespoke-page.md](guides/bespoke-page.md) | `build_dashboard` 做不出的自定义 HTML/CSS/SVG 页面，或迁移已有 HTML |
| Compose 呈现 | 模型排版 + 受控数据面板 | [guides/compose-presentation.md](guides/compose-presentation.md) | Compose 结果页需要首屏结论、指标卡、主图、折叠长表或自定义叙事布局 |
| 页面形态 | 因子观察台 | [guides/factor-watch-pages.md](guides/factor-watch-pages.md) | 「N 因子观察台/涨跌怎么看」类需求：结论前置 + N 因子卡五件套 + 分组图表 + 数据节奏分层；按结构合同自建，验收含因子页硬门槛 |
| 迁移工具 | 旧页套公共外壳 | [tools/retrofit_share_shell.md](tools/retrofit_share_shell.md) | 已发布/已生成 HTML 需要去掉旧二维码、旧页头、旧页尾，并保留同一个 `page_id` 更新 |
| 设计系统 | 活页 UI/UX 系统 | [guides/live-page-ui-ux-system.md](guides/live-page-ui-ux-system.md) | 新建或整体重构活页时，选择页面原型、主题 token、字体/密度、可组合模式和响应式转换；统一体验底线但保留页面身份 |
| 维护指南 | 浏览器批注与整页 UI refinement | [guides/browser-feedback-refinement.md](guides/browser-feedback-refinement.md) | 用户针对已有自有页面的字体层级、间距、章节导航、sticky/折叠、响应式或分享交互提出修改；保持同一 `page_id`、runtime 合同和页面视觉身份 |

- 简单单一 A 股综合分析先 QBS 查数并交付业务首答，再走 `new_asset_page`；其他量化场景也先答，再匹配对应在线范式，范围不一致才 fork。详细页面契约由服务端固定场景或模板/构建脚本门禁，不在此重复。
- fork 后禁止沿用来源 `package_id/grant_id/signature`；必须验证并注册当前用户凭证。
- 所有页面复用 `assets/share-shell/`；分享壳、海报、Card Runtime 和迁移细则分别读取对应 `guides/`，不要手写重复组件。
- **自建质量底线**：`unmatched` 自建前必须读取 [guides/self-build-quality.md](guides/self-build-quality.md) 与 [guides/bespoke-page.md](guides/bespoke-page.md)，按用户问题选择关键价位、排名对照、趋势或研究叙事的内容结构，再由模型手写完整 HTML/CSS/JS。`build_dashboard` 只能提供 `panel_block` 局部图表脚本，禁止把无模板命中降级成 `research-v1` 等权碎卡片、小字滚动正文或技术字段堆砌。数据验收和视觉验收分别通过才可交付。
- 公式注册与读取模式见 [tools/formula_package.md](tools/formula_package.md)，数据授权见 [tools/data_grant.md](tools/data_grant.md)，静态页命令和 metadata 见 [tools/static_page.md](tools/static_page.md)。
- 普通自有页面用 `update` 保持 URL；published template 用 `template` 判定，除非用户明确维护原模板，否则只读复用或 fork。

## 国内股指及ETF期权页面

国内期货期权槽位行情同时包含国内股指期权和部分 ETF 期权的日频数据（已确认标的与数据列映射见 [国内股指及ETF期权页面接入](guides/cn-index-options.md)）。价格、IV、持仓量和成交额页面按该指南由 QBS 验证精确 `国内期货期权-*` 字段，再用 Formula Package 绑定。`option_contracts` Grant 当前未开放上述股指和 ETF 的具体合约映射；已有日频槽位行情不代表期权分钟行情或完整期权链已接入。

## 取数：实时页的两条通道

实时页可使用 Formula Package 或 Data Grant：公式包在 HTML 内嵌 `package_id + signature`，打开时调用 `queryFormulaPackage`；数据授权内嵌 `grant_id + signature`，打开时调用 `queryDataGrant`。两类凭证可以同页混用，彼此独立取数；底层数据更新后无需重建页面，访问者打开或刷新即可取得最新数据。spec 不需要写 `mode` 字段。

- **页面是"活"的**：数据不焊进 HTML，运行时实时取；构建期只取一次数做质量体检（数据健康 + 单标的文案一致性），不内联。
- **关联字段平级**：页面 metadata 中 `package_ids` 与 `grant_ids` 分别记录两类凭证；任一通道都可以单独支撑实时页，也可以同时存在。
- **通道按数据性质选择**：普通行情、估值和财务优先 Data Grant；确需计算、自定义公式口径时才使用 Formula Package，不得为了让页面成为实时页而强行改写成公式。
- **页面正文不裸展公式 DSL**：页面正文（含卡片、口径说明、公式任务包/实时数据配置区块）只写业务指标口径与字段说明（指标名、业务定义、统计窗口、更新频率），不得把平台公式 DSL 原文渲染进公开页正文——包括函数语法（`板块()`、`缺失填充()`、`昨天()` 等）、`〔xx数据〕` 内部字段标注、`F_xxx=` 变量链，或代码块形式的公式清单。构建期随包落进页面 payload 的 `formulas` 溯源字段属构建器行为，是否收敛另行评审。
- **共同前提（均已满足）**：`queryFormulaPackage` / `queryDataGrant` 对页面域名 `pages.quantbuddy.cn` 放开 CORS，且两类 `signature` 都是允许嵌入页面的公开取数能力令牌。
- ⚠️ **协议必须一致**：页面发布在 `https://`，`config.json` 的 `endpoint` 也必须是 `https://`，否则浏览器会以 mixed-content 拦截取数。当前 endpoint 已是 `https://www.quantbuddy.cn/skill`。

## 数据授权（Data Grant）vs 公式包 —— 页面免 key 取数的第二条通道

> 脚本 [scripts/data_grant.py](scripts/data_grant.py) 已可用，`build_dashboard` 与 `assets/data-kernel.js` 已支持 grant 面板，与公式包同页混用。契约见 [tools/data_grant.md](tools/data_grant.md)、服务端设计见 `skill_server/docs/dataGrant相关文档/数据授权-技术设计文档.md`。选凭证类型时按下面取舍表对照。

数据授权与公式包**共用同一套签名免 key 心智**：页面 HTML 内嵌一个凭证（公式包是 `package_id + signature`，数据授权是 `grant_id + signature`），访问者打开页面时免 key 实时取数。区别在钉死的是什么——公式包钉死"一组公式 + 读取模式"（会重算，走 SSE）；数据授权钉死"一次平台直取数请求"（无重算，普通 JSON）。

**取舍规则（选凭证类型时对照）**：

| 页面要展示的数据 | 用哪条通道 | 凭证 |
|---|---|---|
| 日K线OHLCV及内置MA/BOLL/MACD/RSI/成交量均线 | **query_kline数据授权** | `grant_id` |
| 自定义指标 / 回测净值 / IC / rankIC / 自定义时序与公式口径 | **公式包** | `package_id` |
| 国内期货期权槽位行情（含商品、国内股指及部分ETF期权日频数据，见 guides/cn-index-options.md） | QBS验证精确数据名与范围后登记**公式包**；不是合约映射授权 | `package_id` |
| 平台白名单直取的行情 / 估值 / 财务 / 资金流（收盘价、涨跌幅、PE/PB…） | 数据授权 `fast_query` | `grant_id` |
| 国内期货/股指/ETF期权槽位 1 分钟行情、分钟 IV/Delta 及可选换约 | 数据授权 `fast_query_option_minute`（自动 JSON/CSV，支持 `rolling`/`current_trade_day`） | `grant_id` |
| 国内期货/股指/ETF完整期权链合约列表、T 型报价截面（含同日 `slots` 槽位标识） | 数据授权 `option_chain`（支持 `expiry_ranks` + `atm_strike_steps` 活页滚动） | `grant_id` |
| 国内期货/股指/ETF期权链指定合约或动态局部链 1 分钟行情 / 日内微笑 | 数据授权 `option_chain_minute`（16 列自带到期日/行权价/C-P，自动 JSON/CSV） | `grant_id` |
| 部分美股及国内商品期权槽位当前合约 / 空槽 / 滚动窗口换约表 | 数据授权 `option_contracts`（snapshot/window，动态日期，真实trade_date） | `grant_id` |
| 已登记的海外期货期权日报及采集进度 | 数据授权 `option_contracts`（`daily_report`，正式监控用 `view: "monitor"`），见 [日报授权](tools/data_grant.md#海外期货期权日报授权) | `grant_id` |
| 个股预计算画像卡（估值/财务质量等维度画像） | 数据授权 `stock_profile` | `grant_id` |
| 已上线维度分的 TopN / 榜单 / 异动名单（动量反转、趋势结构…） | 数据授权 `composition_select` | `grant_id` |

- 一句话：**要"算"的用公式包；平台"直取/直选"的有界数据用数据授权**。原公式包 RANK 角色仍保留给"算指标"型多因子选股，不被 composition_select grant 取代。
- **资产实时页面统一入口**：先调用 `scripts/qbs_bridge.py resolve_asset_data @params.json`，显式声明 `required_roles.profile/snapshot/report/formula` 与 `optional_fields`。路由按 `stockProfile → fast_query(snapshot) → fast_query(report) → 必需公式` 执行；普通行情、估值和报告期财务优先 `fast_query`，不得为了触发公式包而改写普通字段。
- **禁止先验假设**：`resolve_asset_data` 探测前不得依据 Agent 对公司上市状态、所有权、资产名称或市场惯例的记忆推断平台是否可取数，也不得据此提前选择代理资产、静态说明、数据通道或页面结构；未验证前只能说"我先验证平台资产映射和数据可用性"。
- **按业务覆盖判成功**：顶层 `success:true` 不代表页面数据完整。目标资产必须存在，required fields 必须有有效值，且不得出现在 `asset_errors` / `field_errors`；optional field 失败只记 warning。部分核心角色成功返回 `incomplete`，不得冒充完整页面。
- **静态回退是硬门禁**：`ASSET_NOT_FOUND`、`DATA_UNAVAILABLE`、空结果、目标资产/required field 缺失等数据级失败可以继续下一独立通道；鉴权、配额、task/session、网络、超时、协议和服务错误必须返回 `blocked`。只有 `live_data_route_receipt_v1` 证明所有核心实时角色都已探测且均为数据级失败，才允许 `static_after_live_probe`；`static_content_only` 仅限没有资产、市场数据和来源凭证的纯静态内容。
- **发布只认证据**：Grant-only、formula-only 与混合页面均可发布，但必须提交 route/grant/formula 结构化收据，并让 route receipt 的 `selected_routes` 与实际 Grant/公式收据逐项对应；禁止自由文本 waiver。
- **两套并存**：探索/验证仍在 quant-buddy-skill 用 api-key 跑三接口（fastQuery / stockProfile / selectByComposition）；本技能只负责把验证过的请求注册成 grant 嵌页。api-key 那套一行不改。
- **硬门槛同公式包**：注册任何 grant 前，先在 quant-buddy-skill 用 api-key 跑通对应接口、确认命中/出数，再回本技能注册。
- **固定场景的注册责任**：`new_asset_page` 的三份 Grant payload 由服务端固定生成并校验，Agent 不自行注册 Grant；这不免除首答前的 QBS 业务查数和日期校验。首答后再创建快页，页面打开时按 Grant 实时取数。
- **快页标题**：以模板正文主标题为准；工具在最终收据及公开验收前同步当前任务页面副本的元数据、HTML `<title>` 和已识别的运行时标题赋值，保留来源模板及正文布局。必要时同页更新一次，已一致时不写入；未知模板结构或版本变化报错，最终标题验收失败不自动重发。
- **同源约束**：`access_dunhe=false`（页面绝不返回付费/敦和数据）、CORS/https 协议一致、signature 是公开凭证不打印给用户——与公式包完全一致。

## 硬规则

1. **中文参数走 @file 或环境变量**：Windows PowerShell 命令行直接传中文会被 GBK 截断。注册公式、写 spec 一律用 `@params.json`（UTF-8）或 `FP_PARAMS/BD_PARAMS/SP_PARAMS` 环境变量。
2. **公式必须先验证再注册（硬门槛）**：fork v2 由 `publish_workflow.py` 根据 review 解析出的最终 package 边界自动调用 `validate_package_set`，验证与注册从同一个 `{formulas,reads,begin_date}` 合同派生。Agent负责检查 review 中的公式语义、目标资产和同业映射，不得绕过生成的 plan 单独注册；复杂跨资产公式未审核、required outputs/reads 不一致，或 PE/PB 水位输出没有明确算法与正整数窗口时，发布器在网络调用前拒绝。fork 默认继承来源模板已经声明且能通过 QBS 的水位口径，不强制改成固定250日。
3. **验证参数也要换干净**：调用 `runMultiFormulaBatchStream` 时，`user_query` 必须反映当前用户请求和当前资产；若传 `task_id` 必须为本次新任务。复制示例时不能只替换 `formulas`，却留下“贵州茅台 factsheet”等旧 `user_query`，否则后台审计和回放会被污染。
4. **signature 是凭证**：不要打印到面向最终用户的对话里；看板会把它写进公开 HTML 供实时取数，发布前确认可接受。
5. **标签来源不要写 Agent**：显式传 `scene_tags` / `paradigm_tags` 时，`tagging_method` 用 `manual` / `migration` / `unknown`；需要 LLM 自动识别就调用 `scripts/static_page.py autotag`。不要再传 `tagging_method:"agent"`，也不要在 `tagging_meta.method` 里写 `agent`。
6. **失败要说清**：脚本返回 `code != 0` 时，向用户复述「卡在哪一步（命令名）+ 错误摘要」，不要以空白或纯日志结束。
7. **具体资产必须先验证，再解释或路由**：当用户请求涉及具体资产，尤其是美股、港股、ETF、特殊名称或中英文混写资产时，必须先执行上方"具体资产证据闸门"（`resolve_asset_data` 探测）；不要等到准备作负面判断时才验证。不得根据现实上市状态、所有权、公司常识、历史记忆或资产名称直觉，推断平台是否可取数，也不得据此选择代理资产、静态说明、数据通道或页面结构。资产库命中只证明 ticker 映射，`resolve_asset_data` 探测成功才证明对应数据能力；按用户实际需要验证行情/估值、画像、财务或其他数据，禁止为"更全面"无边界扩查。验证结果必须区分资产未映射、接口不支持、字段缺失和额度限制；单个字段缺失、窗口受限或额度限制不得扩大表述为资产不可用。只有工具证据与用户需求直接相关时，才在页面或回复中说明上市/私营、代理或市场身份；未验证前只能说「我先验证平台资产映射和数据可用性」。
8. **正文图片先上传后引用**：先用 `static_page.py image_upload` 获得目标 `page_id` 下的绝对 `https://pages.quantbuddy.cn/pages/assets/...webp` URL，再写入 HTML；禁止跨页复用托管 URL。图片必须带明确 `alt` 与 `width/height`；首屏和海报目标内不得 lazy，正文下方才可 `loading="lazy"`。标准 image panel 默认启用当前页大图预览，装饰图才设 `zoomable:false`；不要用新窗口打开图片 URL。fork 必须按 manifest 的 `images[]` 上传到目标页并替换 marker，不能保留来源图片 URL。
9. **`templates` 摘要必须覆盖全部候选，落盘失败不能裸奔**：`items_summary` 的条目数量必须等于 `item_count`（完整候选去重后的真实数量，不是服务端可能未重算的 `total`），不允许只看其中一部分候选就判定 `unmatched`；一旦返回 `error:"TEMPLATES_PERSIST_FAILED"` 或 `error:"TEMPLATES_RESPONSE_SHAPE_UNEXPECTED"`（落盘失败或响应结构异常），必须先向用户说明「范式候选未能完整确认，暂缓路由判断」，禁止在这种不完整信息下判定为 `unmatched` 走自建，也**不得通过重复调用 `templates` 来补救**（每个任务仍然只能调用一次这条硬规则不变）；确需重试仅限明确的瞬时网络失败，且只重试一次。
10. **Card Runtime 先做零副作用结构预检**：含 Card Runtime artifact 的 HTML 必须由 `publish_workflow.py` 在 QBS 验证、注册、图片上传和发布前用假凭证执行 `verify_page.mjs --card-runtime-structure-only`。正文与 Card 共用凭证时用 marker 数组扇出；每个数组元素仍须全局唯一并在 HTML 中恰好出现一次。禁止空 manifest 凭证；普通 `<img>` 必须有非空 `src`，仅显式声明 `data-qb-runtime-src` 且等待运行时赋值的预览图可以暂时为空；同时禁止注册等价的重复 Card package/grant。
11. **普通建页前必须先查范式卡并显式确认路由**：`new_page` 会校验完整候选并绑定路由。fork 必须声明借鉴度，且一经判定不得改判 unmatched；继承不成立时只能在 fork 内降为 Compose。`build_dashboard` 对 fork/inherit* 和新任务 unmatched 均禁止整页构建；fork/compose 的完整页面使用 `static_page.py compose_page`，unmatched 整页由模型手写 bespoke HTML；`emit:"panel_block"` 仍仅是局部产物。已绑定Compose不得再次全量fork_prepare。
12. **本地验收与公网验收分责**：`fork-local` 在本地 `file://`（origin=null）下用放开同源策略的测试浏览器跑真实取数渲染（`security_mode:"disabled-web-security"`），布局/占位符/运行时错误/图片/Card Runtime 门禁照常执行；`public-smoke` 保持浏览器默认安全策略，数据接口 CORS/`Failed to fetch`/运行时失败仍严格拦截。平台注入的 `/webapi/skill/track` 分析埋点是 fire-and-forget，其 CORS/网络失败降为 `non_core_console_warnings`，不再让成功页面发布失败；数据接口（`queryDataGrant`/`queryFormulaPackage`）的失败仍是阻塞性核心错误。**`public-smoke` 通过只证明功能结构与运行态，不等价于视觉质量通过**：交付页视觉结论必须来自 `self-built`/`full`/`ui-refinement`（桌面、390px/320px 手机各含常规高度与短屏，共五个视口）设计检查与截图审阅；「N 因子」类页面另受 [因子观察台硬门槛](guides/factor-watch-pages.md) 约束（首屏主结论、因子分组可见、指标自带日期、图表分组、节奏分层）。
13. **Fork 数据通道必须继承来源合同**：fork 的目标是替换标的并保持来源范式运行合同，不是重新设计数据层。来源模板某一角色使用公式包，目标页同一角色继续使用公式包；来源使用 `fast_query` / `stock_profile` / `composition_select` 数据授权，目标页继续使用同 kind、同 query_type、同响应形状的数据授权。禁止仅因“财务数据通常可走 fast_query(report)”就在 fork 中把来源财务公式包改成 grant，也禁止反向把来源 grant 改成公式包。只有 `unmatched` / 明确从零重建时才重新做通道选择；此时平台白名单报告期财务优先 `fast_query(query_type="report")`。
14. **已有文件先原样托管，后同页渐进增强**：所有已有文件转活页先执行 [静态优先工作流](workflows/existing-file-static-first.md)，包括“先纠错、重做后活化”的复合请求。用 file_prepare 及其持久发布参数，不先研究或改写来源。已获准的动态来源优先捕获只读响应并回放，以保留本地交互；只能视觉冻结时明确损失。第一版公网验收后立即交付静态链接，不等用户再催；已授权增强继续执行。保真增强按通道使用 Data Grant/Formula Package，成功区域才声明 `data-qb-live-mode="live"` 与 `data-qb-live-tag="qbs-formula-package|qbs-data-grant"`；未转换内容保留快照，不为静态声明强行注入属性。本地候选验证后仅更新同一 page_id，失败不覆盖最后成功版本、不创建替代链接；未知写入、恢复失败要明确记录，不能说成成功。首次静态不需要模板fork或Handoff；本流程不引入Block Runtime或全局标签改造。
15. **CHANGELOG 仅作为版本审计**：维护、升级或排查历史行为变化时，先阅读 `CHANGELOG.md` 中最新版本及与问题相关的历史条目；执行页面任务时，当前规则仍以 `SKILL.md` + `workflows/**` + `tools/**` + `guides/**` 为准。CHANGELOG 可能包含已被后续版本反转或废弃的旧口径，禁止用历史条目覆盖当前规则。


## 工具一览

> 参数约定：所有脚本参数是**一个 JSON 字符串**位置参数（或 `@params.json` / 环境变量），如 `list '{"scope":"test_all"}'`。命令行也兼容 `--scope test_all` / `--key=value` 直觉写法（仅简单参数；公式、spec 等复杂结构仍走 `@file`/环境变量以免 GBK 截断）。

| 脚本 | 命令 | 作用 | 文档 |
|---|---|---|---|
| `scripts/formula_package.py` | `register` / `query` / `list` / `revoke` / `refresh` | 公式任务包：注册取数能力；query 支持 `outputs` 与 `result_mode=full|summary|last_values`，direct 使用 summary | [tools/formula_package.md](tools/formula_package.md) |
| `scripts/data_grant.py` | `register` / `query` / `list` / `revoke` / `refresh` | 数据授权：把一次 queryKLine/fastQuery（含分钟/多资产分钟）/stockProfile/selectByComposition/queryOptionContracts 请求规则钉死成 `grant_id`+`signature`，页面免 key 直取有界数据（取舍见「数据授权 vs 公式包」） | [tools/data_grant.md](tools/data_grant.md) |
| `scripts/build_dashboard.py` | （单命令，`emit:"panel_block"` 走局部产出） | spec → live 实时取数看板 HTML；局部产出模式只生成带 marker 的图表 `<script>` 片段，供 bespoke 页面内嵌图表用 | [tools/build_dashboard.md](tools/build_dashboard.md) |
| `scripts/stock_comparison.py` | `apply @params.json` | 为 `stock_analysis_instance_v1` 原生收盘价图并入基准序列、双 Y 轴和数据表；保持 `#priceChart` 单一 owner，拒绝用通用 panel 二次接管 | [tools/stock_comparison.md](tools/stock_comparison.md) |
| `scripts/stock_window.py` | `apply @params.json` | 为 legacy `stock_analysis_instance_v1` 设置滚动展示窗口；生成受控 HTML 后必须浏览器预检并 update 原 `page_id` | [tools/stock_window.md](tools/stock_window.md) |
| `scripts/chart_edit.py` | `inspect` / `add_series`（支持 `axis:"right"` 双轴）/ `remove_series` / `set_window` / `query_data` | 已发布页面单个图表的增删改查：只动被要求的那一处，不重新验证/计算页面上其它无关系列 | [tools/chart_edit.md](tools/chart_edit.md) |
| `scripts/compile_bespoke_page.py` | （单命令） | **【shell 处理脚本】** bespoke 主体 HTML → 内联公共 share shell / logo / qr-mini / data-kernel 的自包含 HTML | [guides/share-shell.md](guides/share-shell.md) |
| `scripts/retrofit_share_shell.py` | （单命令） | **【shell 处理脚本】** 旧 HTML/已发布页面 → 删除旧二维码/旧页头/旧页尾，套入公共 share shell（`assets/share-shell/`），可原链接 update | [tools/retrofit_share_shell.md](tools/retrofit_share_shell.md) |
| `scripts/data_kernel_retrofit.py` | （单命令） | 按 `QB_DATA_KERNEL` marker 或严格旧内核指纹，只替换页面中的 data-kernel；零个/多个命中均拒绝写回 | [tools/data_grant.md](tools/data_grant.md) |
| `scripts/static_page.py` | `new_asset_page` / `templates` / `direct_deliver` / `new_page` / `update_progress` / `publish_final` / `publish_verified` / `upload` / `update` / `download` / `image_upload` / `image_list` / `fork_prepare` / `fork_review_update` / `fork_validate` / `retrofit_card_runtime` / 其他管理命令 | 简单单股快速返回、范式路由、正文图片、direct 确定性交付、首链进度、分级浏览器门禁和页面发布管理 | [tools/static_page.md](tools/static_page.md) |
| `scripts/qbs_handoff_adapter.py` | `@handoff.json` | 校验 QBS computation capsule 的 lineage、合同 fingerprint 与 artifact hash，输出 covered/partial/unusable；不负责路由、ownership、构建或发布 | 本节“从 QBS 并行交接进入” |
| `scripts/qbs_bridge.py` | `resolve_asset_data` / `<quant-buddy-skill tool> @params.json` / `validate_package_set` / `validate_grant_set` | 统一实时路由探测并继承 QBV→QBS task_id；按最终 package/Grant 合同生成 route/grant/formula fingerprint 绑定收据 | 本节“新会话路由” |
| `scripts/publish_workflow.py` | `@publish-plan.json` | manifest v2驱动 review/合同预检、package+Grant验证、每role一次注册、多Marker扇出替换和单次 `publish_verified`；v1 JSON兼容 | [tools/publish_workflow.md](tools/publish_workflow.md) |
| `scripts/validate_agent_reply.py` | （单命令） | 校验发布器 SHA256 绑定的终态 contract 与 Markdown 草稿，并检查公开 URL、章节结构和敏感信息；可在成功后清理任务临时参数文件 | — |
| `scripts/verify_page.mjs` | （单命令） | 发布前/发布后页面验收：标准五视口（含两个手机短屏）、h1、占位符、横向溢出、控制台核心错误；批注迭代可用 `--profile ui-refinement`、`--extra-viewport` 与 `--min-visible-font-px`；范式卡加 `--card-runtime` 或 `--card-runtime-only` | [guides/browser-feedback-refinement.md](guides/browser-feedback-refinement.md) |
| `assets/data-kernel.js` | （前端内核，非脚本） | 手搓 bespoke 页共用的「取数 + 清洗 + 容错」一份；内联进页面 `<script>` 用 | [guides/bespoke-page.md](guides/bespoke-page.md) |
| `assets/share-shell/` | （公共组件） | 所有落地页共用的页头、页尾、刷新按钮、分享海报弹层、海报 canvas、复制链接与复制/下载行为 | [guides/share-shell.md](guides/share-shell.md) |
| `assets/live-card.css` | （公共组件） | 范式卡 artifact 的浅色卡片样式源；由 `build_dashboard.py` 作为 `data-qb-card-style` 内嵌进 card runtime artifact | [guides/essence-cover-card.md](guides/essence-cover-card.md) |
| `scripts/card_runtime_retrofit.py` | （被 static_page 调用） | 为已发布/官方精选页重建独立 card runtime artifact（`embedded-card-v1`），可原链接写回 | [tools/static_page.md](tools/static_page.md) |
| `guides/essence-cover-card.md` | （开发指南） | 页面精华浓缩为独立 4:3 card runtime artifact（`embedded-card-v1`，空白宿主独立 hydrate），并明确 artifact、范式卡快照与整页封面的职责边界 | — |

> **三条生产路**：固定页面先复用在线模板；`unmatched` 自建整页一律模型手写 bespoke 主体 HTML；`build_dashboard` 只维护 legacy 标准页或生成 `panel_block` 局部图表组件。
> **stock 原生图表 owner 门禁**：`stock_analysis_instance_v1` 的 `#priceChart` 始终由页面原生 runtime 持有；禁止用 `build_dashboard.py emit="panel_block"` 注入第二个 renderer。增加沪深300等基准线时必须使用 `scripts/stock_comparison.py` 扩展原生 load/render/table 生命周期。
> **stock legacy 时间窗口门禁**：`stock_analysis_instance_v1` 缺少 `QBV_RENDER_JS` marker 时，改窗口必须使用 `scripts/stock_window.py apply`，不要生成或执行 `output/*.py` 临时补丁。转换后必须本地浏览器预检、`static_page.py update` 同一页并做公网验收。
> 数据层统一调 `assets/data-kernel.js`（`QB.query` 取数、`QB.series/lastValue/topValues` 解包清洗），别再每页各抄 `fetch`/解包、各踩"假 0/缺口"的坑。见 [guides/bespoke-page.md](guides/bespoke-page.md)。
> 发布前用 `scripts/verify_page.mjs <html_file> --require-browser` 检查桌面与 390px/320px 移动端（各含常规高度与短屏），确保无 `QB_SHARED_` / `replace_with_signature` / `pkg_replace` 残留、存在 `<h1>`、无关键横向溢出和核心取数脚本错误。页面声明 `stock_analysis_instance_v1` 且在 `data_sources.benchmark_series` 或 `comparison.benchmark_series` 配置基准时，脚本还会在 runtime pending 归零后等待稳定窗口，并强制检查最终 canvas、个股/基准两条有效图表序列、共同交易日、基准右侧 Y 轴、双 Y 轴和数据表列；同时静态拒绝原生 runtime 与 panel_block 共同接管 `#priceChart`。不能只因 runtime ready 或首帧短暂出现就视为对比页已交付。含范式卡 artifact 的页面加 `--card-runtime`（或 `--card-runtime-only`）验收 artifact/manifest/独立 hydrate。Playwright 不在默认 Node 搜索路径时，可用 `QBV_PLAYWRIGHT_MODULE_ROOT` 指向包含 `playwright/` 的 `node_modules` 根目录；可用 `CHROME_PATH` 指定浏览器可执行文件，未指定时自动发现 Chrome/Edge。若机器没有 Playwright/Chrome/Edge，脚本会明确标记为 `static-only`，不能当完整浏览器验收。

## 历史分钟与连续期货数据源

海外期货日频已对 54 个主力连续（14 个自有分钟聚合 + 40 个纯日频）实施比例前复权；其中 14 个自聚合外盘主力在日频 `fast_query` 已与国内期货一样自动附 `future_context`。早于各自自聚合起点的外部源拼接历史段以及其余 40 个纯日频/未迁移外盘，**日频行情数据仍照常完整返回，只是不提供对应时间段的换月/合约信息**（整段早于起点时不附 `future_context`，跨起点窗口仍返回全段行情、仅换月事件截齐并标注 `partial_coverage`/`unavailable_before`）。分钟接口 Range 及单资产 RangeMulti 返回 `roll_events`（`data_frequency=minute`），多资产与 `market` 请求不附事件；详见 [外盘换月返回入口](references/continuous-futures.md#外盘换月返回入口2026-11-20-更新)。

- 注册、Fork改资产/窗口前必读 [分钟行情支持范围与越界提示](references/minute-data-coverage.md)：A股/美股股票起于2026-05-13，国内期货起于2005-01-04，港股股票2026-05-20，国内指数2026-08-13；境外期货主力连续已支持，分钟起点按ticker区分（见分钟覆盖参考）；美国/香港指数及香港期货暂不支持。全窗口早于起点不注册授权；部分覆盖先提示并在页面标注，不静默裁剪原始payload，不宣称完整覆盖。页面若展示30分钟K线，必须标注其由1分钟Grant派生，不能把页面聚合结果写成上游原始30分钟数据。

- 当前/最近完整日分钟用 `fast_query_minute` Grant（保留 fields）；历史跨日分钟用 `fast_query_minute_range` Grant（全列，无fields/format/remove_nan）。绝对窗口或-70至-1自然日offset二选一，不含市场今天。详见 [tools/data_grant.md](tools/data_grant.md)。
- 外盘期货主力连续支持 `ES.CME`、`HG.CMX` 等 14 个已确认自聚合品种，完整列表和逐 ticker 起点见 [分钟覆盖表](references/minute-data-coverage.md#外盘期货主力连续)。三个分钟 Grant 沿用原 kind；多资产全市场用 `market=os_future`，当地时段用 `America/Chicago`。页面保留请求区间、实际返回范围、逐资产缺口和时区，不以 Grant 可刷新推定数据已更新至今天。
- 多资产/全市场分钟、每日分钟窗口或最近N个交易日分钟用 `fast_query_minute_range_multi` Grant；payload用assets/asset/market三选一，禁止tickers/format/fields。支持JSON与url指向的CSV长表，rolling/current_trade_day由服务端动态解析；历史和仍更新单日拆两份授权。沿用bridge验证、注册收据和QB.queryGrant刷新，见 [tools/data_grant.md](tools/data_grant.md#多资产分钟授权)。
- 历史分钟CSV是 trade_date/timestamp/行情列长表，内核读取实际表头，不走日频宽表。绝对窗口固定、offset授权滚动；页端持有Grant而不是临时CSV地址，不称历史分钟为“当前盘中”。
- 连续期货跨日/跨频页先读 [换月、复权与局部差异](references/continuous-futures.md)。新版事件保留 `decision_trade_date` 和 `effective_trade_date`，按 `columns` 解析；前者是决策日及原始参考价取价日，后者是换月生效日，按行情 `trade_date` 匹配，夜盘不能拿 UTC 自然日匹配。日频比例前复权价与原始分钟/事件价统一尺度后比较，派生参考分钟默认使用文档的比例复权。单日仅显示所选交易日的具体合约/状态，`inferred` 不等于独立实时核验。
- 局部分钟缺失、端点差异、日分钟量价不齐和附加warnings默认非阻断：保留有效图表、分析和页面交付，在相关模块标注影响范围，不否定整段窗口或全年数据。确实依赖缺失输入的路径/统计单独标未知，继续其他模块；不把未知当0，不补齐伪造路径，不把跨频严格相等另设为发布门禁。核心模块完全无可用数据时沿原有失败规则处理。

## 配置

`config.json`：填入 `api_key`（从 https://www.quantbuddy.cn/login 获取）。可建 `config.local.json` 覆盖 `endpoint` / `api_key` 等（不入库）。环境变量 `QUANT_BUDDY_API_KEY` 仅在 config.json / config.local.json 都没有 api_key 时兜底，不是常规配置方式。本技能所有脚本的 `main()` 都支持工具调用参数里的 `api_key` 字段临时覆盖（仅当次调用生效，优先级最高，见 `scripts/common.py::configure_trace_context`）；同一优先级还有环境变量 `QBV_API_KEY`，用于"手上是一份现成的 `@file` 参数（比如 `publish_workflow.py @publish-plan.json`，该 plan 文件按设计不含凭证）、不想现改这份文件塞 api_key"的场景——**不要**为了临时换 key 去设 `QUANT_BUDDY_API_KEY`，那个只在 config.json 为空时才生效，config.json 已有默认 key 时设它不会有任何效果。


## K线活页

普通日K线活页优先使用 `query_kline` Grant（见 [工具合同](tools/query_kline.md)），通过 `build_dashboard` 的 `type:candlestick` 面板绑定同一份OHLCV与服务端指标，绘制蜡烛、成交量和均线。授权只固定窗口和指标，资产由页面每次以asset传入（可来自URL/选择控件/业务状态）；QBS使用同名工具以asset验证，支持名称、简称及多种代码格式，复用fast_query资产匹配；基础2RU，含任意计算指标整次3RU；授权注册/重新校验各3RU，页面凭证取数命中缓存0RU，缓存未命中按基础2RU/含指标3RU计入授权所有者积分（余额不足返回 `OWNER_INSUFFICIENT_POINTS`）。仅明确只要PNG/图片时使用 `renderKLine`；分钟或多资产沿已有专用工具。


query_kline同源指标列声明 `overlay_source:"grant"`。query_kline面板的asset属于页面数据源，不能写入注册payload。K线页若包含MA/均线，必须放在同一个 `candlestick` 面板的 `overlays` 中，按日期与OHLCV对齐；禁止用独立 line/number 面板冒充K线叠加。
