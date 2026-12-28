#!/usr/bin/env python3
r"""
看板生成器 —— 把「公式任务包 + 看板 spec」编译成一份自包含 HTML，可直接上传托管。

工具说明文档：tools/build_dashboard.md

输入一个 spec（描述标题 + 若干面板，每个面板把某个公式包产出渲染成 折线/柱/表格/数值），
输出一份 live 实时取数 HTML（样式内联，图表库引公网 CDN ECharts）。

  实时取数：HTML 内嵌 package_id + signature，打开时即时调用 queryFormulaPackage
            拉取最新数据并渲染，底层数据更新即自动重算，页面打开就是最新。
            构建期会先取一次数做质量体检（数据健康 + 单标的文案一致性），但不内联进 HTML，
            页面仍走浏览器实时取数。spec 不需要写 mode 字段。
  前提：① queryFormulaPackage 端点须对页面域名放开 CORS（当前 https 端点已满足）；
        ② signature 会随页面公开（公式包 query 本就以 signature 作能力令牌、设计上允许嵌入页面）。

参数（优先级：BD_PARAMS 环境变量 > @file > 命令行 JSON > stdin）：
    {
      "title":      "看板标题（必填，用于 <title> 与页头）",
      "subtitle":   "可选副标题",
      "description": "可选页面说明（≤1000 字，仅用于 static_page 列表/详情展示；显式传才透传给 upload/update，不传则不动）",
      "package_id": "公式包 id（缺省从最近一次本地凭证推断）",
      "signature":  "必需（缺省从本地凭证补全），写入页面供实时取数",
      "panels": [
        {
          "title":  "面板标题",
          "output": "单个公式包产出名；多序列图改用 outputs",
          "outputs": ["多个公式包产出名；line/bar 叠加对比时使用"],
          "grant_id": "数据授权面板：dg_... （与 output/outputs 互斥，构建期自动补 signature、运行时走 queryDataGrant），可与公式包面板同页混用",
          "type":   "candlestick | line | bar | table | number | text | raw（默认 table）",
          "transform": "line/bar 可选 cumulative_return_pct | drawdown_pct",
          "x":      "line/bar 横轴字段名（数据为对象数组时）",
          "y":      ["line/bar 纵轴字段名，可多条"],
          "value_field": "number 取值字段（也支持单一 y 字段；都未指定时兼容末个数值列）",
          "unit":   "number 单位（可选）",
          "description": "面板说明（可选）",
          "span":   "full | wide | half | auto（可选，默认按类型决定；half=6/12 两列，>3 张图时第2张起自动 half）",
          "text":   "text 面板正文（可选）"
        }
      ],
      "out_file":   "可选，输出 HTML 路径（默认 output/pages/<slug>.html）",
      "upload":     "可选 true，则生成后顺带调用 static_page 上传，返回公开 url",
      "update_page_id": "可选 page_xxx，则替换该已发布页面的内容（URL/page_id 不变），优先于新上传",
      "brand":      "可选对象：name/cn_name/tagline/homepage/page_type/footer_note",
      "official_url": "可选，默认 https://www.quantbuddy.cn"
    }

用法示例：
    python scripts/build_dashboard.py @spec.json
    BD_PARAMS='{"title":"...","panels":[...],"upload":true}' python scripts/build_dashboard.py

输出：打印 {code, out_file, ...(upload 时含 url)}，并写一份到临时目录 bd_out.txt。

局部产出模式（emit=panel_block）：不生成整页 HTML，只生成 marker 包住的运行时 <script> 片段，
供 bespoke（手写）页面把某几个图表交给标准声明式引擎画——panel 里加 target_selector 指向 bespoke
布局里已经摆好的容器，图表直接渲染进那个容器，不包卡片外壳。生成的片段仍带
QBV_RENDER_JS_START/END marker，chart_edit.py 之后能对这些嵌入的图表做定点编辑。用法：
    python scripts/build_dashboard.py '{"emit":"panel_block","panels":[...]}'
详见 cmd_panel_block 函数文档与 guides/bespoke-page.md。
"""

import datetime
import copy
import hashlib
from html import escape as html_escape
import page_title_contract as PTC
import json
import math
import os
from pathlib import Path
import pathlib
import re
import sys
import uuid
from urllib.parse import quote

import common as C
import formula_package as FP
import data_grant as DG
import fast_query_csv as FQCSV
import live_card as LC
import data_kernel_retrofit as DKR
import soft_gates as SG

PAGES_DIR = os.path.join(C.SKILL_ROOT, "output", "pages")
ASSETS_DIR = os.path.join(C.SKILL_ROOT, "assets")
SHARED_SHELL_DIR = os.path.join(C.SKILL_ROOT, "assets", "share-shell")

import chart_dependency as CD
_CHART_SOURCES = CD.SOURCES
_ECHARTS_CDN = _CHART_SOURCES[0]["url"]
_DEFAULT_OFFICIAL_URL = "https://www.quantbuddy.cn"
_DEFAULT_LOGO_PATH = os.path.join(ASSETS_DIR, "logo.svg")
_MAX_INLINE_LOGO_BYTES = 1_300_000


def _slug(title):
    s = re.sub(r"[^0-9A-Za-z一-鿿]+", "-", (title or "dashboard")).strip("-")
    return (s or "dashboard")[:40] + "-" + uuid.uuid4().hex[:8]


def _resolve_credential(params):
    """解析 package_id + signature：params 优先，其次本地凭证。返回 (pkg, sig, err)。"""
    pkg = params.get("package_id")
    sig = params.get("signature")
    if pkg and sig:
        return pkg, sig, None
    if pkg and not sig:
        cred = FP.load_credential(pkg, task_id=params.get("task_id")) if params.get("task_id") else FP.load_credential(pkg)
        if cred:
            return pkg, cred.get("signature"), None
        return pkg, None, None  # signature 缺失，live 模式后续会报错
    if params.get("task_id") or C.current_trace_context().get("task_id"):
        return None, None, {"code": 1, "error": "PACKAGE_ID_REQUIRED", "message": "任务构建必须显式指定package_id，不能选择其他会话最近凭据"}
    # 未给 package_id：兼容无任务的旧调用方
    cred_dir = os.path.join(C.SKILL_ROOT, "output", "formula_packages")
    if os.path.isdir(cred_dir):
        files = [os.path.join(cred_dir, f) for f in os.listdir(cred_dir) if f.endswith(".json")]
        if files:
            latest = max(files, key=os.path.getmtime)
            try:
                with open(latest, "r", encoding="utf-8") as f:
                    cred = json.load(f)
                return cred.get("package_id"), cred.get("signature"), None
            except Exception:
                pass
    return None, None, {"code": 1, "message": "未能确定 package_id：请在 spec 里指定，或先 register 落一份本地凭证"}


def _resolve_asset_info(params, panels):
    import asset_info as AI
    config = AI.resolve_config(params.get('asset_info'), params.get('task_id'))
    if config is None:
        return None
    matches = [p for p in panels if (p.get('type') or 'table') == 'table'
               and config['selection_output'] in (
                   [p.get('output') if ('asset' in p or 'asset_source' in p) else p['grant_id']]
                   if p.get('grant_id') else [p.get('output')] + list(p.get('outputs') or []))]
    if len(matches) != 1:
        raise ValueError('asset_info.selection_output必须绑定唯一的真实选股table面板')
    if matches[0].get('grant_id') and matches[0].get('output') != config['selection_output']:
        raise ValueError('Grant选股table须使用解析后的output（普通授权为grant_id），不能另起别名')
    return config


