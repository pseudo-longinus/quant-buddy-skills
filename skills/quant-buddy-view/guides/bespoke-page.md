# Guide · 手搓 bespoke 页（自由排版 + 共享取数内核）

> **按题型分层路由（R5-v23 方案 A）**：`prepare_bespoke` 对新建（deferred）自建研究页按题意返回引擎建议。**结构化研究与看板题型**（选股筛选、多股/多资产对比、财报与估值解读、盘中盯盘/信号监测、期货基差、市场状态诊断、事件日历、常规复盘）返回 `hybrid_v1.recommended=true`——**不要手写 `content.html`**！直接读 [hybrid-v1 声明式规格](../workflows/hybrid-v1-spec.md)，写 2–3KB `spec.json` 传 `ship_bespoke {"spec_file": "..."}` 一次直通发布（`<50ms` 静态门禁；连续校验失败 2 次再按提示回退 `html_file`）。**开放式深度专题与交互实验室**返回 `engine_recommendation.recommended_engine="bespoke"`——① 策略复刻与多维归因/仓位反推/换手前沿研究；② 交互式压力测试、杠杆/参数模拟器、投资者教育互动实验室（滑块、场景切换、实时重算）；③ 开放式长历史深度事件研究/专题深度研报（自定义叙事节奏、多视角切换、定制可视化）——这些题型用本指南手写 `content.html`，不要压扁进固定十原语卡片网格。

> **反凑数铁律（hybrid 与 bespoke 通用）**：① 禁止为满足 LIVE 数据源绑定校验额外拆出 1-item 重复单值 KPI 条（hybrid 页会被 `KPI_STRIP_PADDING` 拦截）——需要绑定的模块直接把 `dataSource` 指向该数据源；② 禁止同一份小表数据在相邻模块用柱状图 + 排行表 + 透视表三连重复灌版面；③ 禁止标题宣称「近 N 个交易日」却只填十几个抽样点——给真实日频序列，或标题明确写「月度采样/关键节点」。

**新任务 `routing_decision.mode="unmatched"` 的整页必须使用本指南。默认两步直出（无进度页）：`prepare_bespoke` 拿凭证 → 优先走上文 `hybrid-v1` `spec.json`（不适用时再写中间内容片段 `content.html`，可选 `<style>` + 正文 + 可选 `<script>`，定义 `async function qbLoad()`；固定外框自动装配官方页头/页尾/研报仓库/数据内核/`window.__QB_CREDENTIALS__` 凭证字典/`QBShareShell.init` 守护，并把裸 `header/footer/iframe/body` 选择器隔离进 `.qb-bespoke-main`）→ `ship_bespoke` 编译+一次直出 v1。** 完整 HTML 写法（含共享壳占位符）仍兼容：编译器自动补齐缺失的 `QB_DATA_KERNEL`/`QB_SHARED_QR_MINI` 并同步 `<title>`；首个可见 `<h1>` 必须与最终标题一致（仅日期后缀差异可自动对齐），否则编译期报 `BESPOKE_TITLE_MISMATCH`。 `build_dashboard` 只能以 `emit:"panel_block"` 生成局部图表脚本，不能生成标准整页替代 bespoke。

新建 bespoke 同样遵守 [自建质量底线](self-build-quality.md)：主内容结构来自用户问题，正文根及语义节点声明设计检查标记；采用自定义布局不能跳过桌面/手机截图与发布验收。已有 HTML 迁移仍遵守下面的原样保留合同。

> **保留前缀边界（foundation 注入样式）**：编译期会注入 `assets/bespoke-foundation.css`（整体在 `@layer qb-foundation` 内，作者未分层样式稳赢）。平台保留 `qb-*` 类名前缀与 `data-qb-*` / `data-qbv-*` 属性命名空间；自定义类名/属性请勿撞名（如自拟 `.qb-grid` 会与平台同名规则半覆盖——线上曾因此把 6 张卡片挤成 89px 宽竖条）。作者布局容器请用非保留前缀（如 `.hero-grid`、`.layout-*`）。桌面端验收会对"模块/网格子项过窄、图表容器过窄、网格右侧大面积空轨"给出挤压软告警（LAYOUT_SQUEEZE_*，只进 warnings 不拦截），命中即优先检查是否撞名或漏写布局属性。

