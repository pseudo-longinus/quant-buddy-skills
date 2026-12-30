# static_page — 静态页托管（上传 / 替换 HTML → 公开可分享链接）

纯备注或样式同页直写依据可信原请求核验原页版本、正文哈希与修改范围，保留原正文、标题、脚本、数据绑定和研究元信息，沿用已有图表及数据运行库。备注须为原请求引号内文本的独立节点（可用内联样式）；不得为通过新页面编译门禁顺带迁移运行时。混合研究、无基线或越界改动拒绝此维护路径；实际公开验收和任务侧维护回复校验仍然必需。

> **量化先答场景优先**：先按 [先答后建页](../guides/answer-first.md) 查询验证、发送完整非终止业务答案，再执行快页、模板或创建。此场景所有渠道均在页面验收和适用回复校验通过后补链接；本篇及工具 hint 的“立即发送模板/进度首链”要求不适用。URL 仅供内部继续执行，发布门禁保持不变。已有文件托管仍须实际首链交付及 file_confirm_delivery。


> QBS→QBV 旁路：`publish_verified` 可显式传 `qbv_job_id`、`qbv_job_file`、`turn_id`（或 `qbv_job_dir`）；`direct_deliver` 则可从 `beginHandoff` 持久化的 task-scoped Trace Context 恢复 Turn lineage。公网验收成功，或 direct 取得字段一致的强终态 `direct_finalize` contract 后，脚本自动把对应 `qbs_qbv_job_v2` 写为 `completed`；QBV standalone 没有 Handoff/Job 时行为完全不变。

## 两步原子自建页交付（`prepare_bespoke` + `ship_bespoke`，unmatched 首选）

新建 `unmatched` 自建实时页，QBS 发完完整首答后直接按两步交付，**无需手工分步调 `templates` / `new_page` / `execution_plan` / `bind_runtime_route` / `publish_verified`，也不再创建进度页**（新建页延迟首次上传：`prepare_bespoke` 零远端写入，`ship_bespoke` 本地五视口通过后一次直出 v1 正式页）：

1. **`prepare_bespoke @prep.json`**（一步完成路由记录准备 + 自动验证与注册 `packages`/`grants`；不上传任何进度页，返回含完整 `credentials`（`id`/`signature`/`public_skill_endpoint`/`sample_columns`）、`runtime_snippet` 与 `pending_routing_decision` 的构建上下文；同页原位更新仍传 `page_id`，绝不新建替代链接）：
```json
{
  "task_id": "<QB_HOST_TASK_ID>",
  "title": "最终业务标题",
  "user_query": "<原始问题>",
  "target_scope": {"kind": "multi_asset", "assets": ["贵州茅台", "五粮液"]},
  "grants": [{"name": "main", "contract": {"kind": "fast_query", "payload": {"assets": ["贵州茅台", "五粮液"], "query_type": "snapshot", "fields": ["收盘价", "PE_TTM"]}}}],
  "packages": [{"name": "screen", "contract": {"formulas": ["..."], "begin_date": 20250101, "use_minute_data": true, "reads": [{"output": "Top10", "read_mode": "last_column_full"}]}}]
}
```
> 提示：`grants` / `packages` 至少传一项（可直接复用 QBS 返回的 `qbv_contract_hint`）；若仅构建静态页显式传 `"allow_static": true`。**平台未收录标的/实时取数非系统级失败时**，可传 `"live_data_mode":"researched_static"`（不传 packages/grants/asset）走 LLM+宿主 Web Search 公开来源静态页直通：`ship_bespoke` 自动从 HTML `<section data-qb-sources>` 的 `https://` 链接（或参数 `sources` 数组）合成来源收据，误标 LIVE 会归一为 SNAPSHOT，详见 [researched-static-fallback](../guides/researched-static-fallback.md)。同任务已有合法收据会自动免重算复用；显式成员齐备且凭证注册成功时自动继承磁盘 `research-contracts/<task_id>.audit.json` 审计证据。可选 `out_file` 将纯净 JSON 原子落盘（避免 `> out.json 2>&1` 混入 stderr）。

2. **`ship_bespoke @ship.json`**（写完内容后一步完成：固定活页标准外框装配（自动接管官方页头/页尾/研报仓库/数据内核/凭证字典 `window.__QB_CREDENTIALS__`/`QBShareShell.init` 守护；裸 `header/footer/iframe/body` 选择器自动加 `.qb-bespoke-main` 前缀隔离）→ 占位符自愈编译 → 本地五视口验收（仅 1 次，写 OSS 前）→ 一次直出 v1（失败远端 0 写入）→ 公网冒烟 → 自动预填并校验回复草稿）。
   **新建自建研究页按题型分层路由（路线A editorial-v1 默认优先）**：研报/选股筛选、多股对比、财报估值、策略监控、盯盘/基差、市场状态、事件日历、常规复盘等**结构化看板题型**默认走 `editorial-v1` 编辑部版式——写 `body.html`（0 CSS/0 JS 语义正文，`prepare_bespoke` 返回 `editorial_v1.recommended=true` 时按其 `next_action` 与 [编辑部版式指南](../guides/editorial-ui-prompt.md) 创作）+ `data.json`（数据束，实时刷新在 `_liveSources` 按 role_id 声明），传 `ship_bespoke {"editorial_html_file":"body.html","editorial_data_file":"data.json","editorial_mood":"precision-light","editorial_theme_tokens":{"primary":"#1E3A5F","accent":"#EA580C","radius":"8px"}}`（mood 三选一 `precision-light|warm-paper|terminal-dark`，正文唯一 `<h1>` 须与 title 一致；正式装配/五视口验收/直出与既有门禁全部不变）；编辑部版式表达不了时传 `spec_file` 走 `hybrid-v1` 声明式规格（模板与字段见 [hybrid-v1 规范](../workflows/hybrid-v1-spec.md)）；`engine_recommendation.recommended_engine="bespoke"`（策略复刻/多维归因研究、交互式压力测试/参数模拟器/教育互动实验室、开放式深度专题研报）直接写 `content.html` 传 `html_file`；hybrid-v1 连续校验失败 2 次自动回退 `html_file`（legacy-html）：

```json
{
  "task_id": "<QB_HOST_TASK_ID>",
  "page_id": "page_xxx",
  "editorial_html_file": "output/qbv_draft/body.html",
  "editorial_data_file": "output/qbv_draft/data.json",
  "editorial_mood": "warm-paper",
  "editorial_theme_tokens": {"canvas": "#F4F8F6", "primary": "#065F46", "accent": "#D97706", "radius": "10px"},
  "title": "最终业务标题",
  "change_note": "首次发布实时活页"
}
```
（hybrid-v1 通道把前四个 editorial 字段换成 `"spec_file": "spec.json"`；legacy-html 回退通道换成 `"html_file": "content.html"`，其余不变。）

> **凭证字典（编译时自动注入，勿手抄签名）**：`window.__QB_CREDENTIALS__ = { endpoint: "https://.../skill", roles: { "<role_id>": { kind: "package"|"grant", id: "...", signature: "..." } } }`；content.html 里直接取 `CRED.roles.<role_id>.id/.signature` 与顶层 `endpoint`。独立 CLI 编译传 `task_id` 未显式传 `credentials` 时自动从 bespoke-build-context.json 注入。

## 历史版本与并发更新

```bash
python scripts/static_page.py versions @versions.json
python scripts/static_page.py version @version.json
python scripts/static_page.py rollback @rollback.json
```

| 命令 | 参数 | 结果 |
|---|---|---|
| `versions` | `page_id`；可选 `page`、`page_size` | 历史列表与 `current_version_id/current_version_no` |
| `version` | `page_id`，加 `version_id` 或 `version:"V1"` / `version_no:1`；下载时加 `task_id, download:true` | 目标版本、权限与凭证预检；下载校验 hash 后返回私有 `html_file` |
| `rollback` | 同 task/turn、`page_id`、目标版本、`expected_current_version_id`；可选稳定 `operation_id`、`change_note` | 原链接的新恢复版本和公网验收结果 |

`V1` 按 `version_no=1` 查询，不取列表第一项。恢复固定为 `restore_metadata:true, restore_tags:false, force:false, reactivate_credentials:false`：正文、运行绑定、标题、说明及回复元信息恢复，当前标签保留。凭证撤销/失效先停，不擅自复活。`code:0, written:true, verified:true` 才能说恢复完成。

原始请求指定的 V 号约束实际恢复目标；参数或自动默认选择不能覆盖原始请求，不匹配返回 `ROLLBACK_TARGET_CONFLICT`。只有用户后续明确新消息可以修改目标。成功结果与发布收据提供 `restored_version_id`、`restored_version_no`，新增恢复版本仍使用 `version_no`，两者不可混淆。

已经恢复到目标内容时仍调用 `rollback`，由工具完成本轮只读核验并返回 `already_current, written:false, verified:true`；不能凭旧收据或 hash 自行宣告无需恢复。当前可能是来源于 V1 的 V4，核验通过不新增 V5，回复按目标 V1 说明。

`ROLLBACK_PRECHECK_FAILED` 不发写入；`VERSION_CHANGED` 停止覆盖；`ROLLBACK_OUTCOME_UNKNOWN` 仅查询历史核对同 task、来源、顺序和 hash，不重发 POST；`ROLLBACK_PUBLIC_VERIFICATION_FAILED` 表示已写入但尚未验收，不再降级方法页。详见 [恢复流程](../workflows/page-version-restore.md)。私有预览 URL 不作为用户分享链接，不进入公开交接记录。

`download/interpret` 返回并记录 `expected_current_version_id`，Compose 草稿与后续更新须沿用该值。不要用发布前的新版本号替换旧编辑基线来绕过冲突。没有既有编辑基线的普通更新会先读取版本并传给服务端；版本号缺失则拒绝写入。受控文件流程的每次更新与失败恢复同样使用其读到的版本 ID。

## 计划、Compose与恢复

维护人员纠正已发布筛选页误配的单股回复合同时，使用 [受限回复合同纠错](../workflows/reply-contract-repair.md)。`repair_reply_contract` 默认只预览，不因缺证据自动降级；不修改公开页面或历史聊天。

明确只追加备注或修改样式、不做新研究的同页追问，公开验收后自动封存任务侧 `same_page_maintenance_v1` 维护确认合同。页面原有 `agent_reply_template`、page_context、Grant 及数据合同保留；未知或含新研究的混合要求仍使用原研究合同。必须读取返回的合同并按 `reply_validation_command` 校验最终回复，`valid=true` 后才发送 `validated_markdown`。页面验收成功只表示待回复校验，不代表任务完成。维护确认绑定当前 task/turn/page/version/hash，版本变化或不能核验时拒绝完成；该模板不可显式指定为页面模板。

