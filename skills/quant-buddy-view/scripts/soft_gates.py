"""Soft-warning ledger for downgraded gates.

Gates demoted from hard blocking to soft warnings record here instead of
raising. Soft warnings never block a build or a publication; they travel with
command results (``soft_warnings``), into the delivery state and the publish
report so the degraded rate and causes stay observable. Hard gates (security,
credential leakage, LIVE impersonation, blank pages) never use this module.
"""
from __future__ import annotations

import threading

LEDGER_VERSION = "qbv_soft_warnings_v1"

# Registry of every demoted gate. Kept explicit so tests and diagnostics can
# enumerate the downgrade surface; adding a code here is the recorded way to
# demote a gate.
SOFT_WARNING_CODES = frozenset({
    # 中间合同强耦合：计划/合同与面板呈现不一致时降级为子集放行或继续构建。
    "PLAN_SNAPSHOT_PRUNED",              # compose_page: 面板未消费全部计划快照角色，按子集继续
    "RESEARCH_RANKING_SOFT_CONFLICT",    # build_dashboard: 合同排序字段与页面列名不一致，仍构建
    "PRESENTATION_PANEL_MOUNT_AUTOFIXED",  # compose_presentation: 缺失挂载点自动注入/未知挂载剔除
    # 样式与结构规范：允许交付，引导最多一次修复，不再一票否决。
    "PRESENTATION_CSS_PROPERTY_DROPPED",  # compose_presentation: 未知 CSS 属性声明被丢弃
    "PRESENTATION_SUMMARY_MISSING",       # compose_presentation: 缺 data-qb-summary 首屏结论
    "PRESENTATION_METRIC_MISSING",        # compose_presentation: 缺 data-qb-metric 核心指标
    "PRESENTATION_SVG_DROPPED",           # compose_presentation: 内联 <svg> 子树被剥离
    "FINAL_DESCRIPTION_AUTOFILLED",       # page_quality: description 缺失/占位，按正文自动补写
    "DESIGN_ROOT_MISSING",                # dashboard_design_checks: 缺少自建页设计根节点
    "TABLE_FONT_TOO_SMALL",               # dashboard_design_checks: 表格字号低于阈值
    "RANK_BY_FIELD_MISSING",              # dashboard_design_checks: 排名表 rank_by 列名映射偏差
    "RANK_VALUE_MISSING",                 # dashboard_design_checks: 排名表缺少可核验排序数值
    "PAGE_BLOCK_ANCHOR_SOFT",             # page_blocks: blk_* 锚点/标题/用途细节不合格（发布与普通全页更新同口径放行；定点块编辑仍硬校验）
    "PAGE_STYLE_FALLBACK_BASELINE_PASSED",  # static_page: 授权保底发布不带预设样式标记，放行并记录
    "BESPOKE_QUERYGRANT_ENDPOINT_HINT",   # compile_bespoke_page: queryGrant(CONFIG.xxx) 子对象实参缺 endpoint，疑似漏传
    "BESPOKE_PLACEHOLDER_AUTO_INJECTED",  # compile_bespoke_page: 缺失共享壳占位符/图表运行时自动注入（幂等自愈）
    # G3 门禁分级：dashboard_design_checks 风格/结构规范类（线上放行，STRICT_QUALITY_GATE=1 离线仍硬卡）。
    "PRESET_H1_NOT_IN_MAIN",              # 预设样式的主标题不在 main 正文内
    "RANK_PAGE_STACKED_TABLES",           # 排名页堆叠多张全量表
    "RANK_PAGE_PRIMARY_ORDER_MISSING",    # 排名页缺少明确排序的主榜单
    "INTERNAL_FIELD_HEADER",              # 表头暴露内部字段名
    "FACTOR_CONCLUSION_MISSING",          # 因子观察台缺少主结论节点
    "FACTOR_CONCLUSION_NOT_FIRST_SCREEN", # 因子主结论不在首屏
    "FACTOR_CONCLUSION_PLACEHOLDER",      # 因子主结论仍是占位文本
    "FACTOR_NAV_NOT_FIRST_SCREEN",        # 因子导航/分组未整体进入首屏
    "METRIC_DATE_MISSING",                # 实时指标缺少自身数据日期标注
    "FACTOR_CADENCE_MISSING",             # 缺少数据节奏分层声明
    "FULL_WIDTH_CHART_STACK",             # 非折叠 full-width 图表纵向堆叠超限
    "MARKDOWN_RESIDUE",                   # 正文残留 Markdown 格式符
    "TITLE_FONT_TOO_SMALL",               # 主标题字号低于阈值
    "MODULE_TITLE_FONT_TOO_SMALL",        # 模块标题字号低于阈值
    "BODY_FONT_TOO_SMALL",                # 正文字号低于阈值
    # G3 门禁分级：card_visual_contract 视觉风格类（strict 档仍硬卡）。
    "CARD_VISUAL_KIND_MISSING",           # card template 缺显式视觉类型
    "CARD_MANIFEST_VISUAL_KIND_MISSING",  # card manifest 缺 visual_kind
    "CARD_VISUAL_KIND_MISMATCH",          # template 与 manifest 的 visual_kind 不一致
    "CARD_GENERIC_COPY",                  # card template 含通用文案
    "CARD_RAW_OUTPUT_KEY",                # 原始 output key 当可见文案
    "CARD_MARKERS_MISSING",               # 缺主数字/主视觉标记
    "CARD_GENERIC_MINI_METRIC",           # 重复 mini-metric 矩形（通用三指标卡）
    # G3 L1 确定性自动修复。
    "MAX_ROWS_AUTOFIXED",                 # last_column_full 截断后按 2 倍封顶自动扩限重读
    "SAFE_WRAP_CSS_INJECTED",             # 注入安全折行兜底 CSS
    "DELIVERY_FOOTNOTE_AUTOFILLED",       # 自动补齐观察日/免责声明交付脚注
    "RECEIPTS_AUTO_ASSEMBLED",            # G4: 按当前计划与本轮收据自动装配核验收据路径
    "FALLBACK_RECOVERY_RENDERED",         # 0.8.47: 保底恢复页面渲染（标题/面板业务化+语义格式化），供验收区分保底页与常规页
    "BESPOKE_DEFERRED_PAGE_CREATION",     # R3-A: 新建页不再上传进度页；ship_bespoke 本地验通后一次直出 v1
    "QBS_SUBRECEIPT_REUSED_OFFLINE",      # R3-A M7: 同任务同合同公式验证子收据离线复用（0 网络请求、0 重复 RU）
    "TASK_LEDGER_AUDIT_MATERIALIZED",     # R4-M1: audit.json 缺失时由 QBS task-ledger 自动物化真实台账审计
    "FALLBACK_VERIFIED_HTML_REUSED",      # R4-M1: always_deliver 复用已过五视口验收的完整编译页做静态快照（不退化成骨架页）
    "FALLBACK_COMPILED_HTML_REUSED",      # R7: always_deliver 复用最近一次编译成功的完整页（未过五视口）做保底静态交付
    "ALWAYS_DELIVER_SNAPSHOT_FREEZE_FAILED",  # R5: 复用完整页冻结自检未通过（残留实时凭证/LIVE 声明），降级为确定性骨架快照页
})

