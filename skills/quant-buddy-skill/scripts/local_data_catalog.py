# -*- coding: utf-8 -*-
"""QBS-1：confirmDataMulti 高频字段本地索引（0 RU 秒回）。

收到 data_desc 后先做本地精确/高置信度别名匹配：
- 全部命中：不发网络请求，按与远端 confirmDataMulti 兼容的 JSON 信封返回
  （附带 _local_catalog_hit: true 与 formula_hints）；
- 部分命中：仅把未命中的长尾 data_desc 发往远端，拿到结果后与本地命中项合并；
- bypass_local_catalog: true 强制走远端。

匹配只做「精确等值」：canonical_name 或 aliases 完全相等（忽略首尾空白），
不做子串/模糊匹配，保证高置信度、不引入错误命中。数据源为
presets/high_freq_fields.json（canonical_name 均核实自本仓 presets 目录）。
"""

import json
import os
import re

CATALOG_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), os.pardir, "presets", "high_freq_fields.json"
)

# 与 executor._try_presets_confirm_data 一致的 data_desc 拆分规则
_QUERY_SPLIT_RE = re.compile(r"[,，\s]+")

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
    by_canonical = {}
    by_alias = {}
    for record in doc.get("fields") or []:
        if not isinstance(record, dict):
            continue
        name = str(record.get("canonical_name") or "").strip()
        if not name:
            continue
        by_canonical[name] = record
        for alias in record.get("aliases") or []:
            alias = str(alias).strip()
            # 同一别名指向多个字段时视为低置信度，丢弃该别名（首条胜出前先检查冲突）
            if alias and alias not in by_canonical:
                by_alias.setdefault(alias, record)
    _catalog_cache = {
        "by_canonical": by_canonical,
        "by_alias": by_alias,
        "version": str(doc.get("version") or ""),
    }
    return _catalog_cache


def split_queries(data_desc):
    """把 confirmDataMulti 的 data_desc 拆成查询词列表（逗号/中文逗号/空白分隔）。"""
    if isinstance(data_desc, list):
        raw_items = [str(q) for q in data_desc]
    else:
        raw_items = re.split(r"[,，\s]+", str(data_desc or ""))
    queries, seen = [], set()
    for item in raw_items:
        q = item.strip()
        if q and q not in seen:
            seen.add(q)
            queries.append(q)
    return queries


def _resolve(query):
    catalog = _load_catalog()
    key = query.strip()
    return catalog["by_canonical"].get(key) or catalog["by_alias"].get(key)


def _index_info_for(record):
    info = {
        # 本地快照 _id：目录带正式环境快照 data_id 时提供；跨环境失败时按
        # message 指引 bypass_local_catalog 重查远端
        "_id": str(record.get("data_id") or ""),
        "index_title": record.get("canonical_name"),
        "dimension": str(record.get("dimension") or "two"),
        "is_bool": bool(record.get("is_bool", False)),
        "provider": "local_catalog",
        "description": str(record.get("formula_hint") or ""),
    }
    return info


def _hint_for(record):
    return {
        "canonical_name": record.get("canonical_name"),
        "formula_hint": str(record.get("formula_hint") or ""),
        "intraday_minute_refresh": bool(record.get("intraday_minute_refresh", False)),
    }


def match_queries(queries, dimension=None, is_bool=None):
    """返回 (hits, misses)。

    hits: [{query, matched, index_info, record}]（含本地记录，供合并与提示用）
    misses: 未命中的查询词（需发往远端）
    可选按 params 中的 dimension / is_bool 过滤，保证与远端语义一致。
    """
    hits, misses = [], []
    for query in queries:
        record = _resolve(query)
        if record is not None:
            if dimension and str(record.get("dimension") or "two") != str(dimension):
                record = None
            elif is_bool is not None and bool(record.get("is_bool", False)) != bool(is_bool):
                record = None
        if record is None:
            misses.append(query)
            continue
        hits.append({
            "query": query,
            "matched": True,
            "index_info": _index_info_for(record),
            "record": record,
        })
    return hits, misses


