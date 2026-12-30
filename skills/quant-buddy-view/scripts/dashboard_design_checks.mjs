// Serialized into the browser by both verification engines; keep self-contained.
// A4 (Error-as-Documentation): fix hints for high-frequency soft-gate codes.
// Runs in the Node verifier only (never serialized into the browser) — keep
// it outside dashboardDesignMetrics. Keep in sync with
// scripts/bespoke_workflow.py VERIFY_FIX_HINTS.
export const DESIGN_FIX_HINTS = {
  DESIGN_ROOT_MISSING: '给正文容器加 data-qb-page-design="<设计名>" 根节点（自建页设计合同入口），例如 data-qb-page-design="research-report"。',
  TABLE_FONT_TOO_SMALL: '调大 th/td 的 font-size（非 compact 样式 ≥14px，financial_terminal ≥12px）；不要用缩小字号塞下更多列，改成折叠或精简列。',
  TITLE_FONT_TOO_SMALL: '放大主标题 h1 字号：普通页桌面 ≥36px / 移动端 ≥28px，research_report ≥26px。',
  MODULE_TITLE_FONT_TOO_SMALL: '放大模块标题（.card-head h2/h3 或 [data-qb-module-title]）：普通页 ≥18px，financial_terminal ≥12px。',
  BODY_FONT_TOO_SMALL: '放大正文（.text-panel/[data-qb-prose]）字号：普通页 ≥18px、research_report ≥16px、financial_terminal ≥12px。',
  RANK_PAGE_PRIMARY_ORDER_MISSING: '给主榜单表加 data-qb-rank-order="desc|asc" 与每行 data-qb-rank-value="<数值>"；或改用 .body.bar 强弱柱图承担主榜。',
  RANK_PAGE_STACKED_TABLES: '排名页只保留一张展开主表，先呈现强弱柱图，其余全量表放进 <details> 折叠。',
  RANK_BY_FIELD_MISSING: 'data-qb-rank-by 指向的列名不存在：按实际表头列名或 output_labels 修正该属性。',
  RANK_VALUE_MISSING: '每个排名行补 data-qb-rank-value="<可核验数值>"，与单元格显示值保持一致。',
  INTERNAL_FIELD_HEADER: '表头不要用内部字段名（asset/value/close 等）：改成业务列名（名称、代码、观察日）或用 output_labels 映射。',
  PRESET_H1_NOT_IN_MAIN: '预设活页的主标题 h1 要放在 <main> 正文内，预设样式才会生效。',
  FIRST_SCREEN_SUMMARY_MISSING: '首屏放一个可见的 <div data-qb-summary>（≥20 字真实结论），不要垫到页尾。',
  LONG_TABLE_FIRST_SCREEN: '首屏不要被 >12 行的长表占据：主表移出首屏或折叠，首屏留给结论、主图与 TopN。',
  LONG_TABLE_NOT_COLLAPSED: '>50 行的表格包进 <details> 默认收起，展开保留全量数据。',
  INTERACTIVITY_REQUIREMENT_LOST: '页面声明 data-qb-interactivity-required="true" 却没有可交互图表：补 QBCharts.render 图表或删除该声明。',
  METRIC_DATE_MISSING: '每个 [data-qb-metric] 文本附上数据自身日期（如 2026-12-19），不从系统时间反推。',
  FACTOR_CADENCE_MISSING: '用 data-qb-fresh-cell="daily|weekly|snapshot" 声明各数据层节奏，实时与研究快照不得混用。',
  FACTOR_CONCLUSION_MISSING: '因子观察台需要 data-qb-conclusion 主结论节点（≥30 字完整判断），放在首屏。',
  FACTOR_CONCLUSION_NOT_FIRST_SCREEN: '主结论必须在首屏：压缩导语、上移结论节点。',
  FACTOR_CONCLUSION_PLACEHOLDER: '主结论仍是占位文本：等数据绑定生成完整判断，或显式标注取数失败。',
  FACTOR_NAV_NOT_FIRST_SCREEN: '因子导航（①..N）须整体进入首屏：调整移动端换行，避免横向截断。',
  FULL_WIDTH_CHART_STACK: '非折叠 full-width 图表超过 3 张：改双列分组、页签或 <details> 折叠（研究长图最多 1 张全宽主图）。',
  MARKDOWN_RESIDUE: '正文残留 **加粗** 或 Markdown 表格符号：正文节点加 data-qb-text-format="plain"，或改写为真实 HTML。',
  LAYOUT_ROW_HEIGHT_IMBALANCE: '同行并排槽位真实内容高度严重失衡（R_h>1.65 且差>260px）：把长表/动态榜单（RankedScreenerTable/PivotCompareTable）改为独占全宽 Band（span:12），或把矮组件移出该带。',
  LAYOUT_BAND_DEAD_SPACE: '多列带大面积死白（V_dead>20%）：收口孤儿半行（让末块补满 12 列）或重排该带，避免半屏留白。',
};

