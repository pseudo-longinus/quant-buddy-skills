#!/usr/bin/env python3
"""公式 DSL 确定性预纠错（纯本地，无网络 / 无 LLM，<5ms）。

背景：盘中快速选股实测（4 条线上日志）显示 Agent 高频写错自定义 DSL，
触发服务端 INVALID_FORMULA / INTRADAY_T1_FIELD_UNFILLED 报错并整批重跑，
单题耗时被拖到 60s–177s。本模块在 call.py 发起远端请求前做确定性修复与预检。

规则来源（只读对照，不修改）：
  - quant-buddy-skill/presets/functions.yaml   （真实函数名：平均/最大/最小/求和/标准差/延迟/diff/dea/ema/macd/取前/板块/缺失填充/缺失填零/涨跌幅）
  - quant-buddy-skill/presets/data_catalog.yaml（T-1 估值字段名以 〔估值数据〕 结尾）
  - quant-buddy-skill/workflows/intraday-quick-screener.md（盘中硬约束）

透明性：发生自动纠错时向 stderr 打一行日志，绝不污染 stdout JSON。
"""

import re
import sys

LOG_PREFIX = "[formula_normalizer]"

# ── 函数别名 → 真实函数名（严格对照 presets/functions.yaml）──────────
# 仅替换"函数调用位置 alias("，绝不修改字符串字面量内部。
# 键为大小写敏感的误写形式；值必须能在 functions.yaml 中找到。
FUNCTION_ALIASES = {
    # 统计计算
    "均线": "平均",
    "移动平均": "平均",
    "MA": "平均",
    "SMA": "平均",
    "最大值": "最大",
    "MAX": "最大",
    "最小值": "最小",
    "MIN": "最小",
    "SUM": "求和",
    "STD": "标准差",
    # 时间位移
    "REF": "延迟",
    "前值": "延迟",
    # 技术指标（真实函数名为小写）
    "EMA": "ema",
    "MACD": "macd",
    "DIFF": "diff",
    "DEA": "dea",
}

_ASCII_ALIASES = {k: v for k, v in FUNCTION_ALIASES.items() if k.isascii()}
_CJK_ALIASES = {k: v for k, v in FUNCTION_ALIASES.items() if not k.isascii()}

# 别名调用点正则：名字后紧跟可选空白和 "("，且名字前面不是标识符字符
# （ASCII 别名要求前缀非 [A-Za-z0-9_]；中文别名要求前缀非中英文标识符字符，
#  避免把 "五日均线(" 这类更长标识符误拆）。
def _alias_patterns():
    pats = []
    for alias, real in _ASCII_ALIASES.items():
        pats.append((re.compile(r"(?<![A-Za-z0-9_])" + re.escape(alias) + r"(\s*)\("), real, alias))
    for alias, real in _CJK_ALIASES.items():
        pats.append((re.compile(r"(?<![A-Za-z0-9_\u4e00-\u9fff])" + re.escape(alias) + r"(\s*)\("), real, alias))
    return pats


_ALIAS_PATTERNS = _alias_patterns()

# ── T-1 字段（盘中 use_minute_data=true 时必须包裹 缺失填充(...)）──────
# data_catalog.yaml 中估值/情绪类字段统一以 〔估值数据〕 结尾（含市盈率/市净率/
# 流通市值/总市值/股息率/换手率等），用后缀通配即可覆盖全部精确字段名；
# 股本字段见 workflows/intraday-quick-screener.md 已核验片段。
T1_FIELD_SUFFIX = "〔估值数据〕"

_BARE_RETURN_FIELD = "全市场每日回报率"
_RETURN_REPLACEMENT = '涨跌幅("全市场每日收盘价")'

