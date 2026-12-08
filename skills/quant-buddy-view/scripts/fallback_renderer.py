"""Zero-JS single-file fallback renderer for the always-deliver exit.

Level 1 renders already-verified QBS snapshots as a readable static research
page; level 2 renders a public-information research framework page when the
platform holds no data at all. The output hard-guarantees:

- no ``<script>`` and no external resources (nothing can white-screen);
- no credential-shaped tokens (values are escaped and scrubbed);
- no LIVE impersonation: static products carry SNAPSHOT / 公开信息保底版 badges;
- desktop / 390px / 320px adaptation via CSS only, tables never overflow.
"""
from __future__ import annotations

import html as _html
import json
import re
from datetime import datetime, timezone

DESIGN_ID = "fallback-static-v1"
MAX_TABLE_ROWS = 60
MAX_SECTIONS = 12

# Values that must never reach a public fallback page, even embedded in data.
_CREDENTIAL_TOKEN_RE = re.compile(
    r"(?i)(api[_-]?key|authorization|access[_-]?token|secret|signature|grant_id|package_id)"
    r"\s*[:=]\s*[^\s,\"'}{]+|\bdg_[a-z0-9_-]{6,}\b|\bpkg_[a-z0-9_-]{6,}\b"
)
# Key/column NAMES that must never surface on a fallback page: matched on the
# name alone, no value separator required (a column literally named api_key).
_SENSITIVE_KEY_RE = re.compile(
    r"(?i)(api[_-]?key|authorization|access[_-]?token|secret|signature|grant_id|package_id)"
)
_SCRIPT_RE = re.compile(r"<script\b[^>]*>[\s\S]*?</script\s*>|<script\b[^>]*/?>", re.I)
_EVENT_ATTR_RE = re.compile(r"\son[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.I)
_EXTERNAL_RES_RE = re.compile(
    r"<(iframe|object|embed|link|base)\b[^>]*>|<img\b[^>]*\bsrc\s*=\s*[\"']?\s*(?:https?:)?//[^>]*>",
    re.I,
)
_JAVASCRIPT_URL_RE = re.compile(r"(?i)(href|src)\s*=\s*[\"']?\s*(?:javascript|vbscript|data:text)")


def scrub_text(value, limit=4000):
    """Credential-shaped tokens in any text become an explicit redaction."""
    text = str(value or "")
    text = _CREDENTIAL_TOKEN_RE.sub("[已移除]", text)
    return text[:limit]


def scrub_nested(value, depth=0):
    """Omit sensitive-keyed entries anywhere inside a nested JSON payload."""
    if depth > 4:
        return "…"
    if isinstance(value, dict):
        return {str(key): scrub_nested(item, depth + 1)
                for key, item in value.items()
                if not _SENSITIVE_KEY_RE.search(str(key))}
    if isinstance(value, list):
        return [scrub_nested(item, depth + 1) for item in value[:20]]
    return value


def unmark_live(document):
    """Force a degraded/static product to stop impersonating a live page."""
    html = str(document or "")
    html = html.replace('data-qb-live-mode="live"', 'data-qb-live-mode="snapshot"')
    html = html.replace("data-qb-live-mode='live'", "data-qb-live-mode='snapshot'")
    html = re.sub(r">\s*LIVE\s*<", ">SNAPSHOT<", html)
    html = re.sub(r"data-qb-live-tag\s*=\s*[\"'][^\"']*[\"']", "", html, flags=re.I)
    return html


def sanitize_document(document):
    """Defense-in-depth scrub for any HTML that is about to be fallback-published."""
    html = str(document or "")
    html = _SCRIPT_RE.sub("", html)
    html = _EVENT_ATTR_RE.sub("", html)
    html = _EXTERNAL_RES_RE.sub("", html)
    html = _JAVASCRIPT_URL_RE.sub(r'\1="#"', html)
    html = unmark_live(html)
    html = _CREDENTIAL_TOKEN_RE.sub("[已移除]", html)
    if "<script" in html.lower():
        raise ValueError("FALLBACK_SANITIZE_FAILED: script tag survived sanitization")
    return html


_CSS = """
:root{--qb-ink:#1f2933;--qb-muted:#5b6770;--qb-primary:#1e4e8c;--qb-accent:#d97706;
--qb-bg:#faf9f7;--qb-surface:#f1efec;--qb-line:#d8d4cd}
*{box-sizing:border-box}
body{margin:0;background:var(--qb-bg);color:var(--qb-ink);
font:15px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
main.qb-fb{max-width:1080px;margin:0 auto;padding:24px 20px 56px}
a{color:var(--qb-primary)}
.qb-fb-hero{background:var(--qb-surface);border:1px solid var(--qb-line);border-radius:10px;
padding:20px 22px;margin-bottom:20px}
.qb-fb-badge{display:inline-block;font-size:13px;font-weight:600;color:#fff;background:var(--qb-primary);
border-radius:4px;padding:3px 10px;letter-spacing:.04em}
.qb-fb-badge-public{background:var(--qb-accent)}
.qb-fb-hero h1{font-size:28px;line-height:1.35;margin:12px 0 8px;color:var(--qb-ink)}
.qb-fb-summary{margin:0 0 10px;color:var(--qb-ink)}
.qb-fb-metarow{font-size:13px;color:var(--qb-muted)}
.qb-fb-metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin-bottom:20px}
.qb-fb-card{background:#fff;border:1px solid var(--qb-line);border-radius:8px;padding:12px 14px;min-width:0}
.qb-fb-label{font-size:13px;color:var(--qb-muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.qb-fb-value{font-size:22px;font-weight:700;color:var(--qb-primary);margin-top:4px;overflow-wrap:anywhere}
.qb-fb-date{display:block;font-size:12px;font-weight:400;color:var(--qb-muted);margin-top:2px}
.qb-fb-section{background:#fff;border:1px solid var(--qb-line);border-radius:8px;
padding:16px 18px;margin-bottom:16px;min-width:0}
.qb-fb-section h2{font-size:19px;margin:0 0 8px;color:var(--qb-primary)}
.qb-fb-note{font-size:13px;color:var(--qb-muted);margin:6px 0 0}
.qb-table-scroll{width:100%;overflow-x:auto;overscroll-behavior-inline:contain;-webkit-overflow-scrolling:touch}
table.qb-fb-table{width:100%;border-collapse:collapse;font-size:14px}
.qb-fb-table th,.qb-fb-table td{border-bottom:1px solid var(--qb-line);padding:7px 10px;text-align:left;
vertical-align:top;overflow-wrap:anywhere}
.qb-fb-table th{background:var(--qb-surface);color:var(--qb-ink);white-space:nowrap}
.qb-fb-list{margin:6px 0 0;padding-left:1.2em}
.qb-fb-list li{margin:3px 0;overflow-wrap:anywhere}
.qb-fb-sources ol{margin:8px 0 0;padding-left:1.4em}
.qb-fb-sources li{font-size:13px;color:var(--qb-muted);margin:4px 0;overflow-wrap:anywhere}
.qb-fb-footer{margin-top:28px;font-size:12px;color:var(--qb-muted);border-top:1px solid var(--qb-line);padding-top:12px}
@media(max-width:680px){main.qb-fb{padding:14px 12px 40px}
.qb-fb-hero{padding:14px 14px}.qb-fb-hero h1{font-size:22px}
.qb-fb-metrics{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.qb-fb-card{padding:10px 12px}.qb-fb-value{font-size:18px}
.qb-fb-section{padding:12px 12px}.qb-fb-section h2{font-size:17px}}
@media(max-width:360px){.qb-fb-metrics{grid-template-columns:1fr}}
"""


def _esc(value, quote=True):
    return _html.escape(str(value if value is not None else ""), quote=quote)


def _fmt_cell(value):
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float):
        return ("%g" % value)
    text = scrub_text(value, 200)
    return text if str(text).strip() else "—"