export function dashboardDesignMetrics(options = false) {
  const required = options === true || options?.required === true;
  // G3 (gate governance): STRICT_QUALITY_GATE=1 keeps every demoted style rule
  // as a hard offline gate; online runs record them as soft warnings only.
  const strictGate = options === true || options?.strictQualityGate === true;
  const sheets = document.querySelectorAll('style[data-qb-page-style-sheet]');
  const sheet = sheets.length === 1 && sheets[0].parentNode === document.head ? sheets[0] : null;
  const preset = sheet && (options?.styleSheets || []).find(item =>
    item.style === document.documentElement.dataset.qbPageStyle &&
    item.revision === sheet.dataset.qbPageStyleSheet && item.text === sheet.textContent);
  const problems = [];
  // Soft warnings: convention/readability drift that must not fail acceptance.
  // Declared before the rank loops so rank checks can record here too.
  const soft = [];
  // L2 demotion helper: the rule is recorded as a warning (with its soft_gates
  // code embedded for the Python ledger); under the offline strict gate the
  // same finding is also a problem so CI keeps the hard acceptance.
  const demote = (code, message) => {
    soft.push(`${message}：${code}`);
    if (strictGate) problems.push(`${message}（离线严格模式）`);
  };
  if (preset && !document.querySelector('main h1')) demote('PRESET_H1_NOT_IN_MAIN', '预设活页的主标题须位于 main 正文内，使预设样式实际生效');
  const rankingGroups = [];
  const metadataKeys = new Set(['total_assets', 'valid_assets', 'returned_assets', 'is_truncated', 'warning']);
  for (const table of document.querySelectorAll('table')) {
    if (!/股票|证券|代码|资产|行业/.test(table.querySelector('tr')?.textContent || '')) continue;
    for (const row of table.querySelectorAll('tbody tr')) {
      const identity = [...row.querySelectorAll('td')].slice(0, 3).map(cell => cell.textContent.trim());
      if (identity.some(value => metadataKeys.has(value))) {
        problems.push('数据解析错误：统计元数据被渲染为资产行；按实际 read_mode 读取 last_column_full.values 或 last_day_stats.top_values，禁止遍历统计对象生成榜单');
        break;
      }
    }
  }
  const root = document.querySelector('[data-qb-page-design]');
  // Soft gate: a missing self-built design root is a style-convention issue,
  // recorded as a warning; it no longer blocks publication (soft_gates).
  if (!root) return { required, pageStyle: preset?.style ?? null, problems: [...problems], warnings: [...(required ? ['缺少自建页设计根节点：DESIGN_ROOT_MISSING'] : [])] };
  if (/排名|强弱|榜单|top\s*\d+/i.test(root.querySelector('h1')?.textContent || '')) {
    const primaryTables = [...root.querySelectorAll('table')].filter(t=>!t.closest('details,.text-panel'));
    if (primaryTables.length > 1 && !root.querySelector('.body.bar')) demote('RANK_PAGE_STACKED_TABLES', '排名页不能堆叠多张全量表；先呈现强弱柱图，再保留一张可展开的完整对照表');
    if (primaryTables.length && !root.querySelector('table[data-qb-rank-order],.body.bar')) demote('RANK_PAGE_PRIMARY_ORDER_MISSING', '排名页缺少明确排序的主榜单，不能按代码原序交付');
  }
  for (const el of root.querySelectorAll('[data-qb-rank-error]')) {
    // Soft gate: rank_by column-mapping drift must not fail browser acceptance;
    // record the fix-up hint as a warning (soft_gates: RANK_BY_FIELD_MISSING).
    if (el.dataset.qbRankError) soft.push('排名表排序字段不存在；请按实际列名或output_labels映射修正rank_by：RANK_BY_FIELD_MISSING');
  }
  for (const table of root.querySelectorAll('table[data-qb-rank-order]')) {
    const rows = [...table.querySelectorAll('tbody tr')];
    const values = rows.map(row=>Number(row.dataset.qbRankValue));
    const direction = table.dataset.qbRankOrder === 'asc' ? 1 : -1;
    if (values.some(v=>!Number.isFinite(v))) soft.push('排名表缺少可核验排序数值：RANK_VALUE_MISSING');
    if (values.some((v,i)=>i && direction*(v-values[i-1]) < 0)) problems.push('排名表未按声明的强弱方向排序');
    const cellIndex=Number(table.dataset.qbRankCell);
    if (cellIndex>=0 && rows.some(row=>row.dataset.qbRankDisplay!==row.cells[cellIndex]?.textContent.trim())) problems.push('排名表实际显示值与排序数值不一致');
    if (!table.closest('details') && table.dataset.qbRankLimit) {
      const limit=Number(table.dataset.qbRankLimit);
      if (rows.length>limit) problems.push('排名表超过合同TopN数量');
      rankingGroups.push({title:table.closest('.card,.qb-compose-panel')?.querySelector('h2,h3')?.textContent.trim()||'',kind:direction===1?'bottom':'top',limit:rows.length,rankBy:table.dataset.qbRankBy,values,members:rows.map(row=>row.dataset.qbRankMember||'')});
    }
  }
  for (const cell of root.querySelectorAll('table th')) {
    if (/^(asset|value|name|date|close|pct_chg|pe_ttm)$/.test(cell.textContent.trim()))
      demote('INTERNAL_FIELD_HEADER', '表头暴露内部字段名；请使用业务列名（名称、代码、观察日、数值等）或output_labels');
  }
  if (root.querySelector('[data-qb-binding-error]')) problems.push('动态正文绑定失败');
  // Market opening hours alone do not establish an upstream field's freshness.
  // Describe the verified provider/field cadence instead of this blanket claim.
  for (const sentence of root.textContent.split(/[。；;\n]/)) {
    if (/交易(?:时段|时间)内[^。；;\n]{0,30}(?:为|是|代表)[^。；;\n]{0,12}盘中(?:最新值|截面|数据)/.test(sentence) && !/不代表|不能|未确认|未核实|未必|不一定/.test(sentence))
      problems.push("不能仅凭交易时段断言数据是盘中截面；默认写明数据日期按来源返回，未确认本字段的盘中/收盘状态，除非有具体字段更新频率与观测时点证据");
    if (/收盘后[^。；;\n]{0,20}(?:即|就|必然|保证)[^。；;\n]{0,20}(?:收盘|最新|当日)/.test(sentence) && !/不能|不保证|无法保证|未必|不一定/.test(sentence))
      problems.push('不能承诺收盘后刷新即得到当日收盘数据；刷新只保证重新请求，上游更新时间须按字段核验');
  }
  let observationDates = [];
  try { observationDates = JSON.parse(root.dataset.qbObservationDates || '[]'); } catch {}
  if (Array.isArray(observationDates) && observationDates.length) {
    for (const prose of root.querySelectorAll('.text-panel, [data-qb-prose]')) {
      if (prose.closest('[data-qb-prose-asof="historical"]')) continue;
      const text = prose.textContent || '';
      for (const claim of text.matchAll(/(?:截至|对应|观察日(?:为)?|完整交易日)[^。；\n]{0,32}?(20\d{2}[-/]\d{2}[-/]\d{2})/g)) {
        const date = claim[1].replaceAll('/', '-');
        if (!observationDates.includes(date)) problems.push(`观察日声明 ${date} 与数据源返回日期不一致；按字段返回日期展示，不从系统时间反推上一交易日或收盘状态`);
      }
    }
  }
  for (const el of root.querySelectorAll('.body.bar')) {
    const chart = (window.__QB_ECHARTS_LOADER__?.library || window.echarts)?.getInstanceByDom(el);
    if (!chart) continue;
    const option = chart.getOption();
    if (el.dataset.qbRankOrder) {
      const direction = el.dataset.qbRankOrder === 'asc' ? 1 : -1;
      for (const series of option.series || []) {
        const values = series.data?.map(value => Number(typeof value === 'object' ? value.value : value)) || [];
        if (values.some((value,i) => i && direction*(value-values[i-1]) < 0)) problems.push('排名柱图未按声明方向排序');
      }
    }
    for (const series of option.series || []) {
      if (series.type !== 'bar' || !series.data?.length) continue;
      const valueAxis = option.xAxis?.[series.xAxisIndex || 0]?.type === 'value' ? 'xAxis' : 'yAxis';
      const extent = chart.getModel().getComponent(valueAxis, series[valueAxis === 'xAxis' ? 'xAxisIndex' : 'yAxisIndex'] || 0)?.axis?.scale?.getExtent();
      if (extent && (extent[0] > 0 || extent[1] < 0)) problems.push('柱图缺少零基线，柱长会误导数值比较');
    }
    const card = el.closest('.card, .qb-compose-panel');
    const copy = card?.textContent || '';
    const title = card?.querySelector('h2,h3')?.textContent?.trim() || '';
    const kind = /最弱/.test(title) ? 'bottom' : /最强/.test(title) ? 'top' : el.dataset.qbRankOrder === 'asc' ? 'bottom' : el.dataset.qbRankOrder === 'desc' ? 'top' : null;
    const axis = option.yAxis?.[0]?.type === 'category' ? option.yAxis[0] : option.xAxis?.[0];
    if (kind && axis?.type === 'category' && Array.isArray(axis.data) && axis.data.length) {
      if (el.dataset.qbRankLimit && axis.data.length>Number(el.dataset.qbRankLimit)) problems.push('排名柱图超过合同TopN数量');
      rankingGroups.push({title, kind, rankBy:el.dataset.qbRankBy, limit:axis.data.length, members:axis.data.map(v=>String(typeof v==='object'?v.value:v))});
    }

    if (/最弱|弱势|落后|后\s*10/.test(copy) && /跌幅大小|越长.{0,8}越弱/.test(root.textContent))
      problems.push('弱势排名必须保留原始涨跌幅及正负号，禁止取反后用柱长解释强弱');
    if (/最弱|弱势|落后/.test(copy) && /升序.{0,8}(?:后|末|最后)\s*10/.test(copy))
      problems.push('最弱榜应为原始数值升序取前10；升序取末10与最弱的定义矛盾');
  }
  for (let i=0;i<rankingGroups.length;i++) for (let j=i+1;j<rankingGroups.length;j++) {
    const a=rankingGroups[i],b=rankingGroups[j];
    if (a.rankBy && a.rankBy===b.rankBy && a.kind===b.kind && a.limit===b.limit && JSON.stringify(a.members)!==JSON.stringify(b.members)) problems.push('同一排名合同的表格与柱图成员或顺序不一致');
  }
  const visible = el => el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden';
  // Measure document positions, not the current scroll position: opening a details
  // table during acceptance must not change what was visible on initial load.
  // [data-qb-chart-evidence]：hybrid-v1 图表/数据组件容器（hybrid_compiler 统一输出），
  // 与 hybrid-v1 静态首屏门禁 FIRST_SCREEN_EVIDENCE_TYPES 同一证据口径。
  const evidence = [...root.querySelectorAll('.body.bar, .body.line, .body.radar,  .body.table tbody tr, [data-qb-presentation="table_fallback"] tbody tr, table[data-qb-rank-order] tbody tr, .card-number .big, [data-qb-metric], [data-qb-chart-evidence]')];
  const firstScreenEvidence = evidence.some(el => {
    if (!visible(el) || el.closest('details:not([open])') || el.dataset.qbPresentation === 'table_fallback') return false;
    const rect = el.getBoundingClientRect();
    const top = rect.top + window.scrollY;
    if (el.matches('[data-qb-chart-evidence]')) {
      // 防空占位壳绕过：仅检查标题区（.qbh-block-head/.qbh-read-hint）之外的组件本体，
      // 避免标题中的日期/数字让空图表壳混过；同时兼容全部 10 类合法组件（含纯中文情景矩阵与
      // ECharts series/dataset 两种写法），绝不误杀正常页面。
      const bodyNodes = [...el.children].filter(child => !child.matches('.qbh-block-head, .qbh-read-hint, h1, h2, h3'));
      const scopes = bodyNodes.length ? bodyNodes : [el];
      const echartsLib = window.__QB_ECHARTS_LOADER__?.library || window.echarts;
      const hasRenderedBody = scopes.some(node => {
        const chartDom = node.matches('[data-qb-chart]') ? node : node.querySelector('[data-qb-chart]');
        if (chartDom) {
          const inst = echartsLib?.getInstanceByDom?.(chartDom);
          if (inst) {
            const opt = inst.getOption?.() || {};
            const hasSeries = Array.isArray(opt.series) && opt.series.some(s =>
              (Array.isArray(s?.data) && s.data.length > 0) || Boolean(s?.encode));
            const hasDataset = Array.isArray(opt.dataset) && opt.dataset.some(ds =>
              Array.isArray(ds?.source) && ds.source.length > 0);
            if (hasSeries || hasDataset) return true;
          }
          if (chartDom.querySelector('canvas, svg')) return true;
        }
        if (node.querySelector('table tbody tr, svg path, svg rect, svg circle, svg line, svg polygon, canvas')) return true;
        const bodyText = (node.textContent || '').replace(/\s+/g, ' ').trim();
        return bodyText.length >= 4 && !/^(暂无数据|加载中|loading|n\/a|—|-|--)$/i.test(bodyText);
      });
      return hasRenderedBody && rect.width > 0 && rect.height >= 48
        && top >= 0 && top + Math.min(rect.height, 80) <= window.innerHeight;
    }
    const chart = el.matches('.body.bar, .body.line, .body.radar');
    if (chart && !(window.__QB_ECHARTS_LOADER__?.library || window.echarts)?.getInstanceByDom(el)?.getOption()?.series?.some(s=>s.data?.length)) return false;
    if (!chart && !/\d/.test(el.textContent || '')) return false;
    const minimum = chart ? 120 : Math.min(rect.height, 32);
    return rect.width > 0 && rect.height >= minimum && minimum > 0 && top >= 0 && top + minimum <= window.innerHeight;
  });
  const firstScreenDiagnostics = evidence.slice(0, 12).map(el => {
    const rect = el.getBoundingClientRect();
    return {selector:el.tagName.toLowerCase()+'.'+String(el.className).replaceAll(' ','.'), top:Math.round(rect.top+window.scrollY), height:Math.round(rect.height), width:Math.round(rect.width), visible:!!visible(el), viewportHeight:window.innerHeight};
  });
  // ── 因子观察台门槛：结论前置 / 因子分组 / 指标自带日期 / 图表分组 / 节奏分层 ──
  // 触发条件：H1 形如「N因子」或设计根声明 factor-watch。通用看板默认形态（数字卡墙+
  // full-width 图表纵堆+结论垫底）对因子任务是结构性错误，这里按结构合同硬门槛拦截。
  const label0 = el => (el.textContent || '').trim().slice(0, 30);
  const cnDigits = {两:2, 二:2, 三:3, 四:4, 五:5, 六:6, 七:7, 八:8, 九:9, 十:10};
  const h1Text = root.querySelector('h1')?.textContent || '';
  const designId = String(root.dataset.qbPageDesign || '');
  const factorNo = h1Text.match(/([0-9]+|[两二三四五六七八九十])\s*个?\s*因子/);
  const isFactorPage = !!factorNo || /factor-watch/i.test(designId);
  if (isFactorPage) {
    const N = factorNo ? (cnDigits[factorNo[1]] ?? Number(factorNo[1])) : 6;
    const conclusion = root.querySelector('[data-qb-conclusion], .ev-lead');
    const inFirstScreen = el => {
      if (!el || !visible(el)) return false;
      const rect = el.getBoundingClientRect();
      return rect.top + window.scrollY >= 0 && rect.top + Math.min(rect.height, 64) <= window.innerHeight;
    };
    if (!conclusion) demote('FACTOR_CONCLUSION_MISSING', '因子观察台缺少主结论节点：声明 data-qb-conclusion 并放在首屏，不能把结论垫到页尾');
    else if (!inFirstScreen(conclusion)) demote('FACTOR_CONCLUSION_NOT_FIRST_SCREEN', '主结论不在首屏：结论前置是因子观察台的结构合同，压缩导语或上移结论');
    else if (conclusion.textContent.trim().length < 30 || /…$|—$/.test(conclusion.textContent.trim()))
      demote('FACTOR_CONCLUSION_PLACEHOLDER', '主结论仍是占位文本：等待数据到达后由绑定生成完整判断，或显式标注取数失败');
    const factorCards = [...root.querySelectorAll('[data-qb-factor-card]')];
    if (factorCards.length && factorCards.length !== N)
      problems.push(`因子卡数量（${factorCards.length}）与页面宣称的 ${N} 因子不一致：先归并指标再成卡，不要用指标数冒充因子数`);
    const navLinks = [...root.querySelectorAll('[data-qb-factor-nav] a, .ev-nav a')].filter(inFirstScreen);
    const cardsFirstScreen = factorCards.filter(inFirstScreen);
    if (navLinks.length < N - 1 && cardsFirstScreen.length < Math.min(2, N - 1))
      demote('FACTOR_NAV_NOT_FIRST_SCREEN', `首屏看不出 ${N} 组因子：六因子导航（①..${N}）须整体进入首屏，移动端换行不要横向截断`);
    const dateRe = /20\d{2}[-/.]\d{1,2}[-/.]\d{1,2}/;
    for (const el of root.querySelectorAll('[data-qb-metric]')) {
      if (!visible(el)) continue;
      const text = el.textContent || '';
      if (/\d/.test(text) && !dateRe.test(text) && !/取数失败|未返回|无产出/.test(text))
        demote('METRIC_DATE_MISSING', `实时指标缺少自身数据日期：${label0(el)}；每个指标按数据返回日期展示，不从系统时间反推`);
    }
    if (!root.querySelector('[data-qb-fresh-cell], [data-cadence], .local-review-cell'))
      demote('FACTOR_CADENCE_MISSING', '缺少数据节奏分层声明：用 data-qb-fresh-cell 按 daily/weekly/snapshot 声明各数据层节奏，实时与研究快照不得混用');
  }
  // full-width 图表纵堆上限（全页通用）：非折叠的主宽图超过 3 张必须分组、页签或折叠
  const fullCharts = [...root.querySelectorAll('[data-qb-chart][data-chart-span="full"], .card.span-full .body.line, .card.span-full .body.bar')]
    .filter(el => visible(el) && !el.closest('details'));
  if (fullCharts.length > 3)
    demote('FULL_WIDTH_CHART_STACK', `非折叠 full-width 图表 ${fullCharts.length} 张纵向堆叠：超过 3 张必须双列分组、页签或折叠（研究长图可留 1 张主图全宽）`);
  const methodology = root.dataset.qbDeliveryKind === 'methodology';
  const methodologySummary = methodology && [...root.querySelectorAll('.text-panel')].some(el => {
    const rect = el.getBoundingClientRect();
    return visible(el) && el.textContent.trim().length >= 40 && rect.top+window.scrollY >= 0 && rect.top+window.scrollY+64 <= window.innerHeight;
  });
  if (methodology && (root.dataset.qbResearchStatus !== 'unavailable' || evidence.length)) problems.push('方法研究页不能伪装成有数据结果或完整研究');
  if ((evidence.length || required) && !firstScreenEvidence && !methodologySummary)
    problems.push('首屏缺少可读的核心数据证据：将真实关键值、主图或榜单前移，压缩导语并把详细口径后置；Compose 保留借鉴外壳，调整内部面板顺序，不能缩小正文或放置假指标绕过');
  const label = el => (el.textContent || '').trim().slice(0, 36);
  if (![...root.querySelectorAll('h1')].some(visible)) problems.push('缺少可见主标题');
  if (!root.querySelector('.card, [data-qb-prose], [data-qb-metric], table, canvas, svg')) problems.push('缺少正文或核心证据');
  const checkSize = (selector, min, name, code) => {
    for (const el of root.querySelectorAll(selector)) {
      if (visible(el) && parseFloat(getComputedStyle(el).fontSize) < min - 0.1) demote(code, `${name}小于 ${min}px：${label(el)}`);
    }
  };
  // Soft gate: table body font size is a readability convention (TABLE_FONT_TOO_SMALL);
  // record as a warning instead of failing the whole verification.
  const softSize = (selector, min, name) => {
    for (const el of root.querySelectorAll(selector)) {
      if (visible(el) && parseFloat(getComputedStyle(el).fontSize) < min - 0.1) soft.push(`${name}小于 ${min}px：TABLE_FONT_TOO_SMALL：${label(el)}`);
    }
  };
  const compact = preset?.style === 'financial_terminal';
  const report = preset?.style === 'research_report';
  const narrow = window.innerWidth <= 680;
  const titleMin = compact ? Math.min(24, Math.max(17, window.innerWidth * .02))
    : report ? Math.min(36, Math.max(26, window.innerWidth * .04)) : narrow ? 28 : 36;
  checkSize('h1', titleMin, '主标题', 'TITLE_FONT_TOO_SMALL');
  checkSize('.card:not(.card-number) .card-head :is(h2,h3), [data-qb-module-title]', compact ? 12 : 18, '模块标题', 'MODULE_TITLE_FONT_TOO_SMALL');
  checkSize('.text-panel, [data-qb-prose]', compact ? 12 : report ? 16 : 18, '正文', 'BODY_FONT_TOO_SMALL');
  softSize('th, td', compact ? 12 : 14, '表格文字');
  for (const el of root.querySelectorAll('.text-panel, [data-qb-prose]')) {
    if (!visible(el)) continue;
    const style = getComputedStyle(el);
    if (el.scrollHeight > el.clientHeight + 3 && /(auto|scroll|hidden|clip)/.test(style.overflowY)) problems.push(`正文被裁切或嵌套滚动：${label(el)}`);
    if (el.dataset.qbTextFormat !== 'plain' && /\*\*[^*\n]+\*\*|\|\s*:?-{3,}/.test(el.textContent)) demote('MARKDOWN_RESIDUE', `正文残留 Markdown 格式符：${label(el)}`);
  }
  for (const el of root.querySelectorAll('.card-head, .big, h1, [data-qb-module-title], [data-qb-metric]')) {
    if (visible(el) && el.scrollWidth > el.clientWidth + 3) problems.push(`标题或指标横向溢出：${label(el)}`);
  }
  if (root.scrollWidth > root.clientWidth + 3) problems.push('正文区域横向溢出');
  const assets = new Set(rankingGroups.flatMap(g=>g.members));
  for (const table of root.querySelectorAll('table')) {
    const headers = [...table.querySelectorAll('thead th')].map(c=>c.textContent.trim());
    const nameIndex = headers.findIndex(h=>/^(名称|行业|行业名称|资产名称)$/.test(h));
    if (nameIndex < 0) continue;
    for (const row of table.querySelectorAll('tbody tr')) {
      const name = row.querySelectorAll('td')[nameIndex]?.textContent.trim();
      if (name) assets.add(name);
    }
  }
  const composeQuality = (() => {
    const warnings = [];
    const summaryNode = [...root.querySelectorAll('[data-qb-summary]')].find(el => {
      const rect = el.getBoundingClientRect();
      return visible(el) && el.textContent.trim().length >= 20 && rect.top >= 0 && rect.top + 64 <= window.innerHeight;
    });
    const firstScreenLongTable = [...root.querySelectorAll('table')].some(table => {
      const rect = table.getBoundingClientRect();
      return visible(table) && !table.closest('details:not([open])') && rect.top >= 0 && rect.top + 32 <= window.innerHeight
        && table.querySelectorAll('tbody tr').length > 12;
    });
    const longTableNotCollapsed = [...root.querySelectorAll('table')].some(table =>
      visible(table) && !table.closest('details') && table.querySelectorAll('tbody tr').length > 50);
    const chartBodies = [...root.querySelectorAll('.body.line, .body.bar, .body.candlestick, .body.radar')].filter(visible);
    const interactiveRequired = String(root.dataset.qbInteractivityRequired || '').toLowerCase() === 'true';
    const chartLibrary = (window.__QB_ECHARTS_LOADER__?.library || window.echarts);
    const customSvgCharts = [...root.querySelectorAll('svg[role="img"][aria-label]')].filter(svg =>
      visible(svg) && svg.querySelectorAll('path').length >= 2);
    const interactiveChartPresent = chartBodies.some(body =>
      chartLibrary?.getInstanceByDom?.(body)?.getOption()?.series?.some(series => series.data?.length))
      || customSvgCharts.length > 0;
    const firstScreenSummary = Boolean(summaryNode) || Boolean(methodologySummary);
    if (!firstScreenSummary) warnings.push('FIRST_SCREEN_SUMMARY_MISSING');
    if (firstScreenLongTable) warnings.push('LONG_TABLE_FIRST_SCREEN');
    if (longTableNotCollapsed) warnings.push('LONG_TABLE_NOT_COLLAPSED');
    if (interactiveRequired && !interactiveChartPresent) warnings.push('INTERACTIVITY_REQUIREMENT_LOST');
    return {version:1, warnings:[...new Set(warnings)], firstScreenSummary,
      longTableInFirstScreen:firstScreenLongTable, interactiveChartPresent, interactiveRequired};
  })();
  return { required: true, version: root.dataset.qbPageDesign, pageStyle: preset?.style ?? null, firstScreenEvidence, firstScreenSummary: methodologySummary || composeQuality.firstScreenSummary, firstScreenDiagnostics, problems: [...new Set(problems)], warnings: [...new Set(soft)],
    composeQuality, rankingEvidence: {version:1, groups:rankingGroups, assets:[...assets], observationDates} };

}

