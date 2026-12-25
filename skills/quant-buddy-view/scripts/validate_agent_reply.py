#!/usr/bin/env python3
"""校验终态 contract 对应的最终 Markdown 草稿，防止漏章节、漏链接或泄露敏感信息。"""

import hashlib
import json
import os
import re
import sys

import execution_plan as EP
import delivery_state as DS
import common as C
import reply_template_registry as RTR
from reply_host_metadata import split_host_metadata


_URL_RE = re.compile(r"https?://[^\s<>`\"'()\[\]]+", re.IGNORECASE)
_ALLOWED_UPPER_CODES = frozenset({
    "PE_TTM", "PB_MRQ", "PS_TTM", "PCF_TTM", "EV_EBITDA", "A_SHARE", "HK_STOCK", "US_STOCK",
    "WS_TEST_OK", "ISO_8601", "UTC_PLUS_8", "CSI_300", "CSI_500", "CSI_1000", "SSE_50",
})
_ALLOWED_SNAKE_IDENTIFIERS = frozenset({
    "self_iv", "self_delta", "self_gamma", "self_theta", "self_vega", "self_rho",
    "pe_ttm", "pe_lyr", "pb_mrq", "ps_ttm", "pcf_ttm", "ev_ebitda",
    "roe_ttm", "roa_ttm", "eps_ttm", "bps_mrq", "dps_ttm",
    "pct_chg", "turnover_rate", "market_cap", "float_market_cap", "total_mv", "circ_mv",
    "dividend_yield", "net_profit", "net_profit_yoy", "revenue_yoy", "gross_margin", "net_margin",
    "free_cash_flow", "operating_cash_flow", "total_revenue",
    "close", "open", "high", "low", "volume", "amount", "trade_date", "pre_close", "adj_close",
    "vol_ratio", "net_inflow", "main_inflow", "north_inflow", "limit_up", "limit_down",
    "max_drawdown", "sharpe_ratio", "annual_return", "win_rate",
    "impl_vol", "hist_vol", "hv_20", "hv_60", "iv_rank", "iv_percentile",
    "put_call_ratio", "strike_price", "expiry_date", "days_to_expiry",
    "ma_5", "ma_10", "ma_20", "ma_60", "ma_120", "ma_250", "ema_12", "ema_26",
    "macd_dif", "macd_dea", "rsi_6", "rsi_12", "rsi_14", "kdj_k", "kdj_d", "kdj_j",
    "boll_upper", "boll_mid", "boll_lower",
    "a_share", "hk_stock", "us_stock", "csi_300", "csi_500", "csi_1000", "sse_50",
})
_INTERNAL_ERROR_CODE_RE = re.compile(
    r"\b[A-Z]{2,}(?:_[A-Z0-9]+)*_(?:REQUIRED|MISSING|INVALID|MISMATCH|FAILED|"
    r"ERROR|FORBIDDEN|BLOCKED|CONFLICT|UNKNOWN|STALE|UNAVAILABLE|DENIED|"
    r"REJECTED|INCOMPLETE|EXPIRED|EXHAUSTED|NOT_SATISFIED|NOT_FOUND|INTERRUPTED|OVERFLOW)\b"
)
_INTERNAL_TOKEN_RE = re.compile(
    r"\b(?:rank_order|rank_limit|route_binding|plan_hash|expected_revision|QBV_STATE_ROOT|"
    r"require_live_data|live_data_mode|validation_receipt_file|validation_receipts|"
    r"snapshot_roles|runtime_roles|role_id|params_file|next_action|presentation_origin|"
    r"recover_delivery|compose_page|publish_verified|publish_final|validate_agent_reply|"
    r"runMultiFormulaBatchStream|qbs_bridge|static_page\.py|degraded_plan_hash|"
    r"contract_sha256|draft_file|research_status|delivery_kind|partial_research|"
    r"verified_snapshot|researched_static|degraded_live_fallback|write_outcome|failure_stage)\b"
)
_INTERNAL_PHRASE_RE = re.compile(
    r"机器保底版式|手写\s*presentation|data-qb-sources|"
    r"/work/[0-9a-f]{16,}/[^\s`\"'<>）)]+|"
    r"(?:^|[\s`\"'（(])output/pages/[^\s`\"'<>）)]+\.html",
    re.IGNORECASE,
)
_INTERNAL_ASSIGNMENT_RE = re.compile(
    r"(?<![A-Za-z0-9_])([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\s*=\s*([A-Za-z0-9_.-]+)\b"
)
# R4-M1 (H2)：冒号形态内部状态泄露（snake_case: true|false|healthy|...）。
# 纯数字值不会命中（值限定为状态词），金融术语键由 allowed 白名单豁免。
_COLON_STATUS_VALUES = (
    r"true|false|healthy|partial|complete|live|snapshot|static|fallback|ok|failed"
)
_INTERNAL_COLON_STATUS_RE = re.compile(
    r"(?<![A-Za-z0-9_])([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\s*[:：]\s*"
    r"(?:" + _COLON_STATUS_VALUES + r")\b",
    re.IGNORECASE,
)
# 单词内部键（无下划线）的冒号状态对，例如 `verified: true|false`。
_INTERNAL_SINGLE_KEY_COLON_RE = re.compile(
    r"(?<![A-Za-z0-9_])(verified|published|written|reachable|is_live|degraded|live|mode|state|status)\s*[:：]\s*"
    r"(?:" + _COLON_STATUS_VALUES + r")\b",
    re.IGNORECASE,
)
# SHA256[:=] <hex>：纯数字串不误伤（十六进制串必须含至少一个 a-f 字母）。
_SHA256_COLON_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:sha[-_]?256)\s*[:：=]\s*([0-9a-fA-F]{8,64})\b",
    re.IGNORECASE,
)
_BACKTICK_SNAKE_RE = re.compile(
    r"(?<!`)`([a-zA-Z][a-zA-Z0-9]*(?:_[a-zA-Z0-9]+)+)`(?!`)"
)


