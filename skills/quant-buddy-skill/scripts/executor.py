#!/usr/bin/env python3
r"""
观照量化投研 Skill 执行器

Usage:
    python scripts/executor.py <tool_name> @<params_file.json>   # 推荐，跨平台安全
    python scripts/executor.py <tool_name> '<json_params>'       # 仅 bash/zsh，不含中文时可用

PowerShell（Windows）— 必须用 @file 传参，中文字符在命令行参数中会被 GBK codepage 截断：
    # Step 1: 写参数文件
    echo '{"query": "均线金叉回测", "top_k": 3}' > /tmp/p.json

    # Step 2: 调用（结果直接打印到终端，不要再管道到文件）
    python scripts/executor.py searchSimilarCases @/tmp/p.json

    # ❌ 禁止：以下两种方式均在 Windows 中文环境下必然失败
    # python scripts\executor.py searchFunctions '{"query": "回测"}'   # 中文 GBK 截断
    # echo '...' | python scripts\executor.py searchFunctions          # GBK 管道

bash/zsh:
    python scripts/executor.py searchFunctions '{"query": "回测", "top_k": 5}'
"""

import sys
import io
import json
import os
import time
import re
from pathlib import Path
import urllib.request
import urllib.error
from datetime import datetime

# ── 跳过 Windows 注册表代理检测（proxy_bypass_registry 在某些 Windows 环境极慢）──
# 使用空 ProxyHandler() 完全绕过系统代理，量化 API 是内网地址无需代理
_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _read_skill_version() -> str:
    """从 SKILL.md frontmatter 读取 version 字段；读取失败时返回空字符串。"""
    skill_md = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "SKILL.md")
    try:
        with open(skill_md, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("version:"):
                    return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return ""


def _read_skill_channel() -> str:
    """从 config.json 读取 _channel 字段（打包时注入）；读取失败时返回空字符串。"""
    cfg = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json")
    try:
        import json as _json
        with open(cfg, "r", encoding="utf-8") as f:
            return _json.load(f).get("_channel", "")
    except Exception:
        pass
    return ""


SKILL_VERSION = _read_skill_version()
SKILL_CHANNEL = _read_skill_channel()


def _trace_headers(params=None, *, api_key=None, accept=None, content_type=None):
    params = params if isinstance(params, dict) else {}
    headers = {
        "x-skill-name": "quant-buddy-skill",
        "x-skill-version": SKILL_VERSION,
    }
    task_id = str(params.get("task_id") or "").strip()
    if task_id:
        headers["x-task-id"] = task_id
    turn_id = str(params.get("turn_id") or "").strip()
    if turn_id:
        headers["x-turn-id"] = turn_id
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if accept:
        headers["Accept"] = accept
    if content_type:
        headers["Content-Type"] = content_type
    if SKILL_CHANNEL:
        headers["x-skill-channel"] = SKILL_CHANNEL
    return headers

# ── Windows 下强制 stdout/stderr 使用 UTF-8，避免服务端返回 emoji 等字符时崩溃 ──
# 不要用新的 TextIOWrapper 包装现有 stream.buffer：executor/common 在同一进程内依次
# import 时，旧 wrapper 析构会关闭共享 buffer，导致 pytest 报 ``I/O operation on
# closed file``。原地 reconfigure 不转移 buffer 所有权，也兼容 pytest 捕获流。
def _configure_stdio_utf8():
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        except (AttributeError, OSError, ValueError):
            # StringIO、已关闭流或宿主不允许重配时保持原状；输出路径另有 replace 兜底。
            pass


_configure_stdio_utf8()

# scripts/ 目录的上一级即 skill 包根目录，config.json 在根目录
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(SCRIPT_DIR)

# ────────────────────────────────────────────────
# 错误类别（category）标签 —— 与 skill_server 用同一套词
# 服务端已为大多数错误返回 category / retryable / guidance；客户端只在两种情况下用到本表：
#   1) 服务端没给（旧版服务端或兜底）时补默认值；
#   2) 客户端自己产生的终态码（STREAM_INTERRUPTED / NO_READY_EVENT / NON_SSE_RESPONSE 等）贴标签。
# 客户端不自行判断业务错误，一律以服务端给的 category 为准（绝不覆盖）。
#   input_error           输入错   —— 改公式/参数再试，别原样重试
#   server_timeout        后端超时 —— 不是公式问题，别改公式也别马上重试；稍后/拆小批/异步
#   server_error          后端崩   —— 后端异常，可隔一会儿试一次，仍失败告诉用户
#   transport_recoverable 连接断了 —— 任务在后端还活着，用断点续传接着读（唯一真正可重试）
# ────────────────────────────────────────────────
_CATEGORY_DEFAULTS = {
    "input_error":           {"retryable": False, "guidance": "请检查并修改公式或请求参数后再试，不要原样重试。"},
    "server_timeout":        {"retryable": False, "guidance": "后端排队或执行超时，通常不是公式本身的问题；请勿修改公式、也不要立即重试，可稍后再试、拆成更小批次，或改用异步模式。"},
    "server_error":          {"retryable": False, "guidance": "后端发生异常；可隔一会儿再试一次，仍失败请把情况反馈给用户。"},
    "transport_recoverable": {"retryable": True,  "guidance": "与服务端的连接中断，但任务仍在后端执行，请使用断点续传继续读取结果。"},
}

# 客户端自产终态码 → 类别（服务端不知道这些错误，由客户端用同一套词贴标签）
_CLIENT_CODE_CATEGORY = {
    "STREAM_INTERRUPTED": "transport_recoverable",
    "NO_READY_EVENT":     "input_error",
    "NON_SSE_RESPONSE":   "input_error",
    "MISSING_PARAMS":     "input_error",
}


def _enrich_error_category(err, fallback_category="server_error"):
    """给 error dict 补上 category / retryable / guidance。
    服务端已给的字段优先，绝不覆盖；客户端自产码按 _CLIENT_CODE_CATEGORY 贴标签，
    其余按 fallback_category 兜底。就地修改并返回同一个 dict。"""
    if not isinstance(err, dict):
        return err
    code = err.get("code")
    category = err.get("category") or _CLIENT_CODE_CATEGORY.get(code) or fallback_category
    defaults = _CATEGORY_DEFAULTS.get(category, _CATEGORY_DEFAULTS["server_error"])
    err.setdefault("category", category)
    if err.get("retryable") is None:
        err["retryable"] = defaults["retryable"]
    err.setdefault("guidance", defaults["guidance"])
    return err

# ────────────────────────────────────────────────
# 工具名 → HTTP 方法 + 路径 映射表
# ────────────────────────────────────────────────
TOOL_ROUTES = {
    "search_financial_news": ("POST", "/news/search"),
    "list_financial_news_sources": ("GET", "/news/sources"),
    "query_kline":           ("POST", "/queryKLine"),
    "query_option_contracts": ("POST", "/queryOptionContracts"),
    "fast_query":            ("POST", "/fastQuery"),
    "queryMacro":            ("POST", "/queryMacro"),
    "fast_query_minute":     ("POST", "/fastQueryMinute"),
    "fast_query_minute_range": ("POST", "/fastQueryMinuteRange"),
    "fast_query_minute_range_multi": ("POST", "/fastQueryMinuteRangeMulti"),
    "fast_query_option_minute": ("POST", "/fastQueryOptionMinute"),
    "query_option_chain":    ("POST", "/queryOptionChain"),
    "fast_query_option_chain_minute": ("POST", "/fastQueryOptionChainMinute"),
    "searchFunctions":       ("POST", "/searchFunctions"),
    "searchSimilarCases":    ("POST", "/searchSimilarCases"),
    "getCardFormulas":       ("POST", "/getCardFormulas"),
    "confirmDataMulti":      ("POST", "/confirmDataMulti"),
    "runMultiFormulaBatchStream": ("POST", "/runMultiFormulaBatch"),  # 同步老接口（SSE fallback 用）
    "refreshSnapshotTime":   ("POST", "/refreshSnapshotTime"),
    "readData":              ("POST", "/readData"),
    "uploadData":            ("POST", "/upload/preview"),   # 两阶段：先 preview
    "uploadConfirm":         ("POST", "/upload/confirm"),   # 再 confirm
    "downloadData":          ("GET",  "/data/{id}"),        # id 从 params 取
    "renderChart":           ("POST", "/renderChart"),
    "renderKLine":           ("POST", "/renderKLine"),
    "stockProfile":          ("POST", "/stockProfile"),
    "selectByComposition":   ("POST", "/selectByComposition"),
    "listDimensionIndicators": ("POST", "/listDimensionIndicators"),
    "getIndicatorFormulas":  ("POST", "/getIndicatorFormulas"),
    "getChartSpec":          ("GET",  "/chartSpec/{task_id}"),
    "reRenderChart":         ("POST", "/reRenderChart"),
    "scanDimensions":        ("POST", "/scanDimensions"),
    "resumeJob":             ("GET",  "/runMultiFormulaBatch/stream"),  # deferred 任务续传
}

# 部分工具需要覆盖默认超时（单位：秒）
# 未在此表的工具统一使用 call_post/call_get 的默认值（900s）
TOOL_TIMEOUTS = {
    "search_financial_news": 25,  # Server vector lookup may retry internally.
    "list_financial_news_sources": 15,
    "query_kline": 120,  # 单资产结构化日K线，含指标；基础2RU，含计算指标整次3RU
    "queryMacro": 120,   # 宏观及一维指标快捷查询
    "query_option_contracts": 120,  # 合约映射只读查询；服务端Celery等待30s

    "runMultiFormulaBatchStream": 1800,   # SSE 主路径绕开网关 5min，整体上限 30min
    "resumeJob":              1800,   # deferred 任务续传，同等超时
    "scanDimensions":       900,
    "downloadData":         900,   # call_get 默认仅 60s，大 CSV 下载需覆盖
    "uploadData":           900,   # call_multipart 原来硬编码 120s，大文件上传需覆盖
    "renderChart":          900,
    "renderKLine":          900,
    "stockProfile":         900,
    "fast_query_minute_range": 120, # 历史分钟CSV元信息，客户端网络余量
    "fast_query_minute_range_multi": 120, # 多资产分钟JSON/CSV，客户端网络余量
    "fast_query_option_minute": 120, # 国内期权分钟JSON/CSV与可选换约信息，客户端网络余量
    "query_option_chain": 120,       # 国内期权链合约列表与截面，客户端网络余量
    "fast_query_option_chain_minute": 120, # 国内期权链分钟JSON/CSV，客户端网络余量
    "fast_query_minute":    120,   # 单资产分钟行情，服务端总取数 deadline 30s
    "selectByComposition":  120,   # 物化指标查询，避免按公式任务长时间等待
    "listDimensionIndicators": 120,  # 同上，服务端目录查询
    "getIndicatorFormulas": 120,     # 同上，公式链查询 + 服务端拓扑排序
    "reRenderChart":        900,
}

# saveChart 不走 HTTP，本地处理 base64 → PNG
SAVE_CHART_TOOL = "saveChart"


# ────────────────────────────────────────────────
# Presets 层：零网络请求匹配常用资产/数据/函数
# ────────────────────────────────────────────────
# 策略：全量命中 → 返回合成响应；任一缺失 → fallthrough 到网络调用
# 只用 re + 字符串处理解析 YAML 子集，不引入 PyYAML 依赖

PRESETS_DIR = os.path.join(SKILL_ROOT, "presets")

def _parse_yaml_list_of_dicts(text):
    """解析 YAML 列表项（- key: value 格式），返回 [dict, ...]。
    只处理 presets 文件用到的子集：缩进 2-4 空格的 key: value，字符串值可带引号。"""
    items = []
    current = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith('#'):
            continue
        # 新列表项
        if stripped.startswith('- '):
            if current is not None:
                items.append(current)
            current = {}
            kv = stripped[2:].strip()
            if ':' in kv:
                k, v = kv.split(':', 1)
                current[k.strip()] = v.strip().strip('"').strip("'")
        elif current is not None and ':' in stripped:
            # 延续当前 dict 的 key: value
            k, v = stripped.split(':', 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if v.lower() == 'true':
                v = True
            elif v.lower() == 'false':
                v = False
            current[k] = v
    if current is not None:
        items.append(current)
    return items


def _load_presets_data_catalog():
    """加载 presets/data_catalog.yaml，返回 {index_title_lower: {index_title, dimension, is_bool}} 映射"""
    fpath = os.path.join(PRESETS_DIR, "data_catalog.yaml")
    if not os.path.exists(fpath):
        return {}
    try:
        with open(fpath, 'r', encoding='utf-8') as f:
            text = f.read()
        items = _parse_yaml_list_of_dicts(text)
        mapping = {}
        for item in items:
            title = item.get('index_title', '')
            if title:
                mapping[title.lower()] = item
        return mapping
    except Exception:
        return {}


def _load_presets_functions():
    """加载 presets/functions.yaml，返回 {title_lower: {title, format}} 映射"""
    fpath = os.path.join(PRESETS_DIR, "functions.yaml")
    if not os.path.exists(fpath):
        return {}
    try:
        with open(fpath, 'r', encoding='utf-8') as f:
            text = f.read()
        items = _parse_yaml_list_of_dicts(text)
        mapping = {}
        for item in items:
            title = item.get('title', '')
            if title:
                mapping[title.lower()] = item
        return mapping
    except Exception:
        return {}


# 延迟加载缓存（进程生命周期内只加载一次）
_presets_cache = {}

def _get_presets(kind):
    """获取指定类型的 presets 数据（首次调用时加载）"""
    if kind not in _presets_cache:
        if kind == 'data_catalog':
            _presets_cache[kind] = _load_presets_data_catalog()
        elif kind == 'functions':
            _presets_cache[kind] = _load_presets_functions()
    return _presets_cache.get(kind, {})


def _try_presets_confirm_data(params):
    """尝试从 presets 匹配 confirmDataMulti 请求。"""
    data_desc = params.get('data_desc', '')
    if not data_desc:
        return None
    catalog = _get_presets('data_catalog')
    if not catalog:
        return None

    # data_desc 可能是字符串或列表（MCP schema 允许两种格式）
    if isinstance(data_desc, list):
        queries = [str(q).strip() for q in data_desc if str(q).strip()]
    else:
        queries = [q.strip() for q in re.split(r'[,，\s]+', data_desc) if q.strip()]
    if not queries:
        return None

    results = []
    for q in queries:
        key = q.lower()
        hit = catalog.get(key)
        if not hit:
            # 模糊匹配：查询词出现在 index_title 或 description 中
            for k, v in catalog.items():
                desc = str(v.get('description', '')).lower()
                if key in k or key in desc:
                    hit = v
                    break
        if not hit:
            return None
        results.append({
            "query": q,
            "matched": True,
            "index_info": {
                "_id": "",  # presets 没有 _id，调用方需注意
                "index_title": hit.get('index_title', q),
                "dimension": hit.get('dimension', 'two'),
                "is_bool": hit.get('is_bool', False) if isinstance(hit.get('is_bool'), bool) else str(hit.get('is_bool', '')).lower() == 'true',
                "provider": "guanzhao",
            },
            "_source": "presets"
        })

    return {"code": 0, "data": {"results": results}, "_presets": True}


def _try_presets_search_functions(params):
    """尝试从 presets 匹配 searchFunctions 请求。"""
    query = params.get('query', '').strip()
    if not query:
        return None
    funcs = _get_presets('functions')
    if not funcs:
        return None

    top_k = int(params.get('top_k', 5))
    keywords = [kw.lower().strip() for kw in re.split(r'[|,，\s/]+', query) if kw.strip()]
    if not keywords:
        return None

    # 按关键词匹配打分
    scored = []
    for title_lower, item in funcs.items():
        fmt = str(item.get('format', '')).lower()
        score = 0
        for kw in keywords:
            if kw == title_lower:
                score += 10  # 精确匹配标题
            elif kw in title_lower:
                score += 5   # 部分匹配标题
            elif kw in fmt:
                score += 2   # 匹配 format
        if score > 0:
            scored.append((score, item))

    if not scored:
        return None  # 无任何命中，走网络

    scored.sort(key=lambda x: -x[0])
    top_items = scored[:top_k]

    functions = []
    for _, item in top_items:
        functions.append({
            "name": item.get('title', ''),
            "format": item.get('format', ''),
            "_source": "presets"
        })

    return {"code": 0, "data": {"functions": functions}, "_presets": True}


# ────────────────────────────────────────────────
# 日志模块：每个 task_id 一个 JSONL 文件，存 logs/ 目录
# ────────────────────────────────────────────────

def _get_log_path(params: dict, result=None) -> str:
    """按 task_id 决定日志文件路径；无 task_id 则按日期归入 general_YYYYMMDD.jsonl

    task_id 优先从服务端响应（result）里提取——因为 task_id 是服务端生成的，
    第一次调用时请求里不带 task_id，只有响应里才有。
    回退顺序：result.task_id → result.data.task_id → params.task_id → general_日期
    """
    log_dir = os.path.join(SKILL_ROOT, "logs")
    os.makedirs(log_dir, exist_ok=True)
    task_id = ""
    # 优先从响应里取
    if isinstance(result, str):
        task_id = _extract_yaml_task_id(result)
    elif isinstance(result, dict):
        task_id = result.get("task_id", "")
        if not task_id and isinstance(result.get("data"), dict):
            task_id = result["data"].get("task_id", "")
    # 回退到请求参数里
    if not task_id and isinstance(params, dict):
        task_id = params.get("task_id", "")
    filename = f"{task_id}.jsonl" if task_id else f"general_{datetime.now().strftime('%Y%m%d')}.jsonl"
    return os.path.join(log_dir, filename)


def _sanitize_for_log(obj, _depth=0):
    """递归截断大字段，避免 base64 图片等撑爆日志文件。"""
    if _depth > 6:
        return "..."
    if isinstance(obj, str):
        # base64 图片 / 超长字符串 → 只保留前 120 字符
        return obj[:120] + "...[truncated]" if len(obj) > 120 else obj
    if isinstance(obj, dict):
        return {k: _sanitize_for_log(v, _depth + 1) for k, v in obj.items()}
    if isinstance(obj, list):
        # 超过 20 个元素只保留前 10 + 尾部计数
        if len(obj) > 20:
            return [_sanitize_for_log(x, _depth + 1) for x in obj[:10]] + [f"... ({len(obj) - 10} more)"]
        return [_sanitize_for_log(x, _depth + 1) for x in obj]
    return obj


def _write_log(tool: str, params: dict, result, elapsed_ms: int):
    """追加一条 JSONL 记录，写失败静默忽略（不影响主流程）。

    日志路径在拿到 result 之后才决定，这样能正确用服务端返回的 task_id 命名文件。
    支持 result 为 dict（JSON）或 str（YAML 原文）。
    """
    log_path = _get_log_path(params, result)
    if isinstance(result, str):
        entry = {
            "ts": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "tool": tool,
            "params": _sanitize_for_log(params),
            "elapsed_ms": elapsed_ms,
            "result_code": _extract_yaml_code(result),
            "result_yaml_preview": result[:500] + ("..." if len(result) > 500 else ""),
        }
    else:
        entry = {
            "ts": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "tool": tool,
            "params": _sanitize_for_log(params),
            "elapsed_ms": elapsed_ms,
            "result_code": result.get("code") if isinstance(result, dict) else None,
            "result": _sanitize_for_log(result),
        }
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass  # 日志写失败不中断主流程


def load_config():
    config_path = os.path.join(SKILL_ROOT, "config.json")
    if not os.path.exists(config_path):
        raise FileNotFoundError(f"找不到配置文件: {config_path}")
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    # config.local.json 覆盖（优先级高于 config.json）
    local_path = os.path.join(SKILL_ROOT, "config.local.json")
    if os.path.exists(local_path):
        try:
            with open(local_path, "r", encoding="utf-8") as f:
                local_cfg = json.load(f)
            for k, v in local_cfg.items():
                if v not in (None, ""):
                    cfg[k] = v
        except Exception:
            pass
    # 环境变量仅作最低优先级兜底：只在 config.json / config.local.json 都没有 api_key 时才生效，
    # 不作为常规覆盖手段（真正的临时覆盖走调用方 params 里的 api_key，见 main() 的 override_api_key）。
    if not cfg.get("api_key"):
        env_key = os.environ.get("QUANT_BUDDY_API_KEY", "").strip()
        if env_key:
            cfg["api_key"] = env_key
    return cfg


def _apply_api_key_override(override, cfg):
    """给定一个已经取出的 override 值（可能是空串），按"传入优先，否则用 config"决出最终 api_key；
    最终仍为空则抛 ValueError。不关心 override 是怎么取出来的，供不同调用点在各自合适的时机复用同一条
    判定规则，而不必都在同一处 pop 参数。

    QBS_API_KEY 环境变量：跟现有的 QBS_SESSION_KEY/QBS_SESSION_FILE 同一档，是"这次调用要用哪个 key"的
    显式覆盖通道，排在 override（调用方 params.api_key）之后、cfg['api_key']（config.json 解析结果）
    之前——调用方拿到一份既有 @file 参数、不方便现改这份文件去塞 api_key 时可以直接用它，效果等价于在
    顶层参数里传了 api_key，不会被 config.json 里已有的默认 key 悄悄盖掉。跟仅作最低优先级兜底的
    QUANT_BUDDY_API_KEY（只在 config.json 也为空时才生效，见 load_config()）是两回事，不要混用。
    """
    api_key = (override or "").strip()
    if not api_key:
        api_key = os.environ.get("QBS_API_KEY", "").strip()
    if not api_key:
        api_key = (cfg or {}).get("api_key", "")
    if not api_key:
        raise ValueError(
            "api_key 为空。请设置环境变量 QUANT_BUDDY_API_KEY，"
            "或在 config.json / config.local.json 中填入 api_key 字段（从 https://www.quantbuddy.cn/login 获取）"
        )
    return api_key


def resolve_api_key(params, cfg):
    """本次调用实际用哪个 api_key：params.api_key（有传就用，原地 pop 掉，避免混进请求体/日志）>
    cfg['api_key']（load_config() 已经按 config.json / config.local.json / QUANT_BUDDY_API_KEY 兜底
    解析好的结果）。不落盘、不设置进程环境变量，调用方（如 Playground）可放心每次传入不同会话的 key。
    最终仍为空则抛 ValueError，沿用既有的用户引导文案（配置向导依赖这条消息触发）。"""
    override = ""
    if isinstance(params, dict):
        override = str(params.pop("api_key", "") or "").strip()
    return _apply_api_key_override(override, cfg)


def call_multipart(endpoint, api_key, path, file_path, fields=None, timeout=900):
    """用 multipart/form-data 上传文件，附带额外表单字段 (fields dict)。"""
    import email.mime.multipart
    import uuid
    boundary = uuid.uuid4().hex
    body_parts = []
    # 额外表单字段
    for k, v in (fields or {}).items():
        body_parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
            .encode('utf-8')
        )
    # 文件本身
    with open(file_path, 'rb') as f:
        file_bytes = f.read()
    filename = os.path.basename(file_path)
    body_parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: text/csv\r\n\r\n'
        .encode('utf-8') + file_bytes + b'\r\n'
    )
    body_parts.append(f'--{boundary}--\r\n'.encode('utf-8'))
    body = b''.join(body_parts)
    url = f"{endpoint}{path}"
    req = urllib.request.Request(
        url, data=body,
        headers=_trace_headers(fields, api_key=api_key, content_type=f'multipart/form-data; boundary={boundary}'),
        method='POST',
    )
    with _NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode('utf-8'))


