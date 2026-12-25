# Collaboration Review for Codex

[简体中文](README.md) · English

How often do you have to remind Codex to check a UI change with realistic data? Should that become a project rule, or does it only matter for one screen?

Collaboration Review is a Codex skill that looks through past conversations for repeated corrections, recurring manual work, and practices that helped. It checks examples and counterexamples, then links back to the original conversations so you can decide which suggestions to adopt.

**Before you start**, the preview reads conversation text locally. Once you confirm, Codex sends selected excerpts to the current model. A review can span multiple projects on the same account, including archived conversations. You cannot exclude individual projects. Read [Privacy and storage](#privacy-and-storage) before running the skill.

## Install on Windows

You need PowerShell, a Codex environment with access to local session files, and Python 3.14 or later. The script uses only the Python standard library, including `compression.zstd` for compressed sessions.

Clone the repository or extract the downloaded archive. Open PowerShell in the directory containing `SKILL.md` and check your Python installation.

```powershell
python --version
python -X utf8 -c "from compression import zstd; import sqlite3"
```

If both commands succeed, copy the skill into the [Codex user skills directory](https://developers.openai.com/codex/skills/).

```powershell
$dest = Join-Path $HOME '.agents\skills\collaboration-review'
if (Test-Path -LiteralPath $dest) { throw "Check the existing installation first: $dest" }
New-Item -ItemType Directory -Path $dest -Force -ErrorAction Stop | Out-Null
Copy-Item -LiteralPath 'SKILL.md', 'agents', 'scripts' -Destination $dest -Recurse -ErrorAction Stop
```

Check that `$HOME\.agents\skills\collaboration-review\SKILL.md` exists. This installs a separate copy. To update, back up any local edits and replace the installed `SKILL.md`, `agents`, and `scripts` with the new versions.

## Run your first review

Open a new Codex conversation and send the following message. The skill instructions and some script messages are in Chinese, so the example explicitly requests English.

```text
$collaboration-review
Please give me the preview and any subsequent review in English.
```

1. **Check the preview.** The first preview covers eligible turns from the last 30 days. It shows session and turn counts and a rough input token estimate for the excerpts. Prompts, tool calls, reasoning, output, and evidence checks add to the total. The estimate is not a spending limit. You can stop here.
2. **Confirm in a separate message.** Reply “Yes, start this review” in the same conversation. Codex reviews the material in batches, checks the evidence, and offers up to five suggestions. It may have none if the evidence is weak.
3. **Give feedback.** For example, “This only applies to my frontend project. Keep it for discussion and leave the rules unchanged.” The skill asks Codex to get your approval for specific changes before applying them.

Later reviews skip completed turns and pick up new messages in older conversations. After an interruption, preview again and confirm to resume. To check progress, ask “Show my collaboration review progress without starting another review.”

## Example

This fictional example illustrates a suggestion. An actual review includes links to the relevant conversations.

> Three UI changes passed automated tests, but you spotted clipped titles when you opened the page. On another occasion, Codex caught the same issue before handing over the change by previewing a long title.
>
> Consider adding a check to this project's AGENTS.md. After changing a list view, preview it with long titles and again with an empty list. Those two extra checks could save you a round of manual testing and rework.

## Privacy and storage

- **Local scanning.** The [script](scripts/review.py) reads session headers under `sessions/` and `archived_sessions/` in `CODEX_HOME` (default `~/.codex`). It checks account and user identifiers before processing conversation text. It skips the current thread and recognized background and subagent sessions. It selects user text and final assistant replies from completed or interrupted turns. Pasted logs and quoted material can appear in those messages.
- **Model access.** The script makes no network requests. The preview returns counts and metadata without historical excerpts. Once you confirm, Codex passes excerpts to the current model, which may run remotely. Evidence checks can expose longer passages and thread links, including when you revisit a previous finding. Pattern-based masking can miss sensitive information. Only proceed if you can share this material with the current model.
- **Saved progress.** The first confirmed review fixes the start date. Unfinished turns can therefore be older than 30 days. The skill stores progress, thread IDs, timestamps, fingerprints, estimates, summaries, references, and feedback in a separate SQLite database per account under `~/.codex/collaboration-review/` or your configured `CODEX_HOME/collaboration-review/`. It does not store full transcripts there. The database has no application-level encryption or automatic expiry. Keep it and raw logs out of public issues.
- **Uninstall and reset.** Remove the skill directory under `~/.agents/skills/` and restart Codex to uninstall. To reset progress separately, close active reviews, check your actual `CODEX_HOME`, and back up any records you want to keep. Remove only the intended account's `.sqlite3` file and its sidecar files. Filenames are hashed. If several accounts share the directory, avoid guessing which file belongs to you. Resetting loses progress and feedback. It does not erase original chats, review conversations, or provider records.

See the [full privacy notes in Chinese](PRIVACY.md) for details.

## Troubleshooting

- **Skill missing** — Check for an extra nested directory, restart Codex, and open a new conversation.
- **Missing thread or account ID** — Invoke the skill inside Codex. The script needs `CODEX_THREAD_ID` and account metadata from the local session header.
- **Preview no longer matches** — Request a fresh preview and confirm it using the same account.
- **Compatibility** — Changes to the Codex session format may cause skipped files or prevent startup. Installation and runtime behavior on macOS and Linux have not been verified.

## License

The code and documentation are available under the [MIT License](LICENSE).
