# 环境依赖说明

本文档描述运行 `quant-buddy-skill` 及其子场景所需的环境配置。

---

## Python

- **版本要求**：Python 3.8+（推荐 3.11）
- **核心功能**：仅依赖标准库，无需额外 `pip install`
- **可选依赖**：`python-dateutil`（事件研究辅助）、`Pillow`（图表格式转换）、`requests`（事件新闻搜索）
- **Windows 推荐启动方式**：所有涉及中文路径的脚本加 `-X utf8` 标志

```bash
python -X utf8 scripts/call.py <工具名>
```

---

## API Key 配置

前往 https://www.quantbuddy.cn/login 登录/注册，在账户页面获取 API Key。获取后可通过以下方式配置：

1. **手动编辑**：直接打开 skill 根目录下的 `config.json`，把 `api_key` 字段改为你的 Key。
2. **本地覆盖**：在 `config.local.json` 中配置 `api_key`，优先级高于 `config.json`。该文件仅供本地使用，不应打包或提交。
3. **环境变量覆盖**：设置 `QUANT_BUDDY_API_KEY`，优先级高于 `config.local.json` 和 `config.json`。
4. **贴给 AI 助手**：在对话中把 `sk-...` 开头的 Key 发给 AI，AI 会写入 `config.json`。

若出现 `401 Unauthorized` 或 `402 Quota`，请重新获取并更新 API Key。

---

## 可选 Bocha 搜索能力

仅部分 Web 搜索辅助场景需要博查凭证；核心行情、财务、选股、回测能力不依赖该凭证。

可选配置方式（任一即可）：

- 环境变量 `BOCHA_API_KEY`
- `config.local.json` 中手动添加 `bocha_api_key`
- `config.json` 中手动添加 `bocha_api_key`

---

## 运行时输出目录

- `output/.session.json` 或 `output/.session.<key>.json`：当前 session 的 task_id（设置 `QBS_SESSION_KEY` 时使用后者）
- `output/ic_data/`：IC 扫描结果（若 workflow 触发相关能力）
- 其他 `csv / png / json / html`：运行过程中的临时或交付产物

---

## readData 批量限制

`readData` 单次调用最多传入 **10 个 data_id**。如需读取更多结果，拆分多次调用。

---

## 终端注意事项

- 终端缓冲可能导致长输出不完整显示，`call.py` 会额外写入系统临时目录下的 `gzq_out.txt`
- 若需排查，可在系统临时目录中查看该文件内容

## 新用户引导与配置向导

仅在本轮需调用脚本/工具且尚未建立 session、或上一轮已出现 401/402 认证错误时才显式读 `config.json`。`api_key` 为空 → **立即停止查数**，原样输出：

> ⚠️ 尚未配置 API Key，当前无法查询数据。
> 前往 https://www.quantbuddy.cn/login 登录/注册并获取 API Key，然后直接发给我：
> 帮我配置 APIkey：sk-xxxxxxxx

**配置向导**（用户消息含 `sk-`）：① 提取 Key 写入 `config.json` 的 `api_key`；② 输出「✅ API Key 配置成功！」；③ 自动重试被中断的查询（先 `newSession`）。运行时 401/402 → 停止，提示 Key 无效/过期/配额耗尽。**Playground 覆盖**：用户消息含独立一行 `api_key=<value>`（不回显）时，本轮工具参数追加 `"api_key":"<value>"` 临时覆盖（仅当次生效），不方便改 @file 时用环境变量 `QBS_API_KEY`。
