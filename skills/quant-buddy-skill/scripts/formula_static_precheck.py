# -*- coding: utf-8 -*-
"""QBS-2：runMultiFormulaBatchStream 公式静态预检（0 RU 省废跑 + 质量告警）。

L0 前置拦截（不联网、0 RU）：
  use_minute_data=true 时，公式直接引用已知盘中不随分钟刷新的字段
  （presets/high_freq_fields.json 中 intraday_minute_refresh=false）
  且未被 缺失填充/缺失填零/昨天 等跨日对齐算子包裹 → 直接返回
  code=1, error=INTRADAY_T1_FIELD_UNFILLED，附改写示例；
  skip_static_precheck=true 显式放行。

L1 质量告警（不阻断执行，注入返回结果 formula_quality_warnings）：
  1. 稀疏财务子项裸相加（未包 缺失填充(..., 0)）→ NaN 传播误杀白马股告警；
  2. 盘中累计成交额伪量比提醒（全市场每日成交额 / 平均("全市场每日成交额", N)
     未做盘中已交易分钟归一化，如 240 / ...）。

字段判定全部来自 presets/high_freq_fields.json（canonical_name 核实自本仓
presets 目录），算子名核实自 presets/functions.yaml。
"""

import json
import os
import re

CATALOG_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), os.pardir, "presets", "high_freq_fields.json"
)

# 跨日对齐 / 缺失填充算子（presets/functions.yaml 已收录的真实算子名）
_WRAP_OPERATORS = (
    "缺失填充", "缺失填零", "缺失补全", "按财报期缺失填零", "零值填充",
    "昨天", "前天", "前几天", "延迟",
)

_QUOTED_REF_RE = re.compile(r'"([^"]+)"')

_catalog_cache = None


def _load_catalog():
    global _catalog_cache
    if _catalog_cache is not None:
        return _catalog_cache
    try:
        with open(CATALOG_PATH, "r", encoding="utf-8") as handle:
            doc = json.load(handle)
    except Exception:
        doc = {}
    t1_fields = {}
    sparse_fields = {}
    amount_field = None
    for record in doc.get("fields") or []:
        if not isinstance(record, dict):
            continue
        name = str(record.get("canonical_name") or "").strip()
        if not name:
            continue
        if not record.get("intraday_minute_refresh", False):
            t1_fields[name] = record
        if record.get("sparse_nullable"):
            sparse_fields[name] = record
        if name == "全市场每日成交额":
            amount_field = name
    _catalog_cache = {
        "t1_fields": t1_fields,
        "sparse_fields": sparse_fields,
        "amount_field": amount_field or "全市场每日成交额",
    }
    return _catalog_cache


def _iter_field_occurrences(formula):
    """产出 (start, end, field_name)，覆盖所有 "字段" 引用。"""
    for match in _QUOTED_REF_RE.finditer(formula):
        yield match.start(), match.end(), match.group(1)


def _is_wrapped_by_operator(formula, pos):
    """判断 formula[pos] 处的引号引用是否被跨日对齐算子包裹。

    从引用位置向前做括号深度回溯：每一层未闭合的 "("，看它前面紧邻的
    标识符是否是跨日对齐算子；任一层命中即视为已包裹（支持
    缺失填充("字段")、缺失填充(平均("字段",5)) 两种形态）。
    """
    i = pos - 1
    depth = 0
    while i >= 0:
        ch = formula[i]
        if ch == ")":
            depth += 1
        elif ch == "(":
            if depth == 0:
                # 找到一层未闭合的括号，检查括号前的算子名
                j = i - 1
                while j >= 0 and (formula[j].isspace() or formula[j] in "+-*/,&，"):
                    j -= 1
                end = j + 1
                while j >= 0 and (formula[j].isalnum() or formula[j] == "_"):
                    j -= 1
                token = formula[j + 1:end]
                for op in _WRAP_OPERATORS:
                    if token.endswith(op):
                        return True
            else:
                depth -= 1
        i -= 1
    return False


def _opener_context(formula, start, width=6):
    return formula[max(0, start - width):start]


def _rewrite_with_fill(formula, start, end, field, fill_value=None):
    """把 formula[start:end] 处的 "字段" 原位包成 缺失填充("字段"[, 0])。"""
    wrapped = f'缺失填充("{field}", 0)' if fill_value is not None else f'缺失填充("{field}")'
    return formula[:start] + wrapped + formula[end:]


def check_intraday_t1_alignment(formulas):
    """L0：盘中公式引用 T-1 字段且未包裹跨日对齐算子 → 返回待拦截明细。"""
    catalog = _load_catalog()
    t1_fields = catalog["t1_fields"]
    violations = []
    for formula in formulas or []:
        if not isinstance(formula, str):
            continue
        for start, end, field in _iter_field_occurrences(formula):
            record = t1_fields.get(field.strip())
            if record is None:
                continue
            if _is_wrapped_by_operator(formula, start):
                continue
            violations.append({
                "formula": formula,
                "field": field,
                "suggested_rewrite": _rewrite_with_fill(formula, start, end, field.strip()),
                "intraday_minute_refresh": False,
            })
    return violations


