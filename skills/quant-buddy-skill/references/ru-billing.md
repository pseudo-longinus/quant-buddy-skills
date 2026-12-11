# RU 计费体系

> 更新于 2026-04-15。统一 RU（Resource Unit）体系，所有端点共享一个 RU 池。
> 每个请求按端点类型 + 请求参数动态扣减 RU（1～26 RU）。
> 规划流程时优先减少冗余调用。

---

## RU 权重速查表

| 工具 | 模式 | RU 消耗 | 说明 |
|------|:---:|:---:|------|
| `search_functions` | fixed | 1 | |
| `get_card_formulas` | fixed | 1 | |
| `upload_preview` | fixed | 1 | |
| `upload_confirm` | fixed | 1 | |
| `download_data` | fixed | 1 | |
| `render_kline` | fixed | 1 | |
| `re_render_chart` | fixed | 1 | |
| `queryMacro` | fixed | 1 | 宏观及一维指标直读（纯 DB 查询） |
| `search_financial_news` | fixed | 1 | 每次成功检索（含空结果）；被拒绝或搜索失败为 0 RU，内部补搜不额外计费 |
| `list_financial_news_sources` | free | 0 | 查询支持的资讯来源 |
| `read_data` | fixed | 2 | |
| `search_similar_cases` | fixed | 5 | |
| `assets_db` 本地资产库 | deferred | 1～6 × 意图数 | DB 精确匹配 1 RU，LLM 路径 6 RU |
| `confirm_data_multi` | deferred | 1～26 × 意图数 | DB 精确匹配 1 RU，LLM 路径 26 RU |
| `run_multi_formula` | dynamic | **7 × 公式数** | 单次最多 20/30/40 个（free/plus/pro） |
| `scan_dimensions` | dynamic | **12 × 维度数** | 全维度(8) = 96 RU |
| `render_chart` | dynamic | **1 × 线数** | 如 3 条线 = 3 RU |

> **deferred 模式**：先预扣 1 RU/意图，请求完成后按实际路径补扣差额。
> **错误请求**：按工具自身合同结算。金融资讯搜索被拒绝或失败为 0 RU；不要用通用失败路径的 1 RU 上限覆盖明确的工具规则。

---

## 配额池说明

| 池 | 重置方式 | 说明 |
|------|------|------|
| **窗口 RU** | 个人滚动（最早请求 +4h） | 不是全部一次恢复，按请求逐批恢复 |
| **日 RU** | 每天 00:00（北京时间） | 次日零点统一重置 |

---

## 场景成本参考

| 场景 | 典型 RU 消耗 |
|------|:---:|
| 单只股票价格/PE/PB | ~3 RU |
| 条件选股（1 条公式）| ~10 RU |
| 条件选股+回测（5 公式）| ~37 RU |
| IC 全维度扫描 | 96 RU |

---

## 活页取数缓存与计费

活页通过 `queryDataGrant` / `queryFormulaPackage` 免 API Key 刷新数据时遵循以下缓存与计费规则：

- **0 RU 豁免场景**：命中缓存、并发单飞等待（singleflight）、Stale 降级返回以及取数失败，一律计为 **0 RU**（不扣取积分）。
- **计费场景**：
  - **Data Grant**：仅缓存未命中且取数成功时，按各 `kind` 对应单价（含盘中分钟频特惠单价 `minute_promo_ru`）计入**授权所有者**的积分；
  - **Formula Package**：仅实际触发重算且重算成功的公式按日频 / 盘中分钟频单价计入**公式包所有者**的积分，未重算的纯读缓存公式 0 RU。
- **欠费拦截**：当服务端启用强制扣费（`enforce`）且资源所有者积分余额为负时，需要消耗积分的未命中缓存/重算请求会直接返回 `OWNER_INSUFFICIENT_POINTS`，页面与调用方应展示明确提示并停止自动重试（访客侧不消耗自己配额）。
