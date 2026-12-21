# CHANGELOG — quant-buddy-view

按版本从新到旧排列；条目日期记录版本变更整理日期，测试及正式发布状态以对应 release-report.json 为准。
历史记录用于追溯；当前规则以 `SKILL.md`、`workflows/`、`tools/` 和 `guides/` 为准。

---

## [0.8.48] — 2026-12-17

- 门禁分级扩展：排版结构、字号、卡片视觉风格、图表堆叠、结论/导航首屏位置、Markdown 残留等 20+ 类非数据造假项由硬阻断降级为带码软警告，线上放行并落 `soft_warnings` 账本可观测；数据造假、冒充 LIVE、观察日一致性、白屏等红线保持硬拦截；离线严格模式（`STRICT_QUALITY_GATE=1`）恢复全量硬卡，双轨并用。
- 确定性自动修复：长表格截断按上限自动扩限重读一次（仍截断则如实标注，不虚报）；宽表/长列表注入安全折行样式兜底，核心内容不出现横向滚动；缺失免责声明与数据观察日脚注自动补齐。
- 统一发布入口 `publish`：按任务状态自动路由文件托管 / 同页原位更新 / 新建发布 / 计划核验发布，核验收据按当前任务与轮次自动装配；旧子命令全部保留不变，有活跃执行计划的任务自动走核验发布，不再撞 `PLANNED_PUBLISH_REQUIRED`。
- 宿主实时策略透传：宿主按用户问题一次性判定本轮实时口径与降级授权，经 `QB_DELIVERY_POLICY` 传入并优先生效；无该策略时行为与既有版本完全一致（向后兼容）。
- 保底交付页体验提升：研究任务异常中止时的恢复页不再使用通用标题与占位面板名，标题取自研究主题、数据面板按业务名称展示（如「市净率（PB）排名」），数值按数据语义自动格式化（负值存储取绝对值展示、涨跌幅按百分比显示），时间统一为北京时间。

## [0.8.47] — 2026-12-16

- 新增海外期货期权日报数据授权使用说明：已登记品种可直接以日报授权接入正式监控活页，说明覆盖读取口径、缓存时长与登记流程。
- 活页交付说明末尾附带的参考来源列表不再导致正常交付被误判为失败；免责与数据日期说明仍要求原样完整保留，缺失或被改写依旧拦截。
- 研究内容自动降级为已验证快照/保底静态交付后重新发布时，不再被旧凭证清单残留误拦；正常场景下计划与实际凭证不一致的保护保持不变。
- 分享壳样式加固：原生隐藏属性不再被页面作者样式意外覆盖而重新显示；页面验收新增对应检测项。

## [0.8.46] — 2026-12-10

- 存量活页的历史区块标记不规范时，普通整页更新与同页重构不再被误拦截，可正常原位升级；单区块定点编辑仍保持严格校验。
- 同页重构路径更稳健：已发布页面需要更新研究内容或数据合同时，直接按计划候选走整页原位覆盖发布即可；展示层维护入口在候选包含新增研究内容或数据合同变化时，会明确引导改用整页原位覆盖，避免误建替代页。
- 发布未完成时不再把页面误报为已完成验收：本轮写入或公开验收失败时，收尾指引直接给出可用的重新发布路径，修复成功后自动恢复正常的回复校验流程。
- 跨轮次继续同一活页的状态识别更稳健：误新建被平台拦截后自动恢复原有页面归属，收尾查询不再误报缺少执行计划。

## [0.8.45] — 2026-12-09

- 提升活页意图识别准确性：引用、举例或否定语境中的"文件/截图"表述不再误触发新页流程；否定式的实时或数据授权表述（如"不需要保留原有数据授权"）不再被误判为实时刷新要求。
- 盘后/收盘快照类研究请求按快照口径如实交付：已验证快照语义不再被误判为实时要求，数据状态逐字段如实标注，不冒充实时。
- 修复内联 SVG 图表内的标题文字被误当作页面主标题的问题，含图表活页的标题校验更准确。
- 自适应样式保留增强：页面组合时按原样保留安全的媒体查询样式与关键帧动画，支持加粗/斜体等行内强调标签，并过滤存在风险的样式写法。
- 修复同页原位更新中发布目录与转换模式校验的互锁误判，原位更新链路更顺畅。

## [0.8.44] — 2026-12-09

- 优化活页交付说明与页面维护回复的措辞规范，统一以面向用户的业务语言呈现页面更新、核验与实时数据状态。
- 规范活页正文中的指标说明展示，聚焦指标名称、业务定义、统计窗口与更新频率。
- 同步更新多份活页回复模板的业务化表述。

## [0.8.43] — 2026-12-08

- 门禁分层（soft gates）：样式与结构规范类（设计根节点缺失、表格字号偏小、`blk_*` 锚点细节、`FINAL_DESCRIPTION_REQUIRED` 自动补写）与合同命名不一致类（`PLAN_SNAPSHOT_CONFLICT` 子集放行、`RESEARCH_RANKING_CONFLICT`、`PRESENTATION_PANEL_MOUNT_MISMATCH` 自动挂载）由硬阻断降级为软警告；`cmd_compose_page`/`cmd_publish_verified` 出口统一附带 `soft_warnings`（`scripts/soft_gates.py` 登记表，降级码必须显式登记，未知码 raise）；安全红线（凭证/危险脚本、冒充 LIVE、白屏）保持硬拦截并自动清洗。测试服 G1–G6+F1 回归实测软警告通道生效（`TABLE_FONT_TOO_SMALL` 等出现未阻断，任务终态 succeeded）。
- 两级确定性保底出口（Always-Deliver）：`static_page.py always_deliver` 每 task/turn 一次防重；L1 复用已验证快照零 JS 渲染（`scripts/fallback_renderer.py`，`verified_snapshot` + SNAPSHOT 徽标 + 数据日期）；L2a `researched_static` / L2b `methodology`/`static_content_only`——平台无数据时发布「公开信息保底版」研究框架页，绝不冒充 LIVE、绝不落「活页生成中-失败」进度页；`update_progress` 在 `page_status=failed` 且公开页仍是进度占位时自动执行一次保底。成功终态 `degraded_published` + `fallback_level` + `soft_warnings`，可观测、同链接可原位升级。测试服 F1 未上市 AI 芯片独角兽题实测 L2b 真保底交付。
- `guard_calculation` 配额解耦对接（随 QBS 4.25.82）：Formula Package 验证/注册不再被探索配额连坐。
- 文档与测试：`tools/static_page.md` 保底章节、`workflows/planned-delivery-recovery.md` 同步；新增 `tests/test_soft_gates_fallback.py` 7 场景验收（QBV 1640 passed）。

## [0.8.42] — 2026-12-08

- 修复跨轮独立建页时 `cmd_templates` 漏走 `turn_scope` 的死循环（2026-12-08 正式服场景 A 回归）：`templates` 落盘 `templates-full.json` 与 `routing-credential.json` 此前直接用原始 `task_id`，Turn 2（隔离目录 `<task_id>__t<turn>`）会把凭据写进 Turn 1 基础目录，后续 `new_page` 门禁永远报 `ROUTING_TEMPLATES_REQUIRED`；现改为一律经 `_routing_task_id(params)` 解析落盘目录，并在落盘前对"基础 task + 新 turn"调用 `turn_scope.register_turn`，覆盖 Turn 2 先 `templates` 后 `new_page` 的顺序。新增 `test_cross_turn_bespoke_republish.py::CrossTurnTemplatesTurnScopeTest` 两条回归（先 new_page 后补查 / 先查后建 + 同轮防重）。

## [0.8.41] — 2026-12-07

- 修复模板 fork 失败改走独立页后仍复用旧 fork 占位发布计划导致的重试死循环（线上事故回归）：`static_page` 新增 `_placeholder_publish_guard` 并接入 `_publish_verified_once` 的 `page_title` 阶段（title 同步之前，只查主标题，保留 title 占位 + h1 真实的合法同步路径），占位候选返回 `PUBLISH_CANDIDATE_PLACEHOLDER` 与重建指引；`publish_workflow` v1/v2 在任何凭证注册前接入同一守卫；`delivery_recovery` 将该错误归入 `CALLER_INPUT_ERRORS`，不烧修复预算、不触发强制兜底。

## [0.8.40] — 2026-12-04

- 修复 `existing_file_intent` 在同会话已有实时活页语境下被上传图片补充请求误判为“图片转新页”，导致 Static-First 门禁与执行计划门禁死锁：宿主把同任务先前已交付的非纯静态页面并入 `hasExistingPageContext`（`priorDeliveredPage`），补充/更新类请求走同页原位更新；静态首链载体页排除在外，`priorFileDelivery` 增强链路不受影响。

## [0.8.39] — 2026-12-04

- 修复 `delivery_recovery` 在 `force_fallback` 降级 `fork/inherit` 为 `partial_research`/`researched_static`/`methodology` 时因 `EP.bind` 仍产出 `build_mode='inherit'` 导致 `HOST_RECOVERY_CANDIDATE_MISSING` 死锁：新增 `force_build_mode` 参数允许降级路径显式切换为 `compose_page`，同时不放松正常 `fork/inherit` 校验与 `PLAN_LIVE_REQUIREMENT_IMMUTABLE` 门禁。`compose_page._read_binding` 同步兼容降级计划（无 compose binding + 无 runtime_roles 时返回空绑定）。
- 修复 `new_asset_page` 被前端注入的参考活页前导（URL + "以上是参考活页…" 系统文本）干扰分类器导致 `NEW_ASSET_PAGE_SCOPE_MISMATCH`：`page_continuation.route_request` 在分类前调用 `_strip_host_system_prefix` 剥离宿主系统前缀，仅对用户真实问题做 `single_a_stock_fast` 判定。
- 新增 `turn_scope` 模块实现同会话跨轮独立建页的状态隔离：`_routing_task_id` 统一入口自动解析已注册的 turn-scoped 状态目录；`cmd_new_page` 入口检测新轮独立话题时注册独立槽；`finish_research_delivery` 通过 `resolve_turn_task_id` 路由到正确状态目录。同轮防重锁 100% 保留，HTTP API 始终传原始宿主 UUID。

## [0.8.38] — 2026-12-04

- 独立活页公共外壳 revision 8 新增 `hosted_modal_runtime`：外壳不内嵌新版分享弹窗的 DOM、CSS 或交互逻辑，改为按需加载官网托管的 `/live-page-runtime.js` 并通过 `hosted_modal` 与页头协商能力；由官网运行时在当前活页原窗口弹出全屏模态框并承载 `/embed/live-page-share`，后续弹窗与功能迭代只需发布 `quantbuddy-web`，不再提升 `revision`；离线 HTML 保留旧海报，存量旧页由官网页头自动降级打开新版分享页，无需批量迁移。
- 上线顺序：先部署 `quantbuddy-web` 的 `/live-page-runtime.js`、`/embed/live-page-share` 和公开分享 API，再启用 `skill_server` 对 revision 8 的检测，最后分发新版 QBV。`dunhe_backend` 可按 `hosted_modal_runtime` 筛查，默认迁移基线不变。

## [0.8.37] — 2026-12-03

- 修复语义区块标题锚点误判：`page_blocks.py` 优先将匹配父块 `aria-labelledby`（或页级 `<h1>`）的标题元素登记为标题节点，不再因标题使用 `blk_` 前缀（如 `<h1 id="blk_hero_title">`）而被误拦截为“无效或嵌套的业务区块”；真正的嵌套 `blk_*` 子容器仍严格拦截并附带修复提示。
- 统一默认风格页的发布与更新区块校验口径：`_page_style_error` 对携带 `data-qb-page-blocks="1"` 的非预设页面同样执行 `page_blocks.inspect()` 校验并返回 `PAGE_BLOCK_CONTRACT_INVALID`，防止违规区块结构首次发布放行、后续 `update` 才失败；未声明协议的旧页与进度页仍保持兼容。
- 补充 `guides/page-blocks.md` 的 hero 区块标准示例与子容器禁用 `blk_` 前缀提示，同步新增回归单测。

## [0.8.36] — 2026-12-03

- 所有新建的可编辑活页（不限风格，包括默认风格与金融软件/研报预设）默认启用语义区块协议（`<html data-qb-page-blocks="1">` 与稳定 `blk_*` 编号），便于 Agent 理解页面结构与定点维护；固定模板快页、文件原样托管与存量旧页保持兼容。
- 金融软件风格的新建单标的行情或估值观察页保留原快照首答；生成首屏默认主图时，必须先验证同标的、同窗口的完整日线，缺列或查询失败再依据已核实的收盘历史降级为折线，历史不足只展示快照并说明原因。显式展示要求和纯换肤不受影响。
- WebAgent 当前轮用「把某某那块改一下」指代已有区块，且目录中标题或用途命中多块时，先返回候选并阻止锁定及同页写入。
- 启用语义区块的活页在下载时直接返回单块锁定、歧义先问和明确新增的操作指引；发布准备返回候选区块差异及锁定状态，便于 Agent 在发布前发现误追加或误改。
- 活页单区块编辑支持按当前区块目录锁定已有 ID。直接更新与计划式发布校验目标、编辑版本和其他区块，阻止把定点修改变成追加、移除或改错区块。
- 自建活页的公共页头在自定义初始化未执行时启动兜底；直接上传保留已核验的实时请求及模式，并返回当前写入版本的正式复验步骤。
- 明确保留或使用真实 Data Grant 的请求按实时交付处理；授权未通过时拒绝把快照作为完整结果发布。金融风格明确区分估值数据滞后和字段日期的先后。
- 浏览器验收核对正式预设样式后采用对应的字号门槛，兼容深色终端的信息密度和研报的正文字号；原有首屏证据、布局、数据与运行时检查继续生效。
- 新建预设活页时选读金融软件或研报的布局示例，自建与 Compose 走同一套风格规则。金融终端将主图与行情、估值优先排进首屏；研报由摘要连到编号图表。Compose 支持指向本 Presentation 内实际存在的节点的页内链接，数据绑定与原有外链限制保持不变。
- 将金融软件预设升级为同花顺、Wind 风格的深色紧凑终端（v2）；兼容旧版浅色 v1，同页未重选时保留原样式版本，重选时在版本说明中记录升级。研报预设沿用 v1。
- 接入 WebAgent 每轮预设选择。金融软件与研报风格使用可版本化的样式表；下载返回当前实际风格，同页换风格沿用区块编号和实时绑定，版本描述记录具体切换且不产生新增区块定位；已写入的风格切换只读复验，防止同轮新增重复版本。固定模板快页仅在未选预设时使用，文件原样托管保留原流程。
- 为明确启用语义区块的测试活页提供锚点目录；直接同页更新对比基线与实际候选，记录区块版本描述，验收后交付新增区块定位信息。计划式同页发布也从编辑基线生成版本描述，发布验收前不交付定位；页面区块契约同时兼容唯一页级 `<h1>` 标题。
- 跨轮次重做/更新自有页时，在 `_planned_publish_next_action`、`cmd_clone` 与 `PRESERVED_LAST_GOOD_PAGE` 守卫中补齐 `unmatched`/`direct` 计划的 `publish_verified` 交接指引，消除跨轮改版死循环且保留全部防覆盖与浏览器验收门禁。

## [0.8.35] — 2026-12-03

- 既有页面意图路由：解析 `user_query` 前先剥离宿主注入的系统前缀，仅在用户自身表达明确要求复制自有页时才走 `fork`，避免系统提示词中的“复制/新建活页”触发自有页误判只读。
- 路由凭据自愈：`interpret` 确认 `can_update_in_place=true` 且用户无显式复制诉求时，自动清理历史残留的 `requested_route="fork"`（标记 `route_intent_healed_from_fork`）。
- 修复 `clone` 与 `publish_final` 提示：`clone` 仅在 `routing_decision.mode == "fork"` 时阻断，单页任务锁返回 `CLONE_TASK_PAGE_EXISTS` 及 `interpret` 指引；`publish_final` 透传 `update.error` 与自愈恢复提示。

## [0.8.34] — 2026-12-02

