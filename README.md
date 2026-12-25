# Collaboration Review · AI 协作复盘

简体中文 · [English](README_EN.md)

如果你每次让 Codex 改界面，都要再提醒一句“用真实数据打开看看”，这条要求值得写进项目规则吗？还是只有某个页面需要这样检查？

Collaboration Review 是一个 Codex Skill。它从历史对话中找出反复出现的纠正、重复操作和有效做法，结合具体案例和反例，帮你判断哪些值得长期保留。你可以打开原对话核对，再决定是否采纳建议。

**使用前请先了解[隐私与数据处理](PRIVACY.md)。** 预览会在本机读取历史正文。确认复盘后，当前模型会收到部分对话摘录。范围可能跨多个项目，目前没有按项目排除的选项。

## 安装

以下步骤适用于 Windows 和 PowerShell。需要能访问本机会话文件的 Codex 环境，以及 Python 3.14 或更高版本。脚本只使用标准库，其中 `compression.zstd` 用于读取压缩会话。

下载并解压项目，或克隆仓库。在包含 `SKILL.md` 的目录打开 PowerShell，先检查 Python 环境。

```powershell
python --version
python -X utf8 -c "from compression import zstd; import sqlite3"
```

如果导入成功，执行以下命令安装到 [Codex 用户级 Skill 目录](https://developers.openai.com/codex/skills/)。

```powershell
$dest = Join-Path $HOME '.agents\skills\collaboration-review'
if (Test-Path -LiteralPath $dest) { throw "目录已存在，请先检查已有版本：$dest" }
New-Item -ItemType Directory -Path $dest -Force -ErrorAction Stop | Out-Null
Copy-Item -LiteralPath 'SKILL.md', 'agents', 'scripts' -Destination $dest -Recurse -ErrorAction Stop
```

安装后应能直接找到 `$HOME\.agents\skills\collaboration-review\SKILL.md`。安装目录是独立副本，更新源码后需要同步更新这三个条目。更新前请保留自己的修改。

## 第一次复盘

在 Codex 中新开一个对话，发送以下内容。

```text
$collaboration-review
```

1. **查看预估。** 首次预览统计最近 30 天内符合条件的会话数、对话轮次和预计输入 Token。估算只覆盖摘录材料，不包含提示词、工具、推理、输出和回查等开销，不能用作费用上限。只想看预估，到这里就可以停下。
2. **确认开始。** 在同一对话下一条消息中回复“确认开始这次复盘”。Codex 会分批分析材料，核对案例，最多提出 5 条建议。没有足够证据时可以一条也没有。
3. **反馈建议。** 例如“这条只适用于前端项目，先记下来，不修改规则”。采纳建议和实际修改配置分开处理。Skill 要求先确认具体改动，再执行。

下次复盘会跳过已完成的轮次，也能发现旧会话中的新消息。中途停止后，重新预览并确认即可继续处理未完成的内容。只想了解进度时，可以问“查看协作复盘进度，不开始新的复盘”。

## 示例

以下是虚构的复盘结果，实际建议会附上可核对的对话链接。

> 三次界面修改都通过了代码测试，但你打开页面后才发现长标题被截断。另一次使用长标题样本预览时，Codex 在交付前就发现了问题。
>
> 建议在这个项目的 AGENTS.md 中补充一条要求，修改列表界面后，用长标题和空数据各检查一次。每次需要多做两次预览，可以减少你手动检查和退回修改的次数。

## 常见问题

- **找不到 Skill**　检查安装目录是否多嵌套了一层，重启 Codex 后再打开新对话。
- **提示缺少会话或账号标识**　请在当前 Codex 对话中调用。脚本依赖 `CODEX_THREAD_ID` 和本地会话头中的账号信息。仅安装 Python 或在普通终端运行脚本无法提供这些信息。
- **预览后材料发生变化**　重新预览，确认新的统计结果后再开始。复盘期间请使用同一账号。
- **兼容性**　脚本依赖 Codex 的本地会话格式。格式变化可能导致部分文件被跳过或无法启动。macOS 和 Linux 的安装与运行尚未验证。
- **卸载**　移除上述用户级安装目录后重启 Codex。复盘记录单独保存，清理方法见[隐私说明](PRIVACY.md#卸载与清理)。

## 许可

代码和文档按 [MIT 许可证](LICENSE) 发布。
