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

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import common as C
import execution_plan as EP
import soft_gates as SG

ALWAYS_DELIVER_VERSION = "qbv_always_deliver_v1"
_MAX_ATTEMPTS_PER_TURN = 1
_LIVE_KEYWORD_RE = re.compile(r"实时|持续刷新|自动更新|保持.*数据授权")

# R4-M1：复用已过检完整页的最低完整性阈值——正文骨架足够大且含业务内容标记。
_MIN_REUSED_HTML_BYTES = 800


def reuse_verified_enabled():
    """R4-M1 开关：QBV_R4_FALLBACK_REUSE_VERIFIED（默认 1），设 0 走原骨架兜底。"""
    return str(os.environ.get("QBV_R4_FALLBACK_REUSE_VERIFIED", "1")).strip().lower() not in (
        "0", "false", "off", "no")


def _verified_full_html(task, build_context):
    """定位本任务已通过本地五视口验收（verify_page code=0）的完整编译 HTML。

    来源：bespoke-build-context.json 的 ``verified_html`` 记录（ship_bespoke 在
    verify_page code=0 后登记）。核验文件存在、非空、无明显错误且 sha256 与登记
    一致；任一不满足返回 None（走原 fallback_renderer 路径）。
    """
    if not reuse_verified_enabled():
        return None
    record = (build_context or {}).get("verified_html")
    if not isinstance(record, dict):
        return None
    path = Path(str(record.get("file") or ""))
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if len(raw) < _MIN_REUSED_HTML_BYTES:
        return None
    expected_sha = str(record.get("sha256") or "").strip()
    if expected_sha and hashlib.sha256(raw).hexdigest() != expected_sha:
        return None  # 编译页已被改动：不复用，走确定性骨架兜底
    html = raw.decode("utf-8", errors="replace")
    low = html.lower()
    if "</html>" not in low:
        return None
    if "<main" not in low and "<table" not in low and "data-qb-" not in low:
        return None  # 没有任何业务内容标记，复用没有意义
    return html, str(record.get("verified_at") or "")


# R5：hybrid-v1 编译页识别标记（data-qb-render-engine + qb-hybrid-spec JSON script）
_HYBRID_ENGINE_MARK = 'data-qb-render-engine="hybrid-v1"'
_HYBRID_SPEC_SCRIPT_RE = re.compile(
    r'<script type="application/json" id="qb-hybrid-spec">(.*?)</script>', re.S | re.I)
# 路线A editorial-v1 编译页识别标记（data-qb-render-engine + qb-editorial-data JSON script）
_EDITORIAL_ENGINE_MARK = 'data-qb-render-engine="editorial-v1"'
_EDITORIAL_DATA_SCRIPT_RE = re.compile(
    r'<script type="application/json" id="qb-editorial-data">(.*?)</script>', re.S | re.I)
# 逐个 <script> 块扫描（避免跨块误吞图表运行时），仅替换含实时凭证引导对象的块
_HYBRID_SCRIPT_BLOCK_RE = re.compile(r'<script[^>]*>[\s\S]*?</script>', re.I)
# 凭证形态值：dg_…/pkg_…/sig_…（只匹配值 token，不误伤 hybrid-runtime.js 里的
# grant_id/package_id/signature 等字段名常量）
_HYBRID_CREDENTIAL_VALUE_RE = re.compile(r'\b(?:dg|pkg|sig)_[A-Za-z0-9][A-Za-z0-9_-]{3,}\b')
_API_KEY_VALUE_RE = re.compile(r'("api_key"\s*:\s*")[^"]*(")')
_SPEC_CREDENTIAL_KEYS = ("credentialRole", "role", "grant_id", "package_id", "signature")
_CRED_STUB = '<script id="qb-credentials-bootstrap">window.__QB_CREDENTIALS__={endpoint:"",roles:{}};</script>'


def _last_compiled_full_html(task, build_context):
    """R7：无 verify_page 过检记录时，回退复用最近一次编译成功的完整 HTML。

    本地五视口细节微调（字号/小布局项）耗尽预算进入 always_deliver 时，任务目录
    里已有 _ship_compile 成功编译出的完整业务页（无编译错误、含 <main> 正文）。
    按 bespoke-build-context 登记的 last_compiled_html 与 canonical
    bespoke/compiled.html 两个候选定位；校验存在、≥800 字节、含 <main 与
    </html>、无未替换的 QB_SHARED_SHELL_ 占位符。返回 (html, "") 或 None
    （第二元素与 _verified_full_html 对齐：无快照日期，run() 取当天作快照日期）。
    """
    if not reuse_verified_enabled():
        return None
    candidates = []
    record = (build_context or {}).get("last_compiled_html")
    if isinstance(record, dict) and str(record.get("file") or "").strip():
        candidates.append(str(record.get("file")).strip())
    try:
        candidates.append(str(C.task_temp_path(task, "bespoke/compiled.html")))
    except (OSError, ValueError):
        pass
    seen = set()
    for raw in candidates:
        if raw in seen:
            continue
        seen.add(raw)
        path = Path(raw)
        try:
            raw_bytes = path.read_bytes()
        except OSError:
            continue
        if len(raw_bytes) < _MIN_REUSED_HTML_BYTES:
            continue
        html = raw_bytes.decode("utf-8", errors="replace")
        low = html.lower()
        if "</html>" not in low or "<main" not in low:
            continue
        if "qb_shared_shell_" in low:
            continue  # 未替换占位符 = 编译未完成，不能当完整页复用
        return html, ""
    return None


