# switch-local

`/switch <profile>` runs `skills/switch/switch.py` on the machine, with **no model call**, so it works when the
profile's usage limit is reached. `/switch` alone shows each profile's weekly use. (Almir 2026-12-10, after
`/switch claude-vox` answered "You've hit your 5-hour limit": "/switch must happen completely without Claude".)

`/browser` is answered the same way: it runs `switch.py --browser`, which restarts the window on the profile named in
`~/.claude/browser-profile` (the account the Chrome extension is signed in to) and leaves the active profile alone.
(Almir 2026-12-24: "can we make a command for this? Switch to browser.")
`/back` (`switch.py --back`) returns the window to the profile it was on before `/browser`.

A Claude Code plugin whose hooks module answers the `switch` command itself (`command.run`), so the switch skill's
prompt never reaches the model. Everything else (finding this Claude, the request for `claude-session`, resuming on the
target profile) is `switch.py`, unchanged: see [../claude-router/README.md](../claude-router/README.md).

## Install (every profile)

```bash
claude plugin marketplace add ~/Documents/GitHub/ai-dev-blueprint/tools/switch-local
for p in ~/.claude ~/.claude-*; do CLAUDE_CONFIG_DIR=$p claude plugin install switch-local@switch-local; done
```

## Check

```bash
CLAUDE_CONFIG_DIR=~/.claude-vox claude -p "/switch tux" </dev/null
# → switch-local: switch failed (exit 1): this Claude has no terminal tab …  (expected under -p: switch.py ran, no model)
```
