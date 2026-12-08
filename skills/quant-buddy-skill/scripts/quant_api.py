#!/usr/bin/env python3
"""
观照量化 API —— Python 可编程接口

供业务 Skill 的脚本 import 使用，底层走 executor.py REST API，不依赖 MCP 协议。
所有工具名、参数格式、认证、session 管理均复用 quant-buddy-skill 的基础设施。

用法：
    import sys
    sys.path.insert(0, r"/path/to/quant-buddy-skill/scripts")
    from quant_api import QuantAPI

    api = QuantAPI()                  # 自动定位 skill root
    api.new_session()                 # 独立任务：生成新 task_id
    # 上游编排：api.new_session(task_id="...", task_mode="inherit", task_source="quant-buddy-view")
    r = api.run_multi_formula(formulas=["X=收盘价(贵州茅台)"], begin_date=20160101)
    ids = api.extract_obj_ids(r)      # {"X": "60f..."}
    d = api.read_data(ids=list(ids.values()), mode="signature")

依赖：仅 Python 标准库（json, os, re, sys, uuid）。
"""

import base64
import io
import json
import os
import re
import sys
import uuid

from task_context import (
    TaskContextError,
    adopt_host_context,
    host_turn_receipt,
    build_new_session_context,
    build_turn_context,
    clear_turn_session_context,
    inject_or_validate_task_id,
    inject_or_validate_turn_context,
    may_replace_session_task_id,
    normalize_agent_intent,
    record_turn_tracking_diagnostic,
    session_context_fields,
    tracking_reason_code,
    tracking_result_outcome,
    turn_session_fields,
)

__all__ = ["QuantAPI"]

# 本文件所在目录 = quant-buddy-skill/scripts/
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_SKILL_ROOT = os.path.dirname(_SCRIPT_DIR)


def _read_skill_version(skill_root: str = _SKILL_ROOT) -> str:
    """从 SKILL.md frontmatter 读取 version 字段；读取失败时返回空字符串。"""
    skill_md = os.path.join(skill_root, "SKILL.md")
    try:
        with open(skill_md, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("version:"):
                    return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return ""


def _materialize_chart_artifact(raw: dict, params: dict, skill_root: str) -> dict:
    """Persist renderChart/renderKLine base64 as a real local artifact.

    The programmable QuantAPI path bypasses call.py, so it must perform the same
    materialization itself. Failures stay non-fatal for the data response but are
    made explicit through ``artifact_error``; a path is returned only after the
    file exists and is non-empty.
    """
    if not isinstance(raw, dict) or raw.get("code") != 0:
        return raw
    data = raw.get("data")
    if not isinstance(data, dict):
        return raw
    encoded = data.get("base64")
    if not isinstance(encoded, str) or not encoded.strip():
        return raw

    value = encoded.strip()
    mime = ""
    payload = value
    if value.startswith("data:") and "," in value:
        header, payload = value.split(",", 1)
        mime = header[5:].split(";", 1)[0].lower()
    if not mime:
        mime = str(data.get("mime_type") or "").strip().lower()
    source_format = str(data.get("format") or "").strip().lower().lstrip(".")
    extension = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/webp": ".webp",
        "image/gif": ".gif",
    }.get(mime, {
        "png": ".png",
        "jpeg": ".jpg",
        "jpg": ".jpg",
        "webp": ".webp",
        "gif": ".gif",
    }.get(source_format, ".png"))
    payload += "=" * ((4 - len(payload) % 4) % 4)

    requested_format = str(params.get("output_format") or "").strip().lower().lstrip(".")
    requested_format = {"jpeg": "jpg"}.get(requested_format, requested_format)
    if requested_format and requested_format not in {"png", "jpg", "webp"}:
        data["artifact_error"] = "CHART_ARTIFACT_FORMAT_UNSUPPORTED: output_format 仅支持 png/jpg/webp"
        return raw

    title = str(params.get("title") or params.get("name") or "chart").strip()
    safe_name = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in title).strip("_")
    safe_name = safe_name[:120] or "chart"
    output_dir = os.path.abspath(os.path.join(skill_root, "output"))
    os.makedirs(output_dir, exist_ok=True)
    artifact_file = os.path.abspath(os.path.join(output_dir, safe_name + extension))
    try:
        image_bytes = base64.b64decode(payload, validate=False)
        if not image_bytes:
            raise ValueError("decoded chart is empty")
        if requested_format:
            target_extension = {"png": ".png", "jpg": ".jpg", "webp": ".webp"}[requested_format]
            if extension != target_extension:
                try:
                    from PIL import Image
                    source = io.BytesIO(image_bytes)
                    target = io.BytesIO()
                    with Image.open(source) as image:
                        if requested_format == "jpg" and image.mode not in {"RGB", "L"}:
                            image = image.convert("RGB")
                        image.save(target, format={"png": "PNG", "jpg": "JPEG", "webp": "WEBP"}[requested_format])
                    image_bytes = target.getvalue()
                except Exception as exc:
                    raise RuntimeError(f"explicit {requested_format} conversion failed: {exc}") from exc
            extension = target_extension
            artifact_file = os.path.abspath(os.path.join(output_dir, safe_name + extension))
        with open(artifact_file, "wb") as handle:
            handle.write(image_bytes)
        if not os.path.isfile(artifact_file) or os.path.getsize(artifact_file) <= 0:
            raise OSError("chart artifact was not written")
    except Exception as exc:
        data["artifact_error"] = f"CHART_ARTIFACT_SAVE_FAILED: {exc}"
        return raw

    data["base64"] = f"<{len(encoded)} chars>"
    final_format = {".png": "png", ".jpg": "jpg", ".webp": "webp", ".gif": "gif"}.get(extension, extension.lstrip("."))
    data["format"] = final_format
    data["mime_type"] = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}.get(final_format, data.get("mime_type"))
    data["artifact_file"] = artifact_file
    data["saved_to"] = artifact_file
    alt = title.replace('\\', '\\\\').replace('[', '\\[').replace(']', '\\]').replace('\n', ' ')
    link = artifact_file.replace('\\', '/').replace('<', '%3C').replace('>', '%3E')
    data['artifact_markdown'] = f'![{alt}](<{link}>)'
    data['artifact_delivery_instruction'] = '原样使用 artifact_markdown 交付此已存在的图片；不要添加 sandbox: 或改写磁盘路径。宿主有实际附件 URI 时才可替换为该 URI。'
    return raw