def _inject_researched_sources(html, sources):
    """复用完整页缺公开来源区时，按已登记来源清单注入 <section data-qb-sources>。

    researched_static 发布门禁要求页面带可见公开来源区；复用页没有该区块时按
    来源清单在 </body> 前补一节规范来源列表（标题+链接+发布方+发布日期）。
    """
    text = str(html or "")
    if "data-qb-sources" in text or not sources:
        return text
    import html as _html
    rows = []
    for item in (sources or [])[:12]:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url.startswith("http"):
            continue
        title = str(item.get("title") or url).strip() or url
        publisher = str(item.get("publisher") or "").strip()
        published_at = str(item.get("published_at") or "").strip()
        meta = " · ".join(part for part in (publisher, published_at) if part)
        rows.append('<li><a href="%s">%s</a>%s</li>' % (
            _html.escape(url, quote=True), _html.escape(title),
            ("（%s）" % _html.escape(meta)) if meta else ""))
    if not rows:
        return text
    section = ('<section data-qb-sources><h2>数据来源</h2><ol>%s</ol>'
               '<p>本页数据整理自上述公开来源，未经实时数据验证。</p></section>' % "".join(rows))
    match = re.search(r"</body\s*>", text, re.I)
    if match:
        return text[:match.start()] + section + text[match.start():]
    return text + section


def _is_hybrid_v1_page(html):
    """识别 hybrid-v1 编译页：render-engine 标记 + qb-hybrid-spec JSON script 双条件。"""
    return _HYBRID_ENGINE_MARK in html and 'id="qb-hybrid-spec"' in html


def _is_editorial_v1_page(html):
    """识别 editorial-v1（路线A）编译页：render-engine 标记 + qb-editorial-data JSON script 双条件。"""
    return _EDITORIAL_ENGINE_MARK in html and 'id="qb-editorial-data"' in html


def _scrub_spec_credentials(node):
    """递归剥除 spec 中的凭证键与凭证值 token（freeze 兜底，防字段漂移出新位置）。"""
    if isinstance(node, dict):
        out = {}
        for key, value in node.items():
            if str(key) in _SPEC_CREDENTIAL_KEYS:
                continue
            out[key] = _scrub_spec_credentials(value)
        return out
    if isinstance(node, list):
        return [_scrub_spec_credentials(item) for item in node]
    if isinstance(node, str):
        return _HYBRID_CREDENTIAL_VALUE_RE.sub("[已移除]", node)
    return node


_SPEC_LIVE_MODE_RE = re.compile(r'("mode"\s*:\s*)"(?:LIVE|live)"')
_SPEC_CREDENTIAL_ROLE_RE = re.compile(r'("credentialRole"\s*:\s*)"[^"]*"')


def _freeze_hybrid_spec(html):
    """把 qb-hybrid-spec 中所有数据源冻结为 SNAPSHOT 并剥去凭证信息，重新序列化回写。

    spec JSON 可解析时按结构化冻结（dataSources.mode 强制 SNAPSHOT + 全文档递归
    剥凭证键/值）；解析失败（JSON 损坏）时绝不原样保留——降级为字符串级保守
    脱敏（mode LIVE→SNAPSHOT、credentialRole 值置空、凭证 token 置换），防止
    降级快照页出现「收据说 verified_snapshot 但 HTML 仍声明 LIVE」的分裂状态。
    """
    def _repl(match):
        try:
            spec = json.loads(match.group(1))
        except ValueError:
            text = _SPEC_LIVE_MODE_RE.sub(r'\1"SNAPSHOT"', match.group(1))
            text = _SPEC_CREDENTIAL_ROLE_RE.sub(r'\1""', text)
            text = _HYBRID_CREDENTIAL_VALUE_RE.sub("[已移除]", text)
            return ('<script type="application/json" id="qb-hybrid-spec">' + text + "</script>")
        sources = spec.get("dataSources")
        if isinstance(sources, dict):
            for cfg in sources.values():
                if isinstance(cfg, dict):
                    cfg["mode"] = "SNAPSHOT"
        payload = json.dumps(_scrub_spec_credentials(spec), ensure_ascii=False,
                             separators=(",", ":")).replace("</", "<\\/")
        return ('<script type="application/json" id="qb-hybrid-spec">'
                + payload + "</script>")
    return _HYBRID_SPEC_SCRIPT_RE.sub(_repl, html)


def _strip_hybrid_credentials(html):
    """清除全部实时凭证：凭证引导块替换为空角色 stub，残留凭证值脱敏。"""
    html = _HYBRID_SCRIPT_BLOCK_RE.sub(
        lambda m: _CRED_STUB if "window.__QB_CREDENTIALS__" in m.group(0) else m.group(0), html)
    html = _HYBRID_CREDENTIAL_VALUE_RE.sub("[已移除]", html)
    html = _API_KEY_VALUE_RE.sub(r"\1[已移除]\2", html)
    return html