# ── 板块参数名修正 ────────────────────────────────────────────
_SECTOR_QUOTED_RE = re.compile(
    r"(?<![A-Za-z0-9_\u4e00-\u9fff])板块\s*\(\s*(\"[^\"]*\"|'[^']*')(?:\s*,\s*(\"[^\"]*\"|'[^']*'))*\s*\)"
)
_SECTOR_RENAME_MAP = {"万得A股": "万得全A"}

# ── 客户端预检 ────────────────────────────────────────────────
_COMPARE_OPS = (">=", "<=", "==", "!=", ">", "<")
_QUOTED_CMP_RE = re.compile(r"\"([^\"]*)\"|'([^']*)'")
_OUTPUT_CALL_RE = re.compile(r"(?<![A-Za-z0-9_\u4e00-\u9fff])输出\s*\(")


def _split_segments(text):
    """按双/单引号切成 (片段, 是否字符串字面量) 列表。引号成对出现即认为闭合。"""
    segments = []
    buf = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in ("\"", "'"):
            end = text.find(ch, i + 1)
            if end == -1:  # 未闭合引号：按普通文本处理，交由服务端报错
                buf.append(ch)
                i += 1
                continue
            if buf:
                segments.append(("".join(buf), False))
                buf = []
            segments.append((text[i:end + 1], True))
            i = end + 1
        else:
            buf.append(ch)
            i += 1
    if buf:
        segments.append(("".join(buf), False))
    return segments


def _apply_alias_fixes(code):
    """对代码段（字符串外）做函数别名纠正，返回 (新文本, 修复说明列表)。"""
    repairs = []
    out = code
    for pat, real, alias in _ALIAS_PATTERNS:
        def _sub(m, real=real, alias=alias):
            repairs.append(f"{alias}( → {real}(")
            return real + m.group(1) + "("
        out = pat.sub(_sub, out)
    return out, repairs


def _object_to_assignment(item):
    """formulas 元素为 dict 时转成 'name = expr' 赋值字符串。

    实测线上错误：{"name":"全A池","expression":"..."} 被旧逻辑丢掉 name，
    服务端报 INVALID_FORMULA: formulas[0] 缺少赋值。
    返回 (公式字符串 或 None, 修复说明 或 None)。
    """
    if not isinstance(item, dict):
        return None, None
    expr = item.get("formula") or item.get("expression") or item.get("value") or ""
    if not isinstance(expr, str) or not expr.strip():
        return None, None
    expr = expr.strip()
    name = item.get("name") or item.get("var") or item.get("key")
    if not (isinstance(name, str) and name.strip()):
        # 无名字：退回旧行为，仅抽取表达式
        return expr, None
    name = name.strip()
    if re.match(re.escape(name) + r"\s*=", expr):
        return expr, None  # 已含赋值，不重复拼接
    return f"{name} = {expr}", f"对象转赋值: {name} = ..."