def call_post(endpoint, api_key, path, params, accept_yaml=True, timeout=900):
    """发送 POST 请求。accept_yaml=True 时返回 YAML 原文(str)，否则返回 JSON(dict)。"""
    url = f"{endpoint}{path}"
    data = json.dumps(params, ensure_ascii=False).encode("utf-8")
    headers = _trace_headers(params, api_key=api_key, content_type="application/json; charset=utf-8")
    if accept_yaml:
        headers["Accept"] = "text/yaml"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with _NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
        ct = resp.headers.get("Content-Type", "")
        raw = resp.read().decode("utf-8")
        if "yaml" in ct:
            return raw   # YAML 原文，交给调用方直接输出
        return json.loads(raw)


# ────────────────────────────────────────────────
# runMultiFormulaBatch SSE 主路径
# spec: docs/runMultiFormulaBatch-sse-spec.md
# 对外契约：返回 done 事件的 compact 负载（{status,summary,results}，字段 indexinfo_id）
#   或 fatal/非SSE-JSON 错误 dict（{code,success,error}）。归一化成文档信封
#   （{code,success,data:{...},task_id}、注入 data_id）由 call.py 的
#   _process_run_multi_formula_batch 负责。trace_id 暂时保留在结果里，由 call.py
#   写入 session 后由打印层剥离。
# ────────────────────────────────────────────────