def _freeze_editorial_bundle(html):
    """把 qb-editorial-data 数据束冻结为纯快照：删除 _liveSources 声明并递归剥凭证。

    JSON 可解析时按结构化冻结（_liveSources 整键移除 + 全文档剥凭证键/值）；
    解析失败（JSON 损坏）时绝不原样保留——降级为最小空束 {}（损坏数据本就
    无法被 editorial-runtime 解析，快照首屏不受影响），防止降级快照页仍带
    实时取数声明或凭证 token。editorial-runtime.js 在 _liveSources 缺失时静默
    保留快照展示（qbLoad 返回 EDITORIAL_LIVE_UNAVAILABLE），图表数值与渲染不受影响。
    """
    def _repl(match):
        try:
            bundle = json.loads(match.group(1))
        except ValueError:
            return ('<script type="application/json" id="qb-editorial-data">{}</script>')
        if isinstance(bundle, dict):
            bundle.pop("_liveSources", None)
        payload = json.dumps(_scrub_spec_credentials(bundle), ensure_ascii=False,
                             separators=(",", ":")).replace("</", "<\\/")
        return ('<script type="application/json" id="qb-editorial-data">' + payload + "</script>")
    return _EDITORIAL_DATA_SCRIPT_RE.sub(_repl, html)


def _snapshot_freeze_issues(html):
    """降级快照产物自检：返回仍残留实时凭证或 LIVE 模式声明的问题清单（空=干净）。"""
    issues = []
    for match in _HYBRID_SCRIPT_BLOCK_RE.finditer(html):
        block = match.group(0)
        if "window.__QB_CREDENTIALS__" in block and not re.search(
                r'window\.__QB_CREDENTIALS__\s*=\s*\{\s*endpoint\s*:\s*""\s*,\s*roles\s*:\s*\{\}\s*\}', block):
            issues.append("credential bootstrap not stubbed")
            break
    if _HYBRID_CREDENTIAL_VALUE_RE.search(html):
        issues.append("credential token (dg_/pkg_/sig_) survived")
    for match in _HYBRID_SPEC_SCRIPT_RE.finditer(html):
        body = match.group(1)
        if _SPEC_LIVE_MODE_RE.search(body):
            issues.append("qb-hybrid-spec still declares LIVE mode")
        if re.search(r'"credentialRole"\s*:\s*"[^"]+"', body):
            issues.append("qb-hybrid-spec still carries credentialRole")
    for match in _EDITORIAL_DATA_SCRIPT_RE.finditer(html):
        body = match.group(1)
        if '"_liveSources"' in body:
            issues.append("qb-editorial-data still declares _liveSources")
    return issues


def _snapshot_document(full_html, snapshot_date):
    """把已过检完整页转成 Level 1 verified_snapshot 静态快照交付版。

    - 非 hybrid/editorial 页：走 fallback_renderer.sanitize_document（剥 <script>/事件
      属性/外链资源，脱敏凭证、去除 LIVE 标记），保留全部静态内容；
    - hybrid-v1 页（data-qb-render-engine="hybrid-v1" + qb-hybrid-spec）：走精准
      静态快照化，保留 OSS ECharts 与离线图表渲染脚本（图表可继续渲染）：
        1. 清除全部实时凭证（凭证引导块替换为空角色 stub，dg_/pkg_/sig_/api_key
           值脱敏，不误伤 runtime 源码里的字段名常量）；
        2. 冻结 qb-hybrid-spec：所有 dataSources.mode 强制 SNAPSHOT 并删
           credentialRole/role/grant_id/package_id/signature 字段；
        3. LIVE 徽章/实时模式标记改写为 SNAPSHOT/snapshot。
    - editorial-v1 页（data-qb-render-engine="editorial-v1" + qb-editorial-data）：
      与 hybrid-v1 同等级精准静态快照化——剥 window.__QB_CREDENTIALS__ 凭证、
      数据束 _liveSources 声明整键移除（qbLoad 静默降级保留快照）、凭证值脱敏；
      保留 OSS ECharts 引导与 editorial-runtime.js（图表/折叠/Sparkline 照常工作）；
      绝不注入顶部 #1e4e8c 蓝条。
    - P0（2026-12-30）：不再向 <body> 开头注入全宽 #1e4e8c 顶部蓝条——它会压在
      官网深色页头之上且与页内 ResearchHeader/区块 SNAPSHOT 徽章重复；快照语义
      由页内既有 SNAPSHOT 徽章与 data-qb-live-mode="snapshot" 标记承载。
    """
    import fallback_renderer as FR
    if _is_hybrid_v1_page(full_html):
        html = _strip_hybrid_credentials(full_html)
        html = _freeze_hybrid_spec(html)
    elif _is_editorial_v1_page(full_html):
        html = _strip_hybrid_credentials(full_html)
        html = _freeze_editorial_bundle(html)
    else:
        html = FR.sanitize_document(full_html)
    html = html.replace('data-qb-live-mode="live"', 'data-qb-live-mode="snapshot"')
    html = html.replace("qbh-badge-live", "qbh-badge-snapshot")
    html = re.sub(r">\s*LIVE\s*<", ">SNAPSHOT<", html)
    # 发布防线：verified_snapshot 交付版绝不允许残留实时凭证或 LIVE 模式声明。
    # 先幂等重跑一遍清洗，仍有残留则视为冻结失败（调用方降级为确定性骨架页），
    # 绝不把「收据说 verified_snapshot 但 HTML 仍带 LIVE 凭证」的分裂状态发出去。
    issues = _snapshot_freeze_issues(html)
    if issues:
        if _is_hybrid_v1_page(html):
            html = _strip_hybrid_credentials(html)
            html = _freeze_hybrid_spec(html)
        elif _is_editorial_v1_page(html):
            html = _strip_hybrid_credentials(html)
            html = _freeze_editorial_bundle(html)
        issues = _snapshot_freeze_issues(html)
        if issues:
            raise ValueError(
                "SNAPSHOT_FREEZE_FAILED: 降级快照页仍残留实时状态（%s）" % "; ".join(issues))
    return html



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