- 交付出口：已验收泛用模板（`generic_live_page_delivery_v1`）的 answer-first 组合回复不再因缺 4 个固定章节/标记被误判 `FINAL_REPLY_CONTRACT_INVALID`；豁免仅在错误码全部为章节/标记缺失、链接与当前 turn 的 confirmed 写入一致、含本页公开链接且无外页链接与内部键值对泄露时生效，其余仍严格拦截。
- 无 plan 的 succeeded 投影补充 `write_outcome=confirmed`，供宿主 link-only 判定与“已发布已验收”口径使用。

## [0.8.33] — 2026-12-02

- 修复 `unmatched` 自建实时页发布预检误拦公开 Grant / Formula Package 标识；私密凭据和静态豁免中的运行标识仍被阻断。
- Compose 安全排版白名单新增 `text-wrap`，其余 CSS 安全约束不变。
- 独立活页公共外壳 revision 7 新增 `phone_web_agent_dock`：仅手机协商底部非模态「问一问」；不锁活页滚动，原平板、电脑和旧 Agent 嵌入页维持原行为。
- clone 终态失败记入路由凭据（`clone_terminal_failure`）：clone 重跑幂等回显 `recoverable:false` / `already_terminal` 与降级指引，不再重复提交服务端任务；凭据携带终态标记时放行 `new_page(independent_new)` 降级，源参考页与 page_owned 页仍恒拦。
- `new_asset_page` 显式声明 `independent_new=true`，路由核验不再从问一问注入的前导参考页 URL 抓取建页目标（1201 劫持事故修复），路由/续跑/建页单测同步覆盖。


## [0.8.32] — 2026-11-30

- 新增 `static_page.py clone` 命令，支持将引用且不在范式推荐池内的他人公开活页通过服务端自助复制到用户本人空间并重绑为原位更新目标（幂等、保留原页不变、由服务端重新注册 Grant/公式包）。
- `new_page(fork)` 返回 `ROUTING_SOURCE_NOT_IN_CANDIDATES` 及 `interpret` 路由指引中补充 `static_page.py clone` 回退提示，补充 `tests/test_routing_gate.py` 对应回归用例。

## [0.8.31] — 2026-11-28

- 修复 `_handoff_snapshot_recovery` 在 `unmatched` 计划下未补齐模块升格为 `compose_page` 导致 `HOST_RECOVERY_CANDIDATE_MISSING` 的问题，补充对应回归单测。
- 支持 `query_macro` 数据授权在实时数据能力登记、桥接与核验快照中的接入（`grant_capabilities.py` / `qbs_bridge.py` / `verified_snapshot.py`），补充 `tests/test_macro_grants.py`。

## [0.8.30] — 2026-11-26

- 修复移动端独立活页“问一问”弹层无法拖动问题（`assets/share-shell/*`），补充 `tests/test_share_shell_runtime.cjs` 单元测试。
- 同步 `tools/data_grant.md` A 股场内 ETF 字段说明，并补充 `SKILL.md` `summary` frontmatter 字段以适配 SkillHub 展示。

## [0.8.29] — 2026-11-26

- 适配分钟公式包交接与验证（`qbs_bridge.py` 与 `qbs_handoff_adapter.py` 支持 `use_minute_data` 透传）。
- 适配图表与包合同对 `cn.chart:intra` 及分钟刷新模式的支持，补充相关单元测试。

## [0.8.28] — 2026-11-24

- 对 `last_column_full` 截断返回（`is_truncated=true`）实施协议级直接阻断，覆盖查询透出、看板构建、浏览器/卡片验收与发布/Fork 核验，并纠偏文档默认省略 `max_rows` 与 `allow_zero_values`。
- 修复 `fork_runtime_contract` 识别 HTML 标签属性凭证（同标签内 `data-grant-id`/`data-package-id` 与对应签名属性），解决历史/手写实时页在托管预检中误报 `REGISTRATION_REMOTE_PROOF_REQUIRED` 的问题。
- 同步海外期货日频比例前复权覆盖至 54 个主力连续（纯日频 40 个，含 `BP.CME`）口径说明。

## [0.8.27] — 2026-11-24

- 打通千维维度分选股（`composition_select`）实时看板发布链路：同步 `research_contract.py` 平台已物化 TopN 审计分支，并在 `delivery_requirements.py` 放行同任务 `composition_select` Data Grant 覆盖集合 `selection_output`（普通行情 Grant 仍严格拦截）。

## [0.8.26] — 2026-11-24

- 同步 `tools/data_grant.md` 中 `composition_select` 的 `indicator_id` 说明与示例为千维计算平台新语义指标名称。

## [0.8.25] — 2026-11-23

- 建立端到端统一的「授权降级交付合同」（`degraded_live_fallback`）：在合法受阻并按 `is_authorized_recovery_fallback` 降级为 `verified_snapshot` / `researched_static` 交付时，于 `delivery_state`、`publication_receipt` 与 `export_delivery` 显式持久化并透传 `degraded_live_fallback: True`，同时继续严格拦截未授权裸静态交付。
- 升级 `validate_agent_reply` 为基于结构模式与金融指标白名单的通用防泄露校验，统一拦截 `snake_case=value` 状态赋值、反引号内部标识符及工程状态词，放行正常金融指标与 URL。

## [0.8.24] — 2026-11-23

- 修复直接 `upload` 与 `verify_published` 在服务端返回 `is_live: true` 且绑定 `package_ids` / `grant_ids` 时未将 `live_data_mode: "live"` 持久化到 `delivery_state` 与 `publication_receipt` 的问题，确保 `export_delivery` 正确导出 `"live"`。

## [0.8.23] — 2026-11-23

- 当公式包校验/注册触发重算上限（`RESEARCH_CALCULATION_LIMIT`）或凭证受阻时，记录受阻收据并放行 `recover_delivery` 及已注册个股 Data Grant/已验证快照的同页交付，避免死锁在 `LIVE_REQUIREMENT_NOT_SATISFIED`。

## [0.8.22] — 2026-11-23

- 同步海外期货 53 个主力连续日频比例前复权、14 个自聚合品种日频换月信息（`future_context`）及外盘分钟覆盖口径说明。
- 增加表格横向滚动容器自动包裹与移动端防溢出样式防护，并为纯排版失败提供独立修复预算及保活回退，避免 390px/320px 溢出耗尽构建预算。
- 解除实时要求与授权降级快照的门禁死锁（含认证/注册受阻后的 `verified_snapshot` 兜底放行），并区分建页确定拒绝（4xx/业务拒收/代理未起写）与不确定超时，避免误锁任务。
- 清理用户可见面板、卡片报错与回复门禁中的内部错误码及变量名，统一落盘脱敏静默错误遥测。

## [0.8.21] — 2026-11-20

- 手写选股活页的公司信息面板可直接接入榜单同一批键控行，复用编译配置的数据字段；编译与上传前拒绝明显列名错配，避免页面发布后才提示缺少股票代码。动态名单仍须通过浏览器验收；不改变 iframe、缓存、鉴权或计费规则。

- `webagent` 候选已在 Test 验证：工作台和策略详情能首次生成并结算，命中缓存不重复扣积分；新旧对照无缓存时不生成、不扣积分。

## [0.8.20] — 2026-11-20

- 新生成的公司信息活页可在工作台及策略详情的沙箱预览中加载，无需显示页头或把官网登录凭证传给 iframe；历史版本及演化对比仅读取当前缓存，不生成、不扣费。公开活页和本地预检规则不变。

- 在研究与数据合同及 `SKILL.md` 中统一说明选样、筛选、汇总和拼接数据的口径与用途，删除期权页专用答复模板，并将具体期权标的清单收敛到 `guides/cn-index-options.md`。

## [0.8.19] — 2026-11-19

- 无模板实时页在建占位页时继承本轮实时要求，建页与计划修订给出一致的下一步；注册回执提供可复用的非签名角色引用。静态建页与发布验收条件不变。

- 实时任务在执行计划到手写构建、运行路由绑定及 Compose 草稿交接时检查本轮研究是否完整；运行角色引用已齐但研究缺证据时，先引导核验并修订计划。保留已登记授权及收据，发布门禁不变。

- 区分宿主私有连接与服务端返回的公开取数地址。发布前核验候选绑定及计划角色；浏览器核验拒绝错误环境或未获核验的 Grant/Package，原链接保持不变。

- 对齐五视口标题回归与活页验收说明；实时发布回归区分完整的合成范围和缺少覆盖证据的历史回放，保留未完成时拒绝写入的门禁。
- 宿主托管的 Grant 与 Formula Package 注册、复用和管理改用服务端核验的稳定账号及环境；同账号跨轮更换代理或有效 Key 不再误判。旧任务仅在后端归属证据齐备时恢复，保留原收据；证据不足或注册结果不明时不重新注册，已有页面不变。

- 修复发布预处理把公共页头脚本放到页面初始化调用之后的问题；保留页面回调，在 DOM 完整后绑定页头、页尾及分享操作。

- 跨轮复验用当前宿主身份检查、用历史发布证据核对旧版本；旧版本不会生成本轮验收收据或完成新需求。复验期间若计划或写入变化，重新读取状态而非覆盖新版。 `SKILL.md` 补充同页续写、活页页头初始化及不能把旧版核验当成本轮交付的规则。

- 补充三个ETF期权日频槽位标的及公式包接入说明，保留具体合约映射与期权分钟行情的独立验证边界。

- 移除匿名刷新开关及普通加载的身份依赖；无缓存/过期自动更新，强刷仍鉴权且不向skill开放。扣费提醒在生成页面时交付，分享不再额外确认。

- 普通公司信息加载不再等待费用预估；预估只返回状态和积分范围，保留强刷报价确认及真实计费回执。

- 明确公司信息由活页通过官方SDK直连skill_server，页头身份仅供强刷；同步浏览器验收，保留数据授权验签、缓存与计费回执规则。

## [0.8.18] — 2026-11-18

- 修复普通活页误触发公司信息授权校验导致的发布失败，保留真实配置的校验。

## [0.8.17] — 2026-11-18

- 选股活页异步补充主营、近期事件或指定主题，支持动态名单与分页；修复需求漏传、重复模块及换股响应串用，单股失败不影响量化结果。
- 公司信息卡支持正文展开、来源折叠、北京时间和手机布局；积分与缓存提示使用实际回执，聊天只提醒一次，常驻说明及强刷按钮隐藏，匿名代扣默认关闭。
- 增加信息授权及发布校验，修复页头初始化、Test 环境识别与跨轮授权维护；名单扩容保留原授权，跨账号、跨环境仍拒绝混用。
- Test 验收通过，正式 Skill 包已发布。本次为发布后日志归档修正，已发布 tag 和 ZIP 保持不变。

## [0.8.16] — 2026-11-16

- 配合发布器修复 SkillHub 渠道包：上传前在独立副本中设置并校验 `_channel=skillhub`，GitHub 目录及其它内容保持不变；成功或失败均清理副本。
- 为渠道修复准备新的补丁版本；已有安装的 `config.json` 仍按原自更新合同保留，不自动更改历史渠道。

- query_kline指标输出统一四舍五入到最多3位小数，快捷查询与授权取数保持一致，原始OHLCV及缺失值语义不变。
- query_kline验证桥与快照核验改用asset，支持名称、简称及多种代码格式；核对响应asset_resolution与标准ticker，验证样例仍位于授权合同之外。
- 补充沪深300、上证50、中证1000股指期权槽位行情的发现与公式包接入说明；区分数据列代码和期权品种代码。
- 收紧option_contracts限制的适用范围：只限制具体股指合约映射，不否定已有槽位行情，也不代表完整期权链可用。

## [0.8.15] — 2026-11-13

- query_kline授权改为asset_info式动态资产模板：注册/refresh只校验窗口和指标，不保存ticker/asset、不取数。页面queryDataGrant必须传当前asset，价格保持原口径。
- 取数内核与CLI透传asset；看板asset/asset_source支持页面默认值、URL参数和选择控件，同一授权多资产输出隔离，切换时忽略旧响应。验证样例资产位于合同外，收据/快照保留样例上下文；发布验收沿页面源带入资产。

## [0.8.14] — 2026-11-13

- 新增 query_kline 授权类型与专用验证：冻结标准ticker、窗口和技术指标，沿用验证收据、登记凭证及页面取数流程。
- 看板Python/浏览器同步解析OHLCV与indicator_data；均线/BOLL叠加主图，volume_overlays支持成交量均线，MACD/RSI可绑定同一Grant副图。
- 日K线活页优先走query_kline；快捷查询基础2RU/含计算指标整次3RU，授权注册与重新校验各3RU、页面取数0RU。

## [0.8.13] — 2026-11-13

- 浏览器验收 CLI 完整写出 JSON 后再退出，避免管道或 socket 短写截断大报告，使 Agent 丢失真实的标题、首屏和移动端失败明细；原退出码及全部验收条件保持不变。
- Handoff 快照恢复的机器骨架使用同一草稿最终标题，修复保底标题“已验证研究结果”与发布参数冲突的问题；自定义标题、手写版式、快照证据及 partial 边界保持原规则，机器骨架仍须完成真实内容与浏览器验收。

## [0.8.12] — 2026-11-12

- 已封存的同页维护合同在 Host 最终正文只读复验时使用明确的任务与轮次身份，不依赖 Agent 环境或读取凭证、调用接口；实际回复校验仍核验远端版本，合同、已确认回执、正文及哈希绑定不放宽。
- Host 最终发送时只读复验实际正文，即使任务侧另一个草稿已校验成功也不能复用其成功标志。缺章节、合同过期或维护绑定不一致时返回未验收及原链接，不改页面、封存草稿或历史状态。
- 维护确认合同兼容“未开展新研究，也未重新核算数据”等双重否定连接表述；仅放行同义连接词，缺少任一限制仍拒绝，研究合同的标记和数据证据校验保持严格。
- 纯维护直写先核验原页版本与正文哈希，冻结原正文、标题、脚本、数据绑定及研究元信息，仅允许原请求中的独立备注或样式变化；保留已有图表加载与数据运行库，避免普通编译门禁迫使备注追问额外迁移运行时。缺失基线、越界或并发变化时拒绝写入，仍须公网与回复验收。
- 纯备注、样式同页追问自动生成任务侧维护确认合同；页面原研究模板、数据合同不变，未知或混合研究请求继续严格校验证据。公开验收只进入待回复校验，最终回复通过同轮、版本与hash绑定校验后才标记成功，修复维护任务提前完成的旧逻辑。
- 已确认写入后，所有公网验收失败均保留原回复合同供只读复验恢复，修复瞬时运行时取数失败被归类为内容错误时丢失合同；内容、版本及单股数据证据门禁不放宽，不自动重发页面。
- Host 托管调用省略 task_id 时，同页 update、upload 与路由登记仍使用锁定的 Host 身份，避免页面写入成功但任务侧报 PLAN_REQUIRED；收尾发现已确认的同页直写时只复验原页，不新建替代方法页。
- 受保护的 Host 收尾进程继承当前轮 Skill 代理 endpoint，避免安装包默认地址把 Test 收尾发送到其它环境；普通工具配置优先级保持原规则。
- 自动回复模板优先识别普通筛选与参照标的寻找类似股票，使用通用交付模板并生成筛选语义；显式模板、来源继承与单股证据门禁保持原优先级及要求。
- 新增维护入口 `repair_reply_contract`：默认预览，核验同任务同轮、自动推断来源、原问题、公开验收及当前页面版本/hash后，只修正误配的任务侧合同。旧合同及审计保留，失败回滚，完成仍须原回复校验。

## [0.8.11] — 2026-11-12

- 区分本轮已确认写入的进度骨架与候选正文，进度链接不再作为正文交付；缺版本、hash 或本轮写入凭据时不导出查看入口。

- 已确认的本轮页面写入在最终正文保留未验收查看入口，预览与验收成功分开投影；旧轮、身份冲突及未知写入不生成预览凭据。
- LIVE 空值校验区分 CSS 装饰与数据值节点，保留真实空值拦截，修正无文字色条导致的误报。

## [0.8.10] — 2026-11-12

- 统一 ECharts 异步双源加载，补齐加载提示、预加载、刷新保留和失败表格降级。
- 编译与发布拦截不安全加载，修复 LIVE 检查对 SVG 的误报。
- 支持同页追问复用已验证资源，补齐展示维护与末日分钟刷新合同检查。

## [0.8.9] — 2026-11-10