def _internal_implementation_leakage(draft, contract=None):
    masked = _URL_RE.sub(" ", str(draft or ""))
    if not masked.strip():
        return []
    allowed_ident = set(_ALLOWED_SNAKE_IDENTIFIERS)
    if isinstance(contract, dict) and contract.get("require_page_id_in_reply") is True:
        allowed_ident.add("page_id")
        page_id = str(contract.get("page_id") or "").strip().lower()
        if page_id:
            allowed_ident.add(page_id)
    findings = []
    for m in _INTERNAL_ERROR_CODE_RE.finditer(masked):
        if m.group(0) not in _ALLOWED_UPPER_CODES:
            findings.append(m.group(0))
    for m in _INTERNAL_TOKEN_RE.finditer(masked):
        findings.append(m.group(0))
    for m in _INTERNAL_PHRASE_RE.finditer(masked):
        findings.append(m.group(0))
    for m in _INTERNAL_ASSIGNMENT_RE.finditer(masked):
        key = m.group(1)
        if len(key) >= 4 and key.lower() not in allowed_ident:
            findings.append(m.group(0))
    for m in _INTERNAL_COLON_STATUS_RE.finditer(masked):
        key = m.group(1)
        if len(key) >= 4 and key.lower() not in allowed_ident:
            findings.append(m.group(0))
    for m in _INTERNAL_SINGLE_KEY_COLON_RE.finditer(masked):
        findings.append(m.group(0))
    for m in _SHA256_COLON_RE.finditer(masked):
        if any(ch in "abcdefABCDEF" for ch in m.group(1)):  # 纯数字串不误伤
            findings.append(m.group(0))
    for m in _BACKTICK_SNAKE_RE.finditer(masked):
        ident = m.group(1)
        if len(ident) >= 4 and ident.lower() not in allowed_ident:
            findings.append(ident)
    if "`page_id`" in masked and "page_id" not in allowed_ident:
        findings.append("`page_id`")
    return findings


_HEADING_RE = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)
_FENCED_MARKDOWN_RE = re.compile(r"```markdown\s*(.*?)```", re.IGNORECASE | re.DOTALL)
_UNRESOLVED_FIELD_RE = re.compile(r"\{[^{}\r\n]+\}")
_TABLE_SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")
_LIVE_PAGE_UPGRADE_HINT = "若效果不满意，页面可进一步升级"
# R5-v19 缺陷 3：最终回复禁止以校验/发布元话术开头（模型常在 valid=true 后
# 复述"校验通过 / valid=true / validated_markdown / 以下是最终交付"等工程说明）。
# 只检查首个非空行，避免误伤正文中对数据状态的正常业务描述。
_META_PREAMBLE_RE = re.compile(
    r"校验通过|已?通过(?:回复)?校验|回复校验|已通过(?:公网)?验收|已通过验收并(?:成功)?发布|"
    r"页面已发布并|活页已发布并|valid\s*=\s*(?:true|True|真)|validated_markdown|"
    r"以下[是为]\s*最终交付",
    re.IGNORECASE,
)
_FINAL_REPLY_INSTRUCTION = (
    "最终回复直接以 validated_markdown 的原文开头：第一行必须是页面业务标题或正文首句；"
    "严禁在开头或任何位置添加“校验通过 / valid=true / validated_markdown / 页面已通过验收 / "
    "以下是最终交付”等工程元说明，也不复述工具返回的字段值。"
)


def _meta_preamble_errors(draft):
    lines = [line.strip() for line in str(draft or "").splitlines() if line.strip()]
    if lines and _META_PREAMBLE_RE.search(lines[0]):
        return [{
            "code": "META_PREAMBLE_FORBIDDEN",
            "message": "最终回复第一行是校验/发布元话术。删除全部“校验通过 / valid=true / "
                       "validated_markdown / 以下是最终交付”等元说明，直接以 validated_markdown "
                       "的业务标题或正文开头输出。",
            "first_line": lines[0][:120],
        }]
    return []
_MISSING_VALUES = {"", "--", "—", "本轮未返回", "不适用", "n/a", "na"}
_SENSITIVE_PATTERNS = [
    ("windows_local_path", re.compile(r"(?i)(?:^|[\s(])(?:[a-z]:\\|file:///)")),
    ("unix_local_path", re.compile(r"(?:^|[\s(])/(?:Users|home|tmp|var/tmp)/")),
    ("api_key", re.compile(r"(?i)\bapi[_ -]?key\b\s*[:=]")),
    ("authorization", re.compile(r"(?i)\bauthorization\b\s*[:=]")),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{8,}")),
    ("signature", re.compile(r"(?i)\bsignature(?:_hash)?\b\s*[:=]")),
]