def repair_formula_text(text, use_minute_data=False):
    """对单条公式字符串做全部确定性修复。

    返回 (修复后文本, 修复说明列表)。合法公式零改动。
    """
    if not isinstance(text, str) or not text.strip():
        return text, []
    repairs = []
    out = text

    # 1) 函数别名纠正 + 全角逗号归一（均在字符串外）——按段处理
    segments = _split_segments(out)
    new_segments = []
    for seg, is_str in segments:
        if is_str:
            new_segments.append([seg, True])
            continue
        fixed, fixes = _apply_alias_fixes(seg)
        if "，" in fixed:
            fixed = fixed.replace("，", ",")
            fixes.append("全角逗号，→,")
        if fixes:
            repairs.extend(fixes)
        new_segments.append([fixed, False])
    segments = [(seg, is_str) for seg, is_str in new_segments]

    # 2) 板块(...) 参数去引号 + 板块名纠错
    joined = "".join(seg for seg, _ in segments)

    def _in_string(pos):
        # pos 前（不含 pos）双引号出现次数为奇数 → 位于字符串内
        return joined.count("\"", 0, pos) % 2 == 1

    def _strip_sector_quotes(m):
        return m.group(0).replace("\"", "").replace("'", "")

    new_joined = []
    last = 0
    for m in _SECTOR_QUOTED_RE.finditer(joined):
        if _in_string(m.start()):
            continue
        repairs.append("板块(\"...\") → 板块(...)")
        new_joined.append(joined[last:m.start()])
        new_joined.append(_strip_sector_quotes(m))
        last = m.end()
    new_joined.append(joined[last:])
    out = "".join(new_joined)
    for wrong, right in _SECTOR_RENAME_MAP.items():
        if f"板块({wrong})" in out:
            out = out.replace(f"板块({wrong})", f"板块({right})")
            repairs.append(f"板块({wrong}) → 板块({right})")

    # 3) 盘中 T-1 字段处理（仅 use_minute_data=true）
    if use_minute_data:
        # 3a) 裸用/填充用的 "全市场每日回报率" → 涨跌幅("全市场每日收盘价")
        wrapped_ret = f"缺失填充(\"{_BARE_RETURN_FIELD}\")"
        if wrapped_ret in out:
            out = out.replace(wrapped_ret, _RETURN_REPLACEMENT)
            repairs.append(f"缺失填充(\"{_BARE_RETURN_FIELD}\") → {_RETURN_REPLACEMENT}")
        if f"\"{_BARE_RETURN_FIELD}\"" in out:
            out = out.replace(f"\"{_BARE_RETURN_FIELD}\"", _RETURN_REPLACEMENT)
            repairs.append(f"裸 \"{_BARE_RETURN_FIELD}\" → {_RETURN_REPLACEMENT}")

        # 3b) T-1 估值/股本字段自动包裹 缺失填充(...)
        #     已被 缺失填充(...)/缺失填零(...) 直接包裹的不重复包裹
        segments = _split_segments(out)
        rebuilt = []
        for idx, (seg, is_str) in enumerate(segments):
            if (
                is_str
                and T1_FIELD_SUFFIX in seg
                and not (
                    idx > 0
                    and not segments[idx - 1][1]
                    and re.search(r"(缺失填充|缺失填零)\s*\($", segments[idx - 1][0].rstrip())
                )
            ):
                field = seg[1:-1] if len(seg) >= 2 and seg[0] == seg[-1] and seg[0] in ("\"", "'") else seg
                rebuilt.append(("缺失填充(" + seg + ")", False))
                repairs.append(f"T-1 字段 {field} 自动包裹 缺失填充(...)")
            else:
                rebuilt.append((seg, is_str))
        out = "".join(seg for seg, _ in rebuilt)

    return out, repairs


def client_validation_error(text):
    """客户端确定性预检：命中明显错误返回提示串，否则 None（不发无效远端请求）。"""
    if not isinstance(text, str):
        return None
    segments = _split_segments(text)
    for seg, is_str in segments:
        if not is_str:
            continue
        content = seg[1:-1] if len(seg) >= 2 else seg
        if T1_FIELD_SUFFIX in content:
            continue
        if any(op in content for op in _COMPARE_OPS):
            return (
                f"公式中比较表达式被包进了引号：{seg}。"
                "比较符（>/</>=/<=/==/!=）必须写在引号外，"
                "例如错误 \"DIF>DEA\" 应改为 diff(\"全市场每日收盘价\")>dea(\"全市场每日收盘价\")；"
                "若是筛选条件请直接写 (\"字段\">=数值) 并用 * 相乘拼接，"
                "TopN 截断用 取前(\"变量\",N,从大到小) 后再 readData(mode:\"last_column_full\")。"
            )
    if _OUTPUT_CALL_RE.search("".join(seg for seg, is_str in segments if not is_str)):
        return (
            "公式中不存在 输出(...) 函数。请改用 取前(\"变量\",N,从大到小) 生成 TopN 变量，"
            "再调用 readData 传 {\"ids\":[<该变量 data_id>],\"mode\":\"last_column_full\"} 读取结果。"
        )
    return None


