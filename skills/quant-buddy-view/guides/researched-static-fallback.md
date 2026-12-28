# researched_static 联网研究静态页（LLM + 联网公开来源活页指南）

平台缺标的覆盖（未收录美股/新股/海外监管案例/宏观专题）或实时取数非系统级受阻时读取本指南。目标：**降级不降质**——用宿主 Web Search 检索可溯源公开信息，产出回答用户问题、排版完整、带真实公开来源标注的静态活页，而不是纯文字回退或空洞方法页。

## 何时进入本档

- **主路径（推荐）**：主体明确但 QBS 平台未收录/无数据，或实时取数非系统级失败（401/402/配额等系统错误除外）且用户/宿主需要活页时，Agent 主动走 `static_page.py prepare_bespoke`（传 `live_data_mode:"researched_static"`，不传 packages/grants、不绑实时凭证）→ 写 content.html → `ship_bespoke` 两步直出。此档由 `live_data_mode` 显式选择，发布门禁校验来源清单与来源区，非系统错误才能用。
- **恢复链**：QBS 无可恢复证据时由 `recover_delivery` 降级触发（`recovery_phase=researched_static`，计划为 `partial_research + partial + live_data_mode=researched_static`），恢复状态绑定 plan_hash，发布门禁校验。
- 宿主预算收尾（`finish_research_delivery`）没有 Agent 可联网检索，走原 methodology 方法页。
- 恢复链自带机器保底骨架（`presentation_origin=machine`）：它让 draft 结构完整、compose 可构建、发布数据门禁可过，但**首屏没有真实关键值，通不过 self-built 浏览器验收**——这是设计而非缺陷，强制交付前完成联网检索并手写 presentation 替换。

## 写作流程

1. **先联网检索再动笔**：围绕用户原始问题用宿主 Web Search 找公开来源；关键数字尽量双源交叉；查无实据写明证据缺口，不得臆测或填占位数字。
2. **写 content.html**（主路径直接写业务片段，固定外框自动接管页头/页尾；恢复链则手写 presentation.html 按 `compose-bespoke-v1` 白名单语法替换机器骨架）：
   - 首屏 = 结论 + 3–4 个关键数字 + 每个数字的来源日期；大字号高亮，先答问题再给证据。
   - 各卡片右上角统一标 `SNAPSHOT`（或公开来源静态标签），**严禁标 `LIVE`**（ship_bespoke 会把误写的 LIVE 归一为 SNAPSHOT；页面携带实时凭证会被拒绝）。
   - 图表用 CSS 柱图 / 表格 / 排版层级表达（白名单无 script/svg，不要内联 ECharts）。
   - 页面底部必须有 `<section data-qb-sources>` 公开来源汇总区：逐条「来源标题 · https:// 链接 · 发布方 · 发布日期 · 支撑内容」，这是发布硬门禁；恢复链写作流程同样保留两个面板挂载点（`web_research_answer`、`methodology_note`），替换后把草稿 `presentation_origin` 改为 `authored`。
3. **来源清单自动生成**：`ship_bespoke` 会从 HTML `data-qb-sources` 区块的 `https://` 链接自动提取并生成来源收据（每条含标题/链接/发布方/日期，日期缺失时按检索日兜底），也可在 `ship_bespoke` 参数直接传 `sources: [{title, url, publisher, published_at, supports}, ...]` 或手工提供 `sources_manifest_file`（`researched_sources_v1`：`sources` 数组 1–12 条，`published_at` 为不晚于今天的 `YYYY-MM-DD`，清单放任务输出目录，发布时校验并落 sha256 收据）。
4. **查无可信来源不要编造**：用 `execution_plan`（带 `expected_revision + revision_reason`）修订 `research_status=unavailable`、`delivery_kind=methodology`，草稿 `live_data_mode` 改 `static_content_only`，交付原方法页。

## 红线（发布门禁强制）

| 红线 | 机制 |
|---|---|
| 不冒充实时 | 不绑 asset/行情合同、不混实时收据；`market_data_required:false`；卡片只标 SNAPSHOT |
| 来源可追溯 | `RESEARCHED_SOURCES_*`：清单缺失/坏条目/越界路径全部拒绝 |
| 页面可见来源区 | `RESEARCHED_SOURCES_SECTION_REQUIRED`：HTML 无 `data-qb-sources` 即拒绝 |
| 视觉门禁不降 | 仍走 self-built 五视口浏览器验收（320px 无横向滚动、首屏可读）；机器骨架通不过首屏证据检查，必须手写替换 |
| 系统级错误不出页 | 401/402 鉴权失败、429 配额耗尽等系统级阻塞保持拦截，不静默降级建静态页 |

## 逃生口（按代价从小到大）

1. 主路径：`prepare_bespoke(live_data_mode="researched_static") → ship_bespoke` 两步直出（正常路径）。
2. 恢复链 partial 降级稿无法手写时：删除草稿 `presentation` 字段回退标准模块渲染（表格即证据）。
3. 查无可信来源：`execution_plan` 修订 `unavailable/methodology` + 草稿 `live_data_mode` 改 `static_content_only`，交付方法页。

## 交付措辞

- 链接标签固定：**可分享研究静态页（公开来源）**；回复不写“打开时实时结果”，明说“数据来自公开来源、未能实时验证、关键数字已带来源与日期”。
- 与 QBS 已验证数据同页时分区展示、不混写；恢复链本档默认不与 QBS 数据同页（无可用 QBS 证据才进入本档）。
