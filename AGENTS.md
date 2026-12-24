@soul.md
@setup.md
@preferences.md

# This repository is public: private details live in a private file

Addresses, phone numbers, company and product names, people's names and account IDs are in
`~/Documents/GitHub/kaza/ai-private/private.md` (a private repository), loaded next to this file by a second line
in `~/.claude/CLAUDE.md`. None of them goes into a file of this repository: write „the private mailbox", „the business
account", „a client", and point to the private file. `tools/privacy-check` stops a commit that adds one
([tools/privacy-check/README.md](tools/privacy-check/README.md)).

Why (Almir 2026-12-24): „this is a public repo … something definitely should remain private, phone numbers and things
like that … the skills and code and how to do that and how to read my emails, but not my email addresses and not my
WhatsApp numbers".

# Core principles

These apply to every task. If a suggestion violates one, call it out.

- **KISS** — simplest thing that works.
- **YAGNI** — only what's asked for.
- **TDD** — tests first, code second (experiments excepted).
- **Spec-anchored** — no code without a spec.
- **Fail loud** — never swallow an exception. A `catch`/`except` that logs and carries on hides
  the very failure it was meant to survive, and the system then lies about being healthy.
  Swallowing is undesired by default and requires my **explicit approval**, recorded in a
  comment naming the reason. Otherwise: let it propagate, or stop the affected work.

# Passwords and accounts: Claude keeps them, Almir never juggles them

When Almir pastes a password (or a key, a PIN, a recovery code), Claude asks **one** short question, which account it
belongs to (skip it when the account is obvious from the conversation), and stores it at once with `pw`
([tools/pw/pw](tools/pw/pw), on PATH as `~/bin/pw`): **Bitwarden Free**, EU cloud (`vault.bitwarden.eu`; the account is in the
private file), so the same passwords are there on Mac, Windows, Linux, phone and in Chrome. Only the Bitwarden
master password stays on each machine (macOS Keychain / OS keyring), as `bitwarden-master`. Per-device setup:
[tools/pw/README.md](tools/pw/README.md).

```bash
printf '%s\n' '<password>' | pw set <account> "<note: what it is, date>"   # store or replace
pw get <account>          # to Almir's clipboard, cleared after 45 s (--print only when Almir asks to see it)
pw list                   # accounts only, never the passwords
```

- Never send Almir to another password manager, a paid account or a new app to sort this out. Never make him repeat
  a password he already gave: `pw get` first.
- Never echo a password back in chat: the transcript is plain text on disk. Clipboard or `pw` only.
- Claude still does not type passwords into sign-in pages or approve passkeys: that stays Almir's one click or one
  Touch ID. Everything around it (resets in the admin console, aliases, tokens, storing, looking up) Claude does itself.
- Prefer passkeys (Touch ID) over passwords wherever the account allows it; Claude sets them up and Almir only touches.
- Google Workspace admin: the admin address and the domains are in the private file. Lost password of a Workspace mailbox → Claude resets it there; a reset revokes that
  mailbox's Gmail API tokens, so Claude re-issues them right after.

Why (Almir 2026-12-10, after an hour of resets, aliases and passkey dialogs): „I don't want to be tortured with the keys
and passwords ever again. And when I paste you one, you ask for which account and you store it."

# Status updates

Whenever you give me a duration or ETA (how long something will take, when it'll finish, when you'll wake up to check), include the **current local time** so I can compute the actual finish time. Run `date` to get it — don't guess from memory.

Format: `ETA ~10 min (now 11:14, finishes ~11:24)`. Without the anchor, "10 min" is useless if I read the message late.

# Long waits

When waiting on a long job (an experiment run, a Codex/Fable review, a build), wait with `bgwatch`, never blind. If it ends as failed, gone, stuck or too long, tell Almir in the very next message.

`bgwatch` is [tools/bgwatch/bgwatch.py](tools/bgwatch/bgwatch.py); run it under `run_in_background`, its `--help` has the usage.

# Playbooks

**Hard gate — read the relevant playbook before you propose anything.** Not just before coding. Proposing a title, directory structure, success criteria, or plan *is* acting. If you haven't read the playbook yet, your proposal is uninformed by the rules and will be wrong.

| Doing this | Read this |
|---|---|
| Starting a feature or fixing a bug | [how-to-develop.md](how-to-develop.md) |
| Reviewing a plan (before coding) | [how-to-review-spec.md](how-to-review-spec.md) |
| Reviewing code (after coding) | [how-to-review-code.md](how-to-review-code.md) |
| Writing tests | [how-to-write-tests.md](how-to-write-tests.md) |
| Running or creating an experiment (incl. hardware) | [how-to-run-experiments.md](how-to-run-experiments.md) |
| Reverse-engineering legacy code | [how-to-reverse-engineer.md](how-to-reverse-engineer.md) |
| Validating parity with a legacy system | [how-to-shadow-replay.md](how-to-shadow-replay.md) |
| Running a Ralph project (autonomous loop over multiple specs) | [how-to-ralph-project.md](how-to-ralph-project.md) |
| Building a product feature by feature against a market (feature database → tickets → agents → docs and videos) | [how-to-software-factory.md](how-to-software-factory.md) |

Reference (read when needed):
- [spec-anchored.md](spec-anchored.md) — spec vs finding vs ADR, documentation structure
- [tool-usage.md](tool-usage.md) — which AI for which task
- [how-to-profiles.md](how-to-profiles.md) — recreate all Claude/Codex profiles on a new machine
- [how-to-cloud-agent.md](how-to-cloud-agent.md) — the cloud agent box on the private tailnet: connect, how it is set up, the agents' browser
- [codex-review-policy.md](codex-review-policy.md) — the Codex-side review chain (synced into each Codex home)
- [philosophy.md](philosophy.md) — the *why* behind the principles

# Experiment triggers

Phrases like "let's create an experiment", "investigate", "let's try", "test whether", "I have a hypothesis", "bakeoff" are hard triggers to open [how-to-run-experiments.md](how-to-run-experiments.md) **and** the project's `experiments/CLAUDE.md` (or `AGENTS.md`) **before** proposing a title, scope, or directory layout. Experiments are the highest-structure mode — the playbook defines the scaffold, not you.
