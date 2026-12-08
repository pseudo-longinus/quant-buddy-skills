# formula_package — 公式任务包（注册一组公式 → 凭包凭证取数）

**入口边界**：本手册面向明确的接口开发或公式包管理请求。用户要每天看行情、可刷新看板或研究活页时，先走 `workflows/quant-standard.md` 查询并给出已验证的业务答案，再走 `workflows/answer-first.md` 交接 QBV；不能用注册包代替 QBS 查询，也不能把看板设计当作首答。包注册和页面运行时选择由首答后的 QBV 流程处理。

> 把一组公式注册成一个「任务包」，得到 `package_id` + `signature`；之后**无需 API Key**，
> 凭这两个凭证就能反复取数。实际日期以返回数据为准；公式包不保证所有字段同时更新，支持通过 `use_minute_data:true` 注册盘中分钟刷新合同，但必须与验证收据保持同一模式，不能删除或改写模式字段绕过。
> 适合给**前端页面 / 第三方**做只读数据接入（如本地 HTML 直接渲染）。
>
> ⚠️ 本工具**不是**平台原生 MCP 工具，通过本地脚本 `scripts/formula_package.py` 调用，
> 走的是公式包专用 REST 端点（`/skill/registerFormulaPackage` 等），与 `runMultiFormulaBatchStream`
> 的执行/计费池**不同**。何时用它 vs 用 `runMultiFormulaBatchStream` 见文末「选型」。

## 页面归属与提交拒绝恢复