def _bespoke_build_context(task):
    """R3-A Fix 4（M02）：读取 bespoke-build-context.json（缺失/损坏返回 None）。

    已有 page_id → 同页原位更新；deferred_page_creation=True 且尚无 page_id →
    允许保底直出创建目标页。延迟导入避免与 bespoke_workflow 的模块级循环。
    """
    try:
        import bespoke_workflow as BW
    except Exception:
        return None
    return BW.read_build_context(task)


def _create_deferred_fallback_page(SP, task, params, artifact, title, description, mode, query,
                                   build_context, sources_manifest_file=""):
    """Deferred 首建页从未创建：用保底 HTML 一次直出创建目标页（v1 即保底页）。

    保底 HTML 本身可读，绝不上传占位页；`_deferred_route_binding` 哨兵与 deferred
    ship 的首次上传走同一条 direct-upload 登记路径（计划由该登记建立）。页面身份
    原子写回 bespoke-build-context.json，后续重试严格同页原位升级，绝不新建第二页。
    """
    upload = {
        "task_id": task,
        "turn_id": params.get("turn_id") or C.current_trace_context().get("turn_id") or None,
        "html_file": str(artifact),
        "title": title,
        "description": description,
        "live_data_mode": mode,
        "market_data_required": False,
        # 零 JS 保底文档无预设样式标记：与保底 publish 同步 opt-out 样式门禁。
        "page_style_override": "custom",
        # R3-A Fix（M02）：direct-upload 登记按这些字段建立计划，必须与保底模式
        # （及随后 _plan_revision 的口径）对齐，登记失败时计划也不会误导后续升级。
        "research_status": "unavailable" if mode == "static_content_only" else "partial",
        "delivery_kind": "methodology" if mode == "static_content_only" else "partial_research",
        **({"user_query": query} if query else {}),
        **({"sources_manifest_file": sources_manifest_file}
           if mode == "researched_static" and sources_manifest_file else {}),
        "_deferred_route_binding": SP._DEFERRED_ROUTE_BINDING_SENTINEL,
    }
    scope = (build_context or {}).get("target_scope")
    if isinstance(scope, dict) and scope:
        upload["target_scope"] = scope
    created = SP.cmd_upload(upload)
    if isinstance(created, dict) and created.get("code") == 0 and created.get("page_id"):
        try:
            import bespoke_workflow as BW
            BW.update_build_context_identity(
                task, build_context,
                page_id=str(created.get("page_id")),
                public_url=str(created.get("url") or created.get("public_url") or ""),
                deferred_page_creation=False)
        except (OSError, ValueError, TypeError):
            pass
    return created


