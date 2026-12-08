# build_dashboard — legacy 标准页 / 局部图表组件

> **新任务 `routing_decision.mode="unmatched"` 禁止用本命令生成整页。** unmatched 自建整页必须模型手写 HTML/CSS/JS；本命令仅允许 `emit:"panel_block"` 生成局部图表脚本，或维护已存在的 legacy 标准页。整页误用会返回 `UNMATCHED_BUILD_MODE_FORBIDDEN`。

整页生成默认兼容补充 LIVE / SNAPSHOT，依据已有构建验证和模块绑定，不新增取数或交接要求。可传 `data_labels:false`，或设置 `QBV_DATA_LABELS=0` 关闭新增补标。返回的 `data_labels` 及浏览器验收同名结果仅为非阻断诊断，不能据此重查、降级或停止交付；详见 [标签口径与兼容范围](../guides/data-labels.md)。

固定研究面板可用已有 `analysis_date` 标明分析日，也可复用标题中的明确分析日；页面级 `analysis_date` 仅作缺省。验证数据快照从原数据日期生成 `Snapshot · 截至 …`，不以生成/捕获时间替代。日期字段均可省略，不改变数据交接合同。

legacy 标准页维护可使用整页生成；新自建场景先读 [自建质量底线](../guides/self-build-quality.md)，且只用 `panel_block`。`panel_block` 不注入整页样式，不接管宿主版式；外层 bespoke 页由模型手写。`verify_page` 自动检查设计标记，数据成功不替代截图审查。

> 路由已锁定Compose时，整页使用`static_page.py compose_page @params`，不要在此命令加upload重建整页；panel_block只生成局部。受控组装器复用本renderer并校验计划/借鉴绑定，见[计划驱动交付](../workflows/planned-delivery-recovery.md)。

## image panel

`type:"image"` 只接受 `image_upload` 返回的绝对同域 WebP `image_url`，不接受本地文件、外部 CDN 或来源 page_id 的 URL，且不参与公式/授权输出健康检查。

```json
{
  "type": "image",
  "title": "商业模式",
  "image_url": "https://pages.quantbuddy.cn/pages/assets/page_xxx/asset_xxx.webp",
  "alt": "公司商业模式与收入结构示意图",
  "caption": "资料来源：公司公告",
  "span": "full",
  "fit": "contain",
  "zoomable": true,
  "width": 1600,
  "height": 900
}
```

`alt` 必填；`fit` 支持 `cover/contain/fill/none/scale-down`。正文图片默认 `zoomable:true`：点击后在当前页面打开大图，支持关闭按钮、点击遮罩和 `Esc` 退出，不跳转图片 URL；Logo、海报或纯装饰图可传 `zoomable:false`。首屏/海报区域默认 eager，只有明确位于正文下方时才传 `loading:"lazy"`。

页面全部由 `text/image` 面板组成时可直接生成静态看板，不要求公式包或数据授权；只要出现 `line/bar/table/number/raw` 等数据型面板，仍必须提供对应的 `output` 或 `grant_id`。

> 把「实时取数凭证 + 看板 spec」编译成一份自包含 HTML（Formula Package、Data Grant 可单独使用或同页混用；样式内联，图表使用固定 ECharts 5.6.0 主 CDN / OSS 双源加载）。可顺带上传发布。
> 通过本地脚本 `scripts/build_dashboard.py` 调用（单命令，无子命令）。

标准页、Compose 与 `panel_block` 共用 `QBCharts.ensureLibrary()`：CDN 最长等待 3 秒，再切换 QuantBuddy OSS（最长 5 秒），多图表共享加载结果。使用可中止的 CORS fetch 获取后内联执行，避免外部 async script 拖住 iframe load/官网预览就绪事件。两源不可用时显示完整数据表。bespoke 宿主页不得再插入外部 ECharts `<script>`；手写图表使用 `<!-- QB_CHART_RUNTIME -->` 与 `QBCharts.render()`，并提供完整 `table.columns/rows`，见 [bespoke 图表运行时](../guides/bespoke-page.md)。编译与直接发布均检查此约束。