单资产盘中 OHLC 可使用 `收盘价(贵州茅台,最后一日分钟刷新)`（开盘价、最高价、最低价同理）配合 false/缺省合同，或在涉及全市场盘中刷新映射时从首次验证起统一使用 `use_minute_data:true`（服务端自动转换为分钟刷新公式并持久化）。登记时原样保留公式、完整上游依赖与 `use_minute_data` 模式；A股取价、全市场映射及派生结果按 `cn.chart:intra` 刷新，禁止修改已有收据的 `use_minute_data` 字段后复用。详见 [盘中刷新模式](run_multi_formula.md#盘中刷新模式)。

- 注册资源的 owner 由当次 API Key 决定。用于活页的公式包、数据授权必须与页面所有者一致；管理员替他人维护时也以页面原 owner 为准，不以管理员为准。
- 上传、更新或恢复返回 `PAGE_RESOURCE_OWNER_MISMATCH` 时，继续读取现有 `message`；不需要额外解析一组新字段。用页面所有者的 Key 按原 formulas、reads、begin_date 或授权查询参数重新注册，取得真实的新 ID 和 signature，交接 QBV 同时替换正文、股票实例块、卡片清单顶层及嵌套引用后重提。不能复用源凭证、仅改 ID 或删掉数据展示。
- 无法使用目标身份时联系页面管理员。管理员可用 QBV `static_page.py resource_transfer` 预览实际 owner、共享引用和计费变化；向用户说明后，取得明确确认再提交返回的 `confirm_token` 与 `confirm:true`。转接原资源后需重新提交页面；`is_test` 身份不能替代 `is_page_admin`。
- `PAGE_RESOURCE_NOT_FOUND` 需重新注册真实资源；`PAGE_RESOURCE_CHECK_FAILED` 时原样稍后重试，不因临时核验失败重复注册。签名是取数能力凭证，不豁免归属检查。
- 一键复制/另存必须为目标用户注册独立资源，保留源资源及原页面；只有管理员明确要调整原资源归属时才使用转接流程。沙箱实例本身不检查、不转接；如果使用已登记的 `sandbox_data` 数据授权，仍检查该授权归属。
- **单授权单活页约束（Data Grant）**：与公式包不同，同一个 Data Grant（`grant_id`）即使属于同一用户也**只允许绑定一个有效活页**（含软删但未撤销的 `active` 页）。若上传、更新或回滚页面返回 `DATA_GRANT_ALREADY_BOUND`，请交接 QBV 按原 `kind`/`payload` 重新注册独立 `grant_id` 与 `signature`（同任务传 `force_new: true`）并同步替换全部引用，或改为更新原已绑定的 `page_id`。

## 端点

| 操作 | 方法 + 路径 | 认证 |
|------|-------------|------|
| 注册 | `POST /skill/registerFormulaPackage` | `Authorization: Bearer <api_key>` |
| 取数 | `POST /skill/queryFormulaPackage` | **无需**，凭 `package_id`+`signature`（SSE 流式） |
| 列表 | `GET /skill/listFormulaPackages?page=&page_size=` | Bearer |
| 撤销 | `POST /skill/revokeFormulaPackage` | Bearer |
| 刷新 | `POST /skill/refreshFormulaPackage` | Bearer |

> `endpoint` / `api_key` 读 `config.json`（与其它工具同源）。`signature` 仅在**注册响应中明文返回一次**，
> 服务端不可再取出；脚本会自动落盘到 `output/formula_packages/<package_id>.json` 以防丢失。

## 调用方式（本地脚本，参数传递与 call.py 同款，避免 PowerShell GBK 截断）

```bash
# 注册（Windows 用 @file 传中文公式）
python scripts/formula_package.py register @params.json

# 取数（只需 package_id，signature 可由本地凭证自动补全）
FP_PARAMS='{"package_id":"pkg_xxx"}' python scripts/formula_package.py query

# 管理
python scripts/formula_package.py list   '{"page":1,"page_size":20}'
python scripts/formula_package.py revoke '{"package_id":"pkg_xxx"}'
python scripts/formula_package.py refresh '{"package_id":"pkg_xxx","rotate_signature":true}'
```

## 注册参数

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `formulas` | `string[]` | ✅ | 1~100 条公式（可含中间变量），每条形如 `变量名 = 表达式`。语法同 `runMultiFormulaBatchStream`（引用数据/变量用双引号，资产名不加引号）|
| `reads` | `object[]` | ✅ | 1~20 个**对外产出**及其读取模式，见下 |
| `begin_date` | `number` | ❌ | 公式计算起始日（裸整数 `YYYYMMDD`） |
| `use_minute_data` | `boolean` | ❌ | 默认 `false`（省略）；仅盘中/当前分钟/当日未收盘场景设为 `true`，服务端自动映射全市场分钟刷新数据源与单资产末日分钟刷新并按盘中策略重算；历史/回测/财务保持 `false` 或省略 |
| `ttl_days` | `number` | ❌ | 有效期（天），默认 365 |
| `intents` | `string[]` | ❌ | 可选意图描述，透传给执行引擎 |

### `reads[]` 元素

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `output` | `string` | ✅ | 产出标识 = 某条公式左侧变量名（如 `AG_ret = ...` 的 `AG_ret`）|
| `read_mode` | `string` | ✅ | 该产出读取模式，见下表 |
| `mode_params` | `object` | ❌ | 模式参数；`last_day_stats` / `last_column_full` 可选 `date` 或 `offset`，`range_data` 必填 `lookback_days` |

> - 未列入 `reads` 的公式 = 中间变量，只计算不对外。
> - **每个 `output` 只能指定一个 `read_mode`**；同一产出写两条会导致注册失败。
> - 不同产出可用不同模式与参数。

### 读取模式与 `result.data` 结构

| read_mode | 适用 | `mode_params` | 取数返回的 `data` 关键字段 |
|-----------|------|---------------|---------------------------|
| `last_day_stats` | **1维最新值**；2维仅限统计摘要/有限 Top 值 | `date` 或 `offset`（互斥，可选）；2维 `top_values` 数量不是注册参数 | 2维：`last_day_stats.{date,top_values[],valid_count,...}`；**1维：`last_value.{date,value}`** |
| `last_column_full` | **2维完整截面列**；不要用于1维单值 | `date` 或 `offset`（互斥，可选）、`max_rows`、`allow_zero_values` | 2维：`last_column_full.{date,values[],returned_rows,valid_rows,is_truncated,...}`；1维原始返回是截至目标日的有效时间序列 |
| `last_valid_per_asset` | 2维截面 | `max_rows`（默认8000） | 每个资产最后一个有效值（跨市场对齐）；不支持 `date`/`offset` |
| `range_data`（滚动窗口）| 1维序列 / 2维 | `lookback_days`✅（回溯天数，区间=`[今天-N, 今天]`）、`assets`、`max_cells`、`nan_handling`(`keep`/`fill_forward`/`drop_rows`) | `range_data.{dates[],values[],series_name}`（非交易日为 `null`）；不支持 `date`/`offset` |

> **单列日期参数**：`date` 接受 `YYYYMMDD` 或 `YYYY-MM-DD`，读取不晚于该日的最近有效数据；`offset` 是相对每次查询当天的自然日偏移（`0`=截至今天，`1`=截至昨天），不是第 N 个交易日，也不是相对注册日。两者不能同时传。不传时继续按原模式读取最新数据，旧请求与返回结构不变。
>
> `range_data` 是**滚动窗口**：注册时只给 `lookback_days`（如近一年=365、近半年=180），取数时服务端现算成 `[今天-lookback_days, 今天]`。任务包是 live 看板数据源，这样窗口才会随时间滚动到最近 N 天，而不是停在注册那天。旧版 `start_date`+`end_date` 仍兼容（按跨度滚到今天），但**不要再指定绝对 `end_date`**——那对 live 场景是错误用法。

## 取数（SSE）

`POST /skill/queryFormulaPackage`，body 仅 `{package_id, signature}`，永远返回 `text/event-stream`：

| event | 含义 |
|-------|------|
| `result` | 单个产出数据（每产出一条）：`{output, read_mode, data_id, data}` |
| `progress` | 重算进度（仅数据陈旧时出现） |
| `done` | 全部完成：`{code,stale,recomputed,summary}` |
| `error` | 出错并关闭流：`{code,message}` |

`scripts/formula_package.py query` 已封装 SSE 解析，返回组装好的
`{code, outputs:{<output>:{read_mode,data_id,data}}, progress, done}`。

**浏览器直连**（取数无需 api_key、已支持跨域，用 `fetch` 读流，**勿用 `EventSource`**）：
见 `recipes/formula-package.md` 的 HTML 示例与对外接口文档 §3。

## 错误码（节选）

| code | 场景 |
|------|------|
| `REGISTER_FAILED` | 参数非法 / 公式执行失败 / 产出未生成 |
| `PARAMS_REQUIRED` | 取数缺 `package_id` 或 `signature` |
| `PACKAGE_NOT_FOUND` / `PACKAGE_EXPIRED` / `PACKAGE_INACTIVE` | 包不存在 / 过期 / 已撤销 |
| `SIGNATURE_INVALID` | 签名校验失败 |
| `OWNER_QUOTA_EXCEEDED` | 所有者配额耗尽 |
| `OWNER_INSUFFICIENT_POINTS` | 服务端开启活页计费强制校验且所有者积分余额为负，触发重算的取数被拦截 |

## 计费

注册按公式条数计费；通过 `queryFormulaPackage` 取数时，**纯读缓存 / 并发合并 / 失败均 0 RU**；仅触发重算且实际重算成功的公式按日频/盘中分钟频单价计入 **任务包所有者积分**（取数方不消耗自己配额、也无需 API Key）。开启 `enforce` 且所有者余额为负时返回 `OWNER_INSUFFICIENT_POINTS`。

## 选型：何时用公式包 vs `runMultiFormulaBatchStream`

| 用公式包（本工具） | 用 `runMultiFormulaBatchStream` |
|--------------------|-------------------------------|
| 要把一组结果做成**长期、可重复、对外只读**的取数接口（前端页面、看板、第三方接入）| 一次性问答 / 即时计算，会话内拿到 `data_id` 即用 `readData` |
| 取数方**不该持有 api_key**（如浏览器本地 HTML 直连）| 调用方在本 skill 内、已有 session 与 api_key |
| 需要「数据更新→自动重算→永远最新」的语义 | 手动重跑公式即可 |

> 详见对外接口文档：`docs/formulaPackage 相关文档/对外接口文档.md`；端到端示例：`recipes/formula-package.md`。