`recover_snapshot` 接受 task_id、当前 plan_hash 和 roles（每项 role_id、validation_receipt_file），将已有验证数据绑定为同页快照并返回 compose_page 参数；不重试未知注册、不直接发布。可传现有标题和 panels 保留研究内容。详见 [同页恢复](../workflows/planned-delivery-recovery.md#同页恢复而非停留在失败页)。

`bind_runtime_route @params.json` 将当前 task/turn 的已登记 package/grant 角色绑定为路由，返回 `route_receipt_file`。缺路由时执行 Compose 返回的下一步；工具不重算、不重复登记。参数、兼容性和结构化原因见[已验证资源恢复](../workflows/validated-resource-recovery.md)。

`execution_plan`读取/显式修订目标计划；`compose_page`按绑定范围构建完整候选，可在 draft 顶层加 `presentation` 让模型手写安全布局、标准 renderer 渲染已验证面板（见 [Compose Presentation](../guides/compose-presentation.md)）；`materialize_snapshot`从已验证结果或本任务已登记运行时生成不可变数据快照，普通QBS公式收据返回`QBS_RECEIPT_NEEDS_BRIDGE`并转向同任务handoff恢复；`delivery_status`只读查看执行/交付状态，可用refresh_remote查询原页版本；`reconcile_delivery`依据服务端trace与写入合同核销确认未写入的拒绝，不直接发布。完整参数与错误恢复见[计划驱动交付](../workflows/planned-delivery-recovery.md)。

`always_deliver @params.json` 是**确定性保底发布出口**（`task_id` 必填，可带 `page_id`/`turn_id`/`user_query`/`title`）：预算耗尽或宿主收尾仍失败时，在同一 `page_id` 上发布可读保底页——一级保底复用已验证快照渲染零 JS 静态研究页（`verified_snapshot`，`SNAPSHOT` 徽标 + 数据日期）；二级保底在平台无数据时发布「公开信息保底版（实时量化数据暂未接入）」研究框架页（`methodology`/`static_content_only`，已有 `researched_sources_v1` 清单时走 `researched_static`）。每轮至多尝试一次；成功终态为 `degraded_published` + `fallback_level:1|2` + `soft_warnings`，可观测、不判失败、同链接可原位升级。仅 `PUBLISH_OUTCOME_UNKNOWN`（写入结果未知）或页面创建失败（无 `page_id`）两种极端情况保留进度页。

门禁分层速记：样式与结构规范类（设计根节点缺失、表格字号偏小、`blk_*` 锚点细节、`FINAL_DESCRIPTION_REQUIRED`——已改为按页面内容自动补写等）与合同命名不一致类（`PLAN_SNAPSHOT_CONFLICT` 子集放行、`RESEARCH_RANKING_CONFLICT`、`PRESENTATION_PANEL_MOUNT_MISMATCH` 自动挂载）都是**软警告**（结果附带 `soft_warnings`），引导最多一次修复，不再阻断发布；安全红线（凭证/危险脚本、冒充 LIVE、白屏）保持硬拦截并自动清洗。进度页已下线：公开链接不再出现「生成中/失败」进度页，`update_progress` 为本地 0ms no-op（不写远端）。

`update_progress` 已废弃远端写入：保留 `page_id`/`current_step` 参数兼容与既有 plan 的本地状态记录，返回 `operation:progress_deprecated_noop`、`public_page_updated:false`，绝不调用 `update` 往 OSS 刷进度页 HTML；计划任务的最终发布经 publish_verified 执行。

## 正文图片命令（0.6.15）

先有目标 `page_id`，再上传图片：

```bash
python scripts/static_page.py image_upload @params.json
python scripts/static_page.py image_list '{"page_id":"page_xxx"}'
```

`image_upload` 参数为 `task_id/page_id/image_file/logical_name`。本地只预检文件存在、扩展名为 PNG/JPEG/WebP 和 5MB 上限；真实 magic bytes、尺寸、转码和配额以服务端为准。成功响应的 `url` 是同页、同域、immutable WebP，必须用该绝对 URL 写入 HTML。

`image_list` 用于确认目标页资产为 active。Agent 不提供删除命令；发布失败遗留的 unused 图片由 growthX 后台两段式安全删除。公共 multipart helper 从 `common.headers()` 继承 `x-task-id/x-skill-version/x-skill-name/x-skill-channel` 后只覆盖 `Content-Type`，正文图片的审计上下文与其它接口一致。

> 把一份自包含 HTML 看板上传到对象存储，返回 `https://pages.quantbuddy.cn/...` 公开链接，任何人凭链接即可在浏览器打开。之后凭 `page_id` 管理（替换内容 / 列表 / 撤销）。
> **替换（`update`）只换内容、不换链接**：页面已经分享出去后想再补充/调整，重建 HTML 后 `update` 同一个 `page_id` 即可，URL 不变、访问者刷新就看到新内容，也不占用新的活跃页配额。
> **新会话路由**：简单单一 A 股综合分析在完整 QBS 非终止首答后用 `new_asset_page`；其他请求先答再查范式卡。所有量化场景只在页面验收及适用回复校验后发链接，direct/fork/unmatched 的页面归属与同页维护规则不变。已有文件托管沿其首链交付规则。
> 通过本地脚本 `scripts/static_page.py` 调用，页面管理命令凭 API Key 认身份（归属由 api_key 推定，优先级：参数 `api_key` > `QBV_API_KEY` > `config.json`）；每次用户任务先用 `scripts/trace_context.py begin` 建立 `task_id`——该步同样是后端写入、同样按 api_key 归属，必须与后续命令带同一个 key，否则整条链路的第一条记录会归到 `config.json` 的默认账号；后续命令通过参数复用并自动透传 `x-task-id`；`verify_card_runtime` 直连 URL 模式只做公开 HTML 验收。

## 端点

| 操作 | 方法 + 路径 |
|------|-------------|
| 单一股票快速页 | `POST /skill/newAssetPage`（脚本命令 `new_asset_page`；支持 A 股、港股和美股，asset 必填，task_id 由请求体 / `x-task-id` 透传） |
| 首链进度页 | 已下线：新建页走 `prepare_bespoke → ship_bespoke` 直出 v1；`update_progress` 为本地 no-op，不再调 `updateStaticPage` |
| 正式活页写入（内部步骤） | `publish_final` 只在 `publish_verified` 内部执行：先本地记录 `final_publish` 进度，再调 `updateStaticPage` 写正式活页；失败仅本地记录，不回写失败进度页。计划任务直接调用返回 `PUBLISH_VERIFIED_REQUIRED` 与 `next_action` |
| 分级验收发布 | 脚本包装：`publish_verified` 固定执行 `fork_validate → fork-local 浏览器门禁 → publish_final → public-smoke` |
| 已写入页复验 | 脚本包装：`verify_published`（task_id 必填，page_id 默认取计划目标页）只对已确认写入的目标页重跑 public-smoke 与版本/SHA 一致性检查；通过则记 verified=true。不改执行计划、不重新发布、不消耗修复预算；失败返回 failure_kind（`network_unreachable` / `content`）与诊断。publish_verified 因网络不可达返回 next_action=verify_published 时使用 |
| 上传 | `POST /skill/uploadStaticPage` |
| 替换 | `POST /skill/updateStaticPage` |
| 既有活页解读数据 | `GET /skill/getPageDetail?url=&need_data=true`（服务端读取绑定的公式包/Data Grant 最新数据，不返回 signature） |
| 下载 | `GET /skill/getPageDetail?page_id=&url=` 后由脚本直连公开 URL 下载 HTML |
| 列表 | `GET /skill/listStaticPages?page=&page_size=&scope=` |
| 撤销 | `POST /skill/revokeStaticPage` |
| 标签列表 | `GET /skill/listPageTags?tag_type=`（`scene` / `paradigm`；不传返回两类） |
| 自动打标 | `POST /skill/autoTagStaticPage`（LLM 识别场景/范式标签并落库；`dry_run` 只读预览、`force` 忽略缓存重打） |
| 发布到社区 | `POST /skill/publishStaticPageToCommunity` |
| 取消社区发布 | `POST /skill/unpublishStaticPageFromCommunity` |
| 模板列表 | `GET /skill/listTemplates?category=&status=&scene_tag_id=&paradigm_tag_id=&recommend_tag_id=&page=&page_size=` |
| 模板详情 | `GET /skill/getTemplate?template_id=`（或 `page_id=`） |
| direct 确定性交付 | 脚本包装：`direct_deliver` 调一次模板详情、下载公开 HTML、每数据源查询一次，再调 `finalizeDirectPage` |
| direct 终态 | `POST /skill/finalizeDirectPage`（API Key；校验 task、模板 revision 与同 task 实时查询证据） |

## 快页回复模式

`new_asset_page` 的本地可选参数 `reply_mode` 默认 `full_answer`，保持完整分析草稿。仅在完整业务首答已通过非终止消息实际发出时使用 `page_followup`，返回短草稿，验收后补一句页面说明和链接。此参数不透传服务端，也不作为首答送达证明；公开验收、SHA256 证据与宿主实际回复校验保持不变。未知模式在联网前报错。不能中途显示首答时使用默认模式。

`delivery_mode:"page_first_fast"` 是宿主单股快速通道专用模式，只能用于 `single_a_stock_fast`。该模式返回 `page_ready:true`、`page_ready_markdown`、`fast_reply_payload`，并把 `agent_reply_contract.terminal` 设为 `false`，要求页面先展示后继续生成分析。它不能与 `reply_mode:"page_followup"` 同时使用。普通调用和旧宿主继续省略该参数，保持现有 `terminal:true` 行为。

## 调用方式

```bash
# 简单分析一只 A 股、港股或美股并直接返回终态页面；先用 trace_context.py begin 获得 task_id
python scripts/static_page.py new_asset_page '{"task_id":"task_xxx","asset":"贵州茅台","user_query":"分析贵州茅台"}'
python scripts/static_page.py new_asset_page '{"task_id":"task_xxx","asset":"腾讯控股","user_query":"分析腾讯控股"}'
python scripts/static_page.py new_asset_page '{"task_id":"task_xxx","asset":"苹果公司","user_query":"分析苹果公司"}'

# 首次创建进度页（保留兼容老 fork 流程与存量脚本；新建自建页默认不再走此路径）
python scripts/static_page.py new_page '{"title":"贵州茅台估值质量分析","message":"正在确认活页方案"}'

# 进度页已下线：update_progress 为本地 0ms no-op（返回 progress_deprecated_noop，不写远端）
# 交互等待改由宿主对话承担；不再向同一 page_id 刷进度 HTML
python scripts/static_page.py update_progress '{"page_id":"page_xxx","current_step":"formula_validation","message":"正在验证实时数据"}'

# 必须等待用户决定时，把同一首链切为可恢复等待状态
python scripts/static_page.py update_progress '{"task_id":"task_xxx","page_id":"page_xxx","current_step":"formula_validation","page_status":"waiting_input","message":"等待确认市场口径","required_input":{"id":"market_scope","prompt":"请选择本页市场口径","options":[{"value":"a_share","label":"A股"},{"value":"hk","label":"港股"}],"resume_step":"formula_validation"}}'

# 用户回复后复用同一 task_id/page_id，从原步骤恢复
python scripts/static_page.py update_progress '{"task_id":"task_xxx","page_id":"page_xxx","current_step":"formula_validation","page_status":"running","message":"已确认市场口径，继续验证实时数据"}'

# fork 来源准备：自动脱敏凭证并生成 manifest v2、review 与 publish plan
# 资产替换由 target_asset 驱动；来源主资产与其在页面中的实际代码写法由脚本推导，不需要（也不该）自己猜
python scripts/static_page.py fork_prepare '{"task_id":"task_xxx","source_template_id":"page_template_xxx","target_page_id":"page_xxx","target_asset":{"name":"新标的名","code":"新代码"}}'

# decisions 已按角色预生成嵌套占位骨架（{"roles":{"<role_id>":{...}}}），只在骨架里填空；
# 不要新增/改写顶层字段，也不要把 required_decisions 里的扁平 decision_id 当 key 用。
# 先运行 review_update_command，再运行 publish_command
python scripts/publish_workflow.py '@D:\path\page.publish-plan.json'

# 上传（推荐用 build_dashboard 产物文件）
python scripts/static_page.py upload '{"html_file":"output/pages/dash.html","title":"沪深300异动看板"}'


# 也可直接传 HTML 全文（中文走 @file/SP_PARAMS 防 GBK 截断）
SP_PARAMS='{"html":"<!doctype html>...","title":"..."}' python scripts/static_page.py upload

# 替换已发布页面内容（链接不变；page_id 来自上次 upload/list）
python scripts/static_page.py update '{"page_id":"page_xxx","html_file":"output/pages/dash.html"}'

# 解读既有 QuantBuddy 活页：只传公开 URL，不下载/解析 HTML，不持有公式包或 Data Grant 凭证
python scripts/static_page.py interpret '{"url":"https://pages.quantbuddy.cn/pages/<owner>/<page_id>.html"}'

# 仅当 interpret 结果中存在 data.interpretation_bundle.runtime_data.grants[].data.mode="csv" 时立即运行；
# 默认读取上一条 interpret 写入临时目录的 sp_out.txt，下载 csv_url 并保留链接、补出可计算 results/series
python scripts/static_page.py interpret_csv '{}'


# 下载已发布页面的 HTML 再编辑（落盘到本地）
python scripts/static_page.py download '{"page_id":"page_xxx","save":"output/pages/back.html"}'

# 管理
python scripts/static_page.py list   '{"page":1,"page_size":20}'
python scripts/static_page.py revoke '{"page_id":"page_xxx"}'


# 如需打标签，可查询当前可用标签（场景/范式）
python scripts/static_page.py tags '{}'
python scripts/static_page.py tags '{"tag_type":"scene"}'

# LLM 自动打标（上传后给页面识别场景/范式标签并落库）
python scripts/static_page.py autotag '{"page_id":"page_xxx"}'
python scripts/static_page.py autotag '{"page_id":"page_xxx","dry_run":true}'   # 只读预览，不写库
python scripts/static_page.py autotag '{"html_file":"output/pages/dash.html"}'  # 上传前预打标（自动 dry_run）

# 发布到社区 / 取消社区发布（仅 owner 可操作自己的 active 普通页）
python scripts/static_page.py publish_community '{"page_id":"page_xxx"}'
python scripts/static_page.py unpublish_community '{"page_id":"page_xxx"}'

# 浏览官方精选+社区命中池 / 看某个范式详情
python scripts/static_page.py templates '{"recommend":"all","page":1,"page_size":20}'
python scripts/static_page.py template  '{"template_id":"tpl_xxx"}'

# direct：先把 templates 返回的 URL 发给用户，再只调用一次本命令
python scripts/static_page.py direct_deliver '{"task_id":"task_xxx","page_id":"page_xxx","template_revision":"sha256"}'

# 兼容底层入口：仅在已经单独完成全部实时查询证据时使用
python scripts/static_page.py direct_finalize '{"task_id":"task_xxx","page_id":"page_xxx","template_revision":"sha256"}'

# 批量快速验收范式卡 card runtime artifact，不跑整页多视口
python scripts/static_page.py verify_card_runtime '{"page_ids":["page_xxx","page_yyy"],"require_browser":true}'
```

## 单一股票快速页（new_asset_page）

`new_asset_page` 面向“简单分析一只 A 股、港股或美股并给我页面”这类窄场景。先用 `trace_context.py begin` 建立 new session，再调用一次本命令；不查询 templates、不创建进度页、不执行 fork，也不要求 Agent 另跑 quant-buddy-skill 验证或自行注册 Grant。

该入口由服务端生成页面副本后，标准模式由 QBV 下载一次 HTML，以模板正文主标题同步元数据和 HTML `<title>`；`page_first_fast` 直接使用 `newAssetPage` 返回的结构化标题与元数据，不下载或解析 HTML。标准模式已知个股模板的主标题由 `config.asset.name` 渲染；仅同步占位主标题和已识别的 `document.title` 赋值，保留正文布局、数据合同及来源模板。必要时只更新本任务新建的同一页面一次；已一致时不写入。未知运行时标题结构返回 `PAGE_TITLE_REWRITE_REQUIRED`，候选版本变化返回 `FAST_PAGE_TITLE_CANDIDATE_STALE`。随后用确定标题验收公开主标题和权威元数据；不一致返回 `PAGE_TITLE_POSTCHECK_FAILED`、`published:true`、`verified:false`，不自动重发或输出成功合同。

命令返回 `agent_reply_markdown_draft`：前五章是按飞书卡片约束排好的完整可见数据，整篇最多五表；综合观察章节只有唯一 `summary_marker`。标准模式由当前 Agent依据用户目的和前五章数据撰写综合观察并替换 marker。`page_first_fast` 还返回 `page_ready_data_markdown`（分析标题和前五章）、`page_ready_tail_markdown`（免责声明尾注）、`summary_heading` 和 `output_scope:"summary_section_only"`：Host 在页面 ready 时立即展示页面卡片与数据章节，搜索完成后 Agent 只生成综合观察章节，Host 再追加尾部。综合观察先回答用户目的，再融合数据关系与本轮可靠公开背景；说明印证、矛盾、观察条件和证据缺口，来源日期放在本节末尾，不另起“背景与关注点”。无需关键词分类、专用生成器或第二次工具调用；避免机械复述全部字段。走势类请求使用条件式判断，不输出确定涨跌承诺、目标价或精确买卖点。

参数：

| 字段 | 必填 | 说明 |
|---|---|---|
| `task_id` | ✅ | 本次 Trace task_id；CLI 同时通过 `x-task-id` 透传 |
| `asset` | ✅ | 单只 A 股、港股或美股名称或代码，如 `贵州茅台` / `600519.SH`、`腾讯控股` / `0700.HK`、`苹果公司` / `AAPL.O` |
| `user_query` | ❌ | 用户原始问题；省略时复用 Trace Context 中的 user_query，并原样交给当前 Agent作为第六章写作目标。调用方不得改写成笼统的“分析某股票”而丢失真实目的 |
| `ttl_days` | ❌ | 页面与固定 Data Grant 有效期 |
| `delivery_mode` | ❌ | `standard`（默认）或宿主单股快速通道专用的 `page_first_fast` |

适用边界：单一 A 股、港股或美股的简单综合分析/画像/行情估值财务概览、只需返回页面。服务端只按 `tkrsInfo.market_id` 区分：`1/2` 为 A 股、`8` 为港股、`18/19` 为美股；其他 market_id 当前不支持，不使用代码格式或刷新字段兜底。金额按标的原币展示，港美股画像或部分字段稀疏时页面只展示可用模块。若用户要求定制栏目或版式、指定额外指标/公式/图表、对比、多标的、指数、期货、选股或回测，继续走 `templates → direct/fork/unmatched`。

服务端固定生成 profile / market_series / financial_report 三份 Data Grant，并按 `(user, task_id, 标准标题)` 幂等。脚本在内部材料化 SHA256 绑定证据并生成回复草稿：stock profile 的稳定画像维度作为计算维度主证据，有效收盘价 CSV 补充日涨跌、均线和价格位置；两路均无可核验字段时才省略该节，并将后续可见章节连续编号。当前暂不输出消息面章节。默认模式成功返回 `reply_ready:true`、`agent_reply_markdown_draft`、草稿 SHA256、`agent_summary_request` 和 `agent_reply_contract.terminal=true`；`page_first_fast` 额外返回页面 ready 字段和 `fast_stock_reply_v1` 紧凑载荷，但合同明确非终态。该快速模板使用页面版本/hash 收据，不逐请求启动 Playwright；未知或变更模板仍回退浏览器验收。不要读取临时 evidence、扫描目录、运行 validator 或调用其它工具。命令完成前已 best-effort 上报终态并清理临时文件，不输出 HTML、grant_id、signature、package_id 或内部 `_profile`。

常见业务错误包括：`ASSET_NOT_FOUND`、`ASSET_NOT_ASHARE`、`SOURCE_TAG_NOT_FOUND`、`SOURCE_PAGE_NOT_FOUND`、`GRANT_REGISTER_FAILED`、`PAGE_UPLOAD_FAILED`。后端 `code != 0` 时脚本原样返回错误结构，不伪装成成功页面。

## 首链进度页（new_page / update_progress）

`new_page` / `update_progress` 是脚本侧的轻封装，不需要新增后端接口：`new_page` 上传一份“活页生成中”的 HTML（保留兼容老 fork 流程与存量脚本）；**进度页已下线**——`update_progress` 是本地 0ms 幂等 no-op（返回 `progress_deprecated_noop`、`public_page_updated:false`，保留 `page_id/current_step` 参数兼容与既有 plan 的本地状态记录，绝不调 `update` 写远端）。新建自建页默认走 `prepare_bespoke → ship_bespoke` 一次直出 v1 正式页（失败远端 0 写入），不再先写进度页再覆盖成 v2。

进度页约束：

- 不包含 `setTimeout` / `setInterval` / `location.replace` / `meta refresh` / `postMessage`；
- 默认接入 QuantBuddy 公共页头页尾，并套浅色 share shell theme；如内部调试确实不要页头页尾，可显式传 `ensure_share_shell:false`；
- 首链流程的最终正式活页走 `publish_verified`；其内部的 `publish_final` 保留普通 `update` 的 share shell 门禁。出错按返回的 `next_action` 处理。
- `new_page` 在当前 task 完成 `templates(recommend:"all")` 后，要求 Agent 显式传 `routing_decision`：fork 引用本次候选的 `source_template_id`，unmatched 指出最接近候选、受控 `reason_code` 与实质能力缺口。脚本校验并把决定与 `page_id` 写入 task-scoped `routing-credential.json`。
- `publish_final` 发布前只做本地进度记录（`final_publish` running/failed），不再把同一个 `page_id` 回写成进度页 HTML；公开页自始至终只承载正式内容或保底页。
- `publish_final` 在网络写入前复核路由：已选 fork 必须已有 `fork_prepare` 继承绑定或 `fork_compose` 借鉴绑定。fork 一经判定不得改判 unmatched；`routing_override` 会被拒绝。`build_dashboard` 对 inherit/inherit_augment 禁止整页构建；unmatched 自建整页也必须模型手写 bespoke HTML，`build_dashboard` 仅允许 `emit:"panel_block"`。
- 复用在线模板时，用同一 `task_id` 调 `fork_prepare` 生成 `fork_manifest_v2`、脱敏 HTML、`fork-review.json`、`publish-plan.json` 和任务级 `fork_task_binding_v1`。新流程由 publish plan 调用 `publish_workflow.py`；已准备的 v1 manifest 仍兼容。脚本继承来源模板的 `agent_reply_template`，manifest 负责校验来源 HTML SHA、来源凭证残留、核心栏目、必需输出与 Card Runtime。
- 异资产 `fork_prepare` 的正式发布标题按“显式 `title` → `new_page` 已创建目标页的现有标题 → 完成资产替换后的来源标题”解析；描述和显式 `page_context` 同步替换主资产。若 publish metadata 仍含来源主资产，返回 `FORK_METADATA_SOURCE_ASSET_RESIDUAL`，禁止覆盖目标页。
- 个股估值、宏观事件、行业主题、多资产比较、资金量化、基金产品、海外资产会按高置信 metadata 匹配专业骨架；无法匹配的新活页使用 `generic_live_page_delivery_v1`，不再退化成一句发布摘要。
- `reply_template_v2 + hybrid` 必须同时具备当前活页 `page_context` 和 `hybrid_composition`，缺一项正式发布直接失败；旧 v1 hybrid 兼容。
- `update_progress` 优先只传 `current_step + message`，脚本会自动把前序阶段标为 `done`、当前阶段标为 `running`、后序阶段标为 `pending`；不要在每次更新里复制一份可能过期的完整 `steps`。未传 `change_note` 时，页面历史版本会按“状态 + 中文阶段标题 + 用户可见 message”自动生成修改描述，最长 200 字；显式传入的 `change_note` 优先。
- 带 `task_id` 推进到 `package_register` 或更后阶段时，必须传 quant-buddy-skill 成功返回的 `validation_receipt_files`；`failed/deferred` 收据不能作为完成证据。无需实时验证的静态页传 `live_data_mode=static_content_only`；自由文本豁免参数已停用，传入会返回 `LEGACY_VALIDATION_WAIVER_FORBIDDEN`。
- 必须由用户决定口径时传 `page_status=waiting_input` 和 `required_input`；当前步骤标为 `waiting`，返回 `agent_reply_hint.interaction_required=true`。用户回复后必须复用原 `task_id/page_id`，以 `page_status=running` 恢复 `resume_step`。
- 进度快照默认显式上传空 `scene_tags/paradigm_tags`，防止临时文案触发自动打标；正式发布（`publish_verified`）不继承该抑制策略。
- `message` 会直接展示给用户，应使用“活页内容 / 准备实时数据 / 检查展示效果”这类产品文案，避免 `HTML`、`公式包`、`本地浏览器验收`、`page_id`、`URL` 等工程词。`feishu-group` 仍创建和更新进度页，但不得把其 URL 写进用户消息。

参数：

| 字段 | 命令 | 必填 | 说明 |
|---|---|---|---|
| `page_id` | `update_progress` | ✅ | 要覆盖的进度页 ID |
| `routing_decision` | `new_page` | 带 `task_id` 时必填 | fork：`{mode:"fork",source_template_id,reason_code,borrow_mode}`，其中 borrow_mode 为 `inherit/inherit_augment/compose`；unmatched：`{mode:"unmatched",closest_template_id,reason_code,reason}`。候选 ID 必须来自本次 `items_summary` |
| `title` | `new_page` / `update_progress` | ❌ | 页面标题，默认 `活页生成中` |
| `message` | `new_page` / `update_progress` | ❌ | 当前状态文案 |
| `current_step` | `new_page` / `update_progress` | ❌ | 当前阶段 ID，默认 `plan` |
| `page_status` | `new_page` / `update_progress` | ❌ | `running` / `waiting_input` / `done` / `failed`，默认 `running` |
| `required_input` | `new_page` / `update_progress` | `waiting_input` 时必填 | `{id,prompt,options?,resume_step}`；`options` 为可选 `{value,label}` 数组 |
| `steps` | `new_page` / `update_progress` | ❌ | 步骤数组；每项含 `id`、`title`、`status`、可选 `message`。默认不必传，脚本会按 `current_step` 自动推导状态 |
| `change_note` | `update_progress` | ❌ | 页面历史版本的一句话修改描述；不传时自动生成，显式传入时原样优先，最长 200 字 |

### Compose fork 参数速查（`intent_profile → research_templates → fork_compose`）

当 fork 来源页的运行合同无法直接继承、但仍可借布局/样式/渲染模式时，必须按以下三步执行。**不要**把 `borrowed_refs` 直接放在 `fork_compose` 顶层；脚本只接受 `borrow_plan.modules`。

1. `intent_profile`：`asset_scope.kind` 必须是 `single_asset|sector|index|market`；`sector/index` 还必须有 `name`。`dimensions` 非空，且每项必须同时包含 `user_term`、非空 `platform_dimensions[]`、非空 `method_terms[]`。

```json
{"task_id":"task_xxx","page_type":"多资产对比","asset_scope":{"kind":"sector","name":"A股白酒龙头","market":"A股"},"dimensions":[{"user_term":"实时行情","platform_dimensions":["price","change_pct"],"method_terms":["横向对比"]},{"user_term":"估值","platform_dimensions":["pe_ttm","pb"],"method_terms":["估值比较"]},{"user_term":"市值","platform_dimensions":["market_cap"],"method_terms":["规模比较"]}]}
```

2. `research_templates`：传 `template_ids:[source_template_id]`。成功响应的每个 `templates_summary[]` 都会返回可直接改写的 `fork_compose_example`；保留响应中的 `research_digest_sha256`。

3. `fork_compose`：从 `fork_compose_example` 开始修改。每个 `intent_profile.dimensions[].user_term` 都必须被一个 module 的 `dimension` 精确认领；至少一个 module 必须真实借鉴来源。借鉴模块使用 `borrowed_from:{page_id,ref}`，其中 `ref` 必须来自 `borrowable_refs`；原创模块必须用 `borrow_level:"original"` 并填写 `analysis_role` 与 `rationale`。

```json
{"task_id":"task_xxx","source_template_id":"page_source","research_digest_sha256":"<research_templates 返回值>","borrow_plan":{"modules":[{"module":"实时行情","dimension":"实时行情","borrow_level":"layout+style","borrowed_from":{"page_id":"page_source","ref":"section:essenceSection"},"adaptation":"沿用卡片结构，替换为目标股票实时行情"},{"module":"估值","dimension":"估值","borrow_level":"original","analysis_role":"估值对比","rationale":"来源未覆盖目标股票估值合同，原创实现"},{"module":"市值","dimension":"市值","borrow_level":"original","analysis_role":"规模对比","rationale":"来源未覆盖目标股票市值合同，原创实现"}]}}
```

收到 `COMPOSE_BORROW_PLAN_REQUIRED` 时，应直接使用响应里的 `example_borrow_plan` 修正后重试，不得停下询问用户，也不得把 running 进度页当成最终交付。
`publish_verified` 在普通 `update` 参数之外，透传给内部 `publish_final` 的字段：

| 字段 | 必填 | 说明 |
|---|---|---|
| `progress_message` / `final_publish_message` / `publish_message` | ❌ | 进入 `final_publish` 时的用户可见文案，默认 `正在完成活页生成` |
| `failure_message` / `progress_failure_message` | ❌ | 正式发布失败时回写到进度页的用户可见文案，默认 `活页生成遇到问题，请稍后重试。` |
| `change_note` | ❌ | 正式活页版本的修改描述；不传时默认 `完成发布：正式活页内容已发布`，不影响发布前后进度快照各自自动生成的描述 |
| `source_template_id` | ❌ | 本页复用的在线模板 `template_id/page_id`；继承回复骨架，不复制来源 `page_context` |
| `fork_manifest_file` / `fork_manifest` | `source_template_id` 存在时必填 | v1/v2 均可读取；新 `fork_prepare` 只生成 v2。发布前 fail-closed 校验来源 HTML、凭证、栏目、输出和 Card Runtime |
| `require_agent_reply_template` | ❌ | `true` 时启用 fail-closed 门禁；无法解析 Agent 回复模板则不发布正式页 |
| `routing_override` | ❌ | 不再支持 fork→unmatched。若传入会返回 `ROUTING_OVERRIDE_NOT_ALLOWED`，并提示继续 `fork_prepare` 或 `fork_compose` |
| `runtime_roles` | ❌ | `fork_compose`省略时固定为空数组，不继承来源模板runtime role；显式目标role必须具备`contract_fingerprint`和`validation_receipt_file`，否则返回`COMPOSE_ROLE_EVIDENCE_INCOMPLETE`。实时集合结果用package/handoff角色，并把结果合同的`selection_output`写入`required_outputs`；Grant只刷新已声明字段，不能覆盖结果重算 |
| `snapshot_roles` | ❌ | 当前任务已验证快照；QBS Handoff可先经`handoff_snapshot_bridge.py build`物化 |

默认步骤固定为：

`init` → `plan` → `template` → `formula_validation` → `package_register` → `html_build` → `verify` → `final_publish`。

典型流程：

```bash
python scripts/static_page.py new_page '{"task_id":"task_xxx","title":"中证500异动监控","message":"正在选择活页方案","routing_decision":{"mode":"fork","source_template_id":"page_template_xxx","reason_code":"same_paradigm_different_scope","borrow_mode":"inherit"}}'
python scripts/static_page.py update_progress '{"page_id":"page_xxx","current_step":"template","message":"已选择中证500异动监控活页"}'
python scripts/static_page.py update_progress '{"page_id":"page_xxx","current_step":"verify","message":"活页内容已生成，正在检查展示效果"}'
python scripts/static_page.py fork_prepare '{"task_id":"task_xxx","source_template_id":"page_template_xxx","target_page_id":"page_xxx","target_asset":{"name":"行云科技","code":"300209"}}'
python scripts/publish_workflow.py '@output/forks/page_template_xxx/page_template_xxx.publish-plan.json'
```

计划任务与 fork 的发布只走 `publish_verified`，由脚本一次完成发布前后验收；不要直接调用 `publish_final` / `update` / `upload`，它们对计划任务返回带 `next_action` 的错误。它在启动浏览器前完成 fork 来源、凭证 tuple、最终公式包输出和分位语义预检。manifest 的 `required_outputs` 必须真实存在于最终 HTML 所绑定公式包的输出 union 中；仅在 HTML 中声明 `QB_REQUIRED_OUTPUTS` 或其他同名字符串不能通过。若同一 `package_id` 对应多个 signature，则以 `credential_ambiguity` 拒绝发布。

成功结果会返回 `agent_reply_contract_file + agent_reply_contract_sha256`、`reply_draft_file`、`reply_validation_params_file` 和 `reply_validation_command`。严格数据模板还返回 `reply_data_evidence_file + reply_data_evidence_sha256 + reply_data_availability`。只把最终 Markdown 写入 draft 并执行返回的命令一次；validator 不接受手工重建的 contract。未显式覆盖账号时，validator 自行读取 `config.json/config.local.json`，发布器返回、命令串与参数文件均不得携带默认配置 key；显式覆盖只允许保留在进程内环境合同，CLI 与持久化结果统一脱敏。`valid=true` 时使用返回的 `validated_markdown` 原样交付。CLI stdout 保留阶段摘要；失败时另含 `failure_summary`（失败阶段、`failed_viewports`、最多 8 条 `issues` 原文、`repair_hints`），据此修复后按 `next_action` 继续，无需另读报告。完整结果写入返回的 `full_report_file`。

浏览器 profile：

- `full`：1440 / 390 / 320，结构或 CSS 大改时单独运行。
- `fork-local`：发布前 1440 / 320，检查布局、占位符、控制台和可选 Card Runtime。
- `public-smoke`：发布后单视口检查公网可达、核心内容、控制台和实时 hydrate，不重复完整布局验收。
- `ui-refinement`：标准三视口加公共分享弹层交互门禁；单独运行 `verify_page.mjs` 时，批注来自特殊宽高可追加 `--extra-viewport [name:]WIDTHxHEIGHT`，明确字号下限可追加 `--min-visible-font-px N`。详细流程见 [browser-feedback-refinement.md](../guides/browser-feedback-refinement.md)。
- `live-only`：direct/certified 页面只检查 Card Runtime hydrate。

Playwright 不在默认 Node 搜索路径时，设置 `QBV_PLAYWRIGHT_MODULE_ROOT` 为包含 `playwright/` 的 `node_modules` 根目录。设置 `CHROME_PATH` 可指定 Chrome/Chromium/Edge 可执行文件；若路径不存在，验收器继续自动发现本机浏览器并依次尝试 Chrome channel、Edge channel 和 Playwright 默认 Chromium。

发布前失败返回 `published:false` 且不会调用 `publish_final`；发布成功后公网冒烟失败返回 `published:true, verified:false` 并保留最终公开 URL。

fork 只要含任一公式包或数据授权，就使用 [publish_workflow.md](publish_workflow.md) 返回的 publish plan；Agent 不再拼 package/grant、Marker 或完整 workflow JSON。

## 公共页头页尾门禁

`upload` / `update` 在真正请求服务端前会做一次本地 preflight：

- 检查最终 HTML 是否有公共页头 `<header ... data-qb-share-shell>`；
- 检查最终 HTML 是否有公共页尾 `<footer ... data-qb-share-shell-footer>`；
- 缺公共页头 / 页尾时，直接在 `<body>` 顶部 / 底部插入 `assets/share-shell/`；
- 自动内联 share shell CSS、JS、分享弹层、QR runtime；
- `theme` 参数或 HTML 里已有的 `--qb-shell-*` 变量会被放到公共 CSS 之后，只改颜色不改布局；
- 已内联旧版公共运行时的页面，会在发布前升级到新版截图优先分享海报和复制链接按钮；
- 清理旧正文二维码、旧 `setupShareShell()`、旧 QRCode CDN、旧 `site-footer`；
- 如果仍残留 `QB_SHARED_`、`__QB_LOGO_SRC__`、`shareQrCanvas`、`手机扫码查看`，拒绝上传/替换。

返回 JSON 会带 `share_shell` 字段，说明是否检查以及自动补了哪些内容。默认必须开启；仅内部调试可传 `"ensure_share_shell": false` 跳过。

## 范式卡 artifact 快速门禁

`upload` / `update` 可传 `verify_card_runtime:true`。脚本会把最终 HTML 写入临时文件，执行：

```bash
node scripts/verify_page.mjs <html> --card-runtime-only --require-browser
```

这条路径只验收嵌入的 card artifact，不跑整页多视口，因此适合模板库批量回归。检查项包括：

- `template[data-qb-card-template]`、`style[data-qb-card-style]`、`script[data-qb-card-manifest]`、`script[data-qb-card-runtime]` 齐全；
- runtime 不主动 `fetch` / `XMLHttpRequest` / `EventSource`，不依赖完整页面 DOM；
- manifest 的 `required_outputs` 能通过 `queryFormulaPackage` 返回；
- 独立空白宿主中调用 `QBCardRuntimeV1.mount/hydrate(root, outputs)` 后不空白、不残留长期占位态。

已发布/官方精选页可批量跑：

```bash
python scripts/static_page.py verify_card_runtime '{"page_ids":["page_xxx","page_yyy"],"timeout_sec":180}'
```

返回会包含每张卡的 `artifact_text`、`required_outputs`、`problems`，并把逐项 HTML/JSON 和 `summary.json` 保存到 `output/card-runtime-verify/<timestamp>/`。长任务中途失败时，已完成项仍会留在该目录。

完整重建已有页面的 artifact 时，`retrofit_card_runtime` 不再提供通用三指标兜底：

```bash
# 已有好看的 artifact：只升级 manifest/runtime/ready，逐字节保留 template/style
python scripts/static_page.py retrofit_card_runtime '{"page_id":"page_xxx","preserve_visual":true,"update":false}'

# artifact 缺失或要求完整重建：必须显式给 visual_contract
python scripts/static_page.py retrofit_card_runtime '{"page_id":"page_xxx","visual_contract":{"kind":"numeric-focus","title":"风险温度","description":"一个主数字，两项解释指标。","metrics":[{"label":"风险分","output":"risk_score","format":"number1"},{"label":"波动率","output":"vol","format":"pct-smart"}]},"update":false}'
```

未传合同返回 `CARD_VISUAL_REQUIRED`；字段缺失、数量越界或引用不存在的 output 返回 `CARD_VISUAL_INVALID`；传入尚未实现的 kind 返回 `CARD_VISUAL_UNSUPPORTED`。支持 `numeric-focus`、`industry-ranking`、`event-flow`、`basis-structure`、`event-pulse`、`rotation-wheel`、`value-quality-map`、`recovery-evidence`；完整重建会自动追加 `--require-card-visual-contract` 严格验收，`preserve_visual:true` 为兼容旧 artifact 不启用该门禁。

`retrofit_card_runtime` 传 `update:true` 时按普通页面写回（等价于 `update`，保持同一 `page_id`/URL）。若目标已被后台转成 published template（`template_status=published` 或 `is_template=true`），本 skill 不支持写回，返回 `TEMPLATE_WRITE_UNSUPPORTED` 而不会尝试任何改写；只重建 artifact 而不写回，可传 `update:false` 自行处理后续发布。

## 自动打标（`autotag`）

上传/更新后，用 LLM 识别页面涉及的**场景标签**（从后台维护的固定场景里选，选不中留空）和**范式标签**（命中已有或按需新增），写入页面。独立旁路命令，**与上传本身互不影响**。

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `page_id` | string | 二选一 | 给已上传页打标（服务端读回该页 HTML） |
| `html` / `html_file` | string | 二选一 | 上传前预打标（自动 `dry_run`，只返回建议、不落库；`html_file` 相对路径基于 skill 根） |
| `dry_run` | bool | ❌ | 只读预览：只返回建议标签、不写库（安全看效果） |
| `force` | bool | ❌ | 忽略内容缓存强制重打（默认内容未变直接返回上次结果） |

- 正式打标返回 `scene_tags` / `paradigm_tags`；`dry_run` 返回 `suggested_scene_tags` / `suggested_paradigms`。
- 均附带 `primitives`（原语证据）、`confidence`、`new_paradigm_candidates`、`reasoning`。
- 场景标签是后台维护的固定集，模型只能选不能新建；范式标签可命中已有或由模型新增。

```bash
python scripts/static_page.py autotag '{"page_id":"page_xxx"}'                  # 正式打标
python scripts/static_page.py autotag '{"page_id":"page_xxx","dry_run":true}'   # 只读预览
python scripts/static_page.py autotag '{"page_id":"page_xxx","force":true}'     # 忽略缓存重打
python scripts/static_page.py autotag '{"html_file":"output/pages/dash.html"}'  # 上传前预打标
```

> 范式库需先由后台一次性初始化（`POST /skill/seedParadigmTags`）；该初始化为一次性运维动作，不在本 skill 暴露。

## 下载 / 取回 HTML 再编辑（`download`）

把一份**已发布**的页面拉回本地再编辑，然后 `update` 同一个 `page_id` 覆盖。
取数链路：脚本先调统一页面详情接口鉴权拿到公开 `download_url`，再**直连 OSS** 下载 HTML
（OSS 对象 public-read）——字节**不经服务端**，因此不占服务端带宽。下载后会本地算一遍
`sha256` 与服务端记录比对（`sha256_match`）。

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `page_id` | string | 二选一 | 要下载的页面（来自上次 upload / list） |
| `url` | string | 二选一 | 页面公开链接（会自动从中解析 page_id） |
| `save` | string | ❌ | 落盘路径（相对则相对 skill 根）；不传则把 `html` 放进返回 JSON |
| `target_block_id` | string | ❌ | 单区块维护时使用当前 `page_blocks` 中的真实 ID；锁定后返回 `target_block` |
| `expected_current_version_id` | string | ❌ | 锁定目标时传入区块目录返回的版本 ID，防止发现目标后页面已被更新 |
| `final_response` | boolean | ❌ | 默认 `false`。仅保留给普通自有页面只读兼容；published template direct 禁止使用 |

返回（save 时）：`{ code:0, page_id, owner, title, description, url, agent_reply_template, size, sha256, sha256_match, saved_to }`

WebAgent 当前轮的「把某某那块改一下」匹配多个区块时，`block_target_clarification` 列出候选；尝试锁定或写入会返回 `BLOCK_EDIT_TARGET_AMBIGUOUS`，应先请用户指明。

声明语义区块的页面同时返回 `page_blocks` 和 `block_edit_rule`。先用 `interpret` 确认原位维护权限，再依照目录选择并锁定唯一目标；有歧义先向用户确认。详见[区块维护](../guides/page-blocks.md)。

默认返回 `agent_reply_hint`（`terminal:false`、`resource_role:existing_page`），即使页面带有 `agent_reply_template` 也不能据此最终收口。普通自有页面显式传 `final_response:true` 时仍可返回兼容只读终态；published template direct 必须走 `direct_deliver`（兼容底层入口为 `direct_finalize`）。

## Agent 回复协议：hint 与 terminal contract

- `templates` / `template`：只返回 `agent_reply_hint`，`resource_role=source_template`。普通渠道 direct 精确命中时，列表 URL 必须在下一次工具调用前先发给用户；`feishu-group` 的 hint 带 `delivery_policy.emit_intermediate_url=false`，禁止发送列表 URL，并直接调用 `direct_deliver`。fork 的 `download_url` 只是来源输入。
- direct 命中：运行一次 `direct_deliver`，由脚本读取一次模板、按当前 package/grant 各 query 一次并调用一次 `direct_finalize`；成功返回 `agent_reply_contract.terminal=true` 和 `delivery_trace_id`，且不改模板生成 Trace 字段。
- `fork_prepare`：只返回脱敏工作 HTML、manifest v2、review 和 publish plan 路径，不主动暴露只读来源 HTML 路径或来源凭证；它是 fork 输入，不是完成证据。
- `list` / 默认 `download`：只返回 `agent_reply_hint`，`resource_role=existing_page`。
- `new_page` / `update_progress`：始终非终态；即使继承了回复 metadata，也会抑制 `agent_reply_contract`。普通渠道的 `waiting_input` 会额外返回 `interaction_required=true`、`required_input`、原 `task_id/page_id/public_url` 和 `resume_step`；`feishu-group` 不返回 hint `public_url`，澄清消息也不得带链接。两者都只授权一次澄清停顿，不是业务完成证据。
- 成功的 `upload` / `update` / `publish_final` / `publish_verified` / `direct_deliver` / `direct_finalize`：返回 `agent_reply_contract`，包含 `terminal:true`、`operation`、`page_id`、`public_url` 和 registry 中的 `reply_render_policy`。`feishu-group` 还包含 `delivery_policy:{channel:"feishu-group",emit_intermediate_url:false,terminal_url_format:"quantbuddy_playground",max_markdown_tables:5}`，并把 contract `public_url` 转为 `https://www.quantbuddy.cn/playground/<owner>/<page_id>`；原始 pages URL 仅供内部发布与验收。启用 `reply_data_policy_file` 的模板还附加 SHA256 绑定的 `reply_data_evidence_v1` 和字段级 `reply_data_availability`；direct 路径只复用本轮 package/grant 查询结果，不增加接口调用。validator 会在飞书终态发送前统计 Markdown 表格，超过限制即返回 `MARKDOWN_TABLE_LIMIT_EXCEEDED`。
- 只有终态 contract 可以触发最终回复；其中 `required=true` 时才要求读取 Markdown 回复骨架。任何 hint、来源模板 metadata 或 `terminal:false` 都表示必须继续工作。
- `publish_final` 会 fail-closed 校验同一首链 `page_id` / URL、排除来源模板 URL；fork 还要求有效 manifest、禁止任一来源 package/grant 残留，并检查核心栏目、必需输出、Card Runtime 和用户自己的实时凭证。

## 权限 / 权责（is_test 内部互通）

归属由 `api_key`（Bearer）认定。两类对象、两套口径：

**A. 自己的页面**（upload / update / download / list / revoke / publish_community / unpublish_community）

- 默认：所有操作**只针对本人页面**。
- `is_test=true` 的用户（内部）可以：
  - `download` / `update` **其他 is_test 用户**的页面（按 page_id / url）；
  - `list` 传 `scope=test_all`（或 `all=1`）列出**全部 is_test 用户**的页面（items 带 `owner`）。
- 对**普通（非 is_test）用户**的页面：跨用户访问一律 `FORBIDDEN`。
- `revoke`（撤销）**不开放**跨用户，始终仅本人。
- `publish_community` / `unpublish_community` 是用户主动公开/取消公开动作，也**不开放** is_test 跨用户互通：只能由页面 owner 操作自己的 active 普通页。

**B. 官方精选 / 公共模板**（templates / template）—— 全员可读、写操作受限

- **浏览 / 复制**对**全体登录用户**开放：`templates` 列表 + `template` 详情都凭 api_key 即可读。
  - 发现口径统一为后台推荐标签 `recommend:官方精选`：只要页面带该标签就会进入列表/详情。
  - 不再要求 `is_template=true` 或 `template_status=published`；这些字段只是历史兼容/后台管理字段，返回时用于展示真实状态。
- **写操作本脚本不暴露**，按权责分两类，记住边界即可：
  - 官方精选标签、旧模板元数据、上下线、删除等由后台管理端（growthX）维护；本 skill 不开放任意 `recommend` 标签写入。
  - 把**某个已有用户页面**转成旧公共模板（就地翻 `is_template`，**page_id 与分享链接均不变**）：仍是后台管理端动作，不在 skill 侧。
- 本 skill 对官方精选只做 **「读取 + 复用」**：浏览 → 看详情拿 `download_url` → 直连 OSS 取 HTML →
  改成自己的内容 → 用 `upload` 发布成自己的页面（见下「官方精选：读取 / 复用」）。

```bash
# 仅 is_test：列出全部 test 用户的页面
python scripts/static_page.py list '{"scope":"test_all"}'

# 仅 is_test：下载并覆盖另一位 test 用户的页面
python scripts/static_page.py download '{"page_id":"page_other","save":"output/pages/x.html"}'
python scripts/static_page.py update   '{"page_id":"page_other","html_file":"output/pages/x.html"}'
```

## 提交与复制时的资源归属

上传、更新和恢复页面时，实际使用的数据授权、公式包必须属于页面所有者；管理员维护他人页面时，目标是该页原所有者，而不是管理员自己。沙箱实例本身暂不检查或转接归属；`sandbox_data` 若作为已登记数据授权使用，仍校验该授权的 owner，不改变沙箱隔离规则。

提交失败仍读取既有 `code/error_code` 和 `message`（必要时查看 `conflicts` 与 `next_action`）。`PAGE_RESOURCE_OWNER_MISMATCH` 时按 message 修复：用页面所有者的 API Key，按原查询参数/公式注册独立资源，再同时替换正文、`data-qbv-stock-instance`、Card manifest 顶层及嵌套引用的 ID 和 signature 后重提。不能只改页面用户名或 ID；不能删掉分析内容以通过检查。无法使用目标身份时联系页面管理员。`PAGE_RESOURCE_NOT_FOUND` 需补齐真实资源；`PAGE_RESOURCE_CHECK_FAILED` 属于核验不可用，原样稍后重试，不自动重复注册；`PAGE_RESOURCE_BINDING_UNREADABLE` 则先修正 HTML/脚本/JSON 中的明确绑定，不能当作网络问题反复重试。

同一个 `grant_id` 仅允许绑定一个有效活页（含软删但未撤销的 `active` 页）；`rollback` 恢复旧版本、提交模板或发布/更新新页时同样校验该规则。收到 `DATA_GRANT_ALREADY_BOUND` 时读取 `error.conflicts`、`error.next_action` 与 `message`：
- 若为新建、复制或独立活页：按原 `kind` 与 `payload` 用页面所有者 API Key 重新调用 `data_grant.py register`（同任务下须传 `"force_new":true` 跳过旧页本地收据复用），取得新 `grant_id` 与 `signature` 后，同步替换正文、`data-qbv-stock-instance` 与 Card manifest 顶层及嵌套引用中的 ID 和 `signature` 再重提；
- 若本意是维护 `conflicts` 对应的原活页：改为调用 `static_page.py update` 并传入原 `page_id`；
- 禁止仅改 `grant_id` 不换 `signature`、删除数据展示或降级为静态内容、或撤销仍在使用的其他活页授权绕过。

活页初始化时应在同一次打开窗口内并发完成所需取数请求，避免由无浏览器访问的外部脚本高频孤立轮询同一页面的 `queryDataGrant`/`queryFormulaPackage`（以免触发后台访问一致性异常告警）。页面前端遇到 `OWNER_INSUFFICIENT_POINTS`（所有者积分不足且未命中缓存）时应做局部明确提示并停止自动重试。

页面管理员也不能直接绕过检查。仅当任务明确需要转接原资源时，使用新命令：

```bash
# 默认只预览；不传 html_file 时读取现有页，传入则检查拟提交内容
python scripts/static_page.py resource_transfer '{"page_id":"page_xxx","html_file":"output/pages/updated.html"}'
# 说明预览的原/目标用户、共享页面及后续取数计费影响，取得用户明确确认后执行
python scripts/static_page.py resource_transfer '{"page_id":"page_xxx","html_file":"output/pages/updated.html","confirm":true,"confirm_token":"<预览原样返回的token>"}'
```

接口为 `POST /skill/transferStaticPageResources`。新建页可省略 `page_id`、提供 HTML 及 `target_user_name`（默认管理员自己）；已有页的转接目标固定为实际页面所有者，不能自行指定其他人。转接不发布页面，完成后仍须按原流程提交和验收。它会更改原资源 owner 和后续取数扣费用户，影响共享该资源的页面；不会复制资源或轮换签名。未取得明确确认时不得自动携带 `confirm:true`；`RESOURCE_TRANSFER_CONFIRMATION_CHANGED` 时必须重新预览。`is_test` 不等于页面管理员。

一键复制/另存给用户采用独立资源：为目标用户重新注册实际依赖，替换全部 ID/签名后再发布，并再次核验归属；不得把源资源直接转接给目标，也不得因可凭签名取数就复用源用户的资源。未知依赖或未完成重绑定时不交付成功链接。

## 官方精选：读取 / 复用（`templates` / `template`）

官方精选 = 后台打了推荐标签 `recommend:官方精选` 的优质页面。接口沿用 `templates` / `template` 的历史命名，但发现口径已经是纯标签：不再要求 `is_template:true` 或 `template_status:published`。
本 skill 侧的用法是「照着现成精选页做一份自己的页」。

**1) 浏览**：`templates` 调用统一 public 列表，一次列出范式卡活页（官方精选 + 社区）

