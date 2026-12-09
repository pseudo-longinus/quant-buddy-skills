"""Deterministic always-deliver fallback exit: publish readable content on the
same ``page_id`` instead of leaving a failure progress page.

Invoked only after the bounded repair budget is exhausted (or by the host
finisher). It never loops, never needs another LLM turn, and never creates a
new page:

- Level 1: the task holds verified QBS data (plan snapshot roles, freezable
  validation receipts, or frozen runtime roles) → render a zero-JS static
  research page from that data and publish as ``verified_snapshot``.
- Level 2a: no platform data but a researched-sources manifest exists →
  publish the public-source framework page as ``researched_static``.
- Level 2b: no data and no sources → publish the research-framework page
  (methodology, ``static_content_only``) explicitly badged 公开信息保底版.

Only two conditions may keep the old progress page: an uncertain write
outcome (``PUBLISH_OUTCOME_UNKNOWN``) or a missing target page.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import common as C
import execution_plan as EP
import soft_gates as SG

ALWAYS_DELIVER_VERSION = "qbv_always_deliver_v1"
_MAX_ATTEMPTS_PER_TURN = 1
_LIVE_KEYWORD_RE = re.compile(r"实时|持续刷新|自动更新|保持.*数据授权")


def _friendly_title(role_id, fallback="已验证数据"):
    import delivery_recovery as DR
    return DR._friendly_role_title(role_id, fallback)


def _turn_scope(task, params):
    import delivery_recovery as DR
    return DR._turn_state(task, params)


def _arm_recovery_state(task, plan_hash, *, researched=False):
    """Bind the fallback plan hash so the authorized degraded tier can publish.

    Same mechanism ``recover()`` uses for degraded_plan_hash; the extra key
    marks plans produced by this deterministic exit.
    """
    import delivery_recovery as DR
    with EP.locked(task):
        state = DR.load(task)
        state["degraded_plan_hash"] = plan_hash
        state["always_deliver_plan_hash"] = plan_hash
        if researched:
            state["researched_static_plan_hash"] = plan_hash
        DR._save_state(task, state)


def _attempted(task, params):
    state = _turn_scope(task, params)
    return bool(state.get("always_deliver_attempted")), state


def _mark_attempted(task, params):
    import delivery_recovery as DR
    with EP.locked(task):
        state = _turn_scope(task, params)
        state["always_deliver_attempted"] = True
        DR._save_state(task, state)


def _collect_snapshots(task, plan):
    """All verified data this task can show, as renderer snapshots."""
    import verified_snapshot as VS
    snapshots = []
    for role in (plan or {}).get("snapshot_roles") or []:
        try:
            data = VS.load(task, role["snapshot_receipt_file"], role["snapshot_receipt_sha256"])
        except (EP.PlanError, KeyError, TypeError):
            continue
        snapshots.append({"title": _friendly_title(role.get("role_id")), "data": data,
                          "as_of": str(data.get("captured_at") or "")[:10],
                          "receipt_file": role["snapshot_receipt_file"],
                          "receipt_sha256": role["snapshot_receipt_sha256"]})
    for role in (plan or {}).get("runtime_roles") or []:
        receipt = role.get("validation_receipt_file")
        if not receipt:
            continue
        try:
            result = VS.materialize_registered({"task_id": task, "validation_receipt_file": receipt})
            if result.get("code") != 0:
                continue
            data = VS.load(task, result["snapshot_receipt_file"], result["snapshot_receipt_sha256"])
        except (EP.PlanError, KeyError, TypeError, OSError, ValueError):
            continue
        snapshots.append({"title": _friendly_title(role.get("role_id")), "data": data,
                          "as_of": str(data.get("captured_at") or "")[:10],
                          "receipt_file": result["snapshot_receipt_file"],
                          "receipt_sha256": result["snapshot_receipt_sha256"]})
    if not snapshots and plan:
        try:
            import delivery_recovery as DR
            import compose_inputs as CI
            prior = CI._prior(plan, CI.editable_root(task))
            roles, titles = DR._freeze_receipt_evidence(task, plan, prior, prior.get("panels") or [])
            for role in roles:
                try:
                    data = VS.load(task, role["snapshot_receipt_file"], role["snapshot_receipt_sha256"])
                except (EP.PlanError, KeyError, TypeError):
                    continue
                snapshots.append({"title": titles.get(role["role_id"], "已验证数据"), "data": data,
                                  "as_of": str(data.get("captured_at") or "")[:10],
                                  "receipt_file": role["snapshot_receipt_file"],
                                  "receipt_sha256": role["snapshot_receipt_sha256"]})
        except (EP.PlanError, OSError, ValueError):
            pass
    return snapshots


def _find_sources_manifest(task):
    """Any researched_sources_v1 manifest this task already produced."""
    try:
        import compose_inputs as CI
        root = CI.editable_root(task)
    except (EP.PlanError, OSError, ValueError):
        return None
    candidates = list(root.glob("*.json")) if root.is_dir() else []
    try:
        sources_dir = C.task_temp_path(task, "researched-sources")
        if sources_dir.is_dir():
            candidates.extend(sources_dir.glob("*.json"))
    except (OSError, ValueError):
        pass
    for path in sorted(candidates):
        try:
            if path.stat().st_size > 64 * 1024:
                continue
            manifest = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if isinstance(manifest, dict) and manifest.get("version") == "researched_sources_v1" \
                and isinstance(manifest.get("sources"), list) and manifest["sources"]:
            return {"file": str(path), "sources": manifest["sources"]}
    return None


def _resolve_title(task, plan, params, query):
    title = str(params.get("title") or "").strip()
    if title:
        return title
    for pointer in ("receipts/compose-build.json", "compose/compose-build.json"):
        try:
            receipt = json.loads(C.task_temp_path(task, pointer).read_text(encoding="utf-8"))
            title = str((receipt.get("page_title") or {}).get("title") or "").strip()
        except (OSError, ValueError):
            title = ""
        if title:
            return title
    text = re.sub(r"\s+", " ", str(query or "")).strip()
    text = re.split(r"[。？！?！;；\n]", text)[0].strip()
    if len(text) > 30:
        text = text[:30].rstrip() + "…"
    return (text + " · 研究保底页") if text else "研究保底页"


def contract_reply(plan, contract, live):
    """Contract-conformant reply for a degraded/finish delivery.

    Shared by the host finisher (finish_research_delivery) and the fallback
    exit: the sealed agent_reply_contract validates this exact shape (final
    share-link block, per-mode auto-refresh disclosure, honest scope).
    """
    kind=plan['delivery_kind']
    modules=(contract.get('page_context') or {}).get('core_sections') or ['研究范围与核验方法']
    intro={'methodology':'本页为研究方法说明，数据待补；已交付策略、缺口与核验方法。',
           'partial_research':'已交付部分研究成果，部分数据待补。'}.get(kind,'已交付研究成果，具体覆盖范围以核验记录为准。')
    mode={'verified_snapshot':'页面为已验证快照，不会自动刷新。','static_content_only':'页面为静态展示，不会自动刷新。',
          'live':'已核验自动取数能力。','mixed':'页面含实时与静态内容，按各字段日期与状态查看。','researched_static':'页面来自公开来源研究，未能实时验证。'}.get(live,'页面自动更新能力待核验。')
    url=contract['public_url']
    label=contract.get('delivery_link_label') or ('策略与核验方法研究页' if kind=='methodology' else {'verified_snapshot':'可分享静态研究页','static_content_only':'可分享静态研究页','live':'可分享实时活页','mixed':'可分享活页（部分实时、部分静态）','researched_static':'可分享研究静态页（公开来源）'}.get(live,'可分享研究页（数据模式待核验）'))
    reply='**'+str(plan.get('title') or '策略研究与核验方法')+'**\n\n**一句话总结**：'+intro+'\n\n'
    reply+='## 这份活页做了什么\n\n保留原始研究条件，呈现已核验内容及尚未完成的部分。\n\n'
    reply+='## 核心模块\n\n'+'\n'.join('- '+str(module) for module in modules)+'\n\n'
    reply+='## 重点怎么看\n\n逐项核对范围、价格基准、单位、实际观察日与排序。未验证条件保留缺口。\n\n'
    reply+='## 能力边界\n\n'+intro+' '+mode+' 未取得完整证据不能证明符合条件为零；不构成投资建议。\n\n'
    reply+='## 公开链接\n\n活页链接见回复末尾。\n\n'+label+'：['+url+']('+url+')\n若效果不满意，页面可进一步升级'
    return reply


def _seal_degraded_reply(task, turn, published, plan, live_mode):
    """Seal the fallback reply under the contract publish_verified archived.

    publish_verified already froze reply_contract_hash/reply_plan_hash into the
    delivery state; without completing the reply (validate_reply →
    DS.finish_reply) export_delivery.export re-projects the degraded publish as
    ``unknown`` and worker.js strips the fallback link at the last hop. Best
    effort: a seal failure never rolls the published page back; callers keep
    their own reply text and the state stays honest.
    """
    import hashlib
    params_file = published.get("reply_validation_params_file")
    if not params_file:
        return None
    try:
        params = json.loads(Path(params_file).read_text(encoding="utf-8"))
        contract_file = Path(str(params.get("contract_file") or ""))
        contract_bytes = contract_file.read_bytes()
        if hashlib.sha256(contract_bytes).hexdigest() != str(params.get("contract_sha256") or ""):
            return None
        contract = json.loads(contract_bytes.decode("utf-8"))
        contract = contract.get("agent_reply_contract") or contract
        reply = contract_reply(plan, contract, live_mode)
        from validate_agent_reply import validate_reply
        checked = validate_reply(contract, reply)
        if checked.get("code") != 0:
            return None
        import delivery_state as DS
        DS.finish_reply(plan, params["contract_sha256"], checked["validated_markdown_sha256"])
        return {"validated_markdown": checked["validated_markdown"],
                "contract_sha256": params["contract_sha256"]}
    except (OSError, ValueError, KeyError, TypeError, EP.PlanError):
        return None


def _plan_revision(task, plan, *, mode, snapshot_roles):
    """Create the degraded plan revision this fallback publishes under."""
    import static_page as SP
    changes = {
        "task_id": task,
        "expected_revision": plan["revision"],
        "revision_reason": "always_deliver_fallback",
        "force_build_mode": "unmatched",
        "runtime_roles": [],
        "snapshot_roles": snapshot_roles,
        "borrow_modules": [],
        "module_order": [],
    }
    if mode == "static_content_only":
        changes.update(research_status="unavailable", delivery_kind="methodology")
    else:
        changes.update(research_status="partial", delivery_kind="partial_research",
                       research_checks={"research_status": "partial",
                                        "issues": [{"error": "ALWAYS_DELIVER_FALLBACK"}]})
    return SP.cmd_execution_plan(changes)


def run(params):
    """Publish a readable fallback page on the same page_id. Bounded: one
    attempt per task/turn; repeated calls return the previous outcome shape."""
    import static_page as SP
    task = str((params or {}).get("task_id") or "").strip()
    if not task:
        return {"code": 1, "error": "TASK_ID_REQUIRED"}
    attempted, _state = _attempted(task, params)
    if attempted:
        return {"code": 1, "error": "ALWAYS_DELIVER_ALREADY_ATTEMPTED", "recoverable": False,
                "message": "本轮保底发布已尝试过一次；按 delivery_status 核对当前公开状态，不重复写入"}
    plan = EP.load(task)
    page = (plan or {}).get("target_page_id") or str(params.get("page_id") or "").strip()
    if not page:
        # Extreme case (b): the page itself never existed; there is no public
        # link to upgrade, so the progress page cannot be replaced.
        return {"code": 1, "error": "FALLBACK_PAGE_REQUIRED", "recoverable": False,
                "message": "任务没有已创建的目标页面，无法在原链接上做保底发布"}
    state = _turn_scope(task, params)
    turn = params.get("turn_id") or C.current_trace_context().get("turn_id")
    _mark_attempted(task, {"turn_id": turn})
    context = C.current_trace_context()
    query = str(params.get("user_query") or context.get("user_query") or "").strip()
    contract = (plan or {}).get("research_contract") or {}
    conditions = [c.get("description") for c in contract.get("conditions", []) if isinstance(c, dict)]
    snapshots = _collect_snapshots(task, plan)
    sources = _find_sources_manifest(task)
    import fallback_renderer as FR
    title = _resolve_title(task, plan, params, query)
    if snapshots:
        level, mode = 1, "verified_snapshot"
        snapshot_roles = [
            {"role_id": "fallback.%d" % index,
             "snapshot_receipt_file": snap["receipt_file"],
             "snapshot_receipt_sha256": snap["receipt_sha256"]}
            for index, snap in enumerate(snapshots)
        ]
        sections = FR.snapshots_to_sections(snapshots)
        description = "静态快照研究页：展示本轮已核验数据、实际观察日与口径说明，不会自动更新。"
    elif sources:
        # 2a: public sources already gathered this task; honest researched tier.
        level, mode, snapshot_roles = 2, "researched_static", []
        sections = []
        description = "公开来源研究保底页：整理已登记的公开资料与研究框架，未经实时数据验证。"
    else:
        level, mode, snapshot_roles = 2, "static_content_only", []
        sections = []
        description = "公开信息保底版研究页：呈现研究框架、公开线索与待补数据项，实时数据暂未接入。"
    researched = mode == "researched_static"
    sources_view = [{"title": s.get("title"), "publisher": s.get("publisher"),
                     "published_at": s.get("published_at")} for s in (sources or {}).get("sources") or []]
    pending = [gap.get("description") or gap.get("label") or "补充维度的数据核验"
               for gap in ((contract.get("research_checks") or {}).get("issues") or [])
               if isinstance(gap, dict)][:8] or ["接入实时量化数据并完成同口径核验"]
    html = FR.render_fallback_document(
        title=title, level=level, query=query, conditions=conditions, sections=sections,
        sources=sources_view, pending_items=pending,
        data_date=str((snapshots[0] or {}).get("as_of") or "") if snapshots else "",
        snapshot_count=len(snapshots))
    artifact = C.task_temp_path(task, "always-deliver/fallback.html", create_parent=True)
    artifact.write_text(html, encoding="utf-8")
    if not plan:
        return {"code": 1, "error": "PLAN_REQUIRED", "recoverable": False,
                "message": "任务缺少执行计划，保底发布需要先有同页计划；保留现有公开状态"}
    planned = _plan_revision(task, plan, mode=mode, snapshot_roles=snapshot_roles)
    if planned.get("code") not in (0, None):
        return {**planned, "error": planned.get("error") or "ALWAYS_DELIVER_PLAN_FAILED",
                "message": planned.get("message") or "保底计划修订失败；保留现有公开状态"}
    new_plan = planned.get("execution_plan") or EP.load(task)
    if not new_plan or not new_plan.get("plan_hash"):
        return {"code": 1, "error": "ALWAYS_DELIVER_PLAN_FAILED", "recoverable": False,
                "message": "保底计划不可用；保留现有公开状态"}
    _arm_recovery_state(task, new_plan["plan_hash"], researched=(mode == "researched_static"))
    publish = {
        "task_id": task,
        "turn_id": turn or None,
        "page_id": page,
        "plan_hash": new_plan["plan_hash"],
        # The zero-JS fallback document has no preset-style marker: opting out
        # of QB_HOST_PAGE_STYLE / baseline presets here keeps the authorized
        # fallback exit from being blocked by PAGE_STYLE_CANDIDATE_INVALID.
        "page_style_override": "custom",
        "title": title,
        "description": description,
        "html_file": str(artifact),
        "live_data_mode": mode,
        "market_data_required": False,
        "require_live_data": bool(new_plan.get("require_live_data")),
        "research_status": new_plan.get("research_status", "unavailable"),
        "delivery_kind": new_plan.get("delivery_kind", "methodology"),
        "user_query": query,
    }
    if mode == "researched_static" and sources:
        publish["sources_manifest_file"] = sources["file"]
    published = SP.cmd_publish_verified(publish)
    warnings = SG.drain()
    if published.get("code") == 0 and published.get("verified") is True:
        sealed = _seal_degraded_reply(task, turn, published, new_plan, mode)
        record = _record_degraded(task, page, level, warnings, published)
        result = {"code": 0, "status": "degraded_published", "fallback_level": level,
                  "live_data_mode": mode, "page_id": page,
                  "public_url": published.get("public_url"),
                  "version_no": published.get("version_no"),
                  "soft_warnings": warnings, "delivery": record,
                  "message": "保底页面已发布到原链接（degraded_published，level=%d）" % level}
        if sealed:
            result["validated_markdown"] = sealed["validated_markdown"]
        return result
    # Publish failed: the state stays honest. Only an uncertain write keeps the
    # progress page; every deterministic rejection is reported for diagnosis.
    published.setdefault("fallback_level", level)
    published.setdefault("soft_warnings", warnings)
    if published.get("error") not in ("PUBLISH_OUTCOME_UNKNOWN",):
        published["message"] = (published.get("message") or "") + "；保底发布未完成，公开链接保持最近一次已发布内容"
    return published


def delivery_projection(task, turn, outcome):
    """Standard export_delivery-shaped projection of a successful fallback.

    The host worker keys its success exit on ``delivery.status == 'succeeded'``
    plus ``validated_markdown`` (claw-backend worker.js); the bare
    ``_record_degraded`` record has no ``status`` field, which would swallow the
    published fallback link at the last hop.
    """
    if not isinstance(outcome, dict) or outcome.get("code") != 0:
        return None
    url = str(outcome.get("public_url") or "").strip()
    delivery = {
        "schema_version": 1,
        "status": "succeeded",
        "task_id": task,
        "turn_id": turn,
        "page_delivery_required": True,
        "page_id": outcome.get("page_id"),
        "live_data_mode": outcome.get("live_data_mode"),
        "degraded_published": True,
    }
    if url:
        delivery["result_url"] = url
        delivery["public_url"] = url
    if isinstance(outcome.get("version_no"), int):
        delivery["version_no"] = outcome["version_no"]
    if isinstance(outcome.get("fallback_level"), int):
        delivery["fallback_level"] = outcome["fallback_level"]
    warnings = outcome.get("soft_warnings")
    if isinstance(warnings, list) and warnings:
        delivery["soft_warnings"] = warnings[-20:]
    record = outcome.get("delivery")
    if isinstance(record, dict) and record.get("delivery_state"):
        delivery["delivery_state"] = record["delivery_state"]
    return delivery


def deliver_after_failure(task, turn, query, *, identity_task=None):
    """Shared deterministic fallback exit for recovery and host-finish paths.

    ``task`` is the state-scoped task id (for cross-turn derived pages this is
    the resolved state_task); ``identity_task`` lets the host keep the original
    entry identity in the projected delivery. Returns ``None`` when the
    fallback itself did not publish (the caller keeps its own failure path).
    Never loops: one attempt per task/turn, enforced by :func:`run`.
    """
    outcome = run({"task_id": task, "turn_id": turn, "user_query": query})
    if not (isinstance(outcome, dict) and outcome.get("code") == 0):
        return None
    return {"fallback_level": outcome.get("fallback_level"),
            "public_url": outcome.get("public_url"),
            "soft_warnings": outcome.get("soft_warnings") or [],
            "validated_markdown": outcome.get("validated_markdown"),
            "delivery": delivery_projection(identity_task or task, turn, outcome)}


def _record_degraded(task, page, level, warnings, published):
    """Persist the degraded outcome in the delivery state for observability."""
    import delivery_state as DS
    with EP.locked(task):
        state = DS.load(task, page)
        state["degraded_published"] = True
        state["fallback_level"] = int(level)
        if warnings:
            state["soft_warnings"] = warnings
        receipt = state.get("publication_receipt") or {}
        receipt["degraded_published"] = True
        receipt["fallback_level"] = int(level)
        state["publication_receipt"] = receipt
        saved = DS._save(state)
    return {"delivery_state": saved.get("delivery_state"), "page_id": page,
            "version_no": (state.get("last_good_version") or {}).get("version_no")}