标准图表提前加载依赖、按 output 就绪独立展示，依赖等待期间显示加载提示。bespoke 用 `data-qb-chart` 与 `QBCharts.prepare()` 在取数前启动同样的预加载；prepare 刷新期间保留已有结果。各模块取数成功后分别 render，不等待无关公式包。

> 分支门禁：同一 `task_id` 已由 `fork_prepare` 绑定为 prepared fork 时，本命令返回 `FORK_TASK_BOUND`，并指向应继续编辑的 `working_html_file`；此时必须改走 `static_page.py fork_validate`，不能重建通用看板。

## 调用方式

计划任务的 `upload:true` 只适用于 legacy 标准页维护，生成待发布候选和 `next_action.params_file`，仍须执行返回的 `publish_verified`；不是上传成功。新任务 unmatched 自建不得使用整页模式；如需局部图表，将本轮 `resolve_asset_data.publication_evidence` 原样并入 `panel_block` spec，并绑定真实注册 ID。Compose或计划明确要求绑定角色时，按 `bind_runtime_route` 返回值传入路由、资产/轮次及验证收据。不得把探测收据当成注册收据，不从旧任务寻找参数；生成器只透传收到的证据，不推断或伪造缺失收据。

```bash
# 写好 spec.json，生成 live 实时取数 HTML
python scripts/build_dashboard.py @spec.json

# 生成并一步发布（upload 凭 config.json 的 api_key 认身份）
BD_PARAMS='{"title":"...","panels":[...],"upload":true}' python scripts/build_dashboard.py
```

## spec 参数（优先级：BD_PARAMS > @file > 命令行 JSON > stdin）

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `task_id` | string | 发布时必填 | `trace_context begin/beginHandoff` 返回的当前任务 ID；`upload/update_page_id` 成功后据此生成 hash-bound 终态回复校验文件 |
| `title` | string | ✅ | 看板标题（`<title>` + 带 `data-qb-page-title` 的页头 + 发布元数据共用），非空且最多200字符 |
| `subtitle` | string | ❌ | 副标题 |
| `description` | string | 正式自建发布必填 | 页面说明（≤1000 字），描述实际研究范围，禁止进度占位；仅生成候选时可暂不填 |
| `asset` / `turn_id` | string | 按运行时绑定返回值 | 原样透传 `bind_runtime_route` 的资产与当前轮次，发布时与收据比对 |
| `route_receipt_file` | string | 实时计划发布必填 | 已注册运行时的真实路由收据路径 |
| `validation_receipt_files` / `grant_validation_receipt_files` | string[] | 按实际数据通道 | 当前公式 / Data Grant 注册所用验证收据；不填虚构或其他任务路径 |
| `page_context` | object | ❌ | 当前活页稳定语义；不传时根据最终标题、面板和输出重新生成，禁止复制来源模板上下文 |
| `agent_reply_template` | object | ❌ | 显式回复骨架；不传时按页面主题匹配专业骨架，无法匹配则使用 `generic_live_page_delivery_v1` |
| `package_id` | string | ❌ | 公式包面板使用的 id；缺省取**最近一次**本地凭证。纯 Data Grant 页面不要求 |
| `signature` | string | ❌ | 缺省从本地凭证补全；会写入页面供实时取数，必须可得 |
| `panels` | object[] | ✅ | 面板数组，见下 |
| `out_file` | string | ❌ | 输出 HTML 路径，默认 `output/pages/<slug>.html` |
| `upload` | bool | ❌ | true 则生成后调用 `static_page` 上传，结果回填 `url` |
| `update_page_id` | string | ❌ | 替换已发布页面，URL/page_id 不变 |
| `verify_packages` | bool | ❌ | 上传/替换后强制解析页面内 package_id + signature 做一次轻量 query 校验；默认仅服务端提示公式包异常时触发 |
| `ttl_days` | number | ❌ | 配合 upload 透传 |
| `live_card` | bool/object | ❌ | 在同页产出独立 card runtime artifact（`embedded-card-v1`）宽宝活卡；对象可传 `title`、`description`、`theme`、`primary`、`metrics`、`tags`、`date_output` |
| `brand` | object | ❌ | 统一分享外壳配置，见下 |
| `official_url` | string | ❌ | 官网入口，默认 `https://www.quantbuddy.cn` |
| `show_qr` | bool | ❌ | 是否显示页面二维码，默认 `true` |
| `share_url` | string | ❌ | 二维码指定链接；缺省时浏览器用最终页面 `location.href` 生成 |
| `page_type` | string | ❌ | 页头标签，默认 `量化看板` |
| `template` | string | ❌ | 页面模板标识；单标的画像页请传 `single-stock`，会启用模板契约校验 |