```bash
python scripts/static_page.py templates '{"page":1,"page_size":20}'
python scripts/static_page.py templates '{"category":"个股画像"}'
# 也可按标签筛选（id 来自后台标签表 / 详情回显）
python scripts/static_page.py templates '{"scene_tag_id":"tag_xxx"}'
# 范式卡命中池：合并官方精选 + 社区（按 page_id 去重）
python scripts/static_page.py templates '{"recommend":"all"}'
python scripts/static_page.py templates '{"include_community":true}'
# 只看社区
python scripts/static_page.py templates '{"recommend":"社区"}'
```

新版 `templates` 始终走统一 `mode=public` 列表，默认 `recommend:"all"`；服务端完成官方精选+社区的合并、去重、排序和分页。`recommend:"社区"` 可只看社区；`scene_tag_id` / `paradigm_tag_id` / `recommend_tag_id` 仍作叠加标签过滤。

`templates` 需要 Trace Context（先 `trace_context.py begin` 拿到 `task_id` 并传入）。0.6.17 起顶层返回结构（不再原样打印完整候选）：

```json
{
  "code": 0,
  "item_count": 24,
  "items_summary": [
    {
      "template_id": "tpl_xxx", "page_id": "page_xxx",
      "title": "...", "category": "个股画像",
      "description": "...(超过 80 字截断，完整文本见 full_result_file)",
      "download_url": "https://...",
      "is_template": true, "template_status": "published",
      "scene_tags": ["个股"], "paradigm_tags": ["估值体检"], "recommend_tags": ["官方精选"],
      "source_template_id": "tpl_xxx"
    }
  ],
  "full_result_file": "<系统临时目录>/qbv_<task_id>_templates_full.json",
  "full_result_sha256": "<sha256>",
  "page": 1, "page_size": 20, "total": 15
}
```

