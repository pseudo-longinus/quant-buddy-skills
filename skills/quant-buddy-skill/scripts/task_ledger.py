# -*- coding: utf-8 -*-
"""QBS R4-M1 (H1)：任务级自动台账 task-ledger.json（QBS_R4_AUTO_LEDGER，默认 1）。

每次 ``runMultiFormulaBatchStream`` / ``selectByComposition`` / ``fast_query`` 成功
返回时（rc==0 且业务成功），自动把本轮真实返回的证据增量追加到
``<task_dir>/task-ledger.json``：

- ``action``：工具名；
- ``data_id``：返回的 24 位 hex 数据 id（fast_query/selectByComposition 可能缺省）；
- ``validation_receipt_file``：同轮写入的验证收据（如有）；
- ``row_count``：本次返回的真实行数（解析不到时为 null，绝不猜数）；
- ``field_dates``：按字段自身日期的证据（如有）；
- ``as_of_date``：数据快照日期（如有）；
- ``formula_contract``：批算 runtime contract / 选股组合参数（如有）；
- ``timestamp``：追加时间（UTC ISO）。

落盘为原子写入；任何异常静默降级（返回 None），绝不阻断主查询。

导出（纯函数 + CLI）：``build_audit_from_ledger(task_dir)`` 严格基于台账里的真实
有效 ``row_count > 0`` 记录与 ``field_dates`` 汇总，生成兼容 QBV ``research_contract``
审计形态的 ``audit.json``：

- 绝不伪造数据：台账中没有任何 ``row_count > 0`` 的有效记录时，
  ``research_status`` 一律为 ``partial``（issue: LEDGER_NO_VALID_ROWS），绝不输出
  ``complete``；
- 盘中动态行数漂移兼容（R1）：台账按追加顺序保留每次真实返回，审计取**最新**
  一条有效记录的行数/字段日期（盘中截面行数随行情自然漂移，不视为冲突，不与更早
  记录做行数一致性校验）；
- ``field_date_evidence_hash`` 与 QBV ``research_contract.digest`` 同一算法
  （sha256(canonical json)），供发布关口复核。

CLI：
    python scripts/task_ledger.py audit <task_id 或 task_dir> [--contract-hash H] [--turn-id T] [--write]
"""

import json
import os
import re
import tempfile
from datetime import datetime, timezone

LEDGER_VERSION = "qbs_task_ledger_v1"
AUDIT_VERSION = "research_audit_v1"
AUDIT_SOURCE = "qbs_task_ledger_v1"
LEDGER_FILE_NAME = "task-ledger.json"

# 与 task_context._TASK_ID_RE 同规则：防止把非法字符串当目录名落盘。
_TASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")

_LEDGER_TOOLS = ("runMultiFormulaBatchStream", "selectByComposition", "fast_query")

# 单任务台账记录上限：只保留最近 N 条，防超大任务无限膨胀。
_MAX_RECORDS = 400
# 审计里引用的 data_id 摘要上限。
_MAX_AUDIT_DATA_IDS = 8


def enabled():
    """Feature flag；默认开启，设 QBS_R4_AUTO_LEDGER=0/false/off/no 一键回退。"""
    return str(os.environ.get("QBS_R4_AUTO_LEDGER", "1")).strip().lower() not in (
        "0", "false", "off", "no")


def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _skill_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ledger_root():
    """台账根目录：QBS_TASK_LEDGER_DIR 覆盖，否则 <skill_root>/output/task_ledgers。"""
    override = str(os.environ.get("QBS_TASK_LEDGER_DIR") or "").strip()
    if override:
        return os.path.abspath(override)
    return os.path.join(_skill_root(), "output", "task_ledgers")


def ledger_path(task_id):
    return os.path.join(ledger_root(), str(task_id), LEDGER_FILE_NAME)


def resolve_task_id(params, payload):
    """解析当前 task_id：显式参数 > 返回负载 > 宿主环境变量。"""
    for source in (params, payload, payload.get("data") if isinstance(payload, dict) else None):
        if isinstance(source, dict):
            task_id = str(source.get("task_id") or "").strip()
            if task_id:
                return task_id
    return str(os.environ.get("QB_HOST_TASK_ID") or "").strip() or None


def _data_of(payload):
    data = payload.get("data") if isinstance(payload, dict) else None
    return data if isinstance(data, dict) else {}


