---
name: back
description: After /browser, move the current Claude session back to the profile it came from, so the browser account's tokens are not used for work that needs no browser. Use when Almir says "/back", "switch back", "go back from the browser profile", or the browser part of a task is over.
user-invocable: true
allowed-tools:
  - Bash
---

# Back from the browser profile

`/browser` writes down which profile the window came from. `/back` restarts the window there with the whole
conversation (about 2 seconds, same tab, same colour), without the browser, and leaves the profile plain `claude`
opens alone.

```bash
python3 ~/.claude/skills/switch/switch.py --back
```

Before running it, tell Almir in one line: "restarting this window on the profile it came from". Run it as the last
action of the turn: nothing after it gets done.

- A window that never used `/browser` has no way back on record: the script says so; use `/switch <profile>`.
- When a browser job is finished in a window that came through `/browser`, end the reply with one line reminding
  Almir of `/back` (Almir 2026-12-24: "if i stay on this account i will burn through its tokens quickly").

How the restart works: [tools/claude-router/README.md](../../tools/claude-router/README.md).