def _confirm_created_deferred_page(SP, task, turn, title, page, created, new_plan, *, mode):
    """Deferred 首建保底页的公网验收与封存（复用 ship_deferred 同一条验收链）。

    v1 已由一次 cmd_upload 直出，绝不再 cmd_publish_verified 二次写入（同一页
    二次发布会撞 PUBLISH_ACK_INVALID）：公网验收 → mark_verified → terminal 置真 →
    回复合同封存。返回值与 cmd_publish_verified 成功/失败形态对齐，供 run() 共享
    尾部统一封存降级回复。
    """
    import delivery_state as DS
    public_url = str(created.get("url") or created.get("public_url") or "")
    smoke, _attempts = SP._public_smoke_with_retry(public_url, expected_title=title or None)
    stages = {"publish_final": created, "public_smoke": smoke,
              "page_title": {"title": title, "code": 0} if title else None}
    confirm_params = {"task_id": task, "turn_id": turn or None, "page_id": page,
                      "title": title, "live_data_mode": mode, "require_live_data": False}
    verified, failure_kind = SP._confirm_public_publication(confirm_params, stages, created)
    try:
        DS.mark_verified(new_plan, created, complete=verified, failure_kind=failure_kind,
                         params=confirm_params)
    except EP.PlanError as exc:
        return exc.as_dict()
    result = {
        "code": 0 if verified else 1,
        "published": True,
        "verified": verified,
        "page_id": page,
        "public_url": public_url,
        "version_no": (created.get("version_no") if created.get("version_no") is not None
                       else created.get("current_version_no")),
        "live_data_mode": mode,
        "one_shot_upload": True,
    }
    if not verified:
        # P0（2026-12-29）斩断盲验循环：公网不可达或瞬态失败（渲染/取数超时、5xx
        # 抖动）可引导稍后 verify_published 复验一次（重跑可能得到不同结果）；
        # 确定性内容失败说明页面可达但内容校验未通过，同一页面重复复验不会改变
        # 结果——引导按 failure_summary 评估/修复，不再指向 verify_published。
        retryable_recheck = ((failure_kind or "") == SP._NETWORK_UNREACHABLE
                             or SP._transient_public_smoke_failure(smoke))
        result.update({
            "error": "PUBLIC_VERIFICATION_FAILED",
            "failure_kind": failure_kind or "content",
            "message": ("保底页 v1 已直出，公网暂不可达或属瞬态抖动；不要重复上传，稍后 verify_published 复验。"
                        if retryable_recheck else
                        "保底页 v1 已直出且公网可达，但内容校验未通过；不要重复上传，也不要再次 verify_published"
                        "（同一页面复验不会改变结果）。按 failure_summary 评估：硬内容问题走 recover_delivery，"
                        "设计类软提示可直接向用户交付链接并说明。"),
            **({"next_action": {"command": "verify_published",
                                "params": {"task_id": task, "page_id": page}}}
               if retryable_recheck else
               {"next_action": {"command": "recover_delivery",
                                "params": {"task_id": task, "page_id": page}}}),
        })
        report_file = str(smoke.get("report_file") or "") if isinstance(smoke, dict) else ""
        if report_file:
            result["verify_report_file"] = report_file
        return result
    # 同 _ship_deferred：upload 契约默认非 terminal，封存前显式置真。
    if isinstance(created.get("agent_reply_contract"), dict):
        created = {**created,
                   "agent_reply_contract": {**created["agent_reply_contract"], "terminal": True}}
        stages["publish_final"] = created
    return SP._finalize_public_publication(confirm_params, stages, result, public_url, verified)


def _mark_attempted(task, params):
    import delivery_recovery as DR
    with EP.locked(task):
        state = _turn_scope(task, params)
        state["always_deliver_attempted"] = True
        DR._save_state(task, state)


def _collect_snapshots(task, plan, build_context=None):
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
    # R3-A Fix（M02）：deferred 保底进入时 plan 尚未登记 runtime_roles，但
    # bespoke-build-context.json 已存有已验证路由记录；按 validation_receipt_file
    # 去重并入，保底才能走 Level 1（verified_snapshot），不跌落到 2b。
    runtime_roles = list((plan or {}).get("runtime_roles") or [])
    seen_receipts = {str(role.get("validation_receipt_file") or "") for role in runtime_roles}
    for role in (build_context or {}).get("runtime_roles") or []:
        receipt = str(role.get("validation_receipt_file") or "")
        if not receipt or receipt in seen_receipts:
            continue
        seen_receipts.add(receipt)
        runtime_roles.append(role)
    for role in runtime_roles:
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
    return (text + " · 研究快照页") if text else "研究快照页"


def _reply_topic(plan, contract):
    """从可得上下文提取真实研究主题（计划标题 → 页面上下文 → 范围语义）。"""
    scope = (plan or {}).get("target_scope") or {}
    topic = str((plan or {}).get("title") or "").strip()
    if not topic:
        topic = str((contract.get("page_context") or {}).get("page_title") or "").strip()
    if not topic:
        parts = [str(scope.get("asset") or "").strip(), str(scope.get("name") or "").strip()]
        members = scope.get("members") or scope.get("assets") or []
        if isinstance(members, list) and members:
            parts.append("、".join(str(item) for item in members[:6]))
        topic = "、".join(part for part in parts if part)
    topic = re.sub(r"\s+", " ", str(topic or "")).strip()
    return topic or "当前研究主题"


def _reply_modules(contract, plan):
    """模块清单：页面上下文 core_sections 优先，缺省回退到可读的保底模块名。"""
    modules = [str(item).strip() for item in ((contract.get("page_context") or {}).get("core_sections") or [])
               if str(item).strip()]
    if not modules:
        for panel in (plan or {}).get("panels") or []:
            title = str(panel.get("title") or "").strip() if isinstance(panel, dict) else ""
            if title and title not in modules:
                modules.append(title)
    return (modules[:6] or ["研究范围与核验方法"])