- 公开活页全链路禁止携带官网 WebAgent Preview 专用上下文：编译前后、`static_page` 读入/发布前检查、计划与恢复发布传输、历史版本回滚预检统一返回 `PUBLIC_PREVIEW_CONTEXT_FORBIDDEN`，避免公开页被误判为预览环境而隐藏页头。
- `public-smoke` 新增 Share Shell 页头运行体验收：静态拒绝预览 meta/style，公开页要求官网 header iframe 来源与参数匹配且可见，或兜底页头可见且操作入口可达；新版 Share Shell 在 header host 上暴露 `loading/ready/fallback` 状态供验收确认。
- 更新 Share Shell 指南与宿主规则：`webagent-preview` 只能由官网预览响应代理动态注入，QBV 源 HTML、编译产物、上传/更新参数和公开 HTML 一律禁止携带，移除易被复制的完整 meta 示例。
- 明确提交、更新、恢复及复制页的数据授权/公式包必须归页面所有者；普通用户按原 `message` 纠正身份、注册和完整凭证替换，不增加错误响应的必读字段。
- 增加管理员 `resource_transfer`：先预览共享页面和计费影响，明确确认及 token 核验后转接原资源；一键复制仍为目标用户创建独立资源。沙箱实例本身不纳入归属处理。

## [0.8.8] — 2026-11-07

- 文件发布记录与任务/页面绑定索引使用宿主配置中的真实上游身份；HTTP 调用继续经过当轮签名代理，避免续轮代理端口变化导致绑定失败、重新覆盖原始快照。跨测试/正式上游仍拒绝复用；旧版仅记录失效代理地址的记录不自动迁移。
- 文件发布结果返回公网回读的真实 `version_no`、`version_id` 与服务端 HTML hash；缺少版本证据时保持待确认，宿主不再根据本地发布次数推算版本。

## [0.8.7] — 2026-11-07

- **已有文件硬路由**：用户请求含“如图/下图/截图/图片/附件”等已有文件语义且要走建页时，普通模板、新建、上传、Compose、发布和恢复通道在缺少 `file_publish_dir` 时返回 `EXISTING_FILE_ROUTE_REQUIRED`，强制先 `file_prepare` 原样托管、真实首链交付和 `file_confirm_delivery`；宿主收尾也不得把附件任务降级成方法页或 `researched_static`。
- **新增 researched_static 联网研究静态页档**：QBS 无可恢复证据时不再直接落无数据方法页，而是降级为 `partial_research + partial + live_data_mode=researched_static`。Agent 联网检索回答用户原始问题，来源写入 `sources_manifest_file`，页面含 `data-qb-sources`；发布受恢复状态 origin 锁、禁实时收据、来源清单硬校验和 HTML 来源区门禁约束。
- **降级交付统一机器保底 Presentation**：partial 冻结 / handoff 恢复无手写 presentation 时生成机器骨架并按最终面板重建挂载点；机器骨架记 `PRESENTATION_AUTHORED_MISSING`，交付前手写替换，不再以裸自动表格交付。
- `finish_research_delivery` 宿主收尾传 `methodology_only`，无 Agent 场景保持原方法页路径；新增 researched static 写作指南并同步恢复合同文档。

## [0.8.6] — 2026-11-07

- 重复恢复已生效的历史内容时核验当前恢复版本，生成本轮只读证明；保留当前编号，不重复写入。
- 修正页面元信息后可重新校验，原样失败请求及修复次数限制继续生效。
- 已验收页面明确返回回复校验步骤；补充金融快照证据和收尾指引，保留原页及现有校验。

## [0.8.5] — 2026-11-06

- 追问按当前轮次和要求执行；昨日查询允许静态快照，明确要求实时时不再沿用旧快照计划。
- 实时结果发布前核验自动取数及完整动态覆盖；失败保留原页，内部进度处理不绕过正式发布校验。
- 新增历史版本查询、查看和原链接恢复；已经是目标内容时核验后无需写入，并保护并发更新及未知写入。
- 恢复流程保留已发布成果；最终回复与本轮版本、内容及数据模式一致，避免误报未发布或实时完成。
- 修复 Presentation 网格布局和重复挂载点，保留已有数据面板。

## [0.8.4] — 2026-11-04

- 单股 `page_first_fast` 启动顺序固定为“先 Skill 工具、后页面与搜索”，禁止通过 `ls/find/grep/sed/cat` 探测 Skill 目录或读取 SKILL.md。
- Host 托管模式下 `new_asset_page` 可直接复用 `QB_HOST_TASK_ID`、`QB_HOST_TURN_ID` 和 `QB_HOST_USER_QUERY`；快速通道不再重复调用 `trace_context.py begin`。
- 该优化只改变快速通道启动方式；普通先答后建页、原页更新、fork、Compose、回测和多资产流程保持原 trace 与执行顺序。

## [0.8.3] — 2026-11-04

- `page_first_fast` 改为分阶段交付：页面 ready 时立即展示页面卡片、分析标题和第一至第五章，背景搜索完成后只追加综合观察，不再等模型重写完整六章。
- `new_asset_page` 新增 `page_ready_data_markdown`、`page_ready_tail_markdown`、`summary_heading` 与 `delivery_stage_mode:"page_data_then_summary_v1"`；快速通道返回 `output_scope:"summary_section_only"`。
- 页面优先最终回复只保留一个页面链接；模型不重复数据章节、免责声明或底部链接，Host 负责将前五章、综合观察和尾注组装为同一条历史消息。

## [0.8.2] — 2026-11-04

- 修正单股 `page_first_fast` 的启动顺序：取得 `task_id` 后立即调用 `new_asset_page`，与必要公开搜索并行，不再等搜索或 `qb_finish_research_intent` 完成后才发起页面。
- `new_asset_page` 返回的页面状态、草稿和 `fast_reply_payload` 直接作为分析主数据；页面 ready 后先展示，随后继续等待搜索结果并由 Agent 统一生成最终回复。
- 仅影响宿主启用 `page_first_fast` 的单只 A 股快速通道；普通先答后建页、原页更新、fork、Compose、回测和多资产流程不变。

## [0.8.1] — 2026-11-04

- `new_asset_page` 新增 `page_first_fast` 专用模式：页面 ready 后先展示，返回紧凑 JSON 载荷和非终止合同；复用页面版本/hash 收据替代逐请求 Playwright。
- `page_first_fast` 直接消费接口结构化数据，不下载 HTML、不重复读取 evidence；最终回复只保留一个页面卡片，分析正文随后输出。
- 个股综合观察改为单节融合数据与公开背景，明确印证、矛盾、观察条件和证据缺口，并移除重复的“背景与关注点”章节。

## [0.8.0] — 2026-11-03

- 新增 Compose Presentation Mode：模型可以手写首屏结论、指标卡和页面布局，数据面板仍由标准 renderer 受控渲染并绑定已验证数据。
- 结果页支持首屏摘要、3–4 个核心指标、主图和折叠长表；未提供 Presentation 的旧页面保持兼容。
- QBS 已验证结果可优先转为不可变快照并绑定到同一页面，减少因凭证转换失败而降级为低信息方法页。
- 新增页面质量提示：首屏缺少结论、长表前置、长表未折叠和交互要求丢失会写入报告，当前不阻断发布。
- 同页更新会登记并核验公开版本与内容 hash，再返回成功状态，避免页面已更新但宿主误报“活页未发布”。
- 自定义 SVG 和标准 ECharts 图表均可纳入交互质量检查。
- 外盘期货分钟数据支持主力换月事件；明确日频换月信息缺失时不使用分钟事件补齐，接口参数、授权、缓存和计费规则不变。

## [0.7.8] — 2026-10-30

- 实时发布参数类报错不再消耗修复预算、不再标记候选失败：`LIVE_DATA_MODE_REQUIRED`、`LIVE_DATA_ROUTE_RECEIPT_REQUIRED` 与新增的 `LIVE_DATA_ROUTE_ASSET_REQUIRED`（原缺 asset 时复用 `LIVE_DATA_ROUTE_ASSET_MISMATCH`，现按调用方输入错误单列）与 `PAGE_ID_REQUIRED` 等一致，按 next_action 补参后可立即原候选复验；真实证据不匹配（`LIVE_DATA_ROUTE_ASSET_MISMATCH` 等）仍消耗预算并阻断。
- 发布候选键纳入 `asset` 参数：修正 asset 后视为新候选，不再被“同一失败候选不重复验收”拦截，修复真实资产不匹配后可直接复验。

## [0.7.7] — 2026-10-30

- 所有新任务 `unmatched` 自建整页改为模型手写 HTML/CSS/JS，并新增 `UNMATCHED_BUILD_MODE_FORBIDDEN` 硬门禁；`build_dashboard` 仅保留 legacy 标准页维护和 `panel_block` 局部图表组件，不能再输出通用 `research-v1` 整页。
- 发布状态优先消费服务端 `publish_phase/page_write_applied/retry_safe` 合同：写入前确定性拒绝记为 rejected，写入中失败与超时保持 unknown，避免继续按错误码白名单猜测。
- 修复确定性参数拒绝的发布恢复：`BAD_CHANGE_ASPECT`、`SCENE_TAG_NOT_FOUND` 及新合同确认的写入前拒绝可通过 `reconcile_delivery` 受控核销；证据不足仍禁止重发。
- 发布前预校验 `change_aspect` 与场景标签，维护恢复保留请求的 `live_data_mode`，避免 mixed 被误写为 live。
- 修复直接上传完整研究页后的交付断链：带 task_id 的 upload 成功即登记同页 execution plan 与 confirmed journal，宿主收尾先只读 verify_published 并复用原 page_id；禁止再用空方法页顶替完整结果页。

## [0.7.5] — 2026-10-28

- Host 收尾消除 PRESERVED_LAST_GOOD_PAGE 死角：当前轮次页面已发布、公开验收通过且回复合同已绑定时，finish_research_delivery 复用持久化 agent-contract 补完回复校验并将交付状态置为 succeeded，不再对用户误报“活页暂未发布”。跨轮次、未验收或合同缺失时保持原 PRESERVED 行为；全程不新建页、不组版、不重复发布。

## [0.7.4] — 2026-10-27

- 补充CME Group外盘期货分钟支持、13个ticker逐品种起点、Chicago会话日及请求/授权示例；同步os_future客户端参数校验与多资产市场枚举。沿用既有缓存、导出、授权和计费，不改变既有分钟接口返回合同。
- 连续期货事件文档改用decision_trade_date/effective_trade_date双日期，纠正old_close/new_close为决策日未复权收盘，保留新版字段与旧版生效日兼容语义。
- 新增连续期货参考说明，明确夜盘归属、窗口过滤、加法价差派生算法，以及日频复权价与原始分钟的对账条件。
- 明确局部分钟缺失、端点及日分钟量价差异按影响范围告警，继续有效模块和页面交付；依赖缺失输入的路径标未知，不新增全窗口跨频相等发布门禁。
- Dashboard/Compose/局部嵌入共用 ECharts 5.6.0 延迟加载器：主 CDN 3 秒、OSS 备用 5 秒；复用已可用宿主库、共享请求、绑定稳定库引用，防止迟到脚本及旧数据轮次重复初始化。
- 图表依赖均不可用时，折线/柱状/雷达/K线按已验证面板数据自动改为完整数据表，保留缺失值、单位、缩放、日期与实时刷新；下一次访问重新尝试图表。数据错误和绘图异常不得冒充成功降级。
- 通用浏览器验收检查面板错误、有效图表与降级表格完整性，新增 presentation 结果并绑定终态回复合同；降级交付必须注明受影响图表，不能声称全部图表交互正常。
- include_echarts_cdn=false 仍禁止 QBV 注入外部依赖；旧 included_echarts_cdn 返回字段表示允许加载，新增 echarts_loading 说明延迟双源/仅宿主模式。默认检测到宿主脚本不再永久禁用备用源，优先复用运行时可用库。
- 已有页路由意图集中判定：否定词约束对应动作，“不新建页面/不复制/无需另存”不再被误判为复制请求；冲突意图不擅自选路，保留权限与版本保护。
- 恢复流程保证“有效冻结证据必有展示载体”：候选无面板或角色映射后面板被清空时，未承载的快照自动落成真实数据表（含 outputs 合同），缺口说明不再依赖 panels[0]，空面板不再触发 IndexError。
- 维护发布在无执行计划时也写入按轮次绑定的交付状态；导出仅在同任务、同轮次且版本收据完整时判定成功，跨轮读取保持 unknown。
- 新建与维护的本地发布门禁统一覆盖 1440×1000、390×844、320×720、390×600、320×600；回执记录实际检查视口，功能冒烟不替代视觉验收。
- 不批量更新历史页面，不改变研究状态、数据授权、版本并发保护与发布恢复预算。测试与正式发布状态以 release-report.json 为准。

## [0.7.3] — 2026-10-23

- WebAgent 研究链联合修复：评测等待页面与运行态稳定、合并用户可见回复、按真实工具调用判定检索，并采用三票中位数评审（E1）。
- 统一“纯文字 / 不联网 / 不要网页”约束：代码移除禁用工具，纯文字回复不携带链接或表格；“不联网”不再触发公开背景检索（E2）。
- 页面续跑达到轮次或预算上限时保留已交付业务首答，并单独说明页面状态，不再输出空回复（E3）。
- 恢复流程优先冻结已验证数据为 partial_research；只有确实没有数据时降级方法页，并去掉“研究尚未完成”误伤文案（E4）。
- 发布失败输出失败视口、问题与下一步；废弃路径直接提示正确命令，修复次数按实际递减（E5）。
- 增加 A0 消融开关，默认保持正式行为；评测重分保留页面图表数量，宿主与 QBS 共享单股快页资产 hint，并修正 URL 中 @ 误报邮箱（F1/F3）。
- 页面构建共享“初始构建 + 两次修复”预算；超出后返回可执行降级动作（F2）。
- 计划版本冲突返回当前 revision/hash 与下一步；公网验收增加限时重试、退避、浏览器兜底；新增只读 verify_published，不再通过重改计划修复网络波动（D1–D3）。
- 数据内核新增 `QB.snapshotRows` 统一解包 fast_query 快照；页面验收在 runtime ready 且无 pending 时拦截明确 LIVE 模块的空数值（LIVE_VALUE_EMPTY）。
- 同步手搓页取数说明：fast_query Data Grant 必须通过 `QB.snapshotRows` 读取。

## [0.7.2] — 2026-10-21

- 移除随技能包发布的 `assets/page-templates/commodity-factor-watch-v1.html`（原油六因子参考实现）及其目录说明；因子观察台只保留 `guides/factor-watch-pages.md` 的结构合同，页面按合同自建。
- `pack-skill.py` 增加 `assets/page-templates` 排除规则与发布包校验，防止具体资产示例再次进入正式包。
- 影响范围：仅移除示例资产与相关文档引用，不改变 QBS 取数合同、页面运行时、授权签发与发布接口。
- 验证：QBV 全量测试 1058 passed / 23 skipped；新增打包排除与校验测试 2 passed；0.7.2 发布包内 `assets/page-templates` 条目为 0。
- 迁移：已生成的旧页面不受影响；后续因子观察台页面按 `guides/factor-watch-pages.md` 的结构合同自建。
- （WebAgent 测试线）新增页面研究合同：先看用户背景、关键矛盾与潜在需求，再定模块结构；页面开头说明“本页回答什么问题、核心矛盾是什么”。
- （WebAgent 测试线）纯文字场景约束：不超过 1200 字、不使用多级标题、不附页面链接。该线仅用于测试环境，不随 iter-017 正式包发布。

## [0.7.1] — 2026-10-21

- option_contracts数据授权接入国内商品期权，验证真实品种、决策日、标的期货、active/empty及空槽切换；明确空槽是可展示的映射结果。
- 标准合约表补充中文字段、空槽/方向/切换显示及业务日期格式，保留原始数据；同步夜盘日期与行情实际日对齐规则。
- 沿用现有bridge、授权、刷新及发布流程，国内接口依赖dataServer与skill_server配套部署。

## [0.7.0] — 2026-10-16