> **凭证字典（编译时自动注入，勿手抄签名）**：`window.__QB_CREDENTIALS__ = { endpoint: "https://.../skill", roles: { "<role_id>": { kind: "package"|"grant", id: "...", signature: "..." } } }`
> 取数直接用 `CRED.roles.<role_id>.id/.signature` 与顶层 `endpoint`，不要翻源码找签名。
> 独立运行 `compile_bespoke_page.py` 且参数含 `task_id` 而未显式传 `credentials` 时，自动读取该任务 bespoke-build-context.json 注入同一结构（找不到则静默跳过）。

## ECharts 必须接入共享运行时

禁止在最终 HTML 中保留外部 ECharts `<script src>`（包括 async/defer），也不能直接依赖 `window.echarts` 执行同步初始化。标准图表优先使用 `panel_block`；手写交互图表在业务脚本前放入 `<!-- QB_CHART_RUNTIME -->`，编译后内联与标准面板共用的异步 Loader：CDN 3 秒、OSS 5 秒。多图共享一次加载和稳定库引用，数据刷新及 Share Shell 启动不等待图表依赖。

```html
<div id="customChart" data-qb-chart style="height:360px" role="region" aria-label="价格趋势">正在加载数据…</div>
<!-- QB_CHART_RUNTIME -->
<script>
// 取数前调用，不 await；DOM 就绪时也会自动准备 data-qb-chart 容器。
QBCharts.prepare('#customChart');
function drawPrice(option, rows) {
  return QBCharts.render(document.getElementById('customChart'), {
    title: '价格趋势', type: 'line', option,
    table: {columns: ['日期', '价格（元）'], rows}
  });
}
</script>
```

`option` 与 `table` 必须来自同一份已验证数据，保留全部行、日期、单位、缩放和缺失值。复杂交互可传 `draw(lib)` 代替 `option`，在回调里使用 `lib.init(container)`、原有 `setOption` 和按钮绑定，并返回该 ECharts 实例；不要再写第二个依赖加载器。`render` 返回 Promise，成功返回实例，依赖失效或绘图异常返回 null，并在容器记录验收状态。每张图分别调用，不能先 await 一张图才启动其它模块。

首次展示必须有加载文字，不能留下空容器；`data-qb-chart` 与 `QBCharts.prepare(容器/选择器/节点列表)` 提前启动共享依赖加载，与取数并行。刷新前再次 prepare 会保留已有图表或完整数据表并提示暂显示上次结果，render 完成后自动清除提示。prepare 不等待业务数据，不接管取数错误：调用方必须结束失败模块的等待状态，清除更新提示、设置 `aria-busy="false"`，保留旧结果及其日期或显示明确错误。

取数任务并行启动，在各自成功回调中立即 render；不要等全部公式包的 `Promise.allSettled` 结束才统一 redraw。单图确有多个 output 依赖时只等待该图所需数据，并保留刷新轮次检查，防止旧响应覆盖新一轮。标准 Dashboard、Compose 和 panel_block 已按 output 就绪独立渲染；不需要重写其取数链路。

双源均失败时自动展示完整数据表；数据无效或绘图抛错显示失败，不能冒充降级成功。重复 render 会处置旧实例，旧请求不能覆盖新数据。编译与 upload/update 入口均检查 `ECHARTS_RUNTIME_REQUIRED`，`allow_placeholders` 不豁免；历史页面不会被批量改写，维护时显式迁移图表。没有 ECharts 的静态 SVG/Canvas 不受影响。

## 多 Tab / 折叠面板内的图表规范

图表放进页签面板或 `<details>` 折叠区时，验收器会模拟真实用户点击展开复验，随后恢复默认页签与折叠状态；页面必须让这一交互真实可用：

