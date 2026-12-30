---
name: quant-buddy-view
slug: quant-buddy-view
displayName: QuantBuddy 宽宝活页
summary: 将量化分析与多媒体成果一键生成可分享的 QuantBuddy 活页与实时看板，支持实时数据绑定、自适应多端展示与持续原位更新。
author: guanzhao
version: 0.8.60
description: |
  把量化分析结果，或用户已有的图片、HTML、PDF，发布成可公开分享、实时刷新的 QuantBuddy 活页或看板；也负责修改、复用、回滚已有活页，以及解读用户提供的活页链接。
  用户要求生成页面、看板、复盘、监控、画图、K线或回测展示，提供活页 URL，或显式输入 /qbv、/quant-buddy-view 时使用；单只 A 股的个股快页由 quant-buddy-skill 完成分析后交接本技能。明确只要文字回复时不使用。
runtime: python
primaryCredential: quant-buddy API Key
metadata:
  version: 0.8.60
  author: guanzhao
  category: quant-finance
  tags: [quant, dashboard, formula-package, static-page, publish, visualization]
  runtime: python
  primaryCredential: quant-buddy API Key
  requiredCredentials: [quant-buddy API Key]
  requiredConfigPaths: [config.json]
  networkEndpoints: [https://www.quantbuddy.cn/skill, https://www.quantbuddy.cn/user, https://pages.quantbuddy.cn]
requiredCredentials:
  - {name: quant-buddy API Key, required: true, sensitive: true, storage: config_file, path: config.json, field: api_key, description: "优先级: 参数api_key → QBV_API_KEY → config.json → QUANT_BUDDY_API_KEY(兜底)。页面实时取数凭signature。", how_to_get: "https://www.quantbuddy.cn/login"}
requiredConfigPaths:
  - {path: config.json, required: true, description: API Key配置。}
requiredEnvVars:
  - {name: QBV_AGENT_MODEL, required: false, description: 可选审计字段，拿不准留空。}
networkAccess: true
networkEndpoints: [https://www.quantbuddy.cn/skill, https://www.quantbuddy.cn/user, https://pages.quantbuddy.cn]
runtimeRequirements: {python: "3.8+", packages: [tree-sitter, PyMuPDF]}
---

# quant-buddy-view · 量化看板发布

把「已验证的量化数据与公式」沉淀成**公开可分享、实时取数**的活页/看板。活页凭链接公开访问，不能承诺未经验证的私有权限；页面取数不等于已启用定时任务、通知或自动交易。最终回复一律用产品化业务表述，不复述内部工程术语（工具名、错误码、平台代号 QBS、凭证英文名、`pkg_*` ID）；数据来源统一表述为"实时数据配置/数据授权"。

## 四路分流决策树（先判类型再动手）

0. **任何后端请求前**先 `trace_context.py begin` 统一身份，保存唯一 `task_id` 供后续脚本参数；同 task 追问先 `beginTurn`；收到 `qbs_qbv_handoff_v1` 改 `beginHandoff` 复用 QBS 的 `task_id + turn_id`，不得再次 begin，详见 [范式路由](workflows/new-session-paradigm-routing.md)。
1. **单一 A 股简单综合分析**（无定制/额外指标/对比/多标的）：先按 [先答后建页](guides/answer-first.md) 完成 QBS 验证并发送完整非终止业务首答，再同轮 `static_page.py new_asset_page '{"task_id":...,"asset":"贵州茅台","user_query":...,"reply_mode":"page_followup"}'`（固定快页，自动生成前五章与 Grant）；宿主开启 `page_first_fast` 时页面 API 是主路径，页面 ready 先展示页面与前五章，Agent 补综合观察。
2. **已有文件转活页** → 见下方专节（静态托管优先，高于查数与范式路由）。
3. **已有页面解读 / 原位修改 / 恢复 V1** → 见下方「新会话路由」与专章锚点。
4. **新建 `unmatched` 自建研究页（两步直出 V1）**：QBS 完整首答后执行 **`static_page.py prepare_bespoke`**（不建进度页；产出签名凭证 build_context）→ 写中间片段（外框自动接管页头页尾内核凭证）→ **`static_page.py ship_bespoke`**（编译+五视口验收+直出 v1+公网冒烟+预填回复；本地验收失败远端 0 写入）。**`prepare_bespoke` 按题型分层路由：看板型研究（研报/筛选/对比/财报/策略监控/盯盘/基差/市场状态等）默认走 `editorial-v1` 编辑部版式（路线A）：按 [路线A 指南](guides/editorial-ui-prompt.md) 写 `body.html`+`data.json` 传 `ship_bespoke` 四个 `editorial_*` 参数（html/data/mood/tokens；实时刷新在 `_liveSources` 声明）；表达不了传 `spec_file` 走 `hybrid-v1`（见 [hybrid-v1 规范](workflows/hybrid-v1-spec.md)），连续失败 2 次或极端交互回退 `html_file`；策略复刻/归因、交互压力测试/模拟器/教育实验室、开放深度专题返 `bespoke` 手写 `content.html`。无平台实时数据时可传 `live_data_mode:"researched_static"` 走 LLM+联网公开来源静态页直出（见 [联网兜底](guides/researched-static-fallback.md)）。**详见 [tools/static_page.md](tools/static_page.md)、[bespoke 指南](guides/bespoke-page.md)；旧版本无这两个子命令时按下方新会话路由手写整页 + `upload`。**严禁 `verify_page` 返回 `code:0` 后再自写截图或反复微调。**

## 已有文件转活页（静态托管优先）

用户提供已有 PNG/JPG/PDF/HTML 要求转活页/分享时触发（`.txt`/`.csv`/`.xlsx`/`.json`/`.md` 等数据附件走常规建页）。先读 [workflows/existing-file-static-first.md](workflows/existing-file-static-first.md)：`file_prepare` → `snapshot_only` 发布 → 公网验收 → **先发链接给用户**，`file_confirm_delivery` 确认后再增强；复合需求也不得先研究再发。带图语义走普通通道会被 `EXISTING_FILE_ROUTE_REQUIRED` 拦截。只读分析或不发布不触发。

## 新会话路由（固定页面与已有URL）

不满足分流 1/2/3 的固定页面形态：先运行一次 `templates` 查范式池，按 direct/fork/unmatched 三分支路由（完整合同见 [workflows/new-session-paradigm-routing.md](workflows/new-session-paradigm-routing.md)）。**已有 URL 修改按写权限分流**：`interpret` 返回 `mode="in_place"`（服务端 `can_update_in_place=true`）保持原 `page_id`/URL 用 `static_page.py update` 写回，禁止建替代链接；只有缺失信息会改变业务语义时才询问。`mode="fork"` 走 `templates → new_page(routing_decision:{"mode":"fork","source_template_id":"<interpret返回>","reason_code":"...","borrow_mode":"inherit|inherit_augment|compose"}) → fork_prepare`；fork 绑定前禁止 regenerated 页面，仅 `fork_prepare` 返回结构化不可复制错误才允许 `page_context_mode=regenerated` 降级。单区块修改按 [page-blocks](guides/page-blocks.md) 原位改；恢复 V1 按 [page-version-restore](workflows/page-version-restore.md) 执行 `rollback` 取核验证明。

## 自建 HTML 12 条硬契约速查（unmatched/bespoke 必守）

1. 复用 `assets/share-shell/` 公共壳与 `QB_SHARED_SHELL_*` 占位符，编译内联；图表声明 `QB_CHART_RUNTIME` 并用 `QBCharts.render`（禁外部 ECharts script）。
2. 取数统一走 `assets/data-kernel.js`，内嵌凭证。
3. 多资产对比必须"透视宽表"（指标为行、资产为列）。
4. 排名主榜标记 `data-qb-primary-ranking`（[bespoke 契约](guides/bespoke-page.md)）。
5. 320px 零横向滚动；核心数字 ≥28px 高亮；每图配 1-2 句怎么读。
6. 各模块逐卡标 LIVE / SNAPSHOT（快照+数据日期）角标。
7. 页面开头 2 句话说明本页回答什么、核心结论。
8. 新建可编辑活页默认 `<html data-qb-page-blocks="1">` + 稳定 `blk_*` ID。
9. 正文图片先 `image_upload` 后引用绝对 URL，带 alt 与宽高。
10. 最终回复禁工程黑话，按回复模板输出。
11. 页面主标题、`<title>`、发布元数据 `title` 三处一致。
12. 正文不裸展公式 DSL。

## 取数：实时页的两条通道

实时页可使用 Formula Package 或 Data Grant：公式包在 HTML 内嵌 `package_id + signature`，打开时调用 `queryFormulaPackage`；数据授权内嵌 `grant_id + signature`，打开时调用 `queryDataGrant`。两类凭证可同页混用，独立取数；底层更新后无需重建。**通道按数据性质选择**：普通行情、估值和财务优先 Data Grant；确需计算/自定义口径才用 Formula Package，不得为了让页面成为实时页而强行改写成公式。K线/期权链/槽位分钟/画像/榜单各有对应 grant kind（取舍表见 [tools/data_grant.md](tools/data_grant.md)）。注册凭证前必须先在 quant-buddy-skill 用 api-key 跑通（硬门槛）；协议必须 https。

## 数据授权（Data Grant）vs 公式包 —— 页面免 key 取数的第二条通道

两者共用签名免 key 心智（公式包重算走 SSE，数据授权直取 JSON）；`metadata.package_ids`/`grant_ids` 平级记录。资产实时页统一入口 `resolve_asset_data`（声明 `required_roles`）；数据级失败可降级、鉴权/配额/网络错误必须 `blocked`；只有 `live_data_route_receipt_v1` 证明全部核心角色失败才允许 `static_after_live_probe`；发布只认结构化收据，禁止自由文本 waiver（详见 [tools/data_grant.md](tools/data_grant.md)）。

## 硬规则（违反必失败）

1. **中文参数走 @file 或环境变量**（Windows 命令行 GBK 截断）；签名/凭证不打印给用户。
2. **公式必须先验证再注册**：fork v2 由 `publish_workflow.py` 按 review 自动 `validate_package_set`，不得绕过 plan 单独注册；跨资产公式未审核或水位输出无明确算法与正整数窗口时发布器拒绝。
3. **具体资产必须先验证再解释或路由**：按「Trace → `resolve_asset_data` → 最小验证 → 路由」顺序；不得按记忆推断可取数；字段缺失不得扩大为资产不可用。指代不明/名称歧义无法确认是哪个主体时，纯文字说明并索要准确名称/代码，不为臆测关联标的建页；主体明确但 QBS 平台未收录/无数据（如未收录美股、新股、海外监管案例、宏观专题）或实时取数非系统级失败时，用户/宿主要求活页不得只回纯文字或交空壳页——用宿主 Web Search 取可溯源公开信息，走 `prepare_bespoke(live_data_mode:"researched_static")→ship_bespoke` 生成带 SNAPSHOT 角标与 `data-qb-sources` 来源区的静态活页（见 [联网兜底](guides/researched-static-fallback.md)）；401/402/配额等系统错误仍不出页。
4. **`templates` 摘要必须覆盖全部候选**：`items_summary` 条目数必须等于 `item_count`（去重后真实数量），不得只看部分候选就判 `unmatched`；返回 `TEMPLATES_PERSIST_FAILED`/`TEMPLATES_RESPONSE_SHAPE_UNEXPECTED` 时如实说明候选未完整确认、暂缓路由判断，不得通过重复调用 `templates` 来补救；重试仅限明确瞬时网络失败且限一次。
5. **普通建页前必须先查范式卡并显式确认路由**：`new_page` 校验完整候选并绑定路由；fork 必须声明 `borrow_mode`（inherit/inherit_augment/compose），一经判定不得改判 unmatched；`build_dashboard` 对 fork/inherit* 与新任务 unmatched 均禁整页构建，`emit:"panel_block"` 仅是局部产物；unmatched 整页一律模型手写 bespoke。
6. **直接命中立即发链接**：`templates` 精确命中时，普通渠道的**下一条用户可见消息必须立即发送现成 `download_url/public_url`，中间不允许任何工具调用**；`delivery_policy.emit_intermediate_url=false`（`feishu-group`）禁止发送，直接 `direct_deliver` 补维度证据；只有 `agent_reply_contract.terminal=true && operation=direct_finalize` 才允许收口，`valid=true` 后立即最终回复且不再调用工具。
7. **已有 URL 按写权限分流**：可信字段以服务端 `can_update_in_place`/`access_role=owner|page_admin|reader` 为准，不信调用参数自报；in_place 保持原页 update 写回，fork 才走 `fork_prepare`；合同见 [范式路由](workflows/new-session-paradigm-routing.md)。
8. **本地验收与公网验收分责**：视觉结论必须来自五视口设计检查与截图审阅；`verify_page.mjs` 禁止拼 `| tail`/`| head`（`code:0` 即通过）；同一候选未改动禁止重复本地验收；**禁止翻读 `scripts/` 源码**；`public-smoke` 通过不等价视觉质量。
9. **fork 数据通道继承来源合同**：来源用公式包目标页同角色继续公式包，来源用 grant 继续同 kind/query_type grant；只有 `unmatched`/从零重建才重选通道。
10. **量化建页只在验收后补链接**：所有渠道不发送模板/草稿/进度页链接，直至验收成功与回复校验通过（已有文件托管按自身首链）。
11. **失败要说清**：`code != 0` 时以业务语言复述卡在哪一步+错误摘要，不以空白或纯日志结束；技术失败不是用户确认，已有可读内容不得被失败进度页覆盖。
12. **CHANGELOG 仅作版本审计**：执行规则以 `SKILL.md`+`workflows/**`+`tools/**`+`guides/**` 为准，禁止用历史条目覆盖当前规则。

**回复与验收合同**：除 `new_asset_page` 外最终回复前只运行一次 `reply_validation_command`；`valid=true` 后原样发送 `validated_markdown`（第一行即业务标题，严禁添加"校验通过/valid=true/以下是最终交付"元说明），不再调用工具；没有 terminal contract 禁止完成任务（例外：成功的 `waiting_input`）。terminal 到最终回复 ≤45 秒，完整任务常态目标 10 分钟。

## 低频专章路由锚点（详文下沉，按需读取）

- **已有 URL 写权限分流细则、fork/Compose 参数合同、`fork_prepare 返回 publish_command 后` 的发布收敛（禁止读取 `scripts/*.py`、进度页不得长期停留 running、公网验收成功后下一步必须是最终回复）** → [workflows/new-session-paradigm-routing.md](workflows/new-session-paradigm-routing.md)
- 实时看板端到端（legacy 页升级、下载原页→verify_page→update→公网验收）→ [dashboard-end-to-end](workflows/dashboard-end-to-end.md)、[edit-existing-chart](workflows/edit-existing-chart.md)；恢复 V1 与计划恢复 → [page-version-restore](workflows/page-version-restore.md)、[planned-delivery-recovery](workflows/planned-delivery-recovery.md)
- 计费提醒与选股附公司信息（`llm_billing:true` 时紧邻最终链接展示完整 `billing_notice`）→ [guides/asset-info.md](guides/asset-info.md)
- 期权页面 → [cn-index-options](guides/cn-index-options.md)；分钟覆盖与连续期货 → [minute-data-coverage](references/minute-data-coverage.md)、[continuous-futures](references/continuous-futures.md)
- Compose 参数交接（`intent_profile` 一次写完整、`borrow_plan.modules`、`COMPOSE_BORROW_PLAN_REQUIRED` 按返回示例重试）与 Presentation Mode → [compose-presentation](guides/compose-presentation.md)、[tools/static_page.md](tools/static_page.md)
- 风格预设/UI/批注维护 → [page-style-presets](guides/page-style-presets.md)、[live-page-ui-ux-system](guides/live-page-ui-ux-system.md)、[browser-feedback-refinement](guides/browser-feedback-refinement.md)
- 封面卡 artifact → [essence-cover-card](guides/essence-cover-card.md)；研究合同与恢复 → [research-contract-delivery](workflows/research-contract-delivery.md)；联网兜底 → [researched-static-fallback](guides/researched-static-fallback.md)

## 工具一览（调用名与文档）

核心脚本：`static_page.py`（全命令表见 [tools/static_page.md](tools/static_page.md)）、`trace_context.py`、`qbs_bridge.py`、`qbs_handoff_adapter.py`、`formula_package.py`/`data_grant.py`、`build_dashboard.py`（仅 `panel_block`）、`publish_workflow.py`、`chart_edit.py`、`verify_page.mjs`、`validate_agent_reply.py`、`compile_bespoke_page.py`/`retrofit_share_shell.py`、`assets/data-kernel.js`。参数为一个 JSON 位置参数或 `@params.json`；所有脚本支持参数 `api_key` 临时覆盖（仅当次生效）。

`config.json` 填 `api_key`；可建 `config.local.json` 覆盖（不入库）。与 QBS 同级安装优先，解析 QBS 优先级 `QBS_SKILL_ROOT` → 同级 `quant-buddy-skill/` → `quant-buddy-skill__skillhub/`（以 `scripts/call.py` 存在为准）。