### 统一分享外壳

`build_dashboard` 默认给所有标准页面加上 QuantBuddy 分享外壳：品牌页头、官网入口、扫码二维码、标准页尾和风险提示。
二维码在浏览器端生成：未传 `share_url` 时使用当前页面 `location.href`，因此上传到 `pages.quantbuddy.cn` 后，二维码自动指向最终公开链接。
二维码卡仅在桌面/宽屏展示；移动端默认隐藏二维码区域，把首屏空间留给标题、摘要和官网入口。

`brand` 可覆盖展示文案：

Share shell design and verification rules live in [`guides/share-shell.md`](../guides/share-shell.md).

Default brand logo: standard pages inline `assets/logo.svg` into the share header so uploaded HTML does not depend on a local file path. If the SVG is missing or fails the safety check, the header falls back to the text mark `QB`.

```json
{
  "brand": {
    "name": "QuantBuddy",
    "cn_name": "观照量化",
    "tagline": "Agent 调用 Skill 计算 · HTML 可调",
    "homepage": "https://www.quantbuddy.cn",
    "page_type": "个股画像",
    "official_label": "进入官网",
    "share_title": "手机扫码查看",
    "footer_note": "页面仅作市场观察与数据展示，不构成投资建议。",
    "show_qr": true
  }
}
```

### `panels[]` 元素