def _int_or_none(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


_ROW_LIST_KEYS = ("results", "rows", "records", "data", "items", "stocks",
                  "assets", "series", "quotes")
# dict 映射兜底排除的统计/元信息容器键：这些容器不是资产行，绝不把摘要当行数。
# 行容器键（results/rows/...）也在其中——它们由上方具名通道处理，为空时兜底
# 不得把整个外壳（如 {"results": {}}）当成一行资产。
_META_DICT_KEYS = {"field_dates", "fields_meta", "csv_stats", "csv_auto_fetch",
                   "csv_local_path", "summary", "meta", "dates", "signature",
                   "data_name", "code", "message", "errors", "warnings",
                   "results", "rows", "records", "items", "stocks", "assets",
                   "series", "quotes", "success", "query_type", "mode",
                   "csv_fields", "ticker", "data_id"}


def _dict_rows(inner):
    """dict 映射形态的资产行（如 fast_query ``results: {资产名: 行字段}``）：
    值全为非空 dict 视为多资产行映射；否则返回 None。绝不猜数。"""
    if isinstance(inner, dict) and inner and all(
            isinstance(v, dict) and v for v in inner.values()):
        return list(inner.values())
    return None


def _first_rows(payload):
    """宽容提取行列表：依次尝试 data/payload 下的列表与 dict 映射行。

    - 列表键：results/rows/records/data/items/stocks/assets/series/quotes；
    - dict 映射：fast_query value/series 模式 ``results``（资产名→行字段）、
      ``data.quotes``/``data.items``/``data.stocks`` 等，以及顶层无名资产字典
      （排除统计/元信息容器）；
    - 空结果或无真实数据条目返回 []（绝不猜数）。
    """
    data = _data_of(payload)
    for source in (data, payload):
        if not isinstance(source, dict):
            continue
        for key in _ROW_LIST_KEYS:
            inner = source.get(key)
            if isinstance(inner, list) and all(isinstance(item, dict) for item in inner):
                return inner
            rows = _dict_rows(inner)
            if rows is not None:
                return rows
        if not any(key in _META_DICT_KEYS for key in source):
            rows = _dict_rows(source)
            if rows is not None:
                return rows
    return []


def _pick_field_dates(payload, item=None):
    for source in (item if isinstance(item, dict) else None,
                   _data_of(payload), payload if isinstance(payload, dict) else None):
        if isinstance(source, dict) and isinstance(source.get("field_dates"), dict):
            return source["field_dates"]
    return None


def _pick_as_of(payload, item=None):
    for source in (item if isinstance(item, dict) else None,
                   _data_of(payload), payload if isinstance(payload, dict) else None):
        if isinstance(source, dict):
            for key in ("as_of_date", "as_of", "snapshot_date", "data_date"):
                value = str(source.get(key) or "").strip()
                if value:
                    return value
    return None


def _row_count_of(item):
    """宽容提取真实计数键名；无任何真实计数时返回 None（绝不猜数）。

    兼容真实 QBS 返回：扁平计数键（row_count/asset_count/matched_count/
    total_count/filtered_count/count/record_count）、嵌套 index_info.row_count、
    fast_query CSV 模式 summary.total_data_points、readData last_column_full
    的 latest_cross_section_flat（matched_count 或 rows/items 长度）、
    csv_stats.asset_count。
    """
    if not isinstance(item, dict):
        return None
    for key in ("row_count", "asset_count", "matched_count", "total_count",
                "filtered_count", "count", "record_count"):
        value = _int_or_none(item.get(key))
        if value is not None:
            return value
    index_info = item.get("index_info")
    if isinstance(index_info, dict):
        value = _int_or_none(index_info.get("row_count"))
        if value is not None:
            return value
    summary = item.get("summary")
    if isinstance(summary, dict):
        value = _int_or_none(summary.get("total_data_points"))
        if value is not None:
            return value
    lcsf = item.get("latest_cross_section_flat")
    if isinstance(lcsf, dict):
        value = _int_or_none(lcsf.get("matched_count"))
        if value is not None:
            return value
        for key in ("rows", "items"):
            rows = lcsf.get(key)
            if isinstance(rows, list):
                return len(rows)
    csv_stats = item.get("csv_stats")
    if isinstance(csv_stats, dict):
        value = _int_or_none(csv_stats.get("asset_count"))
        if value is not None:
            return value
    return None


def _base_record(tool_name, receipt_file):
    return {
        "action": str(tool_name),
        "data_id": "",
        "validation_receipt_file": str(receipt_file or ""),
        "row_count": None,
        "field_dates": None,
        "as_of_date": None,
        "formula_contract": None,
        "timestamp": _now_iso(),
    }


def _compact_mapping(payload, keys):
    return {key: payload.get(key) for key in keys if payload.get(key) is not None} or None


def _records_for(tool_name, params, payload, receipt_file):
    data = _data_of(payload)
    records = []
    if tool_name == "runMultiFormulaBatchStream":
        formula_contract = None
        try:
            from validation_receipt import _formula_runtime_contract
            formula_contract = _formula_runtime_contract(tool_name, params)
        except Exception:
            formula_contract = None
        results = data.get("results") if isinstance(data.get("results"), list) else []
        for item in results:
            if not isinstance(item, dict) or item.get("status") != "success":
                continue
            record = _base_record(tool_name, receipt_file)
            record["data_id"] = str(item.get("data_id") or item.get("indexinfo_id") or "")
            record["row_count"] = _row_count_of(item)
            record["field_dates"] = _pick_field_dates(payload, item)
            record["as_of_date"] = _pick_as_of(payload, item)
            record["formula_contract"] = formula_contract
            records.append(record)
        return records

    if tool_name == "selectByComposition":
        rows = _first_rows(payload)
        record = _base_record(tool_name, receipt_file)
        record["data_id"] = str(data.get("data_id") or payload.get("data_id") or "")
        record["row_count"] = len(rows) or _row_count_of(data) or _row_count_of(payload)
        record["field_dates"] = _pick_field_dates(payload)
        record["as_of_date"] = _pick_as_of(payload)
        record["formula_contract"] = _compact_mapping(params, (
            "mode", "universe", "composition", "screens", "sort_by", "top_n", "indicator_id"))
        records.append(record)
        return records

    if tool_name == "fast_query":
        rows = _first_rows(payload)
        record = _base_record(tool_name, receipt_file)
        record["row_count"] = len(rows) or _row_count_of(data) or _row_count_of(payload)
        record["field_dates"] = _pick_field_dates(payload)
        record["as_of_date"] = _pick_as_of(payload)
        record["formula_contract"] = _compact_mapping(params, (
            "query_type", "fields", "window_days", "start_date", "end_date"))
        records.append(record)
        return records

    return records


def _write_json_atomic(path, value):
    root = os.path.dirname(path)
    os.makedirs(root, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=".ledger-", suffix=".json", dir=root)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temp_path, path)
    except Exception:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        raise