def contract_reply(plan, contract, live):
    """Contract-conformant reply for a degraded/finish delivery.

    Shared by the host finisher (finish_research_delivery) and the fallback
    exit: the sealed agent_reply_contract validates this exact shape (final
    share-link block, per-mode auto-refresh disclosure, honest scope).

    R7：从计划标题/目标范围/页面上下文提取真实研究主题与模块清单生成具体业务
    摘要，不再输出「具体覆盖范围以核验记录为准」式占位空话；同一回复内不混用
    「待核验」与「已核验完成」矛盾措辞。
    """
    kind = plan['delivery_kind']
    topic = _reply_topic(plan, contract)
    modules = _reply_modules(contract, plan)
    module_names = '、'.join(modules)
    if kind == 'methodology':
        intro = '本页为研究方法说明，数据待补；已围绕%s整理研究范围、口径与核验方法。' % topic
        did = ('围绕%s搭建研究框架：分节呈现研究范围、核验方法与数据缺口；'
               '数据补齐后可在同一链接原位更新为结果页。' % topic)
        howto = ('先读研究范围与核验方法，再核对数据缺口清单；'
                 '引用任何数字前先确认页面标注的观察日与口径。')
    elif live == 'researched_static':
        intro = '已围绕%s基于公开来源整理%s等模块的研究内容。' % (topic, module_names)
        did = ('围绕%s按公开来源完成%s等模块梳理：页面各模块以SNAPSHOT静态口径标注，'
               '关键信息附来源标题、发布方与发布日期；查无实据的部分明确标注为证据缺口，不做臆测。'
               % (topic, module_names))
        howto = ('按模块顺序阅读：%s。引用数字时先看旁边标注的来源与发布日期，'
                 '并区分「公开来源整理」与「实时验证」两类信息。' % module_names)
    elif kind == 'partial_research':
        intro = '已围绕%s交付部分研究成果（%s），未能核验的部分在页面如实标注。' % (topic, module_names)
        did = ('围绕%s呈现%s等模块：已核验数据附观察日与口径，未核验缺口单列，'
               '不在无证据处填数。' % (topic, module_names))
        howto = ('按模块顺序阅读：%s。逐项核对范围、价格基准、单位与实际观察日后再引用数字。'
                 % module_names)
    else:
        intro = '已围绕%s交付研究成果，按%s等模块呈现对应内容与口径。' % (topic, module_names)
        did = ('围绕%s组织%s等模块：先给结论与关键数字，再逐模块给口径、数据日期与解读要点。'
               % (topic, module_names))
        howto = ('按模块顺序阅读：%s。逐项核对范围、价格基准、单位与实际观察日后再引用数字。'
                 % module_names)
    mode = {'verified_snapshot': '页面为已验证数据快照，不会自动刷新。',
            'static_content_only': '页面为静态展示，不会自动刷新。',
            'live': '已核验自动取数能力，页面按数据配置持续刷新。',
            'mixed': '页面含实时与静态内容，按各字段日期与状态查看。',
            'researched_static': '页面基于标注发布日期的公开来源整理，未经实时数据验证，不会自动刷新。'
            }.get(live, '页面自动更新能力待核验。')
    url = contract['public_url']
    label = contract.get('delivery_link_label') or ('策略与核验方法研究页' if kind == 'methodology' else {'verified_snapshot': '可分享静态研究页', 'static_content_only': '可分享静态研究页', 'live': '可分享实时活页', 'mixed': '可分享活页（部分实时、部分静态）', 'researched_static': '可分享研究静态页（公开来源）'}.get(live, '可分享研究页（数据模式待核验）'))
    reply = '**' + str(plan.get('title') or _reply_topic(plan, contract)) + '**\n\n**一句话总结**：' + intro + '\n\n'
    reply += '## 这份活页做了什么\n\n' + did + '\n\n'
    reply += '## 核心模块\n\n' + '\n'.join('- ' + str(module) for module in modules) + '\n\n'
    reply += '## 重点怎么看\n\n' + howto + '\n\n'
    reply += '## 能力边界\n\n' + intro + ' ' + mode + ' 未取得完整证据不能证明符合条件为零；不构成投资建议。\n\n'
    reply += '## 公开链接\n\n活页链接见回复末尾。\n\n' + label + '：[' + url + '](' + url + ')\n若效果不满意，页面可进一步升级'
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
    # R3-A Fix（M02）：build_context 尽早读取（即便已有 plan 或尚无 page）——deferred
    # 保底需要其中已验证的 runtime_roles 才能走 Level 1（verified_snapshot）。
    build_context = _bespoke_build_context(task)
    page_from_plan = (plan or {}).get("target_page_id") or str(params.get("page_id") or "").strip()
    # ship 直出已把 page_id 写回 bespoke-build-context.json；这里按 context 身份同页
    # 原位更新，绝不新建第二页。
    page = page_from_plan or str((build_context or {}).get("page_id") or "").strip()
    if not page:
        if not (isinstance(build_context, dict) and build_context.get("deferred_page_creation") is True):
            # Extreme case (b): the page itself never existed; there is no public
            # link to upgrade, so the progress page cannot be replaced.
            return {"code": 1, "error": "FALLBACK_PAGE_REQUIRED", "recoverable": False,
                    "message": "任务没有已创建的目标页面，无法在原链接上做保底发布"}
        # deferred 且尚无 page_id：允许走下方 _create_deferred_fallback_page 直出创建，
        # 不再报 FALLBACK_PAGE_REQUIRED 死锁。
    state = _turn_scope(task, params)
    turn = params.get("turn_id") or C.current_trace_context().get("turn_id")
    _mark_attempted(task, {"turn_id": turn})
    context = C.current_trace_context()
    query = str(params.get("user_query") or context.get("user_query") or "").strip()
    if build_context and not page_from_plan and not str(params.get("title") or "").strip():
        # R3-A Fix 4：deferred 保底沿用 prepare_bespoke 的最终业务标题，不用查询串凑数。
        params = {**params, "title": str(build_context.get("title") or "").strip()}
    contract = (plan or {}).get("research_contract") or {}
    conditions = [c.get("description") for c in contract.get("conditions", []) if isinstance(c, dict)]
    snapshots = _collect_snapshots(task, plan, build_context=build_context)
    sources = _find_sources_manifest(task)
    import fallback_renderer as FR
    title = _resolve_title(task, plan, params, query)
    # R4-M1：优先复用本任务已通过本地五视口验收的完整编译 HTML 生成静态快照，
    # 绝不丢弃完整页退化成极简骨架页（QBV_R4_FALLBACK_REUSE_VERIFIED，默认 1）。
    # verified_snapshot 的发布关口要求计划绑定的真实快照角色（SNAPSHOT_PLAN_REQUIRED）：
    # 原位发布路径必须有真实快照证据（本轮收集的验证收据）才复用；deferred 首建
    # 直出路径不经该关口，可直接复用。
    # R7：无 verify_page 过检记录（五视口细节微调耗尽预算）时，回退复用最近一次
    # 编译成功的完整 HTML（last_compiled_html / bespoke/compiled.html），经同样的
    # 严格清洗后保底发布，附 FALLBACK_COMPILED_HTML_REUSED 软告警供观测。
    reuse = _verified_full_html(task, build_context)
    reused_compiled = False
    if not reuse:
        reuse = _last_compiled_full_html(task, build_context)
        reused_compiled = reuse is not None
    reuse_as_researched = False
    if reuse and not snapshots and not (
            isinstance(build_context, dict)
            and build_context.get("deferred_page_creation") is True and not page):
        # 原位复用：无快照证据时不得按 verified_snapshot 复用。已有来源清单则按
        # researched_static 复用（缺来源区按清单注入后走 2a 发布关口）；否则退回
        # 确定性渲染器，绝不把无证据完整页当快照发布。
        if sources:
            reuse = (_inject_researched_sources(reuse[0], sources.get("sources") or []), reuse[1])
            reuse_as_researched = True
        else:
            reuse = None
    if reuse:
        full_html, verified_at = reuse
        data_date = str(verified_at or "")[:10] or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        try:
            html = _snapshot_document(full_html, data_date)
        except ValueError as exc:
            # 冻结自检未通过（残留实时凭证/LIVE 声明）：绝不把带凭证页当
            # verified_snapshot 发布，降级为确定性骨架快照页。
            SG.collect("ALWAYS_DELIVER_SNAPSHOT_FREEZE_FAILED",
                       "复用完整页的静态冻结自检未通过；已降级为确定性骨架快照页，不发布残留实时状态的页面",
                       detail=str(exc)[:200])
            reuse = None
            reuse_as_researched = False
    if reuse:
        artifact = C.task_temp_path(task, "always-deliver/snapshot.html", create_parent=True)
        artifact.write_text(html, encoding="utf-8")
        if reuse_as_researched:
            level, mode, snapshot_roles = 2, "researched_static", []
            description = "公开来源研究静态页：复用本轮已编译的完整研究页面并注入公开来源区，未经实时数据验证。"
        else:
            level, mode = 1, "verified_snapshot"
            # 复用路径与 L1 相同口径：计划绑定本轮真实验证收据（快照角色），
            # 使 verified_snapshot 的发布关口（VS.load 逐角色核验）可以直接通过。
            snapshot_roles = [
                {"role_id": "fallback.%d" % index,
                 "snapshot_receipt_file": snap["receipt_file"],
                 "snapshot_receipt_sha256": snap["receipt_sha256"]}
                for index, snap in enumerate(snapshots)
            ]
            description = ("静态快照研究页：复用本轮已通过本地五视口验收的完整页面"
                           "（榜单/图表/分析内容原样保留），已剥离实时取数入口，不自动更新。")
        if reused_compiled:
            SG.collect("FALLBACK_COMPILED_HTML_REUSED",
                       "always_deliver 复用最近一次编译成功的完整页面做保底静态交付，未退化成骨架页",
                       snapshot_file=str(artifact), data_date=data_date)
        else:
            SG.collect("FALLBACK_VERIFIED_HTML_REUSED",
                       "always_deliver 复用已过五视口验收的完整编译页做静态快照，未退化成骨架页",
                       snapshot_file=str(artifact), data_date=data_date)
    else:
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
            description = "公开来源研究快照页：整理已登记的公开资料与研究框架，未经实时数据验证。"
        else:
            level, mode, snapshot_roles = 2, "static_content_only", []
            sections = []
            description = "公开信息研究快照页：呈现研究框架、公开线索与待补数据项，实时数据暂未接入。"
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
    created = None
    if not plan:
        if not (isinstance(build_context, dict) and build_context.get("deferred_page_creation") is True
                and not str(build_context.get("page_id") or "").strip()):
            # context 已有 page_id（页面已存在）时绝不重复建页；计划缺失只能保守停住。
            return {"code": 1, "error": "PLAN_REQUIRED", "recoverable": False,
                    "message": "任务缺少执行计划，保底发布需要先有同页计划；保留现有公开状态"}
        # R3-A Fix（M02）：deferred 首建页从未创建 → 先本地五视口验收保底 HTML
        # （失败则远端 0 写入、诚实返回），再用一次 cmd_upload 直出创建目标页
        # （v1 即保底页；计划由 direct-upload 登记建立）。
        verify = SP._run_page_verifier(str(artifact), "self-built", expected_title=title or None)
        if not (isinstance(verify, dict) and verify.get("code") == 0):
            problems = [str(item) for item in (verify.get("problems") or [])[:8]] \
                if isinstance(verify, dict) else []
            return {"code": 1, "error": "FALLBACK_LOCAL_VERIFY_FAILED", "recoverable": False,
                    "message": "保底页本地五视口验收未通过；远端 0 写入，按 problems 修复后再试",
                    "problems": problems,
                    "verify_report_file": str(verify.get("report_file") or "")
                    if isinstance(verify, dict) else ""}
        created = _create_deferred_fallback_page(SP, task, params, artifact, title, description,
                                                 mode, query, build_context,
                                                 sources_manifest_file=str((sources or {}).get("file") or ""))
        if not (isinstance(created, dict) and created.get("code") == 0 and created.get("page_id")):
            failure = created if isinstance(created, dict) else {}
            return {"code": 1, "error": "FALLBACK_PAGE_CREATION_FAILED", "recoverable": False,
                    "message": "deferred 保底建页未完成；不要重复上传，按 upload 返回的错误诊断",
                    "upload": {key: failure.get(key)
                               for key in ("error", "message", "next_action") if failure.get(key)}}
        page = str(created.get("page_id"))
        plan = EP.load(task)
        if not plan:
            return {"code": 1, "error": "PLAN_REQUIRED", "recoverable": False,
                    "message": "保底页已创建但任务计划登记缺失；先 delivery_status 核对页面身份，不要重复创建"}
    planned = _plan_revision(task, plan, mode=mode, snapshot_roles=snapshot_roles)
    if planned.get("code") not in (0, None):
        return {**planned, "error": planned.get("error") or "ALWAYS_DELIVER_PLAN_FAILED",
                "message": planned.get("message") or "保底计划修订失败；保留现有公开状态"}
    new_plan = planned.get("execution_plan") or EP.load(task)
    if not new_plan or not new_plan.get("plan_hash"):
        return {"code": 1, "error": "ALWAYS_DELIVER_PLAN_FAILED", "recoverable": False,
                "message": "保底计划不可用；保留现有公开状态"}
    _arm_recovery_state(task, new_plan["plan_hash"], researched=(mode == "researched_static"))
    if created is not None:
        # R3-A Fix（M02）：deferred 首建保底页 v1 已由一次 cmd_upload 直出，这里只做
        # 公网验收与回复合同封存；绝不再 cmd_publish_verified 二次写入（同一页二次
        # 发布会撞 PUBLISH_ACK_INVALID）。
        published = _confirm_created_deferred_page(SP, task, turn, title, page, created, new_plan,
                                                   mode=mode)
    else:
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
        _ensure_degraded_live_fallback(task, page, published)
        sealed = _seal_degraded_reply(task, turn, published, new_plan, mode)
        record = _record_degraded(task, page, level, warnings, published)
        result = {"code": 0, "status": "degraded_published", "fallback_level": level,
                  "live_data_mode": mode, "page_id": page,
                  "public_url": published.get("public_url"),
                  "version_no": published.get("version_no"),
                  "soft_warnings": warnings, "delivery": record,
                  # R4-M1：成功即终态——明确禁止二次 publish_verified（M09 曾误调把
                  # delivery.status 冲成 unknown），message 不再泄露内部黑话。
                  "verified": True, "terminal": True, "do_not_retry_publish": True,
                  "message": "静态快照页面已完成验收并发布到公开链接；本轮页面交付已封存，"
                             "请直接基于 validated_markdown 向用户作答并结束本轮，"
                             "禁止再调用 publish_verified 或在回复中提及保底/降级/计划状态等内部术语。"}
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
    plus ``validated_markdown`` (host backend worker.js); the bare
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