| 字段 | 必填 | 说明 |
|---|---|---|
| `output` | ✅* | 单个公式包产出名（= query 返回 outputs 的 key）。`text` 面板不需要；多序列图改用 `outputs`；数据授权面板改填 `grant_id` |
| `outputs` | ✅* | 多序列 `line/bar` 的公式包产出名数组，例如 `["mt_close","wly_close","lzlj_close"]`；构建期会逐项体检，manifest 也会记录全部产出 |
| `grant_id` | ✅* | 数据授权面板：填 `dg_...`，构建期自动补 signature、运行时走 `queryDataGrant`（普通 JSON）。与 `output/outputs` 互斥，可与公式包面板同页混用 |
| `title` | ❌ | 面板标题，缺省用 `output` |
| `type` | ❌ | `candlestick` / `line` / `bar` / `radar`（雷达图） / `table`（默认） / `number` / `text` / `raw` |
| `x` | ❌ | line/bar 横轴字段（缺省取首列；range_data 自动取 dates） |
| `y` | ❌ | line/bar 纵轴字段数组（缺省取除 x 外的数值列） |
| `transform` | ❌ | line/bar 展示层派生：`cumulative_return_pct` 把各序列首个有效值归零后显示累计收益率；`drawdown_pct` 按各序列运行峰值显示回撤率。两者只基于页面实时取得的原始序列计算，不缓存、不改写源数据 |
| `columns` | ❌ | table 指定列（缺省自动推断） |
| `rank_by` / `rank_order` / `rank_limit` | ❌ | table/bar 按原始带符号字段排序；desc 最强、asc 最弱。table 默认首批10项，剩余可展开；bar按limit截取。多输出表可用output key，显示名映射不改变排序含义。研究合同 `ranking` 与面板声明的字段/方向/数量**命名不一致**（如合同中文公式名 vs 页面英文列名）已降级为软警告 `RESEARCH_RANKING_SOFT_CONFLICT`（结果附带 `soft_warnings`），不再阻断构建；完全未声明任何排序仍被 `RANKING_PRESENTATION_REQUIRED` 硬拦截 |
| `column_formats` | ❌ | table列格式，如 `{"ret20":{"style":"percent","scale":100,"decimals":2}}`；源值0.05表示5%用100，源值5表示5%用1。百分比列必须声明已验证的缩放，缺值仍为缺值 |
| `value_scale` | ❌ | line/bar数值显示缩放，仅1或100，默认1；配合 `unit:"%"` 显示百分比。源值已为百分数或使用百分比transform时用1 |
| `orientation` | ❌ | bar 排名默认 horizontal，逐项显示名称与数值；普通柱图默认 vertical。可显式指定，长名称排名优先横向 |
| `value_field` | ❌ | number 取值字段（缺省取**最后一个数值列的末个有效值**，自动跳过尾部 null；range_data 即取序列值，不会误命中日期列。仅当默认列不对时才需指定） |
| `unit` | ❌ | number 单位 |
| `description` | ❌ | 面板说明；number 面板会显示在数值下方，其它面板显示在标题下方 |
| `span` | ❌ | `full` / `wide` / `auto`；number 默认 `auto`，其余默认 `full`；明确并排关系时才缩小 |
| `height` | ❌ | 图表高度，单位 px；仅 line/bar/radar 有效 |
| `text` | ❌ | `text` 面板正文，用于摘要、解读、风险提示等无取数输出的说明块 |
| `text_format` | ❌ | 默认受控 Markdown（段落、加粗、行内代码、小标题、列表、简单表格、http(s) 链接；HTML 转义）；`plain` 原样显示文本 |
| `color_by` | ❌ | number 默认中性色；明确表示变化/盈亏时设 `sign` 按数值正负上色，价格/市值不自动染红 |
| `output_labels` | ❌ | 输出名到业务名的映射；多指标表保留“指标/数值/观察日”，截面表保留“代码/名称”和各输出值 |
| `dual_axis` / `right_series` | ❌ | line/bar 双轴：`dual_axis:true` + `right_series:["output名",...]` 声明哪些系列归右轴，其余归左轴；单 output 面板用 `chart_edit.py add_series` 的 `axis:"right"` 追加第二条线时自动写入 |
| `sparkline` | ❌ | line/bar 面板传 `true` 时去掉坐标轴/图例/网格留白，只画曲线本身（迷你走势图场景） |
| `max` | ❌ | radar 面板每个维度的满分刻度，缺省 `1`（比例型 0..1 分数） |
| `target_selector` | ❌ | 仅 `emit=panel_block` 局部产出模式使用，见下 |

> 渲染器会自动把公式包各 read_mode 的 `data` 归一为 {列, 行}：
> `range_data.{dates,values}` → 折线；`last_day_stats` 对 1 维序列返回的 `last_value.{date,value}` → 数值；
> `last_day_stats.top_values[]` / `last_valid_per_asset[]` → 表格。多数 panel 只需写 `output` + `type`。
> 渲染器已内置：整数日期 `YYYYMMDD` → `YYYY-MM-DD`、裁掉序列尾部 null、折线 `connectNulls`、number 跳空取末个有效值。多资产收益/回撤直接对同一组价格 `outputs` 分别使用 `transform:"cumulative_return_pct"` 与 `transform:"drawdown_pct"`，**禁止为此读取 `assets/data-kernel.js` 或手写一套 bespoke 取数运行时**。
> `text` 面板不需要 `output`，构建期体检会跳过它；适合在单标的画像页里放一句摘要或观察点。