// P0（2026-12-29）口径拉齐：唯一允许在公网冒烟降级的设计问题——"首屏缺少可读的
// 核心数据证据"排版建议（前置拦截在本地严格验收 self-built 与 hybrid-v1 静态首屏
// 门禁 hybrid_spec_validator.FIRST_SCREEN_EVIDENCE_MISSING）。数据真实性红线等
// 其余问题任何档位都硬阻断。
export const SMOKE_SOFT_FIRST_SCREEN_RE = /^首屏缺少可读的核心数据证据/;

// 精确收缩降级范围：仅 profileName === 'public-smoke' 且命中
// SMOKE_SOFT_FIRST_SCREEN_RE 的那一条降为 warnings；public-smoke 下其余
// dashboardDesign.problems（方法研究页伪装有数据、同一排名合同表格与柱图不一致、
// 弱势排名正负号、排名柱图 TopN 合同、缺少可见主标题、缺少正文或核心证据等）
// 一律保留在 problems 硬阻断；self-built / fork-local / full / ui-refinement 等
// 其它档位完全保持主干原样——全部硬阻断，绝不放松。required 仅保留兼容旧调用
// 签名，不改变任何档位的阻断行为。
export function dashboardDesignGate(viewportName, design, { profileName = '', required = false } = {}) {
  const problems = [];
  const warnings = [];
  const smokeFirstScreenOnly = profileName === 'public-smoke';
  for (const problem of (design && Array.isArray(design.problems) ? design.problems : [])) {
    if (smokeFirstScreenOnly && SMOKE_SOFT_FIRST_SCREEN_RE.test(problem)) {
      warnings.push(`${viewportName}: 自建页设计提示（公网冒烟不阻断）：${problem}`);
      continue;
    }
    problems.push(`${viewportName}: 自建页设计底线：${problem}`);
  }
  for (const warning of (design && Array.isArray(design.warnings) ? design.warnings : [])) {
    warnings.push(`${viewportName}: 自建页设计提示：${warning}`);
  }
  return { problems, warnings };
}
