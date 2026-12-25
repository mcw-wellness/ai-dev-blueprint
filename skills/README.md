# Skills

Personal skills that plug into Claude Code at `~/.claude/skills/`.

## Install

```bash
cp -r gemini codex-review chrome-troubleshooting ~/.claude/skills/
```

Or symlink them so `git pull` keeps them in sync:

```bash
for s in gemini codex-review cursor chrome-troubleshooting; do
  ln -sf "$(pwd)/$s" ~/.claude/skills/$s
done
```

Restart Claude Code and the skills will be callable as `/gemini`, `/codex-review`, `/cursor`, and `/chrome-troubleshooting`.

## What's here

- **`gemini/`** — Run Google Gemini CLI (`/gemini search|brainstorm|ask`). Research runs on Flash; not a reviewer since 2026-11-24 (cost). Project-context aware.
- **`codex-review/`** — Run OpenAI Codex CLI for second-opinion code review (`/codex-review ask "question"` or `/codex-review review`).
- **`cursor/`** — Run the Cursor Agent CLI (`/cursor review|brainstorm|ask`) on your paid subscription, using Cursor's own Composer 2.5 model. The third independent reviewer alongside Gemini and Codex. Includes Tailscale-MagicDNS troubleshooting (the usual cause of `cursor-agent` connection failures).
- **`ai-usage/`** — Remaining Claude Code / Codex quota for every local profile: % used per limit, reset times, logged-in account, login expiry. Read-only. Also handy as a terminal command: `ln -s "$(pwd)/ai-usage/ai-usage.py" ~/.local/bin/ai-usage`.
- **`how-to-check-finished-work/`** — Checklist for an agent that checks a ticket another agent says is finished: every step really happened (tests, code review and its fixes, documentation, page, translations, videos, deploy), from the evidence, with a report of what is missing. See its `SKILL.md`.
- **`how-to-report-remote-agents/`** — Status of the agents on the cloud agent box: CPU and memory over 5 and 15 minutes, and per agent its ticket, state, running time, tokens and estimated cost. Read-only. See its `SKILL.md`.
- **`disk-cleanup/`** — Free disk space: worktrees (through `worktree-sweep`), Docker images and build cache, app update leftovers, scratch folders of finished Claude sessions. See its `SKILL.md`.
- **`worktree-sweep/`** — Remove git worktrees that are untouched for 24 hours and lose no work, delete merged local branches, list what is open with its Jira ticket (`worktrees.py`, report or `--remove`). Runs daily through `daily.py` and a launchd job. See its `SKILL.md`.
- **`whatsapp/`** — Read, search and download Almir's personal WhatsApp messages (Baileys, linked as a device once per machine, store in `~/.whatsapp/`); send only on explicit approval. Needs `npm ci` in the folder. See its `SKILL.md`.
- **`chrome-troubleshooting/`** — Fix "No Chrome extension connected" for `mcp__claude-in-chrome__*` tools (conflict between Claude Desktop and Claude Code native messaging hosts). Rare but painful when it hits.

## Usage in the review flow

See [how-to-review-code.md](../how-to-review-code.md) for how GPT Astra (Codex), Fable and CodeRabbit combine into the triple-review loop with Fable arbitration. Gemini is research-only since 2026-11-24 (cost).