- **提供可寻址的触发控件**：每个页签面板用可点击的 `button`/`[role="tab"]` 切换，面板与按钮通过 `data-qb-tab-id`/`data-qb-tab-panel`（官方 TabGroup 形态）、`aria-controls`、`data-tab`/`data-target`/`href="#面板id"` 等任一方式关联；`<details>` 用标准 `<summary>`。禁止把图表留在没有任何交互入口的 `display:none` 容器里——用户点不开，验收也会报 `隐藏容器无可用切换入口`。
- **激活回调里补渲染与尺寸**：懒渲染页签在切换回调中调用 `QBCharts.render` 重画；初始已在隐藏面板里渲染过的图表，在激活回调里调用 `chart.resize()`（或监听 `window` 的 `resize` 事件）确保展开后画布宽高 > 0。验收器点击触发按钮后只会派发一次浏览器 `resize` 事件，不会替页面改样式或重画。
- **状态可还原**：切换实现只依赖标准属性切换（`hidden`、`aria-selected`、激活类名），不要在点击外触发副作用，保证复验后默认页签能恢复激活、其余页签恢复隐藏。

## 正文图片

bespoke 页面不得直接引用本地路径、HTTP 图片或其他 page_id 的托管图片。先 `image_upload`，再使用绝对 `https://pages.quantbuddy.cn/pages/assets/{当前 page_id}/{asset_id}.webp`。每个 `<img>` 明确写 `width`、`height`、有意义的 `alt` 和稳定布局尺寸；首屏或 `[data-qb-poster-target]` 内图片禁止 lazy，正文下方图片可使用 `loading="lazy" decoding="async"`。

`verify_page.mjs` 会触发懒加载、等待 `img.decode()`、检查 `complete/naturalWidth`、记录图片 requestfailed/非 2xx，并对同域 WebP 检查海报目标包含关系与 canvas 可导出性。错误摘要会移除 URL 查询签名。

> 场景：`build_dashboard` 的通用 panel 满足不了——你要的是有版式设计感、自定义 SVG/交互的那种页面
> （像商品期货研报、泡沫监测终端、个股画像卡）。**呈现自由发挥，但"拿数据"这层别再各写各的。**

## 三条生产路，先选对

| 路 | 怎么做 | 何时用 |
|---|---|---|
| **在线模板** `static_page.py templates` / `template` | 先找公共模板，下载 HTML 后替换标的、文案和对应的 Formula Package / Data Grant 凭证 | 个股画像、估值体检、异动榜、选股看板等固定页面形态 |
| **标准 legacy / 局部图表** `build_dashboard` | 写 spec 或 `emit:"panel_block"` | 仅维护已存在的标准面板，或给 bespoke 页生成局部图表脚本 |
| **手搓 bespoke**（本剧本） | Agent 直接写完整 HTML/CSS/SVG，数据层调**取数内核** | 所有新任务 `unmatched` 自建整页；在线模板无法承接的自定义版式/交互 |

> 快路里那套"取数 + 清洗 + 容错"已经写对了一份（内联在生成的 HTML 里）。手搓页够不着它，
> 所以单独抽了一份同口径的 **取数内核** `assets/data-kernel.js` 给手搓页用——**别再自己抄 `fetch`/解包逻辑**。
> 手搓只负责主体内容。公共 shell 不是页面模板；不要复制 demo 样式或另起一套页头、页尾、二维码、刷新按钮。

> **纯公开信息研究页（无任何行情/估值/财务/计算指标）**：监管裁决、政策法规、事件梳理等非行情主题的手搓页，发布时传 `live_data_mode:"static_content_only"` + `market_data_required:false`（不传 `asset`）。若漏传 `market_data_required:false` 收到 `STATIC_CONTENT_ONLY_FORBIDDEN`，按返回的 `next_action` 补参数原样重发 `publish_verified` 即可，**不要走 `recover_delivery`**——那会把已手写好的页面埋进降级重建。页面只要涉及行情/估值/财务/个股数据，就必须走正常 QBS 验证路径，不得用该参数逃避验证。

## 例外路线：用户已经提供本地 HTML，只把数据链活页化