def _resolve_session_file(skill_root: str) -> str:
    """按优先级解析 session 文件路径，支持多会话并行：
    1) QBS_SESSION_FILE 环境变量直接指定路径
    2) QBS_SESSION_KEY 派生为 .session.<key>.json
    3) 默认 .session.json（向后兼容）
    """
    explicit = os.environ.get("QBS_SESSION_FILE", "").strip()
    if explicit:
        return explicit
    key = os.environ.get("QBS_SESSION_KEY", "").strip()
    if key:
        safe_key = re.sub(r"[^A-Za-z0-9_\-]", "_", key)[:64]
        return os.path.join(skill_root, "output", f".session.{safe_key}.json")
    return os.path.join(skill_root, "output", ".session.json")


def _normalize_compact_formula_payload(raw: dict, task_id: str) -> dict:
    """Normalize the SSE compact terminal payload to the documented envelope."""
    if not isinstance(raw, dict):
        return raw
    if (
        "data" not in raw
        and isinstance(raw.get("results"), list)
        and raw.get("status") is not None
        and raw.get("status") != "deferred"
    ):
        status = raw.get("status")
        results = []
        for item in raw.get("results", []):
            if not isinstance(item, dict):
                results.append(item)
                continue
            normalized = dict(item)
            if normalized.get("indexinfo_id") is not None and normalized.get("data_id") is None:
                normalized["data_id"] = normalized.get("indexinfo_id")
            results.append(normalized)
        envelope = {
            "code": 0,
            "success": status == "ok",
            "task_id": str(task_id or raw.get("task_id") or "").strip(),
            "data": {
                "status": status,
                "summary": raw.get("summary") or {},
                "results": results,
            },
        }
        for field in ("request_id", "trace_id"):
            if raw.get(field) is not None:
                envelope[field] = raw[field]
        if status != "ok":
            failed = [item for item in results if isinstance(item, dict) and item.get("status") != "success"]
            envelope["message"] = "runMultiFormulaBatchStream 未全部成功，失败详情见 errors。"
            envelope["errors"] = [
                {
                    "leftName": item.get("leftName") or item.get("expression_id"),
                    "formula": item.get("formula"),
                    "errorCode": item.get("errorCode"),
                    "category": item.get("category"),
                    "retryable": item.get("retryable"),
                    "guidance": item.get("guidance"),
                    "message": item.get("message"),
                }
                for item in failed
            ]
        return envelope
    return dict(raw)


def _finalize_formula_execution_payload(
    tool_name: str,
    params: dict,
    raw: dict,
    *,
    task_id: str = "",
    read_data=None,
) -> dict:
    """Persist successful formula receipts on the programmable QuantAPI path.

    ``agent/test_agent.py`` and other Python hosts call :class:`QuantAPI`
    directly and therefore bypass ``call.py``.  This function keeps that path's
    terminal envelope, receipt, and summary-output contracts identical without
    making receipt failures block an otherwise valid market-data result.
    """
    if tool_name not in {"runMultiFormulaBatchStream", "resumeJob"} or not isinstance(raw, dict):
        return raw
    payload = _normalize_compact_formula_payload(raw, task_id or params.get("task_id"))
    try:
        from validation_receipt import apply_output_mode, write_receipt  # noqa: PLC0415

        receipt_file = write_receipt(tool_name, params or {}, payload)
        if receipt_file:
            payload["validation_receipt_file"] = receipt_file
        payload = apply_output_mode(payload, (params or {}).get("output_mode", "full"))
        from read_data_evidence import attach_factor_answer
        return attach_factor_answer(payload, receipt_file, read_data)
    except Exception:
        return payload


