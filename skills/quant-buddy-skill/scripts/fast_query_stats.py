# -*- coding: utf-8 -*-
"""QBS R4-M1 (Q1)：fast_query OSS CSV 自动下载 + 确定性统计摘要
（QBS_R4_AUTO_FETCH_CSV，默认 1，设 0/false/off/no 一键回退）。

fast_query 数据点 > 500 时返回 ``mode:"csv"`` + ``csv_url``（OSS 产物）。此前
模型必须手写 Python 下载、解析、算收益/回撤，动辄几十秒。本模块在 call.py
主进程内自动完成：

- 下载 CSV 落盘到 ``<skill_root>/output/fast_query_csv/``（超时 15s、大小上限
  20MB；任何下载/解析失败静默回退原 URL，绝不阻断主查询）；
- 在返回 JSON 中附加 ``csv_local_path`` 与 ``csv_stats`` 精简确定性统计摘要：
  每个标的的首末日期、首末值、区间涨跌幅（%）、年化波动率（%，按 252 个
  交易日年化）、最大回撤（%）、有效交易日数与口径说明；
- **严禁把整份 CSV 内容回灌进返回 JSON / 上下文**：摘要只含聚合标量，
  绝不包含逐日序列。
"""

import csv
import hashlib
import io
import json
import math
import os
import re
import urllib.request

# 与 task_ledger 相同的 flag 解析约定。
_DEF_OFF = ("0", "false", "off", "no")

DOWNLOAD_TIMEOUT_SEC = 15
MAX_CSV_BYTES = 20 * 1024 * 1024  # 20MB
MAX_SOURCES = 3                   # 最多自动处理的 CSV 来源数
MAX_ASSETS_PER_SOURCE = 50        # 统计摘要里每个来源最多列出的标的数
ANNUALIZATION_FACTOR = 252

_STATS_NOTE = (
    "涨跌幅按区间首末有效值计算；年化波动率按日收益率标准差 x sqrt(252) "
    "（252 个交易日）年化，有效值不足 3 个时为 null；最大回撤按区间内峰谷计算；"
    "均忽略空值。本摘要只含聚合统计，不含逐日序列，完整数据见 csv_local_path。"
)

_URL_KEY_NAMES = ("csv_url", "csv_urls")


def enabled():
    """Feature flag；默认开启，设 QBS_R4_AUTO_FETCH_CSV=0/false/off/no 一键回退。"""
    return str(os.environ.get("QBS_R4_AUTO_FETCH_CSV", "1")).strip().lower() not in _DEF_OFF


def _skill_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def find_csv_urls(payload):
    """Walk the fast_query payload and collect OSS CSV URLs (order-stable)."""
    urls = []
    seen = set()

    def _walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in _URL_KEY_NAMES:
                    for item in (value if isinstance(value, list) else [value]):
                        text = str(item or "").strip()
                        if re.match(r"^https?://", text) and text not in seen:
                            seen.add(text)
                            urls.append(text)
                else:
                    _walk(value)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(payload)
    return urls


def download_csv_text(url, timeout=DOWNLOAD_TIMEOUT_SEC, max_bytes=MAX_CSV_BYTES,
                      downloader=None):
    """Download CSV text with a hard size cap. Raises on any failure."""
    fetch = downloader or _default_download
    return fetch(url, timeout=timeout, max_bytes=max_bytes)


def _default_download(url, timeout=DOWNLOAD_TIMEOUT_SEC, max_bytes=MAX_CSV_BYTES):
    request = urllib.request.Request(url, headers={"User-Agent": "quant-buddy-skill/fast-query-stats"})
    with urllib.request.urlopen(request, timeout=timeout) as resp:
        raw = resp.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError(f"CSV 超过大小上限 {max_bytes} 字节")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        # 平台导出也可能用 GB18030。
        return raw.decode("gb18030")


def local_csv_path(url):
    """Deterministic local path under <skill_root>/output/fast_query_csv/."""
    name = "".join(c if c.isalnum() or c in "-_" else "_" for c in urlsplit_name(url))
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:8]
    out_dir = os.path.join(_skill_root(), "output", "fast_query_csv")
    return os.path.join(out_dir, f"{name or 'fast_query'}-{digest}.csv")


def urlsplit_name(url):
    tail = re.sub(r"[?#].*$", "", url).rstrip("/").rsplit("/", 1)[-1]
    return tail[:64]