> ⚠️ **构建期取数失败即硬失败**：构建时会先取一次数做质量体检（只用于校验，不内联进 HTML）。若有任一产出失败或体检为空（如 range_data 全 null / 区间无数据），`build_dashboard` 返回 `code:1` 并在 `failed_outputs` 指明哪个 output、疑因，**不生成 HTML**。务必检查返回 `code`，不要把「没报错」当成功。

### 宽宝活卡（`live_card` → card runtime artifact）

传 `"live_card": true`（或对象）时，标准看板会在同一份 HTML 内产出独立 **card runtime artifact**（`embedded-card-v1`：`<template data-qb-card-template>` + `data-qb-card-style` + `data-qb-card-manifest` + `QBCardRuntimeV1` runtime），供官网卡片流 / 截图工具在空白宿主里 `QBCardRuntimeV1.mount()` 独立 hydrate 出 4:3 卡片。上传/更新可传 `verify_card_runtime:true` 做 artifact 门禁。

```json
{
  "title": "市场温度监测",
  "live_card": {
    "theme": "red",
    "title": "短线情绪一眼看懂",
    "description": "核心指标实时刷新，打开即取最新公式包输出。",
    "metrics": [
      {"label": "温度", "output": "TEMP", "field": "value", "unit": "分"},
      {"label": "涨停", "output": "LIMIT_UP", "field": "count"}
    ],
    "tags": ["实时取数", "重点摘要"]
  }
}
```

`metrics` 不传时会优先从 number panels 自动取 2-3 个核心指标。card runtime artifact 的 manifest 钉死 `package_id/signature/required_outputs`，hydrate 时实时取数、不写死数值；不要新增 `ratio/gallery` 参数。卡片左上角只保留官方标签预留位，不显示固定「宽宝活卡」文案。

### 模板契约校验

单标的画像页必须使用在线模板接口复用合适模板，或自行提供满足契约的 spec，并保留 `template: "single-stock"`。

以上固定契约适用于标准个股快页。经过计划、模块与角色核验的 `compose_page` 使用自身定制研究合同，标题含“个股画像”不会自动引入一年行情或默认 outputs；显式传入 `template:single-stock` 时仍执行固定契约。Compose 的数据证据、内容完整性和发布门禁照常执行，不靠补无关指标满足借鉴模板。

如果标题或 `page_type` 表明是“个股画像”，但 spec 仍是旧版 `1 条价格线 + 少量数字卡`，`build_dashboard` 会返回 `code:1`，并提示补齐：

- 阅读摘要 `text` panel；
- 最新收盘价 `px` number panel；
- `chg` / `ret20` / `ret60` / `pe` / `pb` / `amt_yi` 默认 outputs；
- 近一年收盘价 `px` line panel。

单标的画像页还会校验 `subtitle` 和阅读摘要中的关键数值是否匹配构建期实时取数结果（最终 outputs）。若文案里写了收盘价、涨跌幅、20/60 日表现、PE、PB、成交额，但数值与最终取数不一致，脚本返回 `code:1`、`mismatches` 和 `facts`。用 `facts` 重写文案后再生成/上传。

## 实时取数

页面的 HTML 骨架自包含（样式/脚本内联），数据在浏览器打开时实时 `fetch` 最新——底层数据更新后无需重新 build，页面打开即最新。

- Formula Package 面板写入 `endpoint / package_id / signature`，打开时调用 `queryFormulaPackage`。
- Data Grant 面板写入 `grant_id / signature`，打开时调用 `queryDataGrant`；可与公式包面板同页混用，两类面板彼此独立取数。
- 普通行情、估值和财务优先 Data Grant；需要计算、自定义指标或公式口径时才使用 Formula Package，不要为了让页面成为实时页而强行改写成公式。
- 前置：两类端点都须对页面域名放开 **CORS**，且页面与端点协议一致（https 页面配 https 端点，否则 mixed-content 被拦）。当前 `https://www.quantbuddy.cn/skill` 已满足。
- 构建期仍会取一次数，用于质量体检 + 单标的文案一致性校验 + 产出 `facts`，不会内联进 HTML。
- spec 不需要写 `mode` 字段；旧 spec 里残留的 `"mode"` 会被忽略。