def _read_json_or_object(params, key, file_key):
    value = params.get(key)
    if isinstance(value, dict):
        return value
    path = params.get(file_key)
    if not path:
        return None
    with open(path, "r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def _read_text(params, key, file_key):
    value = params.get(key)
    if isinstance(value, str):
        return value
    path = params.get(file_key)
    if not path:
        return ""
    with open(path, "r", encoding="utf-8-sig") as handle:
        return handle.read()


def _required_headings(template_ref):
    policy = RTR.get_reply_render_policy(template_ref)
    if isinstance(policy, dict):
        return list(policy.get("required_sections") or [])
    return RTR.get_template_headings(template_ref)


def _is_missing_value(value):
    normalized = re.sub(r"[。；;，,]+$", "", str(value or "").strip()).lower()
    return normalized in _MISSING_VALUES


def _section_bodies(draft):
    matches = list(_HEADING_RE.finditer(draft or ""))
    sections = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(draft)
        sections.append({
            "heading": match.group(1).strip(),
            "body": draft[match.end():end].strip(),
            "position": match.start(),
        })
    return sections


def _split_table_row(line):
    text = str(line or "").strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|"):
        text = text[:-1]
    return [cell.strip() for cell in text.split("|")]


def _markdown_tables(draft):
    lines = str(draft or "").splitlines()
    tables = []
    index = 0
    while index + 1 < len(lines):
        header = _split_table_row(lines[index]) if "|" in lines[index] else []
        separator = _split_table_row(lines[index + 1]) if "|" in lines[index + 1] else []
        if (
            len(header) >= 2
            and len(separator) == len(header)
            and all(_TABLE_SEPARATOR_CELL_RE.match(cell) for cell in separator)
        ):
            rows = []
            cursor = index + 2
            while cursor < len(lines) and "|" in lines[cursor]:
                row = _split_table_row(lines[cursor])
                if len(row) != len(header):
                    break
                rows.append(row)
                cursor += 1
            tables.append({"headers": header, "rows": rows, "line": index + 1})
            index = cursor
            continue
        index += 1
    return tables


def _placeholder_only(body):
    text = re.sub(r"[`*_>#\-+\[\]()]", " ", str(body or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return _is_missing_value(text)


# ── R4-M1 (1.3)：页面—回复关键数字一致性软校验（QBV_R4_NUMERIC_CONSISTENCY，默认 1）──
_NUMERIC_CONSISTENCY_METRICS = (
    # (metric key, 中文/常用正文关键词, 数值提取时的正负号语境)
    ("close", r"收盘价|收盘|价格|现价|报\s*价?|股价"),
    ("pct_chg", r"涨跌幅|涨跌|涨幅|跌幅|涨|跌"),
    ("pe_ttm", r"PE(?:\s*_?TTM)?|市盈率"),
    ("pe", r"PE(?:\s*_?TTM)?|市盈率"),
)
_NUMERIC_TOKEN_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")
# 明显偏差阈值：正文数值与快照相对偏差超过该值视为矛盾（合理四舍五入不受影响）。
_NUMERIC_MISMATCH_REL_TOL = 0.15
# 数量级保护：只在正文数值与快照处于可比量级（|ratio| ≤ 12）时才判定为同一指标，
# 避免把"PE 22.5" 与 "价格 1520" 之类不同指标互相误伤；约一个数量级以内的错
# （如漏写一位数字的 152 vs 1520）仍视为同一指标的数量级偏差。
_NUMERIC_ORDER_SCALE = 12.0


def numeric_consistency_enabled():
    """软校验开关；默认开启，设 QBV_R4_NUMERIC_CONSISTENCY=0/false/off/no 关闭。"""
    return str(os.environ.get("QBV_R4_NUMERIC_CONSISTENCY", "1")).strip().lower() not in (
        "0", "false", "off", "no")


def _extract_numbers(line):
    """Extract numeric tokens, stripping thousands separators (1,520.00 → 1520.00)."""
    cleaned = re.sub(r"(?<=\d),(?=\d)", "", line)
    return [float(tok) for tok in _NUMERIC_TOKEN_RE.findall(cleaned)]


def _normalize_pct_candidates(line, candidates):
    """Normalize percent writing: 1.2% / 0.012 both compare against a -1.2-style snapshot.

    跌/下降 direction words apply a negative sign to unsigned candidates.
    """
    if not candidates:
        return candidates
    normalized = []
    for value in candidates:
        normalized.append(value / 100.0 if abs(value) > 1.5 else value)
    if re.search(r"跌|下降|回落", line) and all(v > 0 for v in normalized):
        normalized = [-v for v in normalized]
    return normalized


def numeric_consistency_warnings(draft, snapshot):
    """Compare explicit reply numbers against a verified snapshot summary.

    ``snapshot`` 形如 ``{"贵州茅台": {"close": 1520.0, "pct_chg": -1.2, "pe_ttm": 21.3}}``
    （或单资产时省略资产层）。仅当同一句/同一行中同时出现资产名、指标关键词和
    与快照同量级的数值时才检查；合理四舍五入与百分比写法（-1.2% / -0.012）均不
    误报。返回结构化告警项列表（软告警，不作为 validate_reply 失败依据）。
    """
    text = str(draft or "")
    if not text or not isinstance(snapshot, dict):
        return []
    snapshot_assets = {
        name: metrics for name, metrics in snapshot.items()
        if isinstance(metrics, dict)
    } if all(not isinstance(v, (int, float)) for v in snapshot.values()) else {
        "": {k: v for k, v in snapshot.items() if isinstance(v, (int, float))}
    }
    warnings = []
    seen = set()
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("http"):
            continue
        for asset, metrics in snapshot_assets.items():
            if asset and asset not in stripped:
                continue
            for metric_key, keyword_re in _NUMERIC_CONSISTENCY_METRICS:
                if metric_key not in metrics:
                    continue
                if metric_key == "pe" and "pe_ttm" in metrics:
                    continue
                if not re.search(keyword_re, stripped, re.IGNORECASE):
                    continue
                snapshot_value = float(metrics[metric_key])
                reply_candidates = _extract_numbers(stripped)
                if metric_key == "pct_chg":
                    reply_candidates = _normalize_pct_candidates(stripped, reply_candidates)
                for reply_value in reply_candidates:
                    if snapshot_value == 0:
                        continue
                    ratio = abs(reply_value / snapshot_value) if snapshot_value else 0
                    if ratio > _NUMERIC_ORDER_SCALE or ratio < 1.0 / _NUMERIC_ORDER_SCALE:
                        continue  # 不同量级：大概率是别的指标，不判定
                    deviation = abs(reply_value - snapshot_value) / max(abs(snapshot_value), 1e-9)
                    if deviation <= _NUMERIC_MISMATCH_REL_TOL:
                        continue
                    item = {
                        "code": "NUMERIC_CONSISTENCY_MISMATCH",
                        "metric": metric_key,
                        "snapshot_value": snapshot_value,
                        "reply_value": reply_value,
                        "asset": asset or None,
                        "line": stripped[:120],
                    }
                    fingerprint = (asset, metric_key, reply_value)
                    if fingerprint not in seen:
                        seen.add(fingerprint)
                        warnings.append(item)
    return warnings


def _ranking_position_errors(draft):
    """Avoid undefined rank buckets in time-window comparisons.

    Prefer verifiable positions; a rank elsewhere in a sentence does not
    establish the position of every asset named in that sentence.
    """
    for sentence in draft.splitlines():
        has_window = re.search(r'近\s*\d+\s*(?:个交易日|交易日|日|月|年)|[短中长]期|排名|排序', sentence)
        if has_window and re.search(r'居中|处于中游|靠前|靠后|居前|居后', sentence):
            return [{'code':'RANK_POSITION_EVIDENCE_REQUIRED', 'message':'删除排名中的“靠前/靠后/居前/居后/居中/处于中游”等未定义分组。逐个资产从各窗口完整截面计算名次，改写为“近N日第X/M名”；同一句中其他资产的名次不能充当当前资产的依据，也不能由收益为正或不同窗口收益大小推断排名。没有排名证据就只报告已核验数值。'}]
    return []


def _rank_membership_errors(contract, draft):
    """Check explicit top/bottom membership claims against public chart evidence."""
    evidence = contract.get('ranking_evidence') or {}
    groups = evidence.get('groups') or []
    def name(value):
        return re.sub(r'I?[（(]申万[）)]$', '', str(value)).strip()
    def period(value):
        matches = list(re.finditer(r'近\s*(\d+)\s*(?:个交易日|交易日|日)|观察日|当日|单日', value))
        if not matches:
            return None
        return 'days:' + matches[-1][1] if matches[-1][1] else 'observation_day'
    assets = {name(v) for v in evidence.get('assets') or []} - {''}
    errors = []
    for line in draft.splitlines():
        if re.search(r'最弱[^|。\n]{0,80}升序[^|。\n]{0,15}(?:后|末|最后)\s*\d+', line.replace('|', ' ')):
            errors.append({'code':'RANK_DIRECTION_CONFLICT', 'message':'最弱榜是原值升序取前N（或降序取后N），不能写升序取后N。'})
        for claim in re.finditer(r'(最强|最弱)\s*(\d+)\s*(?:个)?(?:行业)?(?:中|里|内)', line):
            kind = 'top' if claim[1] == '最强' else 'bottom'
            n = int(claim[2]); window = period(line[:claim.start()])
            matches = [g for g in groups if g.get('kind') == kind and g.get('limit') == n
                       and (window is None or period(str(g.get('title') or '')) == window)]
            tail = re.split(r'[。；;]|(?:最近)?观察日|近\s*\d+\s*(?:个交易日|交易日|日)|最强|最弱', line[claim.end():], maxsplit=1)[0]
            mentioned = {asset for asset in assets if asset in tail}
            if not groups or len(matches) != 1:
                errors.append({'code':'RANK_MEMBERSHIP_EVIDENCE_REQUIRED', 'message':'榜单成员举例须对应已验收公开图表的明确窗口、最强/最弱与项数；读取contract.ranking_evidence或删除该举例。'})
                continue
            members = {name(v) for v in matches[0].get('members') or []}
            wrong = sorted(mentioned - members)
            if wrong:
                errors.append({'code':'RANK_MEMBERSHIP_MISMATCH', 'message':'举例资产不属于公开图表的该榜单；按ranking_evidence修正或删除举例。',
                               'chart':matches[0]['title'], 'invalid_assets':wrong, 'verified_members':sorted(members)})
    return errors


def _refresh_promise_errors(draft):
    for sentence in re.split(r'[。；;\n]', draft):
        if re.search(r'交易(?:时段|时间)内[^。；;\n]{0,30}(?:为|是|代表)[^。；;\n]{0,12}盘中(?:最新值|截面|数据)', sentence) and not re.search(r'不代表|不能|未确认|未核实|未必|不一定', sentence):
            return [{'code':'UNVERIFIED_INTRADAY_CLAIM', 'message':'交易时段内刷新不等于上游字段盘中更新。默认说明：数据日期按来源返回，未确认本字段的盘中/收盘状态；只有具体字段更新频率与观测时点证据才能另述。'}]
        if re.search(r'收盘后[^。；;\n]{0,20}(?:即|就|必然|保证)[^。；;\n]{0,20}(?:收盘|最新|当日)', sentence) and not re.search(r'不能|不保证|无法保证|未必|不一定', sentence):
            return [{'code':'UNVERIFIED_REFRESH_PROMISE', 'message':'刷新仅保证重新请求数据，不能承诺收盘后即返回当日收盘数据；按字段实际日期和已核验刷新频率说明。'}]
    return []


def _comparison_extrema_errors(draft):
    """Check explicit valuation superlatives against the reply's comparison table.

    This is a bounded consistency check, not a substitute for source-data or
    business review. Unknown prose/metrics are not guessed.
    """
    errors = []
    prose = '\n'.join(line for line in draft.splitlines() if '|' not in line)
    for table in _markdown_tables(draft):
        if table['headers'][0] not in ('标的', '资产', '股票'):
            continue
        columns = {}
        assets = [row[0].replace('**', '').strip() for row in table['rows']]
        for index, header in enumerate(table['headers'][1:], 1):
            metric = next((name for name in ('PE', 'PB', 'PS') if re.fullmatch(name+r'(?:\(TTM\)|（TTM）)?', header, re.I)), None)
            if not metric:
                continue
            values = {}
            for asset, row in zip(assets, table['rows']):
                cell = row[index].replace(',', '').replace('**', '').strip()
                match = re.fullmatch(r'(-?\d+(?:\.\d+)?)\s*(?:倍)?', cell)
                if match:
                    values[asset] = float(match.group(1))
            if len(values) >= 2:
                columns[metric] = values
        for asset in assets:
            if not asset:
                continue
            pattern = re.escape(asset)+r'([^。；;|\n]{0,70}?)(最高|最低)'
            for claim in re.finditer(pattern, prose):
                words, direction = claim.groups()
                if re.search(r'不|并非|未必|可能|如果|若', words) or any(other != asset and other in words for other in assets):
                    continue
                metrics = [metric for metric in columns if re.search(r'\b'+metric+r'\b', words, re.I)]
                if not metrics and re.search(r'估值.{0,6}(?:都|均|全部)', words):
                    metrics = list(columns)
                for metric in metrics:
                    values = columns[metric]
                    if asset not in values:
                        continue
                    extremum = (max if direction == '最高' else min)(values.values())
                    if values[asset] != extremum:
                        winners = '、'.join(name for name, value in values.items() if value == extremum)
                        errors.append({'code':'COMPARISON_EXTREME_MISMATCH',
                            'message':f'{asset}的{metric}不是{direction}；表内{direction}为{winners}（{extremum:g}倍）。请修正正文结论，保留已核验数值。'})
    return errors


def _render_policy_errors(template_ref, policy, draft, sections):
    errors = []
    canonical = RTR.get_reply_render_policy(template_ref)
    if not isinstance(policy, dict) or policy.get("version") != RTR.POLICY_VERSION or not canonical:
        return None, [{"code": "REPLY_RENDER_POLICY_INVALID", "message": "终态 contract 的回复裁剪策略无效或模板未注册"}]
    policy = canonical
    required = policy["required_sections"]
    optional = policy["optional_sections"]
    present = [item["heading"] for item in sections]
    present_set = set(present)

    for heading in required:
        if heading not in present_set:
            errors.append({"code": "REQUIRED_SECTION_MISSING", "message": f"缺少必填章节：## {heading}"})
    for group in policy["at_least_one_groups"]:
        if not present_set.intersection(group):
            errors.append({
                "code": "AT_LEAST_ONE_SECTION_REQUIRED",
                "message": "以下章节至少展示一个：" + " / ".join(group),
                "sections": group,
            })

    template_order = {heading: index for index, heading in enumerate(RTR.get_template_headings(template_ref))}
    displayed_template_sections = [heading for heading in present if heading in template_order]
    if displayed_template_sections != sorted(displayed_template_sections, key=template_order.get):
        errors.append({"code": "SECTION_ORDER_INVALID", "message": "已展示章节未保持回复模板中的原始顺序"})

    for item in sections:
        if item["heading"] in optional and _placeholder_only(item["body"]):
            errors.append({
                "code": "EMPTY_OPTIONAL_SECTION",
                "message": f"可选章节只有空值占位，应删除：## {item['heading']}",
                "section": item["heading"],
            })

    for table in _markdown_tables(draft):
        rows = table["rows"]
        if not rows:
            continue
        if policy["omit_all_missing_columns"]:
            for column_index in range(1, len(table["headers"])):
                if all(_is_missing_value(row[column_index]) for row in rows):
                    errors.append({
                        "code": "EMPTY_TABLE_COLUMN",
                        "message": f"表格整列为空，应删除：{table['headers'][column_index]}",
                        "column": table["headers"][column_index],
                        "line": table["line"],
                    })
        if policy["omit_all_missing_rows"]:
            for row in rows:
                if all(_is_missing_value(cell) for cell in row[1:]):
                    errors.append({
                        "code": "EMPTY_TABLE_ROW",
                        "message": f"表格整行无有效指标，应删除：{row[0]}",
                        "row": row[0],
                        "line": table["line"],
                    })

    return policy, errors


def _read_hashed_evidence(contract):
    evidence_file = str(contract.get("reply_data_evidence_file") or "").strip()
    expected_sha256 = str(contract.get("reply_data_evidence_sha256") or "").strip().lower()
    if not evidence_file or not expected_sha256:
        return None, {
            "code": "REPLY_DATA_EVIDENCE_REQUIRED",
            "message": "严格数据回复模板缺少 reply_data_evidence_file / SHA256",
        }
    try:
        with open(evidence_file, "rb") as handle:
            payload = handle.read()
    except OSError as exc:
        return None, {"code": "REPLY_DATA_EVIDENCE_UNREADABLE", "message": str(exc)}
    actual_sha256 = hashlib.sha256(payload).hexdigest()
    if actual_sha256 != expected_sha256:
        return None, {
            "code": "REPLY_DATA_EVIDENCE_HASH_MISMATCH",
            "message": "回复证据文件哈希不匹配",
            "expected_sha256": expected_sha256,
            "actual_sha256": actual_sha256,
        }
    try:
        evidence = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, {"code": "REPLY_DATA_EVIDENCE_INVALID", "message": str(exc)}
    if not isinstance(evidence, dict) or evidence.get("version") != "reply_data_evidence_v1":
        return None, {"code": "REPLY_DATA_EVIDENCE_INVALID", "message": "回复证据版本无效"}
    if evidence.get("template_ref") != contract.get("template_ref"):
        return None, {"code": "REPLY_DATA_EVIDENCE_TEMPLATE_MISMATCH", "message": "回复证据与模板不匹配"}
    return evidence, None


def _section_line_candidates(body, label):
    label = str(label or "").strip().lower()
    if not label:
        return []
    return [line for line in str(body or "").splitlines() if label in line.lower()]


def _render_token_in_line(token, line):
    token = str(token or "").strip()
    if not token:
        return False
    if re.fullmatch(r"[-+]?\d+(?:\.\d+)?", token):
        normalized = token.rstrip("0").rstrip(".") if "." in token else token
        number = re.escape(normalized)
        if "." in normalized:
            pattern = rf"(?<![\d.]){number}0*(?![\d.A-Za-z])"
        else:
            pattern = rf"(?<![\d.]){number}(?:\.0+)?(?![\d.A-Za-z])"
        return re.search(pattern, line) is not None
    return token in line


def _data_coverage_errors(contract, sections):
    if not RTR.get_reply_data_policy(contract.get("template_ref")):
        return None, []
    evidence, evidence_error = _read_hashed_evidence(contract)
    if evidence_error:
        return None, [evidence_error]
    errors = []
    section_map = {item["heading"]: item["body"] for item in sections}
    fields_by_section = {}
    for field in evidence.get("fields") or []:
        if isinstance(field, dict):
            fields_by_section.setdefault(field.get("section"), []).append(field)
    for heading, metadata in (evidence.get("sections") or {}).items():
        body = section_map.get(heading)
        if body is None:
            continue
        section_fields = fields_by_section.get(heading) or []
        if not section_fields and not str(heading).endswith("综合观察"):
            expected = str((metadata or {}).get("no_data_text") or "").strip()
            if expected and expected not in body:
                errors.append({
                    "code": "NO_DATA_SECTION_TEXT_REQUIRED",
                    "message": f"无数据章节必须使用标准说明：## {heading}",
                    "section": heading,
                    "expected_text": expected,
                })
    for field in evidence.get("fields") or []:
        if not isinstance(field, dict):
            continue
        section = str(field.get("section") or "")
        label = str(field.get("row_label") or "")
        candidates = _section_line_candidates(section_map.get(section, ""), label)
        if not candidates:
            errors.append({
                "code": "AVAILABLE_DATA_OMITTED",
                "message": f"有可用数据但未输出指标：{label}",
                "field_id": field.get("field_id"),
                "section": section,
            })
            continue
        tokens = [str(token) for token in field.get("render_tokens") or [] if str(token)]
        if any(any(_render_token_in_line(token, line) for token in tokens) for line in candidates):
            continue
        if any(re.search(r"(?:^|[|\s])(?:--|—)(?:$|[|\s])", line) for line in candidates):
            errors.append({
                "code": "AVAILABLE_VALUE_REPLACED_WITH_PLACEHOLDER",
                "message": f"指标已有值，不能用 -- 代替：{label}",
                "field_id": field.get("field_id"),
                "section": section,
            })
        else:
            errors.append({
                "code": "AVAILABLE_DATA_OMITTED",
                "message": f"指标行未包含可用值：{label}",
                "field_id": field.get("field_id"),
                "section": section,
            })
    return evidence, errors


def _delivery_constraint_errors(contract, draft):
    policy = contract.get("delivery_policy")
    if not isinstance(policy, dict) or "max_markdown_tables" not in policy:
        return [], None
    max_tables = policy.get("max_markdown_tables")
    if isinstance(max_tables, bool) or not isinstance(max_tables, int) or max_tables < 0:
        return [{
            "code": "DELIVERY_POLICY_INVALID",
            "message": "delivery_policy.max_markdown_tables 必须是非负整数",
        }], None
    table_count = len(_markdown_tables(draft))
    if table_count <= max_tables:
        return [], table_count
    return [{
        "code": "MARKDOWN_TABLE_LIMIT_EXCEEDED",
        "message": f"当前渠道最多允许 {max_tables} 张 Markdown 表格，实际为 {table_count} 张",
        "channel": policy.get("channel"),
        "max_tables": max_tables,
        "actual_tables": table_count,
    }], table_count


def _live_page_delivery_errors(public_url, draft, data_mode=None, *, file_publication=False, link_label=None):
    """Require the share link to be the natural final Markdown block."""
    if not public_url or public_url not in draft:
        return []
    label = "可分享活页" if file_publication else {"verified_snapshot": "可分享静态研究页", "mixed": "可分享活页（部分实时、部分静态）", "static_content_only": "策略与核验方法研究页","researched_static":"可分享研究静态页（公开来源）",'unknown':'可分享研究页（数据模式待核验）'}.get(data_mode, "可分享实时活页")
    if not file_publication and link_label in ('原活页','可分享静态研究页','策略与核验方法研究页','可分享活页（部分实时、部分静态）','可分享实时活页','可分享研究静态页（公开来源）','可分享研究页（数据模式待核验）'):
        label=link_label
    expected = f"{label}：[{public_url}]({public_url})\n{_LIVE_PAGE_UPGRADE_HINT}"
    if str(draft).rstrip().endswith(expected):
        return []
    return [{
        "code": "PUBLIC_URL_NOT_FINAL",
        "message": "公开活页链接必须作为最终两行输出，下一行固定为页面升级提示",
        "expected_final_block": expected,
    }]


def validate_reply(contract_payload, draft):
    submitted_draft = draft
    draft, host_metadata = split_host_metadata(draft)
    contract_payload = contract_payload if isinstance(contract_payload, dict) else {}
    contract = contract_payload.get("agent_reply_contract") if isinstance(contract_payload.get("agent_reply_contract"), dict) else contract_payload
    errors = []
    presentation = contract.get('presentation') or {}
    if contract.get("llm_billing") is True:
        notice = str(contract.get("billing_notice") or "").strip()
        visible = re.sub(r"<!--[\s\S]*?-->|```[\s\S]*?```|~~~[\s\S]*?~~~", "", draft)
        disclosure = "**AI 刷新计费提醒**" + notice
        if not notice or re.sub(r"\s+", "", disclosure) not in re.sub(r"\s+", "", visible):
            errors.append({"code": "LLM_BILLING_NOTICE_REQUIRED", "message": "请在交付链接旁独立展示 **AI 刷新计费提醒**，完整转述 billing_notice；可换行，不可省略收费条件或费用承担方。"})
    if presentation.get('status') == 'degraded':
        titles = {p.get('title') for v in presentation.get('viewports', []) for p in v.get('panels', []) if p.get('state') == 'table_fallback'}
        if not ('表格' in draft or '数据表' in draft) or not ('降级' in draft or '替代' in draft or '代替' in draft):
            errors.append({'code':'PRESENTATION_DEGRADATION_DISCLOSURE_REQUIRED','message':'必须说明图表暂以数据表替代'})
        if any(title and title not in draft for title in titles):
            errors.append({'code':'PRESENTATION_PANEL_DISCLOSURE_REQUIRED','message':'必须说明哪些图表已降级为数据表'})
        if re.search(r'(所有|全部).{0,12}(图表|交互).{0,12}(正常|通过|恢复)', draft):
            errors.append({'code':'PRESENTATION_OVERCLAIM','message':'表格降级不能声称全部图表交互正常'})
    from prose_contract import coverage_errors,research_claim_errors
    coverage_error=coverage_errors(draft)
    if coverage_error: errors.append({'code':coverage_error['error'],'message':coverage_error.get('message','覆盖数量无效')})
    claim_error=research_claim_errors(draft,contract.get('research_status'))
    if claim_error: errors.append({'code':claim_error['error'],'message':claim_error['message']})
    if contract.get("terminal") is not True:
        errors.append({"code": "TERMINAL_CONTRACT_REQUIRED", "message": "缺少 terminal=true 的终态 contract"})
    public_url = str(contract.get("public_url") or "").strip()
    if not public_url:
        errors.append({"code": "PUBLIC_URL_REQUIRED", "message": "终态 contract 缺少 public_url"})
    elif public_url not in draft:
        errors.append({"code": "PUBLIC_URL_MISSING", "message": "最终回复未包含终态 public_url"})
    else:
        errors.extend(_live_page_delivery_errors(public_url, draft, contract.get("delivery_data_mode"), file_publication=contract.get("file_publication_schema") == "qbv_file_publication_v1",link_label=contract.get('delivery_link_label')))

    if contract.get("require_page_id_in_reply") is True:
        page_id = str(contract.get("page_id") or "").strip()
        if not page_id:
            errors.append({"code": "PAGE_ID_REQUIRED", "message": "终态 contract 要求回传 page_id，但 contract 缺少 page_id"})
        elif page_id not in draft.replace(public_url, ""):
            errors.append({"code": "PAGE_ID_MISSING", "message": "最终回复未在公开链接之外单独包含终态 page_id"})

    sections = _section_bodies(draft)
    if contract.get('template_ref') == 'same_page_maintenance_v1':
        changes = next((s['body'] for s in sections if s['heading'] == '本次改动'), '')
        if _placeholder_only(changes):
            errors.append({'code': 'MAINTENANCE_CHANGE_REQUIRED', 'message': '维护确认必须说明本轮实际改动'})
    actual = [item["heading"] for item in sections]
    render_policy = contract.get("reply_render_policy")
    required = []
    optional = []
    if render_policy is not None:
        render_policy, policy_errors = _render_policy_errors(
            contract.get("template_ref"), render_policy, draft, sections
        )
        errors.extend(policy_errors)
        if render_policy:
            required = render_policy["required_sections"]
            optional = render_policy["optional_sections"]
    else:
        required = _required_headings(contract.get("template_ref")) if contract.get("required") else []
        cursor = -1
        for heading in required:
            try:
                index = actual.index(heading, cursor + 1)
            except ValueError:
                errors.append({"code": "REQUIRED_SECTION_MISSING", "message": f"缺少或顺序错误的章节：## {heading}"})
                continue
            cursor = index

    evidence, evidence_errors = _data_coverage_errors(contract, sections)
    errors.extend(evidence_errors)
    if contract.get("required"):
        registry_policy = RTR.get_reply_render_policy(contract.get("template_ref")) if contract.get("template_ref") else None
        for marker in (registry_policy or {}).get("required_markers") or []:
            present = str(marker) in draft
            # Maintenance confirms two negative clauses. The actual public
            # reply may join them with “也未” instead of the template's “或”.
            # Keep this bounded equivalence out of all research contracts.
            if (not present and contract.get('template_ref') == 'same_page_maintenance_v1'
                    and marker == '本轮未开展新研究或重新核算数据'):
                present = bool(re.search(r'本轮未开展新研究[，,、\s]*(?:也未|亦未|且未)重新核算数据', draft))
            if not present:
                errors.append({
                    "code": "REQUIRED_MARKER_MISSING",
                    "message": f"最终回复缺少必填收口标记：{marker}",
                    "marker": marker,
                })
    if contract.get('template_ref') == 'multi_asset_compare_v1':
        errors.extend(_comparison_extrema_errors(draft))
    errors.extend(_ranking_position_errors(draft))
    errors.extend(_rank_membership_errors(contract, draft))
    errors.extend(_refresh_promise_errors(draft))
    delivery_errors, markdown_table_count = _delivery_constraint_errors(contract, draft)
    errors.extend(delivery_errors)

    unresolved = _UNRESOLVED_FIELD_RE.findall(draft)
    if unresolved:
        errors.append({
            "code": "UNRESOLVED_FIELDS",
            "message": "最终回复仍有模板字段未替换；结构性不存在的字段应删除，偶发缺值才可写 --",
            "fields": unresolved[:20],
        })
    errors.extend(_meta_preamble_errors(draft))
    for name, pattern in _SENSITIVE_PATTERNS:
        if pattern.search(submitted_draft):
            errors.append({"code": "SENSITIVE_CONTENT", "message": f"最终回复包含禁止内容：{name}"})
    leakage = _internal_implementation_leakage(draft, contract)
    if leakage:
        errors.append({'code': 'INTERNAL_IMPLEMENTATION_DETAIL',
            'message': '活页交付回复不要暴露内部错误码、配置键或工程流程；请改用自然的业务语言说明结果与边界。',
            'details': leakage[:12]})

    numeric_warnings = []
    if numeric_consistency_enabled() and isinstance(contract.get("verified_snapshot_summary"), dict):
        numeric_warnings = numeric_consistency_warnings(draft, contract["verified_snapshot_summary"])

    result = {
        "code": 0 if not errors else 1,
        "valid": not errors,
        "template_ref": contract.get("template_ref") or None,
        "required_sections": required,
        "errors": errors,
    }
    if numeric_warnings:
        # 软校验：页面—回复数字矛盾以告警暴露，供模型修复，不阻断交付。
        result["numeric_consistency_warnings"] = numeric_warnings
    if render_policy is not None:
        result.update({
            "reply_render_policy": render_policy,
            "optional_sections": optional,
            "present_sections": actual,
            "omitted_optional_sections": [heading for heading in optional if heading not in set(actual)],
        })
    if evidence is not None:
        result["reply_data_evidence_version"] = evidence.get("version")
        result["validated_field_count"] = len(evidence.get("fields") or [])
    if markdown_table_count is not None:
        result["markdown_table_count"] = markdown_table_count
        result["max_markdown_tables"] = contract.get("delivery_policy", {}).get("max_markdown_tables")
    if result["valid"]:
        result["validated_markdown"] = submitted_draft
        result["validated_markdown_sha256"] = hashlib.sha256(submitted_draft.encode("utf-8")).hexdigest()
        # R5-v19 缺陷 3：显式输出指令，防止模型在最终回复首行复述校验状态元话术。
        result["final_reply_instruction"] = _FINAL_REPLY_INSTRUCTION
        if host_metadata:
            result['host_metadata_kind'] = 'codex_memory_citation_v1'
    return result


def _read_hashed_contract(params):
    contract_file = str(params.get("contract_file") or "").strip()
    expected_sha256 = str(params.get("contract_sha256") or "").strip().lower()
    if not contract_file or not expected_sha256:
        return None, {
            "code": "CONTRACT_ARTIFACT_REQUIRED",
            "message": "必须使用发布器返回的 contract_file 和 contract_sha256",
        }
    with open(contract_file, "rb") as handle:
        payload = handle.read()
    actual_sha256 = hashlib.sha256(payload).hexdigest()
    if actual_sha256 != expected_sha256:
        return None, {
            "code": "CONTRACT_HASH_MISMATCH",
            "message": "contract 文件已变化，拒绝验证手工重建或篡改的 contract",
            "expected_sha256": expected_sha256,
            "actual_sha256": actual_sha256,
        }
    return json.loads(payload.decode("utf-8")), None



def main():
    params = C.read_params(sys.argv[1:], env_var="REPLY_PARAMS")
    try:
        contract, contract_error = _read_hashed_contract(params)
        draft = _read_text(params, "draft", "draft_file")
        if contract_error:
            result = {"code": 1, "valid": False, "errors": [contract_error]}
        elif not contract or not draft:
            result = {"code": 1, "valid": False, "errors": [{"code": "INPUT_REQUIRED", "message": "需要 contract/contract_file 和 draft/draft_file"}]}
        else:
            result = validate_reply(contract, draft)
            task = str(params.get("task_id") or params.get("cleanup_task_id") or "")
            plan = EP.load(task) if task else None
            raw_contract = contract.get("agent_reply_contract") if isinstance(contract.get("agent_reply_contract"), dict) else contract
            import maintenance_reply as MR
            if result.get('valid') and raw_contract.get('template_ref') == MR.TEMPLATE:
                MR.check_binding(raw_contract, task)
            if result.get('valid') and task and not plan and C.task_temp_path(task, DS.FILE).is_file():
                import static_page as SP
                _, _, plan = SP._load_direct_maintenance_delivery(task, raw_contract.get('page_id'))
            if result.get("valid") and plan:
                if raw_contract.get("page_id") != plan["target_page_id"]:
                    raise EP.PlanError("REPLY_PAGE_CONFLICT", "回复合同与任务目标页不同")
                result["delivery_state"] = DS.finish_reply(plan, params["contract_sha256"], result["validated_markdown_sha256"])
            if result.get("valid") and params.get("cleanup_task_id"):
                result["cleaned_temp_files"] = C.cleanup_task_temp_files(params.get("cleanup_task_id"))
    except EP.PlanError as exc:
        result = {"code": 1, "valid": False, "errors": [{"code": exc.code, "message": str(exc)}]}
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result = {"code": 1, "valid": False, "errors": [{"code": "INPUT_ERROR", "message": str(exc)}]}
    C.emit(result, out_name="reply_validation_out.txt")
    sys.exit(0 if result.get("code") == 0 else 1)


if __name__ == "__main__":
    main()
