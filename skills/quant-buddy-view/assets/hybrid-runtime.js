/* QB_HYBRID_RUNTIME_V1 — QuantBuddy hybrid-v1 declarative renderer.
window.QBHybrid = {version, mount, hydrate, renderElement, resolvePath, buildChartOption}; */
(function () {
'use strict';
const getHost = () => typeof window !== 'undefined' ? window
: (typeof globalThis !== 'undefined' ? globalThis : null);
const getDoc = () => typeof document !== 'undefined' ? document
: (getHost() && getHost().document ? getHost().document : null);
const isNarrow480 = () => {
const h = getHost();
return !!h && typeof h.innerWidth === 'number' && h.innerWidth < 480;
};
const FORBIDDEN = ['__proto__', 'constructor', 'prototype'];
const parseSegments = path => {
const raw = String(path == null ? '' : path).trim();
if (!raw) return null;
const segs = raw.split('.');
for (const seg of segs) if (!/^[\w$]+$/.test(seg)) return null;
return segs;
};
function resolvePath(obj, path) {
if (obj == null) return undefined;
const segs = typeof path === 'number' ? [String(path)] : parseSegments(path);
if (!segs) return undefined;
let cur = obj;
for (const seg of segs) {
if (cur == null || typeof cur !== 'object') return undefined;
if (FORBIDDEN.indexOf(seg) !== -1) return undefined;
cur = Array.isArray(cur) && /^\d+$/.test(seg) ? cur[Number(seg)] : cur[seg];
}
return cur;
}
function appendChildren(el, children) {
const d = getDoc();
if (!el || !d) return;
const list = Array.isArray(children) ? children : (children == null ? [] : [children]);
for (const c of list) {
if (c == null || c === false) continue;
if (Array.isArray(c)) { appendChildren(el, c); continue; }
if (typeof c === 'object' && c.nodeType) { el.appendChild(c); continue; }
el.appendChild(d.createTextNode(String(c)));
}
}
function h(tag, attrs, children) {
const d = getDoc();
if (!d) return null;
const el = d.createElement(tag);
if (attrs) for (const k of Object.keys(attrs)) {
const v = attrs[k];
if (v == null || v === false) continue;
if (k === 'class') el.className = String(v);
else if (k === 'text') el.textContent = String(v);
else if (k === 'style' && typeof v === 'object') {
for (const sk of Object.keys(v)) el.style.setProperty(sk, String(v[sk]));
} else if (typeof v !== 'object' && typeof v !== 'function') {
el.setAttribute(k, v === true ? '' : String(v));
}
}
appendChildren(el, children);
return el;
}
function walk(el, fn) {
if (!el || typeof el !== 'object') return;
fn(el);
const kids = el.childNodes || el.children;
if (!kids || typeof kids.length !== 'number') return;
for (const k of Array.prototype.slice.call(kids)) walk(k, fn);
}
const collectAttrs = (rootEl, attr) => {
const out = [];
walk(rootEl, el => {
if (el && typeof el.getAttribute === 'function' && el.getAttribute(attr) !== null) out.push(el);
});
return out;
};
const kebab = name => String(name || '').replace(/([a-z0-9])([A-Z])/g, '$1-$2').toLowerCase();
const appendTag = (parent, tag) => { const c = h(tag); parent.appendChild(c); return c; };
const tableScroll = table => {
const scroll = h('div', {class: 'qb-table-scroll'});
scroll.appendChild(table);
return scroll;
};
function fmtNumber(v, digits) {
const n = Number(v);
if (!isFinite(n)) return '—';
const d = typeof digits === 'number' && isFinite(digits) ? Math.max(0, Math.min(6, digits)) : 2;
return n.toLocaleString('zh-CN', {minimumFractionDigits: d, maximumFractionDigits: d});
}
const finiteOrNull = v => { const n = Number(v); return isFinite(n) ? n : null; };
const cellText = (cell, digits) => cell == null ? '—'
: (cell !== '' && isFinite(Number(cell)) ? fmtNumber(cell, digits) : String(cell));
const PALETTE = ['#1E3A5F', '#EA580C', '#3B6EA5', '#C2410C', '#6B7A90', '#8A94A6'];
const toNumArray = arr => !Array.isArray(arr) ? []
: arr.map(v => { const n = Number(v); return isFinite(n) ? n : null; });
const normalizeEncode = encode => {
const x = encode && Array.isArray(encode.x) ? encode.x.map(String) : [];
const y = encode && encode.y && typeof encode.y === 'object' && !Array.isArray(encode.y) ? encode.y : {};
const series = Object.keys(y).map(k => ({name: k, data: toNumArray(y[k])}));
return {x, series};
};
const axisFont = o => (o && o.narrow ? 10 : 12);
const valAxis = (o, extra) => Object.assign({type: 'value', axisLabel: {fontSize: axisFont(o)},
splitLine: {lineStyle: {color: '#EEE9DF'}}}, extra || {});
function buildChartOption(preset, encode, opts) {
const narrow = !!(opts && opts.narrow);
const {x, series} = normalizeEncode(encode);
const option = {
series: [],
color: PALETTE, animation: false, tooltip: {trigger: 'axis'},
grid: {left: 6, right: 12, top: narrow ? 26 : 30, bottom: 4, containLabel: true},
legend: series.length > 1 ? {left: 'left', top: 0, textStyle: {fontSize: narrow ? 10 : 12}} : {show: false},
xAxis: {type: 'category', data: x, axisLabel: narrow ? {rotate: 45, fontSize: 10} : {fontSize: 12}}
};
if (opts && opts.title) {
option.title = {text: opts.title, left: 'left', textStyle: {fontSize: 13, color: '#1E3A5F', fontWeight: 600}};
option.grid.top += 26;
}
switch (preset) {
case 'nav_drawdown_dual':
option.yAxis = [valAxis(opts, {scale: true, name: '净值'}),
valAxis(opts, {scale: true, name: '回撤%', axisLabel: {fontSize: axisFont(opts), formatter: '{value}%'}, splitLine: {show: false}})];
series.forEach((s, i) => option.series.push({name: s.name, type: 'line', data: s.data, smooth: false, symbol: 'none',
yAxisIndex: Math.min(i, 1), lineStyle: {type: i === 0 ? 'solid' : 'dashed'}}));
return option;
case 'bar_compare':
option.yAxis = [valAxis(opts)];
series.forEach(s => option.series.push({name: s.name, type: 'bar', data: s.data, barWidth: '52%'}));
return option;
case 'pe_trend':
option.yAxis = [valAxis(opts, {scale: true})];
series.forEach(s => option.series.push({name: s.name, type: 'line', data: s.data, smooth: false,
markLine: {silent: true, symbol: 'none', label: {fontSize: 10},
lineStyle: {type: 'dashed', color: '#EA580C'}, data: [{type: 'average', name: '均值'}]}}));
return option;
case 'line_multi':
option.yAxis = [valAxis(opts, {scale: true})];
series.forEach(s => option.series.push({name: s.name, type: 'line', data: s.data, smooth: false, symbol: 'none', lineStyle: {width: 2}}));
return option;
case 'score_bar': {
let rows = series.length ? series[0].data.map((v, i) => ({name: x[i] != null ? x[i] : '', value: v})) : [];
const asc = (opts && opts.order) === 'asc';
rows = rows.slice().sort((a, b) => {
const av = finiteOrNull(a.value); const bv = finiteOrNull(b.value);
return av == null && bv == null ? 0 : av == null ? 1 : bv == null ? -1 : asc ? av - bv : bv - av;
});
option.xAxis = Object.assign(valAxis(opts), {min: 0});
option.yAxis = {type: 'category', data: rows.map(r => r.name), axisLabel: {fontSize: narrow ? 10 : 12}};
option.series = [{name: series.length ? series[0].name : '评分', type: 'bar', data: rows.map(r => r.value)}];
return option;
}
default: return buildChartOption('line_multi', encode, opts);
}
}
function makeCtx(spec, state) {
const sources = (spec && spec.dataSources) || {};
return {spec, narrow: isNarrow480(),
source(key) {
if (!key) return {data: null, mode: null, asOf: null};
const cfg = sources[key] || {};
const live = state && state.live && state.live[key];
if (live) return {data: live.out, mode: 'LIVE', asOf: live.asOf || cfg.asOf || ''};
const snap = cfg.fallbackSnapshotRef && spec.snapshots ? spec.snapshots[cfg.fallbackSnapshotRef] : null;
return {data: snap, mode: 'SNAPSHOT', asOf: (snap && snap.asOf) || cfg.asOf || ''};
}};
}
function deref(value, data) {
if (!value || typeof value !== 'object') return value;
if (Array.isArray(value)) return value.map(v => deref(v, data));
if (typeof value.$ref === 'string') {
const v = resolvePath(data || {}, value.$ref);
return v === undefined ? null : v;
}
const out = {};
for (const k of Object.keys(value)) out[k] = deref(value[k], data);
return out;
}
const badge = (info, mode) => h('span', {class: 'qbh-badge qbh-badge-' + mode.toLowerCase()}, [
h('span', {class: 'qbh-badge-mode', text: mode}),
info && info.asOf ? h('span', {class: 'qbh-badge-date', text: String(info.asOf)}) : null]);
const COMPONENTS = {};
COMPONENTS.ResearchHeader = function (el, p) {
appendChildren(el, [h('h1', {class: 'qbh-title', text: p.title || ''}),
p.subtitle ? h('p', {class: 'qbh-subtitle', text: String(p.subtitle)}) : null,
Array.isArray(p.tags) && p.tags.length ? h('div', {class: 'qbh-tag-row'},
p.tags.map(t => h('span', {class: 'qbh-tag', text: String(t)}))) : null,
Array.isArray(p.assets) && p.assets.length ? h('div', {class: 'qbh-asset-row'},
p.assets.map(a => h('span', {class: 'qbh-asset-badge'}, [
h('span', {class: 'qbh-asset-name', text: String(a.name || a.asset || '')}),
a.code ? h('span', {class: 'qbh-asset-code', text: String(a.code)}) : null]))) : null,
p.asOf ? h('div', {class: 'qbh-title-meta'}, h('span', {class: 'qbh-asof', text: '观察日 ' + String(p.asOf)})) : null]);
};
COMPONENTS.SectionGrid = function (el, p, ctx, node, spec) {
const grid = h('div', {class: 'qbh-grid'});
const elems = spec.elements || {};
const children = Array.isArray(p.children) ? p.children : (Array.isArray(node.children) ? node.children : []);
for (const child of children) {
let childId = null; let span = 12;
if (typeof child === 'string') childId = child;
else if (child && typeof child === 'object') {
if (child.layout) span = child.layout.span;
if (typeof child.ref === 'string') childId = child.ref;
}
const blockEl = childId && elems[childId] ? renderElement(spec, childId, elems[childId], ctx) : null;
if (!blockEl) continue;
const item = h('div', {class: 'qbh-grid-item',
style: {'--qbh-span': String(Math.max(1, Math.min(12, Number(span) || 12)))}});
item.appendChild(blockEl);
grid.appendChild(item);
}
el.appendChild(grid);
};
COMPONENTS.ExecSummaryCard = function (el, p) {
const v = String(p.variant || '').toLowerCase();
const variant = ['banner', 'minimal', 'callout', 'accent'].indexOf(v) >= 0 ? v : 'banner';
el.appendChild(h('div', {class: 'qbh-summary-card qbh-summary-' + variant, 'data-qb-summary': ''}, [
h('p', {class: 'qbh-summary-text', text: String(p.summary || '')}),
p.riskNote ? h('p', {class: 'qbh-risk-note', text: '风险与边界：' + String(p.riskNote)}) : null]));
};
COMPONENTS.ThesisList = function (el, p) {
const labels = {bull: '多', bear: '空', catalyst: '催化', risk: '风险'};
const row = (kind, text) => (text == null || text === '') ? null
: h('div', {class: 'qbh-thesis-row qbh-tone-' + kind}, [
h('span', {class: 'qbh-thesis-label', text: labels[kind] || kind}),
h('span', {class: 'qbh-thesis-text', text: String(text)})]);
el.appendChild(h('div', {class: 'qbh-thesis-grid'}, (Array.isArray(p.items) ? p.items : []).map(it => {
it = it || {};
return h('div', {class: 'qbh-thesis'}, [
h('div', {class: 'qbh-thesis-head'}, [
h('span', {class: 'qbh-thesis-asset', text: String(it.asset || it.name || '')}),
it.code ? h('span', {class: 'qbh-thesis-code', text: String(it.code)}) : null]),
h('div', {class: 'qbh-thesis-rows'}, [
row('bull', it.bull), row('bear', it.bear), row('catalyst', it.catalyst), row('risk', it.risk)])]);
})));
};
COMPONENTS.KpiStrip = function (el, p) {
el.appendChild(h('div', {class: 'qbh-kpis'}, (Array.isArray(p.items) ? p.items : []).map(it => {
it = it || {};
const n = finiteOrNull(it.change);
return h('div', {class: 'qbh-kpi', 'data-qb-metric': ''}, [
h('span', {class: 'qbh-kpi-label', text: String(it.label || '')}),
h('div', {class: 'qbh-kpi-value'}, [
typeof it.value === 'number' || (it.value != null && isFinite(Number(it.value)))
? fmtNumber(it.value, it.digits) : String(it.value == null ? '—' : it.value)]),
n == null ? null : h('span', {class: 'qbh-kpi-change ' + (n > 0 ? 'qbh-up' : n < 0 ? 'qbh-down' : 'qbh-flat'),
text: isFinite(Number(it.change)) ? (n > 0 ? '+' : '') + fmtNumber(n, 2) + '%' : '—'}),
it.asOf ? h('span', {class: 'qbh-kpi-date', text: String(it.asOf)}) : null]);
})));
};
COMPONENTS.PivotCompareTable = function (el, p) {
const cols = Array.isArray(p.columns) ? p.columns : [];
const table = h('table', {class: 'qbh-table qbh-pivot-table'});
const hr = appendTag(appendTag(table, 'thead'), 'tr');
hr.appendChild(h('th', {class: 'qbh-pivot-label', text: '指标'}));
for (const c of cols) hr.appendChild(h('th', {text: String((c && c.label) || '')}));
const tbody = appendTag(table, 'tbody');
for (const rowSrc of (Array.isArray(p.rows) ? p.rows : [])) {
const row = rowSrc || {};
const tr = appendTag(tbody, 'tr');
tr.appendChild(h('th', {class: 'qbh-pivot-label', text: String(row.label || '')}));
const values = Array.isArray(row.values) ? row.values : [];
for (let v = 0; v < cols.length; v++) tr.appendChild(h('td', {text: cellText(values[v], row.digits)}));
}
el.appendChild(tableScroll(table));
};
COMPONENTS.RankedScreenerTable = function (el, p, ctx, node, spec, info) {
const cols = Array.isArray(p.columns) ? p.columns : [];
let rowsIn = Array.isArray(p.rows) ? p.rows : [];
/* v23：props.rows 缺失/为空但配置了 dataSource 时，自动回退该数据源的运行时
rows（LIVE 合并结果）或 fallbackSnapshotRef 对应 snapshot.rows，与 SSR 同口径，
避免只绑数据源未复制行数据时渲染空 <tbody>（verify_page 已拦截空表）。 */
if ((!rowsIn.length) && info && info.data && Array.isArray(info.data.rows)) rowsIn = info.data.rows;
const rankBy = String(p.rankBy || (cols[0] && cols[0].key) || 'score');
const meta = {cols, rowsIn, rankBy, limit: Number(p.limit) > 0 ? Number(p.limit) : 0,
order: p.rankOrder === 'asc' ? 'asc' : 'desc', tbody: null, table: null};
const rankColLabel = key => {
for (const c of cols) if (String(c.key) === key) return String(c.label || key);
return key;
};
const sortRows = (key, dir) => {
const sign = dir === 'asc' ? 1 : -1;
const copy = rowsIn.slice();
copy.sort((a, b) => {
const av = finiteOrNull((a || {})[key]); const bv = finiteOrNull((b || {})[key]);
if (av == null && bv == null) return 0;
if (av == null) return 1;
if (bv == null) return -1;
return sign * (av - bv);
});
return meta.limit > 0 ? copy.slice(0, meta.limit) : copy;
};
const rankRow = (row, rank, barMax) => {
row = row || {};
const rv = finiteOrNull(row[rankBy]);
const tr = h('tr', {'data-qb-rank-value': String(rv == null ? '' : rv), 'data-qb-rank-member': String(row.name || '')});
tr.appendChild(h('td', {class: 'qbh-rank-no', text: String(rank)}));
tr.appendChild(h('td', {class: 'qbh-rank-name'}, [
h('span', {class: 'qbh-rank-name-text', text: String(row.name || '—')}),
row.code ? h('span', {class: 'qbh-rank-code', text: String(row.code)}) : null]));
for (const col of cols) {
const raw = row[col.key];
const n = finiteOrNull(raw);
let td;
if (n != null) {
td = h('td', {class: col.bar ? 'qbh-col-bar' : 'qbh-num', text: fmtNumber(n, col.digits)});
if (col.bar) {
const pct = Math.max(2, Math.round(Math.abs(n) / (barMax[col.key] || 1) * 100));
td.appendChild(h('div', {class: 'qbh-bar' + (n < 0 ? ' qbh-bar-neg' : '')},
[h('span', {class: 'qbh-bar-fill', style: {width: pct + '%'}})]));
}
} else if (typeof raw === 'string' && raw.trim() !== '') {
/* v23：非空字符串文本列（如 多/空、行业、标签）原样渲染为文本单元格，不再洗成 — */
td = h('td', {class: 'qbh-text', text: raw});
} else {
td = h('td', {class: 'qbh-num', text: '—'});
}
tr.appendChild(td);
}
return tr;
};
const fillBody = (sortKey, sortOrder) => {
const rows = sortRows(sortKey || rankBy, sortOrder || meta.order);
const barMax = {};
for (const col of cols) {
let mx = 0;
for (const r of rows) { const n = Math.abs(finiteOrNull((r || {})[col.key]) || 0); if (n > mx) mx = n; }
barMax[col.key] = mx;
}
if (typeof meta.tbody.replaceChildren === 'function') meta.tbody.replaceChildren();
else meta.tbody.childNodes = [];
let rank = 0;
for (const r of rows) meta.tbody.appendChild(rankRow(r, ++rank, barMax));
meta.table.setAttribute('data-qb-rank-order', meta.order);
};
const table = h('table', {class: 'qbh-table qbh-rank-table', 'data-qb-primary-ranking': '1',
'data-qb-rank-order': meta.order, 'data-qb-rank-by': rankColLabel(rankBy)});
meta.table = table;
const hr = appendTag(appendTag(table, 'thead'), 'tr');
hr.appendChild(h('th', {class: 'qbh-rank-no', text: '排名'}));
hr.appendChild(h('th', {text: '名称'}));
for (const col of cols) {
const cell = h('th', {text: String(col.label || col.key || '')});
if (col.key && typeof cell.addEventListener === 'function') {
cell.addEventListener('click', () => {
meta.order = meta.order === 'desc' ? 'asc' : 'desc';
fillBody(col.key, meta.order);
});
}
hr.appendChild(cell);
}
meta.tbody = appendTag(table, 'tbody');
fillBody();
el.appendChild(tableScroll(table));
};
function chartTableFromOption(opt) {
const xAx = opt && (Array.isArray(opt.xAxis) ? opt.xAxis[0] : opt.xAxis);
const yAx = opt && (Array.isArray(opt.yAxis) ? opt.yAxis[0] : opt.yAxis);
const ss = (opt && Array.isArray(opt.series) ? opt.series : []).filter(s => s && Array.isArray(s.data));
let xs = (xAx && Array.isArray(xAx.data) && xAx.data.length ? xAx.data
: (yAx && Array.isArray(yAx.data) && yAx.data.length ? yAx.data : []));
if (!xs.length && ss.length && ss[0].data.length) xs = ss[0].data.map((_, i) => String(i + 1));
if (!xs.length || !ss.length) return null;
return {columns: ['类别'].concat(ss.map((s, i) => String((s && s.name) || ('系列' + (i + 1))))),
rows: xs.map((x, idx) => [String(x == null ? '' : x)].concat(ss.map(s => {
const d = s.data[idx];
const v = d && typeof d === 'object' ? d.value : d;
return (v == null || (typeof v === 'number' && !Number.isFinite(v))) ? '—' : String(v);
})))};
}
COMPONENTS.QuantChart = function (el, p, ctx, node, spec, info) {
const container = h('div', {class: 'qbh-chart', 'data-qb-chart': ''});
const opt = buildChartOption(p.preset, deref(p.encode || {}, info ? info.data : null),
{narrow: ctx && ctx.narrow});
const tbl = chartTableFromOption(opt);
container.__qbChartConfig = Object.assign({title: String(p.title || '图表'), type: String(p.preset || 'line_multi'), option: opt}, tbl ? {table: tbl} : {});
appendChildren(el, [
p.readHint ? h('p', {class: 'qbh-read-hint', text: String(p.readHint)}) : null,
container]);
};
COMPONENTS.AccordionDetail = function (el, p) {
const details = h('details', {class: 'qbh-accordion'});
if (p.open === true) details.setAttribute('open', '');
details.appendChild(h('summary', {class: 'qbh-accordion-summary', text: String(p.title || '详细说明')}));
const body = h('div', {class: 'qbh-accordion-body'});
if (p.text) body.appendChild(h('p', {class: 'qbh-accordion-text', text: String(p.text)}));
if (p.table && Array.isArray(p.table.columns) && Array.isArray(p.table.rows)) {
const table = h('table', {class: 'qbh-table'});
const hr = appendTag(appendTag(table, 'thead'), 'tr');
for (const c of p.table.columns) hr.appendChild(h('th', {text: String(c || '')}));
const tbody = appendTag(table, 'tbody');
for (const row of p.table.rows) {
const tr = appendTag(tbody, 'tr');
for (const cell of (Array.isArray(row) ? row : [])) tr.appendChild(h('td', {text: cellText(cell, 2)}));
}
body.appendChild(tableScroll(table));
}
details.appendChild(body);
el.appendChild(details);
};
const CS_VOID = {br:1,hr:1,img:1,input:1,source:1,wbr:1,col:1,area:1,meta:1,link:1};
const CS_BLOCK = {script:1,iframe:1,object:1,embed:1,style:1};
const CS_SVG_NS = 'http://www.w3.org/2000/svg';
/* CustomSlot：防御性兜底清洗（免 innerHTML 手工解析）+ CSS 作用域隔离 */
function mountCustomHtml(container, html) {
const d = getDoc();
if (!d) return;
const tokens = /<!--[\s\S]*?-->|<\/?([a-zA-Z][\w:-]*)((?:"[^"]*"|'[^']*'|[^"'>])*)>|[^<]+/g;
const stack = [container];
let m, skip = '';
while ((m = tokens.exec(html))) {
const t = m[0], top = stack[stack.length - 1];
if (skip) { if (t.toLowerCase() === '</' + skip + '>') skip = ''; continue; }
if (t.charAt(0) !== '<') { top.appendChild(d.createTextNode(t)); continue; }
if (t.charAt(1) === '!') continue;
const tag = m[1].toLowerCase();
if (t.charAt(1) === '/') {
for (let i = stack.length - 1; i > 0; i--) {
if (String(stack[i].tagName).toLowerCase() === tag) { stack.length = i; break; }
}
continue;
}
const raw = String(m[2] || '');
if (CS_BLOCK[tag]) { if (!/\/\s*>$/.test(raw)) skip = tag; continue; }
const svg = tag === 'svg' || top.__qbSvgNs === true;
const el = svg && typeof d.createElementNS === 'function'
? d.createElementNS(CS_SVG_NS, tag) : d.createElement(tag);
if (svg) el.__qbSvgNs = true;
let am;
const attrRe = /([:\w.-]+)(\s*=\s*(?:"[^"]*"|'[^']*'|[^\s]*))?/g;
const attrs = raw.replace(/\/\s*$/, '');
while ((am = attrRe.exec(attrs))) {
const name = am[1];
if (/^on/i.test(name)) continue;
let v = am[2] == null ? '' : am[2].replace(/^\s*=\s*/, '');
if (v.length > 1 && (v.charAt(0) === '"' || v.charAt(0) === "'")) v = v.slice(1, -1);
if (/^\s*(?:javascript|vbscript)\s*:/i.test(v) || /^\s*data:\s*text\/html/i.test(v)) continue;
el.setAttribute(name, v);
}
top.appendChild(el);
if (!/\/\s*$/.test(raw) && !CS_VOID[tag]) stack.push(el);
}
}
function scopeCustomCss(cssText, elementId) {
const s = String(cssText || '').replace(/\/\*[\s\S]*?\*\//g, ' ');
const prefix = '[data-qb-block="' + String(elementId) + '"] ';
let out = '', pos = 0;
while (pos < s.length) {
const open = s.indexOf('{', pos);
if (open < 0) { out += s.slice(pos); break; }
const header = s.slice(pos, open).trim();
let close = -1, depth = 0;
for (let i = open; i < s.length; i++) {
if (s.charAt(i) === '{') depth++;
else if (s.charAt(i) === '}') { depth--; if (!depth) { close = i; break; } }
}
if (close < 0) { out += s.slice(pos); break; }
const body = s.slice(open + 1, close);
if (header.charAt(0) === '@') {
out += /^@keyframes/i.test(header) ? s.slice(pos, close + 1)
: header + '{' + scopeCustomCss(body, elementId) + '}';
} else {
out += header.split(',').filter(x => x.trim()).map(x => prefix + x.trim()).join(', ')
+ '{' + body + '}';
}
pos = close + 1;
}
return out;
}
COMPONENTS.CustomSlot = function (el, p) {
appendChildren(el, [p.subtitle ? h('p', {class: 'qbh-custom-slot-sub', text: String(p.subtitle)}) : null]);
const body = h('div', {class: 'qbh-custom-slot-body'});
mountCustomHtml(body, p.html);
el.appendChild(body);
const id = String(el.getAttribute('data-qb-block') || '');
const css = scopeCustomCss(p.css, id);
const d = getDoc();
if (css && d && typeof d.querySelector === 'function'
&& !d.querySelector('style[data-qb-cs-style="' + id + '"]')) {
const sheet = d.createElement('style');
sheet.setAttribute('data-qb-cs-style', id);
sheet.textContent = css;
const head = d.head || d.documentElement;
if (head && typeof head.appendChild === 'function') head.appendChild(sheet);
}
};
function renderElement(spec, id, nodeOverride, ctxIn) {
const d = getDoc();
if (!d || !spec) return null;
const ctx = ctxIn || makeCtx(spec, null);
const node = nodeOverride || (spec.elements ? spec.elements[id] : null);
if (!node || typeof node.type !== 'string' || !COMPONENTS[node.type]) return null;
const section = d.createElement('section');
section.setAttribute('id', id);
section.setAttribute('data-qb-block', id);
section.className = 'qbh-block qbh-' + kebab(node.type);
const dsKey = node.props && node.props.dataSource;
const info = ctx.source(dsKey);
const props = deref(node.props || {}, info.data);
const ownTitle = node.type === 'ResearchHeader' || node.type === 'AccordionDetail';
const showHeadTitle = !ownTitle && Boolean(props.title);
if (showHeadTitle || dsKey) {
section.appendChild(h('div', {class: 'qbh-block-head'}, [
showHeadTitle ? h('h2', {class: 'qbh-block-title', text: String(props.title)}) : null,
dsKey ? badge(info, info.mode) : null]));
}
try {
COMPONENTS[node.type](section, props, ctx, node, spec, info);
} catch (e) {
section.appendChild(h('p', {class: 'qbh-block-error', text: '该区块暂不可展示。'}));
}
return section;
}
function findCredential(cfg) {
const creds = getHost() && getHost().__QB_CREDENTIALS__;
const roles = creds && creds.roles;
if (!roles || typeof roles !== 'object') return null;
const roleKey = cfg.credentialRole || cfg.role || '';
let role = roleKey ? roles[roleKey] : null;
const keys = Object.keys(roles);
if (!role && roleKey) {
for (const k of keys) {
const r = roles[k];
if (r && (r.id === roleKey || r.grant_id === roleKey || r.package_id === roleKey)) { role = r; break; }
}
}
if (!role && keys.length === 1) role = roles[keys[0]];
return role ? {endpoint: creds.endpoint, role} : null;
}
const withTimeout = (promise, ms, code) => {
let timer;
return Promise.race([Promise.resolve(promise), new Promise((_, reject) => {
timer = setTimeout(() => reject(new Error(code)), ms);
})]).finally(() => clearTimeout(timer));
};
/* 实时请求 20s 默认超时（dataSources[].timeoutMs 可覆盖）：AbortController 真中断底层请求，挂死收敛到快照 */
function fetchLive(cfg) {
const QB = getHost() && getHost().QB;
const cred = findCredential(cfg);
if (!QB || !cred || !cred.role) return Promise.reject(new Error('HYBRID_CREDENTIAL_UNAVAILABLE'));
const role = cred.role;
const gid = role.grant_id || (role.kind === 'grant' ? role.id : '');
const ms = Number(cfg && cfg.timeoutMs) > 0 ? Number(cfg.timeoutMs) : 20000;
const controller = typeof AbortController === 'function' ? new AbortController() : null;
const timer = controller ? setTimeout(() => controller.abort(), ms) : null;
const opts = controller ? {signal: controller.signal} : {};
let call;
if (gid && typeof QB.queryGrant === 'function') {
call = QB.queryGrant({endpoint: cred.endpoint, grant_id: gid, signature: role.signature}, opts);
} else if ((role.package_id || role.id) && typeof QB.query === 'function') {
call = QB.query({endpoint: cred.endpoint, package_id: role.package_id || role.id, signature: role.signature}, opts);
} else { if (timer) clearTimeout(timer); return Promise.reject(new Error('HYBRID_CREDENTIAL_UNAVAILABLE')); }
call = Promise.resolve(call);
call.catch(() => {});  /* 底层迟到的失败不得成为未捕获控制台错误 */
return withTimeout(call, ms, 'HYBRID_LIVE_TIMEOUT').finally(() => { if (timer) clearTimeout(timer); });
}
function normKey(s) { return String(s || '').toUpperCase().replace(/\.(SH|SZ|BJ)$/, '').replace(/^(SH|SZ|BJ)/, ''); }
function mergeLive(out, snap) {
const base = snap && typeof snap === 'object' ? Object.assign({}, snap) : {};
if (!out || typeof out !== 'object') return base;
if (Array.isArray(out.rows)) base.rows = out.rows;
if (out.series && typeof out.series === 'object') base.series = out.series;
if (out.metrics && typeof out.metrics === 'object') base.metrics = Object.assign({}, base.metrics, out.metrics);
const nested = out.results || (Object.keys(out).length === 1 && out[Object.keys(out)[0]] && out[Object.keys(out)[0]].results);
if (nested && typeof nested === 'object' && Array.isArray(base.rows)) {
const byCode = {};
for (const ak of Object.keys(nested)) byCode[normKey(ak)] = nested[ak];
base.rows = base.rows.map(r => {
const hit = byCode[normKey(r.code)] || byCode[normKey(r.name)];
if (!hit || typeof hit !== 'object') return r;
const nr = Object.assign({}, r);
for (const fk of Object.keys(hit)) {
const v = hit[fk] && typeof hit[fk] === 'object' ? hit[fk].value : hit[fk];
if (v != null && v !== '') nr[fk] = v;
}
return nr;
});
}
return base;
}
function liveAsOf(out, cfg) {
const QB = getHost() && getHost().QB;
if (!QB || typeof QB.lastDate !== 'function' || typeof QB.fmtDate !== 'function') return '';
try {
const cred = findCredential(cfg);
const role = cred && cred.role;
const key = role && (role.grant_id || role.package_id || role.id);
const d = QB.fmtDate(QB.lastDate(out, key));
return (d && /\d{4}/.test(d)) ? d : '';
} catch (e) { return ''; }
}
function warnLiveFallback(key, code) {
try { console.warn('[hybrid-v1] 数据源 ' + key + ' 实时取数未完成（' + code + '），已回退为内置快照展示'); } catch (e) {}
}
function hydrate(rootEl, spec) {
spec = spec || (rootEl && rootEl.__qbSpec) || readSpec() || {};
const sources = spec.dataSources || {};
const results = {};
const jobs = [];
for (const key of Object.keys(sources)) {
const cfg = sources[key] || {};
if (cfg.mode !== 'LIVE') continue;
jobs.push(fetchLive(cfg).then(
out => {
if (!out || typeof out !== 'object' || !Object.keys(out).length) {
results[key] = {ok: false, error: 'HYBRID_LIVE_EMPTY'};
warnLiveFallback(key, 'HYBRID_LIVE_EMPTY');
return;
}
const snap = (spec.snapshots && cfg.fallbackSnapshotRef) ? spec.snapshots[cfg.fallbackSnapshotRef] : null;
results[key] = {ok: true, out: mergeLive(out, snap), asOf: liveAsOf(out, cfg) || cfg.asOf || (snap && snap.asOf) || ''};
},
err => {
const message = String((err && err.message) || err);
results[key] = {ok: false, error: message};
warnLiveFallback(key, /^HYBRID_[A-Z_]+$/.test(message) ? message : 'HYBRID_LIVE_FAILED');
}));
}
return Promise.all(jobs).then(() => { applyLive(rootEl, spec, results); return {results}; });
}
function applyLive(rootEl, spec, results) {
if (!rootEl) return;
const state = rootEl.__qbHybridState || (rootEl.__qbHybridState = {live: {}});
const changed = [];
for (const key of Object.keys(results)) {
if (results[key] && results[key].ok) {
state.live[key] = {out: results[key].out, asOf: results[key].asOf};
changed.push(key);
}
}
if (!changed.length) return;
const ctx = makeCtx(spec, state);
const blocks = collectAttrs(rootEl, 'data-qb-block');
for (const id of Object.keys(spec.elements || {})) {
const node = spec.elements[id];
const ds = node && node.props && node.props.dataSource;
if (!ds || changed.indexOf(ds) === -1) continue;
const old = blocks.find(el => el.getAttribute('data-qb-block') === id);
if (!old || !old.parentNode) continue;
const fresh = renderElement(spec, id, node, ctx);
if (fresh) old.replaceWith(fresh);
}
initCharts(rootEl);
}
function initCharts(rootEl) {
const hst = getHost();
if (!hst || !hst.QBCharts || typeof hst.QBCharts.prepare !== 'function'
|| typeof hst.QBCharts.render !== 'function') return;
const chartEls = collectAttrs(rootEl, 'data-qb-chart');
if (!chartEls.length) return;
try { hst.QBCharts.prepare(chartEls); } catch (e) {  }
for (const el of chartEls) {
if (!el.__qbChartConfig) continue;
try {
const maybe = hst.QBCharts.render(el, el.__qbChartConfig);
if (maybe && typeof maybe.catch === 'function') maybe.catch(() => {});
} catch (e) {  }
attachResizeObserver(el);
}
}
const attachResizeObserver = el => {
if (typeof ResizeObserver === 'undefined') return;
try {
new ResizeObserver(() => {
const lib = getHost() && getHost().echarts;
const inst = lib && typeof lib.getInstanceByDom === 'function' ? lib.getInstanceByDom(el) : null;
if (inst && typeof inst.resize === 'function' && el.isConnected !== false) inst.resize();
}).observe(el);
} catch (e) {  }
};
function readSpec() {
const d = getDoc();
if (!d || typeof d.querySelector !== 'function') return null;
try {
const node = d.querySelector('#qb-hybrid-spec');
return node && typeof node.textContent === 'string' ? JSON.parse(node.textContent) : null;
} catch (e) { return null; }
}
function mount(rootEl, spec) {
const d = getDoc();
if (!rootEl && d && typeof d.querySelector === 'function') {
try { rootEl = d.querySelector('[data-qb-hybrid-root]'); } catch (e) { rootEl = null; }
}
if (!rootEl || !d) return null;
spec = spec || readSpec();
if (!spec || typeof spec !== 'object') return rootEl;
rootEl.__qbSpec = spec;
rootEl.setAttribute('data-qb-page-design', 'hybrid-v1');
rootEl.setAttribute('data-qb-layout-variant', String((spec.theme && spec.theme.layoutVariant) || 'comparison-dense'));
if (!collectAttrs(rootEl, 'data-qb-block').length) {
rootEl.__qbHybridState = {live: {}};
const rootBlock = renderElement(spec, spec.root, null, makeCtx(spec, rootEl.__qbHybridState));
if (rootBlock) rootEl.appendChild(rootBlock);
}
initCharts(rootEl);
try {
rootEl.__qbHydration = hydrate(rootEl, spec);
rootEl.__qbHydration.catch(() => {});
} catch (e) {  }
return rootEl;
}
const QBHybrid = {version: 1, mount, hydrate, renderElement, resolvePath, buildChartOption};
if (typeof window !== 'undefined') window.QBHybrid = QBHybrid;
if (typeof module !== 'undefined' && module.exports) module.exports = QBHybrid;
})();