当输入是用户自己的完整 HTML，且页面已经有确定的 DOM、CSS、SVG、表格、响应式布局和刷新交互，只是数据来自用户自己的非 QBS 接口时，**不要重新套在线模板、不要重做 bespoke 版式，也不要求 QBS Handoff**。此时来源 HTML 就是展示合同：

1. 原样保存来源文件并计算文件字节 SHA256。若页面含异步接口，先用浏览器打开并等待当前数据渲染完成，再运行 `node scripts/capture_rendered_html.mjs <本地文件或本地 URL> --output <snapshot.html>`；该工具会保留当前 DOM/SVG/表格/表单状态，把 canvas 固化为图片，并冻结旧脚本，避免托管后再次请求非 QBS 接口。
2. `upload/update` 同时传 `source_snapshot_html_file` 与 `source_snapshot_html_sha256`。纯静态来源可省略，此时来源文件本身就是快照；含 `fetch/axios/XMLHttpRequest/EventSource/WebSocket` 的来源缺少快照时必须 fail closed。
3. **先写快照**：`upload` 先用快照创建 `page_id`，`update` 先把快照更新到原 `page_id`。此时用户已经有一个内容完整的稳定链接，后续 QBS 判断不得创建替代链接。
4. 盘点来源非 QBS 接口和每个动态字段的原始计算口径；能由 QBS 直接提供的字段先验证再注册 Data Grant，需要计算的字段先验证公式再注册公式包。无法恢复口径的区域保留快照，不猜测、不用近似指标替代。
5. 只替换成功区域的取数函数及现有节点绑定：成功区域声明 `data-qb-live-mode="live"`，并增加 `data-qb-live-tag="qbs-formula-package"` 或 `qbs-data-grant`；未转换区域保持快照原 DOM，不注入 `data-qb-live-mode="static"`。发布器只在成功区域右上角显示低干扰 `● LIVE`。
6. 再对目标 HTML 执行门禁：来源接口已移除；目标与渲染快照的 DOM/稳定属性、可见正文、内联 CSS 和标题一致；所选路线收据、凭证、QBS Runtime 与刷新绑定有效。完整成功或部分成功都第二次 update 同一个 `page_id`；部分成功时 live 区域实时更新、其余区域仍是快照。全部失败或第二次 update 失败时停止，首次快照继续留在原链接。来源/快照缺失或哈希不一致时在首次写入前拒绝。

这一模式当前只为 **成功 QBS 区域增加 div 级 live 元数据与标准可见 LIVE 徽标**，不要求 Block Runtime、`data-qb-block-id` 或 Block 持久化。标准徽标绝对定位于区域右上角、不进入文档流，颜色继承当前主题；partial/failed 的静态回退不显示 LIVE。

## 统一原则：配置活在声明式结构里，不要写死进某次 JS 调用参数

不管接下来选哪种呈现方式，判断"这段以后好不好定点编辑"只看一件事：**这个组件用哪个 output、显示哪些行/颜色/参数这类绑定关系，是不是能从结构化的地方（BOOT.packages/panels 或 HTML 的 `data-*` 属性）读出来，而不是硬编码在某一次 JS 函数调用的参数里**。按组件类型分两种做法：

### 折线/柱状/双轴/雷达图这类"图表"：优先局部嵌入声明式引擎，不要手写 SVG/canvas

`build_dashboard.py` 现在支持 `emit=panel_block`：只生成一段带 `QBV_RENDER_JS_START/END` marker 的 `<script>`（不是整页 HTML），可以直接嵌进 bespoke 页面已经排好版的容器里。用法：

```bash
python scripts/build_dashboard.py '{
  "emit": "panel_block",
  "package_id": "pkg_xxx", "signature": "sig_xxx",
  "panels": [
    {
      "title": "价格趋势与均线", "type": "line", "target_selector": "#priceChart",
      "outputs": ["px", "ma20", "ma60"]
    },
    {
      "title": "估值水位", "type": "line", "target_selector": "#valuationChart",
      "outputs": ["pe", "pb"], "dual_axis": true, "right_series": ["pb"]
    }
  ]
}'
```