- 修复进度页标题泄漏到正式活页的问题：正式发布（publish_final）或正式内容更新携带“活页生成中/活页生产中”等占位标题时，按 final_title → page_context.title → HTML <title> → 主标题顺序解析正式业务标题，不再把占位标题写入正式页面元数据。
- 占位标题无法解析出正式标题时返回 FINAL_TITLE_REQUIRED，拒绝发布；publish_final 增加返回标题与 is_live=true 的发布后检查，page_id/URL 约束不变。
- 普通 update 未传 title 时保留原标题的语义不变；进度页（new_page/update_progress）的占位标题行为不变。仅修改 quant-buddy-view，不涉及 skill_server。

## [0.6.99] — 2026-10-14

- 公共外壳升级 share-shell-v2 / revision 5，新增 public_page_serial_update 能力：公开页先执行原刷新函数，再由官网页头按创建者权限调用已有报告更新接口。
- 新增可收起的两步时间线、失败继续、任务恢复及发布后一次性整页加载和阅读位置恢复；访客跳过第二步，WebAgent Preview、Playground和我的活页保持原样。
- 官网页头需配套部署；旧页需显式刷新公共外壳。发布与升级前须同步服务端外壳检测和目标策略，不代表本次已发布或部署。
- 版本冲突按已确认策略自动对齐最新远端基线后继续编辑；download 使用统一页面详情接口的 current_version_id/current_version_no 字段并补充回归。
- 固定快页 page_followup 回复合同明确终态 Markdown 必须以密封草稿标题开头，完整业务答案只能在此前单独输出，避免前置分析导致回复校验失败。

## [0.6.98] — 2026-10-14

- LIVE / SNAPSHOT 标签参照资金面观察页的淡绿、淡紫底色和小圆角；保留12px可读字号及原有布局保护，正文、取数与发布条件不变。
- Snapshot 可展示明确的分析日或验证数据截止日；未知日期不代填生成时间，窄屏逐级缩短并保留完整日期提示。新增日期元数据与展示方式诊断均可选、非阻断。

- 标准看板与 Compose 复用构建期数据证据和模块绑定补 LIVE / SNAPSHOT；混合研究文字、未知来源与空间不足保持原样，已有标记不重复。新增独立关闭开关，不接管取数或刷新状态。
- 页面及文件浏览器验收新增 data_labels 非阻断诊断；缺标、检查异常不改变 code、发布与回复合同，原有数据和质量门禁保持。图片/PDF 仅在承载页说明区标记固定文件快照，原 HTML 保真流程不改正文。
- 同步 QBS snapshot 查询语义及兼容交接说明；没有新必填字段、网络请求或发布步骤。服务端快页、direct 旧模板和历史页面不自动迁移。
- 验证覆盖全量 QBS/QBV Python 回归、浏览器与交付链、Node 数据内核/分享/文字绑定、三视口设计及打包/自更新。发布状态以 release-report.json 为准；本版本不声明修复 SDK `/qbv` 别名限制或缩短模型生成耗时。
- 接入fast_query_minute_range_multi数据授权，复用bridge验证、登记收据、快照与授权查询，不新增平行授权流程。
- Python与页面数据内核支持JSON columns/data及url型CSV多资产长表；build_dashboard按ticker保留各资产记录，沿用授权刷新与一次失效URL重取。
- 更新参数、日期模式、历史/实时拆分、错误处理与动态owner计费说明；本地及 Test 验证不代表生产 Celery 端到端验收。生产新分钟接口依赖正式服务器重启，Skill 发布状态以 release-report.json 为准。

## [0.6.97] — 2026-10-14

- bridge 与 new_asset_page 写入前共用 QBS 请求分类器，复核原始问题及资产。附加窗口、字段、对比或定制展示保留建页意图并继续模板/Compose，误传快页标志不能绕过范围检查。
- resolve_asset_data 新增 page_delivery_required、page_route，并在大体积数据证据前返回 after_business_answer；快页、定制页、已有页及部分数据均有续执行指引。保留既有 code/success/status 数据语义，数据就绪不等于页面交付完成。
- 已核验的 Compose 按自身模块合同构建，标题含“个股画像”不再自动引入固定快页默认指标；显式 single-stock 契约及数据、角色、发布门禁仍保留。借鉴样式时不复制来源 display:none，避免研究模块生成后不可见。
- 普通终答与快页校验识别单个结构完整的 Codex 尾部记忆引用块，业务结尾校验与宿主元数据分离；交付和哈希保留完整原文。普通附言、篡改正文、重复或畸形引用仍拒绝，敏感内容检查覆盖引用块。
- 修复同轮旧恢复状态缺少 failures 计数时的 KeyError；refresh_remote 状态查询改为只读远端详情与本地发布日志，不再调用不存在的请求状态方法。未知写入保持未知，不自动重发。
- 对齐先答后建页、缺字段及固定/替代日期窗口文档；本版本调整 Skill 路由、构建和校验，不提供宿主级结束拦截。

## [0.6.96] — 2026-10-13

- 修复宿主快速通道发布投影：使用当前task/turn与已验证收据校验终答，避免模型成功补链但交付状态被误写为回复不匹配。

- QBS Handoff已验证产出可经`handoff_snapshot_bridge.py`物化为不可变快照；恢复时优先保留partial/result数据，不再误降级为无数据方法页。
- Compose布局借鉴不再继承来源模板runtime role；来源证据缺失返回`COMPOSE_ROLE_EVIDENCE_INCOMPLETE`，防止traceback和错误凭证进入目标计划。
- 发布验收继续闭环QBS Job；页面候选增加`expected_rows`共同完整截面口径，分享标题必须与发布主标题一致，不足20行明确显示有效N/20。
- 新增A股盈利估值性价比Top20候选参数生成器，使用`last_column_full`与既有11条公式合同；候选注册/发布仍需显式授权。

---

## [0.6.95] — 2026-10-12

- 参数转换收敛到skill_server：Celery沿用ticker/日期/slots/mode五字段，dataServer不加query_type；snapshot复用已有baselines按实际日分组补查原任务。
- 新增option_contracts数据授权能力，payload使用query_option_contracts的snapshot/window参数合同。
- 验证收据检查扁平合约记录、前序身份/日期与snapshot每槽唯一，空结果归为数据不可用；不增加服务器附加检查任务。
- build_dashboard Python与浏览器同步将records归一为表格，沿用数据内核的授权加载/刷新；真实trade_date不改成查询日。
- 维护新授权对接说明与回归测试；动态日期由服务端每次取数解析，未代表正式发布或生产部署。

- `build_dashboard` 生成器对齐自建质量合同：number 开头的 spec 同样执行 evidence-first 重排（首屏最多四个关键值 + 主图先行，其余随主图后展开），修复 7+ 数字卡墙直通首屏的旁路。
- evidence-first 重排增加作者布局边界：图表/表格开头的既有布局不再被重写；仅 number 卡墙和 text 导语场景进入默认重排，保持 chart_edit 增删改查的面板索引稳定。
- text 面板新增 `hero: true`：渲染为页头主结论导语（`data-qb-conclusion`），自动附"研究快照 · 分析日"注脚，支持 `binding` 动态绑定；一页最多一个，与 `target_selector` 互斥。
- 新增 `span: "half"`（6/12 两列）；默认布局非折叠折线/柱/雷达图超过 3 张时第 2 张起自动成对，与 0.6.94 的 full-width 纵堆验收上限对齐；首图保留全宽，显式 span 与 K 线/表格不覆盖。
- 移动端（≤680）页头密度收紧：副标题 16px、hero 结论 18px、注脚与间距压缩，保障 320 首屏出现关键数字证据。
- 新增 `tests/test_build_dashboard_layout.py` 纯函数单测 13 例（重排/hero/成对/显式 span/边界），并用真实公式包构建回归 demo：同份 7 数字 + 5 图 spec 加 `hero:true` 后通用页 self-built 三视口 0 问题，自称"N 因子"的页面仍按门槛指引走 factor-watch bespoke 模板。

## [0.6.94] — 2026-10-12

- 新增因子观察台页面形态：`assets/page-templates/commodity-factor-watch-v1.html` bespoke 骨架与 [guides/factor-watch-pages.md] 结构合同（结论前置、N 因子卡五件套、图表分组、数据节奏分层），「N 因子观察/涨跌怎么看」类需求不再落入通用 research-v1 数字卡墙。
- `dashboard_design_checks.mjs` 增加因子页硬门槛：首屏主结论、N 组因子可见、实时指标自带数据日期、非折叠 full-width 图表超 3 张判失败、数据节奏分层声明；并新增全页通用的图表纵堆上限。
- 明确 `public-smoke` 通过只是功能结构验收，不等价视觉质量通过；视觉结论必须来自 self-built/full/ui-refinement 三视口设计检查与截图审阅。
- 新增 `tests/test_factor_watch_gates.py` 浏览器回归：合规因子页通过、退化形态被拦截、非因子页不受越界约束。

## [0.6.93] — 2026-10-12

- 历史 Grant 校验统一读取紧凑 JSON 与 `fields[].series`，字段检查和范围检查复用同一解析结果，避免有效行情误报 `HISTORY_SCOPE_MISMATCH`。
- 紧凑序列检查日期、数组长度和有效数值；日期/数值结构无效返回系统级 `FAST_QUERY_FORMAT_INVALID`，真实越界仍阻断。单个 `asset` 合同也执行范围检查。
- 增加原始响应、注册合同与快照保留回归，以及紧凑 JSON 到本地浏览器和回复合同的连续验收。不代表正式发布。
## [0.6.92] — 2026-10-10

- 支持 SDK 轮数/预算终态后的研究收尾：不重新跑全市场，优先同页交付已验证部分或方法页。
- 增加宿主确定性收尾，复用正式发布及验收流程；不覆盖最后正确页、不重复未知写入。
- 建页和独立看板从当前 task/turn 审计继承研究状态；partial/unavailable 自动归为部分研究/方法页，阻止普通结果页标签与研究状态冲突。
- 静态观察主榜验证实际数字与排序，辅助行情表不误套主榜排序；删除主榜仍被阻断。
- 任务看板候选与发布参数写入工作区，兼容宿主的只读 Skill 安装目录。
- 方法研究页保留原始问题和已确认策略，明确未核验状态，不把执行失败写成筛选零命中。

## [0.6.91] — 2026-10-09

- 增加模块顺序、TopN合同与动态观察日；两轮修复后恢复同页快照、部分研究或方法页，保留最后正确版本。
- 增量传递 research_contract、research_status、delivery_kind；旧记录按 unknown 处理，保留实时要求。
- 支持读取已有页后的同页 Compose 修复及已确认版本的只读复验；覆盖数量与比例不一致时阻断错误正文。
- 公共表格与柱图均导出榜首、成员与排序证据，检查实际显示值及同合同成员顺序。
- 页面初始化的未知结果保留创建收据、不重复注册；初始化服务不可用时支持已验收HTML备用成果。
- 分享页页脚与海报沿用页面实际日期及更新方式，避免把研究快照描述为实时取数。
- 部分研究的正文与终答不得宣称完整零命中或“仅差一项”；恢复时保留数据，修正未核验结论。

## [0.6.90] — 2026-10-08

- 统一研究页正文、HTML 和活页元数据标题，覆盖生成、Fork、Compose、维护及快速通道。
- 省略标题时从正文补齐；标题冲突、无效或无法定位时拒绝发布。
- 增加浏览器与元数据标题验收；保留原文件托管、正文布局和来源模板。

## [0.6.89] — 2026-10-07

- 更新国内期货历史分钟授权覆盖起点为 2005-01-04，与正式分钟接口覆盖一致。
- 增加 30 分钟图表的 1 分钟派生约定，明确标记 `source_interval=1min` 和 `derived=true`。

## [0.6.88] — 2026-10-07

- 支持大样本排名的展示合同：服务端可计算全市场数据，页面默认只渲染 Top20，避免把数千只股票一次性塞进浏览器。
- Handoff 与 adapter 透传并校验 `display_contract`，默认 `render_mode=dynamic`；只有明确快照或动态路由确认不可用时才走 `validated_snapshot`。
- 补充页面交付必需状态，帮助宿主区分“业务结果已完成”和“公开活页尚未交付”，避免把内部失败细节直接展示给用户。

---

## [0.6.87] — 2026-10-03

- 统一活页公式包按场景选择读取模式：二维完整名单用 `last_column_full` + `max_rows`，一维最新值用 `last_day_stats`，连续序列用 `range_data`；页面检查 `is_truncated`，不把摘要结果当完整名单。
- 修复实时看板在缺少 `route_receipt_file` 时先生成可发布候选、再在 `publish_verified` 阶段失败的问题。
- 发布前要求实时看板先完成 `resolve_asset_data` 证据绑定，并补充对应回归测试。

## [0.6.86] — 2026-09-30（已发布）

- 发布状态修正补丁：保留 QBV 0.6.85 的功能内容，补齐正式发布后的 Changelog 状态并提升补丁版本。

## [0.6.85] — 2026-09-29

- 新增 candlestick 运行时面板：K线活页直接使用同一份 OHLCV 数据授权绘制蜡烛、成交量与均线，不再以图片 artifact 作为普通 K线活页主链。
- 用户可见状态统一使用“静态”，内部 snapshot_only 等兼容参数保持不变。
- K线运行时严格校验日期/重复日期/OHLC关系/成交量与MA叠加序列；显式裁剪x_range窗口，拒绝静默丢弃坏数据。
- compact fast_query JSON与CSV/series归一化口径统一；混合Grant+公式叠加只把公式输出放入公式包依赖。

- 修复表格日期字符串排序及展示别名解析；CSV百分比列需同日期QBS参考值校准，防止原始比例与百分数混淆。
- 静态首链确认后显式引导读取源文件评估；新增file_assess_source记录带原文摘录的Snapshot终态，不制造无关实时数据或重复上传。

- 移除模型名占位示例；非法可选模型请求头不再阻断上传等业务请求。
- 明确个人持仓的公开授权边界，区分页面刷新与定时任务、自动交易。
- 遵循 WebAgent 金融问题默认建页策略，覆盖一次性查数与口语近况；QBS 完整首答后同轮建页，验收成功后补链接。
- 保留明确不建页要求、原页面身份及发布验收，不将失败页或占位页作为成品交付。
- 固定画像快页在联网前拒绝明确的单字段查询，引导复用首答按原范围继续建页，避免查价任务扩大成综合画像。
- 文件首版交付不再预填“已发送”确认，先显式输出可见首链，再确认并同页增强；真实交付仍以宿主消息时间线验收。
- 文件浏览器验收复用统一的浏览器发现逻辑，支持 Docker 配置的 Playwright 模块与 Chrome 路径。
- 修复解读他人页面后 Compose 新页被误拦截：校验来源、目标页、执行计划及收据后允许发布自己的新页，保留原页权限和发布验收门禁。

---

## [0.6.84] — 2026-09-29

- 修复日频 CSV、序列字段与多资产授权校验；部分/全部失败不再误报全部成功，保留日期、单位和验证收据。
- 布局借鉴不再依赖来源运行时凭证；新增同页 `recover_snapshot`，从已验证 Grant/公式结果恢复原创或 Compose 研究页，继续发布验收，不重复未知注册。
- 注册失败保留原因和可执行下一步；兼容旧验证收据重验，保留研究草稿、原页面身份与实时要求。仅 Skill 修复，测试环境候选。

---

## [0.6.83] — 2026-09-29

- 测试环境候选版本，待官网验证；保留后续文案质量回归。
- 综合分析首答保留完整画像、财务变体、日期与单位；实际首答后使用短补链模式，兼容默认完整模板且保留公开验收。
- 恢复唯一 A 股裸输入和简单综合分析表达的个股快页：QBS 业务首答后同轮调用 `new_asset_page`，验收成功后补链接。
- 修复中文资产名与返回 ticker 被误判不匹配；快页交接提供同任务短补链参数。复用已验证画像结果，保留具体字段查询与禁止网页的边界；补充快页和否定意图回归。

---

## [0.6.82] — 2026-09-29