_SPARSE_ADD_PAIR_RE = re.compile(r'"([^"]+)"((?:\s*\+\s*"[^"]+")+)')


def check_sparse_addition(formulas):
    """L1-1：多个可空财务子项裸相加且未包 缺失填充(..., 0)。"""
    catalog = _load_catalog()
    sparse_fields = catalog["sparse_fields"]
    warnings = []
    for formula in formulas or []:
        if not isinstance(formula, str):
            continue
        for match in _SPARSE_ADD_PAIR_RE.finditer(formula):
            # 收集本加法链中各引用的绝对位置（首个引用 + 后续 "+ 引用" 序列）
            spans = [(match.start(1), match.group(1).strip())]
            base = match.start(2)
            for inner in _QUOTED_REF_RE.finditer(match.group(2)):
                spans.append((base + inner.start(), inner.group(1).strip()))
            unwrapped_sparse = []
            for pos, name in spans:
                if name not in sparse_fields:
                    continue
                if _is_wrapped_by_operator(formula, pos):
                    continue
                if name not in unwrapped_sparse:
                    unwrapped_sparse.append(name)
            if len(unwrapped_sparse) >= 2:
                fix = " + ".join(f'缺失填充("{n}", 0)' for n in unwrapped_sparse)
                warnings.append({
                    "code": "SPARSE_FINANCIAL_ADDITION",
                    "formula": formula,
                    "unwrapped_fields": unwrapped_sparse,
                    "message": (
                        "稀疏财务子项（大量公司该报告期为空）裸相加会让 NaN 传播到整条公式，"
                        "把无缺失的公司一起误杀。请把每个子项包成 缺失填充(\"字段\", 0) 再相加。"
                    ),
                    "suggested_rewrite": fix,
                })
    return warnings


_AMOUNT_RATIO_RE = re.compile(
    r'"全市场每日成交额"\s*/\s*平均\(\s*"全市场每日成交额"\s*[,，]'
)


def check_intraday_amount_ratio(formulas, use_minute_data=False):
    """L1-2：盘中累计成交额 / 历史均值 未做盘中已交易分钟归一化。"""
    if not use_minute_data:
        return []
    warnings = []
    for formula in formulas or []:
        if not isinstance(formula, str):
            continue
        if _AMOUNT_RATIO_RE.search(formula) and "240" not in formula:
            warnings.append({
                "code": "INTRADAY_AMOUNT_RATIO_NOT_NORMALIZED",
                "formula": formula,
                "message": (
                    "use_minute_data=true 时「全市场每日成交额」是当日盘中累计值，"
                    "直接除以 平均(\"全市场每日成交额\", N) 会得到被交易时长稀释的伪量比。"
                    "盘中请做已交易分钟归一化，例如："
                    "240 * \"全市场每日成交额\" / 平均(\"全市场每日成交额\", N)"
                    "（240 为全天交易分钟数，可按实际已开盘分钟调整）。"
                ),
            })
    return warnings


def run_static_precheck(params):
    """入口：返回 {"block": {...}|None, "warnings": [...]}。"""
    params = params if isinstance(params, dict) else {}
    if params.get("skip_static_precheck"):
        return {"block": None, "warnings": []}
    formulas = params.get("formulas")
    if not isinstance(formulas, list):
        return {"block": None, "warnings": []}
    formulas = [f for f in formulas if isinstance(f, str)]
    use_minute_data = bool(params.get("use_minute_data", False))

    warnings = []
    warnings.extend(check_sparse_addition(formulas))
    warnings.extend(check_intraday_amount_ratio(formulas, use_minute_data=use_minute_data))

    block = None
    if use_minute_data:
        violations = check_intraday_t1_alignment(formulas)
        if violations:
            block = {
                "code": 1,
                "success": False,
                "error": "INTRADAY_T1_FIELD_UNFILLED",
                "ru_spent": 0,
                "message": (
                    "use_minute_data=true 时以下字段盘中停在 T-1 日/报告期，直接参与分钟公式会造成跨日错配废跑"
                    "（本次已在本地拦截，未产生任何 RU）。请用 缺失填充(\"字段名\") 包裹后重试，"
                    "确认确需原样执行可传 skip_static_precheck: true 显式放行。"
                ),
                "violations": [
                    {
                        "field": v["field"],
                        "formula": v["formula"],
                        "suggested_rewrite": v["suggested_rewrite"],
                    }
                    for v in violations
                ],
            }
    return {"block": block, "warnings": warnings}


def attach_quality_warnings(payload, warnings):
    """把 L1 告警注入成功返回信封（Additive-Only，不破坏既有字段）。"""
    if not warnings or not isinstance(payload, dict):
        return payload
    new_payload = dict(payload)
    existing = new_payload.get("formula_quality_warnings")
    merged = list(existing) if isinstance(existing, list) else []
    merged.extend(warnings)
    new_payload["formula_quality_warnings"] = merged
    return new_payload