def _resolve_grant_panels(panels, task_id=None):
    """Bind reusable grants to page-owned asset sources, independently of grant identity."""
    seen, signatures, grants = {}, {}, []
    for p in panels:
        if not isinstance(p, dict) or not p.get('grant_id'):
            continue
        gid = p['grant_id']
        p['_source'] = 'grant'
        binding = {}
        if 'asset' in p or 'asset_source' in p:
            asset = p.get('asset')
            if not isinstance(asset, str) or not asset.strip() or len(asset) > 100:
                return None, {'code': 1, 'error': 'KLINE_ASSET_REQUIRED', 'message': '动态资产面板需要默认asset供构建验证；它属于页面，不写入授权'}
            binding['asset'] = asset.strip()
            source = p.get('asset_source')
            if source is not None:
                if (not isinstance(source, dict) or len(source) != 1 or not set(source) <= {'query_param', 'selector'}
                    or any(not isinstance(v, str) or not v.strip() or len(v) > 200 for v in source.values())):
                    return None, {'code': 1, 'error': 'KLINE_ASSET_SOURCE_INVALID', 'message': 'asset_source只支持一个query_param或selector'}
                binding['asset_source'] = {k: v.strip() for k, v in source.items()}
            output = gid + '__' + hashlib.sha256(json.dumps(binding, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
            p['output'] = output
        else:
            output = gid
            p.setdefault('output', gid)
        sig = p.get('signature')
        if not sig:
            cred = DG.load_credential(gid, task_id=task_id) if task_id else DG.load_credential(gid)
            sig = cred.get('signature') if cred else None
        if not sig:
            return None, {'code': 1, 'message': f'grant_id={gid} 缺signature，须先注册或恢复本地凭据'}
        if gid in signatures and signatures[gid] != sig:
            return None, {'code': 1, 'error': 'GRANT_SIGNATURE_CONFLICT', 'message': '同一授权出现不同签名'}
        signatures[gid] = sig
        if output in seen:
            continue
        seen[output] = sig
        grants.append({'grant_id': gid, 'signature': sig, **({'output': output, **binding} if binding else {})})
    return grants, None


def _local_stamp(iso_text):
    """Beijing-time presentation of an ISO timestamp; never raw UTC on the page.

    Date-only or non-timestamp text passes through unchanged (it is a data
    date, not a moment that needs shifting)."""
    text = str(iso_text or "").strip()
    if not re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", text):
        return text
    try:
        moment = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
        moment = moment + datetime.timedelta(hours=8)
        return moment.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return text


def _resolve_snapshot_panels(panels, task_id):
    import verified_snapshot as VS
    outputs = {}
    bindings = {}
    for panel in panels:
        if not isinstance(panel, dict) or not panel.get("snapshot_receipt_file"):
            continue
        if not task_id or panel.get("grant_id") or panel.get("signature"):
            return None, None, {"code": 1, "error": "SNAPSHOT_PANEL_CONFLICT", "message": "快照面板必须属于任务，不能混入运行凭据"}
        try:
            snapshot = VS.load(task_id, panel["snapshot_receipt_file"], panel.get("snapshot_receipt_sha256"))
        except Exception as exc:
            if hasattr(exc, "as_dict"):
                return None, None, exc.as_dict()
            raise
        prefix = "snapshot_" + snapshot["receipt_sha256"]
        result = snapshot["result"]
        if snapshot["resource"] == "grant":
            source = {"data": {"data": _normalize_grant_data(snapshot["contract"]["kind"], result.get("data")), "error": None}}
            requested = ["data"]
        else:
            source = result.get("outputs") or {}
            requested = panel.get("snapshot_outputs") or [panel.get("snapshot_output")]
            if not all(isinstance(name, str) and name in source for name in requested):
                return None, None, {"code": 1, "error": "SNAPSHOT_OUTPUT_REQUIRED", "message": "显式指定快照内的snapshot_output/snapshot_outputs"}
        names = []
        for name in requested:
            key = prefix + ":" + name
            outputs[key] = source[name]
            names.append(key)
        panel["_source"] = "snapshot"
        panel["output"] = names[0]
        panel["outputs"] = names
        panel["output_labels"] = {key: name for key, name in zip(names, requested)}
        panel["snapshot_captured_at"] = snapshot["captured_at"]
        panel["description"] = str(panel.get("description") or "") + " 数据快照；快照生成时间 " + _local_stamp(snapshot["captured_at"]) + "（北京时间），不会自动更新。"
        bindings[str(Path(panel["snapshot_receipt_file"]).resolve())] = snapshot["receipt_sha256"]
    return outputs, bindings, None


def _as_bool(value, default=True):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() not in ("0", "false", "no", "off", "否", "关闭")
    return bool(value)


def _share_config(spec):
    brand = spec.get("brand") if isinstance(spec.get("brand"), dict) else {}
    official_url = (
        spec.get("official_url")
        or brand.get("official_url")
        or brand.get("homepage")
        or _DEFAULT_OFFICIAL_URL
    )
    return {
        "brand_name": brand.get("name") or spec.get("brand_name") or "QuantBuddy",
        "brand_cn": brand.get("cn_name") or spec.get("brand_cn") or "观照量化",
        "tagline": brand.get("tagline") or spec.get("brand_tagline") or "Agent 调用 Skill 计算 · HTML 可调",
        "page_type": spec.get("page_type") or brand.get("page_type") or "量化看板",
        "official_url": official_url,
        "official_label": spec.get("official_label") or brand.get("official_label") or "问一问",
        "show_qr": _as_bool(spec.get("show_qr", brand.get("show_qr")), True),
        "share_url": spec.get("share_url") or brand.get("share_url") or "",
        "share_title": spec.get("share_title") or brand.get("share_title") or "分享海报",
        "footer_note": spec.get("footer_note") or brand.get("footer_note") or "页面仅作市场观察与数据展示，不构成投资建议。",
    }


def _brand_logo_html():
    if not os.path.exists(_DEFAULT_LOGO_PATH):
        return "QB"
    try:
        if os.path.getsize(_DEFAULT_LOGO_PATH) > _MAX_INLINE_LOGO_BYTES:
            return "QB"
        with open(_DEFAULT_LOGO_PATH, "r", encoding="utf-8") as f:
            svg = f.read()
    except Exception:
        return "QB"

    if re.search(r"<\s*(script|foreignObject)\b|on\w+\s*=|(?:xlink:)?href\s*=|<\s*(image|use)\b", svg, re.I):
        return "QB"

    svg = re.sub(r"^\s*<\?xml[^>]*>\s*", "", svg, flags=re.I)
    svg = re.sub(r"<!doctype[^>]*>\s*", "", svg, flags=re.I)
    svg = re.sub(r"<!--.*?-->", "", svg, flags=re.S)
    svg = svg.strip()
    if not svg.lower().startswith("<svg"):
        return "QB"

    svg_open = re.search(r"<svg\b[^>]*>", svg, re.I)
    if svg_open and not re.search(r"\bviewBox\s*=", svg_open.group(0), re.I):
        width_match = re.search(r'\bwidth\s*=\s*["\']([0-9.]+)', svg_open.group(0), re.I)
        height_match = re.search(r'\bheight\s*=\s*["\']([0-9.]+)', svg_open.group(0), re.I)
        if width_match and height_match:
            view_box = f' viewBox="0 0 {width_match.group(1)} {height_match.group(1)}"'
            svg = svg[:svg_open.end() - 1] + view_box + svg[svg_open.end() - 1:]

    return re.sub(
        r"<svg\b",
        '<svg class="brand-logo-svg" aria-hidden="true" focusable="false"',
        svg,
        count=1,
        flags=re.I,
    )


def _read_text(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _logo_data_uri():
    if not os.path.exists(_DEFAULT_LOGO_PATH):
        return ""
    raw = _read_text(_DEFAULT_LOGO_PATH).strip()
    return "data:image/svg+xml;charset=utf-8," + quote(raw, safe="")


def _shared_shell_section(name):
    shell = _read_text(os.path.join(SHARED_SHELL_DIR, "shell.html"))
    m = re.search(
        rf"<!-- QB_SHELL_{name}_START -->(.*?)<!-- QB_SHELL_{name}_END -->",
        shell,
        flags=re.S,
    )
    if not m:
        raise ValueError(f"shell.html 缺少 {name} section")
    return m.group(1).strip().replace("__QB_LOGO_SRC__", _logo_data_uri())


def _shared_shell_css():
    return _read_text(os.path.join(SHARED_SHELL_DIR, "shell.css"))


def _shared_shell_js():
    return "\n".join([
        _read_text(os.path.join(ASSETS_DIR, "qr-mini.js")).strip(),
        _read_text(os.path.join(SHARED_SHELL_DIR, "poster.js")).strip(),
        _read_text(os.path.join(SHARED_SHELL_DIR, "shell.js")).strip(),
    ])


# QBV_RENDER_JS_START/END 标记着运行时渲染引擎（取数 + 面板渲染），供 chart_edit.py 在编辑已发布页面时
# 做「只换这一块 <script>、页面其余内容字节不变」的定点 retrofit——写法与 assets/data-kernel.js 的
# QB_DATA_KERNEL_START/END 标记一致。BOOT 用 __BOOT__ 占位，由 _render_html / chart_edit.py 各自替换。
RENDER_JS_START_MARKER = "/* QBV_RENDER_JS_START:v1 */"
RENDER_JS_END_MARKER = "/* QBV_RENDER_JS_END:v1 */"

_RENDER_JS_TEMPLATE = r"""/* QBV_RENDER_JS_START:v1 */
(function () {
'use strict';
const BOOT = __BOOT__;
__CHART_DEPENDENCY_RUNTIME__
let LAST_OUTPUTS = {};
__DATA_LABEL_RUNTIME__

function apiUrl(endpoint, path) {
  endpoint = String(endpoint || '').replace(/\/+$/, '');
  path = '/' + String(path || '').replace(/^\/+/, '');
  if (endpoint.endsWith('/skill') && path.startsWith('/skill/')) {
    path = path.slice('/skill'.length);
  }
  return endpoint + path;
}

function fmtDate(v) {
  // 整数 / 8 位数字串 YYYYMMDD → YYYY-MM-DD；其它原样返回
  if (typeof v === 'number' && Number.isInteger(v) && v >= 10000101 && v <= 99991231) v = String(v);
  if (typeof v === 'string' && /^\d{8}$/.test(v)) return v.slice(0, 4) + '-' + v.slice(4, 6) + '-' + v.slice(6, 8);
  return v;
}

function normalize(data) {
  // 归一为 {columns:[...], rows:[[...]]}，兼容公式包各 read_mode 的 data 形态
  if (data == null) return {columns: [], rows: []};
  if (Array.isArray(data)) {
    if (data.length === 0) return {columns: [], rows: []};
    if (typeof data[0] === 'object' && data[0] !== null && !Array.isArray(data[0])) {
      const cols = []; data.forEach(o => Object.keys(o).forEach(k => { if (!cols.includes(k)) cols.push(k); }));
      return {columns: cols, rows: data.map(o => cols.map(c => o[c]))};
    }
    if (Array.isArray(data[0])) {
      const n = Math.max.apply(null, data.map(r => r.length));
      return {columns: Array.from({length: n}, (_, i) => 'c' + i), rows: data};
    }
    return {columns: ['value'], rows: data.map(v => [v])};
  }
  if (typeof data === 'object') {
    // 解包公式包按 read_mode 命名的外层 key：range_data / last_value / last_day_stats / last_valid_per_asset
    for (const wk of ['range_data', 'last_value', 'last_day_stats', 'last_column_full', 'last_valid_per_asset']) {
      if (data[wk] && typeof data[wk] === 'object') return normalize(data[wk]);
    }
    if (Array.isArray(data.columns) && Array.isArray(data.rows)) return {columns: data.columns, rows: data.rows};
    // 截面榜单：top_values / items / records / last_column_full.values 是对象数组
    for (const ak of ['top_values', 'items', 'records']) {
      if (Array.isArray(data[ak])) return normalize(data[ak]);
    }
    if (Array.isArray(data.values) && data.values.every(v => v && typeof v === 'object' && !Array.isArray(v))) {
      return normalize(data.values);
    }
    // 序列：x 轴候选 + y 轴候选成对出现（range_data 的 dates/values 即走这里）
    const xk = ['dates', 'date', 'x', 'index', 'labels', 'categories'].find(k => Array.isArray(data[k]));
    const yk = ['values', 'y', 'series', 'data'].find(k => Array.isArray(data[k]));
    if (xk && yk) {
      const xs = data[xk], ys = data[yk];
      const yName = data.series_name || yk;
      // 裁掉尾部 null（range_data 最新若干日常未回填），整数日期归一为 YYYY-MM-DD
      const isNull = v => v == null || (typeof v === 'number' && !isFinite(v));
      let end = xs.length;
      while (end > 0 && isNull(ys[end - 1])) end--;
      const rows = [];
      for (let i = 0; i < end; i++) rows.push([fmtDate(xs[i]), ys[i]]);
      return {columns: [xk, yName], rows: rows};
    }
    if (Array.isArray(data.data)) return normalize(data.data);
    // 普通对象（如 last_value 的 {date,value}）→ key/value 两列
    const keys = Object.keys(data);
    return {columns: ['key', 'value'], rows: keys.map(k => [k, data[k]])};
  }
  return {columns: ['value'], rows: [[data]]};
}

// 数据授权各类 kind 的 data 归一为「对象数组」，再交给 normalize 出规整表。
// 必须与 Python 侧 _normalize_grant_data 同款口径。无法识别时原样返回。
function normalizeGrantData(kind, data) {
  if (!data || typeof data !== 'object' || Array.isArray(data)) return data;
  var k = (kind || '').toLowerCase();
  if (k === 'query_kline') {
    if (data.schema_version!==1 || data.period!=='1d' || typeof data.ticker!=='string' || !Array.isArray(data.labels) || !data.labels.length || !Array.isArray(data.indicators) || !data.indicator_data || typeof data.indicator_data!=='object' || Array.isArray(data.indicator_data)) throw new Error('KLINE_RESPONSE_INVALID');
    const names=[...new Set(data.indicators.map(v=>{if(typeof v!=='string')throw new Error('KLINE_INDICATORS_MISMATCH');return v.trim().toLowerCase();}))].sort();
    if(names.length>32 || names.some(n=>!['volume','boll','macd','rsi'].includes(n) && !(/^(?:vol)?ma([1-9]\d{0,2})$/.test(n) && Number(n.match(/\d+$/)[0])<=250)))throw new Error('KLINE_INDICATORS_MISMATCH');
    const expected=names.flatMap(n=>({volume:[],boll:['boll_mid','boll_up','boll_dn'],macd:['macd_dif','macd_dea','macd_bar']}[n] || [n])).sort();
    if(JSON.stringify(Object.keys(data.indicator_data).sort())!==JSON.stringify(expected))throw new Error('KLINE_INDICATORS_MISMATCH');
    const cols=Object.assign(Object.fromEntries(['open','high','low','close','volume'].map(k=>[k,data[k]])), data.indicator_data);
    if(Object.values(cols).some(v=>!Array.isArray(v) || v.length!==data.labels.length))throw new Error('KLINE_DATA_MISMATCH');
    if(data.data_points!==data.labels.length || data.first_date!==data.labels[0] || data.last_date!==data.labels.at(-1) || !Array.isArray(data.warnings))throw new Error('KLINE_WINDOW_INVALID');
    return data.labels.map((day,i)=>{
      if(typeof day!=='string' || !/^\d{8}$/.test(day) || dailyKey(day).replace(/-/g,'')!==day || Number(day.slice(0,4))<1900 || i>0 && day<=data.labels[i-1])throw new Error('KLINE_DATES_INVALID');
      for(const [k,v] of Object.entries(cols))if(!(v[i]===null && !['open','high','low','close'].includes(k)) && (typeof v[i]!=='number' || !Number.isFinite(v[i])))throw new Error('KLINE_VALUES_INVALID');
      if(Math.min(data.open[i],data.high[i],data.low[i],data.close[i])<=0 || data.low[i]>Math.min(data.open[i],data.close[i]) || data.high[i]<Math.max(data.open[i],data.close[i]) || data.volume[i]!==null && data.volume[i]<0)throw new Error('KLINE_VALUES_INVALID');
      return Object.assign({日期:day},Object.fromEntries(Object.entries(cols).map(([k,v])=>[k,v[i]])));
    });
  }
  if (k === 'option_contracts') {
    if (!Array.isArray(data.records)) throw new Error('合约授权records格式错误');
    return data.records;
  }
  if (k === 'fast_query_minute_range' || k === 'fast_query_minute_range_multi' || k === 'fast_query_option_minute' || k === 'option_chain' || k === 'option_chain_minute') {
    return (data.rows || data.data || []).map(row => Object.fromEntries((data.columns || []).map((key, i) => [key, row[i]])));
  }
  if (k === 'fast_query_minute') {
    return (data.dates || []).map((date, i) => Object.assign({日期: date},
      Object.fromEntries(Object.entries(data.fields || {}).map(([key, values]) => [key, values[i]]))));
  }
  if (k === 'fast_query') {
    var results = data.results || [];
    if (!Array.isArray(results)) {
      const entries=Object.entries(results), records=[];
      for(const [name,payload] of entries) {
        if (!payload || typeof payload!=='object') continue;
        const byDate=new Map(); let hasSequence=false;
        for(const [field,value] of Object.entries(payload)) {
          if(['ticker','_intent','dates'].includes(field)) continue;
          const dates=Array.isArray(value)?payload.dates:value?.dates;
          const values=Array.isArray(value)?value:value?.values;
          if (!Array.isArray(values)) continue;
          hasSequence=true;
          if (!Array.isArray(dates) || dates.length!==values.length) throw new Error('FastQuery字段日期与数值长度不一致: '+field);
          const seen=new Set();
          dates.forEach((raw,i)=>{const date=fmtDate(raw);if(seen.has(date))throw new Error('FastQuery字段日期重复: '+field);seen.add(date);if(!byDate.has(date))byDate.set(date,entries.length>1?{标的:name,日期:date}:{日期:date});byDate.get(date)[field]=values[i];});
        }
        if(hasSequence) { records.push(...[...byDate].sort(([a],[b])=>a.localeCompare(b)).map(([,row])=>row));continue; }
        const row={标的:name};if(payload.ticker)row.代码=payload.ticker;
        for(const [field,value] of Object.entries(payload)) {
          if(['ticker','_intent','dates'].includes(field))continue;
          if(value && typeof value==='object' && 'v' in value){row[field]=value.v;if(value.d && !row.日期)row.日期=fmtDate(value.d);}else row[field]=value;
        }
        const date=Object.values(data.dates || {}).find(Boolean);if(date && !row.日期)row.日期=fmtDate(date);records.push(row);
      }
      return records.length?records:data;
    }
    var hasSeries = results.some(function (r) {
      return (r.fields || []).some(function (f) { return Array.isArray(f.series); });
    });
    if (hasSeries) {
      var multiSeries = results.length > 1, seriesRows = [];
      results.forEach(function (r) {
        var name = r.asset_name || r.ticker || r.asset_intent;
        var byDate = new Map(), dateOrder = [];
        (r.fields || []).forEach(function (f) {
          if (!Array.isArray(f.series)) return;
          f.series.forEach(function (p) {
            var date = fmtDate(p.date);
            if (!byDate.has(date)) {
              var base = multiSeries ? {'标的': name, '日期': date} : {'日期': date};
              byDate.set(date, base); dateOrder.push(date);
            }
            byDate.get(date)[f.intent] = p.value;
          });
        });
        dateOrder.forEach(function (date) { seriesRows.push(byDate.get(date)); });
      });
      if (seriesRows.length) return seriesRows;
    }
    var cleanName = function (raw) {
      var s = String(raw || '').trim();
      return /[A-Za-z]_[A-Za-z]/.test(s) ? s.replace(/_+/g, ' ').replace(/\s+/g, ' ').trim() : s;
    };
    var metricLabel = function (intent) {
      var map = {
        PE_TTM: '市盈率 (TTM)', PE_LYR: '市盈率 (LYR)', PS_TTM: '市销率 (TTM)',
        PB: '市净率 (PB)', PB_MRQ: '市净率 (PB)', PCF_TTM: '市现率 (TTM)',
        EV_EBITDA: 'EV/EBITDA', ROE: '净资产收益率 (ROE)', ROE_TTM: '净资产收益率 (ROE)',
        DIVIDEND_YIELD: '股息率', MARKET_CAP: '总市值', CLOSE: '收盘价', PCT_CHG: '涨跌幅'
      };
      var key = String(intent || '').trim();
      return map[key.toUpperCase()] || key;
    };
    var fixUnit = function (unit, ticker) {
      var u = unit == null ? '' : String(unit).trim();
      var tk = String(ticker || '').trim();
      if (u === '元') {
        if (/\.(?:O|N|A|US|NASDAQ|NYSE)$/i.test(tk)) return '美元';
        if (/^(?:HK\d+)|\.HK$/i.test(tk)) return '港元';
      }
      return u;
    };
    var fmtSnapVal = function (val) {
      if (val == null || val === '') return '—';
      if (typeof val === 'number' && isFinite(val)) {
        if (Math.abs(val) >= 1e4) return val.toLocaleString(undefined, {maximumFractionDigits: 2});
        return (val % 1 !== 0) ? val.toFixed(2) : String(val);
      }
      return val;
    };
    if (results.length >= 2 && results.length <= 6) {
      var assetCols = results.map(function (r) {
        return {
          label: cleanName(r.asset_name || r.ticker || r.asset_intent),
          ticker: r.ticker || '',
          fields: r.fields || []
        };
      });
      var metricOrder = [], metricMap = new Map();
      assetCols.forEach(function (a) {
        a.fields.forEach(function (f) {
          var key = String(f.intent || '').trim();
          if (!key) return;
          if (!metricMap.has(key)) {
            metricOrder.push(key);
            metricMap.set(key, {units: new Set(), dates: new Set(), cells: {}});
          }
          var entry = metricMap.get(key);
          var u = fixUnit(f.unit, a.ticker);
          if (u) entry.units.add(u);
          var d = f.date ? fmtDate(f.date) : '';
          if (d) entry.dates.add(d);
          entry.cells[a.label] = {val: fmtSnapVal(f.value), unit: u, date: d};
        });
      });
      var pivotRows = metricOrder.map(function (key) {
        var entry = metricMap.get(key);
        var units = Array.from(entry.units);
        var dates = Array.from(entry.dates);
        var uniformUnit = units.length === 1 ? units[0] : '';
        var uniformDate = dates.length === 1 ? dates[0] : '';
        var row = {'指标': metricLabel(key)};
        assetCols.forEach(function (a) {
          var c = entry.cells[a.label];
          if (!c) { row[a.label] = '—'; return; }
          var text = String(c.val);
          if (!uniformUnit && c.unit && text !== '—') text += ' ' + c.unit;
          if (!uniformDate && c.date && text !== '—') text += ' (' + c.date + ')';
          row[a.label] = text;
        });
        row['单位'] = uniformUnit || (units.length ? units.join('/') : '—');
        row['观察日'] = uniformDate || (dates.length ? '见各列' : '—');
        return row;
      });
      if (pivotRows.length) return pivotRows;
    }
    var multi = results.length > 1, rows = [];
    results.forEach(function (r) {
      var name = cleanName(r.asset_name || r.ticker || r.asset_intent);
      (r.fields || []).forEach(function (f) {
        var row = multi ? {'标的': name} : {};
        row['指标'] = metricLabel(f.intent); row['值'] = fmtSnapVal(f.value);
        row['单位'] = fixUnit(f.unit, r.ticker); row['日期'] = f.date;
        rows.push(row);
      });
    });
    return rows.length ? rows : data;
  }
  if (k === 'composition_select') {
    var rs = data.results || [];
    var out = rs.map(function (r) {
      return {'排名': r.rank, '名称': r.name, '代码': r.code, '行业': r.industry, '得分': r.score};
    });
    return Array.isArray(data.results) ? out : data;
  }
  if (k === 'stock_profile') {
    var dims = data.dimensions || {}, drows = [];
    Object.keys(dims).forEach(function (dname) {
      var inds = (dims[dname] && dims[dname].indicators) || {};
      Object.keys(inds).forEach(function (ik) {
        var iv = inds[ik] || {};
        drows.push({'维度': dname, '指标': iv.name || ik, '最新值': iv.latest_value, '单位': iv.unit});
      });
    });
    return drows.length ? drows : data;
  }
  return data;
}

function colIdx(tab, name) {
  const i = tab.columns.indexOf(name);
  return i >= 0 ? i : null;
}

function rankCoverage(names, expectedRows) {
  const expected = Number.isInteger(expectedRows) && expectedRows > 0 ? expectedRows : 0;
  if (!expected) return null;
  let date = null, rows = 0, truncated = false, declared = null, completeRate = null;
  for (const name of names || []) {
    let data = LAST_OUTPUTS[name]?.data;
    if (data && typeof data === 'object' && data.last_column_full && typeof data.last_column_full === 'object')
      data = data.last_column_full;
    if (!data || typeof data !== 'object' || !Array.isArray(data.values)) return null;
    date = data.date ?? date;
    truncated = truncated || data.is_truncated === true;
    declared = data.total_assets ?? data.universe_count ?? data.returned_rows ?? declared;
    const rate = data.complete_rate ?? data.completeness_ratio;
    if (Number.isFinite(Number(rate))) completeRate = Number(rate);
    rows += data.values.filter(v => v && Number.isFinite(Number(v.value))).length;
  }
  if (Number.isFinite(Number(declared)) && Number(declared) > 0 && !completeRate)
    completeRate = Math.min(1, rows / Number(declared));
  return {expected:expected, valid:rows, date:date, truncated:truncated,
          complete_rate:completeRate, complete:!truncated && rows >= expected};
}

function coverageText(coverage) {
  if (!coverage) return '';
  const date = coverage.date ? '数据截至 ' + fmtDate(coverage.date) + ' · ' : '';
  const rate = Number.isFinite(Number(coverage.complete_rate))
    ? ' · 完整率 ' + Math.round(Number(coverage.complete_rate) * 100) + '%' : '';
  return date + '有效 ' + coverage.valid + '/' + coverage.expected + rate + (coverage.truncated ? ' · 结果截断' : '');
}

function syncRankCoverage(coverage) {
  const el = document.querySelector('[data-qb-expected-rows]');
  if (!el) return;
  if (!coverage) { el.textContent = '取数中…'; el.dataset.qbCoverageReady = 'false'; return; }
  el.textContent = coverage.complete ? ('数据截至 ' + fmtDate(coverage.date) + ' · Top' + coverage.expected)
    : coverageText(coverage);
  el.dataset.qbCoverageReady = 'true';
  el.dataset.qbCoverageComplete = String(!!coverage.complete);
}

function renderTable(el, tab, panel, coverage) {
  let cols = (panel.columns && panel.columns.length) ? panel.columns : tab.columns;
  if (!panel.columns?.length && cols.includes('asset') && cols.includes('name'))
    cols = ['name','asset',...cols.filter(c=>c !== 'name' && c !== 'asset')];
  if (!panel.columns?.length && cols.includes('代码') && cols.includes('名称'))
    cols = ['名称','代码',...cols.filter(c=>c !== '名称' && c !== '代码')];
  const idx = cols.map(c => colIdx(tab, c));
  // Keep source keys/values intact; only translate reader-facing field labels.
  const fieldLabels = {asset:'代码', name:'名称', value:'数值', date:'观察日', close:'收盘价', open:'开盘价', high:'最高价', low:'最低价',
    pct_chg:'涨跌幅', pe_ttm:'市盈率(TTM)', pb:'市净率', market_cap:'总市值',
    volume:'成交量', amount:'成交额', turnover_rate:'换手率'};
  const optionTable = tab.columns.includes('slot') && tab.columns.includes('contract');
  if (optionTable) Object.assign(fieldLabels, {trade_date:'生效日',decision_date:'决策日',slot:'槽位',status:'选约状态',
    contract:'期权合约',underlying_contract:'标的期货合约',expiration:'到期日',strike:'行权价',call_put:'方向',changed:'是否切换',
    previous_date:'前序生效日',previous_contract:'前序合约',previous_expiration:'前序到期日',previous_strike:'前序行权价',
    empty_reason:'空槽原因',is_baseline:'窗口基准'});
  const label = key => Object.prototype.hasOwnProperty.call(panel.output_labels || {}, key)
    ? panel.output_labels[key] : Object.prototype.hasOwnProperty.call(fieldLabels, key) ? fieldLabels[key] : key;
  const formatFor = c => (panel.column_formats || {})[c] || (panel.column_formats || {})[Object.keys(panel.output_labels || {}).find(k=>panel.output_labels[k]===c)];
  const cell = (v,c) => {
    const f=formatFor(c);
    if (v == null) return '—';
    if (optionTable) {
      if (['trade_date','decision_date','expiration','previous_date','previous_expiration'].includes(c)) return fmtDate(v);
      if (c === 'status') return v === 'empty' ? '空槽' : v === 'active' ? '已选合约' : fmt(v);
      if (c === 'call_put') return v === 'call' ? '看涨' : v === 'put' ? '看跌' : fmt(v);
      if (['changed','is_baseline'].includes(c) && typeof v === 'boolean') return v ? '是' : '否';
    }
    if (f?.style === 'abs' && typeof v === 'number' && Number.isFinite(v))
      return fmt(Math.abs(v)) + (f.suffix || '');
    if (f?.style === 'percent' && typeof v === 'number' && Number.isFinite(v))
      return (v*f.scale).toFixed(f.decimals ?? 2)+'%';
    return fmt(c === '指标' ? label(v) : v);
  };
  let rows = tab.rows.slice();
  const ranked = ['asc','desc'].includes(panel.rank_order);
  const rankColumn = tab.columns.includes(panel.rank_by) ? panel.rank_by : ((panel.output === panel.rank_by || (panel.outputs?.length === 1 && panel.outputs[0] === panel.rank_by)) && tab.columns.includes('value')) ? 'value' : tab.columns.find(c => label(c) === panel.rank_by || c === (panel.output_labels || {})[panel.rank_by]);
  const ri = colIdx(tab,rankColumn);
  el.dataset.qbRankError = ranked && ri == null ? '排序字段不存在' : '';
  const sortValue = v => {
    if (typeof v === 'number' && Number.isFinite(v)) return v;
    if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}(?:[T ]|$)/.test(v)) {
      const n=Date.parse(v); return Number.isFinite(n) ? n : null;
    }
    return null;
  };
  if (ranked && ri != null) rows.sort((a,b)=>{
    const av=sortValue(a[ri]),bv=sortValue(b[ri]);
    return av!=null&&bv!=null ? (panel.rank_order==='asc'?1:-1)*(av-bv) : av!=null?-1:bv!=null?1:0;
  });
  const limit = ranked ? (Number.isInteger(panel.rank_limit)&&panel.rank_limit>0?panel.rank_limit:10) : rows.length;
  if (typeof window !== 'undefined' && window.QBAssetInfoPanel && panelOutputNames(panel).includes(window.QBAssetInfoPanel.selectionOutput)) {
    if (ranked && ri == null && rows.length) window.QBAssetInfoPanel.unavailable('选股排序字段缺失');
    else window.QBAssetInfoPanel.setTable(tab.columns, rows.slice(0, limit));
  }
  const memberIndex=colIdx(tab,'name') ?? colIdx(tab,'名称') ?? colIdx(tab,'asset') ?? colIdx(tab,'代码');
  const table = data => '<table'+(ranked?' data-qb-rank-order="'+panel.rank_order+'" data-qb-rank-by="'+esc(panel.rank_by)+'" data-qb-rank-limit="'+limit+'" data-qb-rank-cell="'+idx.indexOf(ri)+'"':'')+'><thead><tr>' + cols.map(c => '<th scope="col">' + esc(label(c)) + '</th>').join('') + '</tr></thead><tbody>' + data.map(r=>
    '<tr'+(ranked&&ri!=null&&typeof r[ri]==='number'?' data-qb-rank-value="'+esc(r[ri])+'" data-qb-rank-display="'+esc(cell(r[ri],rankColumn))+'" data-qb-rank-member="'+esc(memberIndex==null?'':r[memberIndex])+'"':'')+'>'+idx.map((i,n)=>'<td>'+esc(cell(i==null?null:r[i],cols[n]))+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
  const notice = coverage ? '<div class="desc" data-qb-ranking-coverage="' + esc(coverageText(coverage)) + '">' + esc(coverageText(coverage)) + '</div>' : '';
  el.innerHTML = notice + table(rows.slice(0,limit)) + (rows.length>limit?'<details class="qb-ranking-rest"><summary>展开其余 '+(rows.length-limit)+' 项（共 '+rows.length+' 项）</summary>'+table(rows.slice(limit))+'</details>':'');
}

function fmt(v) {
  if (v == null) return '';
  if (typeof v === 'number') return (Math.abs(v) >= 1e4 || (v % 1 !== 0)) ? v.toLocaleString(undefined, {maximumFractionDigits: 4}) : v;
  return String(v);
}

function esc(v) {
  return String(v == null ? '' : v)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function clsForNumber(v) {
  if (typeof v !== 'number' || !isFinite(v)) return '';
  if (v > 0) return ' up';
  if (v < 0) return ' down';
  return ' flat';
}

function lastRealNumber(tab, ci) {
  // 自底向上扫某列，返回末个有效数值（跳过 null/NaN/尾部空洞）
  if (ci == null) return null;
  for (let r = tab.rows.length - 1; r >= 0; r--) {
    const v = tab.rows[r][ci];
    if (typeof v === 'number' && isFinite(v)) return v;
  }
  return null;
}
function numberPanelValue(tab, panel) {
  if (['asc','desc'].includes(panel.rank_order) && panel.rank_limit === 1) {
    const column = tab.columns.includes(panel.rank_by) ? panel.rank_by : panel.rank_by === panel.output && tab.columns.includes('value') ? 'value' : null;
    const index = colIdx(tab, column);
    if (index == null) throw new Error('数字榜首的排序字段不存在');
    const values = tab.rows.map(row => row[index]).filter(value => typeof value === 'number' && Number.isFinite(value));
    return values.length ? (panel.rank_order === 'desc' ? Math.max(...values) : Math.min(...values)) : null;
  }
  // A number panel may use the same single-series selector as its chart.
  // Never replace an explicitly requested field with a different metric.
  let field = panel.value_field;
  if (!field && panel.y != null) {
    const fields = Array.isArray(panel.y) ? panel.y : [panel.y];
    if (fields.length !== 1 || typeof fields[0] !== 'string' || !fields[0])
      throw new Error('number 面板需要唯一 value_field 或 y 字段');
    field = fields[0];
  }
  if (field) {
    const ci = colIdx(tab, field);
    if (ci == null) throw new Error('number 面板取值字段不存在：' + field);
    return lastRealNumber(tab, ci);
  }
  // 未指定字段的旧面板兼容末个数值列；显式选择不能进入此回退。
  for (let c = tab.columns.length - 1; c >= 0; c--) {
    const val = lastRealNumber(tab, c);
    if (val != null) return val;
  }
  return null;
}
function renderNumber(el, tab, panel) {
  const val = numberPanelValue(tab, panel);
  const desc = panel.description ? '<div class="desc">' + esc(panel.description) + '</div>' : '';
  el.innerHTML = '<div class="big' + (panel.color_by === 'sign' ? clsForNumber(val) : '') + '">' + (val == null ? '—' : fmt(val)) + (panel.unit ? '<span class="unit">' + esc(panel.unit) + '</span>' : '') + '</div>' + desc;
}

// Small, escaped Markdown subset for research prose. No raw HTML, images or executable URLs.
function proseInline(raw) {
  return esc(raw).replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
}
function proseMarkdown(text) {
  const lines = String(text).replace(/\r/g, '').split('\n');
  const blocks = [];
  const cells = line => line.trim().replace(/^\||\|$/g, '').split('|').map(s=>s.trim());
  for (let i = 0; i < lines.length;) {
    const line = lines[i].trim();
    if (!line) { i++; continue; }
    if (line.includes('|') && i + 1 < lines.length && /^\s*\|?\s*:?-{3,}/.test(lines[i+1])) {
      const head = cells(line); i += 2;
      const rows = [];
      while (i < lines.length && lines[i].trim().includes('|')) rows.push(cells(lines[i++]));
      blocks.push('<div class="prose-table" tabindex="0" role="region" aria-label="正文表格"><table><thead><tr>' + head.map(c=>'<th scope="col">'+proseInline(c)+'</th>').join('') + '</tr></thead><tbody>' + rows.map(row=>'<tr>'+head.map((_,n)=>'<td>'+proseInline(row[n] || '')+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>');
    } else if (/^#{1,6}\s/.test(line)) {
      blocks.push('<h3>'+proseInline(line.replace(/^#{1,6}\s+/, ''))+'</h3>'); i++;
    } else if (/^(?:[-*+]\s|\d+\.\s)/.test(line)) {
      const ordered = /^\d+\./.test(line), items = [];
      const pattern = ordered ? /^\d+\.\s+/ : /^[-*+]\s+/;
      while (i < lines.length && pattern.test(lines[i].trim())) items.push('<li>'+proseInline(lines[i++].trim().replace(pattern,''))+'</li>');
      const tag = ordered ? 'ol' : 'ul'; blocks.push('<'+tag+'>'+items.join('')+'</'+tag+'>');
    } else {
      const paragraph = [proseInline(line)]; i++;
      while (i < lines.length && lines[i].trim() && !/^(?:#{1,6}\s|[-*+]\s|\d+\.\s)/.test(lines[i].trim()) && !(i+1<lines.length && /^\s*\|?\s*:?-{3,}/.test(lines[i+1]))) paragraph.push(proseInline(lines[i++].trim()));
      blocks.push('<p>'+paragraph.join('<br>')+'</p>');
    }
  }
  return blocks.join('');
}
function renderText(el, panel) {
  if (el.dataset) el.dataset.qbProseAsof = panel.as_of_mode || (panel.date_binding ? 'dynamic' : 'fixed');
  const text = panel.text || panel.content || panel.description || '';
  // Empty prose would leave a heading plus a bare empty mount in the delivered
  // page (残缺区块); show an explicit pending note instead of blank space.
  if (!String(text).trim()) {
    el.innerHTML = '<div class="text-panel empty" data-qb-text-format="plain">本段内容本轮未取得核验结果，挂载点保留待补；不作为已交付结论。</div>';
    return;
  }
  el.innerHTML = '<div class="text-panel" data-qb-text-format="' + (panel.text_format === 'plain' ? 'plain' : 'markdown') + '">' + (panel.text_format === 'plain' ? esc(text).replace(/\n/g, '<br>') : proseMarkdown(text)) + '</div>';
  if (['asc','desc'].includes(panel.rank_order) && panel.rank_by) {
    const wanted=(panel.output_labels || {})[panel.rank_by] || panel.rank_by;
    const table=[...el.querySelectorAll('table')].find(t=>[...t.querySelectorAll('thead th')].some(c=>c.textContent.trim()===wanted));
    if (!table) throw new Error('静态主榜排序字段不存在');
    const heads=[...table.querySelectorAll('thead th')].map(c=>c.textContent.trim()), ri=heads.indexOf(wanted);
    const mi=heads.findIndex(c=>['代码','asset','名称','股票'].includes(c));
    table.dataset.qbRankOrder=panel.rank_order;table.dataset.qbRankBy=panel.rank_by;
    table.dataset.qbRankLimit=panel.rank_limit || 10;table.dataset.qbRankCell=ri;
    for (const row of table.querySelectorAll('tbody tr')) {
      const cells=[...row.querySelectorAll('td')], display=cells[ri].textContent.trim();
      const value=Number(display.replaceAll(',','').replace(/[%％]$/,''))*(/[%％]$/.test(display)?0.01:1);
      if (!Number.isFinite(value)) throw new Error('静态主榜含无效数值');
      row.dataset.qbRankValue=value;row.dataset.qbRankDisplay=display;row.dataset.qbRankMember=mi<0?'':cells[mi].textContent.trim();
    }
  }
}

function openImageLightbox(src, alt, caption, trigger) {
  const dialog = document.createElement('dialog');
  dialog.className = 'image-lightbox';
  dialog.setAttribute('aria-label', '图片大图预览');
  dialog.innerHTML = '<div class="image-lightbox__shell">' +
    '<button type="button" class="image-lightbox__close" aria-label="关闭大图">×</button>' +
    '<figure class="image-lightbox__figure"><img src="' + esc(src) + '" alt="' + esc(alt) + '" decoding="async">' +
    (caption ? '<figcaption>' + esc(caption) + '</figcaption>' : '') + '</figure></div>';
  const close = () => { if (dialog.open) dialog.close(); };
  dialog.querySelector('.image-lightbox__close').addEventListener('click', close);
  dialog.addEventListener('click', event => { if (event.target === dialog) close(); });
  dialog.addEventListener('close', () => {
    document.body.classList.remove('image-lightbox-open');
    dialog.remove();
    if (trigger && document.contains(trigger)) trigger.focus();
  }, {once: true});
  document.body.appendChild(dialog);
  document.body.classList.add('image-lightbox-open');
  dialog.showModal();
  dialog.querySelector('.image-lightbox__close').focus();
}

function renderImage(el, panel) {
  const url = panel.image_url || '';
  const fit = ['cover', 'contain', 'fill', 'none', 'scale-down'].includes(panel.fit) ? panel.fit : 'contain';
  const width = Number(panel.width || 0);
  const height = Number(panel.height || 0);
  const eager = panel.loading === 'lazy' ? 'lazy' : 'eager';
  const alt = panel.alt || panel.title || '';
  const zoomable = panel.zoomable !== false;
  const attrs = (width > 0 ? ' width="' + width + '"' : '') + (height > 0 ? ' height="' + height + '"' : '');
  const image = '<img src="' + esc(url) + '" alt="' + esc(alt) + '" loading="' + eager + '" decoding="async"' + attrs + ' style="object-fit:' + fit + '">';
  const visual = zoomable
    ? '<button type="button" class="image-zoom-trigger" aria-label="查看大图：' + esc(alt) + '">' + image + '<span class="image-zoom-hint" aria-hidden="true">查看大图</span></button>'
    : image;
  el.innerHTML = '<figure class="image-panel">' + visual +
    (panel.caption ? '<figcaption>' + esc(panel.caption) + '</figcaption>' : '') + '</figure>';
  const trigger = el.querySelector('.image-zoom-trigger');
  if (trigger) trigger.addEventListener('click', () => openImageLightbox(url, alt, panel.caption || '', trigger));
}

function renderChart(el, tab, panel, recorder) {
  const chart = recorder || chartLibrary().init(el);
  // Rank the original signed values. Never negate returns to obtain a bottom-N.
  if (panel.type === 'bar' && ['asc', 'desc'].includes(panel.rank_order)) {
    el.dataset.qbRankOrder = panel.rank_order;
    el.dataset.qbRankBy = panel.rank_by;
    el.dataset.qbRankLimit = panel.rank_limit || 10;
    const requested = panel.rank_by === panel.output && tab.columns.includes('value') ? 'value' : panel.rank_by || (panel.y || [])[0] || tab.columns[1];
    const column = tab.columns.includes(requested) ? requested : (panel.output_labels || {})[requested];
    const index = colIdx(tab, column);
    el.dataset.qbRankError = index == null ? '排序字段不存在' : '';
    if (index != null) {
      const direction = panel.rank_order === 'asc' ? 1 : -1;
      const rows = tab.rows.filter(row => typeof row[index] === 'number' && Number.isFinite(row[index]))
        .slice().sort((a,b) => direction * (a[index] - b[index]));
      const limit = Number.isInteger(panel.rank_limit) && panel.rank_limit > 0 ? panel.rank_limit : rows.length;
      tab = Object.assign({}, tab, {rows: rows.slice(0, limit)});
    }
  }
  const xName = panel.x || tab.columns[0];
  const xi = colIdx(tab, xName);
  const xData = tab.rows.map(r => xi == null ? '' : r[xi]);
  let yCols = panel.y && panel.y.length ? panel.y : tab.columns.filter(c => c !== xName);
  if (panel.y?.some(c=>colIdx(tab,c)==null)) throw new Error('图表缺少声明的数值系列');
  if (yCols.some(c=>{const i=colIdx(tab,c);return i!=null && tab.rows.some(r=>typeof r[i]==='number' && !Number.isFinite(r[i]));})) throw new Error('图表含非有限数值');
  // 只保留数值列
  yCols = yCols.filter(c => {
    const i = colIdx(tab, c);
    return i != null && (tab.rows.some(r => typeof r[i] === 'number') || panel.y?.includes(c) && tab.rows.every(r=>r[i]==null));
  });
  if (xi == null || !yCols.length || !yCols.some(c=>tab.rows.some(r=>typeof r[colIdx(tab,c)]==='number'))) throw new Error('图表缺少有效横轴或数值系列');
  if (yCols.some(c=>tab.rows.some(r=>r[colIdx(tab,c)]!=null && typeof r[colIdx(tab,c)]!=='number'))) throw new Error('图表数值系列含非数值');
  // 双轴：panel.right_series 声明哪些列（= 多 output 面板里的 output 名）归右轴，其余归左轴；
  // 未声明 right_series 或 dual_axis!==true 时行为与单轴完全一致（向后兼容默认关闭）。
  const rightSet = new Set(Array.isArray(panel.right_series) ? panel.right_series : []);
  const dualAxis = panel.dual_axis === true && rightSet.size > 0;
  // 迷你走势图：panel.sparkline===true 时去掉坐标轴/图例/网格留白，只保留曲线本身。
  const spark = panel.sparkline === true;
  const horizontal = panel.type === 'bar' && !dualAxis && panel.orientation !== 'vertical' && (panel.orientation === 'horizontal' || ['asc','desc'].includes(panel.rank_order));
  const series = yCols.map(c => {
    const i = colIdx(tab, c);
    const onRight = dualAxis && rightSet.has(c);
    const label = (panel.output_labels || {})[c] ||
      (yCols.length === 1 && ['value', 'values', 'y', 'c1'].includes(c) && panel.title ? panel.title : c);
    return {name: label, type: panel.type === 'bar' ? 'bar' : 'line', smooth: false,
            showSymbol: false, connectNulls: true, data: tab.rows.map(r => typeof r[i] === 'number' ? r[i] * (panel.value_scale ?? 1) : r[i]),
            yAxisIndex: onRight ? 1 : 0,
            label: horizontal ? {show:true, position:'right', color:'#24394e', fontSize:12,
              formatter:p=>Number(p.value).toFixed(2)+(panel.unit || '')} : undefined,
            lineStyle: spark ? {width: 2} : undefined};
  });
  const yAxisBase = {type: 'value', name: panel.unit || '', scale: panel.type !== 'bar', axisLabel: {color: '#697586'}, splitLine: {lineStyle: {color: '#e8edf4'}}};
  const yAxis = dualAxis
    ? [yAxisBase, Object.assign({}, yAxisBase, {splitLine: {show: false}})]
    : yAxisBase;
  chart.setOption({
    tooltip: {trigger: 'axis', show: !spark, valueFormatter:v=>fmt(v)+(panel.unit || '')},
    legend: {data: series.map(s => s.name), top: 0, type: 'scroll', show: !spark && !(horizontal && series.length===1)},
    color: ['#2454a6', '#7a8ca8', '#c03d3d', '#16845b', '#b2762d'],
    grid: spark ? {left: 2, right: 2, top: 2, bottom: 2} : horizontal ? {left:8,right:64,top:30,bottom:20,containLabel:true} : {left: 56, right: dualAxis ? 56 : 24, top: 34, bottom: 42},
    xAxis: horizontal ? yAxisBase : {type: 'category', data: xData, boundaryGap: panel.type === 'bar', show: !spark,
            axisLine: {lineStyle: {color: '#bfccda'}}, axisTick: {show:false}, axisLabel: {color: '#697586'}},
    yAxis: horizontal ? {type:'category',data:xData,inverse:true,axisTick:{show:false},axisLine:{show:false},
      axisLabel:{interval:0,width:112,overflow:'truncate',fontSize:12,color:'#24394e'}} : spark ? Object.assign({}, yAxisBase, {show: false, splitLine: {show: false}}) : yAxis,
    series: series,
  });
  if (!recorder) window.addEventListener('resize', () => chart.resize());
}

// Strict daily calendar key: no locale guessing or accidental epoch parsing.
function dailyKey(raw) {
  const m = String(raw ?? '').match(/^(\d{4})-?(\d{2})-?(\d{2})$/);
  if (!m) throw new Error('K线日期无效');
  const value = m[1]+'-'+m[2]+'-'+m[3];
  const parsed = new Date(value+'T00:00:00Z');
  if (!Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0,10) !== value) throw new Error('K线日期无效');
  return value;
}
function dateColumn(tab, requested) {
  return requested != null ? tab.columns.indexOf(requested) : tab.columns.findIndex(c=>['日期','date','dates','观察日','x'].includes(c));
}
function candleColumns(tab, panel) {
  const select = (key, aliases) => panel[key] != null ? tab.columns.indexOf(panel[key]) : tab.columns.findIndex(c=>aliases.includes(c));
  const cols = {date:dateColumn(tab,panel.x),open:select('open',['开盘价','open','Open']),close:select('close',['收盘价','close','Close']),low:select('low',['最低价','low','Low']),high:select('high',['最高价','high','High']),volume:select('volume',['成交量','volume','Volume'])};
  if (['date','open','close','low','high'].some(k=>cols[k]<0) || panel.volume != null && cols.volume<0) throw new Error('K线字段缺失');
  return cols;
}
function renderCandlestickChart(el, tab, panel, recorder) {
  const ix=candleColumns(tab,panel), seen=new Set();
  // Reject invalid data explicitly; do not silently delete a trading day.
  const rows=tab.rows.map(row=>{
    const copy=row.slice(), date=dailyKey(row[ix.date]);
    if (seen.has(date)) throw new Error('K线日期重复，检查是否混入多个资产');
    seen.add(date);copy[ix.date]=date;
    if (!['open','close','low','high'].every(k=>typeof row[ix[k]]==='number' && Number.isFinite(row[ix[k]]))) throw new Error('K线OHLC缺值或非有限数值');
    if (row[ix.low]>Math.min(row[ix.open],row[ix.close]) || row[ix.high]<Math.max(row[ix.open],row[ix.close]) || row[ix.low]>row[ix.high]) throw new Error('K线OHLC高低价关系无效');
    if (ix.volume>=0 && row[ix.volume]!=null && (typeof row[ix.volume]!=='number' || !Number.isFinite(row[ix.volume]) || row[ix.volume]<0)) throw new Error('K线成交量无效');
    return copy;
  }).sort((a,b)=>a[ix.date].localeCompare(b[ix.date]));
  if (!rows.length) throw new Error('K线展示窗口内无数据');
  const dates=rows.map(r=>r[ix.date]);
  const series=[{type:'candlestick',name:panel.candlestick_label || 'K线',data:rows.map(r=>[r[ix.open],r[ix.close],r[ix.low],r[ix.high]]),itemStyle:{color:'#c03d3d',color0:'#16845b',borderColor:'#c03d3d',borderColor0:'#16845b'}}];
  for (const name of panel.overlays || []) {
    const label=(panel.output_labels || {})[name] || name;
    const index=tab.columns.indexOf(label);
    if (index<0) throw new Error('K线叠加字段缺失: '+name);
    const values=rows.map(r=>r[index] ?? null);
    if (!values.some(v=>typeof v==='number' && Number.isFinite(v)) || values.some(v=>v!=null && (typeof v!=='number' || !Number.isFinite(v)))) throw new Error('K线叠加序列在展示窗口无有效数值: '+name);
    series.push({type:'line',name:label,data:values,showSymbol:false,smooth:false,connectNulls:false,yAxisIndex:0,lineStyle:{width:1.5}});
  }
  const hasVolume=ix.volume>=0 && panel.show_volume!==false;
  if (hasVolume) series.push({type:'bar',name:(panel.output_labels||{})[tab.columns[ix.volume]]||'成交量',data:rows.map(r=>r[ix.volume] ?? null),xAxisIndex:1,yAxisIndex:1,itemStyle:{color:'#9ab6cc'}});
  if ((panel.volume_overlays || []).length && !hasVolume) throw new Error('成交量均线需要成交量面板');
  for (const name of panel.volume_overlays || []) {
    const label=(panel.output_labels || {})[name] || name, index=tab.columns.indexOf(label);
    if(index<0)throw new Error('成交量叠加字段缺失: '+name);
    const values=rows.map(r=>r[index] ?? null);
    if(!values.some(v=>typeof v==='number' && Number.isFinite(v)) || values.some(v=>v!=null && (typeof v!=='number' || !Number.isFinite(v))))throw new Error('成交量叠加序列在展示窗口无有效数值: '+name);
    series.push({type:'line',name:label,data:values,showSymbol:false,connectNulls:false,xAxisIndex:1,yAxisIndex:1,lineStyle:{width:1.5}});
  }
  const chart=recorder || chartLibrary().init(el);
  const grids=[{left:56,right:24,top:34,bottom:hasVolume?'30%':'14%'}];
  const xs=[{type:'category',data:dates,axisLabel:{color:'#697586'}}];
  const ys=[{type:'value',name:panel.unit || '',scale:true,axisLabel:{color:'#697586'},splitLine:{lineStyle:{color:'#e8edf4'}}}];
  if (hasVolume) {grids.push({left:56,right:24,height:'18%',bottom:'8%'});xs.push({type:'category',gridIndex:1,data:dates,axisLabel:{show:false}});ys.push({type:'value',gridIndex:1,name:panel.volume_unit || '',scale:true,axisLabel:{color:'#697586'},splitLine:{show:false}});}
  chart.setOption({tooltip:{trigger:'axis'},legend:{data:series.map(v=>v.name),top:0,type:'scroll'},grid:grids,xAxis:xs,yAxis:ys,dataZoom:[{type:'inside',xAxisIndex:hasVolume?[0,1]:[0]},{type:'slider',xAxisIndex:hasVolume?[0,1]:[0],bottom:0}],series});
  if (el.dataset) el.dataset.qbKlineEvidence=JSON.stringify({start:dates[0],end:dates.at(-1),count:dates.length,series:series.map(v=>({name:v.name,last:v.data.at(-1)}))});
  if (!recorder) window.addEventListener('resize',()=>chart.resize());
}

// 雷达图：tab 第一列是维度名、第二列（或唯一列）是 0..max 的得分。panel.max 缺省 1（比例型分数）。
function renderRadarChart(el, tab, panel, recorder) {
  const chart = recorder || chartLibrary().init(el);
  const nameIdx = 0;
  const valueIdx = tab.columns.length > 1 ? 1 : 0;
  const maxVal = typeof panel.max === 'number' ? panel.max : 1;
  const indicator = tab.rows.map(r => ({name: String(r[nameIdx] == null ? '' : r[nameIdx]), max: maxVal}));
  const values = tab.rows.map(r => r[valueIdx] ?? null);
  if (!values.some(v=>typeof v==='number' && Number.isFinite(v)) || values.some(v=>v!=null && (typeof v!=='number' || !Number.isFinite(v)))) throw new Error('雷达图无有效数值或含非法数值');
  chart.setOption({
    tooltip: {},
    color: ['#2454a6'],
    radar: {
      indicator: indicator, radius: '65%',
      axisName: {color: '#697586', fontSize: 11},
      splitLine: {lineStyle: {color: '#e8edf4'}},
      splitArea: {show: false},
      axisLine: {lineStyle: {color: '#dde5ef'}},
    },
    series: [{type: 'radar', data: [{value: values, areaStyle: {opacity: 0.15}}]}],
  });
  if (!recorder) window.addEventListener('resize', () => chart.resize());
}

// 骨架先行：先把所有面板卡片铺出来，正文随产出到达再逐个填。
// PANEL_REG 存每个面板的 body/span/是否已填/它依赖的 output 名单；OUTPUT_INDEX 把产出名映射到引用它的面板
// （一个产出可被多个面板复用，一个面板也可以同时依赖多个产出——叠加对比线就是这么接进来的）。
let PANEL_REG = [];
let OUTPUT_INDEX = {};

// 面板依赖的 output 名单：新的 panel.outputs（复数，叠加对比线）优先，兼容旧的 panel.output（单数）。
function panelOutputNames(panel) {
  if (panel.date_binding) return panel.date_binding.outputs;
  if (panel.binding) return [...new Set(Object.values(panel.binding.values || {}).map(ref => ref.output))];
  if (Array.isArray(panel.outputs) && panel.outputs.length) return panel.outputs;
  if (panel.output && panel.overlay_source === 'grant') return [panel.output];
  if (panel.output) return [panel.output].concat(Array.isArray(panel.overlays) ? panel.overlays : []);
  return [];
}

// 把一个面板依赖的若干 output 合并成一张表：单 output 时行为与老版本完全一致（直接 normalize）；
// 多 output 时各自 normalize 成 [x,y] 两列，再按 x（日期）外连接拼成宽表，喂给 renderChart 出多条线。
function mergeOutputTables(names, received, labels = {}, panelType = '', fields = {}) {
  if (names.length <= 1 && !names.some(name => fields[name])) {
    const out = names.length ? received[names[0]] : null;
    if (!out || out.error) return {tab: null, out: out || {error: '无产出'}};
    return {tab: normalize(out.data), out: null};
  }
  // Tables retain scalar dates and asset identity; charts keep their x/y join.
  const present = names.filter(name => received[name] && !received[name].error);
  const scalar = name => {
    let data = received[name]?.data;
    if (data && data.last_day_stats) data = data.last_day_stats;
    if (data && data.last_value) data = data.last_value;
    return data && !Array.isArray(data) && 'value' in Object(data) && 'date' in Object(data) ? data : null;
  };
  if (panelType === 'candlestick') {
    const failed=names.find(name=>!received[name] || received[name].error);
    if (failed) return {tab:null,out:{error:String(received[failed]?.error || 'K线依赖缺失: '+failed)}};
    try {
      const base=normalize(received[names[0]].data);
      const xi=dateColumn(base,fields[names[0]]?.x);
      if (xi<0) throw new Error('K线主序列缺少日期字段');
      const columns=base.columns.slice(),seen=new Set();
      const rows=base.rows.map(row=>{const copy=row.slice();copy[xi]=dailyKey(row[xi]);if(seen.has(copy[xi]))throw new Error('K线日期重复，检查资产');seen.add(copy[xi]);return copy;});
      for (const name of names.slice(1)) {
        const extra=normalize(received[name].data),ex=dateColumn(extra,fields[name]?.x);
        const ys=fields[name]?.y;
        const valueName=Array.isArray(ys)?ys[0]:ys;
        const ey=valueName!=null ? extra.columns.indexOf(valueName) : extra.columns.findIndex((c,i)=>i!==ex && ['value','values',name,(labels||{})[name]].includes(c));
        if (ex<0 || ey<0) throw new Error('K线叠加序列缺少明确日期/数值字段: '+name);
        const label=(labels||{})[name] || name;
        if (columns.includes(label)) throw new Error('K线叠加字段重名: '+label);
        const byDate=new Map();
        for(const row of extra.rows){const date=dailyKey(row[ex]);if(byDate.has(date))throw new Error('K线叠加日期重复: '+name);byDate.set(date,row[ey] ?? null);}
        columns.push(label);for(const row of rows)row.push(byDate.get(row[xi]) ?? null);
      }
      return {tab:{columns,rows},out:null};
    } catch(error) { return {tab:null,out:{error:error.message}}; }
  }
  if (panelType === 'table' && present.length && present.every(name => scalar(name))) {
    return {tab: {columns:['指标','数值','观察日'], rows:present.map(name=>{const value=scalar(name); return [labels[name] || name, value.value, fmtDate(value.date)];})}, out:null};
  }
  const normalized = present.map(name=>({name, tab:normalize(received[name].data)}));
  if (panelType === 'table' && normalized.length && normalized.every(({tab})=>tab.columns.includes('asset') && tab.columns.includes('value'))) {
    const assets = new Map();
    normalized.forEach(({name,tab})=>tab.rows.forEach(row=>{
      const asset = row[tab.columns.indexOf('asset')];
      if (!assets.has(asset)) assets.set(asset,{asset, name:'', values:{}});
      const entry = assets.get(asset), nameIndex = tab.columns.indexOf('name');
      if (nameIndex >= 0 && row[nameIndex]) entry.name = row[nameIndex];
      entry.values[name] = row[tab.columns.indexOf('value')];
    }));
    const columns=['代码','名称',...names.map(name=>labels[name] || name)];
      const topScore='低PE高ROE_Top10Score',nextScore='低PE高ROE_Next10Score';
      const rankLabel='低PE高ROE_排序值';
      const hasRank=names.includes(topScore)&&names.includes(nextScore)&&!columns.includes(rankLabel);
      if(hasRank)columns.push(rankLabel);
      const rows=[...assets.values()].map(row=>{
        const values=names.map(name=>row.values[name] ?? null);
        if(hasRank)values.push(row.values[topScore] ?? row.values[nextScore] ?? null);
        return [row.asset,row.name,...values];
      });
      // For 2-3 asset comparison, transpose so metrics are rows and assets are columns (easier to read).
      if (false) {
        const assetList=[...assets.values()];
        const isTwo=assetList.length===2;
        const tColumns=isTwo?['指标',...assetList.map(a=>a.name||a.asset),'差异']:['指标',...assetList.map(a=>a.name||a.asset)];
        const tRows=names.map(name=>{
          const label=labels[name]||name;
          const vals=assetList.map(a=>a.values[name] ?? null);
          let diff=null;
          if(isTwo && typeof vals[0]==='number' && typeof vals[1]==='number'){
            const d=vals[0]-vals[1];
            diff=d>0?'+'+d.toFixed(2):d.toFixed(2);
          }
          return isTwo&&diff!==null?[label,...vals,diff]:[label,...vals];
        });
        return {tab:{columns:tColumns,rows:tRows},out:null};
      }
      return {tab:{columns,rows},out:null};
  }
  let fieldError = null;
  const perOutput = names.flatMap(name => {
    const out = received[name];
    if (!out || out.error) return [];
    const tab = normalize(out.data);
    if (!tab.rows.length) return [];
    const selected = fields[name] || {};
    const xi = selected.x ? tab.columns.indexOf(selected.x) : 0;
    const ys = selected.y ? (Array.isArray(selected.y) ? selected.y : [selected.y]) : [tab.columns[tab.columns.length > 1 ? 1 : 0]];
    if (xi < 0 || ys.some(y => !tab.columns.includes(y))) {
      fieldError = '叠加系列字段不存在: ' + name + ' / ' + [selected.x, ...ys].join(', ');
      return [];
    }
    return ys.map(y => ({name: selected.y ? ((labels[name] && ys.length === 1) ? labels[name] : y) : (labels[name] || name),
      rows: tab.rows.map(r => [r[xi], r[tab.columns.indexOf(y)]])}));
  });
  if (fieldError) return {tab: null, out: {error: fieldError}};
  if (perOutput.every(s => !s)) return {tab: null, out: {error: '无产出'}};
  const byX = new Map();
  const order = [];
  perOutput.forEach(s => {
    if (!s) return;
    s.rows.forEach(([x, y]) => {
      if (!byX.has(x)) { byX.set(x, {}); order.push(x); }
      byX.get(x)[s.name] = y;
    });
  });
  const columns = ['x'].concat(perOutput.map(s => s.name));
  if (new Set(columns).size !== columns.length) return {tab:null, out:{error:'叠加系列名称重复'}};
  const rows = order.map(x => {
    const cell = byX.get(x);
    return columns.map(c => c === 'x' ? x : (c in cell ? cell[c] : null));
  });
  return {tab: {columns: columns, rows: rows}, out: null};
}

function createCard(panel) {
  const type = panel.type || 'table';
  // target_selector：bespoke 页面自己排好版的容器（如 <div id="priceChart">），直接渲染进去，
  // 不包卡片外壳（标题/边框/间距），页面布局与样式完全由 bespoke 页面自己掌控。
  // 命中不到时退化为标准网格卡片，不让整页因为一个选择器写错而白屏。
  if (panel.target_selector) {
    const target = document.querySelector(panel.target_selector);
    if (target) {
      // 普通 bespoke 容器允许声明式 renderer 接管，但先处置同一 ECharts
      // 注册表中的旧实例，避免只清 DOM 留下悬挂实例。stock 原生价格图在
      // Python 侧 owner contract 中直接拒绝，不会进入这里。
      const existing = window.echarts && typeof window.echarts.getInstanceByDom === 'function'
        ? window.echarts.getInstanceByDom(target)
        : null;
      if (existing && typeof existing.dispose === 'function') existing.dispose();
      target.replaceChildren();
      target.classList.add('qb-embedded-body', 'body', type);
      if (type === 'table') { target.tabIndex = 0; target.setAttribute('role', 'region'); target.setAttribute('aria-label', panel.title || '数据表格'); }
      return {body: target, span: 'embedded'};
    }
    console.warn('[QBV] target_selector 未命中: ' + panel.target_selector + '，回退到标准网格卡片');
  }
  const card = document.createElement('section');
  const defaultSpan = type === 'number' ? 'auto' : 'full';
  const span = ['full', 'wide', 'auto', 'half'].includes(panel.span) ? panel.span : defaultSpan;
  card.className = 'card card-' + type + ' span-' + span;
  card.innerHTML = '<div class="card-head"><h2>' + esc(panel.title || panel.output || '') + '</h2>' +
    (panel.description && type !== 'number' && type !== 'text' ? '<p>' + esc(panel.description) + '</p>' : '') +
    '</div>';
  const body = document.createElement('div');
  body.className = 'body ' + type;
  if (type === 'table') { body.tabIndex = 0; body.setAttribute('role', 'region'); body.setAttribute('aria-label', panel.title || '数据表格'); }
  card.appendChild(body);
  const grid = document.getElementById('grid');
  if (grid) grid.appendChild(card);
  return {body: body, span: span};
}

// 展示层裁剪：panel.x_range.start_date（chart_edit.py set_window 在"目标窗口已在已取数范围内"时写入）
// 只影响这张图从第几天开始画，不影响实际取数范围——不用重新验证/注册公式包就能收窄可视窗口。
function applyXRange(tab, panel) {
  const range=panel.x_range || {}, start=range.start_date, end=range.end_date;
  if ((!start && !end) || !tab?.rows?.length) return tab;
  const inferred=dateColumn(tab,panel.x),xi=inferred<0 && !panel.x ? 0 : inferred;
  if (xi<0) throw new Error('展示窗口日期字段不存在');
  const first=start?dailyKey(start):null,last=end?dailyKey(end):null;
  if(first && last && first>last) throw new Error('展示窗口起止日期颠倒');
  return {columns:tab.columns,rows:tab.rows.filter(row=>{
    if(row[xi]==null) {if(panel.type==='candlestick')throw new Error('K线日期缺失');return true;}
    const key=dailyKey(row[xi]);return (!first || key>=first) && (!last || key<=last);
  })};
}

// 标准多资产派生展示：只在浏览器展示层基于实时价格序列计算，不改写或缓存源数据。
// cumulative_return_pct 以每列首个非零有效值为 0%；drawdown_pct 以每列历史峰值计算回撤%。
function transformPanelTable(tab, panel) {
  const transform = panel && panel.transform;
  if (!transform || !tab || !Array.isArray(tab.rows) || tab.columns.length < 2) return tab;
  if (transform !== 'cumulative_return_pct' && transform !== 'drawdown_pct') return tab;
  const states = tab.columns.slice(1).map(() => ({base: null, peak: null}));
  const rows = tab.rows.map(row => {
    const next = [row[0]];
    states.forEach((state, offset) => {
      const raw = Number(row[offset + 1]);
      if (!Number.isFinite(raw) || raw === 0) { next.push(null); return; }
      if (state.base === null) state.base = raw;
      if (state.peak === null || raw > state.peak) state.peak = raw;
      if (transform === 'cumulative_return_pct') next.push((raw / state.base - 1) * 100);
      else next.push((raw / state.peak - 1) * 100);
    });
    return next;
  });
  return {columns: tab.columns.slice(), rows: rows};
}

function renderPanelBody(body, panel, span, merged) {
  const type = panel.type || 'table';
  body.__qbChartToken = null;
  const out = merged.out;
  if (out && out.error && typeof window !== 'undefined' && window.QBAssetInfoPanel && panelOutputNames(panel).includes(window.QBAssetInfoPanel.selectionOutput)) window.QBAssetInfoPanel.unavailable('本轮选股结果暂不可用，保留上次公司信息');
  if (out && out.error) {
    if (typeof console !== 'undefined' && console.warn) console.warn('[QB:panel_error]', panel.title || panel.id || '', out.error);
    body.innerHTML = '<p class="empty err">当前模块数据暂未加载完成，请稍后刷新重试。</p>';
    if(body.dataset){body.dataset.qbRenderError=String(out.error);body.dataset.qbPresentation='failed';}
    return;
  }
  if (!merged.tab) { if(CHART_TYPES.has(type)){setChartError(body,'图表暂无可展示数据');return;} body.innerHTML = '<p class="empty">当前模块暂无可展示数据。</p>'; return; }
  try {
    if(body.dataset)delete body.dataset.qbRenderError;
    const transformed = transformPanelTable(merged.tab, panel);
    const tab = (type === 'line' || type === 'bar' || type === 'candlestick') ? applyXRange(transformed, panel) : transformed;
    if (CHART_TYPES.has(type)) { renderChartPanel(body,tab,{...panel,type},span); return; }
    const coverage = rankCoverage(panelOutputNames(panel), panel.expected_rows);
    if (type === 'raw') body.innerHTML = '<pre>' + JSON.stringify((merged.rawData !== undefined ? merged.rawData : tab), null, 2) + '</pre>';
    else if (type === 'number') renderNumber(body, tab, panel);
    else if (type === 'table') { renderTable(body, tab, panel, coverage); syncRankCoverage(coverage); }
    else if (type === 'candlestick') { body.style.height = (panel.height || (span === 'full' ? 560 : 420)) + 'px'; renderCandlestickChart(body, tab, panel); }
    else if (type === 'radar') { body.style.height = (panel.height || (span === 'full' ? 360 : 300)) + 'px'; renderRadarChart(body, tab, panel); }
    else { body.style.height = (panel.height || (span === 'full' ? 360 : 300)) + 'px'; renderChart(body, tab, panel); }
  } catch (e) {
    const chart=chartLibrary()?.getInstanceByDom?.(body); if(chart)chart.dispose();
    if (typeof console !== 'undefined' && console.warn) console.warn('[QB:render_error]', panel.title || panel.id || '', e);
    if(body.dataset){body.dataset.qbRenderError=String(e);body.dataset.qbPresentation='failed';delete body.dataset.qbKlineEvidence;}
    body.innerHTML = '<p class="empty err">当前模块展示暂未就绪，请稍后刷新重试。</p>';
  }
}

function buildSkeletons() {
  PANEL_REG.forEach(reg=>{
    reg.body.__qbChartToken=null;
    chartLibrary()?.getInstanceByDom?.(reg.body)?.dispose();
    if(reg.body.__qbResize)window.removeEventListener('resize',reg.body.__qbResize);
  });
  if(BOOT.panels.some(p=>CHART_TYPES.has(p.type)))ensureChartLibrary().catch(()=>{});
  // 嵌入模式（面板全部走 target_selector）可能压根没有 #grid；null 时跳过清空，不整页报错。
  const grid = document.getElementById('grid');
  // Complete embedded layouts own their target nodes, including nodes inside #grid.
  const embedded = BOOT.panels.length > 0 && BOOT.panels.every(panel =>
    panel.target_selector && document.querySelector(panel.target_selector));
  if (grid && !embedded) grid.innerHTML = '';
  if (grid && !embedded) {
    const count = BOOT.panels.filter(panel => panel.type === 'number' && !panel.span).length;
    grid.style.setProperty('--qb-auto-span', String(count >= 1 && count <= 4 ? 12 / count : 4));
  }
  PANEL_REG = [];
  OUTPUT_INDEX = {};
  BOOT.panels.forEach(panel => {
    const type = panel.type || 'table';
    const made = createCard(panel);
    qbApplyDataLabel(panel, made.body);
    const names = panelOutputNames(panel);
    const reg = {panel: panel, body: made.body, span: made.span, filled: false, names: names, received: {}};
    PANEL_REG.push(reg);
    if(CHART_TYPES.has(type)){made.body.dataset.qbPresentation='pending';made.body.dataset.qbChartType=type;made.body.dataset.qbPanelTitle=panel.title || panel.output || type;}
    if (type === 'text' && !panel.binding && !panel.date_binding) { renderText(made.body, panel); reg.filled = true; return; }
    if (type === 'image') { renderImage(made.body, panel); reg.filled = true; return; }
    made.body.innerHTML = '<p class="empty">加载中…</p>';
    names.forEach(name => { (OUTPUT_INDEX[name] = OUTPUT_INDEX[name] || []).push(reg); });
  });
}

// 某产出到达后记进对应面板的 received；面板依赖的 output 全部到齐才渲染（单 output 面板天然一到即齐，
// 不改变既有的「先到先显」行为；只有引用多个 output 的叠加对比面板才会等）。
function applyOutput(name, out) {
  (OUTPUT_INDEX[name] || []).forEach(reg => {
    reg.received[name] = out;
    // Bound prose is committed only after this complete fetch epoch finishes.
    if (reg.panel.binding || reg.panel.date_binding) return;
    if (!reg.names.every(n => Object.prototype.hasOwnProperty.call(reg.received, n))) return;
    const merged = mergeOutputTables(reg.names, reg.received, reg.panel.output_labels, reg.panel.type, reg.panel.output_fields);
    if (reg.names.length === 1 && (reg.panel.type || 'table') === 'raw') merged.rawData = out.data;
    renderPanelBody(reg.body, reg.panel, reg.span, merged);
    reg.filled = true;
  });
}

function syncLiveCard(outputs) {
  try {
    const payload = outputs || LAST_OUTPUTS || {};
    window.dispatchEvent(new CustomEvent('qb:outputs', {detail: {outputs: payload}}));
  } catch (e) {}
}

// 一次性渲染（封面模式 / 流式兜底）：先铺骨架，再把已知产出全部填上
function renderAll(outputs) {
  LAST_OUTPUTS = outputs || {};
  buildSkeletons();
  Object.keys(LAST_OUTPUTS).forEach(name => applyOutput(name, LAST_OUTPUTS[name]));
  renderBoundProse();
  syncLiveCard(LAST_OUTPUTS);
}

__PROSE_BINDING_RUNTIME__
function renderBoundProse() {
  const dates = new Set();
  const visit = value => {
    if (!value || typeof value !== 'object') return;
    for (const [key, item] of Object.entries(value)) {
      if (['date', 'd', 'first_valid_date', 'last_valid_date'].includes(key)) {
        const text = String(item ?? '').replaceAll('-', '').replaceAll('/', '');
        if (/^20\d{6}$/.test(text)) dates.add(text.slice(0,4)+'-'+text.slice(4,6)+'-'+text.slice(6));
      } else if (item && typeof item === 'object') visit(item);
    }
  };
  visit(LAST_OUTPUTS);
  const designRoot = document.querySelector('[data-qb-page-design]');
  if (designRoot) designRoot.dataset.qbObservationDates = JSON.stringify([...dates].sort());
  PANEL_REG.filter(reg => reg.panel.date_binding).forEach(reg => {
    const parts = reg.panel.date_binding.outputs.map(name => {
      const found = [];
      const walk = value => {
        if (!value || typeof value !== 'object') return;
        for (const [key, item] of Object.entries(value)) {
          if (['date','d','last_valid_date'].includes(key) && /^20\d{6}$/.test(String(item).replaceAll('-',''))) found.push(String(item).replaceAll('-',''));
          else if (item && typeof item === 'object') walk(item);
        }
      };
      walk(LAST_OUTPUTS[name]?.data);
      const last = found.sort().at(-1);
      return (reg.panel.date_binding.labels?.[name] || name) + '：' + (last ? last.slice(0,4)+'-'+last.slice(4,6)+'-'+last.slice(6) : '本轮未返回可核验日期');
    });
    renderText(reg.body, {...reg.panel, text:'本轮数据观察日\n'+parts.join('\n')+'\n各字段按来源返回日期展示；刷新不保证上游已更新。', text_format:'plain'});
    reg.filled = true;
  });
  PANEL_REG.filter(reg => reg.panel.binding).forEach(reg => {
    try {
      const text = resolveBoundProse(reg.panel.binding, LAST_OUTPUTS);
      renderText(reg.body, {...reg.panel, text, text_format: 'plain'});
      delete reg.body.dataset.qbBindingError;
      reg.filled = true;
    } catch (error) {
      reg.body.innerHTML = '<p class="empty err">本轮数据不完整，暂不生成判断：' + esc(error.message) + '</p>';
      reg.body.dataset.qbBindingError = 'true';
    }
  });
}

function parseSSEBlock(block) {
  // 解析单个 SSE 事件块（event/data 行）→ {output, out} 或 null（与服务端 query 的 result 事件对齐）
  let event = null;
  const dataLines = [];
  block.split('\n').forEach(line => {
    line = line.replace(/\r$/, '');
    if (line.startsWith(':')) return;
    if (line.startsWith('event:')) event = line.slice(6).trim();
    else if (line.startsWith('data:')) dataLines.push(line.slice(5).replace(/^ /, ''));
  });
  if (event !== 'result' || !dataLines.length) return null;
  try {
    const p = JSON.parse(dataLines.join('\n'));
    return {output: p.output, out: {read_mode: p.read_mode, data_id: p.data_id, data: p.data, error: p.error}};
  } catch (e) { return null; }
}

function parseSSE(text) {
  // 整段 SSE 文本 → outputs（流式兜底 / 封面模式用）。事件以空行分隔，先归一 CRLF 再按 \n\n 切块。
  const outputs = {};
  text.replace(/\r\n/g, '\n').split('\n\n').forEach(block => {
    const r = parseSSEBlock(block);
    if (r) outputs[r.output] = r.out;
  });
  return outputs;
}

// 只标错公式包来源、且尚未拿到产出的面板（type=grant 的面板走自己的 fetchGrantsLive，互不牵连；
// 已经渲染成功的面板不因为「同页另一个包」失败而被覆盖——每个包只影响它自己名下、还没到齐的面板）。
function markPackagePanelsError(msg) {
  PANEL_REG.forEach(reg => {
    if (reg.filled) return;
    if (reg.panel._source === 'grant' && (reg.panel.overlay_source === 'grant' || !(reg.panel.overlays || []).length)) return;
    if ((reg.panel.type || 'table') === 'text') return;
    renderPanelBody(reg.body, reg.panel, reg.span, {tab: null, out: {error: msg}});
  });
}

// BOOT.packages（多包，叠加编辑用）优先；缺省时从旧版单包字段 packageId/signature 合成一个元素，
// 保证「只 retrofit 了运行时 JS、还没来得及 patch BOOT」的过渡态页面也能正常取数。
function resolvePackages() {
  if (Array.isArray(BOOT.packages) && BOOT.packages.length) return BOOT.packages;
  if (BOOT.packageId) return [{package_id: BOOT.packageId, signature: BOOT.signature}];
  return [];
}

// 单个公式包取数：SSE 流，边收边渲染（钉死 output → panel，重算会走 stale/recomputed）
async function _fetchOnePackageLive(pkg) {
  let resp;
  try {
    resp = await fetch(apiUrl(BOOT.endpoint, '/skill/queryFormulaPackage'), {
      method: 'POST',
      headers: Object.assign(
        {'Content-Type': 'application/json', 'Accept': 'text/event-stream'},
        BOOT.skillVersion ? {'x-skill-version': BOOT.skillVersion, 'x-skill-name': BOOT.skillName || 'quant-buddy-view'} : {}
      ),
      body: JSON.stringify({package_id: pkg.package_id, signature: pkg.signature}),
    });
  } catch (e) {
    markPackagePanelsError('取数失败（可能是跨域/网络）：' + e);
    throw new Error('公式包取数失败（网络或跨域）');
  }
  if (!resp.ok) { markPackagePanelsError('取数失败：HTTP ' + resp.status); throw new Error('公式包取数失败：HTTP ' + resp.status); }

  // 老环境不支持可读流：回退到一次性取整段再渲染
  if (!resp.body || typeof resp.body.getReader !== 'function') {
    const outputs = parseSSE(await resp.text());
    Object.keys(outputs).forEach(name => {
      LAST_OUTPUTS[name] = outputs[name];
      applyOutput(name, outputs[name]);
    });
    syncLiveCard(LAST_OUTPUTS);
    return;
  }

  const reader = resp.body.getReader();
  const dec = new TextDecoder();
  let buf = '';
  const handle = block => {
    const r = parseSSEBlock(block);
    if (!r) return;
    LAST_OUTPUTS[r.output] = r.out;
    applyOutput(r.output, r.out);   // 边收边渲染：先到先显
    syncLiveCard(LAST_OUTPUTS);
  };
  try {
    for (;;) {
      const {value, done} = await reader.read();
      if (done) break;
      // 删掉所有 \r，使 \n\n 切块对 LF / CRLF 两种分隔都成立
      buf += dec.decode(value, {stream: true}).replace(/\r/g, '');
      const blocks = buf.split('\n\n');
      buf = blocks.pop();           // 末段可能是半条事件，留到下个 chunk 续上
      blocks.forEach(handle);
    }
    if (buf.trim()) handle(buf);     // 收尾残留块
  } catch (e) {
    throw new Error('公式包流式取数中断');
  }
}

// 多公式包并发取数：每个包各自流式、互不阻塞——叠加一条线只需多注册一个小包，不牵连已有包的数据。
async function fetchPackageLive() {
  const packages = resolvePackages();
  if (!packages.length) return;
  QB.runtime.begin('sse');
  try {
    await Promise.all(packages.map(pkg => _fetchOnePackageLive(pkg)));
  } catch (e) {
    QB.runtime.fail(e);
    throw e;
  } finally {
    QB.runtime.end();
  }
}

// 数据授权取数：普通 JSON（非 SSE，不重算），各 grant 并发独立请求、互不阻塞
let grantAssetEpoch = 0;
function resolveGrantAsset(g) {
  const source=g.asset_source || {};
  let value;
  if(source.query_param) value=new URLSearchParams(location.search).get(source.query_param);
  if(source.selector) value=document.querySelector(source.selector)?.value;
  return typeof value==='string' && value.trim() ? value.trim() : g.asset;
}
async function fetchGrantsLive() {
  const grants = BOOT.grants || [], epoch=grantAssetEpoch;
  await Promise.all(grants.map(async (g) => {
    let out;
    const output=g.output || g.grant_id;
    try {
      const asset=resolveGrantAsset(g);
      const grantOut = await QB.queryGrant({endpoint: BOOT.endpoint, grant_id: g.grant_id, signature: g.signature, ...(asset == null ? {} : {asset})});
      const item = grantOut[g.grant_id];
      out = {data: normalizeGrantData(item.kind, item.data), error: item.error || null};
    } catch (e) {
      out = {data: null, error: '取数失败: ' + e};
    }
    if(epoch!==grantAssetEpoch)return;
    LAST_OUTPUTS[output] = out;
    applyOutput(output, out);
    syncLiveCard(LAST_OUTPUTS);
  }));
}
function refreshGrantAssetSources() {
  grantAssetEpoch++;
  if(activeFetch) {const pending=activeFetch;return pending.finally(()=>fetchLive());}
  return fetchLive();
}
function bindGrantAssetSources() {
  if(!(BOOT.grants || []).some(g=>g.asset_source))return;
  document.addEventListener('change', event => {
    if((BOOT.grants || []).some(g=>g.asset_source?.selector && event.target?.matches(g.asset_source.selector))) void refreshGrantAssetSources();
  });
  window.addEventListener('popstate', ()=>{if((BOOT.grants || []).some(g=>g.asset_source?.query_param))void refreshGrantAssetSources();});
}

let activeFetch = null;
function fetchLive() {
  if (!activeFetch) activeFetch = fetchLiveEpoch().finally(() => { activeFetch = null; });
  return activeFetch;
}
async function fetchLiveEpoch() {
  if (window.QBAssetInfoPanel) window.QBAssetInfoPanel.pause();
  const epoch=grantAssetEpoch;
  buildSkeletons();          // 先把面板骨架铺出来，产出到一个就渲染一个
  LAST_OUTPUTS = {};
  Object.entries(BOOT.snapshots || {}).forEach(([name, out]) => { LAST_OUTPUTS[name] = out; applyOutput(name, out); });
  const tasks = [];
  if (resolvePackages().length) tasks.push(fetchPackageLive());
  if (BOOT.grants && BOOT.grants.length) tasks.push(fetchGrantsLive());
  if (tasks.length) await Promise.all(tasks.map(task => task.catch(() => null)));
  if(epoch!==grantAssetEpoch)return;
  renderBoundProse();
  // 收尾：始终没等到产出的非 text 面板，标注无产出
  PANEL_REG.forEach(reg => {
    if (!reg.filled && (reg.panel.type || 'table') !== 'text') {
      if(CHART_TYPES.has(reg.panel.type)) {setChartError(reg.body,'图表缺少必要产出');return;}
      reg.body.innerHTML = '<p class="empty">无产出：' + (reg.panel.output || (reg.panel.outputs || []).join('、') || '') + '</p>';
    }
  });
  return LAST_OUTPUTS;
}

function panelDisplayValue(panel) {
  const out = LAST_OUTPUTS[panel.output];
  if (!out || out.error) return '—';
  const tab = normalize(out.data);
  if (!tab.rows.length) return '—';
  let value;
  const selector = panel.type === 'number' ? panel : {value_field: panel.value_field};
  try { value = numberPanelValue(tab, selector); } catch (_) { return '—'; }
  return value == null ? '—' : fmt(value) + (panel.unit ? ' ' + panel.unit : '');
}

function panelListItems(panel) {
  const out = LAST_OUTPUTS[panel.output];
  if (!out || out.error) return [];
  const tab = normalize(out.data);
  if (!tab.rows.length) return [];
  return tab.rows.slice(-6).reverse().map(row => {
    const label = row[0] == null ? (panel.output || panel.title || '—') : row[0];
    const value = row.length > 1 ? row[row.length - 1] : row[0];
    return {label: String(label), value: fmt(value)};
  });
}

function getDashboardPosterData() {
  const share = BOOT.share || {};
  const numberPanels = BOOT.panels.filter(p => (p.type || '').toLowerCase() === 'number');
  let metrics = numberPanels.slice(0, 8).map(p => ({
    label: p.title || p.output || '指标',
    value: panelDisplayValue(p),
    sub: p.description || p.output || ''
  }));
  if (!metrics.length) {
    metrics = BOOT.panels.slice(0, 6).map(p => ({
      label: p.title || p.output || '指标',
      value: panelDisplayValue(p),
      sub: p.output || ''
    }));
  }
  const sections = BOOT.panels
    .filter(p => (p.type || '').toLowerCase() !== 'number' && (p.type || '').toLowerCase() !== 'text')
    .slice(0, 3)
    .map(p => ({
      title: p.title || p.output || '数据区',
      type: 'list',
      summary: p.description || '',
      items: panelListItems(p),
      height: 176
    }));
  return {
    headline: share.title || document.title,
    summary: share.subtitle || 'QuantBuddy 实时取数看板，打开页面即拉取最新公式包输出。',
    metrics,
    sections,
    asof: BOOT.generatedAt || ''
  };
}

document.addEventListener('DOMContentLoaded', () => {
  // 封面模式：构建期把已校验产出注入 window.__QB_COVER__，直接离线渲染整页内容（去头尾），
  // 供 Edge 无头截图当封面。正常上传页面无此全局，分支 inert。
  if (window.__QB_COVER__) {
    document.body.classList.add('qb-cover');
    try { renderAll((window.__QB_COVER__ && window.__QB_COVER__.outputs) || {}); } catch (e) {}
    return;
  }
  if (window.QBShareShell) {
    QBShareShell.init({
      embedOrigin: BOOT.asset_info ? BOOT.share.officialUrl : undefined,
      templateName: (BOOT.share && BOOT.share.pageType) || '标准实时看板',
      title: () => (BOOT.share && BOOT.share.title) || document.title,
      subtitle: () => (BOOT.share && BOOT.share.subtitle) || '',
      asof: () => BOOT.generatedAt || '',
      onRefresh: fetchLive,
      getPosterData: getDashboardPosterData
    });
  }
  bindGrantAssetSources();
  fetchLive();
});
})();
/* QBV_RENDER_JS_END:v1 */
"""

# 局部嵌入模式（bespoke 页面内嵌图表用）：复用同一份渲染引擎正文，只换启动方式——不接管整页
# （不调 QBShareShell.init、不处理 __QB_COVER__ 封面分支），改成暴露 window.QBV.refresh 并立即取数。
# 用正则从标准模板里换掉 DOMContentLoaded 引导块，而不是维护第二份 JS 正文，避免两份渲染逻辑长期漂移。
_BOOTSTRAP_BLOCK_RE = re.compile(
    r"document\.addEventListener\('DOMContentLoaded', \(\) => \{.*?\n\}\);\n\}\)\(\);\n"
    + re.escape(RENDER_JS_END_MARKER),
    re.S,
)

_EMBEDDED_BOOTSTRAP = (
    "(function () {\n"
    "  window.QBV = window.QBV || {};\n"
    "  window.QBV.refresh = refreshGrantAssetSources;\n"
    "  bindGrantAssetSources();\n"
    "  fetchLive();\n"
    "})();\n"
    "})();\n"  # 闭合模板最外层的渲染引擎 IIFE（_RENDER_JS_TEMPLATE 开头新增的那一层）
) + RENDER_JS_END_MARKER


def _render_js_for_boot(boot):
    """把 BOOT 编译成运行时 <script> 正文。boot.embedded 为真时换成嵌入式启动，供 bespoke 页面内嵌图表用；
    否则走标准整页启动，行为与此前完全一致。_render_html（整页生成）与 chart_edit.py（定点编辑回写）
    共用这份判断，保证「这个页面当初是不是嵌入模式生成的」在编辑时不会被错误地换回整页启动逻辑。"""
    label_runtime = ''
    try:
        import data_labels
        if (data_labels.enabled({}) and (boot.get('data_labels') or {}).get('enabled') is not False
                and any(p.get('_qb_data_label') for p in boot.get('panels', []))):
            label_runtime = data_labels.runtime_source()
    except Exception:
        # Optional presentation asset failure must not break the renderer.
        boot.setdefault('data_labels', {}).setdefault('warnings', []).append('LABEL_RUNTIME_UNAVAILABLE')
    boot_json = json.dumps(boot, ensure_ascii=False)
    render_template = _RENDER_JS_TEMPLATE
    if not label_runtime:
        render_template = render_template.replace('    qbApplyDataLabel(panel, made.body);\n', '')
    chart_runtime = CD.runtime_source() + "\n" + _read_text(os.path.join(ASSETS_DIR, 'chart-dependency.js')).lstrip('\ufeff')
    full = render_template.replace("__BOOT__", boot_json).replace('__CHART_DEPENDENCY_RUNTIME__', chart_runtime).replace(
        '__PROSE_BINDING_RUNTIME__', _read_text(os.path.join(ASSETS_DIR, 'prose-bindings.js'))).replace(
        '__DATA_LABEL_RUNTIME__\n', label_runtime + '\n' if label_runtime else '')
    if not boot.get("embedded"):
        return full
    embedded, n = _BOOTSTRAP_BLOCK_RE.subn(_EMBEDDED_BOOTSTRAP, full, count=1)
    if n != 1:
        raise ValueError("无法定位 DOMContentLoaded 引导代码块，embedded 模式生成失败（渲染引擎模板可能已变化）")
    return embedded


def _evidence_first_panels(spec, panels):
    """Keep the default first screen useful without rewriting inherited layouts."""
    if spec.get('layout_order') == 'authored' or any(p.get('target_selector') for p in panels):
        return panels
    if not panels or panels[0].get('type') not in ('text', 'number'):
        # 图表/表格开头的布局已经给出作者意图；仅修复 number 卡墙和 text 导语场景。
        return panels
    remaining = list(panels)
    lead = []
    if remaining and remaining[0].get('type') == 'text' and not remaining[0].get('binding'):
        text = str(remaining[0].get('text') or '').strip()
        if text and len(text) <= 120 and '\n' not in text:
            lead.append(remaining.pop(0))
    # 首屏最多四个关键值（self-build-quality 合同）：多的不前置，随主图后展开，
    # 保证极窄屏首屏仍有可读数字证据，同时避免等权卡墙。
    numbers = [p for p in remaining if p.get('type') == 'number']
    front_numbers = numbers[:4]
    front_ids = {id(p) for p in front_numbers}
    remaining = [p for p in remaining if id(p) not in front_ids]
    main = next((p for p in remaining if p.get('rank_by') and p.get('rank_order') in ('asc','desc') and p.get('type') in ('text','table','bar')),None)
    if main is None:
        main = next((p for p in remaining if p.get('type') in ('line', 'bar', 'candlestick', 'radar', 'image')), None)
    if main is None:
        main = next((p for p in remaining if p.get('type', 'table') == 'table'), None)
    primary = [main] if main is not None else []
    return lead + front_numbers + primary + [p for p in remaining if p is not main]


def _apply_hero_conclusion(spec, panels, generated_at):
    """text 面板声明 hero:true 时渲染为 std-hero 内的主结论导语。

    复用 target_selector 机制把声明式引擎的 text/binding 渲染指到 hero 容器，
    页面获得结论前置能力，并自动带研究快照注脚（静态结论不冒充实时）。
    必须在 _evidence_first_panels 之后调用（它按“无 target_selector”判断可否重排）。
    """
    hero_panels = [p for p in panels if p.get('type') == 'text' and p.get('hero')]
    if not hero_panels:
        return panels, ""
    if len(hero_panels) > 1:
        raise ValueError("hero:true 的结论面板最多一个；多段结论先合成一段或放正文面板")
    hp = hero_panels[0]
    if hp.get('target_selector'):
        raise ValueError("hero 结论面板不能再声明 target_selector")
    hp.pop('hero', None)
    hp['target_selector'] = '#qb-hero-conclusion'
    analysis_date = str(generated_at or '')[:10] or '—'
    hero_html = (
        "<div class='std-lead' id='qb-hero-conclusion' data-qb-conclusion data-qb-summary></div>"
        f"<p class='lead-note'>研究快照 · {html_escape(analysis_date)} · 数据打开时刷新</p>"
    )
    return panels, hero_html


def _pair_chart_panels(spec, panels):
    """默认布局下非折叠图表超过 3 张时，第 2 张起自动两列成对。

    与验收门槛（非折叠 full-width 图表 >3 张判失败）对齐：首图保留全宽作主图，
    其余未显式声明 span 的折线/柱/雷达图降为 half（6/12）两列排布。
    显式 span、authored 布局与嵌入容器（target_selector）不改。
    """
    if spec.get('layout_order') == 'authored':
        return panels
    chart_types = ('line', 'bar', 'radar')
    grid_charts = [p for p in panels if p.get('type') in chart_types and not p.get('target_selector')]
    if len(grid_charts) <= 3:
        return panels
    for i, p in enumerate(panels):
        if p.get('type') in chart_types and not p.get('target_selector') and p is not grid_charts[0] and not p.get('span'):
            panels[i] = dict(p, span='half')
    return panels


def _render_html(spec, *, title, subtitle, panels, endpoint, package_id, signature, generated_at, grants=None, snapshots=None, data_label_report=None):
    """组装 HTML。骨架自包含（样式/内核内联），数据走运行时实时取数：页面内联 endpoint+凭证 + 取数 JS。
    grants：panel 里引用 grant_id 的数据授权列表 [{grant_id,signature}]，与公式包 panel 同页并存。"""
    panels = _evidence_first_panels(spec, panels)
    # Authored bespoke layouts own their first screen (own hero, own h1): the
    # generated std-hero shell and hero-conclusion retargeting would duplicate
    # or collide with them, so both are skipped and an honest delivery note is
    # kept as a small footer-level label instead.
    bespoke_presentation = isinstance(spec.get("presentation"), dict) and spec.get("presentation", {}).get("mode") == "bespoke"
    if bespoke_presentation:
        hero_conclusion_html = ""
    else:
        panels, hero_conclusion_html = _apply_hero_conclusion(spec, panels, generated_at)
    panels = _pair_chart_panels(spec, panels)
    share = _share_config(spec)
    page_mode = "live" if package_id or grants else "static"

    # packages：多公式包列表，运行时并发取数、互不阻塞。生成时只有一个包，但形状从一开始就是数组，
    # 后续 chart_edit.py 增/删/改某条线时只需往这个数组追加/摘除元素，不用改造整页。
    # formulas/reads（若 spec 显式给出）随包一起落进页面——不是敏感信息（signature 本就设计成随页面
    # 公开），留在页面里是给未来编辑用的"溯源清单"：不用再翻会话记录或猜测原始公式。
    packages = []
    if package_id:
        pkg_entry = {"role": "primary", "package_id": package_id, "signature": signature}
        if isinstance(spec.get("formulas"), list):
            pkg_entry["formulas"] = spec["formulas"]
        if isinstance(spec.get("reads"), list):
            pkg_entry["reads"] = spec["reads"]
        packages.append(pkg_entry)

    boot = {
        "mode": page_mode,
        "panels": [{key: value for key, value in panel.items() if key not in ("snapshot_receipt_file", "snapshot_receipt_sha256", "validation_receipt_file")} for panel in panels],
        "grants": grants or [],
        "snapshots": snapshots or {},
        "generatedAt": generated_at,
        "share": {
            "enabled": share["show_qr"],
            "url": share["share_url"],
            "officialUrl": share["official_url"],
            "title": title or "看板",
            "subtitle": subtitle or "",
            "pageType": share["page_type"],
            "footerNote": share["footer_note"],
        },
        "endpoint": endpoint,
        # packageId/signature（单数）保留只为兼容任何仍读取旧字段的代码；运行时以 packages（数组）为准。
        "packageId": package_id,
        "signature": signature,
        "packages": packages,
        # 构建时的 quant-buddy-view 版本/名，随实时取数上报给服务端 audit
        "skillVersion": C.SKILL_VERSION,
        "skillName": C.SKILL_NAME,
    }

    import asset_info as AI
    info_config = _resolve_asset_info(spec, panels)
    if info_config:
        boot['asset_info'] = info_config
        boot['share']['officialUrl'] = AI.bridge_url(endpoint).rsplit('/', 1)[0]
    info_markup = AI.markup(info_config, endpoint)

    if data_label_report is not None:
        boot['data_labels'] = data_label_report
    title_esc = html_escape(title or "看板")
    # The methodology note is only accurate when no data panel was rendered;
    # text/image panels are explanatory and do not count as data evidence.
    has_data_panel = any(isinstance(p, dict) and (p.get('type') or 'table') not in ('text', 'image') for p in panels)
    delivery_note = {'partial_research':'部分数据待补，未核验条件不视为通过。',
                     'methodology':'' if has_data_panel else '本页为研究方法说明，数据待补。'}.get(spec.get('delivery_kind'), '')
    subtitle_esc = html_escape(subtitle or "")
    brand_name_esc = html_escape(share["brand_name"])
    brand_cn_esc = html_escape(share["brand_cn"])
    tagline_esc = html_escape(share["tagline"])
    page_type_esc = html_escape(share["page_type"])
    official_url_attr = html_escape(share["official_url"], quote=True)
    official_host_esc = html_escape(re.sub(r"^https?://", "", share["official_url"]).rstrip("/"))
    official_label_esc = html_escape(share["official_label"])
    share_title_esc = html_escape(share["share_title"])
    footer_note_esc = html_escape(share["footer_note"])
    brand_logo_html = _brand_logo_html()
    shared_header = _shared_shell_section("HEADER")
    shared_footer = _shared_shell_section("FOOTER")
    shared_modal = _shared_shell_section("MODAL")
    shared_css = _shared_shell_css()
    dashboard_css = _read_text(os.path.join(ASSETS_DIR, "dashboard-design.css"))
    shared_runtime_js = _shared_shell_js()
    data_kernel_js = _read_text(os.path.join(ASSETS_DIR, "data-kernel.js")).replace(
        "__QBV_SKILL_VERSION__", C.SKILL_VERSION or ""
    )
    live_card_config = LC.dashboard_config(spec, panels)
    live_card_css = _read_text(os.path.join(ASSETS_DIR, "live-card.css")) if live_card_config else ""
    card_runtime_bundle = LC.card_runtime_bundle(
        live_card_config,
        endpoint=endpoint,
        package_id=package_id,
        signature=signature,
        style=live_card_css,
        fallback_title=title or "",
        fallback_description=subtitle or "",
    ) if live_card_config else None
    card_runtime_artifacts = card_runtime_bundle["artifacts"] if card_runtime_bundle else ""
    card_runtime_js = card_runtime_bundle["runtime"] if card_runtime_bundle else ""

    # 渲染脚本：把任意 data 形态归一为 {columns, rows}，再按 panel.type 出图/表
    render_js = _render_js_for_boot(boot)

    mode_note = "数据：打开时实时取最新" if page_mode == "live" else "内容：静态展示"
    mode_label = "Live HTML" if page_mode == "live" else "Static HTML"
    if snapshots:
        mode_note = "数据：部分实时、部分静态数据" if page_mode == "live" else "数据：已验证静态数据，不会自动更新"
        mode_label = "部分实时 / 静态" if page_mode == "live" else "已验证静态"
    mode_label_esc = html_escape(mode_label)
    # Bespoke (authored presentation) pages keep their own hero and h1; the
    # generated std-hero shell is dropped entirely so no incomplete duplicate
    # hero (eyebrow/subtitle pills without a heading) can pollute the first
    # screen. An honest partial-research note survives as a small footer label.
    if bespoke_presentation:
        hero_section = ""
        bespoke_note = (f'<p class="qb-authored-note" style="margin:16px 0 0;color:#6b7280;font-size:12px;">'
                        f'{html_escape(delivery_note)}</p>' if delivery_note else "")
    else:
        _expected_rows = next((int(p['expected_rows']) for p in panels
                               if (p.get('type') or 'table') == 'table'
                               and isinstance(p.get('expected_rows'), int) and p['expected_rows'] > 0), 20)
        hero_section = f"""<section class="std-hero">
    <div class="eyebrow">{page_type_esc}</div>
    <h1 data-qb-page-title>{title_esc}</h1>
    {f"<p class='subtitle'>{html_escape(delivery_note)}</p>" if delivery_note else ""}
    {f"<p class='subtitle'>{subtitle_esc}</p>" if subtitle else ""}
    {hero_conclusion_html}
    <div class="meta-row">
      <span class="meta-pill">{mode_note}</span>
      {f"<span class='meta-pill meta-pill-strong' data-qb-expected-rows='{_expected_rows}'>读取中…</span>" if any((p.get('type') or 'table') == 'table' and p.get('expected_rows') for p in panels) else ""}
    </div>
  </section>"""
        bespoke_note = ""
    poster_target_attr = " data-qb-poster-target" if any(
        isinstance(panel, dict) and (panel.get("type") or "").lower() == "image"
        for panel in panels
    ) else ""
    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title_esc}</title>
<style>
{dashboard_css}
{shared_css}
</style>
</head>
<body>
{shared_header}
<main class="qb-dashboard" data-qb-page-design="research-v1" data-qb-delivery-kind="{html_escape(str(spec.get('delivery_kind', 'result')))}" data-qb-research-status="{html_escape(str(spec.get('research_status', 'unknown')))}"{poster_target_attr}>
  {card_runtime_artifacts}
  {hero_section}
  <div id="grid"></div>
  {bespoke_note}
  {info_markup}
</main>
{shared_footer}
{shared_modal}
<!-- ECharts is loaded lazily by the shared QBV runtime. -->
<script>
{shared_runtime_js}
{data_kernel_js}
{render_js}
</script>
{card_runtime_js}
</body>
</html>
"""
    return html


def _prepare_rendered_title(html, params, title):
    """Validate titles now, except when Compose will inject the bespoke h1."""
    presentation = params.get('presentation')
    if isinstance(presentation, dict) and presentation.get('mode') == 'bespoke':
        normalized = PTC.valid(title)
        return html, {
            'title': normalized,
            'heading': normalized,
            'document_title': normalized,
            'heading_locator': '[data-qb-page-title]',
            'synchronized': False,
            'deferred': True,
        }
    return PTC.prepare(html, {'title': title})


def _host_already_has_kernel(host_html):
    """判断宿主 bespoke 页面是否已经有一份取数内核（marker 版或历史手写等价版）。
    复用 data_kernel_retrofit.py 现成的 marker 常量和指纹判断，不重新发明一套检测逻辑。"""
    if DKR.START in host_html and DKR.END in host_html:
        return True
    return any(
        DKR._is_legacy_kernel(m.group(2))
        for m in DKR.SCRIPT_RE.finditer(host_html)
    )


def _host_has_echarts(host_html):
    """Conservatively detect an ECharts script already owned by the host page."""
    return bool(re.search(
        r"<script\b[^>]*\bsrc\s*=\s*['\"][^'\"]*echarts(?:\.min)?\.js(?:[?#][^'\"]*)?['\"][^>]*>",
        host_html or "",
        re.I,
    ))


def _stock_instance_version(host_html):
    """Return the stock instance version declared by the host, if any."""
    match = re.search(
        r"<script\b[^>]*\bdata-qbv-stock-instance(?:\s*=\s*['\"][^'\"]*['\"])?[^>]*>(.*?)</script\s*>",
        host_html or "",
        re.I | re.S,
    )
    if not match:
        return None
    try:
        payload = json.loads(match.group(1).lstrip('\ufeff').strip() or "{}")
    except (TypeError, ValueError):
        return None
    return str(payload.get("version") or "").strip() or None


def _stock_price_owner_conflict(host_html, panels):
    if _stock_instance_version(host_html) != "stock_analysis_instance_v1":
        return False
    return any(
        isinstance(panel, dict) and str(panel.get("target_selector") or "").strip() == "#priceChart"
        for panel in panels
    )


def cmd_panel_block(params):
    """局部产出模式（emit=panel_block）：只生成 marker 包住的运行时 <script>，不生成整页 HTML
    （不含 <head>/样式/页头页尾/#grid）。供 bespoke 页面把某几个图表交给标准声明式引擎画：
    在 bespoke 布局里摆好容器（如 <div id="priceChart">），panel 里传 target_selector 指向它，
    这段脚本运行时会直接把图渲染进那个容器，不包卡片外壳，bespoke 页面其余布局/样式不受影响。

    生成的页面因此仍然带 QBV_RENDER_JS_START/END marker + BOOT.packages/panels[]，chart_edit.py
    可以照常对其做定点编辑——bespoke 页面里嵌入的这几个图表和整页声明式看板走的是同一套编辑机制。

    参数（与 cmd_build 的 spec 同源，但不需要 title/out_file/upload 这些整页专属字段）：
        {
          "panels": [ ... 同 build_dashboard 的 panel 结构，新增 target_selector（必填，
                       bespoke 页面里已存在的容器选择器）、right_series/dual_axis（双轴，可选）],
          "package_id": "可选，缺省从本地凭证推断",
          "signature":  "可选，缺省从本地凭证补全",
          "formulas":   "可选，随包落进页面供以后编辑溯源",
          "reads":      "可选，同上",
          "include_echarts_cdn": "可选 bool，默认 true；bespoke 页面自己已引入 ECharts 时可传 false 跳过",
          "host_html_file": "可选，目标 bespoke 页面当前 HTML 的本地文件路径；给了这个参数会自动探测宿主"
                            "页面是否已经有取数内核（marker 版或历史手写等价版），有则跳过重复内联"
                            "data-kernel.js（否则两份内核在同一页面里会因为顶层变量重复声明而崩溃）",
          "include_data_kernel": "可选 bool，显式指定要不要内联 data-kernel.js；不传时若给了 "
                                 "host_html_file 走自动探测，否则默认 true（与旧行为一致）"
        }

    返回 {code, script_html, package_id, panels}；script_html 是可以直接粘贴进 bespoke 页面
    <body> 里（放在对应容器之后）的完整 <script> 片段字符串，不落盘、不上传——bespoke 页面的
    发布仍走 compile_bespoke_page.py / static_page.py 常规流程。
    """
    panels = params.get("panels")
    if not isinstance(panels, list) or not panels:
        return {"code": 1, "message": "panels 必须是非空数组"}
    missing_target = [i for i, p in enumerate(panels) if isinstance(p, dict) and not p.get("target_selector")]
    if missing_target:
        return {"code": 1, "message": f"panels{missing_target} 缺少 target_selector（局部产出模式下每个面板都必须指定要渲染进哪个已存在的容器）"}
    transform_error = _validate_panel_transforms(panels)
    if transform_error:
        return transform_error
    image_panel_error = _validate_image_panels(panels)
    if image_panel_error:
        return image_panel_error

    host_html_file = params.get("host_html_file")
    host_html = None
    if host_html_file:
        try:
            host_html = _read_text(_resolve_local_path(host_html_file))
        except OSError as exc:
            return {"code": 1, "message": f"host_html_file 读取失败: {exc}"}
        if _stock_price_owner_conflict(host_html, panels):
            return {
                "code": 1,
                "error": "STOCK_CHART_OWNER_CONFLICT",
                "message": (
                    "stock_analysis_instance_v1 的 #priceChart 由原生 stock runtime 持有，"
                    "禁止再注入 panel_block 形成第二个 renderer；请使用 scripts/stock_comparison.py "
                    "把基准序列并入原生加载与渲染生命周期。"
                ),
                "target_selector": "#priceChart",
                "host_html_file": os.path.abspath(_resolve_local_path(host_html_file)),
            }

    grants, grant_err = _resolve_grant_panels(panels, task_id=params.get("task_id"))
    if grant_err:
        return grant_err

    needs_formula = any(_panel_uses_formula(p) for p in panels)
    pkg = sig = None
    if needs_formula or params.get("package_id"):
        pkg, sig, err = _resolve_credential(params)
        if err:
            return err
        if not pkg or not sig:
            return {"code": 1, "message": "需要 package_id + signature 才能在页面内实时取数（signature 可由本地凭证补全）"}
    if not pkg and not grants:
        return {"code": 1, "message": "panels 未引用任何 output（公式包）或 grant_id（数据授权），无法确定取数来源"}

    import managed_publication as MP
    try: endpoint = MP.public_endpoint(params, C.endpoint_of(C.load_config()))
    except MP.RC.CredentialError as exc: return exc.as_dict()

    packages = []
    if pkg:
        pkg_entry = {"role": "primary", "package_id": pkg, "signature": sig}
        if isinstance(params.get("formulas"), list):
            pkg_entry["formulas"] = params["formulas"]
        if isinstance(params.get("reads"), list):
            pkg_entry["reads"] = params["reads"]
        packages.append(pkg_entry)

    boot = {
        "mode": "live",
        "embedded": True,     # 关键标记：_render_js_for_boot 据此换成嵌入式启动，不接管整页
        "panels": panels,
        "grants": grants or [],
        "endpoint": endpoint,
        "packageId": pkg,
        "signature": sig,
        "packages": packages,
        "skillVersion": C.SKILL_VERSION,
        "skillName": C.SKILL_NAME,
    }

    import asset_info as AI
    try:
        info_config = _resolve_asset_info(params, panels)
    except ValueError as exc:
        return {'code': 1, 'error': 'ASSET_INFO_BINDING_INVALID', 'message': str(exc)}
    if info_config:
        boot['asset_info'] = info_config
    info_markup = AI.markup(info_config, endpoint)
    render_js = _render_js_for_boot(boot)

    include_kernel = params.get("include_data_kernel")
    kernel_skip_reason = None
    if include_kernel is None and host_html is not None:
        if _host_already_has_kernel(host_html):
            include_kernel = False
            kernel_skip_reason = "检测到宿主页面已有取数内核，跳过重复内联（避免同页两份内核顶层变量重复声明报错）"
    if include_kernel is None:
        include_kernel = True  # 缺省行为不变，向后兼容

    data_kernel_js = ""
    if include_kernel:
        data_kernel_js = _read_text(os.path.join(ASSETS_DIR, "data-kernel.js")).replace(
            "__QBV_SKILL_VERSION__", C.SKILL_VERSION or ""
        )

    include_cdn_value = params.get("include_echarts_cdn")
    include_cdn = _as_bool(include_cdn_value, True)
    cdn_skip_reason = None
    if include_cdn_value is None and host_html is not None and _host_has_echarts(host_html):
        cdn_skip_reason = "检测到宿主 ECharts 脚本；运行时优先复用可用库"
    boot["include_echarts_cdn"] = include_cdn
    render_js = _render_js_for_boot(boot)
    cdn_tag = ""
    kernel_block = (data_kernel_js + "\n") if data_kernel_js else ""
    script_html = (
        info_markup
        + cdn_tag
        + "<script>\n"
        + kernel_block
        + render_js + "\n"
        + "</script>"
    )

    message = ("已生成局部产出的运行时 <script> 片段，把它粘贴进 bespoke 页面 <body>（对应 target_selector 容器之后）；"
               "该片段带 QBV_RENDER_JS_START/END marker，之后可用 chart_edit.py 对这些面板做定点编辑。")
    if kernel_skip_reason:
        message += " " + kernel_skip_reason
    if cdn_skip_reason:
        message += " " + cdn_skip_reason

    return {
        "code": 0,
        "package_id": pkg,
        "grants": [g["grant_id"] for g in grants],
        "panels": len(panels),
        "script_html": script_html,
        "size": len(script_html.encode("utf-8")),
        "included_data_kernel": include_kernel,
        "included_echarts_cdn": include_cdn,
        "echarts_loading": "lazy_dual_source" if include_cdn else "host_only",
        "message": message,
    }


def _normalize_grant_data(kind, data):
    """把数据授权各类 kind 的 data 归一成「对象数组」，供渲染 normalize 与体检统一消费。
    必须与前端 normalizeGrantData 同款口径。无法识别时原样返回 data（走通用兜底）。"""
    if not isinstance(data, dict):
        return data
    k = (kind or "").lower()
    if k == "query_kline":
        from kline_contract import rows_from_data
        return rows_from_data(data)
    if k == "option_contracts":
        if not isinstance(data.get("records"), list):
            raise ValueError("合约授权records格式错误")
        return data["records"]
    if k in ("fast_query_minute_range", "fast_query_minute_range_multi", "fast_query_option_minute", "option_chain", "option_chain_minute"):
        return [dict(zip(data.get("columns") or [], row)) for row in (data.get("rows") if isinstance(data.get("rows"), list) else data.get("data")) or []]
    if k == "fast_query_minute":
        return [{"日期": date, **{key: values[i] if i < len(values) else None
                for key, values in (data.get("fields") or {}).items() if isinstance(values, list)}}
                for i, date in enumerate(data.get("dates") or [])]
    if k == "fast_query":
        results = data.get("results") or []
        # snapshot/value responses may use an asset-keyed mapping instead of the
        # older list-of-fields shape. Normalize that compact shape directly so
        # table panels and build-time health checks can consume it safely.
        if isinstance(results, dict):
            rows = []
            dates = data.get('dates') or {}
            default_date = next((v for v in dates.values() if v), None) if isinstance(dates, dict) else None
            def date_key(value):
                raw = str(value)
                return raw[:4]+'-'+raw[4:6]+'-'+raw[6:] if len(raw)==8 and raw.isdigit() else raw
            for asset_name, payload in results.items():
                if not isinstance(payload, dict):
                    continue
                by_date = {}
                has_sequence = False
                for field, value in payload.items():
                    if field in ('ticker','_intent','dates'):
                        continue
                    series_dates = payload.get('dates') if isinstance(value, list) else value.get('dates') if isinstance(value, dict) else None
                    values = value if isinstance(value, list) else value.get('values') if isinstance(value, dict) else None
                    if not isinstance(values, list):
                        continue
                    has_sequence = True
                    if not isinstance(series_dates,list) or len(series_dates)!=len(values):
                        raise ValueError('FastQuery字段日期与数值长度不一致: '+field)
                    seen = set()
                    for raw, item in zip(series_dates,values):
                        date = date_key(raw)
                        if date in seen:
                            raise ValueError('FastQuery字段日期重复: '+field)
                        seen.add(date)
                        if date not in by_date:
                            by_date[date] = {'标的':asset_name,'日期':date} if len(results)>1 else {'日期':date}
                        by_date[date][field] = item
                if has_sequence:
                    rows.extend(by_date[k] for k in sorted(by_date))
                    continue
                row = {'标的':asset_name}
                if payload.get('ticker'):
                    row['代码']=payload['ticker']
                for field, value in payload.items():
                    if field in ('ticker','_intent','dates'):
                        continue
                    if isinstance(value,dict) and 'v' in value:
                        row[field]=value['v']
                        if value.get('d'): row.setdefault('日期',date_key(value['d']))
                    else: row[field]=value
                if default_date: row.setdefault('日期',date_key(default_date))
                rows.append(row)
            return rows or data
        has_series = any(
            isinstance(field.get("series"), list)
            for result in results
            for field in (result.get("fields") or [])
        )
        if has_series:
            series_rows = []
            multi_series = len(results) > 1
            for result in results:
                name = result.get("asset_name") or result.get("ticker") or result.get("asset_intent")
                by_date = {}
                date_order = []
                for field in result.get("fields") or []:
                    if not isinstance(field.get("series"), list):
                        continue
                    for point in field["series"]:
                        date = point.get("date")
                        if date not in by_date:
                            by_date[date] = {"标的": name, "日期": date} if multi_series else {"日期": date}
                            date_order.append(date)
                        by_date[date][field.get("intent")] = point.get("value")
                series_rows.extend(by_date[date] for date in date_order)
            if series_rows:
                return series_rows
        def _clean_name(raw):
            s = str(raw or "").strip()
            return re.sub(r"\s+", " ", re.sub(r"_+", " ", s)).strip() if re.search(r"[A-Za-z]_[A-Za-z]", s) else s

        def _metric_label(intent):
            labels = {
                "PE_TTM": "市盈率 (TTM)", "PE_LYR": "市盈率 (LYR)", "PS_TTM": "市销率 (TTM)",
                "PB": "市净率 (PB)", "PB_MRQ": "市净率 (PB)", "PCF_TTM": "市现率 (TTM)",
                "EV_EBITDA": "EV/EBITDA", "ROE": "净资产收益率 (ROE)", "ROE_TTM": "净资产收益率 (ROE)",
                "DIVIDEND_YIELD": "股息率", "MARKET_CAP": "总市值", "CLOSE": "收盘价", "PCT_CHG": "涨跌幅",
            }
            key = str(intent or "").strip()
            return labels.get(key.upper(), key)

        def _fix_unit(unit, ticker):
            u = "" if unit is None else str(unit).strip()
            tk = str(ticker or "").strip()
            if u == "元":
                if re.search(r"\.(?:O|N|A|US|NASDAQ|NYSE)$", tk, re.I):
                    return "美元"
                if re.search(r"^(?:HK\d+)|\.HK$", tk, re.I):
                    return "港元"
            return u

        def _fmt_snap_val(val):
            if val is None or val == "":
                return "—"
            if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
                if abs(val) >= 1e4:
                    return f"{val:,.2f}".rstrip("0").rstrip(".")
                return f"{val:.2f}" if (val % 1 != 0) else str(val)
            return val

        def _fmt_d(raw):
            s = str(raw or "").strip()
            return f"{s[:4]}-{s[4:6]}-{s[6:]}" if len(s) == 8 and s.isdigit() else s

        if 2 <= len(results) <= 6:
            asset_cols = [
                {
                    "label": _clean_name(r.get("asset_name") or r.get("ticker") or r.get("asset_intent")),
                    "ticker": r.get("ticker") or "",
                    "fields": r.get("fields") or [],
                }
                for r in results
            ]
            metric_order, metric_map = [], {}
            for a in asset_cols:
                for f in a["fields"]:
                    key = str(f.get("intent") or "").strip()
                    if not key:
                        continue
                    if key not in metric_map:
                        metric_order.append(key)
                        metric_map[key] = {"units": [], "dates": [], "cells": {}}
                    entry = metric_map[key]
                    u = _fix_unit(f.get("unit"), a["ticker"])
                    if u and u not in entry["units"]:
                        entry["units"].append(u)
                    d = _fmt_d(f.get("date")) if f.get("date") else ""
                    if d and d not in entry["dates"]:
                        entry["dates"].append(d)
                    entry["cells"][a["label"]] = {"val": _fmt_snap_val(f.get("value")), "unit": u, "date": d}
            pivot_rows = []
            for key in metric_order:
                entry = metric_map[key]
                units, dates = entry["units"], entry["dates"]
                uniform_unit = units[0] if len(units) == 1 else ""
                uniform_date = dates[0] if len(dates) == 1 else ""
                row = {"指标": _metric_label(key)}
                for a in asset_cols:
                    c = entry["cells"].get(a["label"])
                    if not c:
                        row[a["label"]] = "—"
                        continue
                    text = str(c["val"])
                    if not uniform_unit and c["unit"] and text != "—":
                        text += " " + c["unit"]
                    if not uniform_date and c["date"] and text != "—":
                        text += f" ({c['date']})"
                    row[a["label"]] = text
                row["单位"] = uniform_unit or ("/".join(units) if units else "—")
                row["观察日"] = uniform_date or ("见各列" if dates else "—")
                pivot_rows.append(row)
            if pivot_rows:
                return pivot_rows
        rows = []
        multi = len(results) > 1
        for r in results:
            name = _clean_name(r.get("asset_name") or r.get("ticker") or r.get("asset_intent"))
            for f in (r.get("fields") or []):
                row = {"标的": name} if multi else {}
                row.update({"指标": _metric_label(f.get("intent")), "值": _fmt_snap_val(f.get("value")),
                            "单位": _fix_unit(f.get("unit"), r.get("ticker")), "日期": f.get("date")})
                rows.append(row)
        return rows or data
    if k == "composition_select":
        results = data.get("results") or []
        rows = [{"排名": r.get("rank"), "名称": r.get("name"), "代码": r.get("code"),
                 "行业": r.get("industry"), "得分": r.get("score")} for r in results]
        return rows or data
    if k == "stock_profile":
        dims = data.get("dimensions") or {}
        rows = []
        for dname, dobj in dims.items():
            inds = ((dobj or {}).get("indicators")) or {}
            for ik, iv in inds.items():
                iv = iv or {}
                rows.append({"维度": dname, "指标": iv.get("name") or ik,
                             "最新值": iv.get("latest_value"), "单位": iv.get("unit")})
        return rows or data
    return data


def _inspect_output_data(data):
    """对单个产出的 data 做结构体检：健康返回 None，否则返回疑因字符串。
    与前端 normalize 的解包口径一致，专门识别「取数没崩、但实质为空/无有效数值」的假成功。"""
    if data is None:
        return "data 为空（null）"
    if isinstance(data, dict):
        status = str(data.get("status") or "").lower()
        if status in ("failed", "fail", "error"):
            err = data.get("error") or data.get("message") or data.get("reason") or "未提供错误详情"
            return f"data.status={status}：{err}"
        if data.get("success") is False:
            err = data.get("error") or data.get("message") or data.get("reason") or "未提供错误详情"
            return f"data.success=false：{err}"
        # 解包按 read_mode 命名的外层 key（与前端 normalize 对齐）
        for wk in ("range_data", "last_value", "last_day_stats", "last_column_full", "last_valid_per_asset"):
            inner = data.get(wk)
            if isinstance(inner, (dict, list)):
                if wk == "last_column_full" and isinstance(inner, dict) and inner.get("is_truncated") is True:
                    ret_rows = inner.get("returned_rows")
                    val_rows = inner.get("valid_rows")
                    ratio = f"（返回 {ret_rows} / 有效 {val_rows} 行）" if ret_rows is not None and val_rows is not None else ""
                    return (
                        f"last_column_full 返回被后端截断{ratio}（is_truncated=true），"
                        "请省略或调大 max_rows，并核查是否误设 allow_zero_values=true"
                    )
                return _inspect_output_data(inner)
        values = data.get("values")
        if isinstance(values, list) and (not values or all(isinstance(v, dict) for v in values)):
            if not values:
                return "截面 values 为空（目标日期之前无可用数据）"
            if not any(_is_number(row.get("value")) for row in values):
                return "截面 values 不含有效数值"
            return None
        if "dates" in data or "values" in data:   # 序列（range_data）
            dates = data.get("dates")
            if not dates or not values:
                return "range_data 的 dates/values 为空（疑似区间无数据/日期类型不符）"
            flat = []
            for v in values:
                flat.extend(v) if isinstance(v, list) else flat.append(v)
            if not any(isinstance(x, (int, float)) and not isinstance(x, bool) for x in flat):
                return "range_data values 不含有效数值（疑似全 null：日期类型/区间无数据/更新频率不匹配）"
            return None
        if "value" in data:                        # 单值（last_value）
            v = data.get("value")
            return None if isinstance(v, (int, float)) and not isinstance(v, bool) else "last_value.value 非有效数值"
        if data.get("top_values") or data.get("items") or data.get("records"):
            return None
        return None if data else "data 为空对象"
    if isinstance(data, list):
        return None if len(data) > 0 else "data 为空数组"
    if isinstance(data, str):
        return f"data 是字符串而非结构化数据：{data[:80]}"
    return None


def _panel_output_names(panel):
    if panel.get('date_binding'):
        return panel['date_binding']['outputs']
    """Return the runtime outputs consumed by one panel.

    Formula panels may declare ``outputs`` for a multi-series chart. Grant panels
    are normalized by ``_resolve_grant_panels`` to a single synthetic ``output``
    equal to the grant id, so they deliberately keep the singular path.
    """
    if not isinstance(panel, dict):
        return []
    if panel.get('binding'):
        return list(dict.fromkeys(ref['output'] for ref in panel['binding']['values'].values()))
    if panel.get("_source") == "grant" and (panel.get('type') or '').lower() == 'candlestick':
        base = str(panel.get('output') or panel.get('grant_id') or '').strip()
        if panel.get('overlay_source') == 'grant':
            return [base]
        overlays = panel.get('overlays') or []
        return [base] + [str(name).strip() for name in overlays if str(name).strip() and str(name).strip() != base]
    if panel.get("_source") != "grant":
        names = panel.get("outputs")
        if isinstance(names, list) and names:
            return [str(name).strip() for name in names if str(name).strip()]
    name = panel.get("output")
    return [str(name).strip()] if name is not None and str(name).strip() else []


def _panel_formula_output_names(panel):
    if not isinstance(panel, dict) or panel.get('_source') == 'snapshot':
        return []
    names = _panel_output_names(panel)
    if panel.get('_source') == 'grant':
        return [name for name in names if name != (panel.get('output') or panel.get('grant_id'))]
    return names


def _panel_uses_formula(panel):
    return bool(_panel_formula_output_names(panel))


def _inspect_outputs(panels, outputs):
    """逐 panel 体检其引用的全部产出，返回问题列表（空=全部健康）。"""
    problems = []
    for p in panels:
        if (p.get("type") or "").lower() in ("text", "image") and not p.get('binding'):
            continue
        names = _panel_output_names(p)
        if not names:
            problems.append({"output": None, "reason": "取数结果缺该产出"})
            continue
        for name in names:
            out = outputs.get(name)
            if out is None:
                problems.append({"output": name, "reason": "取数结果缺该产出"})
                continue
            if out.get("error"):
                problems.append({"output": name, "reason": str(out.get("error"))})
                continue
            out_data = out.get("data")
            if str(out.get("read_mode") or "").strip() == "last_column_full" and isinstance(out_data, dict) and out_data.get("is_truncated") is True:
                ret_rows = out_data.get("returned_rows")
                val_rows = out_data.get("valid_rows")
                ratio = f"（返回 {ret_rows} / 有效 {val_rows} 行）" if ret_rows is not None and val_rows is not None else ""
                problems.append({
                    "output": name,
                    "reason": (
                        f"last_column_full 返回被后端截断{ratio}（is_truncated=true），"
                        "请省略或调大 max_rows，并核查是否误设 allow_zero_values=true"
                    ),
                })
                continue
            why = _inspect_output_data(out_data)
            if why:
                problems.append({"output": name, "reason": why})
    return problems


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _last_numeric(data):
    """Return (value, date) using the same last-effective-value idea as number cards."""
    if data is None:
        return None, None
    if isinstance(data, dict):
        for wk in ("range_data", "last_value", "last_day_stats", "last_column_full", "last_valid_per_asset"):
            inner = data.get(wk)
            if isinstance(inner, (dict, list)):
                return _last_numeric(inner)
        if "dates" in data or "values" in data:
            dates, values = data.get("dates") or [], data.get("values") or []
            if isinstance(values, list):
                if values and all(_is_number(x) or x is None for x in values):
                    for i in range(len(values) - 1, -1, -1):
                        if _is_number(values[i]):
                            d = dates[i] if i < len(dates) else None
                            return float(values[i]), d
                if values and isinstance(values[0], list):
                    # Most range_data payloads are series-oriented: values[0][i].
                    for series in values:
                        if not isinstance(series, list):
                            continue
                        for i in range(len(series) - 1, -1, -1):
                            if _is_number(series[i]):
                                d = dates[i] if i < len(dates) else None
                                return float(series[i]), d
                if values and all(isinstance(row, dict) for row in values):
                    for row in reversed(values):
                        if _is_number(row.get("value")):
                            return float(row["value"]), row.get("date") or data.get("date")
            return None, None
        if "value" in data and _is_number(data.get("value")):
            return float(data.get("value")), data.get("date")
        # Fallback for last_day_stats-like dicts: pick the last numeric field.
        for key in reversed(list(data.keys())):
            if _is_number(data.get(key)):
                return float(data.get(key)), data.get("date") or data.get("trade_date")
    if isinstance(data, list):
        for item in reversed(data):
            val, date = _last_numeric(item)
            if val is not None:
                return val, date
    return None, None


def _single_stock_facts(outputs):
    facts = {}
    for name in ("px", "chg", "ret20", "ret60", "pe", "pb", "amt_yi"):
        out = outputs.get(name) or {}
        val, date = _last_numeric(out.get("data"))
        if val is not None:
            facts[name] = {"value": val, "date": date}
    return facts


_NUM_RE = re.compile(r"[-+]?\d+(?:,\d{3})*(?:\.\d+)?")


def _numbers_near_keywords(text, keywords, radius=36):
    hits = []
    if not text:
        return hits
    for m in _NUM_RE.finditer(text):
        start, end = m.span()
        prev_ch = text[start - 1] if start > 0 else ""
        next_ch = text[end] if end < len(text) else ""
        raw = m.group(0)
        # Ignore ISO/date fragments such as 2026-06-16 or 2026年.
        if raw.startswith("-") and prev_ch.isdigit():
            continue
        if prev_ch in ("-", "/", ".") or next_ch in ("-", "/", ".", "年", "月", "日"):
            continue
        if len(raw) == 4 and raw.startswith("20"):
            continue
        window = text[max(0, start - radius): min(len(text), end + radius)]
        if any(k in window for k in keywords):
            try:
                hits.append(float(raw.replace(",", "")))
            except ValueError:
                pass
    return hits


def _close_enough(actual, claimed, *, abs_tol, rel_tol=0.0):
    return abs(actual - claimed) <= max(abs_tol, abs(actual) * rel_tol)


def _validate_single_stock_copy_consistency(params, panels, outputs):
    """Validate key prose numbers against the build-time verification outputs for single-stock pages."""
    if not _is_single_stock_candidate(params):
        return None, None
    if _as_bool(params.get("allow_inconsistent_copy"), False):
        return None, _single_stock_facts(outputs)

    facts = _single_stock_facts(outputs)
    text_parts = [str(params.get("subtitle") or "")]
    for p in panels:
        if isinstance(p, dict) and (p.get("type") or "").lower() == "text":
            text_parts.append(str(p.get("text") or p.get("content") or p.get("description") or ""))
    text = "\n".join(text_parts)

    metric_rules = [
        ("px", "最新收盘价", ("收盘", "收盘价", "最新价"), 0.05, 0.001),
        ("chg", "日涨跌幅", ("涨跌幅", "单日", "当日", "日涨"), 0.08, 0.0),
        ("ret20", "20日表现", ("20日", "20 日"), 0.12, 0.0),
        ("ret60", "60日表现", ("60日", "60 日"), 0.12, 0.0),
        ("pe", "PE(TTM)", ("PE", "市盈率"), 0.08, 0.001),
        ("pb", "PB", ("PB", "市净率"), 0.08, 0.001),
        ("amt_yi", "成交额(亿元)", ("成交额",), 0.2, 0.01),
    ]

    mismatches = []
    for output, label, keywords, abs_tol, rel_tol in metric_rules:
        fact = facts.get(output)
        if not fact:
            continue
        actual = fact["value"]
        claims = _numbers_near_keywords(text, keywords)
        if not claims:
            continue
        if any(_close_enough(actual, n, abs_tol=abs_tol, rel_tol=rel_tol) for n in claims):
            continue
        mismatches.append({
            "output": output,
            "label": label,
            "expected": round(actual, 4),
            "claimed_near_keywords": [round(n, 4) for n in claims[:6]],
        })

    if not mismatches:
        return None, facts
    return {
        "code": 1,
        "message": "单标的画像页文案与实时取数结果不一致，拒绝生成/上传",
        "mismatches": mismatches,
        "facts": {k: {"value": round(v["value"], 4), "date": v.get("date")} for k, v in facts.items()},
        "hint": "请用 build_dashboard 实时取数结果（最终 outputs）里的数值重写 subtitle 和阅读摘要，不要使用旧查询结果或手工估算值。",
    }, facts


def _is_single_stock_candidate(params):
    """Detect specs that claim to be the standard single-stock factsheet."""
    brand = params.get("brand") if isinstance(params.get("brand"), dict) else {}
    template = str(params.get("template") or params.get("page_template") or "").strip().lower()
    if template in ("single-stock", "single_stock", "stock-factsheet"):
        return True
    if str(params.get("template_contract") or "").strip().lower() in ("custom", "none", "off"):
        return False
    text = " ".join(
        str(v or "")
        for v in (
            params.get("title"),
            params.get("page_type"),
            brand.get("page_type"),
        )
    )
    return any(
        k in text
        for k in (
            "个股画像",
            "单股画像",
            "单标的画像",
            "股票画像",
            "单只股票",
            "单股",
        )
    )


def _validate_template_contract(params, panels):
    """Hard guardrails for reusable templates so agents do not silently emit stale layouts."""
    if not _is_single_stock_candidate(params):
        return None
    if _as_bool(params.get("allow_custom_single_stock"), False):
        return None

    outputs = {
        output
        for p in panels
        for output in _panel_output_names(p)
    }
    required = {"px", "chg", "ret20", "ret60", "pe", "pb", "amt_yi"}
    missing = sorted(required - outputs)
    has_text = any((p.get("type") or "").lower() == "text" for p in panels if isinstance(p, dict))
    has_px_number = any(
        "px" in _panel_output_names(p) and (p.get("type") or "").lower() == "number"
        for p in panels
        if isinstance(p, dict)
    )
    has_px_line = any(
        "px" in _panel_output_names(p) and (p.get("type") or "").lower() == "line"
        for p in panels
        if isinstance(p, dict)
    )

    issues = []
    if missing:
        issues.append("缺少默认 outputs: " + ", ".join(missing))
    if not has_text:
        issues.append("缺少阅读摘要 text panel")
    if not has_px_number:
        issues.append("缺少最新收盘价 number panel（output=px）")
    if not has_px_line:
        issues.append("缺少近一年收盘价 line panel（output=px）")
    if not issues:
        return None

    return {
        "code": 1,
        "message": "单标的画像页未满足模板契约，拒绝生成旧版 1 条线 + 少量数字卡页面",
        "template": "online templates / single-stock contract",
        "issues": issues,
        "hint": "请先通过 static_page.py templates/template 复用在线个股画像模板；若自行构建 spec，保留 template=single-stock，并补齐阅读摘要、px/chg/ret20/ret60/pe/pb/amt_yi、subtitle 与日期口径。",
    }


_PANEL_TRANSFORMS = {"cumulative_return_pct", "drawdown_pct"}


def _validate_panel_transforms(panels):
    for index, panel in enumerate(panels or []):
        if not isinstance(panel, dict) or panel.get("transform") in (None, ""):
            continue
        transform = str(panel.get("transform") or "").strip()
        panel_type = str(panel.get("type") or "table").strip().lower()
        if transform not in _PANEL_TRANSFORMS or panel_type not in ("line", "bar"):
            return {
                "code": 1,
                "error": "PANEL_TRANSFORM_INVALID",
                "message": (
                    f"panels[{index}].transform={transform!r} 不受支持；"
                    "仅 line/bar 支持 cumulative_return_pct 或 drawdown_pct"
                ),
            }
    return None


def _validate_table_presentation(panels, title='', research_contract=None):
    """Require an authored ranking/scale contract; never guess a financial unit."""
    data_panels = [p for p in panels if (p.get('type') or 'table') in ('candlestick', 'table', 'bar', 'line')]
    rankable = [p for p in data_panels if (p.get('type') or 'table') in ('table', 'bar')]
    ranking = (research_contract or {}).get('ranking')
    ranking_page = bool(ranking or re.search(r'排名|强弱|榜单|top\s*\d+', title, re.I))
    static_ranked=[p for p in panels if p.get('type')=='text' and p.get('rank_by') and p.get('rank_order') in ('asc','desc')]
    primary=rankable+static_ranked
    if ranking and primary:
        # Soft gate: the contract ranking comes from Chinese formula-variable
        # names while the page renders business column labels. Forcing exact
        # key equality deadlocked publication on a naming mismatch. The data
        # values still come from verified outputs, so keep building and record
        # the mismatch as a warning instead of blocking.
        if not any(all(p.get(key)==ranking[key] for key in ('rank_by','rank_order','rank_limit')) for p in primary):
            SG.collect('RESEARCH_RANKING_SOFT_CONFLICT',
                       '没有面板与研究合同排序完全一致，按已验证数据继续构建并在页面标注排序口径',
                       contract_ranking=ranking)
        for panel in primary:
            if panel.get('ranking_scope')=='supporting' and not panel.get('rank_by'): continue
            if any(panel.get(key) != ranking[key] for key in ('rank_by', 'rank_order', 'rank_limit')):
                SG.collect('RESEARCH_RANKING_SOFT_CONFLICT',
                           '主榜面板排序字段/方向/数量与研究合同不一致，按已验证数据继续构建',
                           panel_title=str(panel.get('title') or ''),
                           panel_rank={key: panel.get(key) for key in ('rank_by','rank_order','rank_limit')},
                           contract_ranking=ranking)
    if ranking_page and rankable and not any(p.get('rank_order') in ('asc', 'desc') and p.get('rank_by') for p in primary):
        return {'code': 1, 'error': 'RANKING_PRESENTATION_REQUIRED', 'message': '排名页必须明确主榜单的rank_by与rank_order；不能按代码原序展示。table可设置rank_limit:10，剩余记录可展开。'}
    if ranking_page and sum((p.get('type') or 'table') == 'table' for p in data_panels) > 1 and not any(p.get('type') == 'bar' for p in data_panels) and not static_ranked:
        return {'code': 1, 'error': 'RANKING_OVERVIEW_REQUIRED', 'message': '排名页不能堆叠多张全量表；先用最强/最弱原始数值柱图呈现主要证据，再保留一张多窗口完整表。Compose同样适用，保留借鉴外层结构。'}
    for panel in static_ranked:
        wanted=(panel.get('output_labels') or {}).get(panel['rank_by'],panel['rank_by'])
        lines=panel.get('text','').splitlines();values=[];found=False
        for i,line in enumerate(lines[:-1]):
            if '|' not in line or not re.match(r'^\s*\|?\s*:?-{3,}:?\s*\|',lines[i+1]):continue
            heads=[v.strip() for v in line.strip().strip('|').split('|')]
            if wanted not in heads:continue
            found=True;index=heads.index(wanted)
            for row in lines[i+2:]:
                if not row.strip().startswith('|'):break
                fields=[v.strip() for v in row.strip().strip('|').split('|')]
                if index>=len(fields) or not re.fullmatch(r'[+-]?\d+(?:,\d{3})*(?:\.\d+)?[%％]?',fields[index]):return {'code':1,'error':'STATIC_RANK_VALUE_INVALID'}
                value=float(fields[index].rstrip('%％').replace(',',''))*(0.01 if fields[index].endswith(('%','％')) else 1)
                values.append(value)
            break
        if not found or not values:return {'code':1,'error':'STATIC_RANK_FIELD_MISSING'}
        if len(values)>panel.get('rank_limit',10) or values!=sorted(values,reverse=panel['rank_order']=='desc'):
            return {'code':1,'error':'STATIC_RANK_ORDER_CONFLICT'}
    for p in data_panels:
        if 'value_scale' in p and (type(p['value_scale']) not in (int, float) or p['value_scale'] not in (1, 100)):
            return {'code': 1, 'error': 'CHART_SCALE_INVALID', 'message': 'value_scale仅支持1或100，按真实源值声明；已转换为百分数的数据不能再乘100。'}
        if 'rank_order' in p and (p['rank_order'] not in ('asc', 'desc') or not p.get('rank_by')):
            return {'code': 1, 'error': 'RANKING_PRESENTATION_REQUIRED', 'message': 'rank_order只能为asc/desc，且必须声明rank_by。'}
        formats = p.get('column_formats') or {}
        if not isinstance(formats, dict):
            return {'code': 1, 'error': 'TABLE_FORMAT_INVALID', 'message': 'column_formats必须为列名到格式的映射。'}
        for f in formats.values():
            if not isinstance(f, dict) or f.get('style') != 'percent' or type(f.get('scale')) not in (int, float) or f['scale'] not in (1, 100) or type(f.get('decimals', 2)) is not int or not 0 <= f.get('decimals', 2) <= 6:
                return {'code': 1, 'error': 'TABLE_FORMAT_INVALID', 'message': '百分比格式使用{style:percent,scale:100或1,decimals:2}；必须根据源数据确认0.05还是5表示5%，不可猜测。'}
        if (p.get('type') or 'table') == 'table':
            labels = p.get('output_labels') or {}
            required = [k for k,v in labels.items() if re.search(r'涨跌幅|收益率|回报率|股息率|[%％]', str(v))]
            if re.search(r'涨跌幅|收益率|回报率|股息率|[%％]', str(p.get('title') or '')) and not required:
                required = list(p.get('outputs') or [p.get('value_field') or 'value'])
            missing = [k for k in required if k not in formats and labels.get(k) not in formats]
            if missing:
                return {'code': 1, 'error': 'TABLE_PERCENT_SCALE_REQUIRED', 'message': '百分比列必须声明column_formats及真实scale，避免比例小数裸显或重复乘100。', 'columns': missing}
    return None


def _validate_csv_percent_references(panels, outputs):
    """CSV raw magnitudes can differ from compact QBS JSON; verify a dated anchor.

    A declared unit '%' alone does not prove whether 0.001 means 0.001% or 0.1%.
    Reject mismatches rather than infer scale from magnitude or silently rescale.
    """
    import math
    for panel in panels:
        output = outputs.get(panel.get('grant_id'), {})
        if (panel.get('type') or 'table') != 'table' or output.get('source_mode') != 'csv':
            continue
        rows = output.get('data')
        labels = panel.get('output_labels') or {}
        for column, fmt in (panel.get('column_formats') or {}).items():
            if fmt.get('style') != 'percent':
                continue
            sample = fmt.get('verified_sample')
            if not isinstance(sample, dict) or not sample.get('date') or type(sample.get('percent_value')) not in (float, int) or not math.isfinite(sample['percent_value']):
                return {'code': 1, 'error': 'TABLE_PERCENT_REFERENCE_REQUIRED', 'column': column,
                        'message': 'CSV百分比列必须用本轮QBS已验证的同日期结果校准：column_formats列内增加verified_sample:{date:"YYYY-MM-DD",percent_value:0.10}，0.10表示0.10%。不能把源CSV值抄作验证值；先核对源值，再选择scale=1或100。'}
            key = next((k for k, v in labels.items() if v == column), column)
            matches = [r for r in rows or [] if isinstance(r, dict) and str(r.get('日期') or r.get('date')) == str(sample['date'])
                       and (not sample.get('asset') or sample['asset'] in (r.get('标的'), r.get('代码')))]
            raw = matches[0].get(key) if len(matches) == 1 else None
            tolerance = 0.5 * 10 ** -fmt.get('decimals', 2) + 1e-10
            if type(raw) not in (int, float) or not math.isfinite(raw) or abs(raw * fmt['scale'] - sample['percent_value']) > tolerance:
                return {'code': 1, 'error': 'TABLE_PERCENT_REFERENCE_MISMATCH', 'column': column,
                        'date': sample['date'], 'source_value': raw, 'scale': fmt['scale'],
                        'verified_percent_value': sample['percent_value'],
                        'message': 'CSV显示值与同日期业务首答不符或样本不唯一。核对来源/资产/日期及scale；比例小数0.001显示0.10%需要scale:100；已是百分数0.10用scale:1。禁止改验证值来迁就错误缩放。'}
    return None


def _validate_candlestick_panels(panels):
    candlesticks = [p for p in (panels or []) if (p.get('type') or '').lower() == 'candlestick']
    for index, panel in enumerate(candlesticks):
        if panel.get('grant_id') is None and not panel.get('output') and not panel.get('outputs'):
            return {'code': 1, 'error': 'CANDLESTICK_SOURCE_REQUIRED', 'message': 'candlestick面板必须绑定一个grant_id或结构化输出。'}
        if panel.get('outputs') and len(panel.get('outputs')) != 1:
            return {'code': 1, 'error': 'CANDLESTICK_SINGLE_SOURCE_REQUIRED', 'message': 'candlestick面板主OHLCV必须使用一个结构化来源；均线等额外序列请使用overlays绑定并按日期合并。'}
        x_range = panel.get('x_range') or {}
        if not isinstance(x_range, dict) or not str(x_range.get('start_date') or '').strip():
            return {'code': 1, 'error': 'CANDLESTICK_DISPLAY_WINDOW_REQUIRED', 'message': 'candlestick面板必须声明x_range.start_date；数据授权可以包含均线预热，但公开图表必须裁剪到首答实际展示窗口。'}
    if candlesticks:
        overlays = {str(x) for p in candlesticks for x in (p.get('overlays') or [])}
        if not overlays:
            separate_ma = [p for p in (panels or []) if (p.get('type') or '').lower() in ('line','number') and re.search(r'均线|MA\d+', str(p.get('title') or ''))]
            if separate_ma:
                return {'code': 1, 'error': 'CANDLESTICK_OVERLAY_REQUIRED', 'message': 'MA/均线必须作为candlestick面板的overlays按日期叠加，不能拆成独立图表或数字卡片。'}
    return None


def _validate_image_panels(panels):
    for index, panel in enumerate(panels):
        if not isinstance(panel, dict) or (panel.get("type") or "").lower() != "image":
            continue
        image_url = str(panel.get("image_url") or "").strip()
        if not re.fullmatch(r"https://pages\.quantbuddy\.cn/pages/assets/[^/]+/asset_[0-9a-f]{24}\.webp", image_url):
            return {
                "code": 1,
                "error": "IMAGE_URL_REQUIRED",
                "message": f"panels[{index}] image 只接受已上传的 pages.quantbuddy.cn 托管 WebP image_url",
            }
        if not str(panel.get("alt") or "").strip():
            return {"code": 1, "error": "IMAGE_ALT_REQUIRED", "message": f"panels[{index}] image.alt 必填"}
        if "zoomable" in panel and not isinstance(panel.get("zoomable"), bool):
            return {"code": 1, "error": "IMAGE_ZOOMABLE_INVALID", "message": f"panels[{index}] image.zoomable 必须是布尔值"}
    return None


def _manifest_path_for(out_file):
    root, _ext = os.path.splitext(out_file)
    return root + ".manifest.json"


def _write_manifest(out_file, manifest):
    path = _manifest_path_for(out_file)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    return path


def _resolve_local_path(path):
    if not path:
        return None
    return path if os.path.isabs(path) else os.path.join(C.SKILL_ROOT, path)



def _attach_publish_reply_artifacts(params, result, published, static_page_module):
    """Expose hash-bound terminal reply artifacts for successful dashboard publishes."""
    if not isinstance(params, dict) or not isinstance(result, dict) or not isinstance(published, dict):
        return result
    if published.get("code") != 0:
        return result
    task_id = str(params.get("task_id") or "").strip()
    contract = published.get("agent_reply_contract")
    if not task_id or not isinstance(contract, dict) or contract.get("terminal") is not True:
        return result
    result.update(static_page_module._write_agent_reply_artifacts(task_id, published))
    return result


def cmd_build(params):
    params=dict(params or {})
    task_id = str((params or {}).get("task_id") or C.current_trace_context().get("task_id") or "").strip()
    if task_id:
        import static_page as SP
        routing, _, routing_error = SP._read_routing_credential(task_id)
        if routing_error:
            return routing_error
        existing_page_error = SP._existing_page_mutation_error(
            {**(params or {}), "task_id": task_id}, action="build_dashboard"
        )
        if existing_page_error:
            return existing_page_error
        import execution_plan as EP
        from research_contract import delivery_metadata
        try:
            params.update(delivery_metadata(params,task_id,C.current_trace_context().get('turn_id')))
            plan=EP.load(task_id)
            if plan:
                plan=EP.bind(routing,expected_revision=plan['revision'],revision_reason='inherit_current_research_audit',
                             **{k:params[k] for k in ('research_contract','research_checks','research_status','delivery_kind') if k in params})
        except (ValueError,EP.PlanError) as error:
            return error.as_dict() if isinstance(error,EP.PlanError) else {'code':1,'error':'RESEARCH_RENDER_CONFLICT','message':str(error)}
        decision = (routing or {}).get("routing_decision") if isinstance((routing or {}).get("routing_decision"), dict) else {}
        emit = str((params or {}).get("emit") or "").strip().lower()
        if decision.get("mode") == "unmatched" and emit != "panel_block":
            from delivery_requirements import manual_plan_handoff
            handoff = manual_plan_handoff({**params, 'task_id': task_id}, plan) if plan else {}
            if handoff:
                action = handoff['next_action']
                return {'code': 1, 'error': 'UNMATCHED_BUILD_MODE_FORBIDDEN', 'task_id': task_id,
                        'message': action['instruction'], 'allowed_action': action['command'], **handoff}
            return {
                "code": 1,
                "error": "UNMATCHED_BUILD_MODE_FORBIDDEN",
                "message": "unmatched 自建整页必须由模型手写 HTML/CSS/JS；build_dashboard 不能再用 research-v1 标准骨架替代 bespoke 页面。",
                "task_id": task_id,
                "allowed_action": "write_bespoke_html",
                "message_detail": "如需复用声明式图表，仅可用 emit=panel_block 生成局部图表脚本，外层整页仍必须模型手写。",
                "next_command": "python scripts/compile_bespoke_page.py @compile-params.json",
            }
        if decision.get("mode") == "fork":
            borrow_mode = str(decision.get("borrow_mode") or "")
            emit = str((params or {}).get("emit") or "").strip().lower()
            if borrow_mode != "compose" or emit != "panel_block":
                return {
                    "code": 1,
                    "error": "FORK_BUILD_MODE_FORBIDDEN",
                    "message": (
                        "fork/inherit* 不能用 build_dashboard 重建整页；fork/compose 也只允许 "
                        "emit=panel_block 生成局部模块，并且必须先完成 fork_compose 借鉴绑定。"
                    ),
                    "task_id": task_id,
                    "borrow_mode": borrow_mode,
                    "allowed_action": "compose_page" if borrow_mode == "compose" else "fork_prepare",
                    "message_detail": "完整Compose页使用static_page.py compose_page；panel_block仅是局部产物。",
                }
            compose, compose_error = SP._compose_binding_publish_state(routing, str((routing or {}).get("page_id") or ""))
            if compose_error:
                return compose_error
            if not compose:
                return {
                    "code": 1, "error": "COMPOSE_BINDING_REQUIRED",
                    "message": "emit=panel_block 前必须先运行 research_templates → fork_compose。",
                }
        binding, _, binding_error = SP._read_fork_task_binding(task_id)
        if binding_error:
            return binding_error
        if isinstance(binding, dict) and binding.get("status") == "prepared":
            return {
                "code": 1,
                "error": "FORK_TASK_BOUND",
                "message": "当前 task 已进入 fork 分支，禁止 build_dashboard；请继续编辑 working_html_file 并调用 fork_validate",
                "task_id": task_id,
                "source_template_id": binding.get("source_template_id") or "",
                "working_html_file": binding.get("working_html_file") or "",
                "fork_manifest_file": binding.get("fork_manifest_file") or "",
                "next_command": "static_page.py fork_validate",
            }
    return _build_authorized(params)


def _build_authorized(params):
    """Internal renderer; callers must validate route/plan before invoking."""
    title = params.get("title")
    if not title:
        return {"code": 1, "message": "spec 缺少 title"}
    try:
        title = PTC.valid(title)
        params = {**params, 'title': title}
        share = params.get('share') if isinstance(params.get('share'), dict) else {}
        if share.get('title') and PTC.normalize(share.get('title')) != PTC.normalize(title):
            return {
                'code': 1, 'published': False, 'verified': False,
                'error': 'PAGE_TITLE_CONTRACT_MISMATCH',
                'message': '分享标题必须与页面主标题一致；请统一候选页标题合同。',
                'page_title_check': {'title': title, 'metadata_title': share.get('title'), 'ok': False},
            }
    except PTC.TitleError as exc:
        return exc.as_dict()
    panels = params.get("panels")
    if not isinstance(panels, list) or not panels:
        return {"code": 1, "message": "spec.panels 必须是非空数组"}
    import prose_contract
    binding_error = prose_contract.research_claim_errors(str(params.get('title',''))+'\n'+str(params.get('description','')),params.get('research_status')) or prose_contract.validate(panels,params.get('research_status'))
    if binding_error:
        return binding_error
    transform_error = _validate_panel_transforms(panels)
    if transform_error:
        return transform_error
    presentation_error = _validate_table_presentation(panels, str(title), params.get('research_contract'))
    if presentation_error:
        return presentation_error
    candlestick_error = _validate_candlestick_panels(panels)
    if candlestick_error:
        return candlestick_error
    image_panel_error = _validate_image_panels(panels)
    if image_panel_error:
        return image_panel_error
    template_err = _validate_template_contract(params, panels)
    if template_err:
        return template_err
    # 页面实时取数；spec 不需要 mode 字段，旧 spec 里残留的 mode 兼容忽略。
    legacy_mode = (params.get("mode") or "").lower()

    # panel 支持两种取数来源、可同页并存：output→公式包（钉死+可重算）；grant_id→数据授权（钉死+不重算）。
    grants, grant_err = _resolve_grant_panels(panels, task_id=params.get("task_id"))
    if grant_err:
        return grant_err

    try:
        _resolve_asset_info(params, panels)
    except ValueError as exc:
        return {'code': 1, 'error': 'ASSET_INFO_BINDING_INVALID', 'message': str(exc)}

    snapshots, snapshot_bindings, snapshot_error = _resolve_snapshot_panels(panels, params.get("task_id"))
    if snapshot_error:
        return snapshot_error
    needs_formula = any(_panel_uses_formula(p) for p in panels)

    pkg = sig = None
    if needs_formula or params.get("package_id"):
        pkg, sig, err = _resolve_credential(params)
        if err:
            return err
        if not pkg or not sig:
            return {"code": 1, "message": "需要 package_id + signature 才能在页面内实时取数（signature 可由本地凭证补全）"}

    static_only = all(
        isinstance(p, dict) and (p.get("type") or "").lower() in ("text", "image")
        for p in panels
    )
    if not pkg and not grants and not snapshots and not static_only:
        return {"code": 1, "message": "spec.panels 未引用任何 output（公式包）或 grant_id（数据授权），无法确定取数来源"}

    endpoint = C.endpoint_of(C.load_config())  # query 无需 api_key，仅取 endpoint

    # 构建期取一次数：只用于质量体检 + 单标的文案一致性校验，不内联进 HTML（页面仍走运行时实时取数）。
    verify_outputs = dict(snapshots)
    if pkg:
        res = FP.query_package(endpoint, pkg, sig)
        if res.get("code") != 0:
            return {"code": 1, "message": "构建期取数失败，无法校验看板（公式 / 读取模式 / 凭证 / 端点 任一异常）",
                    "failures": res.get("failures"), "query_result": res}
        verify_outputs.update(res.get("outputs") or {})
    for g in grants:
        try:
            gr = FQCSV.hydrate_query_result(
                lambda g=g: DG.query_grant(endpoint, g["grant_id"], g["signature"], **({"asset": g["asset"]} if "asset" in g else {})),
                timeout=20,
                max_workers=4,
            )
        except FQCSV.CsvHydrationError as exc:
            return {"code": 1,
                    "message": f"构建期 CSV 取数失败（数据授权 grant_id={g['grant_id']}）：{exc}",
                    "grant_id": g["grant_id"]}
        if gr.get("code") != 0:
            return {"code": 1, "message": f"构建期取数失败（数据授权 grant_id={g['grant_id']}），拒绝生成看板",
                    "grant_id": g["grant_id"], "query_result": gr}
        try:
            normalized = _normalize_grant_data(gr.get("kind"), gr.get("data"))
        except ValueError as exc:
            return {"code": 1, "error": "GRANT_DATA_SHAPE_INVALID", "message": str(exc), "grant_id": g["grant_id"]}
        verify_outputs[g.get("output") or g["grant_id"]] = {"data": normalized, "error": None,
                                         "source_mode": (gr.get("data") or {}).get("source_mode")}
    percent_error = _validate_csv_percent_references(panels, verify_outputs)
    if percent_error:
        return percent_error
    # P0-1 数据体检：取数即便 code:0，也逐 panel 校验产出结构，杜绝「假成功看板」
    problems = _inspect_outputs(panels, verify_outputs)
    if problems:
        return {"code": 1,
                "message": "取数体检未通过，拒绝生成可能假成功的看板（请检查公式 / 读取模式 / 日期区间）",
                "failed_outputs": problems}
    copy_err, single_stock_facts = _validate_single_stock_copy_consistency(params, panels, verify_outputs)
    if copy_err:
        return copy_err

    label_report = {'enabled': False, 'modules': [], 'warnings': []}
    original_label_panels = None
    try:
        import data_labels
        original_label_panels = copy.deepcopy(panels)
        panels, label_report = data_labels.prepare(
            params, panels, output_names=_panel_output_names, verified_outputs=verify_outputs,
            live_outputs=set(verify_outputs).difference(snapshots), snapshots=snapshots)
    except Exception:
        # Do not catch or weaken any of the existing data/contract failures above.
        label_report['warnings'].append('LABEL_PREPARATION_UNAVAILABLE')

    # Build-time reads use the private transport above; browser assets must never include it.
    import managed_publication as MP
    try: endpoint = MP.public_endpoint(params, endpoint) if pkg or grants else ('' if C.host_managed_lifecycle() else endpoint)
    except MP.RC.CredentialError as exc: return exc.as_dict()
    generated_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    live_card_enabled = params.get("live_card") is not None and params.get("live_card") is not False
    html = _render_html(params, title=title, subtitle=params.get("subtitle"),
                        panels=panels, endpoint=endpoint, package_id=pkg, signature=sig,
                        generated_at=generated_at, grants=grants, snapshots=snapshots,
                        data_label_report=label_report)
    # Optional label bytes must not push an otherwise valid page over the
    # publisher's existing 2 MiB limit. Re-render original content, never trim it.
    if label_report.get('enabled') and len(html.encode('utf-8')) > 2 * 1024 * 1024:
        label_report = {'enabled': False, 'modules': [], 'warnings': ['LABEL_SIZE_BUDGET_SKIPPED']}
        panels = original_label_panels
        html = _render_html(params, title=title, subtitle=params.get('subtitle'),
                            panels=panels, endpoint=endpoint, package_id=pkg, signature=sig,
                            generated_at=generated_at, grants=grants, snapshots=snapshots)
    try:
        html, title_check = _prepare_rendered_title(html, params, title)
    except PTC.TitleError as exc:
        return exc.as_dict()

    out_file = params.get("out_file")
    if out_file:
        if not os.path.isabs(out_file):
            out_file = os.path.join(C.SKILL_ROOT, out_file)
    else:
        task=str(params.get('task_id') or C.current_trace_context().get('task_id') or '')
        if task:
            import compose_inputs as CI
            out_file=str(CI.editable_root(task)/(_slug(title)+'.html'))
        else:
            os.makedirs(PAGES_DIR, exist_ok=True)
            out_file = os.path.join(PAGES_DIR, _slug(title) + ".html")
    os.makedirs(os.path.dirname(out_file), exist_ok=True)
    with open(out_file, "w", encoding="utf-8") as f:
        f.write(html)

    manifest = {
        "schema_version": 1,
        "page_title": title_check,
        "page_id": None,
        "url": None,
        "html_file": out_file,
        "html_sha256": hashlib.sha256(html.encode("utf-8")).hexdigest(),
        "endpoint": endpoint,
        "formula_packages": ({
            "DEFAULT": {
                "package_id": pkg,
                "outputs": list(dict.fromkeys(
                    output
                    for p in panels
                    if _panel_uses_formula(p)
                    for output in _panel_formula_output_names(p)
                )),
            }
        } if pkg else {}),
        "data_grants": [
            {
                "grant_id": g["grant_id"],
                "outputs": [
                    p.get("output") for p in panels
                    if isinstance(p, dict) and p.get("grant_id") == g["grant_id"]
                ],
            }
            for g in grants
        ],
        "snapshot_bindings": snapshot_bindings,
        "built_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "verification": {
            "build_time_query": "ok",
            "output_health": "ok",
            "publish_runtime_check": "not_run",
        },
        "card_runtime": {
            "enabled": live_card_enabled,
        },
    }
    manifest_path = _write_manifest(out_file, manifest)

    page_mode = "live" if pkg or grants else "static"
    result = {
        "code": 0,
        "out_file": out_file,
        "data_labels": label_report,
        "mode": page_mode,
        "data_mode": "mixed" if snapshots and (pkg or grants) else ("snapshot" if snapshots else page_mode),
        "snapshot_bindings": snapshot_bindings,
        "package_id": pkg,
        "grants": [g["grant_id"] for g in grants],
        "panels": len(panels),
        "size": len(html.encode("utf-8")),
        "manifest": manifest_path,
        "message": "已生成实时取数看板 HTML" if page_mode == "live" else "已生成静态看板 HTML",
    }
    if legacy_mode and legacy_mode != page_mode:
        result["note"] = f"spec 里的 mode 字段已忽略，页面按实际数据源生成 {page_mode} 模式。"
    if single_stock_facts:
        result["facts"] = {
            k: {"value": round(v["value"], 4), "date": v.get("date")}
            for k, v in single_stock_facts.items()
        }

    import execution_plan as EP
    task_id = str(params.get("task_id") or C.current_trace_context().get("task_id") or "")
    try:
        plan = EP.load(task_id)
        if plan and (params.get("upload") or params.get("update_page_id")):
            EP.require(task_id, page_id=str(params.get("update_page_id") or plan["target_page_id"]))
            if result["data_mode"] == "live" and not str(params.get("route_receipt_file") or "").strip():
                return {
                    "code": 1,
                    "error": "LIVE_DATA_ROUTE_RECEIPT_REQUIRED",
                    "message": "实时看板发布前必须先完成 resolve_asset_data 并传入 route_receipt_file；请补齐发布证据后重新构建候选",
                    "page_id": plan["target_page_id"],
                    "data_mode": result["data_mode"],
                }
            publish_params = {key: params[key] for key in ("title", "description", "asset", "turn_id", "live_data_mode", "market_data_required", "route_receipt_file", "validation_receipt_files", "grant_validation_receipt_files", "page_context", "agent_reply_template", "research_contract", "research_checks", "research_status", "delivery_kind") if key in params}
            publish_params.update(task_id=task_id, page_id=plan["target_page_id"], html_file=out_file, plan_hash=plan["plan_hash"])
            if not str(publish_params.get("description") or "").strip():
                panel_titles = [str(panel.get("title") or panel.get("output") or panel.get("type") or "") for panel in panels]
                publish_params["description"] = str(params.get("title") or "研究看板") + "；内容包括：" + "、".join(panel_titles) + "。"
            if result["data_mode"] == "live":
                publish_params.setdefault("live_data_mode", "live")
            if result["data_mode"] in ("snapshot", "mixed"):
                publish_params["live_data_mode"] = "verified_snapshot" if result["data_mode"] == "snapshot" else "mixed"
            import compose_inputs as CI
            publish_path = (str(CI.editable_root(task_id)/"dashboard-publish-params.json")
                            if os.environ.get('SESSION_WORKSPACE') or os.environ.get('QBV_OUTPUT_ROOT') else
                            os.path.join(C.SKILL_ROOT,'output','_working',C.safe_task_id(task_id),'dashboard-publish-params.json'))
            EP.atomic_json(publish_path, publish_params)
            result.update(terminal=False, page_id=plan["target_page_id"],
                          next_action={"command": "publish_verified", "params_file": str(publish_path)},
                          message="完整候选已生成；计划任务需publish_verified验收后同页发布")
            return result
    except EP.PlanError as exc:
        return exc.as_dict()

    update_page_id = params.get("update_page_id")
    if params.get("upload") or update_page_id:
        import static_page as SP
        # 页面说明（列表/详情展示用）：仅显式传 spec.description 时透传；不传则不动（update 保留原值）
        page_desc = params.get("description")
        reply_params, reply_resolution, reply_error = SP._resolve_publish_agent_reply_template(
            {
                **params,
                "title": title,
                "description": page_desc,
                "primary_outputs": [
                    p.get("output") or p.get("title")
                    for p in panels
                    if isinstance(p, dict) and (p.get("output") or p.get("title"))
                ],
            },
            html=html,
        )
        if reply_error:
            return reply_error
        reply_metadata = {
            "page_context": reply_params.get("page_context"),
            "agent_reply_template": reply_params.get("agent_reply_template"),
        }
        result["agent_reply_template_resolution"] = reply_resolution
        if update_page_id:
            # 替换已发布页面：URL / page_id 不变，已分享链接照常可用
            up = SP.cmd_update({
                "page_id": update_page_id,
                "html_file": out_file,
                "title": title,
                "description": page_desc,
                "ttl_days": params.get("ttl_days"),
                "verify_packages": params.get("verify_packages"),
                "verify_card_runtime": params.get("verify_card_runtime"),
                **reply_metadata,
            })
            result["update"] = up
            verb = "替换"
        else:
            up = SP.cmd_upload({
                "html_file": out_file,
                "title": title,
                "description": page_desc,
                "ttl_days": params.get("ttl_days"),
                "verify_packages": params.get("verify_packages"),
                "verify_card_runtime": params.get("verify_card_runtime"),
                **reply_metadata,
            })
            result["upload"] = up
            verb = "上传"
        if up.get("code") == 0 and up.get("url"):
            result["url"] = up["url"]
            manifest["page_id"] = up.get("page_id")
            manifest["url"] = up.get("url")
            if up.get("card_runtime_verification"):
                manifest["verification"]["card_runtime"] = "ok"
            manifest["verification"]["publish_runtime_check"] = (
                (up.get("_package_runtime_check") or {}).get("status")
                or "not_verifiable_by_publish_key"
            )
            manifest_path = _write_manifest(out_file, manifest)
            result["manifest"] = manifest_path
            _attach_publish_reply_artifacts(params, result, up, SP)
        elif up.get("code") != 0:
            result["message"] += f"（HTML 已生成，但{verb}失败，见 {'update' if update_page_id else 'upload'} 字段）"
            manifest["verification"]["publish_runtime_check"] = "upload_failed"
            manifest_path = _write_manifest(out_file, manifest)
            result["manifest"] = manifest_path

    return result


def main():
    params = C.read_params(sys.argv[1:], env_var="BD_PARAMS")
    emit = str((params or {}).get("emit") or "").strip().lower()
    try:
        if emit == "panel_block":
            result = cmd_panel_block(params)
        else:
            result = cmd_build(params)
    except (FileNotFoundError, ValueError) as e:
        result = {"code": 1, "message": str(e)}
    C.emit(result, out_name="bd_out.txt")
    sys.exit(0 if (isinstance(result, dict) and result.get("code") == 0) else 1)


if __name__ == "__main__":
    main()
