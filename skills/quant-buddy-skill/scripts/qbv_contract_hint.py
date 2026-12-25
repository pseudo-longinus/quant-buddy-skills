# -*- coding: utf-8 -*-
"""QBS-4：QBS 取数成功后自动输出 qbv_contract_hint 授权合同草稿（补丁 B-QBS 侧）。

当 fast_query / query_kline / fast_query_minute / fast_query_minute_range /
fast_query_minute_range_multi / runMultiFormulaBatchStream 返回 code==0 且成功时，
基于本次已验证通过的真实参数与结果形态，生成轻量 qbv_contract_hint 附加到返回信封
（Additive-Only，不破坏任何既有字段）：

- 查询类接口 → Data Grant 注册草稿（kind/payload，与 quant-buddy-view
  scripts/grant_capabilities.py 的合法合同格式一致，草稿应能通过 contract_errors()）；
- 批算接口 → Formula Package 草稿（begin_date/use_minute_data/推荐
  reads[].read_mode/validation_receipt_file）。

体积硬约束：qbv_contract_hint 序列化后 ≤ 600 bytes；超过 10 个标的/字段自动
折叠摘要并指向本次调用参数/收据，防止撑大 LLM 上下文。
"""

import json

_HINT_BUDGET_BYTES = 600
_FOLD_THRESHOLD = 10

# 查询类工具 → Grant kind（与 quant-buddy-view grant_capabilities.TOOL_BY_KIND 对齐）
_GRANT_KIND_BY_TOOL = {
    "fast_query": "fast_query",
    "query_kline": "query_kline",
    "fast_query_minute": "fast_query_minute",
    "fast_query_minute_range": "fast_query_minute_range",
    "fast_query_minute_range_multi": "fast_query_minute_range_multi",
}

_BATCH_TOOLS = {"runMultiFormulaBatchStream"}

_QBV_HINT_TOOLS = set(_GRANT_KIND_BY_TOOL) | _BATCH_TOOLS

# fast_query_minute 授权字段必须是 OHLCVA 白名单（与 view 端 grant_capabilities
# MINUTE_FIELDS 键集一致，保证草稿可通过 contract_errors()）
_MINUTE_FIELDS_WHITELIST = {
    "open", "high", "low", "close", "volume", "amount", "money",
    "开盘价", "最高价", "最低价", "收盘价", "最新价", "现价", "当前价",
    "成交量", "成交额",
}

_QUICK_HINT_NOTE = "草稿仅提示合同形状；注册前仍须按 quant-buddy-view 规则先验证再注册"


