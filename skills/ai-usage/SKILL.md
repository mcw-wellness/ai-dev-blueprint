---
name: ai-usage
description: Show remaining Claude Code and Codex quota across every local profile — % of the 5-hour, weekly and per-model limits used, when each resets, which account is logged in where, and when each login expires. Use when asked about usage, quota, limits, tokens left, resets, "how much do I have left", or which account a profile is logged into.
user-invocable: true
allowed-tools:
  - Bash
---

# AI usage across profiles

Run:

```bash
python3 ~/.claude/skills/ai-usage/ai-usage.py
```

It prints, per account: logged-in email and plan, login expiry, and each limit's % used with its reset time
(session 5h, weekly, per-model weekly such as Fable, Codex primary/secondary windows, credits, extra usage).
Three sections:

- **CLAUDE:** every profile folder (`~/.claude`, `~/.claude-*`) that is not on a claude-swap account.
- **CLAUDE-SWAP:** the accounts claude-swap rotates, from `cswap list --json`, under their short names; the active
  one and those held out of the rotation are marked. A profile folder signed in to one of these accounts is not read
  itself: only claude-swap renews those tokens, so the folder showed "access token expired" a few hours after a
  login (Almir 2026-12-25: „how come token expired, I logged in on all those last night"). Without `cswap` on the
  machine the section is absent and every folder is read.
- **CODEX:** the one Codex profile (`~/.codex`).

## Answering

- Answer the question asked from the output — don't paste the whole dump. A table per product
  (profile · account · plan · used % · resets · login expiry) is usually right.
- The plan of a claude-swap account is its label and tier (`Ultra · default_claude_max_20x` → „Ultra, Max 20x").
- **Every table of accounts has a plan column**: the kind and size of the account, from the end of the profile's
  first line in the output (`max · default_claude_max_20x` → „Max 20x", `team · default_claude_max_5x` →
  „Team, Max 5x", Codex `pro` → „Pro"). A plan name that does not say its size is shown as the script prints it.
  Profiles without numbers (expired token) get it too. Why (Almir 2026-12-24, after a usage table without it):
  „when you show me the accounts like this show me also the size / type of account".
- Surface what needs action: a limit ≥ 90% or reached, an expired or missing login, a login
  expiring within a week.
- Point out profiles that share one account (same email) — they share one quota, so "switching
  profile" to escape a limit won't work.
- "Token consumption" here means % of each limit used; raw per-token counts are not available
  from this script.

## Behaviour and limits

- **Read-only.** It never refreshes tokens — refreshing would rotate them out from under the CLI.
  An expired access token is reported with the fix (run `claude` / `codex` in that profile once).
- **Unofficial endpoints** (`api.anthropic.com/api/oauth/usage`, `chatgpt.com/backend-api/wham/usage`)
  — the same ones `/usage` and CodexBar use. If they change, the script prints `ERROR` for the
  profile and exits 1; report that rather than guessing numbers.
- **One file, one ask per account per 10 minutes** (Almir 2026-12-13): every call (this table, the 5-hour band,
  the weekly line, `/switch`) goes through `~/.cache/ai-usage/usage.json`. An account is asked at most once per
  10 minutes; its last response is stored there with its status, a 429 too, and a refused account is not asked
  again before the 10 minutes are over. So numbers can be up to 10 minutes old.
- **A refused account shows its last known numbers, marked**: the refusal is stored next to them, not over them, and
  every display carries the mark: `5h 66% (429, from 10:08)`, `last known numbers (429, from 10:08)` in the table.
  Say so when you report such numbers. Only an account that never answered prints `ERROR HTTP 429 … next ask from
  HH:MM`: wait until then, running it again changes nothing.
- **macOS only** for Claude: credentials are read from the Keychain item
  `Claude Code-credentials[-<sha256(config dir)[:8]>]`. Codex homes need
  `cli_auth_credentials_store = "file"` (credentials in `auth.json`).
- First run may trigger a Keychain access prompt per profile — "Always Allow".