## 输出

```json
{ "code": 0, "out_file": "output/pages/xxx.html", "mode": "live",
  "package_id": "pkg_...", "grants": ["dg_..."], "panels": 3, "size": 12345,
  "manifest": "output/pages/xxx.manifest.json",
  "facts": {"px":{"value": 166.41, "date": 20260616}},
  "url": "https://pages.quantbuddy.cn/..."  // 仅 upload=true 且成功时 }
```

同名 `*.manifest.json` 会记录 `page_id`、URL、HTML sha256、endpoint、`formula_packages`、`data_grants`、构建时间与验证结果。不会记录 API key 或 signature。

> **产物目录约定（本 skill 所有脚本共用）**：一切生成物——看板 HTML、manifest、公式包/数据授权凭证、临时预览与 demo——**只落在 `output/` 下**（`output/pages/`、`output/formula_packages/`、`output/data_grants/`；随手的试验/demo 放 `output/_demo/`）。`output/` 已在 `.gitignore` 里，属会话级 scratch。**不要在 skill 根目录另建 `_demo`、`tmp`、`preview` 等顶层文件夹**——顶层只保留 `SKILL.md / CHANGELOG.md / scripts / tools / guides / workflows / templates / reply-templates / tests / assets / config.json` 这套固定骨架。本地预览也从 `output/` 起服务（如 `python -m http.server 8899 --bind 127.0.0.1`，cwd 指向 `output/_demo/`）。

## 局部产出模式（`emit: "panel_block"`）

> **stock owner 门禁**：如果 `host_html_file` 声明 `stock_analysis_instance_v1`，任何 `target_selector:"#priceChart"` 的 panel 都会返回 `STOCK_CHART_OWNER_CONFLICT`。该容器由原生 stock runtime 持有；增加沪深300等基准序列必须改用 [`scripts/stock_comparison.py`](stock_comparison.md)，不能注入第二个 renderer。

不生成整页 HTML，只生成一段带 `QBV_RENDER_JS_START/END` marker 的 `<script>` 片段，供 bespoke（手写）页面把某几个图表交给标准声明式引擎画。用法：

```bash
python scripts/build_dashboard.py '{
  "emit": "panel_block",
  "package_id": "pkg_xxx", "signature": "sig_xxx",
  "panels": [
    { "title": "价格趋势与均线", "type": "line", "target_selector": "#priceChart", "outputs": ["px","ma20","ma60"] }
  ]
}'
```

- 每个 panel 必须传 `target_selector`：bespoke 页面里已经排好版、已有自己样式的容器选择器（如 `#priceChart`）。运行时会把这个 panel 直接渲染进该容器，不包卡片外壳（无标题/边框/间距），bespoke 布局不受影响；选择器命中不到时退化为标准网格卡片（不整页报错，但需要页面里存在 `#grid`）。
- `panels`/`package_id`/`signature`/`formulas`/`reads`/`grant_id` 与整页模式同源，不需要 `title`/`out_file`/`upload` 等整页专属字段。
- 返回 `{code, script_html, package_id, panels, size}`；`script_html` 是完整字符串，粘贴进 bespoke 页面 `<body>`（放在对应容器**之后**）即可。默认携带共享的延迟双源加载器，已有可用 ECharts 时复用；显式 `"include_echarts_cdn": false` 禁止 QBV 注入外部脚本，仅等待宿主库（最多 8 秒）。`included_echarts_cdn` 兼容字段表示允许加载，`echarts_loading` 表示 `lazy_dual_source` 或 `host_only`。
- 生成的图表带标准 marker，之后可用 `chart_edit.py` 的 `add_series`/`remove_series`/`set_window`/`query_data` 对其定点编辑（`chart_edit.py inspect`/`_patch_page` 会自动识别这是嵌入式启动、编辑后不会误换成接管整页的引导逻辑）。
- 详见 [guides/bespoke-page.md](../guides/bespoke-page.md) 「图表类可视化」一节。

