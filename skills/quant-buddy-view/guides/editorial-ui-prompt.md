# Editorial UI Prompt（路线A：最后一步 UI 设计规范）

面向主 Agent 的最后一步 UI 设计提示词。前序步骤已产出一页的真实数据与分析结论；
本步**只写 0 行 CSS、0 行 JS 的干净语义 HTML（80–150 行）+ 数据束 JSON**，
视觉、响应式、ECharts、长表折叠、Sparkline 全由底座承担，交 ship_bespoke 正式装配
（官网 ShareShell 页头/页尾/凭证由编译器注入，走既有验收门禁）：

```json
{"task_id":"...","title":"=正文唯一h1","editorial_html_file":"body.html",
 "editorial_data_file":"data.json","editorial_mood":"precision-light",
 "editorial_theme_tokens":{"primary":"#1E3A5F","accent":"#EA580C","radius":"8px"}}
```

mood 三选一：`precision-light`（浅灰）/ `warm-paper`（暖纸）/ `terminal-dark`（暗黑终端）；
静态预览：`editorial_composer.py --body body.html --data data.json --title 标题 --out out.html`。

## 页面骨架（照抄替换文字，勿自创类名）

```html
<header class="qbe-topbar">
  <div class="qbe-topbar-main">
    <p class="qbe-kicker">2026-12-30 截面 <span class="qbe-kicker-dim">· 口径</span></p>
    <h1>页面主标题（全页唯一 h1）</h1>
    <div class="qbe-chips"><span class="qbe-chip">筛选条件</span><span class="qbe-chip">标的 <span class="qbe-chip-code">600519.SH</span></span></div>
  </div>
  <div class="qbe-kpis">
    <div class="qbe-kpi"><span class="qbe-kpi-label">核心指标</span><span class="qbe-kpi-value">29<small>只</small></span></div>
    <!-- 右侧 2–4 个无框大号 KPI；强调值加 qbe-c-accent/-bull/-bear -->
  </div>
</header>
<section class="qbe-lead">
  <p class="qbe-lead-text">2–3 行核心结论导语，<strong>关键数字加粗</strong>，克制呼吸感。</p>
  <p class="qbe-note">风险与边界：一行口径说明。不构成投资建议。</p>
</section>
<section class="qbe-panel">…全宽主榜/主表…</section>
<section class="qbe-grid-2">…双 .qbe-panel（6:6）…</section>
<section class="qbe-split-75">…7:5 配平…</section>
<div class="qbe-tiers">…分层栏（--3 为三列）…</div>
<div class="qbe-foot-strip">…底部指标汇总条…</div>
```

## .qbe-* 速查

| 类名 | 用途 |
|---|---|
| `qbe-topbar / qbe-kicker / qbe-chips / qbe-chip` | 顶栏：元信息、h1、筛选/标的胶囊 |
| `qbe-kpis / qbe-kpi / qbe-kpi-label / qbe-kpi-value` | 顶栏右侧无框 KPI（勿再做卡片墙） |
| `qbe-lead / qbe-lead-text / qbe-note` | 无框导语 + 小号风险边界 |
| `qbe-panel` + `-head/-title/-meta/-desc/-body/-foot/-caption` | 白色极细边框面板 |
| `qbe-table-wrap > table.qbe-table` | 数据表（>10 行自动 Top10 折叠，勿手写按钮） |
| `qbe-rank / qbe-name / qbe-code / qbe-ind / qbe-num` | 序号/名称/代码/行业/等宽数字 |
| `qbe-pos / qbe-neg / qbe-na` | 涨红 / 跌绿 / 缺失占位 |
| `qbe-cell-bar > .qbe-bar > .qbe-bar-fill(style="width:N%")` | 行内横向进度条 |
| `span.qbe-spark[data-qbe-spark="p1,p2,…"]` | 迷你走势线（SSR 直出 SVG，8–10 点） |
| `qbe-grid-2 / qbe-split-75 / qbe-stack` | 6:6 双图 / 7:5 配平 / 纵栈 |
| `qbe-tiers(--3) > .qbe-tier + -head/-title/-threshold/-text/-note` | 1px 竖线分层栏 |
| `qbe-foot-strip(--4) > .qbe-foot-item + -label/-value` | 底部横线汇总条 |
| `qbe-c-primary/-accent/-bull/-bear/-muted` | 语义色 |

