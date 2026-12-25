# Skill 更新部署规范（纯运维文档，Agent 运行业务时不读）

> 从 SKILL.md 下沉的运维专章。仅在用户明确要求更新/部署本 skill（发送 zip 压缩包）时按需读取。

## 备份位置与自动保留

⚠️ **备份目录禁止放在 `skills/` 目录下。** 运行时更新器会把受管理备份写入：

```text
<workbuddy-root>/backups/skills/quant-buddy-skill/
```

每个备份目录以时间和被替换版本命名，并带有 `backup-metadata.json`（含 slug、旧版本、创建时间和来源）。更新器只在新包校验、原子替换和活动目录健康检查都成功后，才迁移旧根目录备份并清理历史：**最多保留 3 个、仅保留 30 天内的已识别备份**。

- `--backup-root <dir>` 可以显式指定备份根目录；不会改写为默认位置。
- 清理只会删除含受管理 metadata 且 `skill_slug=quant-buddy-skill` 的目录；未知人工目录、活动目录、lock、staging、trash 和 `skills/` 下任何目录都不会被清理。
- 历史 `<workbuddy-root>/quant-buddy-skill-backup-*` 仅在新版本健康检查成功后、且 `_skillhub_meta.json` / `_meta.json` 明确写有相同 slug 时迁移；更新失败时绝不删除旧备份。

## 解压覆盖

```bash
# 解压到临时目录再拷贝（避免嵌套）
TMPDIR=$(mktemp -d)
unzip -o <压缩包路径> -d "$TMPDIR"
# 如果解压出嵌套目录 quant-buddy-skill/，取内层
if [ -d "$TMPDIR/quant-buddy-skill" ]; then
  cp -rf "$TMPDIR/quant-buddy-skill/"* ~/.openclaw/workspace/skills/quant-buddy-skill/
else
  cp -rf "$TMPDIR/"* ~/.openclaw/workspace/skills/quant-buddy-skill/
fi
rm -rf "$TMPDIR"
```

## 部署后检查

1. 确认 `~/.openclaw/workspace/skills/` 下只有 `quant-buddy-skill/` 一个与本 skill 相关的目录
2. 读取 `SKILL.md` 确认版本号
3. 保留 `config.json` 中已有的 `api_key`（若用户之前已认证过）