def _records_from_payload(payload, depth=0):
    """Tolerant record extraction: returns (columns, rows) or None.

    Recognizes the common QBS payload shapes (results/rows lists, keyed
    value maps) and degrades any other JSON to a readable key-value table so
    a fallback page is never blank.
    """
    if depth > 3 or payload is None:
        return None
    if isinstance(payload, list):
        if payload and all(isinstance(item, dict) for item in payload):
            columns = list(dict.fromkeys(key for item in payload[:20] for key in item.keys()))
            columns = [c for c in columns if not _SENSITIVE_KEY_RE.search(str(c))]
            if not columns:
                return None  # every column is credential-shaped: show nothing
            rows = [[_fmt_cell(item.get(c)) for c in columns] for item in payload]
            return columns, rows
        if payload and all(isinstance(item, (list, tuple)) for item in payload):
            width = max(len(item) for item in payload[:20])
            columns = ["列%d" % (i + 1) for i in range(width)]
            rows = [[_fmt_cell(cell) for cell in item] + ["—"] * (width - len(item)) for item in payload]
            return columns, rows
        return ["值"], [[_fmt_cell(item)] for item in payload]
    if isinstance(payload, dict):
        for key in ("results", "rows", "records"):
            inner = payload.get(key)
            if isinstance(inner, list) and inner:
                got = _records_from_payload(inner, depth + 1)
                if got:
                    return got
        # Parenthesize the type test: `or` binds looser than `and`, so the
        # unparenthesized form let a string value under a sensitive key
        # (api_key="sk-…") through the isinstance short-circuit.
        scalars = {k: v for k, v in payload.items()
                   if (isinstance(v, (str, int, float, bool)) or v is None)
                   and not _SENSITIVE_KEY_RE.search(str(k))}
        if scalars:
            columns = ["字段", "值"]
            # Cells stay plain text here; _table_html escapes once at render.
            rows = [[_fmt_cell(k), _fmt_cell(v)] for k, v in list(scalars.items())[:40]]
            return columns, rows
        nested = {k: v for k, v in payload.items()
                  if isinstance(v, (dict, list)) and not _SENSITIVE_KEY_RE.search(str(k))}
        if nested:
            columns = ["项目", "内容"]
            rows = [[_fmt_cell(k), scrub_text(json.dumps(scrub_nested(v), ensure_ascii=False), 300)]
                    for k, v in list(nested.items())[:20]]
            return columns, rows
    return None


