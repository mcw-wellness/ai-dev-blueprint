---
name: switch
description: Move the current Claude session to another profile (default, claude-eventus, claude-eventus2, claude-tcp, claude-vvs, …) and keep working there, e.g. when this profile's tokens run out. Use when Almir says "/switch <profile>", "switch to eventus2", "move this session to tcp".
user-invocable: true
allowed-tools:
  - Bash
---

# Switch profile

With a profile named (`/switch almir`), run:

```bash
python3 ~/.claude/skills/switch/switch.py <profile>
```

Claude ends about 2 seconds later and the same window restarts on that profile with the whole
conversation. The window keeps its colour; the status line shows the account. Before running it, tell Almir in one line: "restarting this window on <profile>".
Run it as the last action of the turn: nothing after it gets done.

If it stops with "not started through claude-session", the conversation is already copied: show
Almir the two commands it prints (`/exit`, then the resume line) — that window predates the change.

Without a profile, show the weekly use of each profile and ask which one:

```bash
python3 ~/.claude/skills/ai-usage/ai-usage.py --weekly-line
```

Never pick the profile yourself: profiles are separate accounts with different owners.