_local = threading.local()


def _entries():
    values = getattr(_local, "entries", None)
    if values is None:
        values = []
        _local.entries = values
    return values


def collect(code, message, **details):
    """Record one soft warning. Unknown codes raise: demotion must be explicit."""
    if code not in SOFT_WARNING_CODES:
        raise ValueError("UNREGISTERED_SOFT_WARNING_CODE: %s" % code)
    entry = {"code": code, "message": str(message or "")}
    entry.update({key: value for key, value in details.items() if value is not None})
    _entries().append(entry)
    return entry


def drain():
    """Return and clear the current warnings collected in this call."""
    entries = _entries()
    _local.entries = []
    return entries


def attach(result):
    """Attach ``soft_warnings`` to a command result when any were collected."""
    warnings = drain()
    if isinstance(result, dict) and warnings:
        existing = result.get("soft_warnings")
        merged = list(existing) if isinstance(existing, list) else []
        merged.extend(warnings)
        result["soft_warnings"] = merged
    return result


def gate_telemetry_event(code, *, stage, level, wasted_turns=None, recovered_by=None, user_got_page=None):
    """G5 埋点接口（预留）：统一上报一次门禁命中的结构化观测事件。

    事件与 soft_warnings 共用本地账本通道，但带 ``type="gate_telemetry"`` 标记，
    供后续 Shadow 准入与周度看板聚合；未登记码直接拒绝，防止打地鼠式扩表。
    现阶段只落账，不改变任何门禁行为。"""
    if code not in SOFT_WARNING_CODES:
        raise ValueError("UNREGISTERED_SOFT_WARNING_CODE: %s" % code)
    if level not in ("L0", "L1", "L2"):
        raise ValueError("GATE_LEVEL_INVALID: %s" % level)
    entry = {"type": "gate_telemetry", "gate_code": code, "stage": str(stage or ""),
             "level": level, "wasted_turns": wasted_turns,
             "recovered_by": str(recovered_by) if recovered_by else None,
             "user_got_page": user_got_page}
    entry = {key: value for key, value in entry.items() if value is not None}
    _entries().append(entry)
    return entry