- `items_summary` 的长度**恒等于** `item_count`（不做 top-N 截断，只对单条字段做精简/description 截断）；两者不一致就是实现 bug，不能据此做路由判断。
- `item_count` 是合并去重后的真实候选数，不等同于 `total`（`total` 只反映服务端单次分页元数据，`include_community`/`recommend:"all"` 合并场景下不会重新计算）。
- `full_result_file` 存的是完整候选（含每条的 `agent_reply_hint`/`page_context`），正常路由判断不需要读它；只有在 `items_summary` 缺字段、需要 debug 时才读，且读取前应先用 `full_result_sha256` 校验文件未被截断/篡改。
- 落盘失败返回 `{"code":1,"error":"TEMPLATES_PERSIST_FAILED","message":"..."}`；结构异常返回 `{"code":1,"error":"TEMPLATES_RESPONSE_SHAPE_UNEXPECTED","message":"..."}`；两种情况都不允许判定 `unmatched`，也不允许重复调用 `templates`。

**2) 看详情 / 拿下载链接**：`template`

```bash
python scripts/static_page.py template '{"template_id":"tpl_xxx"}'
```

返回：`{ code:0, template_id, page_id, title, description, category, is_template, template_status,
download_url, is_live, package_ids, grant_ids, packages, grants,
scene_tags, paradigm_tags, recommend_tags }`。其中：

