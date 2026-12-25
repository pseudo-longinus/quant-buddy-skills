# -*- coding: utf-8 -*-
"""QBV R4-M1（Bug C）：QBS 任务台账桥 —— audit.json 缺失时自动物化真实台账审计。

M03 盘中选股误降级根因：QBS 取数成功但 ``audit.json``（研究审计证据）没有生成，
``_inherit_research_state`` 找不到 complete 审计 → ``research_status=partial`` →
发布关口拦住实时 LIVE 页 → ``always_deliver`` 降级。

本桥（开关 ``QBV_R4_LEDGER_BRIDGE``，默认 1）在 ``prepare_bespoke`` 前置执行：

1. 任务目录缺少有效 ``audit.json``（或调用方未显式传 ``audit_file``）时，按
   显式 ``ledger_file`` 参数 > ``QBV_QBS_TASK_LEDGER_FILE`` > ``QBS_TASK_LEDGER_DIR``
   > QBS 共享技能目录（``resolve_qbs_skill_root()`` 下
   ``output/task_ledgers/<task_id>/task-ledger.json``）查找同任务台账；
2. 台账存在且含真实有效记录（``row_count > 0``）→ 用与 QBS
   ``task_ledger.build_audit_from_ledger`` 同一纯函数语义物化/补齐 ``audit.json``，
   ``research_status`` 正常进入 ``complete``，不再误判 partial；
3. 绝不伪造：0 行 / 无有效记录 / 台账缺失时不写任何审计文件，只把缺口如实
   上报给 ``publication_readiness``；已存在的真实审计（complete/partial）一律
   不覆盖——台账只是安全网，不是人工审计的替代。
"""
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import common as C
import research_contract as RCon

LEDGER_FILE_NAME = "task-ledger.json"
LEDGER_VERSION = "qbs_task_ledger_v1"
AUDIT_VERSION = "research_audit_v1"
AUDIT_SOURCE = "qbs_task_ledger_v1"

_TASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


def enabled():
    """Feature flag；默认开启，设 QBV_R4_LEDGER_BRIDGE=0/false/off/no 一键回退。"""
    return str(os.environ.get("QBV_R4_LEDGER_BRIDGE", "1")).strip().lower() not in (
        "0", "false", "off", "no")


def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def find_task_ledger(task_id, ledger_file=None, environ=None):
    """定位同任务 task-ledger.json；找不到返回 None。绝不 glob/递归扫描。"""
    env = os.environ if environ is None else environ
    task_id = str(task_id or "").strip()
    if not task_id or not _TASK_ID_RE.fullmatch(task_id):
        return None
    candidates = []
    explicit = str(ledger_file or "").strip()
    if explicit:
        candidates.append(Path(explicit))
    for key in ("QBV_QBS_TASK_LEDGER_FILE",):
        value = str(env.get(key) or "").strip()
        if value:
            candidates.append(Path(value))
    ledger_dir = str(env.get("QBS_TASK_LEDGER_DIR") or "").strip()
    if ledger_dir:
        candidates.append(Path(ledger_dir) / task_id / LEDGER_FILE_NAME)
    resolved = C.resolve_qbs_skill_root(environ=env)
    root = str(resolved.get("root") or "").strip()
    if root:
        candidates.append(Path(root) / "output" / "task_ledgers" / task_id / LEDGER_FILE_NAME)
    for candidate in candidates:
        try:
            if candidate.is_file() and candidate.stat().st_size <= 4 * 1024 * 1024:
                return candidate
        except OSError:
            continue
    return None


def _row_int(record):
    value = record.get("row_count") if isinstance(record, dict) else None
    if isinstance(value, bool) or value is None:
        return 0
    try:
        return int(value) if int(value) > 0 else 0
    except (TypeError, ValueError):
        return 0


def _merge_field_dates(records):
    merged = {}
    for record in records:
        field_dates = record.get("field_dates")
        if isinstance(field_dates, dict):
            for field, evidence in field_dates.items():
                if evidence is not None:
                    merged[str(field)] = evidence
    return merged or None