def _json_bytes(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _fold_list(values, keep=3):
    """>10 个元素折叠为摘要：保留前 keep 个样例并标注总数。"""
    values = list(values or [])
    if len(values) <= _FOLD_THRESHOLD:
        return values
    return {
        "_folded": True,
        "count": len(values),
        "sample": values[:keep],
        "note": "完整清单以本次调用参数/收据为准",
    }


def _fit_budget(hint, max_bytes=_HINT_BUDGET_BYTES):
    """超预算时逐级折叠，直至 ≤ max_bytes 或只剩最小骨架。"""
    if _json_bytes(hint) <= max_bytes:
        return hint
    folded = json.loads(json.dumps(hint, ensure_ascii=False))  # deep copy
    payload = folded.get("payload") if isinstance(folded.get("payload"), dict) else None
    if payload is not None:
        for key in list(payload.keys()):
            if isinstance(payload[key], list):
                payload[key] = _fold_list(payload[key])
                if _json_bytes(folded) <= max_bytes:
                    return folded
    if payload is not None and _json_bytes(folded) > max_bytes:
        folded["payload"] = {
            "_folded": True,
            "kind": folded.get("kind"),
            "note": "参数较长已折叠；完整合同以本次调用参数与 validation receipt 为准",
        }
        if _json_bytes(folded) <= max_bytes:
            return folded
    if _json_bytes(folded) > max_bytes:
        folded = {
            "type": folded.get("type") or "data_grant_draft",
            "kind": folded.get("kind"),
            "draft": "folded",
            "note": "本次返回较大，合同草稿已折叠；以本次调用参数与收据为准，先验证再注册",
        }
    return folded


def _normalize_date(value):
    """YYYYMMDD(int/str) → YYYY-MM-DD；已合法则原样返回，失败返回 None。"""
    import re
    from datetime import datetime
    if value is None:
        return None
    text = str(value).strip()
    if re.fullmatch(r"[0-9]{8}", text):
        try:
            return datetime.strptime(text, "%Y%m%d").strftime("%Y-%m-%d")
        except ValueError:
            return None
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        return text
    return None


def _grant_payload_for(tool_name, params):
    """按工具从已验证参数构造 Data Grant payload；返回 None 表示无法安全成稿。"""
    params = params if isinstance(params, dict) else {}
    kind = _GRANT_KIND_BY_TOOL[tool_name]

    if kind == "fast_query":
        payload = {}
        for key in ("assets", "query_type", "fields", "window_days", "start_date", "end_date", "result_mode"):
            if params.get(key) is not None:
                payload[key] = params[key]
        if not isinstance(payload.get("assets"), list) or not payload.get("assets"):
            return None
        payload["assets"] = [str(a) for a in payload["assets"]][:64]
        if not payload.get("fields") and not payload.get("query_type"):
            return None
        return payload

    if kind == "query_kline":
        # Grant payload 只含 begin_date/limit_candles/indicators，禁止 asset/ticker
        payload = {}
        if params.get("begin_date") is not None:
            begin = params["begin_date"]
            import re
            if isinstance(begin, int) and not isinstance(begin, bool):
                payload["begin_date"] = begin
            elif isinstance(begin, str) and re.fullmatch(r"[0-9]{8}", begin.strip()):
                payload["begin_date"] = int(begin.strip())
        limit = params.get("limit_candles")
        if isinstance(limit, int) and not isinstance(limit, bool) and 1 <= limit <= 2000:
            payload["limit_candles"] = limit
        indicators = params.get("indicators")
        if isinstance(indicators, list) and indicators:
            # 与 view 端 kline_contract.normalized_indicators 同规则，过滤非法指标
            import re
            kept = []
            for item in indicators:
                if not isinstance(item, str):
                    continue
                name = item.strip().lower()
                match = re.fullmatch(r"(?:vol)?ma([1-9]\d{0,2})", name)
                if name in ("volume", "boll", "macd", "rsi") or (match and int(match[1]) <= 250):
                    if name not in kept:
                        kept.append(name)
            if kept:
                payload["indicators"] = kept
        if not payload:
            return None
        return payload

    if kind == "fast_query_minute":
        asset = params.get("asset")
        if not isinstance(asset, str) or not asset.strip():
            return None
        fields = params.get("fields")
        if not isinstance(fields, list) or not fields:
            return None
        normalized = []
        for f in fields:
            f = str(f).strip()
            if f not in _MINUTE_FIELDS_WHITELIST:
                return None
            if f not in normalized:
                normalized.append(f)
        return {"asset": asset.strip(), "fields": normalized}

    if kind == "fast_query_minute_range":
        payload = {}
        asset = params.get("asset")
        if not isinstance(asset, str) or not asset.strip():
            return None
        payload["asset"] = asset.strip()
        start = _normalize_date(params.get("start_date"))
        end = _normalize_date(params.get("end_date"))
        if start and end:
            payload["start_date"] = start
            payload["end_date"] = end
        elif params.get("start_offset") is not None or params.get("end_offset") is not None:
            for key in ("start_offset", "end_offset"):
                if isinstance(params.get(key), int) and -70 <= params[key] <= -1:
                    payload[key] = params[key]
        else:
            return None
        return payload

    if kind == "fast_query_minute_range_multi":
        allowed = ("assets", "asset", "market", "date_mode", "start_date", "end_date",
                   "lookback_trade_days", "end_trade_offset", "start_minute", "end_minute",
                   "timezone", "with_adjustment")
        payload = {k: params[k] for k in allowed if params.get(k) is not None}
        if not payload:
            return None
        if isinstance(payload.get("start_date"), (int, str)):
            norm = _normalize_date(payload["start_date"])
            if norm:
                payload["start_date"] = norm
        if isinstance(payload.get("end_date"), (int, str)):
            norm = _normalize_date(payload["end_date"])
            if norm:
                payload["end_date"] = norm
        return payload

    return None


def _data_grant_hint(tool_name, params):
    payload = _grant_payload_for(tool_name, params)
    if payload is None:
        return None
    kind = _GRANT_KIND_BY_TOOL[tool_name]
    # >10 个标的/字段无条件折叠为摘要（防撑大 LLM 上下文），指向本次调用参数
    for key in ("assets", "asset_list", "fields", "indicators", "tickers"):
        if isinstance(payload.get(key), list):
            payload[key] = _fold_list(payload[key])
    return {
        "type": "data_grant_draft",
        "kind": kind,
        "payload": payload,
        "note": _QUICK_HINT_NOTE,
    }


def _formula_package_hint(params, receipt_file=None):
    """批算成功 → Formula Package 草稿（含 read_mode 推荐与验证收据）。"""
    params = params if isinstance(params, dict) else {}
    formulas = params.get("formulas")
    if not isinstance(formulas, list) or not formulas:
        return None
    joined = "\n".join(str(f) for f in formulas)

    # read_mode 推荐：横截面选股（板块/取前/排名/全市场矩阵）→ last_column_full；
    # 单标的/指数多日时序（取出 单资产序列）→ range_data 滚动窗口。
    if "取出(" in joined and "板块(" not in joined and "取前(" not in joined and "排名" not in joined:
        read_mode = "range_data"
        mode_params = {"lookback_days": 250}
    else:
        read_mode = "last_column_full"
        mode_params = None

    outputs = []
    for formula in formulas:
        text = str(formula)
        if "=" in text:
            output = text.split("=", 1)[0].strip()
            if output and output not in outputs:
                outputs.append(output)

    draft = {
        "type": "formula_package_draft",
        "formulas_count": len(formulas),
        "outputs": _fold_list(outputs),
        "begin_date": params.get("begin_date"),
        "use_minute_data": bool(params.get("use_minute_data", False)),
        "reads": [{
            "read_mode": read_mode,
            **({"mode_params": mode_params} if mode_params else {}),
        }],
        "read_mode_hint": (
            "横截面选股/全市场矩阵配 last_column_full；单标的/指数多日时序配 range_data"
            "（lookback_days 滚动窗口）。每个 output 一条 reads[]。"
        ),
    }
    if receipt_file:
        draft["validation_receipt_file"] = receipt_file
    draft["note"] = "草稿仅提示合同形状；注册前仍须按 quant-buddy-view 规则先验证再注册"
    return draft


def build_contract_hint(tool_name, params, receipt_file=None):
    """构造 qbv_contract_hint（≤600 bytes）；无法安全成稿时返回 None。"""
    if tool_name in _GRANT_KIND_BY_TOOL:
        hint = _data_grant_hint(tool_name, params)
    elif tool_name in _BATCH_TOOLS:
        hint = _formula_package_hint(params, receipt_file=receipt_file)
    else:
        return None
    if hint is None:
        return None
    return _fit_budget(hint)


def attach_contract_hint(tool_name, params, stdout, receipt_file=None):
    """成功返回后处理：解析 stdout，成功则附加 qbv_contract_hint（Additive-Only）。

    任何解析/构造失败都原样返回 stdout，绝不影响主流程。
    """
    try:
        if tool_name not in _QBV_HINT_TOOLS or not isinstance(stdout, str) or not stdout.strip():
            return stdout
        try:
            payload = json.loads(stdout)
        except Exception:
            return stdout
        if not isinstance(payload, dict):
            return stdout
        if payload.get("code") != 0 or payload.get("success") is False:
            return stdout
        if "qbv_contract_hint" in payload:
            return stdout
        hint = build_contract_hint(tool_name, params, receipt_file=receipt_file)
        if not hint:
            return stdout
        new_payload = dict(payload)
        new_payload["qbv_contract_hint"] = hint
        return json.dumps(new_payload, indent=2, ensure_ascii=False)
    except Exception:
        return stdout
