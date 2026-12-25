#!/usr/bin/env python3
"""Run a quant-buddy-skill tool inside the current QBV task context."""

import hashlib
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import grant_capabilities as GC
import common as C
import fork_runtime_contract as FRC
import reply_data_evidence as RDE
import package_contract as PC
import page_continuation as CONT

QBV_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FORMULA_BEGIN_DATE = 20150101
MAX_PACKAGE_FORMULAS = 100
MAX_VALIDATION_BATCH_FORMULAS = 20


def _registration_handoff(resource, task_id, contract, receipt_file):
    """Materialize the exact validated request; never register or choose a new contract."""
    import execution_plan as EP
    params = {'task_id': task_id, **copy.deepcopy(contract), 'validation_receipt_file': receipt_file}
    path = Path(C.SKILL_ROOT) / 'output' / '_working' / C.safe_task_id(task_id) / (
        resource + '-register-' + EP.digest(params)[:24] + '.json')
    EP.atomic_json(path, params)
    script = 'data_grant.py' if resource == 'grant' else 'formula_package.py'
    return {'registration_params': params, 'registration_params_file': path.as_posix(),
            'registration_command': 'python scripts/' + script + ' register @' + json.dumps(path.as_posix(), ensure_ascii=False)}


def _publication_evidence(task_id, route_file, grants, packages, asset=None):
    evidence = {'task_id': task_id, 'route_receipt_file': route_file,
                'grant_validation_receipt_files': [g['validation_receipt_file'] for g in grants],
                'validation_receipt_files': [p['validation_receipt_file'] for p in packages]}
    if asset:
        evidence['asset'] = asset
    return evidence


def _read_params(argv):
    if not argv:
        raw = os.environ.get("QBS_BRIDGE_PARAMS", "").strip()
    elif len(argv) == 1 and argv[0].startswith("@"):
        raw = Path(argv[0][1:]).read_text(encoding="utf-8-sig")
    else:
        raw = " ".join(argv)
    params = json.loads(raw or "{}")
    if not isinstance(params, dict):
        raise ValueError("参数必须是 JSON 对象")
    return params


def _qbs_resolution():
    """Return the shared active-QBS resolution and deployment diagnostics."""
    return C.resolve_qbs_skill_root(qbv_skill_root=QBV_ROOT)


def _qbs_root():
    """Compatibility helper for internal callers that need only the resolved root."""
    return _qbs_resolution().get("root")


def _qbs_not_found_payload(resolution):
    call_script = resolution.get("call_script")
    return {
        "code": 1,
        "error": "QBS_NOT_FOUND",
        "message": str(call_script or ""),
        "call_script": str(call_script or ""),
        "searched_roots": list(resolution.get("searched_roots") or []),
        "used_env_override": bool(resolution.get("used_env_override")),
    }


def _forward_api_key(env):
    """把 QBV 侧「这次调用用哪个 key」翻译成 QBS 侧的同档变量，原地改 env。

    两边优先级链是对称的（params.api_key > QBV_API_KEY / QBS_API_KEY > config.json > QUANT_BUDDY_API_KEY），
    只是变量名不同。不覆盖已显式设好的 QBS_API_KEY——调用方直接指定 qbs 身份时那个更权威。
    注意不能退回 QUANT_BUDDY_API_KEY：那是最低优先级兜底，config.json 有值时根本不生效。
    """
    if env.get("QBS_API_KEY", "").strip():
        return env
    api_key = env.get("QBV_API_KEY", "").strip()
    if api_key:
        env["QBS_API_KEY"] = api_key
    return env


def _session_key(task_id):
    return re.sub(r"[^0-9A-Za-z._-]+", "_", task_id).strip("._-")


def _session_path(qbs_root, session_key):
    return qbs_root / "output" / f".session.{session_key}.json"