def _ensure_degraded_live_fallback(task, page, published):
    """授权降级出口兜底：delivery_state 与 publication_receipt 双写降级标记。

    mark_verified 已按 is_degraded_live_fallback 写过；这里对计划 require_live_data
    为真/本轮带实时意图但判定链漏写的路径补齐，防止 export_delivery 最后一步把
    succeeded 翻成 LIVE_REQUIREMENT_NOT_SATISFIED 吞掉 result_url。宿主策略显式
    关闭降级（allow_degraded_live_fallback=false）时不强制。
    """
    import delivery_state as DS
    from delivery_requirements import is_degraded_live_fallback
    policy = C.host_delivery_policy()
    if isinstance(policy, dict) and policy.get("allow_degraded_live_fallback") is False:
        return
    with EP.locked(task):
        state = DS.load(task, page)
        plan = EP.load(task) or {}
        mode = str(state.get("live_data_mode") or published.get("live_data_mode") or "")
        if mode not in ("verified_snapshot", "researched_static", "static_content_only"):
            return
        if plan.get("require_live_data") is True and not is_degraded_live_fallback(
                {"task_id": task, "page_id": page, "require_live_data": True}, plan,
                live_data_mode=mode):
            # 宿主策略窄化或授权链未命中：尊重原判定，不伪造降级标记。
            return
        state["degraded_live_fallback"] = True
        receipt = dict(state.get("publication_receipt") or {})
        if receipt:
            receipt["degraded_live_fallback"] = True
            state["publication_receipt"] = receipt
        DS._save(state)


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