返回的 `script_html` 粘贴进 bespoke 页面 `<body>`（放在 `#priceChart`/`#valuationChart` 这些容器**之后**）即可——页面布局、颜色、间距完全由你的 bespoke 布局决定，脚本只负责把图画进你指定的容器，不包卡片外壳。`panel.type` 支持 `line`/`bar`/`radar`（雷达图）/`table`/`number`/`text`/`image`；折线图额外支持 `dual_axis:true` + `right_series:[output名...]` 做双轴；`sparkline:true` 出无坐标轴/图例的迷你走势图。

这样生成的图表带着标准 marker，之后可以用 `chart_edit.py` 的 `add_series`/`remove_series`/`set_window`/`query_data` 定点编辑，不用再手写 `svg.innerHTML = grid + paths` 这类拼接逻辑，也不用现场重新理解一段陌生的绘图函数。

**只有 `emit=panel_block` 目前还表达不出的可视化（仪表盘、分位水位条、现金流对比条、行业排名榜这类非"图表"型指标组件）才继续手写**——这些多数时候本来就不需要 SVG/canvas，见下一节。

### 仪表盘/水位条/排名榜这类指标组件：纯 HTML+CSS+JS 就够，但绑定关系必须走 `data-*` 属性

这类组件的视觉本质是"改一个 `<div>` 的宽度百分比"或"拼几行 `<span>/<b>`"，不需要 SVG，也不需要 ECharts。但同一个渲染函数完全可能同时有"好"和"坏"两种调用方式，只有"好"的这种才好定点编辑：

```html
<!-- 好：绑定关系写在 data-* 属性里，JS 是通用遍历渲染，不含任何具体业务数据 -->
<div id="valuationBars" data-qb-bar-list>
  <div data-qb-bar-row data-output="pe_pctile" data-label="PE一年水位" data-color="var(--red)"></div>
  <div data-qb-bar-row data-output="pb_pctile" data-label="PB一年水位" data-color="var(--blue)"></div>
</div>
```

```js
// 通用渲染函数，跨页面复用，函数体里不含任何具体图表的绑定信息
function renderBarList(container, outputs) {
  container.querySelectorAll('[data-qb-bar-row]').forEach(row => {
    const value = QB.lastValue(outputs, row.getAttribute('data-output'));
    setBar(row.querySelector('.bar-fill'), value);
  });
}
```

```js
// 坏：禁止这种写法——加一条新水位条要去找到这次调用、改数组字面量，跟手写 SVG 是同一类问题
setBar($("valuationBars"), [
  { label: "PE一年水位", value: peRank, color: "var(--red)" },
  { label: "PB一年水位", value: pbRank, color: "var(--blue)" },
]);
```

一句话判断标准：**渲染函数的参数列表里不应该出现"这一行具体是什么"（label/value/color 这些），只应该出现"容器"和"通用取数上下文"（outputs）；具体是哪几行、每行绑定什么，必须能从 DOM 的 `data-*` 属性读出来。** 改动"加一条新行"就变成"往 HTML 里加一个 `data-qb-bar-row` 节点"，不用碰 JS、不用理解渲染函数内部逻辑。

## 核心原则：分层

- **公共外壳（固定统一）**：页头、页尾、刷新按钮、分享海报弹层、复制/下载 PNG —— 全交给 `assets/share-shell/`。
- **数据层（往死里统一）**：怎么连服务器、读流、解包、清洗缺口、出错怎么喊 —— 全交给内核，一份，改一处全好。
- **呈现层（完全自由）**：页面长什么样、用什么图形、配色版式 —— 你随意，内核不管。
- **环境配置（保持灵活）**：取数地址 `endpoint` 由你按环境填（测试/正式），内核不写死。

## 五步接入