- `download_url` 是模板 HTML 的**公开下载链接**（OSS public-read），直接 GET 即得整页 HTML。
- `is_live` / `package_ids` / `grant_ids` / `packages` / `grants` 说明该模板是否实时取数页、关联了哪些 Formula Package 与 Data Grant。两类凭证是平级数据源，可单独使用或同页混用；fork 后按来源运行合同换成当前用户自己注册的对应凭证。

**3) direct 命中**：普通渠道先发现成链接；`feishu-group` 不发链接 → 一次性查询原页凭证并校验终态交付证据

```bash
python scripts/static_page.py direct_deliver '{"task_id":"task_xxx","page_id":"page_xxx","template_revision":"sha256"}'
```

命中后不要先单独查询公式包或数据授权；`direct_deliver` 内部负责一次模板详情、每个数据源一次查询和一次 finalize。普通渠道在调用前已发送现成链接；`feishu-group` 必须等此命令生成 terminal contract 后再首次发送链接。成功响应还会返回完整 task ID 命名的 `agent_reply_contract_file`、`reply_draft_file`、`reply_validation_params_file` 与 `reply_validation_command`。严格单股模板同时从上述已有查询结果生成证据，不重复 query。Agent 按证据保留回复策略要求的章节标题、有值字段全部输出、结构性空行空列删除；计算维度无字段时整节省略，消息面章节当前不输出。执行校验命令一次，`valid=true` 后原样发送 `validated_markdown`，不再压缩、改写或运行工具。

