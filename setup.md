# Machine & Instance Setup

This blueprint is cloned to the same path relative to `~` on every machine I use: `~/Documents/GitHub/ai-dev-blueprint/`. `~` resolves to the correct home directory on each platform, so every `@~/Documents/GitHub/ai-dev-blueprint/...` include just works.

| Platform | `~` resolves to |
|---|---|
| macOS | `/Users/<user>` |
| WSL | `/home/<user>` |
| Windows native | `C:\Users\<user>` |

**Windows native caveat:** if `@~/...` imports in `CLAUDE.md` don't expand on Windows-native Claude Code, fall back to a full absolute path in that machine's `~/.claude/CLAUDE.md` only (e.g. `@C:/Users/<user>/Documents/GitHub/ai-dev-blueprint/AGENTS.md` — forward slashes). The blueprint's internal `@setup.md` / `@preferences.md` imports are relative and work unchanged.

## Multi-Instance Setup

Each machine runs multiple Claude Code instances with isolated accounts. The env var `CLAUDE_INSTANCE` identifies which one you are. Check it via `echo $CLAUDE_INSTANCE` if needed.

| Instance | Command | Config Dir | Account | Terminal Color |
|---|---|---|---|---|
| `<name>` | `claude-<name>` | `~/.claude-<name>/` | one account per instance | one colour per instance |
| (default) | `claude` | `~/.claude/` or the last-used profile | **Router**: opens the profile in `~/.claude/active-profile`, black background; `/switch` changes it ([tools/claude-router](tools/claude-router/README.md)) | Black |

My own profiles (names, accounts, colours, per-profile settings) are in a private file, not in this public repo; the private file (`~/Documents/GitHub/kaza/ai-private/private.md`) says where.

Shared across instances (symlinked): `plugins/`, `skills/`, `chrome/`, `CLAUDE.md`.
Isolated per instance: auth/credentials, sessions, history, project memory, `.claude.json` (MCPs), `settings.json`.

### How the sharing works

Each non-default instance has these symlinks pointing at the default:

```
~/.claude-<name>/CLAUDE.md → ~/.claude/CLAUDE.md
~/.claude-<name>/skills/   → ~/.claude/skills/
~/.claude-<name>/plugins/  → ~/.claude/plugins/
~/.claude-<name>/chrome/   → ~/.claude/chrome/
```

So adopting the blueprint on a new machine only requires touching `~/.claude/` — the other instances inherit automatically once those symlinks exist.

> **Recreating everything on a fresh machine** — launchers, per-profile `settings.json` deltas, the
> Codex homes, and the cross-tool review policy — is a step-by-step procedure in
> [how-to-profiles.md](how-to-profiles.md). This section is the concept; that doc is the checklist.

## Codex Instances

Codex uses the same isolation idea as Claude, keyed by `CODEX_HOME` instead of `CLAUDE_CONFIG_DIR`.

| Instance | Command | Config Dir | Account | Terminal Color |
|---|---|---|---|---|
| `<name>` | `codex-<name>` | `~/.codex-<name>/` | one account per instance | one colour per instance |
| (default) | `codex` | `~/.codex/` | Default | Default |

Each named home sets `cli_auth_credentials_store = "file"` in its `config.toml` so logins stay
isolated. The Codex review policy ([codex-review-policy.md](codex-review-policy.md)) is symlinked
into each home as `AGENTS.md`, so `git pull` in the blueprint updates it everywhere — same pattern as
Claude's `CLAUDE.md`. Named Codex launchers run `codex --yolo`.

## MCP Servers

MCPs are configured **per instance** in each instance's `.claude.json` file (not shared across instances).

Currently installed: none.

Perplexity (`perplexity-ask`) was removed 2026-07-02 — Do not re-add it.

Gemini is **not** an MCP. It's the `/gemini` skill (CLI-based), used **only when Almir asks for it** (2026-12-15) — see [tool-usage.md](tool-usage.md). Web research runs on Claude's own web search and GPT Astra. If an old `~/.claude/settings.json` still carries a `mcpServers.gemini` (or `perplexity-ask`) block, remove it — those are stale.

## Mail, Drive, Calendar, Search Console (all profiles)

Claude reaches them without a login per mailbox:

- **Workspace accounts:** one Google service account with domain-wide delegation; the code passes the mailbox as
  `subject`. A new scope is added in the Admin console first (Security → API controls → Domain-wide delegation). The
  key file opens **every** mailbox of the Workspace: chmod 600, never in git, never printed.
- **A private Gmail account outside the Workspace:** IMAP with an app password, read-only (`readonly=True`,
  `BODY.PEEK`).

Which accounts and addresses, the key file, the scopes and the command-line tools: the private file
(`~/Documents/GitHub/kaza/ai-private/private.md`, „Mail and Google Workspace").

To manage MCPs for a specific instance:

```bash
CLAUDE_CONFIG_DIR=~/.claude-<name> claude mcp add <server> ...
CLAUDE_CONFIG_DIR=~/.claude-<name> claude mcp list
CLAUDE_CONFIG_DIR=~/.claude-<name> claude mcp remove <server>
```

## SSH to Almir's other machines

This repository is public, so no address, host name, user or key fingerprint of a machine is written here.
Each machine has a short name in `~/.ssh/config` and a note next to its key, `~/.ssh/<key>.README.md`
(how to connect, how to run commands there, how to revoke). Read the note before connecting; a new machine
gets the same pair: a config block and a note.

The short names and which machine each one is: the private file (`~/Documents/GitHub/kaza/ai-private/private.md`, „Machines").

**Heavy test runs go to the work Mac; small unit tests run locally.** Full suites, integration and end-to-end runs,
test builds and anything slow or resource-hungry go over ssh to the work Mac (its short name: the private file; how: its note). Small, fast unit tests
(pure functions, seconds to run, no services) run on this Mac. Who decided: Almir, 2026-12-22, first „dont run any
test on this mac but only on [the work Mac]", then the same day „you can run this smaller unit tests on this machine".