_ASSIGN_LHS_RE = re.compile(r"^\s*([A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff]*)\s*=(?!=)")


def _extract_lhs_var(text):
    """提取赋值公式左值变量名（如 '流通市值 = ...' → '流通市值'）。"""
    if not isinstance(text, str):
        return None
    m = _ASSIGN_LHS_RE.match(text)
    return m.group(1) if m else None


def _quote_prior_vars(text, defined_vars):
    """将公式右值中裸引用的同批前序自定义变量自动包裹双引号。

    实测 Q5 错误：前序定义了 流通市值=... / 涨幅=...，后续公式写 (流通市值<=100)*(涨幅>0.03)
    漏加双引号导致 refactorExpression 报错。
    约束：
    - 仅作用于 '=' 右侧（绝不改左值）
    - 仅作用于字符串字面量外部（不重复包裹已加引号的 "流通市值"）
    - 不匹配函数调用（后紧跟 '('）或更长标识符子串
    """
    if not defined_vars or not isinstance(text, str):
        return text, []
    m = _ASSIGN_LHS_RE.match(text)
    if m:
        prefix, rhs = text[:m.end()], text[m.end():]
    else:
        prefix, rhs = "", text

    ordered = sorted(defined_vars, key=len, reverse=True)
    pats = [
        (
            re.compile(
                r"(?<![A-Za-z0-9_\u4e00-\u9fff])"
                + re.escape(v)
                + r"(?![A-Za-z0-9_\u4e00-\u9fff])(?!\s*\()"
            ),
            v,
        )
        for v in ordered
    ]

    segments = _split_segments(rhs)
    repairs = []
    rebuilt = []
    for seg, is_str in segments:
        if is_str:
            rebuilt.append(seg)
            continue
        cur = seg
        # 对同一段按顺序替换，但用局部 _split_segments 避免后续短变量命中已加引号的长变量
        for pat, var_name in pats:
            sub_segs = _split_segments(cur)
            sub_out = []
            for s, s_is_str in sub_segs:
                if s_is_str:
                    sub_out.append(s)
                    continue
                def _wrap(match, vn=var_name):
                    repairs.append(f"前序变量补引号: {vn} → \"{vn}\"")
                    return f"\"{vn}\""
                sub_out.append(pat.sub(_wrap, s))
            cur = "".join(sub_out)
        rebuilt.append(cur)
    return prefix + "".join(rebuilt), repairs


def _rewrite_renamed_refs(text, rename_map):
    """将后续公式右值中对已改名变量的引用替换为新名（保留 缺失填零/缺失填充 内的系统原字段）。"""
    if not rename_map or not isinstance(text, str):
        return text, []
    m = _ASSIGN_LHS_RE.match(text)
    prefix, rhs = (text[:m.end()], text[m.end():]) if m else ("", text)
    segments = _split_segments(rhs)
    repairs = []
    rebuilt = []
    for idx, (seg, is_str) in enumerate(segments):
        if is_str and len(seg) >= 2 and seg[0] == '"' and seg[-1] == '"':
            inner = seg[1:-1]
            if inner in rename_map:
                # 若紧跟在 缺失填零( 或 缺失填充( 之后，属于引用系统原字段，保留原名
                prev_is_fill = (
                    idx > 0
                    and not segments[idx - 1][1]
                    and bool(re.search(r"(缺失填零|缺失填充)\s*\($", segments[idx - 1][0].rstrip()))
                )
                if not prev_is_fill:
                    new_name = rename_map[inner]
                    rebuilt.append(f'"{new_name}"')
                    repairs.append(f'同步引用重名变量: "{inner}" → "{new_name}"')
                    continue
        rebuilt.append(seg)
    return prefix + "".join(rebuilt), repairs