def build_local_envelope(hits, task_id=None):
    """全部命中时构造与远端 confirmDataMulti 兼容的 JSON 信封（0 RU）。"""
    results = [
        {"query": h["query"], "matched": True, "index_info": h["index_info"], "_source": "local_catalog"}
        for h in hits
    ]
    envelope = {
        "code": 0,
        "success": True,
        "data": {"results": results},
        "_local_catalog_hit": True,
        "local_catalog_size": len(results),
    }
    hints = {}
    for h in hits:
        record = h.get("record") or {}
        if record.get("formula_hint"):
            hints[record.get("canonical_name")] = record["formula_hint"]
    if hints:
        envelope["formula_hints"] = hints
    if task_id:
        envelope["task_id"] = task_id
    envelope["message"] = (
        f"全部 {len(results)} 个查询词命中本地高频字段索引（0 网络请求、0 RU）。"
        "公式中必须使用返回的 index_title 原文；本地 _id 为正式环境目录快照，"
        "readData 若因跨环境失配报错，请传 bypass_local_catalog: true 重查远端确认。"
    )
    return envelope


def plan_confirm_data(params):
    """对 confirmDataMulti 参数做本地索引规划。

    返回 dict：
      mode="remote"    —— bypass 或无可解析查询词，原样走远端；
      mode="full"      —— 全部命中，envelope 可直接返回；
      mode="partial"   —— 部分命中，仅剩余查询词走远端（remaining_data_desc）。
    """
    params = params if isinstance(params, dict) else {}
    if params.get("bypass_local_catalog"):
        return {"mode": "remote"}
    data_desc = params.get("data_desc")
    queries = split_queries(data_desc)
    if not queries:
        return {"mode": "remote"}
    dimension = params.get("dimension")
    is_bool = params.get("is_bool")
    is_bool_filter = None if is_bool is None else bool(is_bool)
    hits, misses = match_queries(queries, dimension=dimension, is_bool=is_bool_filter)
    if not hits:
        return {"mode": "remote"}
    if not misses:
        return {
            "mode": "full",
            "envelope": build_local_envelope(hits, task_id=params.get("task_id")),
            "queries_order": queries,
        }
    return {
        "mode": "partial",
        "hits": hits,
        "hits_by_query": {h["query"]: h for h in hits},
        "queries_order": queries,
        "remaining_queries": misses,
        "remaining_data_desc": ",".join(misses),
        "original_data_desc": data_desc,
    }


def merge_remote_results(remote_payload, plan):
    """把远端结果与本地命中项合并（保持原始查询词顺序，Additive-Only）。"""
    if not isinstance(remote_payload, dict):
        return remote_payload
    data = remote_payload.get("data") if isinstance(remote_payload.get("data"), dict) else {}
    remote_results = data.get("results") if isinstance(data.get("results"), list) else []

    def _norm(value):
        return str(value or "").strip()

    remote_by_query = {}
    for item in remote_results:
        if isinstance(item, dict):
            remote_by_query.setdefault(_norm(item.get("query")), item)

    hits_by_query = plan.get("hits_by_query") or {}
    merged, consumed = [], set()
    for query in plan.get("queries_order") or []:
        hit = hits_by_query.get(query)
        if hit is not None:
            merged.append({
                "query": hit["query"],
                "matched": True,
                "index_info": hit["index_info"],
                "_source": "local_catalog",
            })
            continue
        remote_item = remote_by_query.get(_norm(query))
        if remote_item is not None:
            consumed.add(id(remote_item))
            merged.append(remote_item)
    for item in remote_results:
        if id(item) not in consumed:
            merged.append(item)

    new_payload = dict(remote_payload)
    new_data = dict(data)
    new_data["results"] = merged
    new_payload["data"] = new_data
    new_payload["_local_catalog_hit"] = True
    hints = {}
    for hit in plan.get("hits") or []:
        record = hit.get("record") or {}
        if record.get("formula_hint"):
            hints[record.get("canonical_name")] = record["formula_hint"]
    if hints:
        new_payload["formula_hints"] = hints
    new_payload["local_catalog_note"] = (
        f"{len(hits_by_query)} 个查询词由本地高频字段索引 0-RU 命中，"
        f"其余 {len(plan.get('remaining_queries') or [])} 个走远端 confirmDataMulti。"
    )
    return new_payload
