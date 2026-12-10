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
| eventus | `claude-eventus` | `~/.claude-eventus/` | Eventus work account | Midnight Indigo `#0C1445` |
| eventus2 | `claude-eventus2` | `~/.claude-eventus2/` | Eventus work (akazazic@) | Deep Teal `#0B3A3A` |
| tcp | `claude-tcp` | `~/.claude-tcp/` | TCP work account | Royal Plum `#2A0A3D` |
| (default) | `claude` | `~/.claude/` or the last-used profile | **Router**: opens the profile in `~/.claude/active-profile`, black background; `/switch` changes it ([tools/claude-router](tools/claude-router/README.md)) | Black |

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
| almir | `codex-almir` | `~/.codex-almir/` | Personal | Graphite `#202028` |
| vvs | `codex-vvs` | `~/.codex-vvs/` | VVS work | Midnight Indigo `#0C1445` |
| (default) | `codex` | `~/.codex/` | Default | Default |

Each named home sets `cli_auth_credentials_store = "file"` in its `config.toml` so logins stay
isolated. The Codex review policy ([codex-review-policy.md](codex-review-policy.md)) is symlinked
into each home as `AGENTS.md`, so `git pull` in the blueprint updates it everywhere — same pattern as
Claude's `CLAUDE.md`. Named Codex launchers run `codex --yolo`.

## MCP Servers

MCPs are configured **per instance** in each instance's `.claude.json` file (not shared across instances).

Currently installed: none.

Perplexity (`perplexity-ask`) was removed 2026-07-02 — Gemini grounded search superseded it for all web research. Do not re-add it.

Gemini is **not** an MCP. It's the `/gemini` skill (CLI-based) — see [tool-usage.md](tool-usage.md). This is the web-research tool, and it's a **required** link in the chain (CLI-only; no MCP). If an old `~/.claude/settings.json` still carries a `mcpServers.gemini` (or `perplexity-ask`) block, remove it — those are stale.

## Google Workspace: mail, Drive, Calendar, Search Console (all profiles)

Every account in the software-advantage.com Workspace (its domains spaetitogo.at, own-words.pro, practice-vault.com …)
goes through **one service account with domain-wide delegation**, no per-mailbox logins (Almir 2026-12-10: „make them
both running forever", after hello@'s token was revoked by a passkey change and the PMS mail poller went down).

- Service account `claude-mail@careful-isotope-512007-b8.iam.gserviceaccount.com`, client ID `114774066277113882597`.
- Key: `~/.config/spaetitogo-mail/service-account-claude-mail.json` (chmod 600, never in git, never printed). It opens
  **every** Workspace mailbox; if it leaks, delete the key in Google Cloud → IAM → Service accounts.
- Delegated scopes (Admin console → Security → API controls → Domain-wide delegation): `gmail.modify`, `gmail.send`,
  `gmail.readonly`, `drive.file`, `webmasters.readonly`, `calendar`. A new scope is added there first.
- Credentials in code: `service_account.Credentials.from_service_account_file(KEY, scopes=[…], subject="<address>")`.
  Docs: `vending-id-austria/docs/email-access.md`.

| Need | Tool |
|---|---|
| Mail of any Workspace address (read + send; send only with Almir's yes) | `vending-id-austria/apps/cli/gmail_cli.py --mailbox <address>` |
| Drive upload (Markdown/Word → Google Doc, prints the link; sharing stays manual) | `vending-id-austria/apps/cli/drive_cli.py --account <address> upload <file>` |
| Search Console, calendars, events, read-only mail of almir@ | `kaza/marketing/tool/scripts/google_admin.py` (`mail`, `sites`, `calendars`, `events`) |
| PMS booking-mail poller (server) | `vendid-pms` app settings `GMAIL_SERVICE_ACCOUNT_JSON`, `GMAIL_MAILBOX` |

```bash
PY=~/.config/spaetitogo-mail/venv/bin/python; V=~/Documents/GitHub/kaza/vending-id-austria/apps/cli
$PY $V/gmail_cli.py --mailbox hello@spaetitogo.at inbox --n 10
$PY $V/drive_cli.py --account almir@software-advantage.com upload plan.md --name "Titel"
```

### kazazic@gmail.com (private, not in the Workspace)

**IMAP with the Gmail app password** `claude-imap-2026-12` (created 2026-12-10), read-only (`readonly=True`,
`BODY.PEEK`). Password: `pw get kazazic@gmail.com-imap`; also `GMAIL_APP_PASSWORD` in
`mcw-wellness/MCW-Practice-Management-Software/.env` and Key Vault `kv-pvlt-shared-prod` secret `gmail-app-password`
(the Practice Vault back-offices send mail with it; changing it means updating the vault and restarting them). How-to:
`kaza/documents/-zebra-holding/HOW-TO-ACCESS-GMAIL.md`. Search: `M.uid("SEARCH", "X-GM-RAW", '"newer_than:2d from:x@y.com"')`
— the whole query in double quotes. Drive and Calendar of this account: through Chrome (`u/0`), no API route.

Why not an MCP: the claude.ai Google Drive / Google Docs connectors need an org owner's approval in the Eventus
claude.ai org (card shows only „Request"); a local Drive MCP would hit the same Internal-app block as the CLI.

To manage MCPs for a specific instance:

```bash
CLAUDE_CONFIG_DIR=~/.claude-<name> claude mcp add <server> ...
CLAUDE_CONFIG_DIR=~/.claude-<name> claude mcp list
CLAUDE_CONFIG_DIR=~/.claude-<name> claude mcp remove <server>
```