> 端到端示例：[workflows/dashboard-end-to-end.md](../workflows/dashboard-end-to-end.md)。
## 5. 发布后的终态回复校验（不可跳过）

当 spec 带 `upload:true` 或 `update_page_id` 时，必须同时传当前 `task_id`。发布成功且返回 terminal `agent_reply_contract` 后，`build_dashboard.py` 会在顶层返回：

- `agent_reply_contract_file` + `agent_reply_contract_sha256`
- `reply_draft_file`
- `reply_validation_params_file`
- `reply_validation_command`

公网浏览器验收通过后，把最终 Markdown **原样写入返回的 `reply_draft_file`**，再执行发布器原样返回的 `reply_validation_command`；不得手工重建 contract、hash 或验证参数。只有 validator 返回 `valid:true` 才能发送最终回复，并在此后停止调用工具。缺少这些字段说明发布链路尚未形成完整终态门禁，不能把页面判为交付完成。


## 已验证快照面板

快照面板指定snapshot_receipt_file，不能混入grant_id/signature。公式快照还需snapshot_output（单个）或snapshot_outputs（多个），使用快照合同中的真实产出名。构建器验证文件hash与任务身份，读取数据、复用正常table/line/bar renderer，但不产生运行时查询；本地文件路径不会写进公开BOOT JSON。

计划中必须登记snapshot_roles。只有快照时输出data_mode=snapshot；与运行授权混用时输出mixed，页面和终态回复必须准确标识两类数据。


### Compose 角色别名

Compose 草稿支持 `runtime_role_id` 引用执行计划角色，编译后仍使用现有 grant_id/package_id 协议。text/image 不消费运行数据；文字研究与table/number/line等真实数据面板分开。多资产角色默认各自生成table；不要只把 grant_id 填到纯文本面板就声明实时接入。该别名属于 compose_page 入口，普通 build_dashboard 的原有合同不变。

### 原始数值排序的柱图

`bar` 默认数值轴包含零基线。排名请直接绑定完整截面 `last_column_full.values`：`{"type":"bar","output":"sector_returns","x":"name","y":["value"],"rank_order":"asc","rank_by":"value","rank_limit":10,"title":"最弱10行业：原始涨跌幅（%）"}`。`desc` 取最强，`asc` 取最弱；排序与截取在展示层完成，不改变原始数值。不要为取最弱榜单另造负收益公式，也不要把包含上涨行业的最弱榜单称为“跌幅大小”。缺失值不参加排序，不能补0。

### CSV 百分比同日期校准

FastQuery 的紧凑 JSON 与 CSV 原始值可能使用不同缩放，unit:"%" 本身不能证明 CSV 已乘100。表格接 CSV Grant 时，在每个百分比 column_formats 中加入 `verified_sample:{"date":"2026-09-29","percent_value":0.10}`（示例，实际必须取本轮 QBS 首答的同日期已验证结果）。工具将实际 CSV 值×scale 与该百分数核对，不符则拒绝构建。不得照抄原 CSV 值作为验证结果或修改参考值来迁就错误配置。比例值0.001应配scale:100显示0.10%；已是百分数0.10配scale:1。多资产同日还需sample.asset。发布后检查真实单元格数值、正负号和首末日期，而非仅看参数或HTTP状态。日期列rank_by支持实际列名或output_labels的展示名。


### `candlestick` K线面板

