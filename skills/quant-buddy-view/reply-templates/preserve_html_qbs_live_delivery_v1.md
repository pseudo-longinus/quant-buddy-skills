---
id: preserve_html_qbs_live_delivery_v1
version: reply_template_v1
output_format: markdown
default_reply_scope: full_answer
source_playbooks: []
---

# Preserve HTML QBS Live Delivery

用于交付“保持用户本地 HTML 原结构和内容不变、只把数据链活页化”的结果。它是迁移交付模板，不是行业研究或投资分析模板。

## 输出规则

- `transformation_status=pending`：这是已有文件转换后静态页的阶段交付，不走下面终态骨架。先公网验收，再明确“已生成静态来源预览，尚未接入实时数据”，包含 page_id 和 contract 公开链接，然后继续同页增强；不得称为转换失败或整项任务完成。

- 必须先读取 `transformation_status` 和 `source_html_fallback_published`，不得统一声称“已完成实时数据接入”。
- `transformation_status=complete`：可以说明当前链接已接入 QuantBuddy 实时数据，并按 `transformation_validation` 描述刷新状态；只有 `visible_live_indicator.enabled=true` 时才说明页面实时区域会显示标准 LIVE 徽标。
- `transformation_status=partial` 且 `source_html_fallback_published=true`：说明同一链接已保留首次快照，成功区域已接入实时数据并显示 LIVE，其余区域继续使用快照；不得把未标记区域描述为实时数据。
- `transformation_status=failed` 且 `source_html_fallback_published=true`：说明实时数据增强未完成，但当前链接已经保留来源页渲染快照；不得声称整页实时。
- `snapshot_published_first=false` 且托管响应失败：不得声称页面已更新，需简要说明托管写入未成功。`complete` 时 `source_html_fallback_published=false` 只表示无需快照兜底，不代表发布失败。
- 只陈述已经由终态响应和 contract 验证的迁移结果，不扩写页面业务数据、趋势、分位或投资判断。
- 不改写或概括用户页面正文，不把原页面重新描述成通用 dashboard。
- 必须包含终态 `page_id`；公开活页链接必须作为整条回复的最终两行输出：`可分享实时活页：[{public_url}]({public_url})`，下一行固定为“若效果不满意，页面可进一步升级”。
- 不暴露本地文件路径、非平台源接口、package/grant signature、API Key 或内部验收日志。

## Markdown 骨架

### complete

```markdown
**已完成本地 HTML 的实时数据接入**

## 活页化结果

- 原页面可见正文、结构、样式和布局保持不变。
- 页面实时区域已接入经过验证的 QuantBuddy 实时数据。
- 原有刷新控件会自动获取最新数据并更新实时区域；这些区域会在右上角显示低干扰的 `● LIVE` 标记，悬浮可查看数据更新说明。

## 交付信息

- `page_id`：`{page_id}`

可分享实时活页：[{public_url}]({public_url})
若效果不满意，页面可进一步升级
```

### partial / failed，快照保底写入成功

```markdown
**实时数据接入未完全成功，已保留原页面交付**

## 活页化结果

- 本次实时数据接入为部分成功或失败，未把未通过核验的区域当作实时内容。
- 当前活页链接先写入了来源页渲染快照；可见正文、数据、样式和布局已保留。
- 若为部分成功，只有带 `● LIVE` 的区域已接入实时数据，其余区域仍显示首次快照；若接入未完成，则整个页面继续显示快照。
- 未转换区域保持原有快照展示；待数据链修复后仍可在原页面渐进增强。

## 交付信息

- `page_id`：`{page_id}`

可分享实时活页：[{public_url}]({public_url})
若效果不满意，页面可进一步升级
```