def _read_session(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _configure_bridge_trace_context(params):
    """The current trusted host owns identity; disk is standalone fallback only."""
    if C.host_trace_context(params):
        return C.configure_trace_context(dict(params))
    context_params = dict(params)
    nested = params.get("trace_context") if isinstance(params.get("trace_context"), dict) else {}
    task_id = str(params.get("task_id") or nested.get("task_id") or os.environ.get("QBV_TASK_ID") or "").strip()
    persisted = C.read_task_trace_context(task_id) if task_id else {}
    persisted_untrusted = bool(persisted) and persisted.get("current_turn_trusted") is False
    persisted_turn_id = str(persisted.get("current_turn_id") or "").strip()
    persisted_user_query = str(persisted.get("current_user_query") or "").strip()
    if persisted_untrusted:
        context_params.pop("turn_id", None)
        context_params.pop("previous_turn_id", None)
        if isinstance(context_params.get("trace_context"), dict):
            nested_context = dict(context_params["trace_context"])
            nested_context.pop("turn_id", None)
            nested_context.pop("previous_turn_id", None)
            context_params["trace_context"] = nested_context
        if task_id:
            context_params["task_id"] = task_id
        explicit_user_query = str(
            context_params.get("user_query") or context_params.get("userQuery")
            or nested.get("user_query") or os.environ.get("QBV_USER_QUERY") or ""
        ).strip()
        if persisted_user_query and not explicit_user_query:
            context_params["user_query"] = persisted_user_query
    elif persisted_turn_id and persisted_user_query:
        context_params["task_id"] = task_id
        context_params["turn_id"] = persisted_turn_id
        context_params["user_query"] = persisted_user_query
        context_params["previous_turn_id"] = persisted.get("previous_turn_id")
        if isinstance(context_params.get("trace_context"), dict):
            nested_context = dict(context_params["trace_context"])
            for key in ("task_id", "turn_id", "user_query", "previous_turn_id"):
                nested_context.pop(key, None)
            context_params["trace_context"] = nested_context
        if persisted.get("agent_model") and not context_params.get("agent_model"):
            context_params["agent_model"] = persisted["agent_model"]
    return C.configure_trace_context(context_params)


def _decode_completed_payload(completed):
    try:
        payload = json.loads(completed.stdout.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _turn_sync_succeeded(completed, expected_task_id, expected_turn_id):
    if completed.returncode != 0:
        return False
    payload = _decode_completed_payload(completed)
    if not payload or payload.get("code") != 0 or payload.get("tracking_recorded") is False:
        return False
    returned_task_id = str(payload.get("task_id") or "").strip()
    returned_turn_id = str(payload.get("turn_id") or "").strip()
    return (
        returned_task_id == str(expected_task_id or "").strip()
        and returned_turn_id == str(expected_turn_id or "").strip()
        and bool(returned_turn_id)
    )


def _command_succeeded(completed):
    if completed.returncode != 0:
        return False
    payload = _decode_completed_payload(completed)
    return bool(payload and payload.get("code") == 0)


def _drop_untrusted_turn(params):
    params.pop("turn_id", None)
    params.pop("previous_turn_id", None)
    nested = params.get("trace_context")
    if isinstance(nested, dict):
        nested = dict(nested)
        nested.pop("turn_id", None)
        nested.pop("previous_turn_id", None)
        params["trace_context"] = nested
    return params


def _sanitize_qbs_turn_session(call_script, env, task_id, user_query, agent_model, stale_turn_id):
    """Clear a stale QBS Turn without creating a replacement; never blocks business calls."""
    sanitize_params = {
        "task_mode": "inherit", "task_id": task_id,
        "task_source": "quant-buddy-view", "user_query": user_query,
    }
    if agent_model:
        sanitize_params["agent_model"] = agent_model
    sanitize = _invoke(call_script, "newSession", sanitize_params, env)
    if not _command_succeeded(sanitize):
        C.record_turn_tracking_diagnostic(
            task_id, stale_turn_id, "clearUntrustedTurn",
            _decode_completed_payload(sanitize) or {
                "returncode": sanitize.returncode,
                "stderr": sanitize.stderr.decode("utf-8", errors="replace")[:4000],
            },
        )
    return sanitize


def _record_turn_sync_failure(task_id, attempted_turn_id, operation, completed):
    payload = _decode_completed_payload(completed)
    detail = payload if payload is not None else {
        "returncode": completed.returncode,
        "stderr": completed.stderr.decode("utf-8", errors="replace")[:4000],
    }
    C.record_turn_tracking_diagnostic(task_id, attempted_turn_id, operation, detail)
    reason = C.tracking_reason_code(detail, "TURN_SYNC_FAILED")
    print(
        f"[qbs_bridge] {operation} degraded ({reason}); continuing business tool without turn_id.",
        file=sys.stderr,
    )


def _session_ready(path, task_id):
    data = _read_session(path)
    return data.get("task_id") == task_id and data.get("task_id_locked") is True


def _invoke(call_script, tool_name, params, env):
    fd, path = tempfile.mkstemp(prefix="qbv_qbs_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(params, handle, ensure_ascii=False)
        return subprocess.run(
            [sys.executable, str(call_script), tool_name, f"@{path}"],
            cwd=call_script.parent.parent,
            env=env,
            capture_output=True,
            check=False,
        )
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def _invoke_payload(call_script, tool_name, params, env):
    completed = _invoke(call_script, tool_name, params, env)
    try:
        payload = json.loads(completed.stdout.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, {
            "code": 1,
            "error": "QBS_INVALID_RESPONSE",
            "message": f"{tool_name} 未返回合法 JSON: {exc}",
        }
    if completed.returncode != 0 or not isinstance(payload, dict):
        return None, payload if isinstance(payload, dict) else {
            "code": 1,
            "error": "QBS_CALL_FAILED",
            "message": f"{tool_name} 调用失败",
        }
    return payload, None


def _payload_status(payload):
    if not isinstance(payload, dict):
        return ""
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    return str(payload.get("status") or data.get("status") or "").strip().lower()


def _begin_date(value, label):
    if value is None or str(value).strip() == "":
        return DEFAULT_FORMULA_BEGIN_DATE
    if isinstance(value, bool):
        raise ValueError(f"{label} 必须是 YYYYMMDD 整数")
    try:
        normalized = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} 必须是 YYYYMMDD 整数") from exc
    if normalized < 20050104 or normalized > 20991231 or len(str(normalized)) != 8:
        raise ValueError(f"{label} 必须是 20050104..20991231 的 YYYYMMDD 整数")
    return normalized


def _formula_validation_batches(formulas, requested_force_reusable=None):
    """Split one package contract into QBS-safe batches without changing package boundaries."""
    requested = {
        str(value).strip() for value in (requested_force_reusable or [])
        if str(value or "").strip()
    }
    chunks = [
        list(formulas[start:start + MAX_VALIDATION_BATCH_FORMULAS])
        for start in range(0, len(formulas), MAX_VALIDATION_BATCH_FORMULAS)
    ]
    batches = []
    for index, chunk in enumerate(chunks):
        outputs = FRC.formula_outputs(chunk)
        force_reusable = []
        if index < len(chunks) - 1:
            force_reusable.extend(outputs)
        force_reusable.extend(output for output in outputs if output in requested)
        batches.append({
            "formulas": chunk,
            "force_reusable_array": list(dict.fromkeys(force_reusable)),
        })
    return batches


def _bind_formula_validation_outputs(formulas, outputs):
    """Restore formula output names removed by QBS summary mode, preserving batch order."""
    if not isinstance(outputs, list):
        return None, {
            "error": "FORMULA_RESULTS_INVALID",
            "message": "QBS summary results must be an array",
        }
    if len(formulas) != len(outputs):
        return None, {
            "error": "FORMULA_RESULT_COUNT_MISMATCH",
            "message": "QBS summary result count does not match the submitted formula batch",
            "formula_count": len(formulas),
            "result_count": len(outputs),
        }

    bound = []
    for index, (formula, output) in enumerate(zip(formulas, outputs)):
        if not isinstance(output, dict):
            return None, {
                "error": "FORMULA_RESULT_INVALID",
                "message": "Each QBS summary result must be an object",
                "result_index": index,
            }
        expected = FRC.formula_output(formula)
        if not expected:
            return None, {
                "error": "FORMULA_OUTPUT_NAME_INVALID",
                "message": "Cannot derive a valid output name from the submitted formula",
                "formula_index": index,
                "formula": formula,
            }
        actual = str(
            output.get("variable_name")
            or output.get("leftName")
            or output.get("output_name")
            or output.get("output")
            or ""
        ).strip()
        if actual and actual != expected:
            return None, {
                "error": "FORMULA_OUTPUT_NAME_MISMATCH",
                "message": "QBS result output name conflicts with the submitted formula",
                "formula_index": index,
                "expected": expected,
                "actual": actual,
            }
        bound.append({**output, "variable_name": expected})
    return bound, None


def _file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_completed_formula_receipt(path, task_id):
    receipt = json.loads(Path(path).read_text(encoding="utf-8"))
    if (
        not isinstance(receipt, dict)
        or receipt.get("version") != "qb_validation_receipt_v1"
        or str(receipt.get("task_id") or "") != task_id
        or receipt.get("status") != "completed"
        or receipt.get("success") is not True
        or receipt.get("failures")
    ):
        raise ValueError(f"invalid child validation receipt: {path}")
    return receipt


# M7：同任务子批次收据 0-RU 免重算。QBS runMultiFormulaBatchStream 的合法子收据
# 携带指纹锁定的 runtime_contract（formulas/begin_date/use_minute_data/force_reusable_array），
# 全部一致且 outputs digest 可复算时，直接离线封装聚合包收据——0 网络请求、0 重复 RU。
_FORMULA_RUNTIME_SCHEMA = "qbs_formula_runtime_contract_v1"


def _runtime_contract_digest_valid(contract):
    fingerprint = str(contract.get("contract_fingerprint") or "")
    unsigned = {key: value for key, value in contract.items() if key != "contract_fingerprint"}
    source = json.dumps(unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return fingerprint == "sha256:" + hashlib.sha256(source.encode("utf-8")).hexdigest()


def _find_reusable_batch_receipt(task_id, item, batch, extra_roots=()):
    """Return (receipt_path, outputs) of an already-validated same-contract child
    receipt for this task, or None. Matching is strict: same task, completed,
    success, identical formulas/begin_date/use_minute_data/force_reusable_array,
    fingerprint-locked runtime contract and a recomputable outputs digest."""
    if not task_id:
        return None
    roots = [Path(C.task_temp_path(task_id, "formula_validation_receipts"))]
    roots.extend(Path(root) for root in extra_roots)
    turn = str(item.get("turn_id") or "")
    wanted_formulas = [str(f) for f in batch["formulas"]]
    wanted_reusable = [str(x) for x in (batch.get("force_reusable_array") or [])]
    wanted_minute = bool(item.get("use_minute_data"))
    for root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.glob("*.json")):
            try:
                receipt = json.loads(path.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError, UnicodeDecodeError):
                continue
            if not isinstance(receipt, dict) or receipt.get("tool_name") != "runMultiFormulaBatchStream":
                continue
            try:
                _read_completed_formula_receipt(path, task_id)
            except (ValueError, OSError):
                continue
            if turn and str(receipt.get("turn_id") or "") not in ("", turn):
                continue
            contract = receipt.get("runtime_contract")
            if not isinstance(contract, dict) or contract.get("schema_version") != _FORMULA_RUNTIME_SCHEMA:
                continue
            if not _runtime_contract_digest_valid(contract):
                continue
            if [str(f) for f in contract.get("formulas") or []] != wanted_formulas:
                continue
            if [str(x) for x in (contract.get("force_reusable_array") or [])] != wanted_reusable:
                continue
            if bool(contract.get("use_minute_data")) is not wanted_minute:
                continue
            execution = receipt.get("execution_contract")
            if isinstance(execution, dict) and bool(execution.get("use_minute_data")) is not wanted_minute:
                continue
            begin = contract.get("begin_date")
            try:
                if begin is None or int(begin) != int(item["begin_date"]):
                    continue
            except (TypeError, ValueError):
                continue
            outputs = [entry for entry in receipt.get("outputs") or [] if isinstance(entry, dict)]
            if len(outputs) != len(wanted_formulas):
                continue
            digest_source = json.dumps(outputs, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            if hashlib.sha256(digest_source.encode("utf-8")).hexdigest() != receipt.get("outputs_sha256"):
                continue
            import soft_gates as SG
            SG.collect("QBS_SUBRECEIPT_REUSED_OFFLINE",
                       "本任务已有同合同合法公式验证子收据，离线复用封装聚合包收据（0 网络请求、0 重复 RU）",
                       receipt_file=str(path))
            return path, outputs
    return None


def _reused_batch_payload(receipt_path, outputs):
    """Rebuild the runMultiFormulaBatchStream summary payload from a child receipt."""
    results = []
    for output in outputs:
        results.append({**output,
                        "leftName": str(output.get("index_title") or output.get("expression_id") or ""),
                        "status": "success"})
    return {
        "code": 0,
        "success": True,
        "status": "completed",
        "validation_receipt_file": str(receipt_path),
        "data": {"results": results, "summary": {}},
        "reused_offline_receipt": True,
    }


def _write_package_validation_receipt(task_id, item, child_receipt_files, validation_outputs=None):
    contract = PC.normalize(item)
    fingerprint = FRC.contract_fingerprint(contract)
    child_entries = []
    outputs = []
    for raw_path in child_receipt_files:
        child_path = str(Path(raw_path).resolve())
        child = _read_completed_formula_receipt(child_path, task_id)
        from formula_execution_contract import normalize_execution_contract
        execution = child.get('execution_contract')
        child_mode = (normalize_execution_contract(execution)['use_minute_data'] if execution is not None
                      else (child.get('runtime_contract') or {}).get('use_minute_data', False))
        if child.get('runtime_contract') and child['runtime_contract'].get('use_minute_data', False) is not child_mode:
            raise ValueError('child receipt minute mode mismatch')
        if child_mode is not bool(contract.get('use_minute_data', False)):
            raise ValueError('child receipt minute mode mismatch')
        if child.get('turn_id') and child['turn_id'] != item.get('turn_id'):
            raise ValueError('child receipt turn mismatch')
        child_entries.append({"file": child_path, "sha256": _file_sha256(child_path)})
        outputs.extend(item for item in child.get("outputs") or [] if isinstance(item, dict))
    digest_source = json.dumps(outputs, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    payload = {
        "version": "qb_validation_receipt_v1",
        "task_id": task_id,
        "tool_name": "validate_package_set",
        "status": "completed",
        "success": True,
        "failures": [],
        "outputs": outputs,
        "outputs_sha256": hashlib.sha256(digest_source.encode("utf-8")).hexdigest(),
        "package_name": item.get("name"),
        "contract": contract,
        "turn_id": item.get("turn_id") or "",
        "contract_fingerprint": fingerprint,
        "batch_count": len(child_entries),
        "batch_receipts": child_entries,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
    if validation_outputs is not None:
        valid_ids = {str(o.get('data_id') or '') for o in outputs}
        sources = {o['variable_name']: str(o.get('data_id') or o.get('indexinfo_id') or '')
                   for o in validation_outputs if o.get('variable_name')}
        if any(not sources.get(r['output']) or sources[r['output']] not in valid_ids for r in contract['reads']):
            raise ValueError('snapshot read source is not bound to successful child validation')
        payload['read_sources'] = {r['output']: sources[r['output']] for r in contract['reads']}
        payload['read_sources_sha256'] = FRC.contract_fingerprint(payload['read_sources'])
    root = C.task_temp_path(task_id, "formula_validation_receipts", create_parent=True)
    root.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(f"{task_id}:{item.get('turn_id')}:{item.get('name')}:{fingerprint}:{json.dumps(child_entries, sort_keys=True)}:{payload.get('read_sources_sha256', '')}".encode("utf-8")).hexdigest()
    path = root / f"{C.safe_task_id(task_id)}-{digest}.json"
    if path.exists():
        existing = json.loads(path.read_text(encoding='utf-8'))
        if all(existing.get(k) == v for k, v in payload.items() if k != 'created_at'):
            return str(path), fingerprint
        raise ValueError('existing package receipt content mismatch')
    fd, temp_path = tempfile.mkstemp(prefix=".receipt-", suffix=".json", dir=root)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temp_path, path)
    except Exception:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        raise
    return str(path), fingerprint

def _package_reply_evidence(call_script, env, task_id, user_query, template_ref, packages, results):
    started = time.perf_counter()
    if not RDE.get_policy(template_ref):
        return {"batch_count": 0, "requested_field_count": 0, "success_field_count": 0, "failed_field_count": 0, "read_elapsed_ms": 0}, []
    pending = []
    by_name = {item.get("name"): item for item in results}
    for package in packages:
        result = by_name.get(package.get("name")) or {}
        output_ids = {
            str(item.get("variable_name") or item.get("leftName") or item.get("output_name") or item.get("output") or "").strip():
                str(item.get("data_id") or item.get("indexinfo_id") or "").strip()
            for item in result.get("validation_outputs") or []
            if isinstance(item, dict)
        }
        for read in package.get("reads") or []:
            output = str(read.get("output") or "").strip()
            data_id = output_ids.get(output) or ""
            if not output or not data_id or not RDE.formula_output_needed(template_ref, output):
                continue
            read_params = RDE.read_data_params(read.get("read_mode"), read.get("mode_params"))
            pending.append({
                "package": package.get("name"),
                "output": output,
                "data_id": data_id,
                "read_mode": read.get("read_mode"),
                "read_params": read_params,
            })
    groups = {}
    for item in pending:
        key = json.dumps(item["read_params"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        groups.setdefault(key, []).append(item)
    warnings = []
    batch_count = 0
    success_count = 0
    failed_count = 0
    for key, items in groups.items():
        base_params = json.loads(key)
        for start in range(0, len(items), 10):
            batch = items[start:start + 10]
            batch_count += 1
            read_params = {
                **base_params,
                "task_id": task_id,
                "user_query": user_query,
                "ids": [item["data_id"] for item in batch],
            }
            payload, error = _invoke_payload(call_script, "readData", read_params, env)
            if error or not isinstance(payload, dict) or payload.get("code") not in (0, None):
                failed_count += len(batch)
                warnings.append({
                    "code": "REPLY_READ_DATA_FAILED",
                    "outputs": [item["output"] for item in batch],
                    "message": (error or payload or {}).get("message") if isinstance(error or payload, dict) else "readData failed",
                })
                continue
            response_items = RDE.extract_read_data_items(payload)
            # G3 L1: a truncated last_column_full read retries once with the
            # max_rows bound doubled (2x + absolute cap). A still-truncated
            # retry keeps the original honest result; the auto-fix is recorded.
            def _lc_truncated(item):
                if not isinstance(item, dict):
                    return False
                body = item.get('last_column_full')
                if not isinstance(body, dict) and isinstance(item.get('data'), dict):
                    body = item['data'].get('last_column_full')
                return isinstance(body, dict) and body.get('is_truncated') is True
            if any(_lc_truncated(item) for item in response_items):
                retry_mode_params, expand_detail = RDE.auto_expand_max_rows(base_params.get('mode'), base_params)
                if retry_mode_params is not None:
                    retry_api = RDE.read_data_params(base_params.get('mode'), retry_mode_params)
                    retry_payload, retry_error = _invoke_payload(call_script, 'readData', {
                        **retry_api, 'task_id': task_id, 'user_query': user_query,
                        'ids': [item['data_id'] for item in batch]}, env)
                    retry_items = RDE.extract_read_data_items(retry_payload) if not retry_error else []
                    if (retry_items and not any(_lc_truncated(item) for item in retry_items)
                            and isinstance(retry_payload, dict) and retry_payload.get('code') in (0, None)):
                        response_items = retry_items
                        try:
                            import soft_gates as SG
                            SG.collect('MAX_ROWS_AUTOFIXED',
                                       f"last_column_full 读取截断，已按 2 倍封顶扩限重读（{expand_detail['original_max_rows']}→{expand_detail['expanded_max_rows']}）",
                                       outputs=[item['output'] for item in batch], **expand_detail)
                        except Exception:
                            pass
                        warnings.append({'code': 'MAX_ROWS_AUTOFIXED',
                                         'outputs': [item['output'] for item in batch], **expand_detail})
            by_id = {
                str(item.get("id") or item.get("data_id") or item.get("indexinfo_id") or "").strip(): item
                for item in response_items
                if isinstance(item, dict)
            }
            for index, request in enumerate(batch):
                response = by_id.get(request["data_id"])
                if response is None and len(response_items) == len(batch):
                    response = response_items[index]
                if response is None:
                    failed_count += 1
                    warnings.append({"code": "REPLY_READ_DATA_ITEM_MISSING", "output": request["output"]})
                    continue
                package_result = by_name.get(request["package"])
                package_result.setdefault("reply_evidence_outputs", []).append(
                    RDE.compact_formula_read(request["output"], request["data_id"], request["read_mode"], response)
                )
                success_count += 1
    return {
        "batch_count": batch_count,
        "requested_field_count": len(pending),
        "success_field_count": success_count,
        "failed_field_count": failed_count,
        "read_elapsed_ms": round((time.perf_counter() - started) * 1000),
    }, warnings


def _validate_package_set(call_script, params, env):
    packages = params.get("packages")
    if not isinstance(packages, list) or not packages:
        return {"code": 1, "error": "PACKAGES_REQUIRED", "message": "packages 必须是非空数组"}

    task_id = str(params.get("task_id") or "").strip()
    user_query = str(params.get("user_query") or "").strip()
    try:
        default_begin_date = _begin_date(params.get("begin_date"), "begin_date")
    except ValueError as exc:
        return {"code": 1, "error": "INVALID_BEGIN_DATE", "message": str(exc)}
    names = set()
    normalized = []
    for index, item in enumerate(packages):
        if not isinstance(item, dict):
            return {"code": 1, "error": "INVALID_PACKAGE", "message": f"packages[{index}] 必须是对象"}
        name = str(item.get("name") or "").strip()
        formulas = item.get("formulas")
        reads = item.get("reads", [])
        if not name or name in names:
            return {"code": 1, "error": "INVALID_PACKAGE_NAME", "message": f"packages[{index}].name 缺失或重复"}
        if not isinstance(formulas, list) or not formulas or len(formulas) > MAX_PACKAGE_FORMULAS or not all(isinstance(value, str) and value.strip() for value in formulas):
            return {
                "code": 1,
                "error": "INVALID_PACKAGE_FORMULAS",
                "message": f"packages[{index}].formulas 必须是 1..{MAX_PACKAGE_FORMULAS} 条非空字符串",
            }
        force_reusable = item.get("force_reusable_array")
        if force_reusable is not None and (
            not isinstance(force_reusable, list)
            or not all(isinstance(value, str) and value.strip() for value in force_reusable)
        ):
            return {"code": 1, "error": "INVALID_FORCE_REUSABLE", "message": f"packages[{index}].force_reusable_array 必须是字符串数组"}
        try:
            begin_date = _begin_date(
                item.get("begin_date", default_begin_date),
                f"packages[{index}].begin_date",
            )
        except ValueError as exc:
            return {"code": 1, "error": "INVALID_BEGIN_DATE", "message": str(exc)}
        names.add(name)
        try:
            contract = PC.normalize({"formulas": formulas, "reads": reads, "begin_date": begin_date,
                                     "use_minute_data": item.get('use_minute_data', params.get('use_minute_data', False))})
        except (ValueError, TypeError) as exc:
            return {"code": 1, "error": "PACKAGE_READS_INVALID", "message": str(exc)}
        normalized.append({
            "name": name,
            "formulas": formulas,
            "force_reusable_array": force_reusable,
            "begin_date": begin_date,
            "reads": reads,
            "turn_id": params.get("turn_id") or C.current_trace_context().get("turn_id") or "",
            "contract_fingerprint": FRC.contract_fingerprint(contract),
            **({'use_minute_data': True} if contract.get('use_minute_data') else {}),
        })

    results = []
    receipts = []
    total_batch_count = 0
    for item in normalized:
        validation_outputs = []
        batch_receipts = []
        batch_summaries = []
        trace_ids = []
        job_ids = []
        batches = _formula_validation_batches(item["formulas"], item["force_reusable_array"])
        try:
            qbs_receipt_root = Path(str(call_script)).resolve().parents[1] / "output" / "validation_receipts"
        except (OSError, ValueError, IndexError):
            qbs_receipt_root = Path(".")
        for batch_index, batch in enumerate(batches):
            total_batch_count += 1
            batch_params = {
                "task_id": task_id,
                "user_query": user_query,
                "formulas": batch["formulas"],
                "begin_date": item["begin_date"],
                "output_mode": "summary",
                **({'use_minute_data': True} if item.get('use_minute_data') else {}),
            }
            if batch["force_reusable_array"]:
                batch_params["force_reusable_array"] = batch["force_reusable_array"]
            reused = _find_reusable_batch_receipt(task_id, item, batch, extra_roots=(qbs_receipt_root,))
            error = None
            if reused is not None:
                # M7：同任务同合同合法子收据 → 0 网络请求、0 重复 RU，直接离线封装。
                reused_path, reused_outputs = reused
                payload = _reused_batch_payload(reused_path, reused_outputs)
            else:
                payload, error = _invoke_payload(call_script, "runMultiFormulaBatchStream", batch_params, env)
            if error:
                return {
                    **error,
                    "success": False,
                    "task_id": task_id,
                    "failed_package": item["name"],
                    "failed_batch_index": batch_index,
                    "packages": results,
                }
            if payload.get("code") not in (0, None) or payload.get("success") is False:
                return {
                    "code": 1,
                    "error": "PACKAGE_VALIDATION_FAILED",
                    "success": False,
                    "task_id": task_id,
                    "failed_package": item["name"],
                    "failed_batch_index": batch_index,
                    "result": payload,
                    "packages": results,
                }

            trace_id = str(payload.get("trace_id") or (payload.get("data") or {}).get("trace_id") or "").strip()
            job_id = str(payload.get("job_id") or (payload.get("data") or {}).get("job_id") or "").strip()
            if trace_id:
                trace_ids.append(trace_id)
            if job_id:
                job_ids.append(job_id)
            if _payload_status(payload) == "deferred" or payload.get("_deferred"):
                if not trace_id:
                    return {
                        "code": 1,
                        "error": "DEFERRED_CONTINUATION_MISSING",
                        "success": False,
                        "task_id": task_id,
                        "failed_package": item["name"],
                        "failed_batch_index": batch_index,
                        "packages": results,
                    }
                payload, error = _invoke_payload(call_script, "resumeJob", {
                    "task_id": task_id,
                    "user_query": user_query,
                    "trace_id": trace_id,
                    "output_mode": "summary",
                }, env)
                if error:
                    return {
                        **error,
                        "success": False,
                        "task_id": task_id,
                        "failed_package": item["name"],
                        "failed_batch_index": batch_index,
                        "packages": results,
                    }

            receipt = str(payload.get("validation_receipt_file") or "").strip()
            if payload.get("code") not in (0, None) or payload.get("success") is False or not receipt:
                return {
                    "code": 1,
                    "error": "PACKAGE_VALIDATION_INCOMPLETE",
                    "success": False,
                    "task_id": task_id,
                    "failed_package": item["name"],
                    "failed_batch_index": batch_index,
                    "result": payload,
                    "packages": results,
                }
            batch_receipts.append(receipt)
            data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
            batch_summaries.append(data.get("summary") if isinstance(data.get("summary"), dict) else {})
            bound_outputs, output_error = _bind_formula_validation_outputs(batch["formulas"], data.get("results"))
            if output_error:
                return {
                    "code": 1,
                    "error": "PACKAGE_VALIDATION_OUTPUT_CONTRACT_INVALID",
                    "success": False,
                    "task_id": task_id,
                    "failed_package": item["name"],
                    "failed_batch_index": batch_index,
                    "details": output_error,
                    "packages": results,
                }
            validation_outputs.extend(bound_outputs)

        package_receipt = batch_receipts[0]
        contract_fingerprint = item["contract_fingerprint"]
        if batch_receipts:
            try:
                package_receipt, aggregate_fingerprint = _write_package_validation_receipt(task_id, item, batch_receipts, validation_outputs)
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                return {
                    "code": 1,
                    "error": "PACKAGE_VALIDATION_RECEIPT_INVALID",
                    "success": False,
                    "task_id": task_id,
                    "failed_package": item["name"],
                    "message": str(exc),
                    "packages": results,
                }
            if aggregate_fingerprint != contract_fingerprint:
                return {
                    "code": 1,
                    "error": "PACKAGE_CONTRACT_FINGERPRINT_MISMATCH",
                    "success": False,
                    "task_id": task_id,
                    "failed_package": item["name"],
                    "packages": results,
                }
        receipts.append(package_receipt)
        results.append({
            "name": item["name"],
            "status": "completed",
            "formula_count": len(item["formulas"]),
            "begin_date": item["begin_date"],
            "batch_count": len(batches),
            "trace_id": trace_ids[0] if len(trace_ids) == 1 else None,
            "job_id": job_ids[0] if len(job_ids) == 1 else None,
            "trace_ids": trace_ids,
            "job_ids": job_ids,
            "contract_fingerprint": contract_fingerprint,
            "validation_receipt_file": package_receipt,
            "registration_params": {"task_id": task_id, "formulas": item["formulas"],
                                    "reads": item["reads"], "begin_date": item["begin_date"],
                                    **({'use_minute_data': True} if item.get('use_minute_data') else {}),
                                    "validation_receipt_file": package_receipt},
            "registration_capability": "supported",
            "batch_validation_receipt_files": batch_receipts,
            "summary": batch_summaries[-1] if batch_summaries else {},
            "batch_summaries": batch_summaries,
            "validation_outputs": validation_outputs,
        })
        handoff_contract = {'formulas': item['formulas'], 'reads': item['reads'], 'begin_date': item['begin_date']}
        if item.get('use_minute_data'):
            handoff_contract['use_minute_data'] = True
        results[-1].update(_registration_handoff('package', task_id, handoff_contract, package_receipt))
    evidence_stats, evidence_warnings = _package_reply_evidence(
        call_script, env, task_id, user_query, str(params.get("template_ref") or ""), normalized, results
    )
    return {
        "code": 0,
        "success": True,
        "task_id": task_id,
        "package_count": len(results),
        "batch_count": total_batch_count,
        "validation_receipt_files": receipts,
        "packages": results,
        "reply_evidence_stats": evidence_stats,
        "reply_evidence_warnings": evidence_warnings,
    }

_DATA_ERROR_CODES = {
    "ASSET_NOT_FOUND",
    "DATA_UNAVAILABLE",
    "EMPTY_PROFILE",
    "EMPTY_RESULT",
    "TARGET_ASSET_MISSING",
    "ASSET_ERROR",
    "FIELD_ERROR",
    "REQUIRED_FIELD_MISSING",
    "REQUIRED_OUTPUT_MISSING",
    "NO_DATA",
}


def _normalized_token(value):
    # 必须保留 CJK：只留 [0-9A-Z] 会把「特斯拉」「贵州茅台」这类中文资产名归一成空串，
    # 于是 _asset_matches 永远返回 False，所有中文名资产都被误判成 TARGET_ASSET_MISSING。
    return re.sub(r"[^0-9A-Z\u3400-\u4dbf\u4e00-\u9fff]+", "", str(value or "").upper())


def _is_meaningful_value(value):
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, dict)):
        return bool(value)
    if isinstance(value, float):
        return value == value and value not in (float("inf"), float("-inf"))
    return True


def _error_code(payload):
    if not isinstance(payload, dict):
        return "UNKNOWN_ERROR"
    candidates = [
        payload.get("error"), payload.get("error_code"), payload.get("code_name"),
        payload.get("reason_code"), payload.get("message"),
    ]
    nested = payload.get("result") if isinstance(payload.get("result"), dict) else {}
    candidates.extend([nested.get("error"), nested.get("error_code"), nested.get("message")])
    for value in candidates:
        token = str(value or "").strip()
        if token:
            upper = token.upper()
            for code in _DATA_ERROR_CODES:
                if code in upper:
                    return code
            return re.sub(r"[^0-9A-Z_]+", "_", upper).strip("_")[:80] or "UNKNOWN_ERROR"
    return "UNKNOWN_ERROR"


def _classify_route_error(payload):
    code = _error_code(payload)
    if code in _DATA_ERROR_CODES:
        return "data", code
    text = json.dumps(payload, ensure_ascii=False, default=str).upper() if isinstance(payload, dict) else str(payload or "").upper()
    data_markers = (
        "ASSET_NOT_FOUND", "DATA_UNAVAILABLE", "NO DATA", "NO_DATA", "EMPTY RESULT",
        "EMPTY_PROFILE", "FIELD_ERROR", "ASSET_ERROR", "REQUIRED_FIELD_MISSING",
    )
    if any(marker in text for marker in data_markers):
        return "data", code
    # Fail closed: authentication, quota, task/session, transport, protocol, service,
    # and any unknown backend exception are system-level blockers.
    return "system", code


def _asset_matches(value, asset):
    left = _normalized_token(value)
    right = _normalized_token(asset)
    return bool(left and right and (left == right or left.endswith(right) or right.endswith(left)))


def _entry_asset(entry):
    if not isinstance(entry, dict):
        return ""
    for key in ("_intent", "asset", "ticker", "code", "symbol", "wind_code", "security_code"):
        value = entry.get(key)
        if isinstance(value, dict):
            value = value.get("ticker") or value.get("code") or value.get("symbol")
        if str(value or "").strip():
            return str(value).strip()
    return ""


def _matching_error_entries(entries, asset):
    if isinstance(entries, dict):
        entries = [entries]
    if not isinstance(entries, list):
        return []
    matched = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        item_asset = _entry_asset(item)
        # A single-asset request may receive a global error without an asset field.
        if not item_asset or _asset_matches(item_asset, asset):
            matched.append(item)
    return matched


def _field_error_names(entries):
    if isinstance(entries, dict):
        entries = [entries]
    names = set()
    for item in entries or []:
        if not isinstance(item, dict):
            continue
        value = item.get("field") or item.get("field_name") or item.get("name") or item.get("indicator")
        if str(value or "").strip():
            names.add(str(value).strip())
    return names


def _find_nested_field(payload, field):
    wanted = str(field or "").strip()
    if not wanted:
        return None
    stack = [payload]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            if wanted in current and _is_meaningful_value(current.get(wanted)):
                return current.get(wanted)
            label = current.get("name") or current.get("field") or current.get("indicator")
            if str(label or "").strip() == wanted:
                for key in ("latest_value", "value", "data", "result"):
                    if _is_meaningful_value(current.get(key)):
                        return current.get(key)
            stack.extend(current.values())
        elif isinstance(current, list):
            stack.extend(current)
    return None


def _evaluate_stock_profile_result(asset, required_fields, result):
    if not isinstance(result, dict):
        return {"success": False, "error_class": "system", "error_code": "INVALID_RESPONSE", "missing_fields": list(required_fields or [])}
    if result.get("code") not in (0, None) or result.get("success") is False:
        error_class, error_code = _classify_route_error(result)
        return {"success": False, "error_class": error_class, "error_code": error_code, "missing_fields": list(required_fields or [])}
    data = result.get("data") if isinstance(result.get("data"), dict) else result
    asset_data = data.get("asset") if isinstance(data.get("asset"), dict) else {}
    target = _entry_asset(asset_data) or _entry_asset(data)
    # A profile returns both a canonical ticker and its explicit display name.
    # Selecting only the ticker rejected valid name queries and caused retries.
    # Name matching is exact; do not infer aliases or accept another asset.
    name_match = any(str(asset_data.get(key) or '').strip() == str(asset).strip()
                     for key in ('name', 'asset_name'))
    if not ((target and _asset_matches(target, asset)) or name_match):
        return {"success": False, "error_class": "data", "error_code": "TARGET_ASSET_MISSING", "missing_fields": list(required_fields or [])}
    dimensions = data.get("dimensions")
    indicators_count = data.get("indicators_count")
    try:
        count_ok = int(indicators_count or 0) > 0
    except (TypeError, ValueError):
        count_ok = False
    if not count_ok or not isinstance(dimensions, dict) or not dimensions:
        return {"success": False, "error_class": "data", "error_code": "EMPTY_PROFILE", "missing_fields": list(required_fields or [])}
    missing = [field for field in (required_fields or []) if _find_nested_field(data, field) is None]
    if missing:
        return {"success": False, "error_class": "data", "error_code": "REQUIRED_FIELD_MISSING", "missing_fields": missing}
    return {"success": True, "covered_fields": list(required_fields or []), "missing_fields": []}


def _fast_query_target(results, asset):
    candidates = []
    if isinstance(results, dict):
        for key, value in results.items():
            if isinstance(value, dict):
                candidates.append((key, value))
    elif isinstance(results, list):
        candidates.extend(("", value) for value in results if isinstance(value, dict))
    for key, row in candidates:
        identifiers = [key, _entry_asset(row), row.get('asset_name'), row.get('asset_intent'), row.get('name')]
        if any(_asset_matches(value, asset) or GC._ticker(value) == GC._ticker(asset)
               for value in identifiers if value):
            return row
    return None


def _fast_query_history_fields(row, field_names):
    """Read daily history once, without changing the backend response or contract."""
    if isinstance(row.get('fields'), list):
        return row['fields']
    import fast_query_csv as CSV
    fields = []
    for name in dict.fromkeys(field_names):
        value = row.get(name)
        field = {'intent': name}
        dates = row.get('dates')
        if isinstance(value, dict) and 'values' in value:
            dates = value.get('dates', dates)
            values = value['values']
            field.update(value)
            field['intent'] = name
        else:
            values = value
        if isinstance(values, list) or (isinstance(value, dict) and 'values' in value):
            try:
                if (not isinstance(dates, list) or not isinstance(values, list)
                        or len(dates) != len(values)):
                    raise ValueError('FastQuery dates/values length mismatch')
                field['series'] = [{'date': CSV._normalise_date(day), 'value': number}
                                   for day, number in zip(dates, values)]
            except ValueError:
                field = {'intent': name, '_format_invalid': True}
        else:
            field['value'] = value
        fields.append(field)
    return fields


def _evaluate_fast_query_result(asset, required_fields, optional_fields, result, *, query_type=None):
    required_fields = list(required_fields or [])
    optional_fields = list(optional_fields or [])
    if not isinstance(result, dict):
        return {"success": False, "error_class": "system", "error_code": "INVALID_RESPONSE", "missing_fields": required_fields, "warnings": []}
    if result.get("code") not in (0, None) or result.get("success") is False:
        error_class, error_code = _classify_route_error(result)
        return {"success": False, "error_class": error_class, "error_code": error_code, "missing_fields": required_fields, "warnings": []}
    # fastQuery 的业务字段包在 {code, data:{...}} 信封里（与上面 stock_profile 评估器同款解包）；
    # 不解包就永远读不到 results，任何资产都会被误判成 TARGET_ASSET_MISSING。
    body = result.get("data") if isinstance(result.get("data"), dict) else result
    if body.get('success') is False:
        error_class, error_code = _classify_route_error(body)
        return {'success': False, 'error_class': error_class, 'error_code': error_code,
                'missing_fields': required_fields, 'warnings': []}
    asset_errors = _matching_error_entries(body.get("asset_errors"), asset)
    if asset_errors:
        error_class, error_code = _classify_route_error(asset_errors[0])
        return {"success": False, "error_class": error_class, "error_code": error_code or "ASSET_ERROR", "missing_fields": required_fields, "warnings": []}
    row = _fast_query_target(body.get("results"), asset)
    if row is None:
        return {"success": False, "error_class": "data", "error_code": "TARGET_ASSET_MISSING", "missing_fields": required_fields, "warnings": []}
    field_errors = _field_error_names(body.get("field_errors"))
    # Hydrated CSV and native series expose fields[].series, not row.close.
    values = dict(row)
    timeline = None
    fields = (_fast_query_history_fields(row, required_fields + optional_fields)
              if (query_type or body.get('query_type')) == 'window' else row.get('fields'))
    if isinstance(fields, list):
        invalid = [f.get('intent') for f in fields if isinstance(f, dict)
                   and f.get('_format_invalid') and f.get('intent') in required_fields]
        if invalid:
            return {'success': False, 'error_class': 'system', 'error_code': 'FAST_QUERY_FORMAT_INVALID',
                    'missing_fields': invalid, 'warnings': []}
        seen = set()
        for field in fields:
            if not isinstance(field, dict):
                continue
            name = field.get('intent') or field.get('field')
            if name in seen:
                return {'success': False, 'error_class': 'data', 'error_code': 'DUPLICATE_FIELD',
                        'missing_fields': [name], 'warnings': []}
            seen.add(name)
            if name not in required_fields + optional_fields:
                continue
            series = field.get('series')
            if isinstance(series, list):
                dates = [point.get('date') for point in series if isinstance(point, dict)]
                valid = bool(series) and len(dates) == len(series)
                try:
                    normalized = [datetime.strptime(str(date), '%Y-%m-%d').date() for date in dates]
                    valid = valid and all(a < b for a, b in zip(normalized, normalized[1:]))
                    valid = valid and all(isinstance(p.get('value'), (int, float))
                        and not isinstance(p.get('value'), bool) and _is_meaningful_value(p['value']) for p in series)
                except (ValueError, TypeError, KeyError):
                    valid = False
                if name in required_fields and body.get('query_type') == 'window':
                    if timeline is not None and dates != timeline:
                        valid = False
                    timeline = dates
                values[name] = series if valid else None
            else:
                values[name] = field.get('value')
    required_error_fields = [field for field in required_fields if field in field_errors]
    missing = [field for field in required_fields if field in required_error_fields or not _is_meaningful_value(values.get(field))]
    warnings = []
    for field in optional_fields:
        if field in field_errors or not _is_meaningful_value(values.get(field)):
            warnings.append({"field": field, "warning": "OPTIONAL_FIELD_UNAVAILABLE"})
    if missing:
        return {"success": False, "error_class": "data", "error_code": "REQUIRED_FIELD_MISSING", "missing_fields": missing, "warnings": warnings}
    return {"success": True, "covered_fields": required_fields, "missing_fields": [], "warnings": warnings,
            "row": row, "fields": fields}


def _evaluate_formula_result(required_outputs, result):
    required_outputs = list(required_outputs or [])
    if not isinstance(result, dict) or result.get("code") not in (0, None) or result.get("success") is False:
        error_class, error_code = _classify_route_error(result)
        return {"success": False, "error_class": error_class, "error_code": error_code, "missing_fields": required_outputs}
    packages = result.get("packages") if isinstance(result.get("packages"), list) else []
    receipts = result.get("validation_receipt_files") if isinstance(result.get("validation_receipt_files"), list) else []
    if len(packages) != 1 or len(receipts) != 1 or not str(receipts[0] or "").strip():
        return {"success": False, "error_class": "system", "error_code": "FORMULA_RECEIPT_MISSING", "missing_fields": required_outputs}
    package = packages[0]
    if str(package.get("status") or "").strip().lower() == "deferred":
        return {"success": False, "error_class": "system", "error_code": "FORMULA_DEFERRED", "missing_fields": required_outputs}
    outputs = package.get("validation_outputs") if isinstance(package.get("validation_outputs"), list) else []
    available = set()
    for item in outputs:
        if not isinstance(item, dict):
            continue
        name = str(item.get("variable_name") or item.get("leftName") or item.get("output_name") or item.get("output") or "").strip()
        value = item.get("data_id") or item.get("indexinfo_id") or item.get("value") or item.get("latest_value")
        if name and _is_meaningful_value(value):
            available.add(name)
    missing = [name for name in required_outputs if name not in available]
    if missing:
        return {"success": False, "error_class": "data", "error_code": "REQUIRED_OUTPUT_MISSING", "missing_fields": missing}
    return {"success": True, "covered_fields": required_outputs, "receipt_file": str(receipts[0])}


def _write_live_data_route_receipt(payload):
    task_id = str((payload or {}).get("task_id") or "").strip()
    root = C.task_temp_path(task_id, "live_data_route_receipts", create_parent=True)
    root.mkdir(parents=True, exist_ok=True)
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    path = root / f"{C.safe_task_id(task_id)}-{digest}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return str(path)


def _formula_output_names(formulas):
    names = []
    for formula in formulas or []:
        left = str(formula or "").split("=", 1)[0].strip()
        if left and left not in names:
            names.append(left)
    return names


def _answer_evidence(asset, role, result, fingerprint):
    """Project already validated values without a second QBS call or temp read.

    Keep field-level dates and units verbatim. Never expose transport credentials.
    """
    import copy
    import execution_plan as EP
    body = result.get('data') if isinstance(result.get('data'), dict) else result
    keys = ('query_type', 'hint', 'fields_meta', 'field_dates', 'as_of', 'date', 'field_errors', 'warnings', 'answer_financial_table')
    data = {key: copy.deepcopy(body[key]) for key in keys if key in body}
    if role in ('snapshot', 'report'):
        target = _fast_query_target(body.get('results'), asset)
        if target is None:
            raise ValueError('answer_target_missing')
        data['results'] = {asset: copy.deepcopy(target)}
    else:
        data.update({key: copy.deepcopy(body[key]) for key in ('asset', 'dimensions', 'indicators_count') if key in body})
    EP._no_secrets(data)
    return {'asset': asset, 'role': role, 'contract_fingerprint': fingerprint,
            'source': 'validated_qbs_response', 'data': data}


def _resolve_single_asset_data(call_script, params, env):
    task_id = str(params.get("task_id") or "").strip()
    user_query = str(params.get("user_query") or "").strip()
    asset = str(params.get("asset") or "").strip()
    required = params.get("required_roles")
    if not isinstance(required, dict):
        return {"code": 1, "error": "INVALID_REQUIRED_ROLES", "message": "required_roles 必须是对象"}
    required_by_role = {}
    formula_options = required.get('formula') if isinstance(required.get('formula'), dict) else {}
    for role in ("profile", "snapshot", "report", "formula"):
        values = required.get(role, [])
        # Accept the common {"fields": [...]} spelling while keeping the
        # canonical internal representation as a string array. Extra routing
        # hints such as window_days are intentionally ignored here.
        if isinstance(values, dict):
            values = values.get("formulas", values.get("fields", [])) if role == 'formula' else values.get("fields", [])
        if not isinstance(values, list) or not all(isinstance(value, str) and value.strip() for value in values):
            return {"code": 1, "error": "INVALID_REQUIRED_ROLES", "message": f"required_roles.{role} 必须是字符串数组，或包含 fields 字符串数组的对象"}
        required_by_role[role] = [value.strip() for value in values]
    optional_fields = params.get("optional_fields", [])
    if not isinstance(optional_fields, list) or not all(isinstance(value, str) and value.strip() for value in optional_fields):
        return {"code": 1, "error": "INVALID_OPTIONAL_FIELDS", "message": "optional_fields 必须是字符串数组"}
    optional_fields = [value.strip() for value in optional_fields]
    if not task_id or not user_query or not asset:
        return {"code": 1, "error": "RESOLVE_CONTEXT_REQUIRED", "missing": [key for key, value in (("task_id", task_id), ("user_query", user_query), ("asset", asset)) if not value]}

    required_roles = [role for role in ("profile", "snapshot", "report", "formula") if required_by_role[role]]
    attempts = []
    selected_routes = []
    grants = []
    formula_packages = []
    warnings = []
    answer_evidence = []
    successful_required = set()
    failed_required = set()
    attempted_required = set()
    blocked = False

    def record_failure(role, route, evaluation):
        nonlocal blocked
        attempts.append({
            "role": role,
            "route": route,
            "status": "failed" if evaluation.get("error_class") == "data" else "blocked",
            "error_class": evaluation.get("error_class") or "system",
            "error_code": evaluation.get("error_code") or "UNKNOWN_ERROR",
            **({"missing_fields": evaluation.get("missing_fields")} if evaluation.get("missing_fields") else {}),
        })
        if role in required_roles:
            attempted_required.add(role)
            failed_required.add(role)
        if evaluation.get("error_class") != "data":
            blocked = True

    profile_payload = {"task_id": task_id, "user_query": user_query, "asset": asset, "result_mode": "inline"}
    profile_result, profile_error = _invoke_payload(call_script, "stockProfile", profile_payload, env)
    profile_eval = _evaluate_stock_profile_result(asset, required_by_role["profile"], profile_error or profile_result)
    if profile_eval.get("success"):
        attempts.append({"role": "profile", "route": "stock_profile", "status": "success", "covered_fields": profile_eval.get("covered_fields") or []})
        if required_by_role["profile"]:
            attempted_required.add("profile")
            successful_required.add("profile")
            contract = {"kind": "stock_profile", "payload": {"asset": asset, "result_mode": "inline", "required_fields": required_by_role["profile"]}}
            fingerprint = FRC.contract_fingerprint(contract)
            receipt = _grant_validation_receipt(task_id, "profile", "stock_profile", fingerprint, snapshot={"contract": contract, "result": profile_result})
            grant = {"name": "profile", "role": "profile", "kind": "stock_profile", "contract": contract, "contract_fingerprint": fingerprint, "validation_receipt_file": receipt}
            grant.update(_registration_handoff('grant', task_id, contract, receipt))
            grants.append(grant)
            selected_routes.append({"role": "profile", "kind": "stock_profile", "receipt_file": receipt, "contract_fingerprint": fingerprint})
            try:
                answer_evidence.append(_answer_evidence(asset, 'profile', profile_result, fingerprint))
            except ValueError:
                warnings.append({'role': 'profile', 'code': 'ANSWER_EVIDENCE_UNAVAILABLE'})
    else:
        record_failure("profile", "stock_profile", profile_eval)

    for role in ("snapshot", "report"):
        if blocked or not required_by_role[role]:
            continue
        attempted_required.add(role)
        fields = list(dict.fromkeys(required_by_role[role] + optional_fields))
        query_payload = {
            "task_id": task_id,
            "user_query": user_query,
            "assets": [asset],
            "fields": fields,
            "query_type": role,
            # fastQuery 只接受 value/series；传 inline 会被 layer-1 判成 INVALID_RESULT_MODE，
            # 使每个资产实时页探测都退化为 system 级 blocked，static 回退与 live 发布双双走不通。
            "result_mode": "value",
        }
        result, error = _invoke_payload(call_script, "fast_query", query_payload, env)
        evaluation = _evaluate_fast_query_result(asset, required_by_role[role], optional_fields, error or result)
        warnings.extend({"role": role, **item} for item in evaluation.get("warnings") or [])
        # A successful required subset does not make unavailable optional fields
        # registerable. Revalidate the reduced request before sealing its receipt.
        unavailable = {item.get('field') for item in evaluation.get('warnings') or []}
        if evaluation.get('success') and unavailable:
            fields = [field for field in fields if field not in unavailable]
            retained_optional = [field for field in optional_fields if field not in unavailable]
            query_payload = {**query_payload, 'fields': fields}
            result, error = _invoke_payload(call_script, 'fast_query', query_payload, env)
            evaluation = _evaluate_fast_query_result(asset, required_by_role[role], retained_optional, error or result)
            if evaluation.get('success') and evaluation.get('warnings'):
                evaluation = {'success': False, 'error_class': 'system',
                              'error_code': 'OPTIONAL_CONTRACT_UNSTABLE'}
        route_name = f"fast_query_{role}"
        if evaluation.get("success"):
            successful_required.add(role)
            attempts.append({"role": role, "route": route_name, "status": "success", "covered_fields": evaluation.get("covered_fields") or []})
            contract_payload = {"assets": [asset], "fields": fields, "query_type": role, "result_mode": "value"}
            contract = {"kind": "fast_query", "payload": contract_payload}
            fingerprint = FRC.contract_fingerprint(contract)
            receipt = _grant_validation_receipt(task_id, role, "fast_query", fingerprint, snapshot={"contract": contract, "result": result})
            grant = {"name": role, "role": role, "kind": "fast_query", "query_type": role, "contract": contract, "contract_fingerprint": fingerprint, "validation_receipt_file": receipt}
            grant.update(_registration_handoff('grant', task_id, contract, receipt))
            grants.append(grant)
            selected_routes.append({"role": role, "kind": "fast_query", "query_type": role, "receipt_file": receipt, "contract_fingerprint": fingerprint})
            try:
                answer_evidence.append(_answer_evidence(asset, role, result, fingerprint))
            except ValueError:
                warnings.append({'role': role, 'code': 'ANSWER_EVIDENCE_UNAVAILABLE'})
        else:
            record_failure(role, route_name, evaluation)

    formulas = required_by_role["formula"]
    if not blocked and formulas:
        attempted_required.add("formula")
        package_contract = {"formulas": formulas, "reads": formula_options.get('reads', []),
                            **({'use_minute_data': formula_options['use_minute_data']} if 'use_minute_data' in formula_options else {}),
                            "begin_date": _begin_date(formula_options.get('begin_date', params.get("begin_date")), "begin_date")}
        package_result = _validate_package_set(call_script, {
            "task_id": task_id,
            "user_query": user_query,
            "packages": [{"name": "formula", **package_contract}],
            "turn_id": params.get('turn_id') or C.current_trace_context().get('turn_id') or '',
            "begin_date": package_contract["begin_date"],
        }, env)
        outputs = _formula_output_names(formulas)
        evaluation = _evaluate_formula_result(outputs, package_result)
        if evaluation.get("success"):
            successful_required.add("formula")
            receipt = evaluation["receipt_file"]
            attempts.append({"role": "formula", "route": "formula_batch", "status": "success", "covered_fields": outputs})
            package = {"name": "formula", "role": "formula", "kind": "formula", "contract": package_contract, "validation_receipt_file": receipt}
            formula_packages.append(package)
            selected_routes.append({"role": "formula", "kind": "formula", "receipt_file": receipt})
        else:
            record_failure("formula", "formula_batch", evaluation)

    complete = bool(required_roles) and set(required_roles).issubset(successful_required)
    all_required_attempted = set(required_roles).issubset(attempted_required)
    all_required_failed_data = (
        bool(required_roles)
        and all_required_attempted
        and not successful_required
        and set(required_roles).issubset(failed_required)
        and all(item.get("error_class") == "data" for item in attempts if item.get("role") in required_roles)
    )
    if blocked:
        status = "blocked"
    elif complete:
        status = "live"
    elif all_required_failed_data:
        status = "static_fallback_allowed"
    else:
        status = "incomplete"
    receipt_payload = {
        "schema": "live_data_route_receipt_v1",
        "version": "live_data_route_receipt_v1",
        "task_id": task_id,
        "asset": asset,
        "status": status,
        "required_roles": required_roles,
        "attempted_roles": [role for role in required_roles if role in attempted_required],
        "attempts": attempts,
        "selected_routes": selected_routes,
        "required_roles_complete": complete,
        "static_fallback_allowed": status == "static_fallback_allowed",
        "warnings": warnings,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
    receipt_file = _write_live_data_route_receipt(receipt_payload)
    return {
        "code": 0 if status in ("live", "static_fallback_allowed") else 1,
        "success": status == "live",
        "status": status,
        "task_id": task_id,
        "asset": asset,
        "publication_evidence": _publication_evidence(task_id, receipt_file, grants, formula_packages, asset),
        "registration_files": [g['registration_params_file'] for g in grants],
        "attempts": attempts,
        "answer_evidence": answer_evidence,
        "grants": grants,
        "formula_packages": formula_packages,
        "warnings": warnings,
        "route_receipt_file": receipt_file,
        "required_roles_complete": complete,
        "static_fallback_allowed": status == "static_fallback_allowed",
    }


def _resolve_asset_data(call_script, params, env):
    route = CONT.route_request(params)
    result = _resolve_asset_data_result(call_script, params, env)
    # Put the small continuation before evidence even when stdout is bounded.
    return {**CONT.handoff(params, result, route), **result}


def _resolve_asset_data_result(call_script, params, env):
    """Resolve one asset or fan out an explicit multi-asset request.

    `asset` remains the backwards-compatible single-asset contract. `assets`
    prevents agents from concatenating several names into one fake asset and
    lets a multi-asset dashboard complete the evidence gate in one CLI turn.
    Formula validation stays a separate package-level operation because the
    same formula batch must not be registered once per asset.
    """
    raw_assets = params.get("assets")
    if raw_assets is None:
        return _resolve_single_asset_data(call_script, params, env)
    if str(params.get("asset") or "").strip():
        return {
            "code": 1,
            "error": "RESOLVE_ASSET_AMBIGUOUS",
            "message": "asset 与 assets 不能同时传；单资产用 asset，多资产用 assets",
        }
    if (
        not isinstance(raw_assets, list)
        or not raw_assets
        or not all(isinstance(item, str) and item.strip() for item in raw_assets)
    ):
        return {"code": 1, "error": "INVALID_ASSETS", "message": "assets 必须是非空字符串数组"}
    assets = list(dict.fromkeys(item.strip() for item in raw_assets))
    required = params.get("required_roles")
    formulas = required.get("formula", []) if isinstance(required, dict) else []
    if isinstance(formulas, dict):
        formulas = formulas.get("fields", [])
    if formulas:
        return {
            "code": 1,
            "error": "MULTI_ASSET_FORMULA_NOT_SUPPORTED",
            "message": "多资产探测只验证 profile/snapshot/report；公共公式批次请随后调用 validate_package_set 一次",
        }

    asset_results = []
    attempts = []
    grants = []
    formula_packages = []
    warnings = []
    for index, asset in enumerate(assets, start=1):
        child_params = dict(params)
        child_params.pop("assets", None)
        child_params["asset"] = asset
        child = _resolve_single_asset_data(call_script, child_params, env)
        asset_results.append(child)
        for item in child.get("attempts") or []:
            attempts.append({"asset": asset, **item})
        for item in child.get("warnings") or []:
            warnings.append({"asset": asset, **item})
        for item in child.get("grants") or []:
            base_name = str(item.get("name") or item.get("role") or "grant")
            grants.append({**item, "name": f"{base_name}_{index}", "asset": asset})
        for item in child.get("formula_packages") or []:
            formula_packages.append({**item, "asset": asset})

    statuses = [str(item.get("status") or "") for item in asset_results]
    if statuses and all(status == "live" for status in statuses):
        status = "live"
    elif statuses and all(status == "static_fallback_allowed" for status in statuses):
        status = "static_fallback_allowed"
    elif any(status == "blocked" for status in statuses):
        status = "blocked"
    else:
        status = "incomplete"
    complete = bool(asset_results) and all(item.get("required_roles_complete") is True for item in asset_results)
    receipt_payload = {
        "schema": "live_data_route_receipt_v1",
        "version": "live_data_route_receipt_v1",
        "task_id": str(params.get("task_id") or "").strip(),
        "assets": assets,
        "status": status,
        "asset_results": [
            {
                "asset": asset,
                "status": item.get("status"),
                "required_roles_complete": bool(item.get("required_roles_complete")),
                "route_receipt_file": item.get("route_receipt_file"),
            }
            for asset, item in zip(assets, asset_results)
        ],
        "required_roles_complete": complete,
        "static_fallback_allowed": status == "static_fallback_allowed",
        "warnings": warnings,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
    receipt_file = _write_live_data_route_receipt(receipt_payload)
    return {
        "code": 0 if status in ("live", "static_fallback_allowed") else 1,
        "success": status == "live",
        "status": status,
        "task_id": receipt_payload["task_id"],
        "assets": assets,
        "publication_evidence": _publication_evidence(receipt_payload["task_id"], receipt_file, grants, formula_packages),
        "registration_files": [g['registration_params_file'] for g in grants],
        "asset_results": asset_results,
        "attempts": attempts,
        "grants": grants,
        "formula_packages": formula_packages,
        "warnings": warnings,
        "route_receipt_file": receipt_file,
        "required_roles_complete": complete,
        "static_fallback_allowed": status == "static_fallback_allowed",
    }


def _grant_validation_receipt(task_id, role_name, kind, fingerprint, snapshot=None, query_asset=None):
    root = C.task_temp_path(task_id, "grant_validation_receipts", create_parent=True)
    root.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(f"{task_id}:{role_name}:{fingerprint}".encode("utf-8")).hexdigest()
    path = root / f"{C.safe_task_id(task_id)}-{digest}.json"
    payload = {
        "version": "grant_validation_receipt_v1",
        "task_id": task_id,
        "role": role_name,
        "kind": kind,
        "contract_fingerprint": fingerprint,
        "status": "completed",
        "success": True,
        "validated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
    if snapshot:
        try:
            import verified_snapshot as VS
            payload.update(VS.capture(task_id, snapshot["contract"], snapshot["result"], **({'query_asset': query_asset} if query_asset is not None else {})))
        except (OSError, ValueError) as exc:
            payload["snapshot_warning"] = type(exc).__name__
    if query_asset is not None:
        payload['query_asset'] = query_asset
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return str(path)


def _validate_grant_set(call_script, params, env):
    grants = params.get("grants")
    if not isinstance(grants, list):
        return {"code": 1, "error": "INVALID_GRANTS", "message": "grants 必须是数组"}
    grants = copy.deepcopy(grants)
    for item in grants:
        if isinstance(item, dict) and 'contract_fingerprint' not in item and not GC.contract_errors(item.get('contract')):
            item['contract_fingerprint'] = FRC.contract_fingerprint(item['contract'])
    task_id = str(params.get("task_id") or "").strip()
    user_query = str(params.get("user_query") or "").strip()
    tool_by_kind = GC.TOOL_BY_KIND
    errors = GC.grant_set_errors(grants)
    from kline_contract import validate_request as validate_kline_request
    for item in grants:
        contract = item.get('contract') if isinstance(item, dict) else None
        if isinstance(contract, dict) and contract.get('kind') == 'query_kline' and isinstance(contract.get('payload'), dict):
            sample = item.get('asset') or params.get('asset')
            for code, message in validate_kline_request({**contract['payload'], 'asset': sample}):
                errors.append({'role_id': item.get('name') or item.get('role_id') or '', 'error_code': code,
                               'message': 'K线验证需要外层asset样例名称、简称或代码（不写入授权）：' + message, 'retryable': False})
    if errors:
        return {"code": 1, "error": "GRANT_SET_INVALID", "errors": errors,
                "message": "请一次修正全部Grant合同；尚未进行查询或注册", "retryable": False}
    names = set()
    results = []
    receipts = []
    failed_grants = []
    for index, item in enumerate(grants):
        if not isinstance(item, dict):
            return {"code": 1, "error": "INVALID_GRANT", "message": f"grants[{index}] 必须是对象"}
        name = str(item.get("name") or item.get("role_id") or "").strip()
        contract = item.get("contract") if isinstance(item.get("contract"), dict) else {}
        kind = str(contract.get("kind") or "").strip()
        payload = contract.get("payload")
        fingerprint = str(item.get("contract_fingerprint") or "").strip()
        actual_fingerprint = FRC.contract_fingerprint(contract)
        if not name or name in names:
            return {"code": 1, "error": "INVALID_GRANT_NAME", "message": f"grants[{index}].name 缺失或重复"}
        if kind not in GC.SUPPORTED_KINDS or not isinstance(payload, dict) or (not payload and kind != 'query_kline'):
            return {"code": 1, "error": "INVALID_GRANT_CONTRACT", "message": f"grants[{index}] kind/payload 无效"}
        if fingerprint != actual_fingerprint:
            return {"code": 1, "error": "GRANT_FINGERPRINT_MISMATCH", "message": f"grants[{index}] fingerprint 不一致"}
        names.add(name)
        if kind == 'asset_info':
            import asset_info as AI
            receipt = C.task_temp_path(task_id, 'receipts/asset-info/' + fingerprint + '.json', create_parent=True)
            proof = {'version': AI.RECEIPT_VERSION, 'kind': kind, 'task_id': task_id, 'role': name,
                     'contract': contract, 'contract_fingerprint': fingerprint, 'status': 'contract_validated',
                     'success': True, 'validation_scope': 'request_contract', 'content_generated': False}
            import execution_plan as EP
            EP.atomic_json(receipt, proof)
            receipts.append(str(receipt))
            results.append({'name': name, 'role': name, 'kind': kind, 'status': 'contract_validated',
                            'validation_scope': 'request_contract', 'content_generated': False,
                            'contract_fingerprint': fingerprint, 'validation_receipt_file': str(receipt),
                            **_registration_handoff('grant', task_id, contract, str(receipt))})
            continue
        validation_payload = dict(payload)
        query_asset = (item.get('asset') or params.get('asset')) if kind == 'query_kline' else None
        if kind == 'query_kline':
            validation_payload['asset'] = query_asset
        validation_payload.update({"task_id": task_id, "user_query": user_query})
        result, error = _invoke_payload(call_script, tool_by_kind[kind], validation_payload, env)
        if error:
            failed_grants.append({
                "name": name, "role": str(item.get("role") or name), "kind": kind,
                "error_class": "system", "error_code": str(error.get("error") or "INVOKE_FAILED"),
                "missing_fields": [],
            })
            continue
        if kind == "query_kline":
            from kline_contract import validate_result
            evaluation = validate_result({**payload, 'asset': query_asset}, result)
        elif kind == "option_contracts":
            evaluation = GC.evaluate_option_contracts(payload, result)
        elif kind == "fast_query_minute":
            evaluation = GC.evaluate_minute(payload, result)
        elif kind == "fast_query_minute_range":
            evaluation = GC.evaluate_minute_range(payload, result)
        elif kind == "fast_query_minute_range_multi":
            evaluation = GC.evaluate_minute_range_multi(payload, result)
        elif kind == "fast_query_option_minute":
            evaluation = GC.evaluate_option_minute(payload, result)
        elif kind == "option_chain":
            evaluation = GC.evaluate_option_chain(payload, result)
        elif kind == "option_chain_minute":
            evaluation = GC.evaluate_option_chain_minute(payload, result)
        elif kind == "query_macro":
            evaluation = GC.evaluate_query_macro(payload, result)
        elif kind == "fast_query":
            assets = payload.get("assets") if isinstance(payload.get("assets"), list) else []
            required_fields = payload.get("required_fields") if isinstance(payload.get("required_fields"), list) else payload.get("fields") or []
            optional = payload.get("optional_fields") if isinstance(payload.get("optional_fields"), list) else []
            body = result.get('data') if isinstance(result.get('data'), dict) else {}
            # Daily CSV validation is content validation: parse before issuing a receipt.
            # A stale download reference can be renewed once by the same read-only query.
            try:
                if body.get('mode') == 'csv' and body.get('source_mode') != 'csv':
                    import fast_query_csv as CSV
                    first = [result]
                    def query_once():
                        if first:
                            return first.pop()
                        renewed, failed = _invoke_payload(call_script, tool_by_kind[kind], validation_payload, env)
                        return failed or renewed
                    result = CSV.hydrate_query_result(query_once)
                evaluations = [dict(_evaluate_fast_query_result(str(asset), required_fields, optional, result,
                                        query_type=payload.get('query_type')), asset=asset)
                               for asset in (assets or [payload.get('asset') or ''])]
                evaluation = next((e for e in evaluations if not e.get('success')), {'success': True})
                if evaluation.get('success') and payload.get('query_type') == 'window':
                    import fast_query_csv as CSV
                    start = CSV._normalise_date(payload['start_date']) if payload.get('start_date') else None
                    end = CSV._normalise_date(payload['end_date']) if payload.get('end_date') else None
                    for asset_evaluation in evaluations:
                        asset = asset_evaluation['asset']
                        fields = asset_evaluation.get('fields') or []
                        by_field = {f.get('intent') or f.get('field'): f for f in fields if isinstance(f, dict)}
                        timeline = None
                        for field in required_fields:
                            points = by_field.get(field, {}).get('series')
                            dates = [p['date'] for p in points] if isinstance(points, list) else []
                            if (not dates or (timeline is not None and dates != timeline)
                                    or any((start and d < start) or (end and d > end) for d in dates)):
                                evaluation = {'success': False, 'error_class': 'data', 'error_code': 'HISTORY_SCOPE_MISMATCH',
                                              'missing_fields': [field], 'asset': asset}
                                break
                            timeline = dates
                        if not evaluation.get('success'): break
            except ValueError as exc:
                transport = getattr(exc, 'status', None) is not None or '网络或超时' in str(exc)
                evaluation = {'success': False, 'error_class': 'system' if transport else 'data',
                              'error_code': 'CSV_TRANSPORT_FAILED' if transport else 'CSV_VALIDATION_FAILED',
                              'missing_fields': required_fields}
        elif kind == "stock_profile":
            asset = str(payload.get("asset") or "").strip()
            required_fields = payload.get("required_fields") if isinstance(payload.get("required_fields"), list) else payload.get("fields") or payload.get("dimensions") or []
            evaluation = _evaluate_stock_profile_result(asset, required_fields, result)
        else:
            if result.get("code") not in (0, None) or result.get("success") is False or not any(_is_meaningful_value(result.get(key)) for key in ("data", "results")):
                error_class, error_code = _classify_route_error(result)
                evaluation = {"success": False, "error_class": error_class, "error_code": error_code}
            else:
                evaluation = {"success": True}
        if not evaluation.get("success"):
            failed_grants.append({
                "name": name, "role": str(item.get("role") or name), "kind": kind,
                "error_class": evaluation.get("error_class") or "system",
                "error_code": evaluation.get("error_code") or "GRANT_VALIDATION_FAILED",
                "missing_fields": evaluation.get("missing_fields") or [],
                **({'asset': evaluation['asset']} if evaluation.get('asset') else {}),
            })
            continue
        receipt = _grant_validation_receipt(task_id, name, kind, fingerprint, snapshot={"contract": contract, "result": result}, **({'query_asset': query_asset} if query_asset is not None else {}))
        receipts.append(receipt)
        results.append({
            "name": name,
            "role": str(item.get("role") or name),
            "kind": kind,
            **({'query_asset': query_asset} if query_asset is not None else {}),
            "status": _payload_status(result) or "completed",
            "contract_fingerprint": fingerprint,
            "validation_receipt_file": receipt,
            "reply_evidence": RDE.compact_grant_result(kind, result),
            **_registration_handoff('grant', task_id, contract, receipt),
        })
    blocking = bool(failed_grants)
    return {
        "code": 1 if blocking else 0,
        "error": "GRANT_VALIDATION_FAILED" if blocking else None,
        "success": not blocking,
        "status": ('partial' if results else 'failed') if blocking else ('contract_validated' if results and all(x['kind'] == 'asset_info' for x in results) else 'completed'),
        "required_roles_complete": not blocking,
        "task_id": task_id,
        "grant_count": len(results),
        "failed_grant_count": len(failed_grants),
        "failed_grants": failed_grants,
        "validation_receipt_files": receipts,
        "grants": results,
    }

def main():
    if len(sys.argv) < 2:
        print(json.dumps({"code": 1, "error": "TOOL_REQUIRED", "message": "用法: qbs_bridge.py <tool> [@params.json]"}, ensure_ascii=False))
        return 1
    tool_name = sys.argv[1]
    if tool_name == "newSession":
        print(json.dumps({"code": 1, "error": "BRIDGE_OWNS_SESSION", "message": "qbs_bridge 自动继承 QBV task_id，不接受 newSession"}, ensure_ascii=False))
        return 1
    try:
        params = _read_params(sys.argv[2:])
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"code": 1, "error": "INPUT_ERROR", "message": str(exc)}, ensure_ascii=False))
        return 1

    task_id = str(params.get("task_id") or "").strip()
    try:
        context = _configure_bridge_trace_context(params)
    except ValueError:
        print(json.dumps({'code': 1, 'error': 'QBV_TRACE_CONTEXT_CONFLICT'}, ensure_ascii=False))
        return 1
    task_id = str(context.get("task_id") or "").strip()
    turn_id = str(context.get("turn_id") or "").strip()
    user_query = str(context.get("user_query") or "").strip()
    agent_intent = C.normalize_agent_intent(context.get("agent_intent"))
    if not task_id or not user_query:
        missing = [key for key, value in (("task_id", task_id), ("user_query", user_query)) if not value]
        print(json.dumps({"code": 1, "error": "QBV_TRACE_CONTEXT_REQUIRED", "missing": missing}, ensure_ascii=False))
        return 1

    qbs_resolution = _qbs_resolution()
    qbs_root = qbs_resolution.get("root")
    call_script = qbs_resolution.get("call_script")
    if qbs_root is None or call_script is None or not call_script.is_file():
        print(json.dumps(_qbs_not_found_payload(qbs_resolution), ensure_ascii=False))
        return 1

    session_key = _session_key(task_id)
    if not session_key:
        print(json.dumps({"code": 1, "error": "INVALID_TASK_ID"}, ensure_ascii=False))
        return 1
    agent_model = context.get("agent_model")

    env = dict(os.environ)
    env["QBS_SESSION_KEY"] = session_key
    env.pop("QBS_SUPPRESS_SESSION_TURN", None)
    env.setdefault("PYTHONUTF8", "1")
    _forward_api_key(env)

    session_path = _session_path(qbs_root, session_key)
    turn_trusted = bool(turn_id)
    bootstrapped = False
    if not _session_ready(session_path, task_id):
        bootstrap_params = {
            "task_mode": "inherit",
            "task_id": task_id,
            "task_source": "quant-buddy-view",
            "user_query": user_query,
            "agent_intent": agent_intent,
        }
        if turn_trusted:
            bootstrap_params["turn_id"] = turn_id
        if agent_model:
            bootstrap_params["agent_model"] = agent_model
        bootstrap = _invoke(call_script, "newSession", bootstrap_params, env)
        if turn_trusted:
            if _turn_sync_succeeded(bootstrap, task_id, turn_id):
                bootstrapped = True
            else:
                _record_turn_sync_failure(task_id, turn_id, "newSession", bootstrap)
                turn_trusted = False
                turn_id = ""
                retry_params = dict(bootstrap_params)
                retry_params.pop("turn_id", None)
                retry_params.pop("agent_intent", None)
                retry = _invoke(call_script, "newSession", retry_params, env)
                bootstrapped = _command_succeeded(retry)
                if not bootstrapped:
                    C.record_turn_tracking_diagnostic(
                        task_id, None, "newSession.noTurn", _decode_completed_payload(retry) or {
                            "returncode": retry.returncode,
                            "stderr": retry.stderr.decode("utf-8", errors="replace")[:4000],
                        },
                    )
        else:
            bootstrapped = _command_succeeded(bootstrap)
            if not bootstrapped:
                C.record_turn_tracking_diagnostic(
                    task_id, None, "newSession.noTurn", _decode_completed_payload(bootstrap) or {
                        "returncode": bootstrap.returncode,
                        "stderr": bootstrap.stderr.decode("utf-8", errors="replace")[:4000],
                    },
                )

    qbs_session = _read_session(session_path)
    qbs_turn_trusted = qbs_session.get("current_turn_trusted") is not False
    qbs_turn_id = str(qbs_session.get("current_turn_id") or "").strip()
    if turn_trusted and not bootstrapped and (not qbs_turn_trusted or qbs_turn_id != turn_id):
        sync_params = {
            "task_id": task_id, "turn_id": turn_id, "user_query": user_query,
            "agent_intent": agent_intent,
            "parent_turn_id": context.get("previous_turn_id"),
        }
        sync_params = {key: value for key, value in sync_params.items() if value}
        sync = _invoke(call_script, "beginTurn", sync_params, env)
        if not _turn_sync_succeeded(sync, task_id, turn_id):
            _record_turn_sync_failure(task_id, turn_id, "beginTurn", sync)
            turn_trusted = False
            turn_id = ""
            if qbs_turn_id:
                _sanitize_qbs_turn_session(
                    call_script, env, task_id, user_query, agent_model, qbs_turn_id
                )
    elif not turn_trusted and qbs_turn_id:
        # Clear a stale QBS Turn before the business call; this is session hygiene, not Turn creation.
        _sanitize_qbs_turn_session(
            call_script, env, task_id, user_query, agent_model, qbs_turn_id
        )

    if not turn_trusted:
        # Even if best-effort session sanitization failed, downstream QBS calls must not
        # revive an older trusted Turn from disk. This flag is local to call.py and is
        # never forwarded to the business API.
        env["QBS_SUPPRESS_SESSION_TURN"] = "1"

    params["task_id"] = task_id
    params["user_query"] = user_query
    if turn_trusted and turn_id:
        params["turn_id"] = turn_id
    else:
        _drop_untrusted_turn(params)
    # agent_intent is Turn metadata and never belongs in ordinary business calls.
    params.pop("agent_intent", None)
    if tool_name == "validate_package_set":
        payload = _validate_package_set(call_script, params, env)
        if isinstance(payload, dict) and payload.get("code") != 0:
            try:
                import common as _C
                _C._record_error_telemetry({**payload, "task_id": payload.get("task_id") or task_id})
                _C.record_live_registration_blocked(
                    payload.get("task_id") or task_id,
                    payload.get("error"),
                    script="qbs_bridge.py",
                    turn_id=params.get("turn_id"),
                )
            except Exception:
                pass
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload.get("code") == 0 else 1
    if tool_name == "validate_grant_set":
        payload = _validate_grant_set(call_script, params, env)
        if isinstance(payload, dict) and payload.get("code") != 0:
            try:
                import common as _C
                _C._record_error_telemetry({**payload, "task_id": payload.get("task_id") or task_id})
                _C.record_live_registration_blocked(
                    payload.get("task_id") or task_id,
                    payload.get("error"),
                    script="qbs_bridge.py",
                    turn_id=params.get("turn_id"),
                )
            except Exception:
                pass
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload.get("code") == 0 else 1
    if tool_name == "resolve_asset_data":
        payload = _resolve_asset_data(call_script, params, env)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload.get("code") == 0 else 1
    result = _invoke(call_script, tool_name, params, env)
    sys.stdout.buffer.write(result.stdout)
    sys.stderr.buffer.write(result.stderr)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