- 量化建页先交业务答案，再按答案结构同轮生成活页，验收后补链接；内部委派可选且互斥，旧胶囊兼容。复盘、监控、回测和图表意图接续 QBV，文件托管保持原流程。
- 桥接返回已验证答案证据和精确注册参数，透传 task/turn 与验证收据，减少重复查数；可选字段剔除后重新验证，必需字段和合同不匹配仍阻断。
- 保留分钟执行合同并区分日频指纹；目标运行时不支持分钟公式包时明确拦截，不静默降频。
- 图表新增计算先答后更新；叠加均线保留原字段并按日期合并，拒绝空系列。数字卡片严格遵守字段选择器，避免混用价格和涨跌幅。
- 建页前校验资产范围；发布参数保留真实实时状态与错误原因，明确复制意图优先于同页更新，文件增强失败提供原页恢复指引。
- 修复 Share Shell 海报验收兼容性；展示层维护可按原始 SHA256 恢复跨轮次、跨主机收据，保留权限、数据合同和发布门禁。
- 测试环境版本，需配套新版宿主 `CLAUDE.md` 与 `SKILLS_BUILD_VERSION`；不代表生产发布或服务端分钟刷新已支持。

---

## [0.6.81] — 2026-09-23

- 优化浅色样式、首屏证据、标题与移动端布局；表格采用中文表头、名称优先，排名按指定字段排序并默认展示前十项。
- 支持受控 Markdown 和数据驱动正文；图表保留真实正负号与零基线，拒绝统计元数据混入资产、未排序榜单和内部配置泄露。
- 加强财务原值、单位、观察日和来源日期校验；估值、排名及跨窗口结论须与实际数据一致，不凭交易时段推断数据已刷新。
- 自建及 Compose 页面须通过桌面、390px、320px 浏览器验收并绑定候选哈希；拒绝进度占位、核心证据全部移出首屏及验收后替换正文。
- 快页保存公开版本、正文哈希和回复草稿，校验最终回复及榜单成员；宿主使用校验后回复需配套 Harness 更新。
- 新增 `prepare_maintenance` 与宿主只读维护检查，支持有权限的同页展示层维护；保留轮次、线上基线、数据合同和浏览器门禁。

---

## [0.6.80] — 2026-09-17（并入 0.6.81）

- 对齐 Data Grant 日频单值的日期回看规则；收到 `DATE_RANGE_FALLBACK` 时，页面按字段自身的 `d` 展示，不以公共交易日覆盖。
- 序列和 window 授权仍按冻结请求区间取数；更新规则、文档及离线测试，依赖服务端支持日期回看行为。

---

## [0.6.79] — 2026-09-15

### 对齐服务端分钟历史越界错误

- 对齐 `MINUTE_HISTORY_OUT_OF_RANGE` HTTP 400、部分覆盖警告和 coverage 元信息；Data Grant注册/刷新/存量查询使用同一边界。
- 不把错误解释为合法空CSV，不把类别覆盖起点当成实际首条数据；警告不写入冻结payload，覆盖警告与换月警告同时保留。
- 依赖对应 skill_server 后端部署；本次不自动发布/安装 skill 或重启服务。

---

## [0.6.78] — 2026-09-15

### 分钟授权覆盖预检与页面范围说明

- 注册/Fork改资产与窗口前核对分钟历史起点；全窗口越界不注册，部分覆盖明确提示并标注页面实际范围，保留原payload和offset语义；修正授权种类计数与单日校验适用范围。
- 覆盖表来自上游《000000-分钟数据.md》，不承诺单资产从类别起点起数据完整，不影响日频行情。仅源码更新，未自动发布、安装或部署。

---

## [0.6.77] — 2026-09-15

### 发布时识别历史分钟数据授权

- 明确活页上传/更新按真实 `grant_id` 回查 `fast_query_minute_range` 类型；详情/模板保留原始 `kind/payload`，不把临时 CSV 地址当作授权，也不把历史窗口动态取数误称为今日行情。
- 增加发布凭证提取和模板合同回归；服务端另增真实上传/更新/详情链路测试，确认现有通用解析支持该类型，无须新增重复的类型分支。
- 仅源码文档与离线测试更新，未执行正式发布、安装或部署。

---

## [0.6.76] — 2026-09-15

### 历史分钟工具及连续期货返回合同对齐

- Data Grant新增 fast_query_minute_range；贯通本地合同校验、QBS验证、CSV长表物化、前端内核与表格归一化。保留扩展列和附加元信息，修正期货夜盘日期验证；说明单日合约、窗口事件和附加失败不阻断行情。
- 本次为skill源码和离线契约测试更新，未自动发布包、安装到宿主或部署后端。

### 包级合同、Compose路由与Host交付证据

- 单批/多批统一完整包级合同与验证收据，保留子证据并检查读取输出与模式。
- 新增 `bind_runtime_route`，从当前任务已登记角色生成 Compose 路由，全市场无需资产锚点，恢复复用计算与注册。
- Compose 返回结构化恢复原因；快照仅剥离已知嵌套传输 signature，实时要求继续生效。
- 新增 Host 只读 `export_delivery.py`，当前轮次发布与回复验收通过才返回成功。
- 增加 task 4116 脱敏历史 fixture、HTTP/SSE/浏览器全链回归和恢复说明；该条原记录为本地候选状态，相关实现已包含在0.6.79发布包中；此次仅合并重复的0.6.76记录。

---

## [0.6.75] — 2026-09-12

### 真实 webAgent Compose 交接（仅 Skill）

- 可编辑草稿使用会话输出目录，校验路径与符号链接边界；计划/凭据收据仍保留在内部目录，不放宽宿主权限。
- `fork_compose` 与 `execution_plan` 修订返回当前 revision 的新草稿，保留研究文字、导出旧 `/tmp` 草稿；删除模块的内容进入显式迁移清单。
- 自动将已验证角色编译为真实数据面板；支持 `runtime_role_id`，汇总未知角色、ID冲突、缺失角色和纯文本错误绑定，返回修正草稿。
- 关联唯一完整的既有路由收据，支持多资产父子路由的逐项验证，编译发布参数并预检；不伪造证据、不重复验证/注册。
- 上传失败/等待进度页不再覆盖业务状态，进度同步失败单独记录；失败链接明确非终态，保留用户选择的进度入口。
- 新增三角色动态数据、宿主写入边界和发布/浏览器/回复连续回归；真实 webAgent 场景由用户使用候选包人工验证通过。

---

## [0.6.74] — 2026-09-11

### Skill-only：进度、Compose 与发布交付修复

- 进度参数严格校验：拒绝错误的 status/step 和未知阶段，避免静默退回“确认活页方案”；技术失败不冒充等待用户确认。
- 新增受控 Compose 完整候选构建与任务计划绑定；按借鉴模块组装，不再错误调用整页 build 或重新全量继承来源凭据。
- 统一 Grant 类型能力和分钟序列校验；资产名称/代码需匹配，研究 ID 不作为证券代码，替换仅匹配完整资产 token。
- Grant/Formula Package 的任务登记、身份/fingerprint 与验证收据绑定；已验证结果可复用为明确标注的静态快照，保留用户实时要求和必须输出的校验。
- 分离执行状态与公开交付状态，失败保留已有正文；公开浏览器和 hash-bound 回复校验通过后才标记成功。
- 发布继续使用现有 updateStaticPage/getPageDetail 接口，移除候选对新增后端条件协议的依赖。本次不修改或要求升级 skill_server。
- 本地发布日志防止重复发送已确认请求；结果不确定时不自动重发或猜测成功。不宣称客户端版本检查具备服务端 CAS/并发原子保护。
- 保留 0.6.73 文件优先发布及首链标签；snapshot/mixed 交付使用准确标签。连续 HTTP/浏览器/回复回归完全在 Skill 内运行，不依赖后端 worktree。

---

## [0.6.73] — 2026-09-11

### PDF 首次准备的 JSON 输出兼容

- 优先导入pymupdf，旧环境回退fitz；将依赖导入提示引导到stderr，避免首次PDF转换的弃用提示污染CLI JSON。
- 增加独立进程、全新工作目录的PDF file_prepare回归，不使用缓存命中掩盖首次导入问题。
- 不改变静态托管、页面身份、数据口径或QBS版本。

---

## [0.6.72] — 2026-09-11

### 本地文件保底发布与同页增强加固

- 区分客户端候选与服务端注入标准tracker后的实际存储哈希，保存真实版本用于恢复；丢失回执只接受已验证标准runtime，正文/未知脚本差异仍拒绝。

- 按真实API语义接受is_live=false的有效静态页；仍拒绝撤销/过期及哈希异常，回归平台不再把实时绑定与发布可用性混为一谈。

- 候选验收失败返回白名单诊断、编译后的候选路径和可执行复查命令；不暴露原始网络错误或凭证，不凭通用错误码推测原因。

- 专项修复：持久任务/页面绑定拦截无记录普通写入；新增file_confirm_delivery首链确认，增强前检查点阻止未交付就执行候选。
- 文件验收改为受控localhost HTTP读取长路径；只忽略未打开标准分享弹窗中的空海报占位，保留坏图拒绝；Windows参数路径输出可直接复制，测试宿主验证/执行共用保留反斜杠的解析器。

- 新增 file_prepare（HTML/JPG/PNG/PDF最小承载、原件指纹、只读动态响应快照）和 file_status 恢复入口；现有upload/update携带file_publish_dir启用持久编排。
- 首次调用只发布并验收原始静态版，不等待QBS；保存页面身份、版本和写入意图，后续同页增强本地验收后再写，异常写入不盲目重复创建。
- 修复无状态旧update在候选验证前先覆盖原始快照的顺序；明确快照发布仅由snapshot_only:true触发。新增超时/重试/恢复/并发冲突、本地浏览器及文件格式回归。
- 新增文件专用浏览器验收，避免原图/PDF/无h1来源被模板结构规则误拦截；检查全部图片含data URI的加载与空白页。
- 已有目标页支持超限图像资源托管；无page_id的超限首次承载、宿主附件事件、共享工作目录和服务端原子幂等/CAS仍属平台依赖。

---

## [0.6.71] — 2026-09-10

### 已有文件转活页先静态交付

- 已有 JPG/PNG、HTML、PDF 等文件的活页化请求（含研究改造复合需求）优先静态转换、托管、验收和链接交付，再执行 QBS 数据接入，不等待查数、范式匹配或计算胶囊。
- QBV 提供 `snapshot_only:true` 独立静态发布阶段，返回 pending 非终态，保留来源/快照校验及首次上传失败边界；后续同一 page_id 增强，失败保留快照。不改变纯查询、普通上传与默认 HTML 保真迁移行为。
- 区分可读静态页阶段交付与空白进度页：静态验收后允许先交付链接，feishu-group 保留 playground URL 格式；默认范式渠道规则不变。

---

## [0.6.70] — 2026-09-07

### 多资产看板、终态回复与 legacy 同页更新收敛

- 加固多资产 standalone 编排：`resolve_asset_data` 支持一次传 `assets` 并逐资产聚合收据，省略的 role/optional 字段安全默认为空；Skill 明确禁止把资产名拼接成单资产、禁止复用跨会话 `output/` scratch，并给出合法 JSON 的最短路径。
- 修复 `build_dashboard` 构建期体检只识别单个 `output`、把合法多序列 `outputs` 面板误报为 `output:null / 取数结果缺该产出`；公式来源识别、逐产出体检和 manifest 现统一覆盖复数产出。
- 标准 `line/bar` 面板新增 `cumulative_return_pct` / `drawdown_pct` 展示层变换，多资产收益与回撤可复用同一组实时价格序列直接生成，无需读取运行时源码或手写 bespoke 页面。
- 修复 `live_card.dashboard_config()` 只读前三个 panel 且只识别单数 `output`，导致多序列标准看板生成空 `required_outputs`；Card Runtime 现跳过无输出和 Data Grant 面板，展开并去重前三个 Formula Package 产出。
- `build_dashboard` 的 upload/update 成功后，在 spec 携带当前 `task_id` 且发布结果为 terminal contract 时，现与 direct 路径一致返回 hash-bound contract、回复草稿和 validator 命令；工作流明确要求公网验收后执行 validator，`valid:true` 才能交付。
- 明确本人 legacy 页面原位修改的授权与闭环：用户已要求修改并保持原链接时，`LEGACY_PAGE / NO_RENDER_JS_MARKER` 只触发下载、最小重建、浏览器预检、同 `page_id` 更新和公网验收，不得再询问是否允许技术性结构升级，也不得停在本地补丁。
- 新增受控 `stock_window.py` 转换器，覆盖 legacy `stock_analysis_instance_v1` 的滚动时间窗口，避免回归 Agent 因宿主禁止执行 `output/*.py` 临时脚本而再次停住。

---

## [0.6.69] — 2026-09-05

### 来源凭证引用与运行凭证分层校验

- 修复 Fork 来源校验把 `data-qb-agent-readable` 的 `application/json` 方法论区块内 `package_id` / `grant_id` 引用误算为可执行凭证，进而因 ID 与 signature 全文次数不等而错误触发 `SOURCE_CREDENTIAL_UNPAIRED`。
- 运行凭证现在按实际 ID/signature 配对位置校验；仅允许 Agent-readable JSON 中的额外 ID 作为只读引用，普通脚本中的裸 ID 和任何未配对 signature 继续失败关闭。
- Fork manifest 新增可选 `package_references` / `grant_references` Marker；预检、V1/V2 注册替换及 Grant 降级同步处理引用 Marker，确保注册后方法论引用跟随新凭证 ID 且不复制 signature。
- 增加真实来源页回放形态、仅引用无运行凭证、可执行裸 ID、Package/Grant 引用预检及 V1/V2 注册替换回归。

---

## [0.6.68] — 2026-09-04

### 单股综合观察由当前 Agent按用户目的生成

- `new_asset_page` 不再用关键词分类器或代码内置主题生成第六章，也不因用户目的不同退出已经选定的快速通道。
- 脚本确定性生成前五章数据和最终链接块，第六章只保留唯一 marker；结果通过 `agent_reply_markdown_draft + agent_summary_request` 把原始问题与全部可见数据交给当前 Agent。
- 当前 Agent直接理解用户目的并补写综合观察：首句回答问题，只选相关证据解释；走势类使用条件式判断，财报点评聚焦报告表现，证据不足时明确边界。
- 删除本轮曾尝试的目的词表、分类门禁及财报/走势专用生成器，保持实现简洁；新增草稿 marker、原始 query 交接和最终回复契约回归。

---

## [0.6.67] — 2026-09-03

### Fork 目标页最终写回门禁修复

- 修复不可原位写入来源页完成 `new_page(mode=fork) → fork_prepare` 后，`publish_final` 仍被 `EXISTING_PAGE_FORK_REQUIRED` 错误拦截的回归。
- fork task binding 现在显式绑定 `target_page_id`；仅当 interpret 来源、routing decision 来源、new_page 创建页、fork binding 来源/目标及 prepared/published 状态全部一致时，允许 `update` 写入 fork 目标页。
- 保持失败关闭：直接更新来源页、更新其他 page_id、binding 缺失/损坏、来源不一致或目标不一致仍拒绝，避免借 fork 流程改写任意页面。
- 新增从 foreign interpret、templates、new_page、fork binding 到 `cmd_update` 的路由回归，锁定合法目标放行及来源页/第三方页继续拦截。

---

## [0.6.66] — 2026-09-03

### 管理员与 Owner 原位更新路由修复

- 修复 0.6.64 将所有 task-scoped 已有页修改无条件判为 Fork 的回归：`interpret` 现在区分 `in_place` 与 `fork`，可写页保持原 `page_id` / URL，走 `update`。
- 接收服务端可信 `can_update_in_place` / `access_role`；兼容尚未返回 capability 的旧服务端，对 `resource_role=existing_page` 只允许同 page_id 更新，并由 `updateStaticPage` 最终执行 owner/page-admin 鉴权。
- 服务端对原位更新返回 `FORBIDDEN` / HTTP 403 时，将 task-scoped 凭据持久化切换为 Fork，清除不兼容路由状态，并返回 `templates → new_page → fork_prepare` 恢复路径。
- 替代页创建仍被阻止；不可写来源页继续强制 templates → fork → fork_prepare。补充管理员、旧合同、错误目标 page_id、缺少 page_id 与授权拒绝后的完整路由回归测试。

---

## [0.6.65] — 2026-09-03

### 单股终态链接按自然流式顺序收尾