def _numeric_column(rows, columns):
    for index in range(len(columns)):
        values = []
        for row in rows[:30]:
            cell = str(row[index] if index < len(row) else "").replace("%", "").replace(",", "")
            try:
                values.append(float(cell))
            except ValueError:
                values.append(None)
        valid = [v for v in values if v is not None]
        if len(valid) >= 2 and len(valid) >= len(values) // 2:
            return index
    return None


def _table_html(columns, rows, *, title_keyword_ranking=False):
    numeric = _numeric_column(rows, columns)
    ordered = rows
    order_attr = ""
    if numeric is not None:
        def sort_key(row):
            cell = str(row[numeric]).replace("%", "").replace(",", "")
            try:
                return float(cell)
            except ValueError:
                return float("-inf")
        ordered = sorted(rows, key=sort_key, reverse=True)
        order_attr = ' data-qb-rank-order="desc" data-qb-rank-cell="%d" data-qb-rank-by="%s"' % (
            numeric, _esc(columns[numeric]))
    open_details = title_keyword_ranking and numeric is None
    head = "".join("<th>%s</th>" % _esc(c) for c in columns)
    body_rows = []
    # Single escape point: record cells arrive as plain text (both the list and
    # the dict payload branches), so HTML in a snapshot value cannot reach the
    # document raw and pre-escaped text is never escaped twice.
    for row in ordered[:MAX_TABLE_ROWS]:
        cells = "".join("<td>%s</td>" % _esc(cell) for cell in row)
        member = row[0] if row else ""
        rank_value = ""
        if numeric is not None:
            rank_value = ' data-qb-rank-value="%s" data-qb-rank-display="%s" data-qb-rank-member="%s"' % (
                _esc(str(row[numeric]).replace(",", "")), _esc(str(row[numeric])), _esc(member))
        body_rows.append("<tr%s>%s</tr>" % (rank_value, cells))
    table = ('<div class="qb-table-scroll"><table class="qb-fb-table"%s><thead><tr>%s</tr></thead>'
             '<tbody>%s</tbody></table></div>') % (order_attr, head, "".join(body_rows))
    if len(ordered) > MAX_TABLE_ROWS:
        table += '<p class="qb-fb-note">仅展示前 %d 行，其余 %d 行见已验证数据快照。</p>' % (
            MAX_TABLE_ROWS, len(ordered) - MAX_TABLE_ROWS)
    if open_details:
        return "<details open><summary>数据明细（未提供可排序数值列）</summary>%s</details>" % table
    return table


def _sections_from_snapshot(data, role_title):
    """Turn one verified snapshot into renderer sections (never raises)."""
    sections = []
    try:
        result = data.get("result") or {}
        payloads = []
        if data.get("resource") == "package" and isinstance(result.get("outputs"), dict):
            for name, output in result["outputs"].items():
                payload = output.get("data") if isinstance(output, dict) else None
                payloads.append((str(name), payload))
        elif isinstance(result.get("data"), dict):
            payloads.append((role_title, result["data"]))
        elif result:
            payloads.append((role_title, result))
        for name, payload in payloads[:6]:
            got = _records_from_payload(payload)
            if not got:
                continue
            columns, rows = got
            sections.append({"heading": name if name != role_title else role_title,
                             "table": _table_html(columns, rows)})
    except Exception:  # renderer must never fail the delivery on odd payloads
        sections.append({"heading": role_title,
                         "table": '<p class="qb-fb-note">该快照结构暂无法以表格呈现，原始已验证数据保存在任务记录中。</p>'})
    return sections