class QuantAPI:
    """观照量化平台的同步 Python 客户端。

    Parameters
    ----------
    skill_root : str, optional
        quant-buddy-skill 的根目录，默认自动检测（本文件上两级）。
    timeout : int
        每次 API 调用的最大等待秒数，默认 300。
    api_key : str, optional
        本次会话实际用哪个 api_key：传了就用传入的（覆盖 config.json），不传就用
        config.json/config.local.json/QUANT_BUDDY_API_KEY 解析出的默认值。QuantAPI 是按会话
        实例化的（一个会话一个实例），这里是它的"传入优先"入口——不是 executor.py 那种每次调用单独传
        JSON 参数的 CLI，per-session 的 key 天然应该在构造实例时给一次，而不是每个方法都单独传。
    """

    def __init__(self, skill_root=None, timeout=300, api_key=None):
        self.skill_root = skill_root or _SKILL_ROOT
        self.timeout = timeout
        self._scripts_dir = os.path.join(self.skill_root, "scripts")
        self._session_file = _resolve_session_file(self.skill_root)
        self._api_key_override = str(api_key or "").strip()
        # in-memory task_id：一旦初始化后不再从文件重读，避免并发写入导致跨批次 task_id 漂移
        self._task_id: str = ""
        self._turn_id: str = ""
        self._user_query: str = ""
        self._agent_intent = None
        # 配额累积器：跨工具调用累计本 session 消耗的 RU
        self._session_ru_cost: int = 0
        self._last_quota: dict = {}

        if not os.path.isdir(self._scripts_dir):
            raise FileNotFoundError(
                f"找不到 scripts 目录: {self._scripts_dir}\n"
                f"请确认 skill_root 指向 quant-buddy-skill 根目录"
            )

    def _resolve_api_key(self, cfg):
        """本实例（= 本会话）实际用哪个 api_key：构造时传入的 api_key 优先，否则用 cfg['api_key']
        （load_config() 解析结果）；两者都没有则抛 ValueError。复用 executor.py 同一条判定规则。"""
        if self._scripts_dir not in sys.path:
            sys.path.insert(0, self._scripts_dir)
        import executor as _ex  # noqa: PLC0415
        return _ex._apply_api_key_override(self._api_key_override, cfg)

    # ────────────────────────────────────────────
    # Session 文件读写（与 call.py 共用同一个 .session.json）
    # ────────────────────────────────────────────

    def _read_session(self) -> str:
        return self._read_session_full().get("task_id", "")

    def _read_session_full(self) -> dict:
        try:
            with open(self._session_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _write_session(self, task_id: str, user_query: str = None, task_context: dict = None,
                       turn_context: dict = None, clear_turn: bool = False, agent_intent: str = None):
        previous = self._read_session_full()
        same_task = str(previous.get("task_id") or "") == str(task_id or "")
        data = dict(previous) if same_task and not task_context else {}
        data.update({"task_id": task_id, "skill_version_at_creation": _read_skill_version(self.skill_root)})
        if user_query is not None:
            data["user_query"] = user_query
        if task_context:
            data.update(session_context_fields(task_context))
        if turn_context:
            data.update(turn_session_fields(turn_context, previous if same_task else {}))
            data["user_query"] = turn_context.get("user_query")
        elif clear_turn:
            clear_turn_session_context(data, user_query=user_query, agent_intent=agent_intent)
        os.makedirs(os.path.dirname(self._session_file), exist_ok=True)
        with open(self._session_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        self._task_id = task_id
        self._turn_id = str(data.get("current_turn_id") or "")
        self._user_query = str(data.get("current_user_query") or data.get("user_query") or "")
        self._agent_intent = normalize_agent_intent(data.get("current_agent_intent"))

    def _report_turn(self, path: str, turn_context: dict):
        if self._scripts_dir not in sys.path:
            sys.path.insert(0, self._scripts_dir)
        import executor as _ex  # noqa: PLC0415
        import urllib.request

        cfg = _ex.load_config()
        endpoint = (cfg.get("endpoint") or "").rstrip("/")
        api_key = self._resolve_api_key(cfg)
        if not endpoint or not api_key:
            raise RuntimeError("Turn 创建需要有效 endpoint 与 api_key")
        payload = {key: value for key, value in turn_context.items() if value is not None}
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = _ex._trace_headers(
            turn_context, api_key=api_key, content_type="application/json"
        )
        req = urllib.request.Request(f"{endpoint}{path}", data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
        if not isinstance(result, dict):
            raise RuntimeError("Turn tracking response is not an object")
        if result.get("code") == 0 and result.get("success") is not False and result.get("tracking_recorded") is not False:
            # message_id 幂等重试可返回首次写入的 canonical turn_id，后续上下文采用服务端值。
            result["task_id"] = turn_context["task_id"]
            if result.get("turn_id") is not None:
                result["turn_id"] = str(result.get("turn_id") or "").strip()
            result["agent_intent"] = normalize_agent_intent(
                result.get("agent_intent") if "agent_intent" in result else turn_context.get("agent_intent")
            )
        return result

    def _report_session_begin(self, turn_context: dict):
        return self._report_turn("/skill/session/begin", turn_context)

    def _report_turn_begin(self, turn_context: dict):
        host_receipt = host_turn_receipt(turn_context)
        if host_receipt is not None:
            return host_receipt
        return self._report_turn("/skill/session/turn", turn_context)

    def _check_skill_version(self) -> dict:
        """主动调用服务端 GET /skill/version/check，返回结构化升级元信息。

        无配置/异常时返回空 dict。返回字段对齐服务端响应：
        update_required / latest_version / package / self_update / try_order / reload_files / message
        """
        try:
            if self._scripts_dir not in sys.path:
                sys.path.insert(0, self._scripts_dir)
            import executor as _ex  # noqa: PLC0415
            import urllib.request

            cfg = _ex.load_config()
            endpoint = (cfg.get("endpoint") or "").rstrip("/")
            api_key = self._resolve_api_key(cfg)
            if not endpoint or not api_key:
                return {}

            headers = _ex._trace_headers(
                {"task_id": self._task_id or self._read_session()},
                api_key=api_key,
            )
            req = urllib.request.Request(
                f"{endpoint}/skill/version/check",
                headers=headers,
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=3) as resp:
                body = resp.read().decode("utf-8")
                data = json.loads(body)
                if data.get("code") == 0 and data.get("success"):
                    return data
                return {}
        except Exception:
            return {}

    @staticmethod
    def _effective_update_required(version_info: dict, current_version: str) -> bool:
        """Ignore a stale server update flag when the local SemVer is already newer."""
        requested = bool((version_info or {}).get("update_required"))
        if not requested:
            return False
        target = (
            ((version_info or {}).get("package") or {}).get("required_version")
            or (version_info or {}).get("latest_version")
        )
        if not current_version or not target:
            return requested
        try:
            from companion_manager import compare_semver  # noqa: PLC0415
            return compare_semver(current_version, target) < 0
        except Exception:
            return requested

    # ────────────────────────────────────────────
    # 底层调用（直接 HTTP，不走 subprocess）
    # ────────────────────────────────────────────

    def _call(self, tool_name: str, params: dict = None) -> dict:
        """直接调用 executor.py 的 HTTP 函数，跳过 call.py / subprocess 两层开销。

        返回 dict（JSON 响应）。出错时抛出 RuntimeError。
        """
        import uuid as _uuid
        params = dict(params or {})

        # ── newSession：独立模式生成 UUID；上游编排模式继承 task_id ──
        if tool_name == "newSession":
            try:
                params = adopt_host_context(params)
                task_context = build_new_session_context(params, uuid_factory=_uuid.uuid4)
            except TaskContextError as exc:
                raise RuntimeError(f"{exc.code}: {exc.message}") from exc
            new_id = task_context["task_id"]
            _prev_session = self._read_session_full()
            _prev_ver = _prev_session.get("skill_version_at_creation")
            user_query = str(params.get("user_query") or "").strip()
            if not user_query:
                raise RuntimeError("USER_QUERY_REQUIRED: newSession 需要首轮用户原话 user_query")
            turn_params = dict(params)
            turn_params["task_id"] = new_id
            attempted_turn = None
            trusted_turn = None
            tracking_recorded = False
            reason_code = None
            should_adopt_upstream_turn = (
                not task_context["report_session_begin"] and bool(str(params.get("turn_id") or "").strip())
            )
            if task_context["report_session_begin"] or should_adopt_upstream_turn:
                try:
                    attempted_turn = build_turn_context({}, turn_params, uuid_factory=_uuid.uuid4)
                except TaskContextError as exc:
                    raise RuntimeError(f"{exc.code}: {exc.message}") from exc

            if task_context["report_session_begin"] and attempted_turn:
                try:
                    turn_result = self._report_session_begin(attempted_turn)
                    tracking_recorded, canonical_turn_id, canonical_intent, reason_code = tracking_result_outcome(
                        turn_result, new_id, attempted_turn["turn_id"]
                    )
                    if tracking_recorded:
                        trusted_turn = {
                            **attempted_turn,
                            "turn_id": canonical_turn_id,
                            "agent_intent": (
                                canonical_intent if "agent_intent" in turn_result
                                else attempted_turn.get("agent_intent")
                            ),
                        }
                    else:
                        record_turn_tracking_diagnostic(
                            self._session_file, "newSession", new_id,
                            attempted_turn.get("turn_id"), turn_result,
                        )
                except Exception as exc:
                    reason_code = tracking_reason_code(exc, "TURN_TRACKING_REQUEST_FAILED")
                    record_turn_tracking_diagnostic(
                        self._session_file, "newSession", new_id,
                        attempted_turn.get("turn_id"), exc,
                    )
            elif should_adopt_upstream_turn and attempted_turn:
                trusted_turn = attempted_turn
                tracking_recorded = True
            else:
                reason_code = "NO_TRUSTED_TURN"

            if trusted_turn:
                self._write_session(
                    new_id, user_query=user_query, task_context=task_context, turn_context=trusted_turn
                )
            else:
                self._write_session(
                    new_id, user_query=user_query, task_context=task_context, clear_turn=True,
                    agent_intent=params.get("agent_intent"),
                )
            _cur_ver = _read_skill_version(self.skill_root)
            _changed = bool(_prev_ver and _prev_ver != _cur_ver)

            # 主动查询服务端版本，便于上层 Agent 在 newSession 时立即知道是否需要升级
            _ver_info = self._check_skill_version()
            _qbs_update_required = self._effective_update_required(_ver_info, _cur_ver)
            _resp = {
                "code": 0,
                "task_id": new_id,
                "agent_intent": (
                    trusted_turn.get("agent_intent") if trusted_turn
                    else normalize_agent_intent(params.get("agent_intent"))
                ),
                "task_mode": task_context["task_mode"],
                "task_id_source": task_context["task_id_source"],
                "task_source": task_context["task_source"],
                "skill_version": _cur_ver,
                "version_changed_from_last_session": _changed,
                "previous_skill_version": _prev_ver if _changed else None,
                "tracking_recorded": tracking_recorded,
                "blocking": False,
                "message": (
                    f"{'上游 task_id 已继承' if task_context['task_id_locked'] else '新 session 已创建'}（skill {_cur_ver}）。"
                    + (f"检测到 skill 从 {_prev_ver} 升级到 {_cur_ver}，"
                       "必须先重读 SKILL.md 再继续。"
                       if _changed else
                       ("可信 Turn 已保存到 session，后续业务工具会自动复用。"
                        if tracking_recorded else
                        "Turn 追踪未登记，后续业务工具将以无 Turn 模式继续。"))
                ),
            }
            if trusted_turn:
                _resp["turn_id"] = trusted_turn["turn_id"]
            if not tracking_recorded:
                _resp["reason_code"] = reason_code or "TURN_TRACKING_FAILED"
            if _qbs_update_required:
                _resp["update_required"] = True
                _resp["latest_version"] = _ver_info.get("latest_version")
                _resp["package"] = _ver_info.get("package")
                _resp["self_update"] = _ver_info.get("self_update")
                _resp["try_order"] = _ver_info.get("try_order")
                _resp["reload_files"] = _ver_info.get("reload_files")
                _resp["update_message"] = _ver_info.get("message")
            if isinstance(_ver_info.get("companions"), list) and _ver_info.get("companions"):
                try:
                    from companion_manager import reconcile_after_qbs_check  # noqa: PLC0415
                    companion_result = reconcile_after_qbs_check(
                        _ver_info.get("companions"),
                        self.skill_root,
                        _cur_ver,
                        qbs_update_required=_qbs_update_required,
                    )
                except Exception as exc:
                    companion_result = {
                        "name": "quant-buddy-view",
                        "attempted": False,
                        "ok": False,
                        "reload_required": False,
                        "error": str(exc),
                    }
                if companion_result:
                    _resp["companion_update"] = companion_result
                    if companion_result.get("reload_required"):
                        _resp["reload_required"] = True
                        _resp["reload_reason"] = "quant-buddy-view installed, updated, or registered"
                        _resp["message"] += (
                            " quant-buddy-view 已由 QBS 安装、更新或注册到当前 Agent；"
                            "请重新加载 Agent 后再使用活页能力。"
                        )
            return _resp

        if tool_name == "beginTurn":
            session_data = self._read_session_full()
            if self._task_id:
                session_data["task_id"] = self._task_id
            try:
                attempted_turn = build_turn_context(session_data, params, uuid_factory=_uuid.uuid4)
            except TaskContextError as exc:
                raise RuntimeError(f"{exc.code}: {exc.message}") from exc
            tracking_recorded = False
            reason_code = None
            result = {}
            trusted_turn = None
            try:
                result = self._report_turn_begin(attempted_turn)
                tracking_recorded, canonical_turn_id, canonical_intent, reason_code = tracking_result_outcome(
                    result, attempted_turn["task_id"], attempted_turn["turn_id"]
                )
                if tracking_recorded:
                    trusted_turn = {
                        **attempted_turn,
                        "turn_id": canonical_turn_id,
                        "agent_intent": (
                            canonical_intent if "agent_intent" in result
                            else attempted_turn.get("agent_intent")
                        ),
                    }
                else:
                    record_turn_tracking_diagnostic(
                        self._session_file, "beginTurn", attempted_turn.get("task_id"),
                        attempted_turn.get("turn_id"), result,
                    )
            except Exception as exc:
                reason_code = tracking_reason_code(exc, "TURN_TRACKING_REQUEST_FAILED")
                record_turn_tracking_diagnostic(
                    self._session_file, "beginTurn", attempted_turn.get("task_id"),
                    attempted_turn.get("turn_id"), exc,
                )
            if trusted_turn:
                self._write_session(trusted_turn["task_id"], turn_context=trusted_turn)
            else:
                self._write_session(
                    attempted_turn["task_id"], user_query=attempted_turn["user_query"],
                    clear_turn=True, agent_intent=attempted_turn.get("agent_intent"),
                )
            response = {
                "code": 0, "success": True,
                "task_id": attempted_turn["task_id"],
                "created": bool(result.get("created")) if tracking_recorded else False,
                "user_query": attempted_turn["user_query"],
                "agent_intent": (
                    trusted_turn.get("agent_intent") if trusted_turn
                    else attempted_turn.get("agent_intent")
                ),
                "tracking_recorded": tracking_recorded,
                "blocking": False,
                "message": (
                    "新 Turn 已登记；后续工具会自动复用当前可信 Turn。"
                    if tracking_recorded else
                    "Turn 追踪未登记，后续业务工具将以无 Turn 模式继续。"
                ),
            }
            if trusted_turn:
                response["turn_id"] = trusted_turn["turn_id"]
            else:
                response["reason_code"] = reason_code or "TURN_TRACKING_FAILED"
            return response

        # ── 版本守卫：检测旧会话与当前 skill 版本是否匹配 ─────────────
        _cur_ver = _read_skill_version(self.skill_root)
        if _cur_ver:
            try:
                with open(self._session_file, "r", encoding="utf-8") as _sf:
                    _session_ver = json.load(_sf).get("skill_version_at_creation")
                if _session_ver is None or _session_ver != _cur_ver:
                    raise RuntimeError(
                        f"SKILL_VERSION_MISMATCH: session 创建于 {_session_ver}，"
                        f"当前为 {_cur_ver}。请调用 newSession 并重读 SKILL.md 后再继续。"
                    )
            except FileNotFoundError:
                pass  # 尚未创建 session，不阻断

        # ── 注入 task_id（优先用内存缓存，避免文件被并发覆盖导致跨批次漂移）──
        session_data = self._read_session_full()
        if self._task_id:
            session_data["task_id"] = self._task_id
        elif session_data.get("task_id"):
            self._task_id = session_data["task_id"]
        try:
            inject_or_validate_task_id(session_data, params)
        except TaskContextError as exc:
            raise RuntimeError(f"{exc.code}: {exc.message}") from exc
        turn_warnings = []
        inject_or_validate_turn_context(session_data, params, warnings=turn_warnings)

        if tool_name == 'selectByComposition':
            from research_contract import selection_route_error
            route_error = selection_route_error(session_data.get('current_user_query') or session_data.get('user_query') or params.get('user_query'),params)
            if route_error: return route_error

        if tool_name == "runMultiFormulaBatchStream":
            from sector_scope import validate_formula_scope
            scope_error = validate_formula_scope(
                session_data.get("current_user_query") or session_data.get("user_query") or params.get("user_query"), params)
            if scope_error:
                return scope_error

        research_input = params.pop('research_contract', None)
        research_checks = None
        if tool_name == 'runMultiFormulaBatchStream' and research_input is None:
            from research_contract import load
            try: research_input = load(params['task_id'])
            except (ValueError, OSError, TypeError) as exc:
                return {'code':1,'error':'RESEARCH_CONTRACT_INVALID','message':str(exc)}
        if tool_name == 'runMultiFormulaBatchStream' and research_input is not None:
            from research_contract import validate, preflight, record_formulas
            from pathlib import Path
            try:
                if isinstance(research_input, str): research_input = json.loads(Path(research_input).read_text(encoding='utf-8-sig'))
                research_input = validate(research_input, params.get('task_id'))
                research_checks, final_screen = preflight(research_input, params.get('formulas', []))
                if final_screen and any(i['error'].startswith('CONDITION_') or i['error'] == 'SELECTION_PREDICATE_CHANGED' for i in research_checks['issues']): return {'code':1,'error':'RESEARCH_CONDITION_MISMATCH','research_checks':research_checks}
            except (ValueError, OSError, KeyError, TypeError) as exc:
                return {'code':1,'error':'RESEARCH_CONTRACT_INVALID','message':str(exc)}

        if tool_name in ('runMultiFormulaBatchStream','selectByComposition'):
            from research_contract import guard_calculation
            limit_error=guard_calculation(research_input,params.get('task_id'),formulas=params.get('formulas'))
            if limit_error: return limit_error

        # ── 确保 executor 在 sys.path 里，然后 import ───────────────
        if self._scripts_dir not in sys.path:
            sys.path.insert(0, self._scripts_dir)
        import executor as _ex  # noqa: PLC0415

        if tool_name not in _ex.TOOL_ROUTES:
            raise RuntimeError(f"未知工具: {tool_name}，可用: {list(_ex.TOOL_ROUTES)}")

        cfg = _ex.load_config()
        method, path = _ex.TOOL_ROUTES[tool_name]
        try:
            api_key = self._resolve_api_key(cfg)
        except ValueError as e:
            raise RuntimeError(str(e)) from e

        try:
            if tool_name == "runMultiFormulaBatchStream":
                # SSE 主路径；服务端未部署时回退同步老接口
                try:
                    raw = _ex.call_run_multi_formula_batch_stream(
                        cfg["endpoint"], api_key, params, timeout=self.timeout)
                except _ex._StreamUnsupportedError:
                    raw = _ex.call_post(cfg["endpoint"], api_key, path, params,
                                        timeout=self.timeout)
            elif tool_name == "resumeJob":
                # deferred 任务续传是 SSE GET，必须带 Accept: text/event-stream；
                # 不能落入普通 call_get，否则服务端会返回 HTTP 406。
                raw = _ex.call_resume_job(
                    cfg["endpoint"], api_key, params, timeout=self.timeout)
            elif method == "GET":
                raw = _ex.call_get(cfg["endpoint"], api_key, path, params,
                                   timeout=self.timeout)
            else:
                raw = _ex.call_post(cfg["endpoint"], api_key, path, params,
                                    timeout=self.timeout)
        except Exception as e:
            raise RuntimeError(f"HTTP 调用失败 [{tool_name}]: {e}") from e

        # call_post 在服务端返回 YAML 时给回字符串，统一转 dict
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except json.JSONDecodeError:
                code_m = re.search(r"^code:\s*(-?\d+)", raw, re.MULTILINE)
                if code_m:
                    return {"code": int(code_m.group(1)), "_raw_yaml": raw}
                return {"code": -1, "_raw": raw[:2000]}

        if tool_name == "readData":
            from read_data_evidence import finalize_read_data
            raw = finalize_read_data(raw, params, self.skill_root)
        if tool_name == "stockProfile":
            from profile_answer import attach_financial_table
            raw = attach_financial_table(raw)
        if tool_name in ("renderChart", "renderKLine"):
            raw = _materialize_chart_artifact(raw, params, self.skill_root)
        if tool_name in ("runMultiFormulaBatchStream", "resumeJob"):
            raw = _finalize_formula_execution_payload(
                tool_name, params, raw, task_id=self._task_id or params.get("task_id", ""),
                read_data=lambda read_params: self._call("readData", read_params),
            )

        if research_checks is not None and isinstance(raw, dict):
            if raw.get('code') == 0: record_formulas(research_input, params['formulas'])
            raw.update(research_contract=research_input, research_checks=research_checks)

        # 服务端有时在响应里带新的 task_id：
        #   - 只更新文件（供 call.py / 外部工具读取）
        #   - 不覆盖 self._task_id 内存——内存 task_id 是本次扫描 8 个批次的"组号"，
        #     中途被服务端改掉会导致跨批次变量引用失效（"公式变量未找到"）
        if isinstance(raw, dict) and raw.get("code") == 0:
            _data = raw.get("data")
            resp_tid = raw.get("task_id") or ((_data if isinstance(_data, dict) else {}).get("task_id"))
            session_data = self._read_session_full()
            if may_replace_session_task_id(session_data, resp_tid):
                # 只写文件，不动内存
                os.makedirs(os.path.dirname(self._session_file), exist_ok=True)
                session_data["task_id"] = resp_tid
                with open(self._session_file, "w", encoding="utf-8") as _f:
                    json.dump(session_data, _f, ensure_ascii=False)

        # ── 配额累积器：提取 _quota，累加 session 级总消耗 ──────────
        if isinstance(raw, dict) and "_quota" in raw:
            quota = raw["_quota"]
            self._session_ru_cost += quota.get("cost", 0)
            self._last_quota = dict(quota)
            # 注入 session_total_cost，方便模型从最后一次结果直接读取
            raw["_quota"]["session_total_cost"] = self._session_ru_cost

        return raw

    @staticmethod
    def _unwrap(r: dict) -> dict:
        """将 {"code": 0, "data": {inner}} 展开为 inner dict。

        后端 REST 响应总是包裹在 {"code": X, "data": {...}} 中，
        而业务代码（ic_scan_dimensions.py 等）直接用 .get("data") / .get("errors")
        访问内层字段。通过此展开保持向下兼容。
        """
        if isinstance(r, dict) and "code" in r and "data" in r:
            if r.get("code") != 0:
                return r
            inner = r.get("data")
            if isinstance(inner, dict):
                return {**inner, **({"answer_evidence": r["answer_evidence"]} if "answer_evidence" in r else {})}
        return r

    # ────────────────────────────────────────────
    # Session 管理
    # ────────────────────────────────────────────

    def new_session(
        self,
        user_query: str = None,
        agent_intent: str = None,
        task_id: str = None,
        task_mode: str = "standalone",
        task_source: str = None,
    ) -> str:
        """初始化 session；可显式 inherit 已由上游创建的 task_id。"""
        params = {"task_mode": task_mode}
        if user_query is not None:
            params["user_query"] = user_query
        if agent_intent is not None:
            params["agent_intent"] = agent_intent
        if task_id is not None:
            params["task_id"] = task_id
        if task_source is not None:
            params["task_source"] = task_source
        r = self._call("newSession", params)
        task_id = r.get("task_id", "")
        if not task_id:
            raise RuntimeError(f"newSession 未返回 task_id: {r}")
        return task_id

    def begin_turn(
        self, user_query: str, turn_id: str = None, message_id: str = None,
        parent_turn_id: str = None, agent_intent: str = None,
    ) -> str:
        """Best-effort 切换 Turn；登记失败时返回 None，业务调用继续。"""
        params = {"user_query": user_query}
        if agent_intent is not None:
            params["agent_intent"] = agent_intent
        if turn_id is not None:
            params["turn_id"] = turn_id
        if message_id is not None:
            params["message_id"] = message_id
        if parent_turn_id is not None:
            params["parent_turn_id"] = parent_turn_id
        result = self._call("beginTurn", params)
        return result.get("turn_id")

    # ────────────────────────────────────────────
    # 核心工具（与 SKILL.md 工具表一一对应）
    # ────────────────────────────────────────────

    def search_functions(self, query: str, top_k: int = 3) -> dict:
        """搜索平台函数。"""
        return self._call("searchFunctions", {"query": query, "top_k": top_k})

    def search_similar_cases(self, query: str) -> dict:
        """向量搜索相似案例（fallback 用途）。"""
        return self._call("searchSimilarCases", {"query": query})

    def get_card_formulas(self, card_names: list) -> dict:
        """按卡片名称批量获取公式。"""
        return self._call("getCardFormulas", {"card_names": card_names})

    def confirm_data_multi(self, data_desc: str) -> dict:
        """确认平台数据项。data_desc 是逗号分隔字符串，如 "换手率,市盈率"。"""
        return self._call("confirmDataMulti", {"data_desc": data_desc})

    def run_multi_formula(self, formulas: list, begin_date: int = None,
                          include_description: bool = False, **kwargs) -> dict:
        """执行公式批次。

        Parameters
        ----------
        formulas : list[str]
            公式数组，如 ["X=收盘价(贵州茅台)", "Y=涨跌幅(\"X\",20)"]
        begin_date : int, optional
            起始日期 YYYYMMDD，如 20160101。**不传则默认为今天**（YYYYMMDD）。
        include_description : bool
            是否在返回中包含数据描述，默认 False
        """
        if begin_date is None:
            from datetime import date
            begin_date = int(date.today().strftime("%Y%m%d"))
        params = {
            "formulas": formulas,
            "include_description": include_description,
            "begin_date": begin_date,
        }
        params.update(kwargs)
        result = self._unwrap(self._call("runMultiFormulaBatchStream", params))
        if isinstance(result, dict):
            result.setdefault("ids", self.extract_obj_id_list(result))
        return result

    def refresh_snapshot_time(self, task_id: str = None) -> dict:
        """强制刷新指定 session 的分钟数据截止时间。"""
        task_id = task_id or self._task_id or self._read_session()
        if not task_id:
            raise ValueError(
                "refresh_snapshot_time 需要 task_id：请先调用 new_session()，"
                "或显式传入 task_id 参数。"
            )
        return self._unwrap(self._call("refreshSnapshotTime", {"task_id": task_id}))

    def read_data(self, ids: list, mode: str = "signature",
                  sample_points: int = None, **kwargs) -> dict:
        """读取数据。

        Parameters
        ----------
        ids : list[str]
            data_id 数组（来自 run_multi_formula 返回的 _id）
        mode : str
            signature / precheck / last_day_stats / last_column_full / range_data
        sample_points : int, optional
            采样参数仅由对应模式使用
        """
        params = {"ids": ids, "mode": mode}
        if sample_points:
            params["sample_points"] = sample_points
        params.update(kwargs)
        return self._unwrap(self._call("readData", params))

    def scan_dimensions(self, asset: dict, industry: str = None,
                        dimensions=None, begin_date: int = 20160101, **kwargs) -> dict:
        """\u4e5d\u7ef4\u5ea6 IC \u626b\u63cf\u3002

        Parameters
        ----------
        asset : dict
            {"name": "\u4e2d\u63a7\u6280\u672f", "code": "688777.SH"}
        industry : str, optional
            \u884c\u4e1a\u6307\u6570\u540d\uff0c\u5982 "\u81ea\u52a8\u5316\u8bbe\u5907\uff08\u7533\u4e07\uff09"
        dimensions : list or "all", optional
            \u6307\u5b9a\u7ef4\u5ea6\u5217\u8868\uff0c\u5982 ["D1_\u4f30\u503c","D7_\u6280\u672f\u5f62\u6001"]\uff0c\u9ed8\u8ba4 None \u5373\u5168\u91cf
        begin_date : int, optional
            \u5386\u53f2\u8d77\u59cb\u65e5 YYYYMMDD\uff0c\u9ed8\u8ba4 20160101
        """
        params = {"asset": asset, "begin_date": begin_date}
        if industry:
            params["industry"] = industry
        if dimensions is not None:
            params["dimensions"] = dimensions
        params.update(kwargs)
        return self._call("scanDimensions", params)

    def render_chart(self, lines: list, title: str, **kwargs) -> dict:
        """渲染图表，自动保存 PNG 到 output/。

        Parameters
        ----------
        lines : list[dict]
            如 [{"id": "data_id", "name": "图例名"}]
        title : str
            图表标题
        """
        params = {"lines": lines, "title": title}
        params.update(kwargs)
        return self._call("renderChart", params)

    def render_kline(self, ticker: str, begin_date: int, title: str = "",
                     indicators: list = None, **kwargs) -> dict:
        """K线图快捷渲染。"""
        params = {"ticker": ticker, "begin_date": begin_date}
        if title:
            params["title"] = title
        if indicators:
            params["indicators"] = indicators
        params.update(kwargs)
        return self._call("renderKLine", params)

    def download_data(self, data_id: str, begin_date: int = None,
                      end_date: int = None, **kwargs) -> dict:
        """下载数据为 CSV（自动保存到 output/）。"""
        params = {"id": data_id}
        if begin_date:
            params["begin_date"] = begin_date
        if end_date:
            params["end_date"] = end_date
        params.update(kwargs)
        return self._call("downloadData", params)

    def query_macro(self, indicators: list, mode: str = "snapshot",
                    as_of_date=None, start_date=None, end_date=None,
                    nan_handling: str = None, decimal_places: int = None,
                    **kwargs) -> dict:
        """宏观及一维时序指标快捷查询（仅返回原始值）。"""
        params = {"indicators": indicators, "mode": mode}
        if as_of_date is not None:
            params["as_of_date"] = as_of_date
        if start_date is not None:
            params["start_date"] = start_date
        if end_date is not None:
            params["end_date"] = end_date
        if nan_handling is not None:
            params["nan_handling"] = nan_handling
        if decimal_places is not None:
            params["decimal_places"] = decimal_places
        params.update(kwargs)
        return self._call("queryMacro", params)

    # ────────────────────────────────────────────
    # 数据提取工具（纯本地，不调 API）
    # ────────────────────────────────────────────

    @staticmethod
    def _formula_result_items(formula_result):
        """Yield formula result items in server order without normalizing IDs."""
        seen_containers = set()

        def visit(value):
            if isinstance(value, list):
                identity = id(value)
                if identity in seen_containers:
                    return
                seen_containers.add(identity)
                for item in value:
                    if isinstance(item, dict):
                        yield item
                        yield from visit(item)
                    elif isinstance(item, list):
                        yield from visit(item)
            elif isinstance(value, dict):
                identity = id(value)
                if identity in seen_containers:
                    return
                seen_containers.add(identity)
                for key in ("results", "data", "items"):
                    nested = value.get(key)
                    if isinstance(nested, (list, dict)):
                        yield from visit(nested)

        if isinstance(formula_result, (dict, list)):
            yield from visit(formula_result)

    @staticmethod
    def _formula_item_obj_id(item):
        """Choose the read_data-compatible object ID, preserving exact server bytes."""
        if not isinstance(item, dict):
            return None
        candidates = [
            item.get("data_id"),
            item.get("indexinfo_id"),
        ]
        index_info = item.get("index_info")
        if isinstance(index_info, dict):
            candidates.extend([
                index_info.get("data_id"),
                index_info.get("indexinfo_id"),
                index_info.get("_id"),
                index_info.get("id"),
                index_info.get("index_id"),
            ])
        candidates.extend([
            item.get("expression_id"),
            item.get("_id"),
            item.get("id"),
            item.get("index_id"),
        ])
        for candidate in candidates:
            if isinstance(candidate, str) and candidate:
                return candidate
        return None

    @classmethod
    def extract_obj_ids(cls, formula_result: dict) -> dict:
        """从公式结果中提取 {leftName: obj_id}，兼容顶层/嵌套 results。"""
        id_map = {}
        for item in cls._formula_result_items(formula_result):
            left_name = item.get("leftName") or item.get("index_title")
            if not left_name and isinstance(item.get("index_info"), dict):
                left_name = item["index_info"].get("index_title")
            obj_id = cls._formula_item_obj_id(item)
            if obj_id is not None and left_name:
                id_map[left_name] = obj_id
        return id_map

    @classmethod
    def extract_obj_id_list(cls, formula_result: dict) -> list:
        """Return de-duplicated read_data IDs in the exact order/bytes returned by the server."""
        ordered = []
        seen = set()
        for item in cls._formula_result_items(formula_result):
            obj_id = cls._formula_item_obj_id(item)
            if obj_id is not None and obj_id not in seen:
                ordered.append(obj_id)
                seen.add(obj_id)
        return ordered

    @staticmethod
    def extract_sample_values(item: dict):
        """从 read_data 返回的单条 item 中提取 (values, dates) 列表。

        支持多种后端返回格式：sample_points / values / samples.values。
        """
        raw = []
        for key in ("sample_points", "values"):
            candidate = item.get(key)
            if isinstance(candidate, list) and len(candidate) > 0:
                raw = candidate
                break
        if not raw:
            samples = item.get("samples")
            if isinstance(samples, dict):
                raw = samples.get("values", [])
            elif isinstance(samples, list):
                raw = samples

        values, dates = [], []
        for sp in raw:
            if isinstance(sp, dict):
                v = sp.get("value") if "value" in sp else (sp.get("v") if "v" in sp else sp.get("y"))
                d = sp.get("date") if "date" in sp else (sp.get("x") if "x" in sp else sp.get("time"))
            else:
                v, d = sp, None
            try:
                fv = float(v)
            except (TypeError, ValueError):
                continue
            values.append(fv)
            dates.append(d)
        return values, dates

    @staticmethod
    def extract_latest_value(item: dict):
        """从 read_data 返回的单条 item 中获取最新值。"""
        lp = item.get("latest_point")
        if isinstance(lp, dict) and "value" in lp:
            try:
                return float(lp["value"])
            except (TypeError, ValueError):
                pass
        return None