- `new_asset_page` 的确定性回复不再在标题下提前输出公开链接；完成全部数据章节、综合观察和数据免责声明后，才追加 `可分享实时活页` Markdown 链接及“若效果不满意，页面可进一步升级”。
- 此收尾约束扩展至所有带 `agent_reply_contract.public_url` 的终态回复：direct、fork、unmatched、发布和既有页面活页化均由回复 validator 拦截提前出现或不符合最终块格式的链接；通用、全球资产与 HTML 活页化模板同步调整。
- 同步 Skill 规则、模板契约与回归测试，避免宿主前端搬运链接导致流式期间链接抢先显示。
- 单股确定性回复去除数据免责声明之前的冗余分割线，保留“免责声明 → 分割线 → 最终链接与升级提示”的视觉层级。

---

## [0.6.64] — 2026-09-01

### 已有页面修改强制 Fork 路由

- task-scoped `interpret` 识别 `source_template` 后持久化来源绑定，并返回 `existing_page_route.required=true` / `must_copy_before_write=true` 的结构化路由要求。
- 绑定完成前阻止 `new_asset_page`、`build_dashboard` 与直接 `upload`；existing-page mutation 只能使用 interpret 确认的来源进入 `new_page(mode=fork) → fork_prepare`，不得改判 unmatched 或偷换模板。
- 补充路由与文档回归，锁定只读 interpret 与修改型 interpret 的边界；Turn 追踪继续保持 fail-soft、非阻塞，不改变页面业务返回。

## [0.6.63] — 2026-09-01

### Fork 发布收敛与最终回复保底

- `fork_prepare` 返回 `publish_command` 后禁止继续读取发布器源码或运行帮助命令，只允许填写结构化 review 决策、执行发布命令并按错误修正。
- 已创建进度页的任务必须进入 terminal 成功或明确失败，不再允许长期停留在 `running`；公网浏览器验收成功后下一步必须直接最终回复。
- 回归 Agent 在最后一个工具轮次耗尽时追加一次无工具 finalization，依据已有证据诚实交付成功结果或说明未完成，禁止编造页面与发布状态。

## [0.6.62] — 2026-08-31

### Turn Bridge 可信状态与非阻塞降级

- Trace Context 只恢复服务端确认的可信 Turn；登记拒绝、网络异常或本地持久化失败均返回非阻塞 tracking envelope，并清除 attempted/缓存的幽灵 Turn。
- QBS Bridge 仅在子进程、payload、`tracking_recorded` 及 task/turn 上下文全部一致时判定同步成功；同步失败后按无 Turn 模式继续建页、取数和发布。
- 当前规则明确业务上下文可继续切换到真实 `user_query` / `agent_intent`，但未登记的 `turn_id` 不保存、不传播。
- 增加 Trace Context 与 Bridge 回归覆盖，锁定追踪降级不影响业务结果。


### 移除 QBV 任务完成回调

- 删除 QBV 自己的 `session_complete` 回调和 `/skill/session/complete` 请求；WebAgent 托管运行的完成通知继续由 claw-backend 在 Run 真正完成后负责。
- 保留 Host Trace/Turn 上下文、终态回复校验、QBS Job 生命周期和任务临时文件清理，避免影响建页、回复交付与 QBS→QBV 交接。

## [0.6.61] — 2026-08-28

### 活页学习问题携题自动发送

- Share Shell 升级到 `share-shell-v2 / revision 4`，新增 `web_agent_auto_submit` 能力；页面可把完整学习问题以页面绑定、请求去重的 `qb-web-agent-v1` 协议交给官方 Web Agent。
- 新增待发送队列与可信 `ask-accepted` 确认：Web Agent ready 后仅发送一次，并继续校验官方 origin、精确 iframe source、`page_id`、`page_url` 与 `request_id`。
- 同步 Share Shell 文档和刷新/运行时回归测试，确保旧页刷新时保留正文、实时取数、Card Runtime、原 `page_id` 与公开 URL。

## [0.6.60] — 2026-08-28

### 既有活页解读、CSV 证据链与范式路由收敛

- 新增 `interpret` / `interpret_csv` 工作流：可在不下载 HTML、不暴露凭证的前提下读取既有活页定义与实时结果，并按需解析 `fast_query` CSV 引用用于指标计算。
- 新增新资产 CSV 材料化与单股严格证据化回复，统一数据证据、缺失值和终态回复校验，避免页面成功但回答仍依赖未验证字段。
- 强化 Direct / Fork 路由：完整范式池、逐维度能力证据和 task-scoped 凭据均 fail-closed；Fork 继承不足时在原路由内使用 Compose，不再静默改判 unmatched。
- 完善 QBS→QBV Handoff、Host-managed Turn 与任务生命周期衔接：复用原始 `task_id` / `turn_id` / `user_query`，保留 nullable `agent_intent`，追踪失败不阻塞业务执行。
- 增强 Playwright 与浏览器发现兼容性，并让分享弹层验收同时覆盖旧 `shareBtn` 和当前 iframe 页头 / fallback 分享入口；继续锁定桌面、390、320 及自定义反馈视口。

## [0.6.59] — 2026-08-27

### 实时页双通道文档同步

- 同步 `SKILL.md`、通用工作流、工具文档与 bespoke 指南：实时页可通过 Formula Package（`queryFormulaPackage` + `package_ids`）或 Data Grant（`queryDataGrant` + `grant_ids`）取数，两类凭证可同页混用且彼此独立。
- `tools/static_page.md` 对齐服务端 `is_live` 语义、平级关联字段与 notice 行为，并明确普通行情、估值、财务不得为了成为实时页而强行改写成公式。
- 新增 `tests/test_live_page_docs.py`，锁定核心通用定义及在线模板双凭证说明，避免文档再次退化为“实时页只等于公式包”。

## [0.6.58] — 2026-08-27

### stock 对比图单一 owner 与加载完成稳定验收

- `stock_analysis_instance_v1` 的 `#priceChart` 明确归原生 stock runtime 单独持有；`build_dashboard.py emit="panel_block"` 检测到该宿主与目标选择器时返回 `STOCK_CHART_OWNER_CONFLICT`，避免公式面板先画双线、随后原生 Data Grant 完成又清空容器。
- 新增 `scripts/stock_comparison.py`，以版本绑定、精确 seam、失败关闭且幂等的方式，把 Formula Package 基准序列并入原生 load/render/table 生命周期，支持双 Y 轴、各自单位和共同日期表格；宿主已有 ECharts 时不重复注入 CDN。
- 修复基准序列错误按 `{date,value}` 消费的问题，改为读取 data-kernel 正式 `{d,v}` 合同，并通过 `QB.fmtDate(p.d)` 归一化日期后与 Data Grant 交易日对齐。
- `verify_page.mjs` 在 runtime pending 归零后增加稳定窗口，要求最终 ECharts 实例与 canvas 仍存在，并静态拒绝两个 renderer 同时拥有 `#priceChart`；新增图表延迟消失、owner 冲突和 stock transform 回归测试。

## [0.6.57] — 2026-08-26

### Formula Package 日频日期轴归一化与共同交易日验收

- `QB.series()` 的正式可枚举 `{ d, v }` 合同保持不变；仅将存量 bespoke 页面使用的不可枚举 `date` 兼容别名对 `YYYYMMDD` 日频日期归一化为 `YYYY-MM-DD`，未知或非日频日期保持原值。
- 修复 Data Grant 使用 ISO 日期、Formula Package 使用紧凑日期时，同一交易日被拆成两个 X 轴键，导致个股与沪深300曲线错位、同日重复两行以及最新个股收盘价显示 `--` 的问题；不写死标的、日期或行情值。
- `verify_page.mjs` 新增股票对比序列共同有效交易日、最低重叠比例及最近共同点滞后检查，避免仅凭两条序列各自非空就误判页面已经对齐。

## [0.6.56] — 2026-08-26

### 存量页面数据内核刷新与股票对比强验收

- `static_page.py update` 在页面存在当前 marker 或可识别 legacy data-kernel 时，使用当前 QBV 的 `assets/data-kernel.js` 安全刷新内嵌内核；无内核页面保持不变，多重/异常命中 fail-closed，避免 Skill 已升级但旧页面仍运行旧内核。
- `QB.series()` 的 `{date,value}` 兼容别名因此能够真正进入存量 bespoke 页面，修复 Formula Package 基准序列已成功返回、页面却因继续读取旧 `{d,v}` 形状而出现 `undefined` 日期、空表格列和单线图的问题。
- `verify_page.mjs` 同时读取 `data_sources.benchmark_series` 和 `comparison.benchmark_series`；基准线缺失、右轴缺失、双 Y 轴缺失或表格列缺失都会阻塞浏览器验收，并兼容存量页面使用的通用主序列名“收盘价”。
- Formula Package transport 继续支持标准 SSE，并增加尾帧无终止空行、直接 JSON、声明 output 完整性校验等防御性兼容；这些是健壮性增强，不是本次线上问题的根因。

## [0.6.55] — 2026-08-26

### Formula Package 序列与股票对比页运行时兼容

- `QB.series()` 继续以可枚举的 `{ d, v }` 作为正式序列合同；同时提供不可枚举的只读 `date` / `value` 兼容别名，修复存量 bespoke 股票页错误沿用 Data Grant 点位形状时导致 Formula Package 基准序列静默丢失的问题。别名只映射实时返回的同一数据，不内置任何标的、日期或价格。
- `verify_page.mjs` 识别声明 `stock_analysis_instance_v1` 且配置 `benchmark_series` 的页面：浏览器验收要求个股与基准两条有效序列、基准使用右侧 Y 轴、双 Y 轴和数据表的两列名称齐全，避免 runtime 已 ready 但页面静默降级为单线仍通过验收。

## [0.6.54] — 2026-08-26

### 兼容 SkillHub 活动目录的 QBS bridge

- 新增唯一的 QBS peer-skill resolver：优先 `QBS_SKILL_ROOT`，其次同级 `quant-buddy-skill/`，最后同级 `quant-buddy-skill__skillhub/`；只检查精确目录及 `scripts/call.py`，不会扫描或误选 `quant-buddy-skill-backup-*`。
- `qbs_bridge.py`、资产库查询与公式包凭证导入统一使用 resolver。`QBS_NOT_FOUND` 现在返回查找目录、最终 call.py 路径和环境变量覆盖状态。
- bridge 生成的公式校验、grant 校验和实时路由 receipt 全部改为 task-scoped 系统临时目录；不再向共享 skill `output/` 根目录沉积一次性业务 JSON。

## [0.6.53] — 2026-08-25

### Trace Context 与 QBS Handoff 支持每轮 Agent Intent

- `trace_context.py begin / beginTurn` 接受并返回 canonical `agent_intent`，task-scoped Trace Context 分别保存首轮与当前轮值；旧 `qbv_trace_context_v2` 文件缺失字段时继续按 `null` 读取。
- `qbs_qbv_handoff_v1` 和 `beginHandoff` 可选恢复 Intent，Intent 缺失或不一致不会拒绝 Handoff、创建第二个 Turn 或改变页面 Job 幂等身份。
- QBS bridge 仅在继承 `newSession` 或同步 `beginTurn` 时传递 Intent，普通取数和业务工具通过同一 `turn_id` 解析权威值；追踪失败继续遵循现有 fail-soft 规则。
- `begin` / `beginTurn` 不再把追踪旁路的原始错误放入 Agent 可见 JSON；详细错误按 Task 写入临时 JSONL，页面取数、更新、验证和发布继续使用已提交的本地 Turn 上下文。

## [0.6.52] — 2026-08-24

### Card Runtime 去逐页硬编码与故障隔离

- `retrofit_card_runtime` 完整重建不再按 `page_id` 选择视觉，也不再携带真实页面 ID、标的、成本价、页面专属 output 或文案；必须显式提供 `visual_contract`，缺失返回 `CARD_VISUAL_REQUIRED`，合同无效返回 `CARD_VISUAL_INVALID`，未知 kind 返回 `CARD_VISUAL_UNSUPPORTED`，且禁止隐式降级为 `numeric-focus`。
- 新增八种参数化 Renderer：`numeric-focus`、`industry-ranking`、`event-flow`、`basis-structure`、`event-pulse`、`rotation-wheel`、`value-quality-map`、`recovery-evidence`。页面专属合同和脱敏 fixture 迁入打包排除的 `migrations/card-runtime/`，Skill 升级不会自动改写已有线上页面。
- `static_page.py` 改为仅在执行 `retrofit_card_runtime` 时懒加载 retrofit 模块；导入、合同、取数或验证失败均返回该命令的结构化错误，不影响 `new_page`、`update`、`publish_verified` 等其他流程，并保证 `update:true` 只在验证成功后执行。
- 兼容边界保持不变：`preserve_visual:true` 逐字节保留 template/style，成功写回继续使用原 `page_id`/URL，正式公共模板仍拒绝写回并返回 `TEMPLATE_WRITE_UNSUPPORTED`。

## [0.6.51] — 2026-08-24

### 跨 Skill Turn 同步纠偏与柔性失败

- `qbs_bridge.py` 以 `trace_context begin/beginTurn` 持久化的 Task/Turn 与用户原话作为跨 Skill 权威上下文，禁止内部工作描述覆盖同一 `turn_id` 的 `user_query`，避免触发 `TURN_IDEMPOTENCY_CONFLICT`。
- QBS `beginTurn` 同步属于审计旁路；非零退出、异常响应或记录失败只保留诊断，后续取数、公式、Grant 和活页业务工具继续携带规范 QBV 上下文执行。
- 新增真实 trace 形态的 query 漂移回归，以及 Turn 同步硬失败不阻断业务工具的回归测试。

## [0.6.50] — 2026-08-20

### TopN 回复合同纠偏与 validator 凭证收口

- TopN、选股、榜单、排名、全 A 与因子筛选页面优先使用 `generic_live_page_delivery_v1`，避免标题中的 PE、ROE、盈利或估值关键词误绑到单股七节回复模板。
- 默认 `config.json/config.local.json` 凭证改由 validator 子进程自行发现，`direct_deliver/publish_verified` 返回不再携带真实默认 key；仅显式本次调用覆盖保留进程内 `reply_validation_env` 合同。
- 新增 Top20/选股路由与默认配置、显式覆盖、命令串、参数文件凭证边界回归测试。

## [0.6.49] — 2026-08-20

### Direct 范式交付同步闭环 QBS→QBV Job

- `direct_deliver` 在取得字段一致的强终态 `direct_finalize` contract 后，从 QBS Handoff 的 task-scoped Trace Context 恢复真实 `turn_id`，自动写回 `target_skill_id + target_page_id + public_url` 并将匹配 Job 置为 `completed`。
- 没有 QBS Handoff 或显式 Job 身份的 QBV standalone 不查询、不修改 Job，返回合同保持不变；direct 数据查询失败也不会提前关闭 Job。
- 重复 direct 终态返回 `already_completed`，身份不完整、冲突或不唯一时继续失败关闭，避免网络重试重复创建或错误归档页面。

## [0.6.48] — 2026-08-20

### QBS→QBV Job 生命周期由确定性脚本自动闭环

- `qbs_handoff_adapter.py evaluate` 在发现匹配的 `qbs_qbv_job_v2` 时自动把 Job 从 `queued` 写为 `running`；没有 QBS Job 的 QBV standalone 保持无副作用。
- `publish_verified` 只有在页面已发布且公网验收通过后，才自动写回真实 `target_skill_id + target_page_id + public_url` 并置为 `completed`；重复回调幂等，Task 匹配不唯一时失败关闭。
- 新增显式 `fail-job` 终态入口和本地原子写入/锁，避免依赖 Agent 记忆手工调用 QBS 更新命令。

## [0.6.47] — 2026-08-20

### 薄适配器原样消费 QBS 已验证公式合同

- `qbs_handoff_adapter.py` 校验可选 `qbs_formula_runtime_contract_v1` 的公式左值、reads、执行参数和 fingerprint；有效时返回 `formula_runtime_action=register_exact`。
- QBV 页面 SOP 仍保持独立：只禁止重算 covered 公式；direct/fork/unmatched、ownership、Formula Package 注册、构建、发布与公网验收均不改变。
- 合同缺失时兼容旧 Handoff；合同被篡改时标记 unusable 并安全回退，不注册猜测或缩写后的公式。

## [0.6.46] — 2026-08-19

### 异资产 Fork 不再把目标页元数据覆盖回来源范式