**4) fork 成自己的页**：`fork_prepare` → 填结构化 decisions → `fork_review_update` → 运行生成的 publish plan

```bash
python scripts/static_page.py fork_prepare '{"task_id":"task_xxx","source_template_id":"page_xxx","target_page_id":"page_first","target_asset":{"name":"新标的名","code":"新代码"}}'
python scripts/publish_workflow.py '@output/forks/page_xxx/page_xxx.publish-plan.json'
```

**资产替换的职责分工**：Agent 说清楚"换成哪只标的"（`target_asset`），脚本负责"这只标的在页面里写成什么样"。来源模板的主资产由脚本从模板公式词频 + 标题推导；代码的实际书写形态（`SH600900` / `600900.SH` / 裸 `600900`）由脚本扫描来源 HTML 得出，**只替换页面里真实存在的写法**。不要去猜来源 HTML 里代码写成什么样——你看不到那个文件。

| 错误码 | 触发条件 | 处理 |
|--------|---------|------|
| `FORK_SOURCE_ASSET_AMBIGUOUS` | 多资产/指数类范式推不出唯一主资产 | 按返回的 `detected_source_asset.candidates` 传 `source_asset` 重试；这类范式建议一开始就传 |
| `TARGET_ASSET_NAME_REQUIRED` | 只给了代码，资产库也反查不到名字 | 按返回的 `example_params` 传 `target_asset:{"name":...,"code":...}` |
| `FORK_SOURCE_ASSET_RESIDUAL` | 替换后主资产仍残留在页面 | 写出工作 HTML 前即拦截，不会等到发布后才发现残留 |

`asset_replacements` 是**可选覆盖**：只在需要额外文案替换或要覆盖推导结果时传，同名 key 以传入的为准。

> fork 要点：模板里内嵌的是原作者凭证。必须用 quant-buddy-skill 验证目标公式/输出，注册自己的 package/grant 并替换；`publish_final` 会拒绝来源 package/grant/signature 残留、manifest 声明的核心栏目/必需输出缺失或 Card Runtime 丢失。

`fork_prepare` 内部保存只读 `*.source.html` 基线，但普通返回只暴露 `*.fork.html`、`*.fork-manifest-v2.json`、`*.fork-review.json` 和 `*.publish-plan.json`。它会自动识别页面/Card Runtime 凭证、清除来源 ID/signature、为相同合同聚合 role 并生成全局唯一 Marker。package role 的 `source_contract` 原样保存模板接口 `formulas + nodes`，`target_registration_contract` 单独保存新包注册所需 `formulas + reads + begin_date`；`nodes[].data_id` 仅描述来源已注册包，不会进入目标请求。Agent只填写 `review_update_params_file.decisions`（已预生成 `roles.<role_id>.*` 嵌套骨架，直接在占位符里填值即可）；`fork_review_update` 应用同业/公式/标签决策并生成哈希绑定 receipt，随后运行 `publish_command`，由发布器统一验证、注册和扇出替换。

> **改写公式：看 `fork-review.json`，不要接触来源凭证或凭输出名反推**。主资产直接引用已自动替换；规则性同业矩阵会生成 `target_slots`，Agent只填写目标同业；复杂跨资产公式在 `target_formulas` 未填写前拒绝发布。review保留公式语义与只读输出合同，但不包含来源 ID/signature、Marker、reads 或完整 Grant payload。提交示例：`{"roles":{"package.package_002":{"target_slots":{"华能水电":"亿纬锂能"}}}}`——不要把 `required_decisions` 里的扁平 `decision_id`（如 `roles.package.package_002.target_slots.华能水电`）原样当 key 提交。
>
> 同业/行业公式由 review 的 `review_type` 区分：规则性矩阵填写 `target_slots`，系统批量生成；无法规则化的跨资产公式填写完整 `target_formulas`。系统绝不自动决定目标同业，未审核完整时在任何网络调用前失败。

### 公共模板：不支持写回

当一个原页面已被转成 published template，普通 `download/update` 可能返回 `PAGE_NOT_FOUND`。本 skill 侧不提供该类模板的写回命令；需要保留原模板链接更新时，走后台/admin 管理入口。skill 侧只做「读取 + 复用」（`templates`/`template`）和 fork 成自己的新页面。

## 配置

`static_page.py` 读取 `config.json` / `config.local.json` 里的 `endpoint`，并在该地址后调用上面的 `/skill/...` 静态页托管路径。

## upload 参数

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `html` | string | 二选一 | — | HTML 全文 |
| `html_file` | string | 二选一 | — | 本地 HTML 路径（相对则相对 skill 根） |
| `title` | string | ❌ | 取正文主标题 | 研究页元数据标题；显式值须与正文主标题一致，`<title>` 在候选验收前自动同步 |
| `description` | string | ❌ | 空 | 页面说明（≤1000 字，列表/详情展示用） |
| `ttl_days` | number | ❌ | 365 | 有效期，到期链接失效、记录与对象清理 |
| `scene_tags` | string[] / 逗号串 / 单值 | ❌ | 无 | 场景标签，**只能选已有**；任一项查无即整体报 `SCENE_TAG_NOT_FOUND`。详见下「标签」 |
| `paradigm_tags` | string[] / 逗号串 / 单值 | ❌ | 无 | 范式标签，可选已有、也可现写新名（自动以 `source=user` 进共享池）。详见下「标签」 |
| `user_query` | string | ❌ | 无 | 用户原始问题，用于 LLM 打标或显式标签来源溯源 |
| `tagging_method` | string | ❌ | `manual` | 标签决策方式：`manual` / `llm` / `migration` / `unknown`；不要传 `agent`。LLM 自动识别统一使用 `autotag` |
| `tagging_source` | string | ❌ | `unknown` | 标签来源系统：`quant-buddy-view` / `growthX` / `skill_server` / `script` / `unknown` |
| `tagging_meta` | object | ❌ | 无 | 高级来源审计；可传 `method/source/note`，服务端会写入 `static_pages.tagging_meta` |
| `page_context` | object | ❌ | 自动生成 | 当前活页稳定语义：`version/summary/core_sections/primary_outputs/reply_focus/limitations`；不得含实时值、凭证或本地路径 |
| `agent_reply_template` | object | ❌ | 专业匹配或通用兜底 | v1/v2 回复协议；`template_ref` 指向 `reply-templates/` 下稳定 id |
| `reply_contract_binding` | object | ❌ | 无 | 官方/运营维护标记：`version/profile_ref/revision/managed_by`；普通用户活页通常不传 |
| `verify_card_runtime` | bool | ❌ | false | 发布前只验收 card runtime artifact；失败不上传 |
| `verify_card_runtime_timeout_sec` | number | ❌ | 180 | 单次 artifact 门禁超时时间 |
| `ensure_share_shell` | bool | ❌ | true | 发布前强制检查/自动补公共页头页尾；生产路径不要关闭 |
| `theme` | object | ❌ | 无 | 公共页头/页尾颜色变量，支持 `chrome_bg`、`header_bg`、`footer_bg`、`accent`、`accent_strong`、`line`、`ink`、`muted` |

> **推荐标签（recommend）由后台运营维护，本接口不接受**；传了也会被忽略。

## update 参数

已公开验收的计划/Compose页面做展示层维护时，先 `prepare_maintenance @params.json` 绑定当前线上基线与候选，随后使用其生成参数运行 `publish_verified`。此入口保持原ID、URL及数据合同，不用于首次构建或数据源变化。完整约束见[浏览器批注维护](../guides/browser-feedback-refinement.md)。

仅加载逻辑的已授权修改可显式传 `maintenance_mode:"runtime_loading"`；需要可选 JavaScript 语法解析依赖，锁定原金融/绘图语句、查询参数及页面布局，单独封存 load/redraw 和加载辅助逻辑差异。默认 presentation 模式继续禁止业务脚本修改；两种模式均要求原始数据证据、当前轮次收据及完整浏览器验收。

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `page_id` | string | ✅ | — | 要替换的页面（来自上次 upload / list） |
| `html` | string | 二选一 | — | 新的 HTML 全文 |
| `html_file` | string | 二选一 | — | 本地 HTML 路径（相对则相对 skill 根） |
| `title` | string | ❌ | 取正文主标题 | 研究页更新时自动同步元数据，不再保留旧名称；显式值与正文冲突时拒绝发布。原文件保留流程沿用自身合同 |
| `description` | string | ❌ | 沿用原说明 | 新说明；不传保留原说明，传空串 `""` 则清空 |
| `ttl_days` | number | ❌ | 不变 | 传了才从此刻顺延有效期；不传保持原到期时间 |
| `scene_tags` | string[] / 逗号串 / 单值 | ❌ | 沿用原标签 | **仅传入时更新**：传值=覆盖、传 `[]`=清空、不传=保留原标签；只能选已有，查无报 `SCENE_TAG_NOT_FOUND` |
| `paradigm_tags` | string[] / 逗号串 / 单值 | ❌ | 沿用原标签 | **仅传入时更新**：传值=覆盖、传 `[]`=清空、不传=保留；可选已有或现写新名自动入池 |
| `user_query` | string | ❌ | 无 | 用户原始问题，用于 LLM 打标或显式标签来源溯源 |
| `tagging_method` | string | ❌ | `manual` | 仅在传入标签时写来源审计；不要传 `agent`，LLM 自动识别统一使用 `autotag` |
| `tagging_source` | string | ❌ | `unknown` | 标签来源系统 |
| `tagging_meta` | object | ❌ | 无 | 高级来源审计；可传 `method/source/note` |
| `page_context` | object | ❌ | 沿用原值 | 仅显式传入时更新；`null`/空对象清空。若最终模板是 v2 hybrid，清空会被拒绝 |
| `agent_reply_template` | object | ❌ | 沿用原值 | Agent 回复格式 metadata；传 `null` / 空对象表示清空（服务端支持时生效） |
| `reply_contract_binding` | object | ❌ | 沿用原值 | 人工维护分组和 revision；传 `null`/空对象清空，省略则保留 |
| `change_note` | string | ❌ | `更新页面内容` | 一句话修改描述（≤200字），写入页面历史版本；正式发布应尽量传具体说明 |
| `change_aspect` | string | ❌ | 服务端推断 | `content` / `data` / `layout` / `metadata`；布局改动必须显式传 `layout` |
| `verify_card_runtime` | bool | ❌ | false | 替换前只验收 card runtime artifact；失败不覆盖 |
| `verify_card_runtime_timeout_sec` | number | ❌ | 180 | 单次 artifact 门禁超时时间 |
| `ensure_share_shell` | bool | ❌ | true | 替换前强制检查/自动补公共页头页尾；生产路径不要关闭 |
| `refresh_share_shell` | bool | ❌ | false | 仅显式开启时替换 `QB_SHELL_CSS/HEADER/RESEARCH_WAREHOUSE/FOOTER/MODAL/JS` 六组 marker 内的公共 shell；每组必须唯一，否则 fail closed。普通 update 不刷新已有存量 shell |
| `theme` | object | ❌ | 无 | 公共页头/页尾颜色变量，支持 `chrome_bg`、`header_bg`、`footer_bg`、`accent`、`accent_strong`、`line`、`ink`、`muted` |

替换成功后 `url` / `page_id` 与替换前完全一致；仅本人、且未撤销的页面可改（已撤销返回 `NOT_ACTIVE`）。

### 用户本地 HTML → QBS 活页化参数（upload / update 共用）

已有 JPG/PNG、PDF 等文件先按 [静态优先工作流](../workflows/existing-file-static-first.md) 转为 HTML；用户要求活页化时，不论有无旧接口，都先用本模式的 `snapshot_only:true` 托管。二进制文件不可直接作为 source_html_file。

**分阶段入口**：已有文件任务先运行 file_prepare 并携带返回的 `file_publish_dir`。有持久记录时，首次调用始终只发布/验收静态版，即使snapshot_only:false也不研究；后续同页update才验证候选并增强。`snapshot_only:true`重复调用不得把已增强页面覆盖回快照。无file_publish_dir的旧upload仍兼容一次调用快照+增强；旧update仅在snapshot_only:true时写快照，否则先验证候选再单次写入，不提供持久恢复保证。新的文件任务不得省略file_publish_dir。

