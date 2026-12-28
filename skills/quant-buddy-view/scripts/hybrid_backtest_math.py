#!/usr/bin/env python3
"""R6-A：回测窗口切片 / 多序列对齐 / 窗口绩效的 Python 参考实现。

与 assets/hybrid-runtime.js 导出的 QBHybrid.sliceWindow / alignSeries /
computeWindowMetrics / formatYtdLabel 保持 <1e-9 相对精度一致（由
tests/test_r6a_backtest_heatmap.py 做双端对照）。hybrid_compiler 的
BacktestChart SSR 预渲染用本模块计算默认窗口绩效条，运行时水合后由
JS 端重算并原位覆盖，两端 DOM 结构与数值口径完全一致。

窗口口径（与 workflows/hybrid-v1-spec.md 的 R6 组件节对齐）：
- YTD：以上一年最后一个交易日收盘为 1.0 基准；序列当年才开始时以首个
  有效日为基准并标 startedLate（图注显示「起点晚于年初」）；
- 1Y/3Y/5Y/10Y：从最新日期往前推 N 个自然年，以该日或之前最近的交易日为
  基准；找不到基准日（窗口早于首个有效日）时 disabled（按钮置灰）；
- ALL：以序列首个有效日为基准。

绩效口径：
- 区间收益 = end / base - 1；
- 年化收益 = (1+ret)^(252/tradingDays) - 1，窗口 < 60 个交易日为 None；
- 最大回撤 = 窗口内相对滚动峰值的最小净值比 - 1（从窗口基准日起重算）；
- 夏普 = mean(dailyRet) / std(dailyRet, ddof=1) * sqrt(252) - rf/252，
  日收益样本 < 2 或 std 为 0 时为 None。
"""

import math

WINDOW_KEYS = ("YTD", "1Y", "3Y", "5Y", "10Y", "ALL")
WINDOW_LABELS = {"1Y": "近1年", "3Y": "近3年", "5Y": "近5年", "10Y": "近10年", "ALL": "全历史"}
# R6-B：ValuationGauge 估值水位统计窗口档位
VALUATION_WINDOWS = ("3Y", "5Y", "10Y", "ALL")
VALUATION_ZONE_DEFAULTS = (
    {"max": 20, "label": "低估区间", "tone": "low"},
    {"max": 40, "label": "偏低区间", "tone": "mid-low"},
    {"max": 60, "label": "合理中性", "tone": "mid"},
    {"max": 80, "label": "偏高区间", "tone": "mid-high"},
    {"max": 100, "label": "高估区间", "tone": "high"},
)
SHARPE_DAYS = 252
MIN_ANNUAL_TRADING_DAYS = 60


