/* QB_EDITORIAL_RUNTIME_V1 */
/* 路线A 轻量运行时（零框架依赖）
 * 职责：1) 按 data-qbe-preset 从 qb-editorial-data JSON 取数，经 QBCharts.render
 *          确定性渲染 ECharts（bar_horizontal / bar_line_dual / line_band /
 *          line_compare / diverging_bar / waterfall），ResizeObserver 适配视口；
 *       2) 接管 [data-qbe-table-toggle] 长表 Top10 折叠交互；
 *       3) 兜底展开残留的 [data-qbe-spark] 为内联 SVG（SSR 已直出，不实例化 ECharts）；
 *       4) 声明式 LIVE 刷新 window.qbLoad()：按数据束 _liveSources 与编译期注入的
 *          凭证字典（括号访问，避免冻结识别字面量）并发取数（QB.queryGrant /
 *          QB.query），自动刷新 [data-qbe-live-metric] 数值节点、按 bind 回写数据束
 *          并重绘 ECharts；无凭证 / 离线 / 单接口失败一律静默降级保留初始快照。
 * 颜色全部读取 editorial-ds.css 的 --qbe-* 设计令牌，自动适配三套 mood。 */
(function () {
  'use strict';
  if (typeof window === 'undefined') return;

  /* ── 数据束读取（内存缓存：qbLoad 回写后重绘使用同一份） ── */
  var _bundle;
  function readBundle(force) {
    if (!force && _bundle) return _bundle;
    var node = document.getElementById('qb-editorial-data');
    if (!node) return {};
    try { _bundle = JSON.parse(node.textContent); } catch (err) {
      console.warn('[qbe] qb-editorial-data JSON 解析失败', err);
      _bundle = {};
    }
    return _bundle;
  }
  var _FORBIDDEN_SEG = { '__proto__': 1, 'constructor': 1, 'prototype': 1 };
  function pick(bundle, path) {
    if (!path) return null;
    var cur = bundle;
    var parts = String(path).split('.');
    for (var i = 0; i < parts.length; i++) {
      var seg = parts[i];
      if (!seg || _FORBIDDEN_SEG[seg]) return null;
      if (cur == null) return null;
      cur = cur[seg];
    }
    return cur == null ? null : cur;
  }
  /* 把取到的实时值写回数据束已存在的路径（只覆写，不凭空造结构；成功返回 true） */
  function setBundlePath(bundle, path, value) {
    var parts = String(path || '').split('.');
    if (!parts.length || !parts[0]) return false;
    var cur = bundle;
    for (var i = 0; i < parts.length - 1; i++) {
      var seg = parts[i];
      if (!seg || _FORBIDDEN_SEG[seg] || cur == null || typeof cur !== 'object') return false;
      if (typeof cur[seg] !== 'object' || cur[seg] == null) return false;
      cur = cur[seg];
    }
    var last = parts[parts.length - 1];
    if (!last || _FORBIDDEN_SEG[last] || cur == null || typeof cur !== 'object') return false;
    cur[last] = value;
    return true;
  }
  function specFor(el, bundle) {
    var inline = el.querySelector('script[type="application/json"]');
    if (inline) { try { return JSON.parse(inline.textContent); } catch (err) { console.warn('[qbe] 图表内联 spec 解析失败', err); } }
    var ref = el.getAttribute('data-qbe-ref');
    return ref ? pick(bundle, ref) : null;
  }

  /* ── 主题（从 CSS 设计令牌读取，自动适配 mood）── */
  function themeFor(el) {
    var host = el.closest('[data-qbe-mood]') || document.body;
    var cs = window.getComputedStyle(host);
    var v = function (name, fallback) { var val = (cs.getPropertyValue(name) || '').trim(); return val || fallback; };
    return {
      dark: host.getAttribute('data-qbe-mood') === 'terminal-dark',
      ink: v('--qbe-ink', '#18181B'), ink2: v('--qbe-ink-2', '#475569'),
      muted: v('--qbe-muted', '#64748B'), line: v('--qbe-line', '#E2E8F0'),
      surface: v('--qbe-surface', '#FFFFFF'),
      primary: v('--qbe-primary', '#1E3A5F'), primaryDeep: v('--qbe-primary-deep', '#022448'),
      navy: v('--qbe-navy', '#3B6EA5'), accent: v('--qbe-accent', '#EA580C'),
      bull: v('--qbe-bull', '#C2410C'), bear: v('--qbe-bear', '#15803D'),
      fontSans: v('--qbe-font-sans', 'system-ui, sans-serif')
    };
  }
  function alpha(hex, a) {
    var m = /^#?([0-9a-f]{6})$/i.exec(String(hex || '').trim());
    if (!m) return hex;
    var n = parseInt(m[1], 16);
    return 'rgba(' + ((n >> 16) & 255) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + a + ')';
  }
  function fmtNum(v, digits) {
    if (v == null || !isFinite(Number(v))) return '—';
    return digits != null ? Number(v).toFixed(digits) : String(v);
  }

  /* ── 公共坐标轴 ── */
  function catAxis(t, data, extra) {
    var base = { type: 'category', data: data, axisTick: { show: false }, axisLine: { lineStyle: { color: t.line } },
      axisLabel: { fontSize: 11, color: t.ink2, fontFamily: t.fontSans } };
    var out = Object.assign({}, base, extra || {});
    out.axisLabel = Object.assign({}, base.axisLabel, (extra && extra.axisLabel) || {});
    return out;
  }
  function valAxis(t, extra) {
    var base = { type: 'value', axisLine: { show: false }, axisTick: { show: false },
      axisLabel: { fontSize: 11, color: t.muted, fontFamily: t.fontSans },
      splitLine: { lineStyle: { color: t.line, type: 'dashed' } } };
    var out = Object.assign({}, base, extra || {});
    out.axisLabel = Object.assign({}, base.axisLabel, (extra && extra.axisLabel) || {});
    out.splitLine = Object.assign({}, base.splitLine, (extra && extra.splitLine) || {});
    return out;
  }
  function gridOpt(extra) { return Object.assign({ left: 6, right: 18, top: 28, bottom: 6, containLabel: true }, extra || {}); }
  function baseOption(t, grid) {
    return { animation: false, textStyle: { fontFamily: t.fontSans, color: t.ink },
      tooltip: { trigger: 'axis', confine: true, textStyle: { fontSize: 12 } }, grid: gridOpt(grid) };
  }

  /* ── preset 1：水平条形图（行业分布等排名）── */
  function buildBarHorizontal(spec, t) {
    var items = (spec.items || []).map(function (it) { return { name: String(it.name), value: Number(it.value) || 0 }; });
    if (!items.length) throw new Error('BAR_HORIZONTAL_EMPTY');
    var ramp = t.dark ? [t.primary, t.navy, t.muted, '#565A63'] : [t.primary, t.navy, '#94A3B8', '#CBD5E1'];
    var colorAt = function (i) { return i === 0 ? ramp[0] : i === 1 ? ramp[1] : i < 4 ? ramp[2] : ramp[3]; };
    var total = spec.total != null ? Number(spec.total) || items.reduce(function (s, it) { return s + it.value; }, 0)
      : items.reduce(function (s, it) { return s + it.value; }, 0);
    var digits = spec.digits != null ? spec.digits : (items.some(function (it) { return it.value % 1 !== 0; }) ? 1 : 0);
    var rev = items.slice().reverse();
    var seriesData = rev.map(function (it, idx) {
      return { value: it.value, itemStyle: { color: colorAt(items.length - 1 - idx), borderRadius: [0, 2, 2, 0] } };
    });
    var labelFmt = function (p) {
      var base = fmtNum(p.value, digits);
      return spec.show_pct ? base + ' (' + (total ? (p.value / total * 100).toFixed(1) : '0.0') + '%)' : base;
    };
    var option = baseOption(t, { left: 6, right: 60, top: 8, bottom: 4 });
    option.tooltip = { trigger: 'item', confine: true, textStyle: { fontSize: 12 } };
    option.xAxis = valAxis(t, { min: 0 });
    option.yAxis = catAxis(t, rev.map(function (it) { return it.name; }),
      { axisLabel: { fontSize: 12, color: t.ink, fontWeight: 600, interval: 0 } });
    option.series = [{ type: 'bar', data: seriesData, barMaxWidth: 16, barCategoryGap: '38%',
      label: { show: true, position: 'right', fontSize: 11, color: t.ink2, fontFamily: 'ui-monospace, Consolas, monospace', formatter: labelFmt } }];
    return {
      height: Math.max(240, Math.min(400, items.length * 30 + 44)),
      option: option,
      table: { columns: ['名称', '数值'], rows: items.map(function (it) { return [it.name, fmtNum(it.value, digits)]; }) }
    };
  }

  /* ── preset 2：柱+折线双轴量价图 ── */
  function buildBarLineDual(spec, t) {
    var cats = (spec.categories || []).map(String);
    var bars = spec.bar && spec.bar.values || [];
    var lineVals = spec.line && spec.line.values || [];
    if (!cats.length || bars.length !== cats.length) throw new Error('BAR_LINE_DUAL_SHAPE');
    var maxBar = Math.max.apply(null, bars.map(Number));
    var barData = bars.map(function (v, i) {
      var n = Number(v);
      return { value: isFinite(n) ? n : null, itemStyle: { color: n === maxBar ? t.primaryDeep : t.primary, borderRadius: [2, 2, 0, 0] } };
    });
    var lineData = lineVals.map(function (v) { var n = Number(v); return isFinite(n) ? n : null; });
    var option = baseOption(t, { right: 46 });
    option.legend = { top: 0, right: 0, itemWidth: 10, itemHeight: 10, icon: 'roundRect',
      textStyle: { fontSize: 11, color: t.muted, fontFamily: t.fontSans } };
    option.xAxis = catAxis(t, cats);
    option.yAxis = [
      valAxis(t, { min: 0, axisLabel: { color: t.ink2 } }),
      valAxis(t, { min: 0, splitLine: { show: false }, axisLabel: { color: t.accent } })
    ];
    option.series = [
      { name: spec.bar && spec.bar.name || '柱', type: 'bar', data: barData, barMaxWidth: 22, yAxisIndex: 0 },
      { name: spec.line && spec.line.name || '线', type: 'line', data: lineData, yAxisIndex: 1,
        symbol: 'circle', symbolSize: 6, smooth: false, lineStyle: { width: 2, color: t.accent },
        itemStyle: { color: t.accent, borderColor: t.surface, borderWidth: 1.5 },
        connectNulls: false }
    ];
    var rows = cats.map(function (c, i) { return [c, fmtNum(bars[i], 2), fmtNum(lineData[i], 1)]; });
    return { height: 300, option: option,
      table: { columns: ['名称', spec.bar && spec.bar.name || '柱', spec.line && spec.line.name || '线'], rows: rows } };
  }

  /* ── preset 3：时序曲线 + ±2σ 阈值带 + 事件锚点 ── */
  function buildLineBand(spec, t) {
    var dates = (spec.dates || []).map(String);
    var values = (spec.values || []).map(function (v) { var n = Number(v); return isFinite(n) ? n : null; });
    if (!dates.length || values.length !== dates.length) throw new Error('LINE_BAND_SHAPE');
    var name = spec.name || 'Z-Score';
    var upper = (spec.band_upper || []).map(function (v) { return v == null ? null : Number(v); });
    var lower = (spec.band_lower || []).map(function (v) { return v == null ? null : Number(v); });
    var hasBand = upper.length === dates.length && lower.length === dates.length;
    var thresholds = (spec.thresholds || []).map(Number).filter(function (n) { return isFinite(n); });
    var series = [];
    if (hasBand) {
      var lowerSafe = lower.map(function (v) { return v == null ? null : v; });
      var diffSafe = upper.map(function (v, i) { return v == null || lower[i] == null ? null : v - lower[i]; });
      series.push({ name: 'band_lo', type: 'line', data: lowerSafe, stack: 'qbe-band', symbol: 'none', silent: true,
        lineStyle: { opacity: 0 }, areaStyle: { opacity: 0 }, tooltip: { show: false } });
      series.push({ name: 'band_rng', type: 'line', data: diffSafe, stack: 'qbe-band', symbol: 'none', silent: true,
        lineStyle: { opacity: 0 }, areaStyle: { color: alpha(t.primary, 0.10) }, tooltip: { show: false } });
    }
    var mainMark = { silent: false, data: [] };
    var markLineData = thresholds.map(function (v) {
      return { yAxis: v, lineStyle: { type: 'dashed', color: v === 0 ? t.muted : t.accent, width: 1 },
        label: { formatter: 'Z' + (v > 0 ? '+' : '') + v, position: 'end', fontSize: 10, color: v === 0 ? t.muted : t.accent, fontFamily: 'ui-monospace, Consolas, monospace' } };
    });
    if (spec.zero_line) markLineData.push({ yAxis: 0, lineStyle: { type: 'solid', color: t.line, width: 1 },
      label: { show: false } });
    var last = values.length - 1;
    var lastVal = values[last];
    var digits = spec.digits != null ? spec.digits : 2;
    series.push({ name: name, type: 'line', data: values, smooth: false, symbol: 'none', z: 3,
      lineStyle: { width: 2, color: t.primary },
      markLine: { symbol: 'none', silent: true, data: markLineData },
      markPoint: { silent: false, symbol: 'circle', symbolSize: 9,
        itemStyle: { color: t.accent, borderColor: t.surface, borderWidth: 1.5 },
        label: { show: true, position: lastVal != null && lastVal < 0 ? 'top' : 'bottom', fontSize: 10,
          color: t.accent, fontFamily: 'ui-monospace, Consolas, monospace',
          formatter: (spec.current_label || '当前') + ' ' + fmtNum(lastVal, digits) },
        data: lastVal == null ? [] : [{ coord: [last, lastVal] }] } });
    var option = baseOption(t, { top: hasBand ? 18 : 28, bottom: 8, right: 40 });
    delete option.legend;
    option.xAxis = catAxis(t, dates, {
      axisLabel: { fontSize: 10, color: t.muted,
        formatter: function (v) { v = String(v); return v.length >= 10 ? v.slice(5) : v; },
        interval: Math.max(0, Math.ceil(dates.length / 8) - 1) } });
    option.yAxis = valAxis(t, { scale: true, min: undefined });
    option.series = series;
    var cols = [spec.date_name || '日期', name];
    var rows = dates.map(function (d, i) {
      var r = [d, fmtNum(values[i], digits)];
      if (hasBand) { r.push(fmtNum(upper[i], digits)); r.push(fmtNum(lower[i], digits)); }
      return r;
    });
    if (hasBand) { cols.push('带上沿'); cols.push('带下沿'); }
    return { height: 300, option: option, table: { columns: cols, rows: rows } };
  }

  /* ── preset 4：多曲线净值对比 ── */
  function buildLineCompare(spec, t) {
    var list = (spec.series || []).filter(function (s) { return s && Array.isArray(s.values); });
    if (list.length < 1) throw new Error('LINE_COMPARE_EMPTY');
    var n = Math.max.apply(null, list.map(function (s) { return s.values.length; }));
    var dates = (spec.dates || []).map(String);
    var labels = dates.length === n ? dates : list[0].values.map(function (_, i) { return String(i + 1); });
    var palette = [t.accent, t.bear, t.navy, t.muted];
    var option = baseOption(t, {});
    option.legend = { top: 0, left: 0, itemWidth: 14, itemHeight: 2,
      textStyle: { fontSize: 11, color: t.muted, fontFamily: t.fontSans } };
    option.xAxis = catAxis(t, labels, {
      axisLabel: { fontSize: 10, color: t.muted,
        formatter: function (v) { v = String(v); return v.length >= 10 ? v.slice(5) : v; },
        interval: Math.max(0, Math.ceil(n / 8) - 1) } });
    option.yAxis = valAxis(t, { min: spec.y_min != null ? Number(spec.y_min) : 0 });
    option.series = list.map(function (s, i) {
      return { name: String(s.name || ('序列' + (i + 1))), type: 'line', data: s.values.map(function (v) { var x = Number(v); return isFinite(x) ? x : null; }),
        smooth: false, symbol: 'none', lineStyle: { width: i === 0 ? 2.5 : 1.8, color: s.color || palette[i % palette.length],
          type: i > 1 ? 'dashed' : 'solid' }, itemStyle: { color: s.color || palette[i % palette.length] } };
    });
    var cols = ['日期'].concat(list.map(function (s) { return String(s.name || '序列'); }));
    var rows = [];
    for (var i = 0; i < n; i++) {
      var r = [dates[i] != null ? dates[i] : String(i + 1)];
      list.forEach(function (s) { r.push(fmtNum(s.values[i], 3)); });
      rows.push(r);
    }
    return { height: 300, option: option, table: { columns: cols, rows: rows } };
  }

  /* ── preset 5：双向发散条 ── */
  function buildDivergingBar(spec, t) {
    var cats = (spec.categories || []).map(String);
    var values = (spec.values || []).map(function (v) { var n = Number(v); return isFinite(n) ? n : 0; });
    if (!cats.length || values.length !== cats.length) throw new Error('DIVERGING_BAR_SHAPE');
    var digits = spec.digits != null ? spec.digits : 2;
    var data = values.map(function (v) {
      return { value: v, itemStyle: { color: v >= 0 ? t.primary : t.bear, borderRadius: 2 } };
    });
    var option = baseOption(t, { left: 6, right: 46, top: 8, bottom: 4 });
    option.tooltip = { trigger: 'item', confine: true, textStyle: { fontSize: 12 } };
    option.xAxis = valAxis(t, { min: function (e) { return Math.min(0, e.min); }, max: function (e) { return Math.max(0, e.max); } });
    option.yAxis = catAxis(t, cats, { axisLabel: { fontSize: 12, color: t.ink } });
    option.series = [{ type: 'bar', data: data, barMaxWidth: 18, barCategoryGap: '40%',
      markLine: { symbol: 'none', silent: true, data: [{ xAxis: 0, lineStyle: { color: t.line, width: 1 } }] },
      label: { show: true, position: 'right', fontSize: 11, color: t.ink2, fontFamily: 'ui-monospace, Consolas, monospace',
        formatter: function (p) { return (p.value > 0 ? '+' : '') + fmtNum(p.value, digits); } } }];
    return { height: Math.max(160, Math.min(320, cats.length * 44 + 40)), option: option,
      table: { columns: ['类别', '数值'], rows: cats.map(function (c, i) { return [c, fmtNum(values[i], digits)]; }) } };
  }

  /* ── preset 6：瀑布图 ── */
  function buildWaterfall(spec, t) {
    var cats = (spec.categories || []).map(String);
    var deltas = (spec.values || []).map(function (v) { var n = Number(v); return isFinite(n) ? n : 0; });
    if (!cats.length || deltas.length !== cats.length) throw new Error('WATERFALL_SHAPE');
    var cum = Number(spec.start) || 0;
    var helper = [], bars = [];
    deltas.forEach(function (v) {
      var base = v >= 0 ? cum : cum + v;
      helper.push(base);
      bars.push({ value: Math.abs(v), itemStyle: { color: v >= 0 ? t.bull : t.bear, borderRadius: 2 } });
      cum += v;
    });
    var digits = spec.digits != null ? spec.digits : 2;
    var option = baseOption(t, { top: 18 });
    option.xAxis = catAxis(t, cats, { axisLabel: { fontSize: 10, interval: 0, rotate: cats.length > 6 ? 30 : 0 } });
    option.yAxis = valAxis(t, { min: function (e) { return Math.min(0, e.min); }, scale: true });
    option.series = [
      { type: 'bar', stack: 'qbe-wf', data: helper, barMaxWidth: 26, silent: true, itemStyle: { color: 'transparent' }, tooltip: { show: false } },
      { type: 'bar', stack: 'qbe-wf', data: bars, barMaxWidth: 26,
        label: { show: true, position: 'top', fontSize: 10, color: t.ink2, fontFamily: 'ui-monospace, Consolas, monospace',
          formatter: function (p) { var v = deltas[p.dataIndex]; return (v > 0 ? '+' : '') + fmtNum(v, digits); } } }
    ];
    var cum2 = Number(spec.start) || 0;
    var rows = cats.map(function (c, i) { cum2 += deltas[i]; return [c, fmtNum(deltas[i], digits), fmtNum(cum2, digits)]; });
    return { height: 300, option: option, table: { columns: ['项目', '变动', '累计'], rows: rows } };
  }

  var BUILDERS = {
    bar_horizontal: buildBarHorizontal,
    bar_line_dual: buildBarLineDual,
    line_band: buildLineBand,
    line_compare: buildLineCompare,
    diverging_bar: buildDivergingBar,
    waterfall: buildWaterfall
  };

  /* ── 图表渲染主流程（chartConfigFor 可重复调用，支撑 LIVE 刷新重绘） ── */
  function chartConfigFor(el) {
    var preset = el.getAttribute('data-qbe-preset') || '';
    var build = BUILDERS[preset];
    if (!build) { el.dataset.qbRenderError = 'EDITORIAL_PRESET_UNKNOWN:' + preset; return null; }
    var spec = specFor(el, readBundle());
    if (spec == null) { el.dataset.qbRenderError = 'EDITORIAL_SPEC_MISSING:' + (el.getAttribute('data-qbe-ref') || '(无 ref)'); return null; }
    var t = themeFor(el);
    var built;
    try { built = build(spec, t); } catch (err) {
      el.dataset.qbRenderError = 'EDITORIAL_PRESET_FAILED:' + err.message;
      return null;
    }
    var vw = window.innerWidth || 1440;
    var height = Number(el.getAttribute('data-qbe-height')) ||
      (vw <= 480 ? 250 : vw <= 900 ? 280 : (built.height || 300));
    return {
      title: el.getAttribute('data-qbe-title') || preset,
      height: height,
      type: preset,
      table: built.table,
      draw: function (lib) {
        var chart = lib.init(el, null, { renderer: 'canvas' });
        chart.setOption(built.option);
        return chart;
      }
    };
  }
  function drawChart(el, config) {
    window.QBCharts.render(el, config).then(function (chart) {
      if (!chart || typeof ResizeObserver !== 'function') return;
      var frame = 0;
      var ro = new ResizeObserver(function () {
        if (frame) return;
        frame = window.requestAnimationFrame(function () {
          frame = 0;
          if (el.isConnected && !chart.isDisposed()) chart.resize();
        });
      });
      ro.observe(el);
    });
  }
  function renderCharts() {
    var els = document.querySelectorAll('[data-qbe-chart]');
    if (!els.length) return;
    if (!window.QBCharts || typeof window.QBCharts.render !== 'function') {
      console.warn('[qbe] QBCharts 加载器不可用，图表跳过');
      return;
    }
    Array.prototype.forEach.call(els, function (el) {
      if (el.__qbeDone) return;
      el.__qbeDone = true;
      var config = chartConfigFor(el);
      if (config) drawChart(el, config);
    });
  }
  /* LIVE 刷新重绘：按（可能已被 qbLoad 回写的）数据束重建全部图表配置 */
  function refreshCharts() {
    if (!window.QBCharts || typeof window.QBCharts.render !== 'function') return;
    Array.prototype.forEach.call(document.querySelectorAll('[data-qbe-chart]'), function (el) {
      el.__qbeDone = true;
      var config = chartConfigFor(el);
      if (config) drawChart(el, config);
    });
  }

  /* ── 长表 Top10 折叠/展开 ── */
  function wireToggles() {
    document.addEventListener('click', function (ev) {
      var target = ev.target;
      var btn = target && target.closest ? target.closest('[data-qbe-table-toggle]') : null;
      if (!btn) return;
      var scope = btn.closest('.qbe-panel') || document;
      var table = btn.getAttribute('data-qbe-table-target')
        ? document.getElementById(btn.getAttribute('data-qbe-table-target'))
        : scope.querySelector('.qbe-table');
      if (!table) return;
      var per = Number(table.getAttribute('data-qbe-collapsible')) || 10;
      var rows = table.querySelectorAll('tbody tr');
      var extras = table.querySelectorAll('tbody tr[data-qbe-extra]');
      if (!extras.length && rows.length > per) {
        extras = [];
        for (var i = per; i < rows.length; i++) extras.push(rows[i]);
      }
      var expand = btn.getAttribute('data-qbe-expanded') !== '1';
      Array.prototype.forEach.call(extras, function (tr) {
        if (expand) tr.removeAttribute('hidden'); else tr.setAttribute('hidden', 'hidden');
      });
      btn.setAttribute('data-qbe-expanded', expand ? '1' : '0');
      var n = rows.length, k = Math.min(per, n);
      btn.textContent = expand
        ? (btn.getAttribute('data-label-collapse') || '收起至前 ' + k + ' 条')
        : (btn.getAttribute('data-label-expand') || '展开全部 ' + n + ' 条');
      var counterText = expand ? ('显示全部 ' + n + ' 条') : ('显示前 ' + k + ' 条 / 共 ' + n + ' 条');
      Array.prototype.forEach.call(scope.querySelectorAll('[data-qbe-row-counter]'), function (c) {
        c.textContent = counterText;
      });
    });
  }

  /* ── Sparkline 兜底（SSR 已直出，仅处理残留属性）── */
  function sparkSVG(values, cls) {
    var min = Math.min.apply(null, values), max = Math.max.apply(null, values);
    var span = max - min || 1, n = values.length;
    var pts = values.map(function (v, i) {
      var x = (i / (n - 1)) * 56 + 2;
      var y = 18 - ((v - min) / span) * 14;
      return x.toFixed(1) + ',' + y.toFixed(1);
    });
    var last = pts[n - 1].split(',');
    return '<svg class="qbe-spark-svg' + (cls ? ' ' + cls : '') + '" viewBox="0 0 60 22" aria-hidden="true">' +
      '<polyline fill="none" stroke="currentColor" stroke-width="1.5" points="' + pts.join(' ') + '"/>' +
      '<circle cx="' + last[0] + '" cy="' + last[1] + '" r="2" fill="currentColor"/></svg>';
  }
  function renderSparks() {
    var els = document.querySelectorAll('[data-qbe-spark]');
    Array.prototype.forEach.call(els, function (el) {
      var values = String(el.getAttribute('data-qbe-spark') || '').split(',')
        .map(function (s) { return Number(s.trim()); }).filter(function (n) { return isFinite(n); });
      if (values.length < 2) { el.removeAttribute('data-qbe-spark'); return; }
      var cls = (el.getAttribute('class') || '').replace(/qbe-spark-svg/g, '').trim();
      var holder = document.createElement('span');
      holder.className = 'qbe-spark';
      holder.innerHTML = sparkSVG(values, cls);
      el.parentNode.replaceChild(holder, el);
    });
  }

  /* ── 声明式 LIVE 刷新（qbLoad；零手写 fetch）──
   * 数据束 _liveSources 契约：{ "<role_id>": { kind: "grant"|"package", asset?, bind?,
   *   timeout_ms? } }；bind 为 { "<数据束路径>": "<实时路径>" } 字符串映射。
   * 实时路径解析空间：grant → { rows: QB.snapshotRows(out, grant_id), out }；
   * package → { out }；单元格 {v,d,unit} 自动取 v。数值节点用
   * data-qbe-live-metric + data-qbe-live-role/-field/-digits 声明刷新目标。 */
  function findCredential(roleId, creds) {
    var roles = creds && creds.roles;
    if (!roles || typeof roles !== 'object') return null;
    var keys = Object.keys(roles);
    var role = roleId ? roles[roleId] : null;
    if (!role && roleId) {
      for (var i = 0; i < keys.length; i++) {
        var r = roles[keys[i]];
        if (r && (r.id === roleId || r.grant_id === roleId || r.package_id === roleId)) { role = r; break; }
      }
    }
    if (!role && keys.length === 1) role = roles[keys[0]];
    return role ? { endpoint: creds.endpoint, role: role } : null;
  }
  function cellValue(node) {
    if (node && typeof node === 'object' && !Array.isArray(node) &&
        (node.v !== undefined || node.d !== undefined || node.unit !== undefined)) return node.v;
    return node;
  }
  function fetchLiveSource(roleId, cfg, creds, QB) {
    var cred = findCredential(roleId, creds);
    if (!cred) return Promise.reject(new Error('EDITORIAL_LIVE_ROLE_UNBOUND'));
    var role = cred.role;
    var gid = role.grant_id || (role.kind === 'grant' ? role.id : '');
    var call;
    if (gid && typeof QB.queryGrant === 'function') {
      var qArgs = { endpoint: cred.endpoint, grant_id: gid, signature: role.signature };
      if (cfg && cfg.asset) qArgs.asset = String(cfg.asset);
      call = QB.queryGrant(qArgs);
    } else if ((role.package_id || role.id) && typeof QB.query === 'function') {
      call = QB.query({ endpoint: cred.endpoint, package_id: role.package_id || role.id, signature: role.signature });
    } else {
      return Promise.reject(new Error('EDITORIAL_LIVE_ROLE_UNBOUND'));
    }
    var ms = cfg && Number(cfg.timeout_ms) > 0 ? Number(cfg.timeout_ms) : 20000;
    return new Promise(function (resolve, reject) {
      var done = false;
      var timer = setTimeout(function () {
        if (!done) { done = true; reject(new Error('EDITORIAL_LIVE_TIMEOUT')); }
      }, ms);
      Promise.resolve(call).then(function (out) {
        if (done) return;
        done = true; clearTimeout(timer);
        var rows = null;
        if (gid && typeof QB.snapshotRows === 'function') {
          try { rows = QB.snapshotRows(out, gid) || null; } catch (err) { rows = null; }
        }
        resolve({ out: out, rows: rows });
      }, function (err) {
        if (done) return;
        done = true; clearTimeout(timer);
        reject(err);
      });
    });
  }
  function applyLiveBundle(bundle, fetched) {
    var sources = bundle && bundle._liveSources;
    var changed = [];
    if (!sources || typeof sources !== 'object') return changed;
    Object.keys(sources).forEach(function (roleId) {
      var result = fetched[roleId];
      var bind = sources[roleId] && sources[roleId].bind;
      if (!result || !result.ok || !bind || typeof bind !== 'object') return;
      Object.keys(bind).forEach(function (bundlePath) {
        var livePath = bind[bundlePath];
        if (typeof livePath !== 'string' || typeof bundlePath !== 'string') return;
        var value = cellValue(pick(result.view, livePath));
        if (value == null) return;
        if (!setBundlePath(bundle, bundlePath, value)) return;
        changed.push(bundlePath);
      });
    });
    return changed;
  }
  function refreshLiveMetrics(fetched) {
    var els = document.querySelectorAll('[data-qbe-live-metric]');
    if (!els.length) return 0;
    var updated = 0;
    var firstOk = null;
    Object.keys(fetched).forEach(function (k) { if (!firstOk && fetched[k] && fetched[k].ok) firstOk = fetched[k]; });
    Array.prototype.forEach.call(els, function (el) {
      var roleId = el.getAttribute('data-qbe-live-role') || '';
      var result = roleId ? fetched[roleId] : firstOk;
      if (!result || !result.ok) { el.setAttribute('data-qbe-live-status', 'stale'); return; }
      var field = el.getAttribute('data-qbe-live-field') || '';
      var value = cellValue(pick(result.view, field));
      if (value == null || value === '') { el.setAttribute('data-qbe-live-status', 'stale'); return; }
      var digits = el.getAttribute('data-qbe-live-digits');
      el.textContent = (isFinite(Number(value)) && String(value).trim() !== '')
        ? fmtNum(Number(value), digits != null && digits !== '' ? Number(digits) : null)
        : String(value);
      el.setAttribute('data-qbe-live-status', 'live');
      updated++;
    });
    return updated;
  }
  async function qbLoad() {
    try {
      /* 括号访问：快照冻结（always_deliver）按「脚本块内含凭证字典字面量」识别并整块
       * 替换引导脚本，运行时源码与注释都不得出现该字面量（同 hybrid-runtime 的
       * getHost() 约定）；冻结后此读取得到空 roles → qbLoad 静默降级保留快照。 */
      var creds = window['__QB_CREDENTIALS__'];
      var QB = window.QB;
      var bundle = readBundle(true);
      var sources = bundle && bundle._liveSources;
      if (!creds || !QB || !sources || typeof sources !== 'object') {
        return { ok: false, code: 'EDITORIAL_LIVE_UNAVAILABLE' };
      }
      var roleIds = Object.keys(sources).filter(function (k) {
        return sources[k] && typeof sources[k] === 'object';
      });
      if (!roleIds.length) return { ok: false, code: 'EDITORIAL_LIVE_UNAVAILABLE' };
      var fetched = {};
      await Promise.all(roleIds.map(function (roleId) {
        return fetchLiveSource(roleId, sources[roleId], creds, QB).then(
          function (result) {
            fetched[roleId] = {
              ok: true, out: result.out, rows: result.rows,
              /* 路径解析空间：grant → { rows, out }；package → out（输出键为自然根） */
              view: (result.rows && typeof result.rows === 'object') ? { rows: result.rows, out: result.out } : result.out,
            };
          },
          function (err) { fetched[roleId] = { ok: false, code: String((err && err.message) || err) }; });
      }));
      var changed = applyLiveBundle(bundle, fetched);
      var metrics = refreshLiveMetrics(fetched);
      if (changed.length) {
        /* 回写 DOM 数据束（< 转义保持 HTML 安全），让后续读取与新渲染同源 */
        try {
          var node = document.getElementById('qb-editorial-data');
          if (node) node.textContent = JSON.stringify(bundle).replace(/</g, '\\u003c');
        } catch (err) { /* DOM 不可写时保留内存态即可 */ }
        refreshCharts();
      }
      var okCount = 0;
      roleIds.forEach(function (k) { if (fetched[k] && fetched[k].ok) okCount++; });
      return { ok: okCount > 0, updated_sources: okCount, updated_metrics: metrics,
               updated_refs: changed.length };
    } catch (err) {
      try { console.warn('[qbe] LIVE 刷新失败，保留快照展示', err); } catch (e2) { /* ignore */ }
      return { ok: false, code: 'EDITORIAL_LIVE_FAILED' };
    }
  }
  window.qbLoad = qbLoad;

  function init() {
    renderSparks();
    wireToggles();
    renderCharts();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true });
  else init();

  window.QBEditorial = { version: 1, init: init, renderCharts: renderCharts, refreshCharts: refreshCharts, qbLoad: qbLoad, sparkSVG: sparkSVG };
})();