- `fork_prepare` 在调用方未重复传 `title` 时，优先读取 `new_page` 已创建目标页的现有标题；目标页详情读取失败才使用完成资产替换后的来源标题，避免宁德时代页面被正式发布为“长江电力”元数据。
- 正式发布的 `description` 同步应用主资产替换，不再让进度页临时描述或来源资产文案残留；显式 `page_context` 也使用相同替换规则。
- 异资产 Fork 在生成 publish plan 前新增 `FORK_METADATA_SOURCE_ASSET_RESIDUAL` 门禁，标题、描述或显式页面上下文仍含来源主资产时拒绝发布。
- 新增真实故障回归测试，覆盖目标页标题保留、来源描述替换和 metadata 无来源资产残留。

## [0.6.45] — 2026-08-19

### 在 0.6.44 活页流水线上接入 QBS 已验证结果

- 新增薄适配器校验 `qbs_computation_capsule_v1` 与 `qbs_qbv_handoff_v1` 的 task/turn lineage、合同 fingerprint、artifact SHA256、receipt 和 role 覆盖度，输出 `covered/partial/unusable`。
- `covered` 直接复用 QBS 已物化结果，`partial` 只补缺失角色，`unusable` 无损回退 QBV 原有 QBS bridge；QBV 的 direct/fork/unmatched、ownership、构建、发布和公开验收职责保持独立。
- Handoff 恢复原 `task_id + turn_id`，避免同一用户问题重复创建 Turn；发布门禁继续验证实时查询结果，跨 Turn、缺失或篡改证据失败关闭。
- 完整保留 0.6.44 的本地 HTML 快照优先发布、同页 QBS 渐进增强、LIVE marker 与 Card Runtime 能力；合并不回退现有 preserve-HTML 流程。

## [0.6.44] — 2026-08-18

### 本地 HTML 活页化先发布渲染快照，再同页渐进增强 QBS

- `preserve_html_qbs_live` 改为两阶段写入：`upload` 先用来源页渲染快照创建稳定 `page_id`，`update` 先把快照写入原 `page_id`；随后才执行 QBS 路由、凭证、Runtime 和保真门禁，complete/partial 均通过 `updateStaticPage` 写回同一链接。
- 新增 `source_snapshot_html_file/source_snapshot_html_sha256` 合同和 `scripts/capture_rendered_html.mjs`。异步来源必须提供渲染完成且已冻结旧脚本的快照；捕获器保留当前 DOM/SVG/表格/表单状态并固化 canvas，避免托管后重新调用旧接口覆盖快照。
- partial 不再整页降级：已成功路线对应区域继续使用 QBS live，失败区域保持首次快照；全部失败或第二阶段更新失败时，活页仍显示完整快照，不再生成通用错误页或替代链接。
- 未转换 div 不再强制注入 `data-qb-live-mode="static"`；只有 QBS 成功区域需要 `data-qb-live-mode="live"` 和公式包/Data Grant tag，并显示低干扰 `● LIVE`。保真基线从未渲染 source 调整为渲染 snapshot，动态数值、表格和 SVG 不会因来源占位符而被误判为内容篡改。
- 响应新增 `snapshot_published_first`、`source_snapshot_published` 与 `publish_sequence`；保留 `transformation_status/source_html_fallback_published` 兼容字段，并增加快照哈希审计。普通 upload/update 和非 preserve 模式不受影响。
- preserve 入口不再预读 QBS 目标 HTML：即使目标文件尚未生成、缺失或不可读，也先完成快照 upload/update，再以 `PRESERVE_HTML_TARGET_READ_FAILED` 记录增强失败，确保链接仍展示原页面快照。

## [0.6.43] — 2026-08-18

### 本地 HTML QBS 活页增加可见 LIVE 徽标

- `preserve_html_qbs_live` 完整成功后由 `static_page.py` 自动注入标准可见徽标：默认仅在实时区域右上角显示低对比度 `● LIVE`，悬浮后再展开“QBS 实时计算/取数，刷新时更新”的说明；绝对定位且不进入文档流，避免挤压用户原页面布局。
- 徽标样式升级为 `<style data-qb-live-indicator-runtime="v2">`：颜色继承当前区域文字颜色，以低透明度背景/边框适配浅色和深色主题；同页重复 update 保持幂等，并可安全替换已知的 v1 标准样式。终态 `transformation_validation.visible_live_indicator` 返回版本、启用状态和两类 live div 数量。
- 保真 CSS 校验只忽略 marker 与内容都完全匹配的 QBV 标准样式；任意伪造 marker 或修改过的 CSS 仍按布局变化拒绝，不能绕过来源 CSS 合同。
- `partial` / `failed` 继续发布原页静态回退，但不会注入可见 LIVE 徽标，避免把静态内容冒充为实时区域。

## [0.6.42] — 2026-08-17

### 本地 HTML 活页化失败也保留原页，并声明 div 实时状态

- `preserve_html_qbs_live` 的目标 HTML 现在要求每个可渲染 `<div>` 声明 `data-qb-live-mode="static|live"`；公式包和 Data Grant 实时区域分别使用 `data-qb-live-tag="qbs-formula-package"` / `qbs-data-grant`，避免把静态内容误报为实时。
- 完全成功继续发布 QBS 实时版本；路由部分成功或转换/凭证门禁失败时，不再直接丢失交付，而是重新校验 `source_html_file` SHA256，把来源 HTML 的可渲染 div 标记为 static 后继续 upload，或更新原 `page_id`。来源文件缺失、不可读或哈希不一致仍拒绝覆盖。
- 静态回退只改 div 的运行时声明属性并移除错误 live tag，不改可见正文、CSS、布局、SVG、表格或脚本；`script/style/template/noscript` 与注释中的 `<div>` 文本不会被误写。
- 终态响应新增 `transformation_status: complete|partial|failed` 与 `source_html_fallback_published`；partial/failed 保留 `transformation_error`。专用回复模板按真实状态区分“QBS 实时版”和“原页静态回退版”。

## [0.6.41] — 2026-08-17

### 本地 HTML QBS 活页化使用专用终态交付合同

- `preserve_html_qbs_live` 无条件选用 `preserve_html_qbs_live_delivery_v1`，即使调用方显式传入通用模板，也不再把一次结构保真的数据链迁移扩写成行业研究报告。
- 新模板只交付结构/样式保真、非 QBS 数据链替换、QBS 实时刷新状态、`page_id` 与公开链接，不输出未绑定回复证据的业务数值、趋势、分位或投资判断。
- 该模式的终态 contract 新增 `require_page_id_in_reply:true`；validator 要求最终回复在公开 URL 之外单独包含准确 `page_id`，缺失时分别返回 `PAGE_ID_REQUIRED` / `PAGE_ID_MISSING`。
- `static_page.py update` 与 `upload/publish_final` 对齐：直接更新本地 HTML 时也会解析并返回专用回复模板合同，同时保持原 HTML、DOM、CSS 和可见正文不变。

## [0.6.40] — 2026-08-17

### 保持用户本地 HTML 不变的数据链 QBS 活页化

- `static_page.py upload/update` 新增显式 `transformation_mode:"preserve_html_qbs_live"`：用于用户已有本地 HTML 调用非 QBS 服务接口的场景，不走在线模板 fork，也不要求 QBS Handoff。
- 发布前校验来源 HTML 的文件 SHA256、非 QBS 接口已移除、非运行时 DOM/稳定属性、可见静态正文、内联 CSS 和标题文案未变，并复用实时路由、公式验证与 Grant 验证收据；直取数据使用 Data Grant，需要计算时要求已验证并注册公式包。
- 该模式自动禁用 Share Shell 注入/刷新，确保校验后的 HTML 就是最终上传 HTML；目标 HTML 必须包含可实际查询的 QBS package/grant 凭证、对应 Runtime 调用以及真实刷新绑定；失败在页面托管写请求前拒绝，成功响应附加不含 signature 的 `transformation_validation`。
- 测试覆盖本地 HTML 调用非 QBS 接口并动态刷新的最小场景；本版本暂不引入 Block Runtime 标记或 Block 持久化。
- `qbs_bridge.py validate_package_set` 在 QBS `summary` 输出只返回 `expression_id/data_id/status` 时，按同批公式顺序恢复 `variable_name` 并校验数量/名称冲突，避免成功公式被误判为 `REQUIRED_OUTPUT_MISSING` 而跳过注册与上传。
- QBV 验证切批与 QBS 工具合同统一为单批最多 **20 条公式**；21 条及以上必须拆批。

## [0.6.39] — 2026-08-12

- 增加 QBS companion 托管安装协调：检测到 `.managed-install.json` 且 manager/channel 为 `quant-buddy-skill/companion` 时，QBV 不再触发独立 GitHub tag 自更新，由 QBS 在 `newSession` 阶段统一管理。
- standalone updater 与 QBS Companion Manager 共享 skills 根目录的 `.quant-buddy-view.update.lock`，并在锁内重新检查版本，避免并发覆盖和降级；托管安装调用 standalone updater 时返回 soft skip。
- 自更新继续保留用户配置、输出和日志，并将 managed marker 纳入保护范围；新增 managed/standalone、共享锁与更新保留行为测试。

## [0.6.38] — 2026-08-12

### Turn 追踪失败不再阻断活页流程

- `trace_context.py begin/beginTurn` 在服务端 Turn 写入失败、响应异常或 task_id 不一致时，仍持久化本地 Task/Turn 上下文并返回 `code:0`。
- 返回值新增 `tracking_recorded` 与 `tracking_error` 供诊断；QBV/QBS 后续建页、更新、取数和发布继续执行。
- 本地 Trace Context 无法持久化仍保持硬失败，因为独立进程无法安全恢复后续业务上下文。

## [0.6.37] — 2026-08-11

### 官网托管活页页头与 WebAgent Preview 隐藏

- Share Shell 保持 `share-shell-v2`，revision 升至 `3`，新增 `official_header_iframe` 能力；整个可见页头改由官网 `/embed/live-page-header` iframe 托管，活页 Parent Bridge 继续执行刷新、收藏、分享、认证与移动 WebAgent 动作。
- 新增 `qb-live-page-header-v1` 双向协议，严格校验官方 origin、精确 iframe source、channel、version 和 `page_id`；页头 4 秒未 ready 时显示轻量 fallback，resize 仅接受 44–120px。
- 官网 WebAgent Preview 上下文不加载页头或预加载收藏 iframe；旧页头和 revision 3 Header Host 均可通过代理注入的 meta/style 从文档流中隐藏。
- revision 3 canonical artifact hash：`8d3463e9e96b6830958a04820da56f95352e99980cadb2010f0c6722ac507e88`。正文、Data Kernel、实时取数、Card Runtime、`page_id` 与公开 URL 仍不属于 Shell-only 刷新范围。
- 新版读取链统一为服务端 `listPages/getPageDetail`：`list/download` 固定 `mode=mine`，`templates/template` 固定 `mode=public`；旧服务端静态页/模板读取接口继续仅供旧 Skill 版本兼容。
- 公共范式池由服务端一次完成官方精选与社区的联合分页；新版不再客户端双请求合并。
- 公开详情统一提供下载链接、revision、公式包定义和安全 Data Grant 合同，供 direct/fork 使用。

---

## [0.6.36] — 2026-08-06

### 多轮追问 Turn 追踪

- `trace_context.py` 新增 `beginTurn`；当前 `turn_id/user_query` 按 `task_id` 持久化，独立 Python 进程可恢复。
- 公共请求自动发送 `x-turn-id`；`qbs_bridge` 复用同一 Task/Turn，并在追问切换后先同步 QBS `beginTurn`。
- 同一 Session 的后续用户消息先创建 Turn；更新既有活页继续复用原 `page_id` 与公开 URL。

## [0.6.35] — 2026-08-05

将活页页头升级为 Share Shell v2 能力契约：统一 Logo 鉴权后进入个人中心投研仓、投研仓收藏、移动端 75dvh“问一问” Web Agent、桌面端 Playground 跳转及 Agent 回答后的刷新/重载协议。新增 `assets/share-shell/contract.json`、revision 注入和六 Marker 标准化 SHA-256 工具；显式 `refresh_share_shell:true` 仍只替换 Share Shell 区块并保留正文、Data Kernel、实时取数与 Card Runtime。以后页头视觉或交互调整必须提升 revision、更新能力契约并通过刷新与通信回归测试。

---

## [0.6.34] — 2026-08-04

新增 `agent_model` 柔性采集与任务级贯穿：Agent 明确知道真实运行模型时可在 `trace_context begin` 显式传入，宿主也可通过可选环境变量 `QBV_AGENT_MODEL` 注入；两者都缺失或只有空白时保持为空，禁止猜测、询问用户或阻断活页流程。非空模型名会 best-effort 保存到 task-scoped Trace Context，后续独立 QBV 命令自动恢复并通过 `x-agent-model` 发送，QBS bridge 创建继承会话时也同步透传。上下文文件缺失、损坏或不可写均静默降级，不改变现有命令退出码。配套服务端审计在当前请求未携带模型名时，可从同 `task_id`、同认证用户的成功 `newSession` 记录柔性回填；反查发生在响应后的日志阶段，失败仍写入 `null`，不影响用户请求。

---

## [0.6.33] — 2026-08-04

提升活页进度版本的可追踪性：`update_progress` 未显式传 `change_note` 时，自动按页面状态、中文阶段标题和用户可见 `message` 生成不超过 200 字的修改描述，区分“进度更新 / 等待输入 / 进度完成 / 进度失败”；`final_publish` 阶段进一步区分“开始发布 / 完成发布 / 发布失败”。调用方显式提供的 `change_note` 仍具有最高优先级，正式 `publish_final` 未提供说明时默认记录“完成发布：正式活页内容已发布”，避免版本历史连续出现无法定位的“更新页面内容”。同时让 `publish_final` 的内部发布进度快照继承 `live_data_mode`、市场数据要求、资产与路由/公式/Grant 收据等结构化证据，避免正式发布成功但“开始发布”版本因证据参数丢失而写入失败。

---

## [0.6.32] — 2026-08-03

修复具体资产实时取数探测链：`fast_query` 改用接口支持的 `result_mode:"value"`，正确解包 `{code, data:{...}}` 响应中的 `results`、`asset_errors` 与 `field_errors`，资产名称归一化保留中日韩统一表意文字，避免中文资产被误判为 `TARGET_ASSET_MISSING`。统一 direct 与 fork 的运行时凭证发现逻辑，支持 `PACKAGE_ID/SIGNATURE`、`ROSTER_PACKAGE_ID/ROSTER_SIGNATURE`、`FUND_GRANT_ID/FUND_GRANT_SIGNATURE` 等带角色前缀的 JS 常量；模板声明但来源 HTML 未发现的凭证必须显式说明缩减原因，禁止把元数据残留静默带入发布合同。

公式包注册合同继续按平台能力接受最多 100 条公式，QBS 验证在同一包内按每批最多 20 条自动拆分，前批输出通过 `force_reusable_array` 保活。多批验证完成后生成绑定完整合同指纹、子收据路径及 SHA256 的包级聚合收据；发布门禁兼容旧单批收据，并严格校验聚合输出摘要、子收据唯一性、内容哈希及任务归属。版本测试改为校验 `SKILL.md` 顶层版本、metadata 版本与运行时解析结果动态一致，避免每次发版维护硬编码断言。

---

## [0.6.31] — 2026-08-03

新增具体资产证据闸门：点名资产时必须先通过 `resolve_asset_data` 验证平台 ticker 映射和用户所需数据角色，禁止依据上市状态、所有权、名称或市场惯例先验推断平台能力、代理资产、静态回退或页面结构；验证结果必须区分资产未映射、接口不支持、字段缺失和额度限制。建立正式的 `CHANGELOG.md` 治理与 Agent 阅读边界：维护、升级或排查版本差异时读取最新版本及相关历史，普通建页任务不默认加载全部历史；当前规则仍以 `SKILL.md`、`workflows/**`、`tools/**`、`guides/**` 为准。将历史版本说明从 `SKILL.md` 移入 changelog，同时保留仍有效的 Fork 数据通道继承硬规则。发布包和自更新流程现在强制包含 changelog，并新增对应测试；根目录打包脚本补充 `skillhub` channel 用法示例。

