# query_option_contracts — 槽位合约映射与 COMEX 铜期权日报

`POST /skill/queryOptionContracts`。映射模式只读 assignment 与必要的同表前序。
国内功能需部署新增dataServer任务及配套skill_server；Skill更新不等于服务上线。

**映射模式按实际选约记录判断该模式的覆盖。** `国内期货期权-*` 的日频槽位行情包含沪深300、上证50、中证1000（IF.CFE、IH.CFE、IM.CFE）和南方中证500ETF、华夏科创50ETF、易方达创业板ETF（SH510500、SH588000、SZ159915）。价格/IV/持仓量/成交额查询走 [国内股指及ETF期权槽位行情](../workflows/cn-index-options.md)。当前接口未开放这些股指和ETF的具体合约映射；已有日频槽位行情也不能证明期权合约分钟行情或完整期权链可查。

## COMEX 铜期权日报

```sh
python scripts/call.py query_option_contracts '{"asset":"COMEX 铜期权","query_type":"daily_report"}'
python scripts/call.py query_option_contracts '{"asset":"HG.CMX","query_type":"daily_report","trade_date":"2026-12-08","revision":1}'
```

`asset` 接受铜期权名称或 HG.CMX。日期按交易所交易日，省略取最新发布日。指定日期可用非负整数 `revision` 复查某次日报修订。取回 `task_id` 用于定位调用，答案使用 `data.live_page_url` 提供该品种正式活页。

- `release.slots` 有近月（E1）、远月（E2），每组的 `ATM_CALL`、`ATM_PUT`、`25P`、`25C` 分别是平值看涨、平值看跌、25 Delta 看跌、25 Delta 看涨。`price` 是美元/磅结算价，`volume` 和 `open_interest` 为手，零为真实零值。`release` 同时给出日报版本、发布时间和六项标准期限 IV。
- `iv_30d_*`、`iv_60d_*` 分别为 30 天、60 天同一行的 `put25`、`atm`、`call25`。返回值为小数，展示为百分比时乘 100。缺值保留 `null`，可说明 `missing_reason` 或 `iv_missing_reasons`。
- `decision` 独立保存下一开盘前能用的六项。说明 `cutoff_beijing`、实际 `reference_date` 及 `decision_status`。`upstream_replay` 为供应商时间回放，只有 `observed_on_time` 有本机截止前留存证据。`unavailable` 代表无完整一组并应列出缺项，无参考日且六项全空。`pending_cutoff` 仍待截止，`missing` 无留存；不拿盘后值补齐决策值。
- `status: missing` 为没有请求日期或修订的日报，`not_ingested` 为无正式数据。非零 `code` 为请求失败，不解释为缺数。平台成功调用计 2 RU。

`daily_report` 查询完整日报。映射模式的 `slots`、`lookback_days`、`mode` 和 `option_contracts` 数据授权沿用各自参数。

## 美股及国内商品合约映射

### 何时调用

查询槽位当前对应合约、空槽或最近换约，解释拼接IV/价格/持仓量跳变时使用。
仅查IV数值不强制附加本工具；不能把拼接价变化当作持有同一合约的收益。

### 参数

- `asset` 必填，单个名称、简称或代码，如 苹果、AAPL、螺纹钢、RB、RB.SHF，按既有多字段匹配，不强制后缀。
  国内本接口按商品品种查询，不接受具体月份期货合约；股指及ETF期权的具体合约映射暂未开放，已有槽位行情不受此结论影响。歧义时按候选代码修正。
- `query_type` 必填：snapshot/window。
- `slots` 可选，省略全部八槽；1～8个不重复值：E1/E2搭配ATM-CALL、ATM-PUT、25C、25P，不传ATM_CALL。
  E1/E2遵循存储选约规则，不等于期货主力/次主力。
- snapshot禁止lookback_days/mode，每槽最多一条最新已生效记录；国内请求槽来自同日完整批次。
- window必须提供整数lookback_days:1～366，按自然日包含市场截止日期，不是交易日；mode默认daily，也可changes。
- task_id是可选追踪信息，不要求用户提供。

```json
{"asset":"螺纹钢","slots":["E1-ATM-CALL","E1-25P"],"query_type":"snapshot"}
```

```json
{"asset":"RB.SHF","slots":["E1-ATM-CALL"],"query_type":"window","lookback_days":90,"mode":"changes"}
```

美股以America/New_York当地今天为截止日；国内使用北京时间及已开始交易时段所属交易日，
有夜盘品种在夜盘开始后按下一交易日归属，节假日和无夜盘品种按交易日历及品种配置判断。
窗口起始日=截止日减N−1个自然日。公开query_type/lookback_days由skill_server转换，
各市场Celery任务仅接收ticker/start_date/end_date/slots/mode；不新增检查任务。

## 简洁结果

`data={ticker,records,notes?}`，国内另有product_id。美股保留十一项扁平字段：
trade_date/slot/contract/expiration/strike/call_put/changed/previous_date/previous_contract/previous_expiration/previous_strike。
国内增加decision_date、underlying_contract、status，仅empty行附empty_reason。

- trade_date是实际生效日，decision_date是决策日；T+1指下一交易日。不能把旧记录日期改为今天。
- underlying_contract来自真实合约规格，不用选约锚点代替、不从合约代码猜测。
- status=empty是成功查询到的空槽；合约及其规格为null，按empty_reason说明。不能跳过它找旧active合约。
- changed表示与同槽真实前序比较，无前序为null。国内active↔empty也计为变化，empty→empty不计。
  previous_date非null而previous_contract为null，表示前序为空槽；所有前序字段null表示无前序。
- changes保留窗口每槽首条基准，额外保留时is_baseline=true；日期无记录不前填。
- strike为精确十进制字符串；正常不展示审计树或固定warnings。空records不代表市场没有期权。
- 映射不代表close/IV已更新或合约仍可交易；当前修订映射不保证等同于某次历史矩阵发布批次。

## 活页持续更新

QBV使用kind:option_contracts，payload沿用公开参数。先通过bridge验证真实数据再注册，网页只嵌入grant_id/signature。
授权冻结标准品种、市场、槽位及窗口规则，取数时重新解析日期；无需公式包。
按每行真实trade_date展示，与旧行情对应时使用同日映射，不把最新snapshot合约贴到历史行情。
QBV标准合约表支持空槽、真实标的及空槽原因；实际刷新失败按已有流程保留上次有效内容并提示。
详见QBV tools/data_grant.md。

## 错误

- 400按error.parameter/error.usage修正，不原样重试；月份期货合约改用品种，歧义资产使用候选代码。
- 502是上游身份、批次或协议异常，不能补旧批次或猜测结果。
- 503可能是服务不可用、品种元数据或交易日历覆盖不足；联系维护者，不自行造交易日历。
- 504包含排队/执行/回传超时，后台任务可能还在执行，不立即重复提交。
- 未知工具/接口说明配套尚不可用，停止并如实说明。