def build_audit_from_ledger(ledger, *, task_id=None, turn_id=None, contract_hash=""):
    """与 QBS task_ledger.build_audit_from_ledger 同语义的纯函数（QBV 侧，含 digest）。

    - 只认真实 ``row_count > 0`` 记录；无有效记录 → ``partial``（LEDGER_NO_VALID_ROWS），
      绝不伪造 complete；
    - 盘中动态行数漂移（R1）：取台账最新一条有效记录为准，不做行数一致性硬校验。
    """
    if not isinstance(ledger, dict) or ledger.get("version") != LEDGER_VERSION:
        return None
    ledger_task = str(ledger.get("task_id") or "").strip()
    if task_id and ledger_task and ledger_task != str(task_id).strip():
        return None  # 台账归属另一任务：绝不跨任务采信
    task = ledger_task or str(task_id or "").strip()
    records = [r for r in ledger.get("records") or [] if isinstance(r, dict)]
    valid = [r for r in records if _row_int(r) > 0]
    latest = valid[-1] if valid else None
    field_dates = _merge_field_dates(valid or records)
    audit = {
        "version": AUDIT_VERSION,
        "audit_source": AUDIT_SOURCE,
        "task_id": task,
        "turn_id": str(turn_id or "").strip() or None,
        "contract_hash": str(contract_hash or ""),
        "ledger_summary": {"records": len(records), "valid_rows": len(valid),
                           "actions": sorted({str(r.get("action") or "") for r in records})},
        "completed_at": _now_iso(),
    }
    if latest is None:
        audit.update({
            "research_status": "partial",
            "issues": [{"error": "LEDGER_NO_VALID_ROWS",
                        "message": "台账中没有任何 row_count > 0 的真实有效记录；绝不伪造 complete"}],
            "honest_empty": True,
        })
        return audit
    audit.update({
        "research_status": "complete",
        "issues": [],
        "selection": {
            "action": str(latest.get("action") or ""),
            "data_id": str(latest.get("data_id") or ""),
            "row_count": _row_int(latest),
            "as_of_date": latest.get("as_of_date"),
            "validation_receipt_file": str(latest.get("validation_receipt_file") or ""),
            "evidence_scope": "task_ledger_row_counts",
            "intraday_row_drift": "tolerated: 以台账最新有效记录为准（R1 盘中动态行数兼容）",
        },
        "row_evidence": {
            "valid_records": len(valid),
            "max_row_count": max(_row_int(r) for r in valid),
            "data_ids": [str(r.get("data_id") or "") for r in valid if r.get("data_id")][:8],
        },
    })
    if field_dates is not None:
        audit["field_dates"] = field_dates
        audit["field_date_evidence_hash"] = RCon.digest(field_dates)
    return audit


def _load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        return None


def _atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".audit-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            try:
                os.unlink(temp)
            except OSError:
                pass


def existing_audit(audit_path):
    """读取已存在的 audit.json；有效（含 complete/partial 状态）返回 dict，否则 None。"""
    payload = _load_json(audit_path)
    if isinstance(payload, dict) and payload.get("research_status") in ("complete", "partial"):
        return payload
    return None


def materialize_audit(task_id, *, ledger_file=None, audit_path=None, turn_id=None):
    """prepare_bespoke 前置桥：缺有效 audit.json 且台账有真实记录时补齐审计。

    返回结构化结果（供 publication_readiness 与软告警消费），失败/关断返回
    ``materialized=False`` 且不抛异常。已存在的真实审计绝不覆盖。
    """
    if not enabled():
        return {"materialized": False, "reason": "QBV_R4_LEDGER_BRIDGE_DISABLED"}
    task_id = str(task_id or "").strip()
    if not task_id:
        return {"materialized": False, "reason": "TASK_ID_REQUIRED"}
    path = Path(audit_path) if audit_path else RCon.contract_path(task_id).with_suffix(".audit.json")
    if existing_audit(path) is not None:
        return {"materialized": False, "reason": "AUDIT_ALREADY_PRESENT",
                "audit_file": str(path)}
    ledger_path_found = find_task_ledger(task_id, ledger_file=ledger_file)
    if ledger_path_found is None:
        return {"materialized": False, "reason": "TASK_LEDGER_NOT_FOUND",
                "audit_file": str(path)}
    ledger = _load_json(ledger_path_found)
    audit = build_audit_from_ledger(ledger, task_id=task_id, turn_id=turn_id)
    if audit is None:
        return {"materialized": False, "reason": "TASK_LEDGER_INVALID",
                "ledger_file": str(ledger_path_found), "audit_file": str(path)}
    if audit.get("research_status") != "complete":
        # 0 行 / 无有效记录：绝不写审计（更绝不伪造 complete），如实上报缺口。
        return {"materialized": False, "reason": "LEDGER_NO_VALID_ROWS",
                "ledger_file": str(ledger_path_found), "audit_file": str(path),
                "ledger_summary": audit.get("ledger_summary")}
    _atomic_json(path, audit)
    return {"materialized": True, "audit_file": str(path),
            "ledger_file": str(ledger_path_found),
            "research_status": "complete",
            "row_evidence": audit.get("row_evidence"),
            "ledger_summary": audit.get("ledger_summary")}


def sha256_of_file(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""