def load_ledger(task_dir_or_id):
    """读取台账（task_dir 或 task_id 均可）；损坏/缺失返回 None。"""
    path = str(task_dir_or_id)
    if os.path.isdir(path):
        target = os.path.join(path, LEDGER_FILE_NAME)
    else:
        target = ledger_path(path)
    try:
        with open(target, "r", encoding="utf-8-sig") as handle:
            ledger = json.load(handle)
    except (OSError, ValueError, TypeError):
        return None, target
    if not isinstance(ledger, dict) or ledger.get("version") != LEDGER_VERSION:
        return None, target
    return ledger, target


def record_success(tool_name, params, payload, receipt_file=None):
    """成功返回后的台账追加钩子。任何失败都静默降级（返回 None），不阻断主查询。"""
    try:
        if not enabled() or tool_name not in _LEDGER_TOOLS:
            return None
        if isinstance(payload, str):
            payload = json.loads(payload)
        if not isinstance(payload, dict) or payload.get("code") not in (0, None) \
                or payload.get("success") is False:
            return None
        params = params if isinstance(params, dict) else {}
        data = _data_of(payload)
        if data.get("status") == "deferred" or payload.get("_deferred") is True:
            return None  # deferred 响应没有最终结果，不记台账
        task_id = resolve_task_id(params, payload)
        if not task_id or not _TASK_ID_RE.fullmatch(task_id):
            return None
        records = _records_for(tool_name, params, payload, receipt_file)
        if not records:
            return None
        path = ledger_path(task_id)
        ledger, _ = load_ledger(task_id)
        if ledger is None:
            ledger = {"version": LEDGER_VERSION, "task_id": task_id, "records": []}
        if str(ledger.get("task_id") or "") not in ("", task_id):
            return None  # 台账文件归属另一任务：绝不跨任务混写
        ledger["task_id"] = task_id
        stored = ledger.get("records")
        ledger["records"] = (stored if isinstance(stored, list) else []) + records
        ledger["records"] = ledger["records"][-_MAX_RECORDS:]
        ledger["updated_at"] = _now_iso()
        _write_json_atomic(path, ledger)
        return path
    except Exception:
        return None