只有调用方显式传 `transformation_mode:"preserve_html_qbs_live"` 时启用；普通静态上传和一般页面更新不受影响。该模式针对“保留用户本地 HTML 的原结构、当前数据和布局，只把可成功迁移的数据链接入 QBS”，不是在线模板 fork，也不要求 Handoff。

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `transformation_mode` | string | ✅ | 固定 `preserve_html_qbs_live` |
| `source_html_file` | string | ✅ | 迁移前原始 HTML；相对路径按 skill 根解析 |
| `source_html_sha256` | string | ✅ | 原始文件 bytes 的 64 位 SHA256；用于验证旧接口和来源身份 |
| `source_snapshot_html_file` | string | 异步页必填 | 页面当前数据渲染完成后的冻结快照；纯静态来源可省略并直接使用 source |
| `source_snapshot_html_sha256` | string | 与快照文件同时 | 快照文件 bytes 的 64 位 SHA256 |
| `source_data_endpoints` | string[] | ✅ | 来源 HTML 中实际使用的非 QBS 接口；目标 HTML 必须全部移除 |
| `content_structure_preserved` | bool | ✅ | 必须为 `true` |
| `layout_preserved` | bool | ✅ | 必须为 `true` |
| `live_data_mode` | string | ✅ | 必须为 `live` |
| `task_id` | string | ✅ | 与 QBS 验证和路由收据一致 |
| `route_receipt_file` | string | ✅ | `live_data_route_receipt_v1`；允许完整 `live` 或至少一条成功路线的 `incomplete` |
| `validation_receipt_files` | string[] | 按所选路线 | 仅提交 `selected_routes` 中公式包路线的成功验证收据 |
| `grant_validation_receipt_files` | string[] | 按所选路线 | 仅提交 `selected_routes` 中 Data Grant 路线的成功验证收据 |

异步来源优先使用 file_prepare 的只读响应回放；确实只能视觉冻结时，旧捕获器仍可用于显式适配：

```powershell
node scripts/capture_rendered_html.mjs C:\path\source.html --output C:\path\source.静态.html --wait-ms 1500
```

也可以把第一个参数换成本地服务 URL。捕获器等待页面渲染后保存当前 DOM，固化 canvas、表单和 details 状态，并把旧 script/inline handler 冻结，避免快照托管后再次调用非 QBS 接口。调用方随后计算快照 SHA256 并传入上述两个 静态 字段。

**固定写入顺序**：

1. 首次写入前验证来源和承载快照SHA256；动态来源必须提供快照或由file_prepare生成。
2. 携带file_publish_dir的首次upload/update保存写入意图，发布原始版，立即保存身份，再浏览器验收。验收通过立即交付静态链接，返回非终态，不执行QBS。
3. 后续update先校验本地候选和线上版本；保真接入继续要求对应数据路由及刷新证据。失败不得重写原始快照。
4. 候选通过后同page_id写入、公网验收；失败核对版本后尝试恢复，未知写入/恢复失败明确记录。详见[静态优先工作流](../workflows/existing-file-static-first.md)。

live tag 规则：未声明 `data-qb-live-mode` 的 div 默认就是未转换的快照静态区域，允许且不改写；只有成功 QBS 区域声明 `data-qb-live-mode="live"`，并按通道声明 `data-qb-live-tag="qbs-formula-package"` 或 `qbs-data-grant`。显式 mode 非法、重复属性或未知 live tag 仍拒绝。只有 live 区域会自动获得唯一的 `<style data-qb-live-indicator-runtime="v2">` 和右上角低干扰 `● LIVE`。

结果语义：

- 持久流程以 `delivery_stage`、`page_delivered`、`current_page_verified` 和 `stage_error` 区分首次交付、增强和当前待确认问题；`transformation_status`仅描述最后成功版本的增强状态。
- `pending`：已发布静态版，后续数据增强未完成；阶段交付不应终止已授权工作。
- `complete/partial`：本地和公网验收通过的增强版本；数据范围仍按实际证据说明。
- 无记录旧调用的 `failed` 是该调用失败，不意味着已经替用户保存了快照；必须检查实际写入字段，不可假称保底完成。

响应附加 `snapshot_published_first`、`source_snapshot_published`、`publish_sequence`、`transformation_status`、`source_html_fallback_published` 和 `transformation_validation`；partial/failed 还附加 `transformation_error`。`transformation_validation` 记录来源/快照哈希和 live 区域数量但不回显 signature。当前不实现 `data-qb-block-id`、Block Runtime 或 Block 持久化。

> `refresh_share_shell:true` 只适用于已经在本地编译出稳定 marker 的 HTML。旧线上 HTML 没有 marker 时会拒绝更新；先下载并在本地重建为 marker 版本，浏览器验收后再对指定 `page_id` 做同链接 update。该参数不用于批量迁移。新 shell 页头为 `刷新数据 / 收藏 / 分享 / 问一问`，“问一问”动态打开当前页对应 Web Agent，投研仓 iframe 无法通信时降级为官网新窗口。

成功执行 Shell 刷新后，响应中的 `share_shell` 会返回当前 `version`、`revision`、标准化六 Marker 的 `artifact_hash` 与实际替换区块；管理端可据此重新检测 metadata。当前目标由 `assets/share-shell/contract.json` 定义，不要在调用方另行硬编码。
## 响应（upload）

```json
{ "code": 0, "page_id": "page_...", "url": "https://pages.quantbuddy.cn/pages/<user>/page_....html",
  "title": "...", "description": "...",
  "size": 13429, "uploaded_size": 12880, "served_size": 13429, "tracker_injected": true,
  "sha256": "...",
  "is_live": true,
  "package_ids": ["pkg_fa4d477b4c57c2f584a2dbdf"],
  "grant_ids": ["dg_2a200c46cf1eecfaec7596a2"],
  "packages": [{ "package_id": "pkg_fa4d...", "found": true, "status": "active" }],
  "grants": [{ "grant_id": "dg_2a200...", "found": true, "status": "active", "kind": "fast_query" }],
  "notice": "实时取数页面：已关联 1 个公式任务包；已关联 1 个数据授权，平台数据更新时页面自动刷新。",
  "scene_tags": [{ "tag_id": "tag_...", "name": "盘前", "source": "system" }],
  "paradigm_tags": [{ "tag_id": "tag_...", "name": "量价背离", "source": "user" }],
  "tagging_meta": { "method": "manual", "trigger": "upload", "source": "quant-buddy-view", "tagged_at": "2026-..." },
  "page_context": {
    "version": "page_context_v1",
    "summary": "用于观察单只股票的估值水位与财务质量。",
    "core_sections": ["估值水位", "盈利质量", "现金流质量"],
    "primary_outputs": ["PE/PB 历史分位", "ROE", "经营现金流"],
    "reply_focus": "先判断估值，再判断盈利和现金流是否支撑。",
    "limitations": "不提供目标价或明日涨跌预测。"
  },
  "agent_reply_template": {
    "version": "reply_template_v2",
    "template_ref": "single_stock_valuation_quality_v1",
    "reply_scope": "full_answer",
    "output_format": "markdown"
  },
  "agent_reply_contract": {
    "terminal": true,
    "operation": "upload",
    "page_id": "page_...",
    "required": true,
    "template_ref": "single_stock_valuation_quality_v1",
    "template_file": "<skill_root>/reply-templates/single_stock_valuation_quality_v1.md",
    "template_exists": true,
    "public_url": "https://pages.quantbuddy.cn/pages/<user>/page_....html",
    "final_response_required": "read_template_file_and_reply_in_template_format_plus_links"
  },
  "expires_at": "2027-..." }
```

`url` 即对外分享链接，浏览器直接可开（自定义域名内联渲染，不触发下载）。

> `scene_tags` / `paradigm_tags` 回显解析后的 `{tag_id,name,source}`；范式里现写的新名 `source=user`。`update` 响应同结构。读接口（`getStaticPage` / `list` / `templates` / `template`）也透出 `page_context`、完整 v1/v2 `agent_reply_template` 与后台维护的只读 `recommend_tags`。Agent/skill 侧按 `template_ref` 读取本地回复骨架。
> `agent_reply_contract.terminal=true` 是完成门禁；只有它允许最终收口。若同时 `required=true`，最终答复前必须读取 `agent_reply_template_file`，按模板 Markdown 骨架输出，并包含 `public_url`。`agent_reply_hint` 永远不能作为完成证据。

> 尺寸字段：`uploaded_size` = 你上传的原始 HTML 字节数；`served_size` = 服务端注入访问统计脚本后实际托管的字节数（即 `sha256` 对应的内容）；`tracker_injected=true` 表示已注入统计脚本。`size` 为兼容旧字段，等于 `served_size`。`update` 响应同此结构。

### 页面认知：is_live / Formula Package 与 Data Grant 关联（upload / update 自动解析）

服务端在上传/替换时**解析 HTML**，把结果随响应返回（`update` 按新 HTML 重新解析；`list` / `download` 也透出 `is_live`、`package_ids`、`grant_ids`）：

| 字段 | 说明 |
|---|---|
| `is_live` | 是否实时取数页：页面存在 `queryFormulaPackage` 或 `queryDataGrant` 取数调用，且至少绑定一个 `package_id` 或 `grant_id`；Formula Package、Data Grant 任一通道都可使其为 `true`，也可同时存在 |
| `package_ids` | 从 HTML 抓到的公式任务包 id；与 `grant_ids` 平级 |
| `grant_ids` | 从 HTML 抓到的数据授权 id；与 `package_ids` 平级 |
| `packages` | 每个包回查 `formula_packages` 的 `{ package_id, found, status }`（`found=false`=平台查无此包） |
| `grants` | 每个授权回查 Data Grant 的 `{ grant_id, found, status, kind }`（`found=false`=平台查无此授权） |
| `notice` | 人话提示：静态页会说明未检测到 `queryFormulaPackage` / `queryDataGrant` 实时取数动作；实时页会分别汇总关联的公式包和数据授权，任一失联或失效都会提示"实时取数可能失败" |


**历史分钟范围授权也按同一链路解析**：`fast_query_minute_range` 页面内嵌注册返回的真实 `grant_id + signature`，通过 `queryDataGrant`（或内联 data-kernel 的 `QB.queryGrant`）取数；不要把临时 `csv_url` 当成数据授权。提交/替换后，`grant_ids` 应包含该 ID，`grants[]` 应有以下记录：

```json
{
  "grant_id": "dg_aaaaaaaaaaaaaaaaaaaaaaaa",
  "found": true,
  "status": "active",
  "kind": "fast_query_minute_range"
}
```

`kind` 以服务端授权记录为准，不从页面文案或 HTML 自报类型猜测；未找到授权时为 `found:false`、`kind:null`。页面详情/模板合同继续保留该 `kind` 与原始 `payload`，更新页面时按新 HTML 重新关联，不能只支持注册、不支持发布解析。此处 `is_live:true` 表示页面有动态取数能力，**不代表历史分钟范围包含今日行情**：绝对日期窗口保持固定，offset 窗口按约定滚动。仅把下载好的 CSV/JSON 固化进 HTML、没有实时取数动作，仍是静态快照。关联解析也不等于实际取数验证，发布前仍须遵循原有授权验证和页面验收流程。

> ⚠️ 拿到 `is_live=false` 时，可能是 HTML 没有 `queryFormulaPackage` / `queryDataGrant` 取数调用，也可能是没有绑定任何 `package_id` / `grant_id`。若本意是 live 看板，应按数据性质补回对应实时通道再 `update`：普通行情、估值和财务优先 Data Grant，需要计算时才使用 Formula Package，不要为了变成实时页强行改写成公式；如确为一次性静态报告，可忽略提示。发布前把 `notice` 转告用户。
>
> `publish_final` 的公开验收同样遵守这一定义：显式 `live_data_mode=static_content_only|verified_snapshot|static_after_live_probe|researched_static`（或已绑定为 methodology / partial_research 的受限交付）允许 `is_live=false`，不会把它误判为发布失败；只有声明实时取数的页面才要求 `is_live=true`。
>
> `researched_static` 是公开来源联网研究静态档：仅允许经 `prepare_bespoke(live_data_mode="researched_static") → ship_bespoke` 直通流水线或 `recover_delivery` 产出的 `partial_research + partial` 计划发布（状态登记 `researched_static_plan_hash`，未经授权裸调发布器报 `RESEARCHED_RECOVERY_ORIGIN_REQUIRED`）；必须 `market_data_required:false`、不传 `asset` 与任何实时收据；`ship_bespoke` 支持从 HTML `data-qb-sources` 的 `https://` 条目或 `sources` 参数自动合成 `sources_manifest_file`（`researched_sources_v1`：`sources[]` 每条 `title/url(https)/publisher/published_at(YYYY-MM-DD)/supports`，位于任务输出目录），且 HTML 必须含 `data-qb-sources` 来源汇总区。401/402/配额耗尽等系统级错误会被 `STATIC_FALLBACK_SYSTEM_BLOCKED` 拦截不出页。发布校验通过后回执 `researched_sources_file/_sha256`，回复链接标签为「可分享研究静态页（公开来源）」。
>
> `static_content_only` 两条路，先分清页面性质：**涉及行情/估值/财务/计算指标或任何个股语义的页面禁止用此档逃避验证**（含 `asset` 或金融 `target_scope` 时直接硬拒，无出口）。明确**非行情的纯公开信息研究页**（如监管裁决、政策法规、事件梳理，页面无任何行情/估值/财务/计算指标）发布时必须显式传 `live_data_mode:"static_content_only"` + `market_data_required:false`（并保持不传 `asset` 与任何实时收据）。漏传 `market_data_required:false` 会返回 `STATIC_CONTENT_ONLY_FORBIDDEN`，此时按返回的 `next_action` 补参数**原样重发 `publish_verified`** 即可——这是参数补齐不是页面失败，**不要执行 `recover_delivery`**（那会用降级重建覆盖已手写好的 bespoke 页）。

提交、更新及页面详情回执增加两个字段：`llm_billing` 表示含 AI 刷新计费，`billing_notice` 是收费说明。为 true 时，在交付链接旁用独立的 **AI 刷新计费提醒** 段完整展示说明，可按句换行；CLI、发布验收及回复合同均保留这两个字段，回复校验会检查是否漏告知。为 false 时无需提醒。

