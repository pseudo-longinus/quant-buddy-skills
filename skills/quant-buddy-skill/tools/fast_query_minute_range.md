# fast_query_minute_range — 单资产历史跨日分钟 CSV

真实工具名 `fast_query_minute_range`，后端 `POST /skill/fastQueryMinuteRange`。原生工具可用时直接调用；没有原生绑定时才按现有 CLI fallback 使用 `scripts/call.py fast_query_minute_range @params.json`。新增声明不会自动更新宿主已经加载的工具列表；服务端也须包含该路由。

## 什么时候用

用户要某个资产历史日期/跨交易日的原始1分钟数据、历史分时或分钟CSV下载。不要把它降级为日频 fast_query，也不要用单日 fast_query_minute 冒充历史区间。

| 场景 | 工具 |
|---|---|
| 当前/最近完整交易日分钟 | fast_query_minute，保留 fields |
| 单资产历史分钟窗口 | fast_query_minute_range，不提供 fields |
| 多资产/全市场、每日分钟窗口、真实交易日滚动 | [fast_query_minute_range_multi](fast_query_minute_range_multi.md)，不传tickers/fields/format |
| 最新标量、日频窗口 | fast_query snapshot/window，保留 fields |

先按资产库规则确认唯一资产。接口原始返回1分钟长表，不支持多资产、日内时分筛选、自动复权或在服务端直接请求30分钟。用户需要30分钟K线时，先取1分钟CSV并使用本Skill的受控聚合脚本生成派生30分钟产物；不得修改manifest中的interval字段冒充30分钟原始数据。

## 分钟历史覆盖（调用前必查）

先阅读 [分钟行情支持范围与越界提示](../references/minute-data-coverage.md)。A股股票最早 **2015-01-05**（部分历史段如 2016-10~2020-12 补数中可能为空），美股股票最早 **2026-05-13**，国内期货/沪深指数最早 **2005-01-04**（申万指数 `.SI` 当前最早 **2026-11-27**），港股股票 **2026-05-20**；境外期货主力连续已支持，分钟起点按ticker区分（见分钟覆盖参考）；美国/香港指数及香港期货暂不支持。请求早于对应起点时必须先提示：全窗口越界不调用，部分重叠说明缺失区间、保留原请求窗口并如实交付可用部分。不得将返回的首条数据夸大为完整历史覆盖。

## 参数

| 参数 | 规则 |
|---|---|
| asset | 唯一资产名称/ticker，非数组 |
| start_date + end_date | 成对的 YYYY-MM-DD，双端包含；end_date 必须早于起点加三个日历月（夹紧月末） |
| start_offset / end_offset | 与绝对日期互斥；-70至-1整数**自然日**偏移；默认昨天。仅start_offset时终点-1，仅end_offset时为该单日 |

禁止 fields、format、remove_nan、window_days、trade_date、assets。返回固定CSV全列、全行，不按缺失值过滤；不能只改manifest假装已经裁列。原两个工具的 fields 不受此变化影响。

日期不得包含**市场当地今天或未来**（即使今天已经收盘）；最终时区/日期边界以服务端为准。休市日可返回空，不自动改查更早交易日。task_id/turn_id/user_query 由既有追踪通道透传，不参与行情或缓存键。

```json
{"asset":"SH600519","start_date":"2026-06-01","end_date":"2026-06-30"}
```

```json
{"asset":"C.DCE","start_offset":-5,"end_offset":-1}
```

## 返回与CSV消费

```json
{
  "code":0,
  "data":{
    "status":"ok","query_type":"minute_range","interval":"1min",
    "data_scope":"historical","mode":"csv","ticker":"C.DCE","timezone":"Asia/Shanghai",
    "start_date":"2026-06-01","end_date":"2026-06-30",
    "shape":[100,8],"csv_url":"https://example.invalid/history.csv",
    "csv_expires_at":"2026-09-16T02:00:00Z"
  }
}
```

示例仅表达结构。`columns` 可缺省，以实际CSV首行表头为准，不猜固定六列。**CSV是长表 `trade_date,timestamp,open,...`，不是日频的 `ticker,name,<dates...>` 宽表**；不能用 fetch_fastquery_csv.py 的宽表模式解析它。

下载文件即可满足纯导出请求；需读取完整数据时，把工具JSON响应存为本地文件，使用专用受控读取器：

```bash
python scripts/fetch_minute_range_csv.py @output/minute-manifest.json --output output/minute-data.json
```

