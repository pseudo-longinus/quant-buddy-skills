# 研报风格：从结论到证据

参考用户在「看示例」预览的沪深 300 指数观察。正文用浅色、收窄行宽；首屏给报告题目、研究范围、数据时点和可扫读的要点摘要。以「结论 → 证据 → 口径及限制」组织内容。

- **摘要**：用简短句子回答问题，避免在摘要前重述问题；目录较长时放在摘要后，让手机上的读者尽快看到结论。每条重要事实或比较就近链接到对应证据，如「见图 1」「见表 1」。证据不足时直接说明能回答到哪里，不从样例借结论。
- **正文**：按论点分节；每节先写它说明什么，再给可交互的图或紧凑的表。图表各自编号，标明指标/单位、取数来源、日期或区间；需要时补计算口径。编号只用于真实存在的图表，详情过长时折叠或放附录。章节较多时加页内目录。
- **限制**：说明欠缺的可比数据或样本范围。例如当前估值可展示，缺少同口径历史时不可称「便宜」或给出历史分位。手机上检查不横向溢出、摘要与图表位置相符、触屏可以点到证据。

摘要、走势、估值、限制按真实任务增删。正文使用语义区块；图表短链接指向对应图表 ID，后续 Agent 维护仍以稳定 `blk_` 区块 ID 为准。目录可链接到章节标题或区块；Compose Presentation 只允许链接到本片段内已声明 ID 的锚点。

```html
<main data-qb-page-design="bespoke-v1">
  <header><h1>报告标题</h1></header>
<section id="blk_summary" aria-labelledby="summary_title" data-block-purpose="说明主要研究结论及其证据">
  <h2 id="summary_title">要点摘要</h2>
  <p class="qb-style-lead" data-qb-summary>在此写有证据支持的结论。<a href="#figure_trend">见图 1</a></p>
</section>
<section id="blk_trend" aria-labelledby="trend_title" data-block-purpose="提供支撑趋势结论的价格序列">
  <h2 id="trend_title">价格走势</h2>
  <figure id="figure_trend" aria-labelledby="figure_trend_title">
    <h3 id="figure_trend_title">图 1｜价格走势（实际单位）</h3>
    <!-- 接入真实图表；Compose 放唯一的 data-qb-panel 挂载点 -->
    <figcaption>在此填写实际来源、区间和计算口径。</figcaption>
  </figure>
</section>
</main>
```

Compose 用 `<main data-qb-page-design="compose-bespoke-v1">` 作为片段根，另保留 `data-qb-metric` 与完整挂载点。图表继续使用原数据运行时；链接可以在键盘和触屏上操作。
