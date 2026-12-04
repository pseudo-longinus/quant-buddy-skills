# 活页语义区块

区块按研究内容划分，如估值对比、财务表现和风险提示。表格、图表、折叠状态和视觉风格不决定区块身份。所有新建的可编辑活页（无论是否选择预设风格）均默认启用本协议，便于 Agent 理解页面结构与后续定点维护；存量未声明旧页与文件原样托管沿用原流程。

- 在页面根标签声明 `<html data-qb-page-blocks="1">`。独立业务区块用 `section`、`article` 或 `aside`，编号采用 `blk_` 加稳定的英文标识。
- 每个区块使用唯一 `id`、指向区块内标题的 `aria-labelledby`，以及给 Agent 看的简短 `data-block-purpose`。区块不可相互嵌套；不要给普通版面容器加 `blk_`。初次出页或明确新增时，由生成器为区块分配页内唯一的语义 ID；ID 随该版本 HTML 保存，不按标题重算。
- 改名、移位、换样式时保留原 `id`。新增区块才使用新 `id`；删除后不复用。以当前活页实物为准，先 `download` 查看返回的 `page_blocks`，避免用旧对话里的标题或锚点改错区域。

```html
<section id="blk_hero" aria-labelledby="hero_title" data-block-purpose="页面标题、研究范围与核心结论">
  <h1 id="hero_title" data-qb-page-title>标的观察与核心结论</h1>
</section>
<section id="blk_valuation" aria-labelledby="valuation_title" data-block-purpose="比较当前估值与历史区间">
  <h2 id="valuation_title">估值对比</h2>
  <!-- 区块内普通子容器请用 class，不要给内部 <div> 或子区域加 id="blk_*" -->
</section>
```

收到「修改一下估值对比」「把风险提示改短」这类请求时：

1. 先用 `interpret` 确认目标活页及维护权限，再 `download`。用当前目录的标题、用途和必要的正文上下文判断目标。只能使用目录中实际存在的 ID。若「估值」同时可能指报价与估值、估值走势或字段明细，列出可能的选项请用户指明，本轮不写入。未启用协议的旧页不猜锚点；有明确位置可用原同页维护流程，无法唯一定位时先问。
2. 目标唯一时，在当前任务和轮次下执行 `static_page.py download '{"page_id":"page_xxx","target_block_id":"blk_valuation","expected_current_version_id":"目录返回的版本ID","save":"output/valuation-base.html"}'`。返回 `target_block`；用这次下载的文件作为底稿，只编辑选中区块的必要内容。保留原编号、位置、其他区块、整页风格和未要求的数据绑定。明确要求多块、移动或新增时，按对应路径处理，不使用单块锁定。
3. 照原发布路径执行。定点发布核对当前版本及其 HTML 哈希、所有区块的原顺序和其他区块内容。追加、改错块、目标没变或编辑基线已变，均不写入。版本说明记录 `更新「估值对比」`；现有自动跳转仍只用于新增区块。

`download` 的 `block_edit_rule` 提供本轮操作指引。`prepare_maintenance` 的 `block_changes` 是本地候选与原版本的差异预览，`block_edit_review.locked` 表示本轮是否锁定了单个区块。发布前根据用户意图核对差异；明确新增时连旧区块的显示序号也应保留。预览不表示已写入。

在 WebAgent 当前轮，若「把日期那块改一下」这类短指代匹配多个区块的标题或用途，下载会返回 `block_target_clarification`；锁定及同页写入会返回 `BLOCK_EDIT_TARGET_AMBIGUOUS`。请列出候选标题并等下一轮确认。此门禁只处理能从目录识别的歧义；其他语义歧义仍须先询问。

同页编辑要沿用下载返回的 `current_version_id`。已有执行计划时，经 `prepare_maintenance`（适用时）和 `publish_verified` 验收发布；无计划的直接编辑经 `update` 和 `verify_published` 收口。候选与原版本的 HTML 完整性通过检查后，区块变更写入原有 `change_note` 字段。历史字段上限 200 字，超长时注明余下区块数量。首次为旧页补锚点不作为新增区域。若旧页和候选均已声明协议，发布前后通过稳定编号判定新增、更新和移除。

本轮当前版本通过公开验收及回复校验后，才可以交付定位信息。测试候选默认选择页面顺序中的第一个新增区块；没有新增时不发送自动定位目标。使用标准 `<details>`，或具有唯一 `button[role="tab"][aria-controls]` 控件的 `role="tabpanel"`，可在定位时自动打开。预设风格与区块协议配合，见 [活页预设风格](page-style-presets.md)。普通文件原样托管遵循原有流程。