## [0.6.30] — 2026-08-01

资产实时页面统一先调用 `scripts/qbs_bridge.py resolve_asset_data`，按 `stockProfile → fast_query(snapshot) → fast_query(report) → 必需公式` 探测。`ASSET_NOT_FOUND` 等数据级失败不得直接静态回退；只有 `live_data_route_receipt_v1` 证明全部核心角色都已探测且均为数据级失败时，才能使用 `static_after_live_probe`。鉴权、配额、网络、协议或服务错误返回 `blocked`，禁止用静态页面掩盖。Grant-only、formula-only 和混合页面统一携带 route/grant/formula 结构化收据发布，禁止自由文本 waiver。

---

## [0.6.29] — 2026-07-31

同步 `SKILL.md` 顶层 `version` 与 `metadata.version` 至 0.6.29，并更新图片相关测试中的版本预期；该版本没有新增运行时规则。

---

## [0.6.28] — 2026-07-31

新增单一 A 股简单综合分析快速通道。完成 `trace_context.py begin` 后可直接调用 `static_page.py new_asset_page`，由 `skill_server /newAssetPage` 使用固定来源页和三份固定 Data Grant 合同生成调用者自己的实时个股页，并返回终态公开 URL；该分支跳过 `templates/new_page/fork`，也不要求 Agent 另跑 QBS 验证或自行注册 Grant。快速通道仅覆盖无定制栏目/版式、无额外指标/公式/图表、无对比/多标的要求的单一 A 股；其他请求继续原 direct/fork/unmatched 路由。

---

## [0.6.27] — 2026-07-30

`new_page` 在完整执行 `templates(recommend:"all")` 后还必须由 Agent 显式提交 `routing_decision`：fork 传本次 `items_summary` 中的 `source_template_id + reason_code`，unmatched 传最接近候选、实质能力缺口及原因。脚本核验候选属于当前 task、补齐候选标签快照并把决定与 `page_id` 写入既有 `routing-credential.json`。`publish_final` 在任何网络写入前复核该决定：已选 fork 但未执行 `fork_prepare` 时返回可恢复的 `ROUTING_RECONFIRM_REQUIRED`；确认模板确实不适用时可用显式 `routing_override` 改判 unmatched。`build_dashboard` 不受限制，旧任务无路由记录时保持兼容。

---

## [0.6.26] — 2026-07-28

修复 `emit:"panel_block"` 嵌入 bespoke 页面时的两处真实崩溃/误判（真实任务实测复现并核实过）：① `_RENDER_JS_TEMPLATE` 整体包一层 IIFE，`fmt`/`esc`/`normalize`/`colIdx` 等不再泄漏到全局作用域，不会再跟宿主 bespoke 页面自己的同名变量（如 `const fmt=...`）撞名报 `SyntaxError`——宿主页面不需要手工包 IIFE 就能安全共存；`_BOOTSTRAP_BLOCK_RE`/`_EMBEDDED_BOOTSTRAP` 同步补上外层 IIFE 的收尾。② `cmd_panel_block` 新增可选 `host_html_file`/`include_data_kernel` 参数：给了宿主页面路径会自动探测是否已有取数内核（marker 版或历史手写等价版，复用 `data_kernel_retrofit.py` 现成判断逻辑），检测到则跳过重复内联 `data-kernel.js`，避免同页两份内核顶层变量重复声明崩溃。③ `chart_edit.py::_extract_boot` 改用 `json.JSONDecoder().raw_decode` 定位 `BOOT` 边界，不再要求 `const BOOT = {...};` 后面严格紧跟 `let LAST_OUTPUTS`，marker 区块内部多出的空白/注释不会再让 `inspect` 误判 `legacy:true`。④ 修复 fork 流程 `decisions` 契约不一致（两次真实任务复现）：`fork_prepare` 之前只在 `review_update_params_file` 里写一个空 `"decisions": {}`，而 `required_decisions` 给出的 `decision_id` 又是扁平点号字符串（如 `roles.package.package_001.target_formulas`），导致 Agent 把它当提交用的 key 直接写，被 `apply_review_decisions` 以 `FORK_REVIEW_DECISIONS_INVALID` 拒绝。现在 `fork_prepare`/`fork_review_update` 改为写入 `build_decisions_skeleton()` 生成的嵌套占位骨架（`{"roles":{"<role_id>":{...}}}`），Agent 只需要在骨架里填空；同时修掉一个连带 bug——`fork_review_update` 原来每轮无条件把 `decisions` 重置成 `{}`，多角色分轮填写时会丢掉已经确认的同业映射，现在改成按最新 review 重新生成骨架，已填值会被保留。⑤ **fork 资产替换改为由 `target_asset` 驱动**（真实任务复现：Agent 连撞三次 `未在来源 HTML 找到替换项` 后放弃 fork、退回自建）。病根是职责分配——`fork_prepare` 本来就收到了 `target_asset`，却只把它记进 manifest，反过来要求 Agent 手写 `asset_replacements`，即让 Agent 去猜一个它从没见过、且流程明令禁止读取的 HTML 里代码究竟写成 `SH600900` 还是 `600900.SH`。现在改为：Agent 负责说"换成哪只标的"，脚本负责推导来源主资产（模板公式词频 + 标题）并扫描来源 HTML 得出代码的实际书写形态，**只替换页面里真实存在的写法**，这类报错结构上不再可能发生；只给代码时先反查同级 quant-buddy-skill 资产库补名字。多资产/指数类范式推不出主资产时 fail-closed 返回 `FORK_SOURCE_ASSET_AMBIGUOUS`，报错自带候选资产名、来源 HTML 中真实存在的代码写法和可照抄的调用示例，由 Agent 传 `source_asset` 指定。替换后主资产若仍残留，在写出工作 HTML **之前**就返回 `FORK_SOURCE_ASSET_RESIDUAL`（同业资产不在检查范围内，它们本就该由 `target_slots` 决策替换），不再等到发布成功后才发现文案还是源模板原样。`asset_replacements` 降级为可选覆盖，老调用零改动。

---

## [0.6.25] — 2026-07-28

`build_dashboard.py` 新增 `emit:"panel_block"` 局部产出模式——只生成带 `QBV_RENDER_JS_START/END` marker 的图表 `<script>` 片段（不生成整页 HTML），供 bespoke（手写）页面把折线/柱状/双轴/雷达图这类图表交给标准声明式引擎画：panel 加 `target_selector` 指向 bespoke 布局里已有的容器，渲染进去不包卡片外壳。`renderChart` 新增双轴（`dual_axis`+`right_series`）与迷你走势图（`sparkline`），新增 `renderRadarChart`（`type:"radar"`）。`_render_js_for_boot()` 统一了「整页启动 / 嵌入式启动」的选择逻辑，`_render_html` 与 `chart_edit.py::_patch_page` 共用，避免嵌入式图表被编辑后误换成会二次初始化 `QBShareShell` 的整页启动代码。`chart_edit.py::add_series` 新增 `axis:"right"` 参数。目的：终结「bespoke 页面里的图表只能整页手工补丁」——用这套局部产出模式重建模板后，图表可直接用 `chart_edit.py` 现成的定点编辑操作维护，不需要为 bespoke 页面另造一套编辑机制。`compile_bespoke_page.py` 新增非阻塞 lint，检测把行数据硬编码进 JS 调用参数（如 `setBar($("..."),[...])`）的写法，提示改用 `data-qb-bar-row` 属性驱动。详见 `guides/bespoke-page.md`「统一原则」一节。

---

## [0.6.24] — 2026-07-24

`single_stock_deep_dive_v1` 启用数据驱动柔性回复：公式验证成功后复用 `data_id`，按兼容 `readData` 模式每批最多10个补读模板所需值；Grant直接复用验证响应。整个过程不重算公式、不重查已注册 package/grant。终态 contract 绑定 `reply_data_evidence_v1` 文件与 SHA256；七节标题必须完整保留，有数据的模板字段必须输出，无数据整节使用标准说明。`feishu-group` 终态 contract 同时声明最多 5 张 Markdown 表格，模板用列表或行内文本承载其余数据；validator 成功后必须原样发送 `validated_markdown`。

---

## [0.6.23] — 2026-07-23

所有正式任务产物统一进入 `trace_context begin` 返回的跨平台 `task_temp_dir`；新 fork 固定执行 `fork_prepare → fork_review_update → publish_workflow`。Agent 只填写生成的 review-update 参数文件中声明的业务决策，不直接编辑标准 fork HTML/review，也不创建一次性辅助脚本。`fork_review_update` 生成绑定 task/page/manifest/review/HTML 哈希的 receipt；缺失、不完整或过期时，发布器在首次网络调用前 fail-closed。所有返回命令使用当前 `sys.executable`，不硬编码 `python`/`python3`。

---

## [0.6.22] — 2026-07-23

补强 Card Runtime retrofit 的日期与视觉保真：模板不再内置历史日期，hydrate 从嵌套输出中选择最新可用日期；已识别页面继续生成与内容语义匹配的专属视觉，不回退为通用三指标布局。详细契约见 `guides/essence-cover-card.md`。

---

## [0.6.21] — 2026-07-23

新增活页 UI/UX 系统指南，以“稳定体验骨架 + 可变内容表达”组织字体、主题 token、页面原型、模式库、响应式转换、实时状态和验收矩阵；`SKILL.md` 只保留按需路由，浏览器批注细节继续由 `ui-refinement` profile 与维护指南承载。

---

## [0.6.20] — 2026-07-23

分享海报预览新增 `data-qb-runtime-src` 合同，允许用户点击分享前保持空 `src`；静态预检与浏览器图片门禁只豁免显式声明且尚未赋值的运行时图片，普通正文图片仍必须提供非空 `src`。`fork_prepare` 会为旧版 `sharePosterImage` 自动补充该合同，不再要求任务临时塞透明占位图。fork 的 PE/PB 水位输出允许继承来源模板的明确算法与正整数窗口（如 `排序水位(...,250)` 或 `数值水位(...,750)`），不再强制统一改成250日，但仍必须通过 QBS 验证且禁止直接别名原始指标。Card Runtime 完整重建同时改为显式视觉合同并 fail-closed：未命中页面专属视觉、也未传 `visual_contract` 时返回 `CARD_VISUAL_REQUIRED`，不再自动挑前三个 outputs 生成三行指标卡；新建 artifact 必须声明 `data-qb-card-visual-kind` / manifest `visual_kind` 并通过 `--require-card-visual-contract`。`numeric-focus` 只在显式选择时可用，且必须是“一个主数字 + 最多两个解释项”，不能退化为三个等权矩形；新增 `basis-structure` 基差轴视觉作为首个合同化示例。

---

## [0.6.19] — 2026-07-22

新 fork 默认由 `fork_prepare` 生成 `fork_manifest_v2`、脱敏 HTML、credential-free review 和 publish plan；自动识别页面/Card Runtime 凭证、聚合相同合同并生成唯一 Marker。package role 明确区分模板接口原始 `source_contract.formulas/nodes` 与新包请求 `target_registration_contract.formulas/reads/begin_date`，来源 `nodes[].data_id` 不进入目标注册合同。Agent 只填写目标同业槽位、复杂跨资产公式及业务文案，`publish_workflow.py` 从目标注册合同派生验证与注册，并在第一次网络写入前检查 review、required outputs/reads、估值分位语义、Grant 合同差异和 Card Runtime 结构；v1 任务继续兼容，本版不修改图片门禁，不实现注册幂等。已发布范式卡的 Card Runtime 协议同时新增 `preserve_visual` 路径，只更新 manifest/runtime 与 ready 契约，逐字节保留原 template/style；`retrofit_card_runtime` 的独立验收固定使用 `--card-runtime-only`。禁止用通用三指标重建路径覆盖已有视觉 artifact；只有 artifact 缺失且明确选择 `numeric-focus` 时才允许生成数字主导卡片。

---

## [0.6.18] — 2026-07-22

`publish_workflow.py` 在 QBS 验证、注册和上传等网络写入前，先以假凭证运行 Card Runtime 结构预检，提前拦截空 manifest 凭证、缺少/空 `src` 的图片等结构错误；package/grant 的 `markers.package_id`、`markers.grant_id`、`markers.signature` 现在兼容单个字符串或非空字符串数组，同一次注册可扇出替换页面正文与 Card Runtime 中的多个唯一 marker，避免为同一数据合同重复注册公式包。

---

## [0.6.17] — 2026-07-21

`templates` 不再把完整候选池原样打到 stdout——响应改为 `item_count` + 覆盖全部候选的 `items_summary`（不是 top-N）+ 完整结果落盘产生的 `full_result_file`/`full_result_sha256`；完整候选（含 `agent_reply_hint`/`page_context`）落盘到系统临时目录，交由既有 `cleanup_task_temp_files` 自动回收。落盘失败（`TEMPLATES_PERSIST_FAILED`）或响应结构异常（`TEMPLATES_RESPONSE_SHAPE_UNEXPECTED`）时直接返回错误，不再退化为把完整结果打印到 stdout——这是为了修复"候选池被外层工具输出预算截断、又没有另存一份，导致误判 unmatched 走自建"的事故根因。`templates` 现在也需要 Trace Context（task_id）。

---

## [0.6.16] — 2026-07-21

模板接口开始返回来源公式原文。0.6.19 起这些语义只投影到 credential-free `fork-review.json`：主资产自动替换、同业矩阵生成槽位、复杂跨资产公式要求完整审核；Agent不再读取带来源 ID/Marker 的底层 runtime contract。

### 同期补充：Fork 数据通道继承

fork 的目标是替换标的并保持来源范式运行合同，不是重新设计数据层。来源模板某一角色使用公式包，目标页同一角色继续使用公式包；来源使用 `fast_query` / `stock_profile` / `composition_select` 数据授权，目标页继续使用同 kind、同 query_type、同响应形状的数据授权。禁止仅因“财务数据通常可走 fast_query(report)”就在 fork 中把来源财务公式包改成 grant，也禁止反向把来源 grant 改成公式包。只有 `unmatched` / 明确从零重建时才重新做通道选择；此时平台白名单报告期财务优先 `fast_query(query_type="report")`。

> 当前有效规则已保留在 `SKILL.md`「硬规则」中；本条仅记录其历史来源。

---

## [0.6.15] — 2026-07-20

新增活页正文图片上传/列表、可在当前页面点击放大的声明式 image panel、publish_workflow 图片 marker、fork 同页复制和浏览器图片门禁；PNG/JPEG/WebP 由服务端统一转为同域 WebP，发布必须保持图片与目标 `page_id` 同属。

---

## [0.6.14] — 2026-07-16

`data-kernel` 可在浏览器实时下载并解析 FastQuery `mode:"csv"`，自动 hydrate 为兼容的 `results[].fields[].series`；标准看板和构建期体检共用同口径，发布门禁等待 `QB_DATA_RUNTIME` 完成后再验收。

- 重复实时请求先 `interpret` 到已健康实时页时，返回 `runtime_state.already_live` 与只读 `verify_published` 下一步；禁止为重复确认另跑 QBS 或写页。

- 2026-11-06：实时候选在写入前及公网发布后、只读复验、实时版本恢复后，均要求浏览器真实数据请求、业务成功和ready渲染；写入前失败保留原页。Playwright/CDP均记录不含URL/凭证/正文的请求摘要，无请求不能凭合同绑定或手工ready对象通过。未处理页面异常也阻止交付。
- 2026-11-06：取数内核将同一QB API暴露为window.QB，修复自建页可用性检查误以为内核缺失、跳过实时加载的问题。


- 2026-11-06：发布参数省略 task/turn 时从可信宿主身份补齐，不再因旧持久轮次误拒新注册路线；显式身份冲突仍拒绝，宿主缺 turn 时不借用旧值。


- 2026-11-06：回退在写入及复用已确认 journal 前核对宿主原始请求的版本号，自动默认选择不能将 V1 改成 V2。成功回执增加 restored_version_id/restored_version_no，区分来源版本与新恢复版本；真实用户后续明确改选仍允许。


- 2026-11-06：发布研究状态与计划冲突时列出冲突字段并返回计划修订命令；CLI保留诊断字段，参数冲突不消耗修复预算、不触发方法页降级。补充零成交不能证明停牌及日偏离值与个股涨跌幅的字段边界。