1. 先查在线模板；一旦本轮路由为 `unmatched`，必须写 bespoke 主体 HTML，不得用 `build_dashboard` 整页替代。
2. 主体 HTML 放入 `QB_SHARED_*` 占位。把 `<!-- QB_SHARED_SHELL_JS -->` 放在调用 `QBShareShell.init({ onRefresh: load, getPosterData })` 的脚本之前，或在 `DOMContentLoaded` 回调中初始化，避免页头为空。分享壳初始化不等待查数或图表。
3. 填 `CONFIG = { endpoint, package_id, signature }`；地址按测试/正式环境填写。
4. 用 `QB.query(CONFIG)` 取数，再用 `QB.series` / `QB.lastValue` / `QB.topValues` 解包。读取 fast_query Data Grant 时必须用 `QB.snapshotRows(out, grant_id)` 解包。
5. 用 `compile_bespoke_page.py` 编译，脚本会内联 share shell、logo、qr-mini 和 data-kernel。正式写入后按 `upload` 返回的 `next_action` 调用 `verify_published`，再完成回复校验。手跑浏览器脚本可用于诊断，不能替代绑定本轮版本的验收回执。

```js
const CONFIG = { endpoint, package_id, signature };

async function load() {
  const out = await QB.query(CONFIG);
  const px = QB.series(out, "px", { dropZero: true });
  const chg = QB.lastValue(out, "chg");
  const leaders = QB.topValues(out, "GAIN").slice(0, 5);
  return { px, chg, leaders };
}
```

> 发布是自包含 HTML，所以不要手工保留 `<script src>` 外链。用 `python scripts/compile_bespoke_page.py @params.json` 编译，编译器负责内联公共组件和运行时资产。

## 数据契约：产出形态 → 用哪个内核函数

公式包每个产出按其 `read_mode` 回来一种形态，对应一个解包函数：

| 产出形态（read_mode） | 长相 | 取它用 | 说明 |
|---|---|---|---|
| `range_data` | `{dates:[], values:[]}` | `QB.series(out,k,{dropZero})` → `[{d,v}]` | 序列/折线；`QB.values(...)` 只要数值数组 |
| `last_day_stats`（1维序列） | `{last_value:{date, value}}` | `QB.lastValue(out,k)` / `QB.lastDate(out,k)` | 单值卡；注册时不要写 `last_value` read_mode |
| `last_day_stats` | `{date, top_values:[{asset,name,value}]}` | `QB.topValues(out,k)` / `QB.statDate(out,k)` | 截面榜单 |

日期整数 `YYYYMMDD` → `QB.fmtDate(d)` 出 `'YYYY-MM-DD'`（分隔符可换：`QB.fmtDate(d,'.')`）。

## 两个必须记住的坑（内核已替你处理，但你要会用对）

1. **价格的假 0**：平台数据缺口时会喂 `0`。价格/成交额这种"不可能为 0"的序列，取数时**开 `{dropZero:true}`**，
   否则会画出一条掉到 0 的假线还不报错（这就是"假成功"）。
   ——但**涨跌幅/收益率的 0 是合法平盘值，绝不能 dropZero**。按数据含义选。
2. **出错就喊,别画假图**：`QB.query` 在 HTTP 失败 / 服务端报错 / 三件套没填时会 `throw`。
   页面必须 `try/catch`，把 `e.message` 显式塞进一个"错误槽"展示，**不要 catch 后当无事发生继续画**。

## 发布前自查（手搓页最容易翻车的三处）

- [ ] **地址协议**：页面要发布到 `https://` 的话，`endpoint` 必须也是 `https://`。
      填了 `http://` 测试地址，本地能开、一发布到线上就被浏览器拦（mixed-content）。内核会 `console.warn` 提醒，但不强改。
- [ ] **价格序列开了 `dropZero`**：所有价格/成交额类折线，确认带了 `{dropZero:true}`。
- [ ] **错误槽接好了**：断网/换个错 `package_id` 试一次，确认页面显示"取数失败：…"而不是一片空白或假图。
- [ ] **公共 shell 接好了**：页头为 `QuantBuddy · 宽宝`，按钮为 `刷新数据 / 收藏 / 分享 / 问一问`，页面正文不再保留旧的“手机扫码查看”二维码块。

## 前置硬门槛（与其它剧本一致）

手搓页用的公式包，**仍须先在 quant-buddy-skill 用 `runMultiFormulaBatchStream` 跑通确认出数、再 `register`**
（见 [SKILL.md](../SKILL.md) 硬规则 2）。手搓只改"呈现层"，不改"公式必须先验证"这条。