def _fix_self_collision_lhs(text, defined_vars):
    """检测左值变量名与右值引用的系统内置字段重名（如 非ST股 = ... 缺失填零("非ST股")），
    避免服务端自引用死循环报 WORKER_FATAL。返回 (新公式, 原名或None, 新名或None, 修复说明列表)。"""
    lhs = _extract_lhs_var(text)
    if not lhs or lhs in defined_vars:
        return text, None, None, []
    m = _ASSIGN_LHS_RE.match(text)
    if not m:
        return text, None, None, []
    rhs = text[m.end():]
    if f'"{lhs}"' not in rhs:
        return text, None, None, []
    new_lhs = f"{lhs}_筛选"
    while new_lhs in defined_vars:
        new_lhs += "_1"
    # 替换左值名称（保留原有等号及空白风格）
    new_prefix = re.sub(r"^(\s*)" + re.escape(lhs), r"\1" + new_lhs, text[:m.end()], count=1)
    return new_prefix + rhs, lhs, new_lhs, [f"左值与系统字段重名防死循环: {lhs} → {new_lhs}"]


def normalize_formula_params(params):
    """就地规整 runMultiFormulaBatchStream 的 params。

    - formulas 元素为 dict 时转赋值字符串（保留 name）
    - 逐条公式做确定性修复（含自引用重名左值自动改名、同批前序自定义变量自动补双引号），修复说明打一行 stderr 日志
    - 命中客户端预检时写入 __client_validation_error__（由 call.py 立即拦截）
    返回修复说明列表（便于测试与上层复用）。
    """
    if not isinstance(params, dict):
        return []
    formulas = params.get("formulas")
    if not isinstance(formulas, list) or not formulas:
        return []
    use_minute = bool(params.get("use_minute_data"))
    new_formulas = []
    all_repairs = []
    defined_vars = set()
    rename_map = {}
    for idx, item in enumerate(formulas):
        if isinstance(item, dict):
            converted, note = _object_to_assignment(item)
            if converted is None:
                continue  # 抽取不出公式，保持原样交由 _abort_on_run_multi_formula_missing_params 报错
            if note:
                all_repairs.append(f"f{idx}: {note}")
            item = converted
        if not isinstance(item, str):
            new_formulas.append(item)
            continue
        fixed, repairs = repair_formula_text(item, use_minute_data=use_minute)
        for r in repairs:
            all_repairs.append(f"f{idx}: {r}")
        if defined_vars or rename_map:
            fixed, var_repairs = _quote_prior_vars(fixed, defined_vars | set(rename_map.keys()))
            for r in var_repairs:
                all_repairs.append(f"f{idx}: {r}")
        if rename_map:
            fixed, ref_repairs = _rewrite_renamed_refs(fixed, rename_map)
            for r in ref_repairs:
                all_repairs.append(f"f{idx}: {r}")
        fixed, old_lhs, new_lhs, col_repairs = _fix_self_collision_lhs(fixed, defined_vars)
        for r in col_repairs:
            all_repairs.append(f"f{idx}: {r}")
        if old_lhs and new_lhs:
            rename_map[old_lhs] = new_lhs
        err = client_validation_error(fixed)
        if err:
            params["__client_validation_error__"] = f"formulas[{idx}] {err}"
            new_formulas.append(fixed)
            # 预检命中即停：不再发送无效远端请求
            params["formulas"] = new_formulas
            _log_repairs(all_repairs)
            return all_repairs
        lhs = _extract_lhs_var(fixed)
        if lhs:
            defined_vars.add(lhs)
        new_formulas.append(fixed)
    params["formulas"] = new_formulas
    _log_repairs(all_repairs)
    return all_repairs


def _log_repairs(repairs):
    if repairs:
        try:
            sys.stderr.write(f"{LOG_PREFIX} auto-repaired: " + "; ".join(repairs) + "\n")
            sys.stderr.flush()
        except Exception:
            pass