## 标签（场景 / 范式 / 推荐）

页面标签维度独立于旧模板/官方精选发现口径。三类标签都多选，落库存 tag_id、读时回查名字。

上传/替换前先查当前可用标签：

```bash
# 同时返回 scene_tags / paradigm_tags
python scripts/static_page.py tags '{}'

# 只查场景或范式
python scripts/static_page.py tags '{"tag_type":"scene"}'
python scripts/static_page.py tags '{"tag_type":"paradigm"}'
```

`tags` 调 `/skill/listPageTags`，不计费；不传 `tag_type` 返回 `{code:0, scene_tags:[...], paradigm_tags:[...]}`，传 `tag_type` 返回 `{code:0, tag_type, list:[...]}`。

| 标签类型 | 入参 | 取值规则 | 来源 |
|---|---|---|---|
| 场景 `scene` | `scene_tags` | **只能选已有**（按 name 或 tag_id 匹配）；任一项查无→整体报 `SCENE_TAG_NOT_FOUND`，不落库 | 后台维护（`source=system`） |
| 范式 `paradigm` | `paradigm_tags` | 可选已有，也可**现写新名**：未命中的名字按 `source=user` 自动建并立刻进共享池，之后别人也能选 | 后台建(`system`) + 用户现写(`user`) |
| 推荐 `recommend` | —（本接口不接受） | 仅后台运营给页面打；读接口里 `recommend_tags` 只读透出 | 后台维护 |

- 三种入参都接受 **数组 / 逗号分隔串 / 单值字符串**，内部统一去空白去重。
- `upload` 不传标签=不打；`update` 不传=保留原标签、传 `[]`=清空、传值=整体覆盖。
- 现写范式标签先**确认名字规范**再发：一旦入池即全员可见，错别字也会留痕。

## 发布到社区（publish_community / unpublish_community）

社区发布是用户把自己的页面提交到社区入口、让全部用户可发现的动作。当前服务端内部实现是给页面追加固定的 `recommend:社区` 标签；这不是开放任意推荐标签写入，`recommend_tags` 的自由维护仍只在后台。

```bash
# 发布到社区：成功后页面进入社区聚合入口
python scripts/static_page.py publish_community '{"page_id":"page_xxx"}'

# 取消社区发布：从社区聚合入口移除
python scripts/static_page.py unpublish_community '{"page_id":"page_xxx"}'
```

入参：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `page_id` | string | ✅ | 要发布/取消发布的普通静态页 ID |

权限与语义：

- 只能操作**自己的 active 普通页**，不支持 is_test 跨用户代发。
- 公共模板不走这个用户侧接口；模板仍按模板/后台流程管理。
- 发布是幂等的：已发布到社区的页面重复调用仍返回成功，不重复写标签。
- 取消也是幂等的：未发布到社区时取消仍返回成功。
- 返回会包含 `community_status`、`community_tag`、`recommend_tags` 等字段。后续若接入审核，`community_status` 可能从当前的 `published` 调整为 `pending`。

示例响应：

```json
{
  "code": 0,
  "page_id": "page_xxx",
  "community_status": "published",
  "community_tag": { "tag_id": "tag_xxx", "tag_type": "recommend", "name": "社区", "source": "system" },
  "recommend_tags": [{ "tag_id": "tag_xxx", "name": "社区", "source": "system" }]
}
```

## 限制

| 项 | 限制 |
|---|---|
| 单页体积 | ≤ 2 MB（脚本本地先早检一次） |
| 单用户活跃页 | ≤ 200（超限报 `PAGE_LIMIT`，先 revoke 旧页） |
| 内容类型 | 必须以 `<!doctype html>` / `<html>` 开头 |

## 错误码（节选）

| code | 场景 |
|---|---|
| `NEW_ASSET_PAGE_PARAMS_REQUIRED` | new_asset_page 缺少 asset 或 task_id |
| `NEW_ASSET_PAGE_REPLY_EVIDENCE_FAILED` / `NEW_ASSET_PAGE_EVIDENCE_EMPTY` | new_asset_page 无法生成非空、可核验的字段证据；失败前清理任务临时文件 |
| `NEW_ASSET_PAGE_REPLY_RENDER_FAILED` | new_asset_page 证据哈希、字段结构或回复草稿生成失败；不会退化成交付单链接 |
| `ASSET_NOT_FOUND` / `ASSET_MARKET_UNSUPPORTED` | new_asset_page 未识别到资产，或其 `tkrsInfo.market_id` 不是当前允许的 `1/2/8/18/19` |
| `SOURCE_TAG_NOT_FOUND` / `SOURCE_PAGE_NOT_FOUND` / `SOURCE_PAGE_MARKET_UNSUPPORTED` | new_asset_page 正式环境未配置合法 `recommend:模板` 来源页，或来源页未声明支持目标市场 |
| `GRANT_REGISTER_FAILED` / `PAGE_UPLOAD_FAILED` | new_asset_page 固定授权注册或页面上传失败 |
| `HTML_REQUIRED` / `EMPTY` / `NOT_HTML` / `TOO_LARGE` | 内容缺失 / 为空 / 非 HTML / 超 2MB |
| `PAGE_LIMIT` | 活跃页达上限 |
| `STORAGE_FAILED` / `DB_FAILED` | 写对象存储 / 落库失败 |
| `PAGE_ID_REQUIRED` | 下载：page_id / url 都没传 |
| `PAGE_NOT_FOUND` / `FORBIDDEN` | 下载/替换/撤销：页面不存在 / 无权（非本人且非 is_test 互通） |
| `NOT_ACTIVE` | 替换/下载：页面已撤销（替换需重新 upload；下载链接已失效） |
| `BAD_TAG_TYPE` | tags：`tag_type` 不是 `scene` / `paradigm` |
| `SCENE_TAG_NOT_FOUND` | upload/update：`scene_tags` 里有未登记的场景标签（场景只能选已有） |
| `TEMPLATE_NOT_ALLOWED` | publish_community/unpublish_community：公共模板不走用户侧社区发布接口 |
| `COMMUNITY_TAG_FAILED` | publish_community/unpublish_community：固定 `社区` 标签读取或创建失败 |
| `TEMPLATE_WRITE_UNSUPPORTED` | `retrofit_card_runtime` 传 `update:true`：目标已是 published template，本 skill 侧不支持写回 |

> 若公开 URL 明明可访问，但 `download` / `update` 返回 `PAGE_NOT_FOUND`，先用 `template --page_id <page_id>` 检查是否已转成公共模板。若 `template_status=published`，普通静态页维护路径不再适用；本 skill 侧不提供该类模板的写回命令，不能用新 URL 代替。

## 安全与隔离

- 页面托管在自定义域名 `pages.quantbuddy.cn`，与主站不同源 → 页面内脚本读不到主站 `localStorage` 里的 API Key。
- 看板会把 Formula Package 或 Data Grant 的 `signature` 写进公开 HTML 供实时取数（两类 query 都以 signature 作能力令牌、设计上允许嵌入），发布前确认可接受。

## 计费

服务端 `newAssetPage` 固定 10 RU（三份固定 Data Grant + 一次页面上传）；客户端需要同步快页标题时追加一次更新（1 RU），已经一致时不追加。上传 / 替换各固定 1 RU；下载 / 列表 / 撤销 / 查标签（tags）/ 发布到社区 / 取消社区发布 / 浏览模板（templates、template）不计费
（下载字节直连 OSS，不经服务端）。替换不占新的活跃页配额。


## 可恢复的文件准备与发布

### `file_prepare`

带“如图/下图/截图/图片/附件”等已有来源语义的建页请求，普通模板、新建、上传、Compose、发布和恢复通道会先返回 `EXISTING_FILE_ROUTE_REQUIRED`。该错误表示必须先执行本节流程；有目标页时把`page_id`传给`file_prepare`，已保留`file_publish_dir`则直接按原记录继续，不能新建替代页或把附件任务降级为方法页。

输入 `source_file`、`work_dir`（均绝对路径）、`task_id`、`publish_authorized:true`，可选明确目标 `page_id` 和原始 `user_query`。输出 `params_file`、`publish_command`、`publish_params`、原件SHA256、资源清单和交互损失说明。支持HTML/HTM、JPG/JPEG、PNG、PDF；PDF需PyMuPDF，动态HTML需Node/Playwright。work_dir使用任务可恢复工作区，不使用Skill目录或worker私有tmp。

直接将返回params_file传给upload/update；保留file_publish_dir、来源及快照哈希。首次命令只交付原始静态版；下一次update增加page_id、html_file和snapshot_only:false。默认file_enhancement_mode=preserve；用户授权重做内容时可改content，不伪报保真字段。

超限图像有page_id时复用image_upload；无page_id且超过2MB返回真实平台依赖，不创建空白替代页。file_prepare会在获授权的动态来源上发出GET读取以捕获快照，已有目标页的超限资源准备会上传图片；它不是纯离线命令。

### `file_status`

输入task_id、file_publish_dir，可选page_id用于核对丢失创建回执的候选页。默认reconcile:true：核对未完成写入，可能执行浏览器验收及受保护恢复；reconcile:false仅查看本地状态。不能仅因不知道page_id就重建页面，也不能删除发布记录绕过未知写入。

响应的page_delivered表示存在历史验收成功版本，不保证发生未确认写入后的当前线上状态；current_page_verified及stage_error共同表示本轮证据。首次快照只叫“原始静态版本”，渠道链接规则不变。

### 已知边界

- OS文件锁及原子状态写入保护同任务本地协作；跨worker必须共享file_publish_dir。
- 创建回执完全丢失需通过本人页面列表/服务端证据找到候选page_id，哈希确认前不自动重试创建。
- 更新和受保护恢复传递 `expected_current_version_id`，由服务端原子检查；版本变化即停止。该条件保护不等于对象存储与数据库的跨系统事务保证。
- HTML/元数据恢复工件可能携带原页面运行凭证，仅存私有任务目录；publication.json不收集API key或原始错误正文。

首次已写入但浏览器验收失败、且无旧成功版本可恢复时，可用同一发布记录和page_id，传 `file_repair:true` 与修复后的 `html_file`。工具先核对当前首版哈希，再做本地浏览器验收，通过后同页修复；不查QBS，不允许借此绕过未知写入或覆盖已有成功增强版本。


### `file_confirm_delivery`：增强前的首链确认

传task_id、file_publish_dir、page_id、public_url、delivery_message。仅在required_user_message已经实际作为用户可见消息发出后调用；匹配已验收页面和地址后记入static_delivery，返回static_delivery_confirmed:true。证据级别是agent_attestation，真实发消息事实由宿主/Trace验收，工具不会伪造消息回执。

后续增强必须有此确认，否则返回非破坏性的FILE_STATIC_LINK_DELIVERY_REQUIRED；用户已获得的静态页仍可读。纯静态交付不强制执行额外增强。

可恢复绑定索引存储在用户私有持久目录，QBV_FILE_BINDING_DIR可配置共享位置。普通update/upload不得通过省略记录绕过；失败返回原file_publish_dir及bound_task_id用于继续原流程，不改写现有内容。跨任务续跑复用该任务的beginTurn与绑定，不能假冒新任务接管旧记录。

文件增强的唯一发布入口为携带file_publish_dir的update；content模式自动编译分享壳并完成文件验收后才写入。不要把未编译主体缺分享控件的ui-refinement结果当作此流程失败；用户未要求的额外字号/海报优化不应阻塞可读内容增强。需要调试用candidate_verification_command。


## Compose 草稿交接（0.6.75）

`fork_compose` 和非只读 `execution_plan` 成功修订返回 `next_action.params_file`、`plan_hash`、`draft_ready`、`draft_diagnostics`。草稿在会话可写目录，旧稿不覆盖；可信收据仍在内部任务存储。`draft_ready` 只表示绑定与证据准备情况，不代表研究文字已填完或页面已发布。

无模板实时 `new_page` 的 `next_step` 与 `next_action` 表达同一动作；`code:0` 代表占位页已创建，不是可以开写。`execution_plan` 按当前缺项返回修订或 `bind_runtime_route`。手写实时页面的计划写入也可能返回 `draft_ready:false`、`publication_readiness` 和指向 `execution_plan` 的 `next_action`，但不创建 Compose 文件。保留已保存的计划，先核验缺项，证据齐备后用当前 `expected_revision` 修订；不重复注册或重建目标页。

执行计划角色可带 `compose_module`，面板可带 `runtime_role_id`，引用会解析到已注册ID；显式ID不一致、文本冒充数据、额外凭据或遗漏角色会返回完整问题清单及修正草稿。`route_receipt_file` 可在计划修订/构建时显式提供，缺省仅自动匹配唯一的本任务完整路由。

`compose_page` 返回 `publication_ready:false` 时不得发布；根据诊断补齐既有路由/证据或迁移内容后重新构建，不重查已验证数据或重注册。只有预检通过才给出 publish_verified 下一步。

`update_progress` 的 failed/waiting 输出保持非终态，使用 progress_link 的失败/未完成标签；上传进度HTML只改变写入收据，不改变业务失败/等待状态。

### `file_assess_source`：无法接入QBS时记录静态评估终态

先完成file_confirm_delivery，再读取原文件并评估。传task_id、file_publish_dir、source_assessment（status固定snapshot_only、reason实际原因、excerpts为原文件原文片段数组）。仅适用于静态首版已确认、无可映射来源且不需要授权内容重做的分支；核对摘录后记录source_sha256，task_completed为true。没有页面写入，也不证明金融语义正确。可映射来源或用户要求纠错/重做仍走同页update完成实际增强。