## 图表 preset（容器：`<div class="qbe-chart" data-qbe-chart data-qbe-preset="…" data-qbe-ref="路径" data-qbe-title="面板名">`）

| preset | spec 字段（data-qbe-ref 指向 qb-editorial-data JSON） | 适用 |
|---|---|---|
| `bar_horizontal` | `items:[{name,value}], show_pct?, total?, digits?` | 行业/因子分布排名 |
| `bar_line_dual` | `categories, bar:{name,values}, line:{name,values}` | 量价双轴 |
| `line_band` | `dates, values, band_upper?, band_lower?, thresholds?, zero_line?, current_label?, events?` | Z-Score/阈值带时序 |
| `line_compare` | `dates?, series:[{name,values}], y_min?` | 净值/多曲线对比 |
| `diverging_bar` | `categories, values(正负), digits?` | 正负偏离度 |
| `waterfall` | `categories, values(变动), start?` | 归因/贡献拆解 |

数据束写进 `data.json`，容器用 `data-qbe-ref="z_history"` 点路径取数；正文不内联大数组。

**实时刷新（可选，零手写 fetch）**：数据束顶层 `_liveSources` 按凭证 `role_id` 声明（签名由编译器注入，勿写进数据束）：
`"_liveSources":{"main":{"kind":"grant","bind":{"industry":"rows.行业最新"}}}`；
数值节点：`<span data-qbe-live-metric data-qbe-live-role="main" data-qbe-live-field="rows.贵州茅台.收盘价">12.5</span>`；
`bind` 把实时值回写数据束路径并自动重绘对应图表；无凭证/失败一律静默保留快照。

## 内容质量铁律

1. **严禁同一组指标重复灌水**：每个核心数字全页只出现一次正式席位（KPI/正文/图注三选一），绝不复读。
2. **策略/配对/回测类必须画真实时序**：`line_band`/`line_compare` 优先；禁止 3 根柱子敷衍；示意口径轨迹须在图注写明口径与实测截面。
3. **禁止满屏 `SNAPSHOT` 标签**：全页最多在页脚/导语口径行保留一次数据日期说明。
4. 克制呼吸感：导语 2–3 行；每面板一句图注；不卡片套卡片。
5. 主榜 >10 行只写语义行，折叠/按钮/计数器由底座注入。
6. 正文只用白名单标签（无 script/style/on*/a/img/button）；进度条仅许 `style="width:N%"`。
7. 每页唯一 `<h1>` 且与 title 一致；真实数据缺失写 `—`，不造数；所有数字须来自上游真实取数或明确标注口径示意。

## 主题定制（防千篇一律）

按行业与研究情绪选 `mood` 并传 4–6 个 `theme_tokens`（自动联动背景、边框、标题与全部 ECharts 配色）：
- **新能源/制造**：`warm-paper` + `{canvas:"#F4F8F6",primary:"#065F46",navy:"#0D9488",accent:"#D97706",radius:"10px"}`
- **白酒/消费/宏观**：`warm-paper` + `{canvas:"#FAF8F5",primary:"#7C2D12",navy:"#B45309",accent:"#EA580C",radius:"8px"}`
- **盘中盯盘/高频**：`terminal-dark` + `{primary:"#93C5FD",navy:"#60A5FA",accent:"#FB923C",radius:"4px"}`
- **科技/算力对比**：`precision-light` + `{primary:"#1E3A5F",navy:"#3B6EA5",accent:"#EA580C",radius:"8px"}`

## 发布前自检

正文 80–150 行、0 处 style（进度条除外）、0 个 script/on*；charts 都有 `data-qbe-ref` 且 JSON 里能取到；>10 行表未手写按钮；导语+KPI 在首屏；ship_bespoke 退出码 0 且 verify_page fork-local 双视口 `code: 0, problems: []`。