在 skill 根目录运行；manifest和输出均放在本skill/output内，可为这些文件使用绝对路径。该脚本只消费返回的签名URL，不会重新取数；输出完整数据文件与SHA256收据，不把整份分钟矩阵刷到终端。保留所有列、全空行情行、null及扩展列；不复权、不补0。此产物为 `qb_minute_range_artifact_v1`，不是日频series capsule，不能冒充旧日频胶囊交给活页构建器。

`timestamp` 是UTC秒；显示时按 timezone 转换。`trade_date` 是交易日归属，期货夜盘自然日可能不同，换月必须按 trade_date 匹配。

## 30分钟派生

上游只返回原始1分钟数据。完成 `fetch_minute_range_csv.py` 物化后，如用户需要30分钟K线，使用：

```bash
python scripts/resample_minute_bars.py @output/minute-data.json --output output/minute-30m.json
```

聚合按返回的 `timezone` 将UTC时间戳转换为本地时间，并以 `trade_date + 本地半小时桶` 分组；OHLC取首/最高/最低/末，volume/amount求和，open_interest取桶内最后一个有效值，扩展列取最后一个有效值。输出标记 `interval=30min`、`source_interval=1min`、`derived=true`，保留原请求区间和警告。期货夜盘仍按 `trade_date` 归属，不能按UTC自然日重分组。

## 附加信息与错误

- 连续期货附 `roll_events`，新版按 `columns` 读取 `decision_trade_date,effective_trade_date,old_contract,new_contract,old_close,new_close`，保留全部字段。事件按生效日筛选，决策日可能早于窗口起点；两条close是**决策日**各自合约的未复权日频收盘价，不是生效日收盘或分钟换仓价。原始分钟不变；需要连续参考分钟时，按 [连续期货口径](../references/continuous-futures.md) 的加法价差算法另建派生序列。
- 少量分钟缺失、端点或日分钟量价不齐，按日期/字段/路径标告警并继续可用部分，不作为整段窗口失败理由；直接依赖缺失bar的交易路径标未知，不补0、不删端点凑量。详细对账条件和影响范围见上述参考。
- 股票 `adjustment` 仅覆盖请求窗口内的变动事件，原始分钟价格未复权（不改 `volume`/`amount`），不承诺全历史复权链；复权公式及口径（`adj_event` 与 `split` 区分）见 [fast_query_minute_range_multi](fast_query_minute_range_multi.md#股票跨日复权adjustment)。
- 换月查询失败/超时/格式异常只附 warnings/roll_events_error；主行情成功则继续使用CSV，不把警告当作工具失败，也不伪造“无换月”。窗口查询不需要手工回看6/12/24个月；该策略仅供服务端确认单日具体合约。
- 明确空结果：empty=true、csv_url=null、shape=[0,0]，不是系统错误，也不是0价格。
- 直接调用每个认证用户滚动12小时最多10次，缓存命中也计次；Data Grant试跑/刷新/页面查询不计该专属次数。超限按 Retry-After 等待，不换key或拆请求规避。
- 行情CSV结果缓存12小时；附加事件成功短缓存60秒、失败不缓存。链接失效先通过原工具/Grant重新取得有效manifest，不能延长字符串中的到期时间或循环访问旧URL。
- 404表示后端路由/版本接入未到位，不能声称该资产无数据；CSV_EXPORT_FAILED需核对真实链接寿命；这些与仅附加换月失败不同。

要做实时取数活页：交给 quant-buddy-view 的 `data_grant`，kind=`fast_query_minute_range`。公开页面用Grant签名，不嵌API Key，不把一次性CSV URL当成长期数据源。绝对窗口保持固定，offset授权每天按市场日期滚动；本工具始终不包含今天。

## 外盘期货支持

支持CME Group主力连续；新增资产清单、逐ticker起点、Chicago会话日及本工具请求示例见[外盘期货分钟覆盖](../references/minute-data-coverage.md#外盘期货主力连续)。沿用本工具参数与返回合同，不添加Celery内部参数；单资产接口不传market，多资产全市场可用market=os_future。

外盘换月/合约信息的返回位置、日频拼接边界及上游版本依赖见 [外盘换月入口](../references/continuous-futures.md#外盘换月返回入口2026-11-20-更新)。分钟单资产区间读取 `roll_events`，RangeMulti 仅解析去重后单资产时读取 `roll_events`，多资产/`market` 不返回；单日 `contract_info` 为所选分钟会话来源合约；日频 `fast_query` 对 14 个自聚合品种按各自起点起提供 `future_context`（无换月记录的历史段不提供）。缺字段不表示无换月。
