# 金融资讯搜索与来源目录

优先调用同名原生工具；宿主没有原生绑定时，使用 `scripts/call.py`。沿用 QuantBuddy Skill API Key 配置，不在参数、输出或脚本中展示密钥。

```bash
python scripts/call.py search_financial_news @news-params.json
python scripts/call.py list_financial_news_sources '{}'
```

`news-params.json` 示例（北京时间午间，含起止）：

```json
{
  "query": "午间发布的中国半导体产业政策和上市公司公告",
  "doc_type": "news",
  "start_time": "2026-12-08 11:30:00",
  "end_time": "2026-12-08 12:59:59",
  "sort_by": "time_desc",
  "limit": 20
}
```

## 如何传参

| 参数 | 口径 |
| --- | --- |
| `query` | 必填，1–500 字。优先写明确主题、事件或要核实的事实。 |
| `doc_type` | `news`（默认）、`report` 或 `all`。研报范围看实际来源与 `warnings`，不能当作中文券商研报全库；当前未开放研报源时返回空及提示。 |
| `start_time` / `end_time` | 支持日期、日期时间或带时区 ISO 时间；无时区按北京时间。纯日期端点补到当天的起止。希望查特定盘中窗口时两端都传具体时分秒。 |
| `lookback_days` | 1–365；仅在不传 `start_time` 时生效，默认 7 天。 |
| `keywords` / `exclude_keywords` | 可选的正向 / 排除关键词数组，各最多 20 个。 |
| `sources` | 可选来源别名数组。先查目录再传；未指定表示不限制到某个来源。 |
| `sort_by` | `relevance`（默认）或 `time_desc`（语义召回后才按时间排序）。 |
| `min_score` | 0.40–0.95；省略时服务端可在命中较少时放宽阈值。它是检索相关度，不是市场影响力。 |
| `limit` / `dedupe` | 1–50（默认 20）；默认开启跨源去重。 |

## 返回与边界

- `POST /skill/news/search` 返回 `data.items` 和 `data.meta`。区分 `publish_time` 和 `ingested_time`，不要将任何一个写成实际预警发现时间。查询窗口使用 `published_timestamp`；窄窗口验收时检查 `data.meta.time_range.time_field`。
- `GET /skill/news/sources` 返回来源分组和 `source_key`。来源名称以本轮真实响应为准；链接缺失时不要猜造。影响较大的政策、监管或公司事项，优先核对原始文件。
- 语义检索不能遍历全量资讯：`data.total` 是返回条数，不是窗口内的总数。触及上限时明确标注可能漏项；不把无命中写成“没有消息”。不是实时订阅或定时推送接口。

## 计费

- 搜索按每次成功请求 **1 RU**，含合法空结果；一次请求内的阈值补搜、内部重试不另计。鉴权、参数、限流、余额不足或搜索失败不扣 RU。避免为同一问题无理由重复发起付费搜索。
- 来源目录 **0 RU**。外部付费账号返回的 `billing.charged_points` 是实际积分扣款，不是 RU；免费账号遵循平台计费策略。不足时返回 HTTP 402；不要自动重复。