def save_csv_text(text, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8-sig", newline="") as handle:
        handle.write(text)
    os.replace(tmp, path)


def _to_float(value):
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in ("nan", "null", "none"):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_wide_csv(text):
    """Parse the fast_query wide export ``ticker,name,<date1>,<date2>...``.

    Reuses the same format contract as scripts/fetch_fastquery_csv.py.
    """
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if not header or len(header) < 3:
        raise ValueError("CSV 表头异常：期望 ticker,name,<日期...> 至少 3 列")
    dates = [cell.strip() for cell in header[2:]]
    rows = []
    for raw in reader:
        if not raw or len(raw) < 2:
            continue
        values = [_to_float(cell) for cell in raw[2:]]
        if len(values) < len(dates):
            values += [None] * (len(dates) - len(values))
        elif len(values) > len(dates):
            values = values[:len(dates)]
        rows.append({"ticker": raw[0].strip(), "name": raw[1].strip(), "values": values})
    return dates, rows


def _annual_vol_pct(pairs):
    """Annualized volatility (%) from daily returns; ddof=1, factor 252."""
    returns = []
    for index in range(1, len(pairs)):
        prev_value = pairs[index - 1][1]
        value = pairs[index][1]
        if prev_value not in (None, 0) and value is not None:
            returns.append(value / prev_value - 1)
    if len(returns) < 2:
        return None
    mean = sum(returns) / len(returns)
    variance = sum((r - mean) ** 2 for r in returns) / (len(returns) - 1)
    return round(math.sqrt(variance) * math.sqrt(ANNUALIZATION_FACTOR) * 100, 4)


def _max_drawdown_pct(pairs):
    values = [value for _, value in pairs if value is not None]
    peak = None
    drawdown = 0.0
    for value in values:
        peak = value if peak is None else max(peak, value)
        if peak not in (None, 0):
            drawdown = max(drawdown, (peak - value) / peak * 100)
    return round(drawdown, 4)


def asset_stats(dates, values):
    pairs = [(date, value) for date, value in zip(dates, values) if value is not None]
    if not pairs:
        return {
            "valid_days": 0,
            "period_return_pct": None,
            "annual_vol_pct": None,
            "max_drawdown_pct": None,
            "note": "该资产在区间内无有效数据",
        }
    first_date, first_value = pairs[0]
    last_date, last_value = pairs[-1]
    return {
        "first_date": first_date,
        "last_date": last_date,
        "first_value": first_value,
        "last_value": last_value,
        "period_return_pct": round((last_value / first_value - 1) * 100, 4) if first_value else None,
        "annual_vol_pct": _annual_vol_pct(pairs),
        "max_drawdown_pct": _max_drawdown_pct(pairs),
        "valid_days": len(pairs),
    }


def compute_csv_stats(text):
    """Deterministic aggregate stats; never includes per-date series."""
    dates, rows = parse_wide_csv(text)
    assets = []
    for row in rows[:MAX_ASSETS_PER_SOURCE]:
        entry = {"ticker": row["ticker"], "name": row["name"]}
        entry.update(asset_stats(dates, row["values"]))
        assets.append(entry)
    return {
        "date_columns": len(dates),
        "date_range": [dates[0], dates[-1]] if dates else [],
        "asset_count": len(rows),
        "assets_listed": len(assets),
        "assets": assets,
        "annualization_factor": ANNUALIZATION_FACTOR,
        "note": _STATS_NOTE,
    }


def attach_fast_query_csv_stats(tool_name, params, stdout, *, downloader=None):
    """call.py hook: attach csv_local_path + csv_stats to a fast_query result.

    Any download/parse failure silently returns the original stdout; the main
    query is never blocked and the full CSV is never re-injected.
    """
    if tool_name != "fast_query" or not enabled():
        return stdout
    if isinstance(params, dict) and params.get("auto_fetch_csv") is False:
        return stdout
    try:
        payload = json.loads(stdout)
    except (json.JSONDecodeError, ValueError, TypeError):
        return stdout
    if not isinstance(payload, dict) or payload.get("code") != 0:
        return stdout
    urls = find_csv_urls(payload)
    if not urls:
        return stdout

    data = payload.get("data")
    target = data if isinstance(data, dict) else payload
    attached = {"sources": []}
    first_local_path = None
    for url in urls[:MAX_SOURCES]:
        try:
            text = download_csv_text(url, downloader=downloader)
            stats = compute_csv_stats(text)
        except Exception:
            # 静默回退原 URL：不阻断主查询，也不伪造统计。
            continue
        path = local_csv_path(url)
        try:
            save_csv_text(text, path)
        except OSError:
            continue
        if first_local_path is None:
            first_local_path = path
        attached["sources"].append({
            "csv_url": url,
            "csv_local_path": path,
            "csv_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "stats": stats,
        })
    if not attached["sources"]:
        return stdout

    target["csv_auto_fetch"] = attached
    target["csv_local_path"] = first_local_path
    target["csv_stats"] = attached["sources"][0]["stats"]
    return json.dumps(payload, indent=2, ensure_ascii=False)
