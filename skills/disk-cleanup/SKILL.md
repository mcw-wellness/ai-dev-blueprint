---
name: disk-cleanup
description: Free disk space on the Mac — stale git worktrees, Docker images and build cache, app update leftovers, scratch folders of finished Claude sessions. Use when the disk is full or nearly full, or when asked to clean up disk space, worktrees, Docker or build artifacts.
user-invocable: true
allowed-tools:
  - Bash
---

# Disk cleanup

Worktrees, Docker and build leftovers fill the disk again and again (Almir 2026-12-23: "we are always spinning in
circle"). Below is what freed the space that day, in the order it paid off.

**`~/Documents/Audio` is never deleted** (Almir 2026-12-23: "The only thing I don't want you to delete are the audio
files in my documents. Everything else you can do").

## 1. Measure

```bash
df -h /System/Volumes/Data                                   # free space; say it before and after, in GB
cd ~ && du -sh -x .[!.]* * 2>/dev/null | sort -rh | head -25    # the big folders in the home directory
du -sh -x /private/var/folders/*/*/X /private/tmp/claude-* ~/Library/Containers/com.docker.docker 2>/dev/null
```

## 2. Worktrees and branches

Usually the biggest item: every worktree carries its own `node_modules`, 1 to 2 GB each. This step is the
`worktree-sweep` skill: run it and follow its `SKILL.md` for the verdicts and the `ask` rows.

```bash
python3 ~/.claude/skills/worktree-sweep/worktrees.py            # report only
python3 ~/.claude/skills/worktree-sweep/worktrees.py --remove   # the same report, then remove the "delete" rows
```

It also runs by itself every morning; yesterday's report is `~/Library/Logs/worktree-sweep/latest.txt`.

## 3. Docker

```bash
docker system df
docker image prune -a -f       # every image no container uses
docker builder prune -a -f     # the build cache
```

Volumes hold data (databases). On 2026-12-23 they were 244 MB and were left as they were.

## 4. Leftovers that are nobody's work

**App update clones.** `/private/var/folders/*/*/X/com.google.Chrome.code_sign_clone/` (Zoom has the same folder)
gains one copy of the app every time the app did not quit cleanly. With the app closed (`pgrep -x "Google Chrome"`
prints nothing) they are all leftovers:

```bash
rm -rf /private/var/folders/*/*/X/com.google.Chrome.code_sign_clone/code_sign_clone.*
```

`du` overstates them, because the copies share their blocks: 46 GB shown on 2026-12-23, about 2 GB really freed.

**Scratch folders of finished Claude sessions**, `/private/tmp/claude-<uid>/s/<id>/`. Almir approved clearing the dead
ones (2026-12-23). Dead means all three: no process inside, no open file, no file changed for 6 hours.

```bash
lsof -u "$USER" -Fn | grep -c "/s/<id>/"       # 0: no process and no open file
find <folder> -mmin -360 -print -quit          # prints nothing: no file changed in 6 hours
```

- macOS `find` has no `-newermt "-6 hours"`: it matches nothing and says nothing, so every folder looks dead. On
  2026-12-23 that reported three live sessions' folders (6.9 GB) as dead. Use `-mmin`.
- Run the check on a folder before removing anything inside it: a removal changes the folder's own time.
- A git worktree inside a scratch folder belongs to step 2. Removed with `rm` it stays registered in its repository.

## 5. Where else the space sits

Seen on 2026-12-23 and not decided: Android emulators and system images (`~/.android/avd`,
`~/Library/Android/sdk/system-images`), model caches (`~/.cache/huggingface`), package caches (`~/.npm`, `~/.gradle`,
`~/.cache/uv`), editor extensions (`~/.vscode/extensions`). Measure them and bring Almir the sizes.

## Report

Free space before and after; what was removed, with its size; every `ask` row with what exists only there.
