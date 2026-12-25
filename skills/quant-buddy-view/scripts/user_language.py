# -*- coding: utf-8 -*-
"""QBV R4-M1 (H2)：异常/快照场景的统一用户语言模板。

给交付链路（validate_agent_reply / export_delivery / bespoke_workflow 等）
提供面向用户的中文话术，覆盖四类常见异常与快照场景：

- ``intraday_not_refreshed``：盘中数据暂未刷新；
- ``market_close_static``：收盘后静态口径；
- ``screen_zero_results``：选股 0 结果；
- ``fields_missing``：部分字段缺失。

**严禁**在模板中出现任何工程词（降级 / 保底 / partial / fallback / degraded /
兜底 / 占位 / 重试 / 内部错误码等）。``assert_user_friendly`` 供测试与调用方
自检，模板文本变更时立刻暴露违禁词。
"""


_FORBIDDEN_WORDS = (
    "降级", "保底", "fallback", "degraded", "partial",
    "兜底", "占位", "placeholder", "retry", "重试", "内部错误",
    "error_code", "ERROR", "snapshot_mode", "live_data_mode",
    # R4-M1（M09）：工具回执黑话渗入用户回复的高频短语，显式列出便于精准替换。
    "保底页", "保底页面", "保底降级", "降级交付", "计划状态被锁", "兜底页", "静态保底",
)

# R4-M1：黑话 → 面向用户业务表达的替换表（friendly() 按短语长度降序应用）。
_FRIENDLY_REPLACEMENTS = {
    "保底页面": "研究快照页面",
    "保底降级": "静态快照交付",
    "降级交付": "静态快照交付",
    "计划状态被锁": "页面交付状态已确认",
    "静态保底": "静态快照",
    "保底页": "研究快照页",
    "兜底页": "研究快照页",
}

_TEMPLATES = {
    "intraday_not_refreshed": (
        "当前处于交易时段，页面已按最新可得的行情数据展示；部分数据源尚未刷新到"
        "最新时点，请以页面标注的数据日期为准。"
    ),
    "market_close_static": (
        "本页为收盘后静态口径：数据截至最近一个完整交易日（{data_date}），"
        "打开页面即可查看，当日盘中变化不会自动体现在本页。"
    ),
    "screen_zero_results": (
        "按当前筛选条件，本轮没有符合条件的标的：不代表数据缺失，"
        "而是市场当日确无同时满足全部条件的股票。可放宽部分条件后再试。"
    ),
    "fields_missing": (
        "以下指标本轮暂缺：{fields}。其余指标均已按来源实际日期展示；"
        "缺失通常源于该字段当日尚未更新，不代表页面数据不可用。"
    ),
}


def available_scenes():
    return sorted(_TEMPLATES)


def notice(scene, **context):
    """Return the user-facing notice for a scene; unknown scenes raise ValueError."""
    try:
        template = _TEMPLATES[scene]
    except KeyError:
        raise ValueError(f"unknown user-language scene: {scene}") from None
    text = template
    for key, value in context.items():
        placeholder = "{" + key + "}"
        if placeholder in text:
            text = text.replace(placeholder, str(value if value is not None else "—"))
    return text


def assert_user_friendly(text):
    """Return a list of forbidden engineering words found in ``text`` (empty = clean)."""
    value = str(text or "")
    return [word for word in _FORBIDDEN_WORDS if word in value]


def friendly(text):
    """Replace internal fallback jargon with user-facing wording (longest phrase first)."""
    value = str(text or "")
    for phrase in sorted(_FRIENDLY_REPLACEMENTS, key=len, reverse=True):
        value = value.replace(phrase, _FRIENDLY_REPLACEMENTS[phrase])
    return value


def all_templates_user_friendly():
    """Self-check every template; returns {scene: [forbidden words]} (values empty = clean)."""
    return {scene: assert_user_friendly(text) for scene, text in _TEMPLATES.items()}