def digest(value):
    """与 quant-buddy-view/scripts/research_contract.digest 同一算法。"""
    import hashlib
    return hashlib.sha256(json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _row_int(record):
    value = _int_or_none(record.get("row_count")) if isinstance(record, dict) else None
    return value if value and value > 0 else 0


def _merge_field_dates(records):
    """按台账追加顺序合并 field_dates：同字段以最新一条真实返回为准。"""
    merged = {}
    for record in records:
        field_dates = record.get("field_dates")
        if not isinstance(field_dates, dict):
            continue
        for field, evidence in field_dates.items():
            if evidence is not None:
                merged[str(field)] = evidence
    return merged or None


def build_audit_from_ledger(task_dir_or_id, *, contract_hash="", turn_id=None):
    """纯函数：从台账生成兼容 QBV research_contract 审计形态的 audit 内容。

    - 只认 ``row_count > 0`` 的真实有效记录；一条都没有 → ``research_status``
      恒为 ``partial``（LEDGER_NO_VALID_ROWS），绝不伪造 complete；
    - 盘中行数漂移（R1）：以最新一条有效记录的行数/日期为准，不与更早记录比对；
    - ``field_date_evidence_hash`` 用 QBV 同款 digest，发布关口可直接复核。
    返回 ``(audit_dict, ledger_file)``；台账缺失/损坏返回 ``(None, path)``。
    """
    ledger, path = load_ledger(task_dir_or_id)
    if ledger is None:
        return None, path
    task_id = str(ledger.get("task_id") or "").strip()
    records = [r for r in ledger.get("records") or [] if isinstance(r, dict)]
    valid = [r for r in records if _row_int(r) > 0]
    latest = valid[-1] if valid else None
    field_dates = _merge_field_dates(valid or records)
    if latest is None:
        audit = {
            "version": AUDIT_VERSION,
            "audit_source": AUDIT_SOURCE,
            "task_id": task_id,
            "turn_id": str(turn_id or "").strip() or None,
            "contract_hash": str(contract_hash or ""),
            "research_status": "partial",
            "issues": [{"error": "LEDGER_NO_VALID_ROWS",
                        "message": "台账中没有任何 row_count > 0 的真实有效记录；绝不伪造 complete"}],
            "ledger_summary": {"records": len(records), "valid_rows": 0,
                               "actions": sorted({str(r.get("action") or "") for r in records})},
            "honest_empty": True,
            "completed_at": _now_iso(),
        }
        return audit, path
    audit = {
        "version": AUDIT_VERSION,
        "audit_source": AUDIT_SOURCE,
        "task_id": task_id,
        "turn_id": str(turn_id or "").strip() or None,
        "contract_hash": str(contract_hash or ""),
        "research_status": "complete",
        "issues": [],
        "selection": {
            "action": str(latest.get("action") or ""),
            "data_id": str(latest.get("data_id") or ""),
            "row_count": _row_int(latest),
            "as_of_date": latest.get("as_of_date"),
            "validation_receipt_file": str(latest.get("validation_receipt_file") or ""),
            "evidence_scope": "task_ledger_row_counts",
            "intraday_row_drift": " tolerated: 以台账最新有效记录为准（R1 盘中动态行数兼容）",
        },
        "row_evidence": {
            "valid_records": len(valid),
            "max_row_count": max(_row_int(r) for r in valid),
            "data_ids": [str(r.get("data_id") or "") for r in valid
                         if r.get("data_id")][-_MAX_AUDIT_DATA_IDS:],
        },
        "ledger_summary": {"records": len(records), "valid_rows": len(valid),
                           "actions": sorted({str(r.get("action") or "") for r in records})},
        "completed_at": _now_iso(),
    }
    if field_dates is not None:
        audit["field_dates"] = field_dates
        audit["field_date_evidence_hash"] = digest(field_dates)
    return audit, path


def write_audit(audit, task_dir_or_id):
    """把台账审计写到 <task_dir>/audit.json（原子写；调用方决定是否落盘）。"""
    if not isinstance(audit, dict):
        return None
    path = str(task_dir_or_id)
    if os.path.isdir(path):
        target = os.path.join(path, "audit.json")
    else:
        target = os.path.join(ledger_path(path).rstrip(LEDGER_FILE_NAME), "audit.json")
    _write_json_atomic(target, audit)
    return target


def main(argv=None):
    import sys
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] != "audit" or len(args) < 2:
        print(json.dumps({"code": 1, "error": "USAGE",
                          "message": "用法：task_ledger.py audit <task_id|task_dir> "
                                     "[--contract-hash H] [--turn-id T] [--write]"},
                         ensure_ascii=False))
        return 1
    target = args[1]
    contract_hash, turn_id, write = "", "", False
    index = 2
    while index < len(args):
        if args[index] == "--contract-hash" and index + 1 < len(args):
            contract_hash = args[index + 1]
            index += 2
        elif args[index] == "--turn-id" and index + 1 < len(args):
            turn_id = args[index + 1]
            index += 2
        elif args[index] == "--write":
            write = True
            index += 1
        else:
            index += 1
    audit, ledger_file = build_audit_from_ledger(target, contract_hash=contract_hash,
                                                 turn_id=turn_id)
    if audit is None:
        print(json.dumps({"code": 1, "error": "TASK_LEDGER_NOT_FOUND",
                          "ledger_file": ledger_file,
                          "message": "任务台账缺失或损坏；审计只能来自真实查询记录，不生成占位审计"},
                         ensure_ascii=False))
        return 1
    written = None
    if write:
        written = write_audit(audit, target)
    print(json.dumps({"code": 0, "audit": audit, "ledger_file": ledger_file,
                      **({"audit_file": written} if written else {})}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
