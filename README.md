# ai-dev-blueprint

My personal blueprint for AI-assisted software development — principles, playbooks, skills, and templates.

Each file is a focused rulebook that can be loaded on demand. Drop the whole thing into `~/.claude/`, or copy the bits you want into a new project.

## What's in here

### Baseline (applies to every step)
- [`philosophy.md`](philosophy.md) — KISS, YAGNI, TDD
- [`spec-anchored.md`](spec-anchored.md) — spec vs finding vs ADR, Q-NNN open questions, documentation structure
- [`tool-usage.md`](tool-usage.md) — when to use Codex (GPT Astra) / Fable / CodeRabbit / Gemini (research) / Cursor (Fable arbitrates)

### Machine & personal config (auto-loaded via `AGENTS.md`)
- [`setup.md`](setup.md) — multi-machine paths, multi-instance Claude Code + Codex layout, MCP servers
- [`how-to-profiles.md`](how-to-profiles.md) — recreate all Claude/Codex profiles on a new machine (launchers, per-profile settings, review policy)
- [`how-to-cloud-agent.md`](how-to-cloud-agent.md) — the cloud agent box on the private tailnet: connect, how it is set up, the agents' browser
- [`codex-review-policy.md`](codex-review-policy.md) — the Codex-side review chain (synced into each Codex home)
- [`preferences.md`](preferences.md) — Git workflow, memory preferences

### Playbooks (read on demand)
- [`how-to-develop.md`](how-to-develop.md) — the 8-step loop + fast track for bug fixes
- [`how-to-review-spec.md`](how-to-review-spec.md) — pre-code plan review (Fable + GPT Astra)
- [`how-to-review-code.md`](how-to-review-code.md) — GPT Astra + Fable + CodeRabbit, a separate Fable arbitrates
- [`how-to-write-tests.md`](how-to-write-tests.md) — 15 rules, Given/When/Then, DAMP > DRY
- [`how-to-run-experiments.md`](how-to-run-experiments.md) — scientific method, hardware-friendly
- [`how-to-reverse-engineer.md`](how-to-reverse-engineer.md) — legacy code → spec → new code
- [`how-to-shadow-replay.md`](how-to-shadow-replay.md) — signal-equivalence validation

### Drop-in assets
- [`AGENTS.md`](AGENTS.md) — switchboard auto-loaded by Claude Code, Cursor, Aider, Codex CLI
- [`project-level/`](project-level/) — per-project starters (AGENTS.md, spec, ADR, experiment, settings)
- [`skills/`](skills/) — personal Claude Code skills (`/gemini`, `/codex-review`)

## Why two tiers

The blueprint splits between **user-level** (how you work) and **project-level** (what each project is):

| Tier | Contents | Source of truth | Update model |
|---|---|---|---|
| **User-level** | Philosophy, playbooks, tool preferences, test rules, review loop | This repo (symlinked into `~/.claude/`) | `git pull` updates every project automatically |
| **Project-level** | Purpose, architecture, tech stack, **deviations** from the blueprint | Each project's own `AGENTS.md` | Edit per-project |

User-level methodology is stable and universal. Project-level context is volatile and specific. Mixing them creates churn in places that should be stable.

## How to adopt

### User-level (one-time per machine)

The blueprint is designed to be cloned to the **same path relative to `~`** on every machine (macOS, WSL, Windows native). `~` expands to the right home directory on each. See [`setup.md`](setup.md) for the platform path table and the Windows-native fallback.

```bash
# 1. Clone the blueprint (same relative path on every machine)
git clone git@github.com:mcw-wellness/ai-dev-blueprint ~/Documents/GitHub/ai-dev-blueprint

# 2. Point ~/.claude/CLAUDE.md at the blueprint's AGENTS.md
echo '@~/Documents/GitHub/ai-dev-blueprint/AGENTS.md' > ~/.claude/CLAUDE.md

# 3. Symlink skills so `git pull` keeps them in sync
for s in gemini codex-review chrome-troubleshooting; do
  ln -sf ~/Documents/GitHub/ai-dev-blueprint/skills/$s ~/.claude/skills/$s
done
```

`AGENTS.md` already `@`-imports `setup.md`, `preferences.md`, and the playbook links, so those load automatically — no per-file symlinks needed for the `.md` playbooks.

### Private details: a second, private repository

This repository is public, so it carries no addresses, phone numbers, company names, people's names or account IDs.
Those live in a private repository cloned next to it, loaded by a second line in `~/.claude/CLAUDE.md`:

```bash
# 4. Load the private file (your own private repository; the path below is the owner's)
echo '@~/Documents/GitHub/kaza/ai-private/private.md' >> ~/.claude/CLAUDE.md

# 5. Switch on the commit check that keeps private details out of this repository
git -C ~/Documents/GitHub/ai-dev-blueprint config core.hooksPath .githooks
```

The check and its lists: [`tools/privacy-check/README.md`](tools/privacy-check/README.md).

### Multi-instance (if you run more than one Claude Code account on the same machine)

See [`setup.md`](setup.md) for the convention. In short, per-instance config dirs (`~/.claude-<name>/`) symlink `CLAUDE.md`, `skills/`, `plugins/`, `chrome/` back to the default `~/.claude/`:

```bash
for instance in work client almir; do
  for item in CLAUDE.md skills plugins chrome; do
    ln -sf ~/.claude/$item ~/.claude-$instance/$item
  done
done
```

After that, **you only adopt the blueprint into `~/.claude/`** — the other instances inherit via the symlinks.

### Updating across machines

`git pull` in `~/Documents/GitHub/ai-dev-blueprint` updates methodology, setup, preferences, skills — everywhere, on every machine. Nothing else to sync.

### Project-level (copy, then edit)

For each new project:

```bash
cp ~/code/ai-dev-blueprint/project-level/project-AGENTS.md.template /path/to/project/AGENTS.md
mkdir -p /path/to/project/.claude
cp ~/code/ai-dev-blueprint/project-level/settings.template.json /path/to/project/.claude/settings.json
```

Then edit `/path/to/project/AGENTS.md`:
- Fill in Purpose, Architecture, Project structure
- Document any **deviations** from the blueprint (e.g., "Fast track disabled — all PRs go through full triple review due to production cutover stakes")

Per-project specs, ADRs, and experiments use the other starters in [project-level/](project-level/) — copy into the project repo, fill in, commit.

## The stack

| Role | Tool |
|---|---|
| Primary driver | Claude Opus |
| Final review arbitration | **Fable** (the tiebreaker — not Opus) |
| Plan review (pre-code) | Fable + GPT Astra (Codex) |
| Code review (post-code) | GPT Astra (Codex) + Fable + CodeRabbit |
| Optional third reviewer | Cursor (`/cursor`) — experimental, reintroducing |
| PR review | CodeRabbit (GitHub-native) |
| Web research / lookup | Gemini CLI (required; Perplexity removed) |

Every material finding from any reviewer is either fixed or explicitly rejected with a written rationale. That loop is what makes this different from "just let one model do it."

Codex reviews through a slightly different chain than Claude (it routes Claude reviews read-only through the review profile and also lands on Fable as arbiter) — see [`codex-review-policy.md`](codex-review-policy.md).

## License

MIT. Steal what's useful.