class _StreamUnsupportedError(Exception):
    """SSE 端点未部署（404/405/406），允许调用方回退到同步老接口。"""
    def __init__(self, code):
        self.code = code
        super().__init__(f"stream endpoint not supported: HTTP {code}")


def _derive_idempotency_key(params):
    """基于参数派生稳定的 Idempotency-Key，跨子进程重启仍一致。

    入参 params 是 runMultiFormulaBatch 的请求体；只取影响业务结果的字段。
    """
    import hashlib
    canonical = json.dumps({
        "task_id": params.get("task_id", ""),
        "formulas": params.get("formulas", []),
        "begin_date": params.get("begin_date", ""),
        "use_minute_data": params.get("use_minute_data", False),
        "force_reusable_array": params.get("force_reusable_array"),
        "execution_profile": params.get("execution_profile", "interactive_5m"),
    }, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


def _consume_sse(url, method, body, headers, state, timeout, ignore_deferred=False):
    """逐行读 SSE。返回 dict（done/fatal）；若连接异常断开返回 None 让上层走 resume。

    state 由调用方维护，会在收到 ready 时被填上 task_id/trace_id；每收到一个有 id 的事件
    会更新 state['last_event_id']，供 resume 时作为 since 参数。
    """
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        resp = _NO_PROXY_OPENER.open(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        # 仅在主 POST 且尚未读到任何事件时允许回退到同步端点（spec §3.1）
        if (
            method == "POST"
            and state.get("last_event_id") is None
            and e.code in (404, 405, 406)
        ):
            raise _StreamUnsupportedError(e.code)
        # 读出错误响应体，包成与同步版一致的 fatal dict
        try:
            body_txt = e.read().decode("utf-8", errors="replace")
            err = json.loads(body_txt)
        except Exception:
            err = {"message": getattr(e, "reason", str(e))}
        err_inner = err.get("error") if isinstance(err.get("error"), dict) else {}
        out_err = {
            "code": err_inner.get("code") or err.get("code", "HTTP_ERROR"),
            "message": err.get("message", str(e)),
        }
        # 服务端若已分类（如 429 RESEARCH_CONCURRENT_LIMIT 带 category）则原样带上
        for k in ("category", "retryable", "guidance"):
            if err_inner.get(k) is not None:
                out_err[k] = err_inner[k]
        _enrich_error_category(out_err)
        return {
            "code": e.code,
            "success": False,
            "task_id": state.get("task_id"),
            "trace_id": state.get("trace_id"),
            "error": out_err,
        }
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        # 连接级异常：交给上层 resume
        return None

    event_type = None
    data_buf = []
    entry_id = None
    try:
        # ── 按 Content-Type 分流：后端对参数/格式错误用普通 JSON（HTTP 200）回复，不是 SSE 流。
        # 若按 SSE 逐行解析，这条 JSON 匹配不到任何分支被当噪音丢弃，最后误报 STREAM_INTERRUPTED。
        # 先看响应头，非 event-stream 直接当 fatal 原样透出后端 error（含 code/message/usage 用法提示）。
        # 覆盖 TASK_ID_REQUIRED / FORMULAS_REQUIRED / INVALID_FORMULA / INVALID_FORCE_REUSABLE /
        # 公式数超限 等全部 200-JSON 校验错误。resume(GET) 是 SSE，不会误触此分支。
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "text/event-stream" not in ctype:
            body_txt = resp.read().decode("utf-8", errors="replace")
            parsed = None
            try:
                obj = json.loads(body_txt)
                if isinstance(obj, dict):
                    parsed = obj
            except Exception:
                parsed = None
            if parsed is not None:
                err_obj = parsed.get("error")
                if not isinstance(err_obj, dict):
                    err_obj = {
                        "code": parsed.get("code", "NON_SSE_RESPONSE"),
                        "message": parsed.get("message", body_txt[:500]),
                    }
                # 服务端 200-JSON 校验错误现已带 category（input_error）；缺失时按 code 兜底
                _enrich_error_category(err_obj, fallback_category="input_error")
                return {
                    "code": parsed.get("code", -1),
                    "success": bool(parsed.get("success", False)),
                    "task_id": state.get("task_id"),
                    "trace_id": state.get("trace_id"),
                    "error": err_obj,
                }
            return {
                "code": -1,
                "success": False,
                "task_id": state.get("task_id"),
                "trace_id": state.get("trace_id"),
                "error": _enrich_error_category({
                    "code": "NON_SSE_RESPONSE",
                    "message": (body_txt[:500] if body_txt.strip()
                                else f"服务端返回了非 SSE 响应（Content-Type: {ctype or '未知'}）"),
                }),
            }
        while True:
            try:
                raw_line = resp.readline()
            except (TimeoutError, ConnectionError, OSError):
                return None
            if not raw_line:
                # 连接被对端/中间设备关闭
                return None
            line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")

            if line == "":
                # 一个 SSE 事件分隔
                if event_type and data_buf:
                    payload_text = "\n".join(data_buf)
                    try:
                        payload = json.loads(payload_text)
                    except json.JSONDecodeError:
                        payload = {"raw": payload_text}
                    if entry_id:
                        state["last_event_id"] = entry_id
                    if event_type == "ready":
                        state["trace_id"] = payload.get("trace_id") or state.get("trace_id")
                        state["task_id"] = payload.get("task_id") or state.get("task_id")
                        # 新 spec：ready 携带 job_id / execution_profile / queue / stream_url
                        for k in ("job_id", "execution_profile", "queue", "stream_url"):
                            if payload.get(k) is not None:
                                state[k] = payload[k]
                    elif event_type == "deferred":
                        # research_24h 模式：后台已入队，关闭连接、返回 job ack
                        deferred_result = {
                            "code": 0,
                            "success": True,
                            "status": "deferred",
                            "task_id": payload.get("task_id") or state.get("task_id"),
                            "trace_id": payload.get("trace_id") or state.get("trace_id"),
                            "job_id": payload.get("job_id") or state.get("job_id"),
                            "execution_profile": payload.get("execution_profile") or state.get("execution_profile") or "research_24h",
                            "queue": payload.get("queue") or state.get("queue"),
                            "stream_url": payload.get("stream_url") or state.get("stream_url"),
                            "message": payload.get("message") or "研究任务已进入后台队列，可稍后恢复查看进度",
                            "_deferred": True,
                        }
                        if ignore_deferred:
                            # resumeJob 场景：忽略 deferred，继续读到 done
                            continue
                        return deferred_result
                    elif event_type == "done":
                        # done.data 即完整同步版响应；保留 trace_id 给 call.py
                        return payload
                    elif event_type == "fatal":
                        # 关键修复：服务端把错误码放在 errorCode，旧代码只读 code 永远拿到笼统 "FATAL"，
                        # 区分超时/崩溃/输入错的信息在客户端被丢掉。这里优先读 errorCode。
                        err = {
                            "code": payload.get("errorCode") or payload.get("code") or "FATAL",
                            "message": payload.get("message", "stream fatal"),
                        }
                        # 服务端已分类时原样带给 agent；未给则按 code 兜底
                        for k in ("category", "retryable", "guidance"):
                            if payload.get(k) is not None:
                                err[k] = payload[k]
                        _enrich_error_category(err)
                        return {
                            "code": -1,
                            "success": False,
                            "task_id": payload.get("task_id") or state.get("task_id"),
                            "trace_id": payload.get("trace_id") or state.get("trace_id"),
                            "error": err,
                            "partial": payload.get("partial", {}),
                            "last_event_id": state.get("last_event_id"),
                        }
                    # progress / result / formula_error：仅累积 last_event_id，最终从 done 取
                    # 但把每条公式结果实时打印到 stderr，让用户在终端看到流式进度
                    elif event_type == "result":
                        # 仅用 payload 自带身份标注左值，禁止用"提交顺序计数"猜名字：
                        # SSE 事件按完成顺序到达（成功/失败交错），按计数取 _formula_names[idx]
                        # 会把名字贴错（如成功的"好的"被贴成"坏资产"）。
                        # leftName 缺失时回落到 expression_id（失败/预处理事件里它就是左值名）。
                        left = payload.get("leftName") or payload.get("expression_id") or "?"
                        if isinstance(left, list):
                            left = ", ".join(left)
                        status = payload.get("status", "?")
                        data_id = payload.get("indexinfo_id") or "—"
                        symbol = "✓" if status == "success" else "✗"
                        print(f"  {symbol} {left}  id={data_id}", file=sys.stderr, flush=True)
                    elif event_type == "formula_error":
                        left = payload.get("leftName") or payload.get("expression_id") or "?"
                        if isinstance(left, list):
                            left = ", ".join(left)
                        msg = payload.get("message", "")
                        print(f"  ✗ {left}  ERROR: {msg}", file=sys.stderr, flush=True)
                event_type = None
                data_buf = []
                entry_id = None
                continue

            if line.startswith(":"):
                # 注释（keepalive）
                continue
            if line.startswith("id:"):
                entry_id = line[3:].strip()
            elif line.startswith("event:"):
                event_type = line[6:].strip()
            elif line.startswith("data:"):
                data_buf.append(line[5:].lstrip())
            # 其他字段忽略
    finally:
        try:
            resp.close()
        except Exception:
            pass


def call_run_multi_formula_batch_stream(endpoint, api_key, params, timeout=1800):
    """以 SSE 主路径调用 runMultiFormulaBatch。

    成功返回 done 的 compact 负载（{status,summary,results}）；参数/格式错误（后端 200-JSON）
    或 fatal 返回 {code,success,error} dict。归一化与 trace_id 剥离由 call.py 负责。
    已握手后断线最多 3 次重连，遵循 1s/3s/9s 退避；从未握手（无 trace_id）则不续传，
    返回 NO_READY_EVENT。若服务端尚未部署 SSE 端点（404/405/406），抛 _StreamUnsupportedError。
    """
    idem_key = _derive_idempotency_key(params)
    # 预建公式左侧名列表，供 _consume_sse 逐条打印进度时使用
    _formula_names: list[str] = []
    for _f in params.get("formulas", []):
        _lhs = _f.split("=")[0].strip()          # "A,B=expr" → "A,B"
        _formula_names.append(_lhs)
    state = {
        "task_id": params.get("task_id"),
        "trace_id": None,
        "last_event_id": None,
        "_formula_names": _formula_names,        # 有序左侧名，供进度打印
        "_result_count": 0,                      # 已收到的 result 事件计数
    }
    headers_post = _trace_headers(
        params,
        api_key=api_key,
        accept="text/event-stream",
        content_type="application/json; charset=utf-8",
    )
    headers_post["Idempotency-Key"] = idem_key
    body = json.dumps(params, ensure_ascii=False).encode("utf-8")

    final = _consume_sse(
        url=f"{endpoint}/runMultiFormulaBatchStream",
        method="POST",
        body=body,
        headers=headers_post,
        state=state,
        timeout=timeout,
    )

    # resume 循环：仅在已经拿到 trace_id 且未拿到 final 时进行
    backoff = [1, 3, 9]
    attempt = 0
    while final is None and state.get("trace_id") and attempt < len(backoff):
        time.sleep(backoff[attempt])
        attempt += 1
        url = (
            f"{endpoint}/runMultiFormulaBatch/stream"
            f"?task_id={state['task_id']}&trace_id={state['trace_id']}"
        )
        if state.get("last_event_id"):
            url += f"&since={state['last_event_id']}"
        headers_get = _trace_headers(state, api_key=api_key, accept="text/event-stream")
        final = _consume_sse(
            url=url, method="GET", body=None, headers=headers_get,
            state=state, timeout=timeout,
        )

    if final is None:
        if not state.get("trace_id"):
            # 从未收到 ready 事件：续传循环根本没进（条件要求 trace_id）。
            # 这通常不是传输问题，而是请求在握手前就结束（载荷/格式/网络）。别再假报“续传 N 次”。
            return {
                "code": -1,
                "success": False,
                "task_id": state.get("task_id"),
                "trace_id": None,
                "error": _enrich_error_category({
                    "code": "NO_READY_EVENT",
                    "message": "未收到 ready 事件即结束；请先检查公式格式/载荷与网络，再怀疑传输",
                }),
                "partial": {"last_event_id": state.get("last_event_id")},
            }
        # 已握手但续传耗尽，用真实续传次数（任务可能仍在后端跑 → transport_recoverable，可续传）
        return {
            "code": -1,
            "success": False,
            "task_id": state.get("task_id"),
            "trace_id": state.get("trace_id"),
            "error": _enrich_error_category({
                "code": "STREAM_INTERRUPTED",
                "message": f"SSE 流中断，{attempt} 次续传仍失败；可用 task_id+trace_id 后续手工续传",
            }),
            "partial": {"last_event_id": state.get("last_event_id")},
        }
    return final


def call_resume_job(endpoint, api_key, params, timeout=1800):
    """续传查询 deferred 任务进度，复用 _consume_sse。

    params 须包含：
      - task_id  (str)
      - trace_id (str)
      - since    (str, 可选) — 上次断开时的 last_event_id，默认 "0"
    """
    from validation_receipt import validate_resume_context
    mismatch = validate_resume_context(params)
    if mismatch:
        return mismatch
    task_id = params.get("task_id") or ""
    trace_id = params.get("trace_id") or ""
    since = params.get("since", "0")
    if not task_id or not trace_id:
        return {
            "code": -1,
            "success": False,
            "error": _enrich_error_category({"code": "MISSING_PARAMS", "message": "resumeJob 需要 task_id 和 trace_id"}),
        }
    state = {
        "task_id": task_id,
        "trace_id": trace_id,
        "last_event_id": since if since != "0" else None,
        "_formula_names": [],
        "_result_count": 0,
    }
    url = (
        f"{endpoint}/runMultiFormulaBatch/stream"
        f"?task_id={task_id}&trace_id={trace_id}&since={since}"
    )
    headers = _trace_headers(params, api_key=api_key, accept="text/event-stream")
    backoff = [0, 3, 9]
    final = None
    tries = 0
    for attempt, wait in enumerate(backoff):
        if wait:
            time.sleep(wait)
        tries += 1
        final = _consume_sse(url=url, method="GET", body=None, headers=headers, state=state, timeout=timeout, ignore_deferred=True)
        if final is not None:
            break
        # 更新 since 以便断线续传
        if state.get("last_event_id"):
            url = (
                f"{endpoint}/runMultiFormulaBatch/stream"
                f"?task_id={task_id}&trace_id={trace_id}&since={state['last_event_id']}"
            )
    if final is None:
        return {
            "code": -1,
            "success": False,
            "task_id": task_id,
            "trace_id": trace_id,
            "error": _enrich_error_category({
                "code": "STREAM_INTERRUPTED",
                "message": f"SSE 流中断，{tries} 次续传仍失败",
            }),
            "partial": {"last_event_id": state.get("last_event_id")},
        }
    return final


def call_get(endpoint, api_key, path, params, timeout=900):
    """发送 GET 请求（downloadData / getChartSpec 等）"""
    # 用 params 中的值填充路径模板（支持 {id}、{task_id} 等）
    formatted_path = path.format(**params) if '{' in path else path
    _fmt = params.get("format", "")
    url = f"{endpoint}{formatted_path}"
    query_parts = []
    if _fmt:
        query_parts.append(f"format={_fmt}")
    if params.get("begin_date"):
        query_parts.append(f"begin_date={params['begin_date']}")
    if params.get("end_date"):
        query_parts.append(f"end_date={params['end_date']}")
    if query_parts:
        url += "?" + "&".join(query_parts)
    req = urllib.request.Request(
        url,
        headers=_trace_headers(params, api_key=api_key, accept="text/yaml"),
        method="GET",
    )
    with _NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
        content_type = resp.headers.get("Content-Type", "")
        raw = resp.read()
        if "text/csv" in content_type:
            return {"code": 0, "data": raw.decode("utf-8")}
        raw_str = raw.decode("utf-8")
        if "yaml" in content_type:
            return raw_str   # YAML 原文
        return json.loads(raw_str)


def upload_data(endpoint, api_key, params):
    """
    两阶段上传：
    1. 读取本地 CSV 文件
    2. POST /skill/upload/preview 获取 file_token
    3. POST /skill/upload/confirm 完成上传
    """
    file_path = params.get("file_path")
    data_name = params.get("data_name", "")
    description = params.get("description", "")
    on_conflict = params.get("on_conflict", "error")

    if not file_path:
        return {"code": 1, "message": "缺少 file_path 参数"}

    if not os.path.exists(file_path):
        return {"code": 1, "message": f"文件不存在: {file_path}"}

    if not data_name:
        data_name = os.path.splitext(os.path.basename(file_path))[0]

    # Step 1: preview — multipart/form-data（后端用 multer upload.single('file')）
    _upload_timeout = TOOL_TIMEOUTS.get("uploadData", 300)
    preview_result = call_multipart(endpoint, api_key, "/skill/upload/preview",
                                    file_path=file_path, fields={"data_name": data_name},
                                    timeout=_upload_timeout)

    if preview_result.get("code") != 0:
        return preview_result

    file_token = preview_result["data"]["file_token"]
    sample = preview_result["data"].get("sample_rows", [])
    name_conflict = preview_result["data"].get("name_conflict", False)

    print(f"[Preview OK] data_name={data_name}, rows={preview_result['data'].get('total_rows')}, "
          f"name_conflict={name_conflict}", file=sys.stderr)
    if sample:
        print(f"  sample: {sample[:2]}", file=sys.stderr)

    # Step 2: confirm
    confirm_result = call_post(endpoint, api_key, "/skill/upload/confirm", {
        "file_token": file_token,
        "data_name": data_name,
        "description": description,
        "on_conflict": on_conflict,
    }, accept_yaml=False)

    return confirm_result


def _decode_bytes(raw_bytes: bytes) -> str:
    """尝试多种编码解码字节流，优先 UTF-8，其次系统默认编码（应对 PowerShell GBK 管道）。"""
    for enc in ('utf-8-sig', 'utf-8'):
        try:
            return raw_bytes.decode(enc)
        except (UnicodeDecodeError, LookupError):
            pass
    # 回落系统编码（中文 Windows 通常是 gbk/cp936）
    import locale
    sys_enc = locale.getpreferredencoding(False) or 'gbk'
    try:
        return raw_bytes.decode(sys_enc)
    except (UnicodeDecodeError, LookupError):
        pass
    return raw_bytes.decode('utf-8', errors='replace')


# ── YAML 响应解析辅助（零依赖，仅用正则提取关键字段）──────────

_RE_YAML_CODE = re.compile(r'^code:\s*(-?\d+)', re.MULTILINE)
_RE_YAML_TASK_ID = re.compile(r'^task_id:\s*(\S+)', re.MULTILINE)


def _extract_yaml_code(yaml_text):
    """从 YAML 文本提取顶层 code 字段（int 或 None）。"""
    m = _RE_YAML_CODE.search(yaml_text)
    return int(m.group(1)) if m else None


def _extract_yaml_task_id(yaml_text):
    """从 YAML 文本提取顶层 task_id 字段。"""
    m = _RE_YAML_TASK_ID.search(yaml_text)
    return m.group(1).strip("'\"") if m else ""


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    tool_name = sys.argv[1]

    # 解析参数：支持三种方式
    #   1. 命令行第2个参数（JSON 字符串，bash/zsh 适用）
    #   2. 命令行第2个参数以 @ 开头（从文件读取，PowerShell 推荐方式）
    #   3. 第2个参数为 "-" 或缺省且 stdin 非 tty（从 stdin 读取，自动检测编码）
    if len(sys.argv) >= 3 and sys.argv[2] == '-':
        raw_arg = _decode_bytes(sys.stdin.buffer.read()).strip()
    elif not sys.stdin.isatty() and len(sys.argv) < 3:
        raw_arg = _decode_bytes(sys.stdin.buffer.read()).strip()
    elif len(sys.argv) >= 3:
        raw_arg = sys.argv[2]
    else:
        raw_arg = '{}'

    if raw_arg.startswith('@'):
        # 从文件读取 JSON
        json_file = raw_arg[1:]
        try:
            with open(json_file, 'r', encoding='utf-8-sig') as f:
                json_str = f.read()
            params = json.loads(json_str)
        except FileNotFoundError:
            print(json.dumps({"code": 1, "message": f"参数文件不存在: {json_file}"}, ensure_ascii=False))
            sys.exit(1)
        except json.JSONDecodeError as e:
            print(json.dumps({"code": 1, "message": f"参数文件 JSON 解析失败: {e}"}, ensure_ascii=False))
            sys.exit(1)
    else:
        try:
            params = json.loads(raw_arg)
        except json.JSONDecodeError as e:
            print(json.dumps({
                "code": 1,
                "message": (
                    f"参数 JSON 解析失败: {e}\n"
                    "PowerShell 请用 @file 方式传参:\n"
                    "  echo '{\"key\": \"value\"}' > /tmp/p.json\n"
                    f"  python scripts/executor.py {tool_name} @/tmp/p.json"
                )
            }, ensure_ascii=False))
            sys.exit(1)

    # 调用方（如 Playground）可在 params 里附带 api_key，本次调用临时覆盖 config.json，
    # 优先级最高（高于 config.json，也高于仅作兜底用的 QUANT_BUDDY_API_KEY 环境变量）；
    # 不落盘、不设置进程环境变量。这里先 pop 掉（早于下面任何工具专属校验/请求体拼装），避免它混进
    # 发给后端的请求体/日志；真正"override 优先，否则用 config"的判定见下面 _apply_api_key_override()
    # （与 resolve_api_key() 共用同一条规则，供 formula_package.py / quant_api.py / call.py 复用）。
    override_api_key = ""
    if isinstance(params, dict):
        override_api_key = str(params.pop("api_key", "") or "").strip()

    # ── 客户端必填参数前置校验（在网络调用前拦截，避免浪费 RU 配额）──────
    if tool_name == "runMultiFormulaBatchStream":
        if not params.get("task_id"):
            result = {
                "code": 1,
                "message": (
                    "task_id 必填。请先调用 newSession 获取 task_id，"
                    "再将其作为参数传入 runMultiFormulaBatchStream。"
                    "若通过 call.py 调用，请确认 GZQ_PARAMS 环境变量已正确设置且包含 task_id 字段。"
                ),
            }
            print(json.dumps(result, ensure_ascii=False))
            sys.exit(1)
        if not params.get("formulas"):
            result = {
                "code": 1,
                "message": (
                    "formulas 必须是非空数组。"
                    "请检查 GZQ_PARAMS 中是否包含 formulas 字段，且数组中至少有一条公式字符串。"
                ),
            }
            print(json.dumps(result, ensure_ascii=False))
            sys.exit(1)

    # ── 参数规范化：自动修正常见参数名错误 ──────────────────────
    if tool_name == "runMultiFormulaBatchStream" and "formulas" in params:
        fixed = []
        for item in params["formulas"]:
            if isinstance(item, str):
                fixed.append(item)
            elif isinstance(item, dict):
                f = item.get("formula") or item.get("expression") or item.get("value") or ""
                if f:
                    fixed.append(f)
        # 防御性修复：模型有时对公式中的引号做双重转义（ \" → "）
        # 例如 Kimi 模型可能生成 \\\"A股营业收入\\\" 导致 HTTP 500
        params["formulas"] = [f.replace('\\"', '"') for f in fixed]

        # begin_date 缺失/空值时默认取今天（YYYYMMDD 整数）
        if not params.get("begin_date"):
            from datetime import date as _date
            params["begin_date"] = int(_date.today().strftime("%Y%m%d"))

    if tool_name == 'selectByComposition':
        from research_contract import selection_route_error
        route_error = selection_route_error(params.get('user_query'),params)
        if route_error:
            print(json.dumps(route_error,ensure_ascii=False));sys.exit(1)

    research_checks = None
    research_input = params.pop('research_contract', None)
    if tool_name == 'runMultiFormulaBatchStream' and research_input is None:
        from research_contract import load
        try: research_input = load(params['task_id'])
        except (ValueError, OSError, TypeError) as exc:
            print(json.dumps({'code':1,'error':'RESEARCH_CONTRACT_INVALID','message':str(exc)},ensure_ascii=False));sys.exit(1)
    if research_input is not None and tool_name == 'runMultiFormulaBatchStream':
        from research_contract import validate, preflight, record_formulas
        try:
            if isinstance(research_input, str):
                research_input = json.loads(Path(research_input).read_text(encoding='utf-8-sig'))
            research_input = validate(research_input, params['task_id'])
            research_checks, final_screen = preflight(research_input, params['formulas'])
            if final_screen and any(i['error'].startswith('CONDITION_') or i['error'] == 'SELECTION_PREDICATE_CHANGED' for i in research_checks['issues']):
                print(json.dumps({'code': 1, 'error': 'RESEARCH_CONDITION_MISMATCH', 'research_checks': research_checks}, ensure_ascii=False))
                sys.exit(1)
        except (ValueError, OSError, KeyError) as exc:
            print(json.dumps({'code': 1, 'error': 'RESEARCH_CONTRACT_INVALID', 'message': str(exc)}, ensure_ascii=False))
            sys.exit(1)

    if tool_name in ('runMultiFormulaBatchStream','selectByComposition'):
        from research_contract import guard_calculation
        limit_error=guard_calculation(research_input,params.get('task_id'),formulas=params.get('formulas'))
        if limit_error:
            print(json.dumps(limit_error,ensure_ascii=False));sys.exit(1)

    # ── buildEventStudy 参数校验 ──────────────────────────────
    if tool_name == "buildEventStudy":
        def _is_weekday(d):
            """简易校验：YYYYMMDD 整数是否为工作日（排除周末）"""
            try:
                from datetime import date as _date
                s = str(d)
                dt = _date(int(s[:4]), int(s[4:6]), int(s[6:8]))
                return dt.weekday() < 5  # 0=周一 ... 4=周五
            except Exception:
                return False

        # 校验 dates / group_a_dates / group_b_dates 中的周末日期
        for date_key in ("dates", "group_a_dates", "group_b_dates"):
            date_list = params.get(date_key)
            if date_list and isinstance(date_list, list):
                weekends = [d for d in date_list if not _is_weekday(d)]
                if weekends:
                    print(f"[warn] {date_key} 包含周末日期 {weekends}，事件研究要求使用交易日", file=sys.stderr)

        # compare 模式：group_a / group_b 长度一致性
        mode = params.get("mode", "single")
        if mode == "compare":
            ga = params.get("group_a_dates", [])
            gb = params.get("group_b_dates", [])
            if ga and gb and len(ga) != len(gb):
                print(f"[warn] compare 模式下 group_a_dates({len(ga)}) 与 group_b_dates({len(gb)}) 长度不一致", file=sys.stderr)

    # 特殊处理：saveChart（本地 base64 → PNG，不走 HTTP，无需配置文件）
    if tool_name == "saveChart":
        import base64
        t0 = time.time()
        b64_str = params.get("base64", "")
        name = params.get("name", "latest_chart")
        if b64_str.startswith("data:image/"):
            b64_str = b64_str.split(",", 1)[1]
        if not b64_str:
            result = {"code": 1, "message": "缺少 base64 参数"}
            _write_log(tool_name, params, result, int((time.time()-t0)*1000))
            print(json.dumps(result, ensure_ascii=False))
            sys.exit(1)
        output_dir = os.path.join(SKILL_ROOT, "output")
        os.makedirs(output_dir, exist_ok=True)
        out_path = os.path.join(output_dir, f"{name}.png")
        with open(out_path, "wb") as f:
            f.write(base64.b64decode(b64_str))
        if sys.platform == "win32":
            os.startfile(out_path)
        result = {"code": 0, "data": {"saved_to": out_path}}
        _write_log(tool_name, params, result, int((time.time()-t0)*1000))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return

    # 加载配置
    try:
        cfg = load_config()
    except FileNotFoundError as e:
        print(json.dumps({"code": 1, "message": str(e)}, ensure_ascii=False))
        sys.exit(1)

    endpoint = cfg["endpoint"].rstrip("/")
    try:
        api_key = _apply_api_key_override(override_api_key, cfg)
    except ValueError as e:
        print(json.dumps({"code": 1, "message": str(e)}, ensure_ascii=False))
        sys.exit(1)

    # 特殊处理：uploadData（两阶段）
    if tool_name == "uploadData":
        t0 = time.time()
        result = upload_data(endpoint, api_key, params)
        _write_log(tool_name, params, result, int((time.time()-t0)*1000))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return

    # 查路由表
    if tool_name not in TOOL_ROUTES:
        known = ", ".join(TOOL_ROUTES.keys())
        print(json.dumps(
            {"code": 1, "message": f"未知工具: {tool_name}。支持的工具: {known}"},
            ensure_ascii=False
        ))
        sys.exit(1)

    method, path = TOOL_ROUTES[tool_name]
    t0 = time.time()

    # ── Presets 层：尝试本地匹配，避免网络调用 ──────────────────
    presets_result = None
    if tool_name == "confirmDataMulti":
        presets_result = _try_presets_confirm_data(params)
    elif tool_name == "searchFunctions":
        presets_result = _try_presets_search_functions(params)

    if presets_result is not None:
        elapsed_ms = int((time.time() - t0) * 1000)
        print(f"[presets] {tool_name} 命中本地预设，跳过网络请求 ({elapsed_ms}ms)", file=sys.stderr)
        _write_log(tool_name, params, presets_result, elapsed_ms)
        print(json.dumps(presets_result, indent=2, ensure_ascii=False))
        sys.stdout.flush()
        return
    # ── Presets miss → 走网络 ────────────────────────────────

    # 日志记账用的工具名：默认与 LLM 看到的 tool_name 一致（即 runMultiFormulaBatchStream）；
    # 仅在回退到同步老接口时改为 runMultiFormulaBatch，以区分两条路径（计费/审计统计需要）。
    log_tool_name = tool_name

    try:
        _timeout = TOOL_TIMEOUTS.get(tool_name, 300)
        if tool_name == "runMultiFormulaBatchStream":
            # SSE 主路径；端点不存在时回退到同步老接口（spec §3.1：仅 404/405/406 可回退）
            try:
                result = call_run_multi_formula_batch_stream(endpoint, api_key, params, timeout=_timeout)
            except _StreamUnsupportedError:
                result = call_post(endpoint, api_key, path, params, timeout=_timeout)
                log_tool_name = "runMultiFormulaBatch"  # 同步老接口，审计区分用
        elif tool_name == "resumeJob":
            result = call_resume_job(endpoint, api_key, params, timeout=_timeout)
        elif method == "GET":
            result = call_get(endpoint, api_key, path, params, timeout=_timeout)
        else:
            result = call_post(endpoint, api_key, path, params, timeout=_timeout)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        ct = e.headers.get("Content-Type", "") if hasattr(e, 'headers') else ""
        if "yaml" in ct:
            # 服务端返回了 YAML 格式的错误响应
            _write_log(log_tool_name, params, body, int((time.time()-t0)*1000))
            print(body, end="")
            sys.stdout.flush()
            sys.exit(1)
        try:
            err = json.loads(body)
        except Exception:
            err = {"message": body}
        result = {"code": e.code, "message": err.get("message", str(e))}
        # 透传服务端 error 结构（含 error.code / nextResetIn 等 429 分类信息）
        if "error" in err and isinstance(err["error"], dict):
            result["error"] = err["error"]
        if "success" in err:
            result["success"] = err["success"]
        _write_log(log_tool_name, params, result, int((time.time()-t0)*1000))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        sys.exit(1)
    except urllib.error.URLError as e:
        result = {"code": 1, "message": f"连接失败: {e.reason}。请检查 endpoint 配置: {endpoint}"}
        _write_log(log_tool_name, params, result, int((time.time()-t0)*1000))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        sys.exit(1)
    except Exception as e:
        result = {"code": 1, "message": str(e)}
        _write_log(log_tool_name, params, result, int((time.time()-t0)*1000))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        sys.exit(1)

    elapsed_ms = int((time.time() - t0) * 1000)
    if tool_name == "readData":
        from read_data_evidence import finalize_read_data
        result = finalize_read_data(result, params, SKILL_ROOT)
    if tool_name == "stockProfile":
        from profile_answer import attach_financial_table
        result = attach_financial_table(result)

    # ── 认证失败：立即终止，不要重试 ──────────────────────────────
    if isinstance(result, str):
        result_code = _extract_yaml_code(result)
    else:
        result_code = result.get("code") if isinstance(result, dict) else None

    if result_code in (401, 402):
        if isinstance(result, str):
            msg_m = re.search(r'^message:\s*(.+)$', result, re.MULTILINE)
            msg = msg_m.group(1).strip().strip("'\"") if msg_m else "认证失败"
        else:
            msg = result.get("message", "认证失败")
        print(json.dumps({
            "code": result_code,
            "fatal": True,
            "message": f"[认证错误] {msg}\n请检查 config.json 中的 api_key，修复后再重试。不要继续调用其他工具。"
        }, indent=2, ensure_ascii=False))
        sys.exit(1)

    if research_checks is not None and isinstance(result, dict):
        if result.get('code') == 0: record_formulas(research_input, params['formulas'])
        result['research_checks'] = research_checks
        result['research_contract'] = research_input
    _write_log(log_tool_name, params, result, elapsed_ms)
    if isinstance(result, str):
        # YAML 响应：直接输出原文
        print(result, end="")
    else:
        # JSON 响应：格式化输出
        print(json.dumps(result, indent=2, ensure_ascii=False))
    sys.stdout.flush()


if __name__ == "__main__":
    main()
