# claude-router

Plain `claude` opens **the profile you used last**, on a black background. It stays there until you
`/switch <profile>`, which also makes that profile the new default. The status line shows the
account email, so you always see which one you're on. (Almir, 2026-12-05: "per default it should
open whatever was the latest … and this stays until I tell it to switch".)

- State: `~/.claude/active-profile`, one profile name (`example2`, `tux`, … or `default`).
- Subcommands (`claude mcp …`) and `-p` run on the active profile with no extra flags or colour.
- Inside a profile already (`CLAUDE_CONFIG_DIR` set, as every `claude-<name>` launcher does), it
  passes straight through. The coloured `claude-<name>` launchers keep working as before.
- No state file, or a profile without a folder → it stops with an error, never guesses.

## Resume a chat from any profile: `claude --resume <session id>`

`claude --resume <id>` (also `-r <id>`, `--resume=<id>`) looks for the chat in every profile
(`~/.claude*/projects/*/<id>.jsonl`), copies the newest copy into the default profile (`~/.claude`),
changes to the folder the chat was started in and opens it there, on black. The active profile is
left alone. An id no profile has is an error. `--resume` without an id (the picker) works as before.
(Almir, 2026-12-08: "find the chat anywhere and let me work with my default claude profile".)

## Switching profile in the same window: `claude-session`

Every interactive launcher (`claude-<name>` and this router) runs Claude through `claude-session`
instead of exec-ing it. `/switch <profile>` (skills/switch) leaves a request in
`~/.claude/switch-requests/<tty>` and ends Claude; `claude-session` then sees the request for its own
terminal tab and runs `switch.py resume`, which copies the finished transcript into the target
profile, makes it the active profile (not after a `/browser`, below) and starts Claude on the target profile with `--resume`, straight
through `claude-session` (no launcher, no router). Same tab, no new window, and the tab keeps the
colour it started with: black stays black (Almir, 2026-12-05). The status line shows the account.
A request older than 60 s is dropped with an error (left over from a tab closed mid-switch). (Almir, 2026-12-05: the new-window `/switch` opened a white window
and was "unusable".)

`/switch` needs no model call: the `switch-local` plugin ([../switch-local](../switch-local/README.md)) answers the
command on the machine, so it works when the profile's usage limit is reached (Almir 2026-12-10).

`/browser` (skills/browser) is the same restart onto one fixed profile: the one named in `~/.claude/browser-profile`,
whose account the Chrome extension is signed in to, because Claude's browser tools only work from a session on that
account. Unlike `/switch` it does not change the active profile: plain `claude` keeps opening what it opened before.
(Almir 2026-12-24.)
`/back` (skills/back) returns: `/browser` notes the profile the window came from in
`~/.claude/browser-origin/<session id>`, and `/back` restarts the window there, without the browser and again without
changing the active profile. (Almir 2026-12-24.)

A Claude not started through `claude-session` (an old launcher, or a window opened before the
change) gets a clear error from `/switch` with the two commands to run by hand.

## Install

```bash
ln -s ~/Documents/GitHub/ai-dev-blueprint/tools/claude-router/claude ~/bin/claude   # ~/bin must precede ~/.local/bin on PATH
ln -s ~/Documents/GitHub/ai-dev-blueprint/tools/claude-router/claude-session ~/bin/claude-session
echo example2 > ~/.claude/active-profile
```

Tests: `bash test_claude_router.sh`
