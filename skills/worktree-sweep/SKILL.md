---
name: worktree-sweep
description: Clean up git worktrees and local branches on this machine and list what is still open, with each branch's Jira ticket. Use for the daily sweep, when asked to clean up worktrees or branches, to see which branches are open or have no ticket, or when a feature is finished and its worktree and branch should go.
user-invocable: true
allowed-tools:
  - Bash
---

# Worktree sweep

Finished work leaves its worktree and branch behind (2026-12-24: one Mac held 56 worktrees, 31 of them finished work
nobody had removed, and about a third of the branches had no ticket in their name). The sweep removes what is finished
and names what is open. The rules it serves are in the blueprint, `how-to-software-factory.md`: a feature branch
carries its Jira ticket, and done ends with closing: ticket closed, worktree removed, branch deleted.

```bash
python3 ~/.claude/skills/worktree-sweep/worktrees.py            # report only, every repository under ~/Documents/GitHub
python3 ~/.claude/skills/worktree-sweep/worktrees.py --remove   # the same report, then remove the "delete" rows
```

## Worktrees

The rule (Almir 2026-12-23): "as long as we are not loosing work, and they are not touched in the last 24hrs please
delete it".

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
- **"Touched" ignores the index and the reflog** on purpose: `git status` rewrites the one and `git gc` the other, so on
  2026-12-23 every worktree looked active although nobody had worked in most of them for two days.
- **`--remove` checks again right before each removal** (same commit, same branch, no process inside, nothing
  uncommitted) and prints `NOT removed: <worktree>: <reason>` for the ones that changed while the list was built.

## Branches without a worktree

Local branches that are checked out nowhere, the default branch excepted.

| Verdict | Means | What `--remove` does |
|---|---|---|
| `keep` | Its last commit is from the last 24 hours | Nothing |
| `delete` | Merged into the default branch, or a pull request was merged at exactly its commit | Deletes the local branch |
| `open` | Holds commits that are not merged | Nothing. It is open work: finish it, or Almir decides |

- **The TICKET column** is read from the branch name (`feat/vault-103-passkeys` → `VAULT-103`). `no ticket` on a
  feature branch means the blueprint rule was not followed: name the row to Almir.
- **Branches on origin that are already merged are listed and never deleted here.** Another machine may still use
  them, and names like `production` or `release/…` are merged by nature (seen 2026-12-24 in the first run).

## Exit code 1

A `check failed` line means `git fetch` or `gh pr list` failed for that repository (a repository that no longer
exists on GitHub does this every time). Its rows are judged on what is known locally, which only errs towards keeping.
A `NOT removed` line means something changed between the report and the removal.

## The daily run

`daily.py` runs the sweep with `--remove` and writes the report to `~/Library/Logs/worktree-sweep/<date>.txt`
(`latest.txt` points to the newest). Install on a machine, once:

```bash
ln -sf ~/Documents/GitHub/mcw-wellness/ai-dev-blueprint/skills/worktree-sweep ~/.claude/skills/worktree-sweep
sed "s#__HOME__#$HOME#" ~/.claude/skills/worktree-sweep/com.almir.worktree-sweep.plist > ~/Library/LaunchAgents/com.almir.worktree-sweep.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.almir.worktree-sweep.plist     # every day at 06:30
launchctl kickstart gui/$(id -u)/com.almir.worktree-sweep                                   # run it once now
```

When asked what the sweep found: read `~/Library/Logs/worktree-sweep/latest.txt` and report the `ask` rows, the `open`
branches and the rows with `no ticket`.

## Report

What was removed (worktrees with their size, branches), every `ask` row with what exists only there, the `open`
branches with their ticket, and the rows without a ticket.

Tests: `python3 -m unittest test_worktrees` in this folder. The worktree part was reviewed by GPT Astra on 2026-12-23.