日K线活页优先使用同一份 QBS `query_kline` 数据授权（见 [query_kline](query_kline.md)），不调用图片型 `renderKLine`。新类型会将labels与OHLCV、indicator_data归一成带日期的记录；open/high/low/close/volume及ma20等使用英文列名。旧fast_query授权继续支持原字段。旧fast_query类型的 `grant_id` 对应主序列需包含 `日期/开盘价/最高价/最低价/收盘价`，可选 `成交量`；MA20 等独立公式序列用 `overlays:["MA20"]` 按日期并入同一K线面板。示例：

```json
{"type":"candlestick","grant_id":"dg_...","open":"开盘价","high":"最高价","low":"最低价","close":"收盘价","volume":"成交量","overlays":["MA20"]}
```

页面运行时同时绘制蜡烛、成交量和均线；不接受先生成 PNG 再上传作为 K 线活页主链。构建和公开验收必须核对同一授权数据的实际首末日期、最新收盘价、成交量和均线值。


### 图表资源失败与表格替代（0.7.4）

- 固定主源 `https://cdn.jsdelivr.net/npm/echarts@5.6.0/dist/echarts.min.js`（3 秒），失败或超时后尝试 `https://quant-buddy-prod.oss-cn-hangzhou.aliyuncs.com/vendor/echarts/5.6.0/echarts.min.js`（5 秒）。不内嵌完整库、不临时下载文件、不自行改成 echarts-lite。
- 两源均不可用时，标准折线、柱、雷达、K 线面板按同一数据自动展示完整表格，并标注“图表资源暂不可用，已改为数据表展示”。本次访问仍可刷新数据，重新打开页面重新尝试图表。
- 数据错误、缺字段和绘图代码异常不属于成功降级。浏览器验收检查 `data-qb-render-error`、实际图表、表格行列/值及提示，不以库对象存在作为通过依据。
- `verify_page` 与 `publish_verified` 的可选 `presentation` 字段区分 `normal`、`degraded`、`failed`。降级不改变 LIVE/SNAPSHOT 或 research_status；终态回复必须说明受影响面板暂以数据表替代，不得宣称全部图表交互正常。
- 本版不自动改写任意第三方图表或历史线上页面。维护仍须下载当前版本、确认权限并携带 expected_current_version_id。


浏览器回归准备：从上述固定 OSS 获取完整 5.6.0 到本地测试缓存（不入发布包），确认 SHA-256 为 `bf4a223524e40b77c304bec67e1222cf551f14880cf42c69dc046558e11c07b1`。设置 `QBV_TEST_ECHARTS_FILE` 为该文件绝对路径，执行 `node --test tests/test_chart_dependency_browser.mjs`。测试使用真实库与请求拦截，不依赖 CDN 当时是否故障；缺少浏览器、Playwright 或库文件时明确失败，不静默跳过。

query_kline示例：`{"type":"candlestick","grant_id":"dg_...","asset":"SH600519","asset_source":{"query_param":"asset"},"overlay_source":"grant","open":"open","high":"high","low":"low","close":"close","volume":"volume","overlays":["ma5","ma20","boll_up","boll_mid","boll_dn"],"volume_overlays":["volma5"],"x_range":{"start_date":"实际first_date"}}`。MA/BOLL绑定价格轴，volma绑定成交量轴；MACD的macd_dif/macd_dea用line、macd_bar用bar，RSI用line，副图仍绑定同一Grant。窗口内全null的指标不可假装绘图成功，应说明历史不足。

同一query_kline Grant内的指标列使用 `overlay_source:"grant"`，避免将ma20等列名误识别为独立公式包产出；历史跨来源公式overlays继续沿原规则。

动态K线授权不含ticker/asset。面板asset是构建验证与首次加载的页面默认值，asset_source可选query_param或selector；每次刷新从页面源取当前资产，发送给queryDataGrant。相同grant_id的不同资产/来源自动分配独立输出，避免互相覆盖。自定义HTML可调用QB.queryGrant({endpoint,grant_id,signature,asset:()=>当前资产})。见query_kline工具合同；不要把资产塞回注册payload。
