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

## 2. Worktrees

Usually the biggest item: every worktree carries its own `node_modules`, 1 to 2 GB each.

The rule (Almir 2026-12-23): "as long as we are not loosing work, and they are not touched in the last 24hrs please
delete it".

```bash
python3 ~/.claude/skills/disk-cleanup/worktrees.py            # report only, every repository under ~/Documents/GitHub
python3 ~/.claude/skills/disk-cleanup/worktrees.py --remove   # the same report, then remove the "delete" rows
```

| Verdict | Means | What `--remove` does |
|---|---|---|
| `keep` | Touched in the last 24 hours (a commit, a changed file, a checkout, its creation), or a process runs inside | Nothing |
| `delete` | Untouched, nothing uncommitted, no unfinished rebase or merge, and its commits are on its local branch or merged | Removes the folder. The local branch goes too when it is merged; otherwise it stays, so no commit is lost |
| `ask` | Untouched, but it holds something that may exist nowhere else: uncommitted files, an unfinished rebase or merge, or unmerged commits on a detached HEAD | Nothing. Almir decides per worktree |

- **For every `ask` row, show Almir what exists only there** before he decides:
  `git -C <worktree> --no-optional-locks status --short` and `git -C <worktree> log --oneline HEAD --not --remotes`.
  An uncommitted file worth keeping can be committed on the worktree's own branch first; the branch stays when the
  folder goes (2026-12-23: a 1,008-line spec had been staged, never committed, for eight months).
- **`in use` that never ends** is usually a leftover test server, not an agent. See them with
  `lsof -a -d cwd -u "$USER" -Fpcn | grep -B2 <worktree>` (2026-12-23: 22 node test servers, two days old, in worktrees
  that were long merged).
- **Exit code 1 with a `check failed` line** means `git fetch` or `gh pr list` failed for that repository. Its rows are
  judged on what is known locally, which only errs towards keeping a branch.
- **"Touched" ignores the index and the reflog** on purpose: `git status` rewrites the one and `git gc` the other, so on
  2026-12-23 every worktree looked active although nobody had worked in most of them for two days.

- **`--remove` checks again right before each removal** (same commit, same branch, no process inside, nothing
  uncommitted) and prints `NOT removed: <worktree>: <reason>` for the ones that changed while the list was built.

Tests: `python3 -m unittest test_worktrees` in this folder. Reviewed by GPT Astra on 2026-12-23.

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
