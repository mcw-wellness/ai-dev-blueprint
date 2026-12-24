---
name: browser
description: Move the current Claude session to the profile whose account the Chrome extension is signed in to, so the browser tools work, and keep working there. Use when Almir says "/browser", "switch to the browser", "I need the browser in this session".
user-invocable: true
allowed-tools:
  - Bash
---

# Switch to the browser profile

The Chrome extension is signed in to one claude.ai account, and Claude's browser tools only work from a session on
that same account. `/browser` restarts this window on the profile of that account with the whole conversation, the
way `/switch` does (about 2 seconds, same tab, same colour).

```bash
python3 ~/.claude/skills/switch/switch.py --browser
```

Before running it, tell Almir in one line: "restarting this window on the browser profile". Run it as the last
action of the turn: nothing after it gets done.

- Which profile it is: one name in `~/.claude/browser-profile`. No file → the script stops and says so.
- Plain `claude` keeps opening what it opened before; only this window moves. (`/switch <profile>` is different:
  it also makes the target the profile plain `claude` opens next.)
- The restart always starts Claude with the browser switched on (`--chrome`), whatever the profile's own setting. On
  the browser profile in a window without the browser, `/browser` restarts it in place with it.
- "this session is already on … with the browser switched on" means there is nothing to restart. If the browser tools still do not
  connect, it is the extension, not the profile: the `chrome-troubleshooting` skill.
- Back to where the window came from: `/switch <profile>`.

How the restart works: [tools/claude-router/README.md](../../tools/claude-router/README.md).