def render_fallback_document(*, title, level, query, conditions=(), sections=(),
                             sources=(), pending_items=(), data_date="", generated_at="",
                             snapshot_count=0):
    """Render the complete zero-JS fallback HTML document."""
    level = 1 if int(level or 1) == 1 else 2
    generated_at = generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if level == 1:
        badge = '<span class="qb-fb-badge">SNAPSHOT · 静态快照（不自动更新）</span>'
        source_label = "数据来源：QBS 已验证数据快照"
    else:
        badge = '<span class="qb-fb-badge qb-fb-badge-public">公开信息保底版（实时量化数据暂未接入）</span>'
        source_label = "数据来源：公开资料整理（未经实时数据验证）"
    ranking_title = bool(re.search(r"排名|强弱|榜单|top\s*\d+", str(title or ""), re.I))
    parts = [
        "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">",
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        "<title>%s</title>" % _esc(title),
        "<style>%s</style></head><body>" % _CSS,
        '<main class="qb-fb" data-qb-page-design="%s">' % DESIGN_ID,
        '<header class="qb-fb-hero">', badge,
        "<h1>%s</h1>" % _esc(title),
    ]
    summary_bits = []
    if query:
        summary_bits.append("研究目标：" + scrub_text(query, 200))
    if conditions:
        summary_bits.append("已确认条件：" + "；".join(scrub_text(c, 80) for c in conditions[:5]))
    if summary_bits:
        parts.append('<p class="qb-fb-summary" data-qb-summary>%s</p>' % _esc("。".join(summary_bits) + "。"))
    parts.append('<div class="qb-fb-metarow">%s · 数据日期：%s · 生成时间：%s</div>' % (
        _esc(source_label), _esc(data_date or "以各字段标注为准"), _esc(generated_at)))
    parts.append("</header>")
    # 顶部关键指标：level-1 从快照提取；level-2 说明数据状态。位于首屏（data-qb-metric）。
    parts.append('<section class="qb-fb-metrics">')
    for label, value, as_of in _fallback_metrics(level, sections, snapshot_count):
        date_html = ('<span class="qb-fb-date">%s</span>' % _esc(as_of)) if as_of else ""
        parts.append('<div class="qb-fb-card"><div class="qb-fb-label">%s</div>'
                     '<div class="qb-fb-value" data-qb-metric>%s%s</div></div>' % (_esc(label), _esc(value), date_html))
    parts.append("</section>")
    for section in sections[:MAX_SECTIONS]:
        parts.append('<section class="qb-fb-section"><h2>%s</h2>%s</section>' % (
            _esc(section.get("heading") or "已验证数据"), section.get("table") or ""))
    if pending_items:
        parts.append('<section class="qb-fb-section"><h2>待补齐的数据项</h2><ul class="qb-fb-list">')
        for item in pending_items[:12]:
            parts.append("<li>%s</li>" % _esc(scrub_text(item, 160)))
        parts.append("</ul></section>")
    parts.append('<section class="qb-fb-section"><h2>限制说明</h2><ul class="qb-fb-list">')
    if level == 1:
        parts.append("<li>本页为静态快照交付，展示本轮已核验的数据，不会自动更新。</li>")
        parts.append("<li>各字段以其实际数据日期为准；未覆盖的维度不代表筛选结果为零。</li>")
    else:
        parts.append("<li>本页顶部已标注「公开信息保底版」：实时量化数据暂未接入，页面不包含任何冒充 LIVE 的实时数据。</li>")
        parts.append("<li>研究框架与公开线索仅供研究参考，关键数字待接入实时数据后核验。</li>")
    parts.append("<li>页面可在同一链接上原位升级；不构成投资建议。</li></ul></section>")
    if sources:
        parts.append('<section class="qb-fb-sources" data-qb-sources><h2>数据来源</h2><ol>')
        for source in sources[:12]:
            parts.append("<li>%s（《%s》发布于 %s）</li>" % (
                _esc(source.get("title") or ""), _esc(source.get("publisher") or ""),
                _esc(source.get("published_at") or "日期待核验")))
        parts.append("</ol></section>")
    parts.append('<footer class="qb-fb-footer">QuantBuddy 静态保底交付 · 同一链接后续将原位更新为完整活页</footer>')
    parts.append("</main></body></html>")
    document = "".join(parts)
    return sanitize_document(document)


def _fallback_metrics(level, sections, snapshot_count):
    if level == 1 and sections:
        metrics = []
        for section in sections[:3]:
            metrics.append((section.get("heading") or "已验证数据", "已核验快照", ""))
        return metrics
    if level == 1:
        return [("已验证快照", str(snapshot_count or 0) + " 组", "")]
    return [("数据状态", "公开信息保底版", ""), ("实时数据", "暂未接入", "")]


def snapshots_to_sections(snapshots):
    """snapshots: [{title, data(verified snapshot body), as_of}] → renderer sections."""
    out = []
    for snap in snapshots or []:
        title = scrub_text(snap.get("title") or "已验证数据", 80)
        got = _sections_from_snapshot(snap.get("data") or {}, title)
        if got:
            out.extend(got)
        else:
            out.append({"heading": title,
                        "table": '<p class="qb-fb-note">该快照暂无可呈现的数据行。</p>'})
    return out