def is_valid_date(value):
    """严格 YYYY-MM-DD 校验（含真实日历合法性）。"""
    text = str(value if value is not None else "").strip()
    if not len(text) == 10 or text[4] != "-" or text[7] != "-":
        return False
    if not (text[:4].isdigit() and text[5:7].isdigit() and text[8:10].isdigit()):
        return False
    year, month, day = int(text[:4]), int(text[5:7]), int(text[8:10])
    if not 1 <= month <= 12 or day < 1:
        return False
    days_in_month = (31, 29 if _is_leap(year) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    return day <= days_in_month[month - 1]


def _is_leap(year):
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _parse(text):
    text = str(text).strip()
    if not is_valid_date(text):
        return None
    return int(text[:4]), int(text[5:7]), int(text[8:10])


def shift_years(date_text, years):
    """把日期往前推 N 个自然年；2-29 落在非闰年时退到 2-28。"""
    parts = _parse(date_text)
    if parts is None:
        return None
    year, month, day = parts
    year -= int(years)
    if month == 2 and day == 29 and not _is_leap(year):
        day = 28
    return f"{year:04d}-{month:02d}-{day:02d}"


def format_ytd_label(latest_date):
    """动态「今年至今」文案：YYYY 取序列最新日期所在年份，绝不写死。"""
    parts = _parse(latest_date)
    if parts is None:
        return "今年至今"
    return f"{parts[0]:04d}至今"


def slice_window(dates, key):
    """按窗口档位切片，返回窗口索引与禁用/图注标记（JS sliceWindow 同口径）。

    dates 必须为升序合法日期字符串。返回 dict 含 key/label/startIndex/
    baseIndex/endIndex/disabled/reason/startedLate；disabled=True 时索引为 -1。
    """
    n = len(dates)
    latest = str(dates[-1]) if n else ""
    base = {
        "key": key, "label": WINDOW_LABELS.get(key, key),
        "startIndex": -1, "baseIndex": -1, "endIndex": -1,
        "disabled": False, "reason": None, "startedLate": False,
    }
    if key == "ALL":
        base.update(startIndex=0, baseIndex=0, endIndex=max(0, n - 1))
        return base
    if key == "YTD":
        try:
            year = int(latest[:4])
        except (ValueError, TypeError):
            base.update(disabled=True, reason="日期序列不可用")
            return base
        label = format_ytd_label(latest)
        base["label"] = label
        upper = int(latest[:4])  # 与 year 同源
        found = -1
        for i in range(n - 1, -1, -1):
            text = str(dates[i])
            if len(text) >= 4 and text[:4].isdigit() and int(text[:4]) < upper:
                found = i
                break
        if found >= 0:
            base.update(startIndex=found, baseIndex=found, endIndex=n - 1)
            return base
        # 序列当年才开始：以首个有效日为基准，图注标「起点晚于年初」。
        base.update(startIndex=0, baseIndex=0, endIndex=n - 1, startedLate=True)
        return base
    years_n = int(key[:-1]) if key.endswith("Y") and key[:-1].isdigit() and 1 <= int(key[:-1]) <= 99 else None
    if not years_n:
        base.update(disabled=True, reason="未知窗口档位")
        return base
    target = shift_years(latest, years_n)
    if target is None:
        base.update(disabled=True, reason="日期序列不可用")
        return base
    found = -1
    for i in range(n - 1, -1, -1):
        if str(dates[i]) <= target:
            found = i
            break
    if found < 0:
        base.update(disabled=True, reason=f"样本不足 {years_n} 年")
        return base
    base.update(startIndex=found, baseIndex=found, endIndex=n - 1)
    return base


def _finite(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def align_series(series_values, window):
    """窗口内按共同首个有效日对齐并重归一为 1.0（JS alignSeries 同口径）。

    series_values：每个系列为与 dates 等长的数组（None/非有限值视为缺失）。
    返回 {"aligned": [...], "order": [...], "commonBaseIndex": int, "dropped": [...]}；
    order[i] 为 aligned[i] 对应的原始系列下标；aligned 各系列切片自
    commonBaseIndex..endIndex，首个值恰为 1.0（共同首日值 <= 0 时该系列不归一、
    保持原值）。
    """
    start = int(window.get("startIndex", 0))
    end = int(window.get("endIndex", -1))
    dropped = []
    order = []
    first_valid = {}
    for name_index, values in enumerate(series_values):
        found = -1
        for i in range(max(0, start), end + 1):
            if _finite((values or [])[i] if i < len(values or []) else None) is not None:
                found = i
                break
        if found < 0:
            dropped.append(name_index)
        else:
            order.append(name_index)
            first_valid[name_index] = found
    if not first_valid:
        return {"aligned": [], "order": [], "commonBaseIndex": -1,
                "dropped": list(range(len(series_values)))}
    common_base = max(first_valid.values())
    aligned = []
    for name_index, values in enumerate(series_values):
        if name_index in dropped:
            continue
        values = values or []
        base_value = _finite(values[common_base] if common_base < len(values) else None)
        chunk = []
        for i in range(common_base, end + 1):
            raw = _finite(values[i] if i < len(values) else None)
            if raw is None:
                chunk.append(None)
            elif base_value is not None and base_value > 0:
                chunk.append(raw / base_value)
            else:
                chunk.append(raw)
        aligned.append(chunk)
    return {"aligned": aligned, "order": order, "commonBaseIndex": common_base, "dropped": dropped}


def compute_window_metrics(rebased, rf=0.0):
    """窗口绩效（JS computeWindowMetrics 同口径）。

    rebased：自窗口共同基准日重归一后的净值切片（首个值 1.0）。
    返回 ret / ann_ret / max_dd / sharpe / trading_days；不可用项为 None。
    """
    values = [v for v in (_finite(x) for x in (rebased or [])) if v is not None]
    n = len(values)
    if n == 0:
        return {"ret": None, "ann_ret": None, "max_dd": None, "sharpe": None, "trading_days": 0}
    ret = values[-1] - 1.0
    trading_days = n - 1
    ann_ret = None
    if trading_days >= MIN_ANNUAL_TRADING_DAYS and (1.0 + ret) > 0:
        ann_ret = (1.0 + ret) ** (SHARPE_DAYS / trading_days) - 1.0
    peak = None
    max_dd = None
    for v in values:
        if peak is None or v > peak:
            peak = v
        if peak > 0:
            dd = v / peak - 1.0
            if max_dd is None or dd < max_dd:
                max_dd = dd
    daily = []
    for i in range(n - 1):
        prev = values[i]
        if prev != 0:
            daily.append(values[i + 1] / prev - 1.0)
    sharpe = None
    if len(daily) >= 2:
        mean = sum(daily) / len(daily)
        var = sum((x - mean) ** 2 for x in daily) / (len(daily) - 1)
        std = math.sqrt(var)
        if std > 0:
            sharpe = (mean - float(rf or 0.0) / SHARPE_DAYS) / std * math.sqrt(SHARPE_DAYS)
    return {"ret": ret, "ann_ret": ann_ret, "max_dd": max_dd,
            "sharpe": sharpe, "trading_days": trading_days}


def has_non_positive(rebased):
    """切片是否含 <=0 的净值点（运行时兜底禁用对数轴的判据）。"""
    for value in (rebased or []):
        number = _finite(value)
        if number is not None and number <= 0:
            return True
    return False


def span_days(dates):
    """序列首尾自然日跨度（JS spanDays 同口径；非法输入返回 0）。"""
    if not dates or len(dates) < 2:
        return 0
    first = _parse(dates[0])
    last = _parse(dates[-1])
    if first is None or last is None:
        return 0
    import datetime
    return (datetime.date(*last) - datetime.date(*first)).days


def pick_default_range(wins, ranges, wanted, dates):
    """默认窗口档位（JS pickDefaultRange 同口径）：显式可用 > 跨度>1年选 ALL > 首个可用。"""
    if wanted and wanted in wins and not wins[wanted].get("disabled"):
        return wanted
    if span_days(dates) > 365:
        if "ALL" in ranges and "ALL" in wins and not wins["ALL"].get("disabled"):
            return "ALL"
    for key in ranges:
        if key in wins and not wins[key].get("disabled"):
            return key
    return ranges[0]


def window_note(win, alg, dates):
    """窗口图注（JS windowNote 同口径）：基准日 + 起点晚于年初 + 多序列对齐日期。"""
    if win.get("disabled"):
        return str(win.get("reason") or "")
    date_list = list(dates or [])
    base_idx = int(win.get("baseIndex", 0))
    parts = []
    if win.get("startedLate"):
        parts.append(f"起点晚于年初，自首个有效日 {date_list[base_idx] if base_idx < len(date_list) else ''} 起算")
    else:
        parts.append(f"基准日 {date_list[base_idx] if base_idx < len(date_list) else ''}")
    common_base = (alg or {}).get("commonBaseIndex", -1)
    if common_base > base_idx and common_base < len(date_list):
        parts.append(f"多序列自 {date_list[common_base]} 对齐")
    return " · ".join(parts)


def drawdown_pct(rebased):
    """窗口内回撤百分比序列（JS drawdownPct 同口径，如 -3.21 表示 -3.21%）。"""
    out = []
    peak = None
    for value in (rebased or []):
        number = _finite(value)
        if number is None:
            out.append(None)
            continue
        if peak is None or number > peak:
            peak = number
        out.append(round((number / peak - 1.0) * 1e8) / 1e6 if peak > 0 else 0.0)
    return out


def fmt_pct(value, digits=2):
    """百分比展示（JS fmtPct 同口径）：None→'—'，正数带 +。"""
    number = _finite(value)
    if number is None:
        return "—"
    scaled = number * 100.0
    sign = "+" if scaled > 0 else ""
    return f"{sign}{scaled:.{digits}f}%"


def fmt_ratio(value, digits=2):
    """比率展示（夏普等，无 % 号）：None→'—'。"""
    number = _finite(value)
    if number is None:
        return "—"
    sign = "+" if number > 0 else ""
    return f"{sign}{number:.{digits}f}"


# ── R6-B：估值水位统计（ValuationGauge / JS computeValuationStats 同口径） ──
def percentile(sorted_values, p):
    """线性插值分位数：idx = (n - 1) * p / 100。空序列返回 None。"""
    n = len(sorted_values)
    if n == 0:
        return None
    idx = (n - 1) * float(p) / 100.0
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return sorted_values[lo]
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (idx - lo)


def rank_percentile(sorted_values, current):
    """当前值历史分位 = (count(<cur) + 0.5*count(==cur)) / n * 100，钳位 [0, 100]。

    sorted_values 须为升序有限数值；current 缺失/非有限或 n==0 时返回 None。
    """
    n = len(sorted_values)
    cur = _finite(current)
    if n == 0 or cur is None:
        return None
    less = 0
    equal = 0
    for v in sorted_values:
        if v < cur:
            less += 1
        elif v == cur:
            equal += 1
    return min(100.0, max(0.0, (less + 0.5 * equal) / n * 100.0))


def pick_zone(zones, rank_pct):
    """按分位点选区段（第一个 rank_pct <= max 的区段；越界落最后一段）。"""
    if rank_pct is None or not isinstance(zones, list) or not zones:
        return None
    chosen = None
    for zone in zones:
        if not isinstance(zone, dict):
            continue
        chosen = zone
        try:
            ceiling = float(zone.get("max"))
        except (TypeError, ValueError):
            ceiling = 100.0
        if rank_pct <= ceiling:
            break
    if chosen is None:
        return None
    return {"max": chosen.get("max"), "label": str(chosen.get("label") or ""),
            "tone": str(chosen.get("tone") or "mid")}


# R6-B：current「未提供」与「显式提供但非有限」的区分哨兵（与 JS undefined/null 同口径）
_CURRENT_UNSET = object()


def compute_valuation_stats(dates, values, window_key="ALL", current=_CURRENT_UNSET, zones=None):
    """估值水位窗口统计（JS computeValuationStats 同口径，<1e-9 精度对照）。

    dates 为升序合法 YYYY-MM-DD；values 允许 null/非有限值（跳过，允许负值如 ERP）。
    current：省略（_CURRENT_UNSET）→ 回退窗口内最后一个有效值（currentSource="last"）；
    显式提供且有限（含 $ref 解析值）→ 用它算历史分位；显式提供但非有限 → current=None
    （渲染 —，绝不回退也绝不填 0）。
    返回 dict 含 label/disabled/reason/endIndex/asOf/sampleCount/min/max/mean/
    p10..p90/current/currentSource/rankPct/zone。
    """
    date_list = [str(d) for d in (dates or [])]
    zone_list = list(zones) if isinstance(zones, list) and zones else list(VALUATION_ZONE_DEFAULTS)
    win = slice_window(date_list, str(window_key or "ALL"))
    values = values if isinstance(values, list) else []
    out = {"key": win["key"], "label": win["label"], "disabled": bool(win["disabled"]),
           "reason": win.get("reason"), "startIndex": win["startIndex"],
           "endIndex": win["endIndex"], "asOf": "", "sampleCount": 0,
           "min": None, "max": None, "mean": None,
           "p10": None, "p25": None, "p50": None, "p75": None, "p90": None,
           "current": None, "currentSource": None, "rankPct": None, "zone": None}
    if win["disabled"]:
        return out
    start = max(0, int(win["startIndex"]))
    end = int(win["endIndex"])
    pairs = []
    for i in range(start, end + 1):
        number = _finite(values[i] if i < len(values) else None)
        if number is not None:
            pairs.append(number)
    if 0 <= end < len(date_list):
        out["asOf"] = date_list[end]
    out["sampleCount"] = len(pairs)
    if not pairs:
        return out
    srt = sorted(pairs)
    out.update({"min": srt[0], "max": srt[-1], "mean": sum(pairs) / len(pairs),
                "p10": percentile(srt, 10), "p25": percentile(srt, 25),
                "p50": percentile(srt, 50), "p75": percentile(srt, 75),
                "p90": percentile(srt, 90)})
    if current is _CURRENT_UNSET:
        cur = None
        source = "last"
        for i in range(end, start - 1, -1):
            number = _finite(values[i] if i < len(values) else None)
            if number is not None:
                cur = number
                break
    else:
        cur = _finite(current)
        source = "explicit"
        if cur is None:
            # 显式提供了 current 但解析为非有限值：一律按缺失渲染 —，绝不回退
            return out
    out["current"] = cur
    out["currentSource"] = source
    out["rankPct"] = rank_percentile(srt, cur)
    out["zone"] = pick_zone(zone_list, out["rankPct"])
    return out


# ── R6-D：事件研究 T=0 对齐统计与 K 线日期规范化（与 hybrid-runtime.js 同口径） ──
ES_DEFAULT_HORIZONS = (1, 5, 20, 60)


def normalize_date(value):
    """YYYY-MM-DD 或 YYYYMMDD → 规范 YYYY-MM-DD；非法返回 None（JS normDate 同口径）。"""
    text = str(value if value is not None else "").strip()
    if len(text) == 8 and text.isdigit():
        text = f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text if is_valid_date(text) else None


def compute_event_study_stats(offsets, samples, horizons=None):
    """事件研究 T=0 对齐统计（JS computeEventStudyStats 同口径，<1e-9 精度对照）。

    offsets：严格升序整数数组（静态门禁保证含 0、长度 ≥3）。
    samples：[{label, values}]，values 与 offsets 等长（相对 T=0 的累计收益 %，允许 null）。
    horizons：可选正整数数组，默认 (1,5,20,60)，自动过滤出存在于 offsets 中的档位。

    返回 dict：
    - sampleCount（有效样本 N）、smallSample（N < 5）；
    - bands[i] = {offset, median, p25, p75}：每个 offset 位置分位（percentile 线性
      插值口径，跳过 null/非有限值；无有效值时三项均 None）；
    - horizons：命中的 T+K 档位 {key: "T+K", horizon, validCount, winRate, median,
      mean}；winRate 为 value>0 占比（0..100）；无有效值时 validCount=0 且
      winRate/median/mean 均为 None（渲染 — 绝不填 0）。
    """
    offs = []
    for o in (offsets if isinstance(offsets, list) else []):
        number = _finite(o)
        offs.append(int(number) if number is not None else o)
    rows = []
    for s in (samples if isinstance(samples, list) else []):
        if isinstance(s, dict) and isinstance(s.get("values"), list):
            rows.append([_finite(v) for v in s["values"]])
    hz_raw = horizons if isinstance(horizons, list) and horizons else list(ES_DEFAULT_HORIZONS)
    bands = []
    for i, off in enumerate(offs):
        vs = []
        for row in rows:
            number = row[i] if i < len(row) else None
            if number is not None:
                vs.append(number)
        vs.sort()
        bands.append({"offset": off, "median": percentile(vs, 50),
                      "p25": percentile(vs, 25), "p75": percentile(vs, 75)})
    horizons_out = []
    seen = set()
    for h in hz_raw:
        number = _finite(h)
        key = int(number) if number is not None else None
        if key is None or key <= 0 or key in seen:
            continue
        seen.add(key)
        idx = offs.index(key) if key in offs else -1
        if idx < 0:
            continue
        vs = []
        for row in rows:
            number = row[idx] if idx < len(row) else None
            if number is not None:
                vs.append(number)
        item = {"key": f"T+{key}", "horizon": key, "validCount": len(vs),
                "winRate": None, "median": None, "mean": None}
        if vs:
            wins = sum(1 for v in vs if v > 0)
            item["winRate"] = wins / len(vs) * 100.0
            vs.sort()
            item["median"] = percentile(vs, 50)
            item["mean"] = sum(vs) / len(vs)
        horizons_out.append(item)
    return {"sampleCount": len(rows), "smallSample": len(rows) < 5,
            "offsets": offs, "bands": bands, "horizons": horizons_out}


def scatter_divider(values, divider=None):
    """ScatterQuadrant 轴分界值：有限数值直接用；"mean" 取算术均值；
    缺省/"median" 取线性插值中位数（percentile 50）。空序列或非法输入返回 None。

    与 hybrid-runtime.js 的 sqDivider 同口径（JS percentileOf 线性插值一致）。"""
    if divider is not None and not isinstance(divider, bool):
        try:
            number = float(divider)
        except (TypeError, ValueError):
            number = None
        if number is not None and math.isfinite(number):
            return number
    vals = [v for v in (_finite(x) for x in (values or [])) if v is not None]
    if not vals:
        return None
    if divider == "mean":
        return sum(vals) / len(vals)
    vals.sort()
    return percentile(vals, 50)


def compute_scatter_quadrant_stats(encode, x_axis=None, y_axis=None):
    """R6-E ScatterQuadrant 统计参考实现（JS computeScatterQuadrant 同口径，<1e-9 对照）。

    encode.points 每项 {name, x, y, size?, group?, highlight?, note?}：
    非空 name 且 x/y 均为有限数值才计入 valid，否则计入 skipped（绝不填 0）；
    encode.frontier 仅保留 x/y 均有限的点。象限归属用严格大于/小于（等于分界线
    归左/下），inverse=true 时方向反转。返回 {"valid", "skipped", "frontier",
    "xd", "yd", "counts"}。"""
    enc = encode if isinstance(encode, dict) else {}
    x_axis = x_axis if isinstance(x_axis, dict) else {}
    y_axis = y_axis if isinstance(y_axis, dict) else {}
    valid, skipped = [], 0
    for p in enc.get("points") if isinstance(enc.get("points"), list) else []:
        p = p if isinstance(p, dict) else {}
        name = str(p.get("name") or "").strip()
        x, y = _finite(p.get("x")), _finite(p.get("y"))
        if not name or x is None or y is None:
            skipped += 1
            continue
        valid.append({"name": name, "x": x, "y": y, "size": _finite(p.get("size")),
                      "group": str(p.get("group") or ""),
                      "highlight": p.get("highlight") is True,
                      "note": str(p.get("note") or "")})
    frontier = []
    for f in enc.get("frontier") if isinstance(enc.get("frontier"), list) else []:
        f = f if isinstance(f, dict) else {}
        x, y = _finite(f.get("x")), _finite(f.get("y"))
        if x is not None and y is not None:
            frontier.append({"x": x, "y": y, "label": str(f.get("label") or "")})
    xd = scatter_divider([p["x"] for p in valid], x_axis.get("divider"))
    yd = scatter_divider([p["y"] for p in valid], y_axis.get("divider"))
    counts = {"topRight": 0, "topLeft": 0, "bottomRight": 0, "bottomLeft": 0}
    inv_x = x_axis.get("inverse") is True
    inv_y = y_axis.get("inverse") is True
    for p in valid:
        right = p["x"] < xd if inv_x else p["x"] > xd
        top = p["y"] < yd if inv_y else p["y"] > yd
        counts[("top" if top else "bottom") + ("Right" if right else "Left")] += 1
    return {"valid": valid, "skipped": skipped, "frontier": frontier,
            "xd": xd, "yd": yd, "counts": counts}
