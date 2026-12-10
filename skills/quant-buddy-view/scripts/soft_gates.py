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
