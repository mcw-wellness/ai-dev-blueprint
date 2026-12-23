#!/usr/bin/env python3
"""Every git worktree under a folder, and what to do with it.

The rule (Almir 2026-12-23): a worktree goes when no work is lost and nobody touched it for 24 hours.

  keep    touched in the last 24 hours (a commit, a changed file, a checkout, its creation), or a process runs inside
  delete  untouched, nothing uncommitted, no unfinished rebase or merge, and its commits are on its local branch
          or merged
  ask     untouched, but it holds something that may exist nowhere else: uncommitted files, an unfinished rebase
          or merge, or unmerged commits on no branch

Removing a "delete" worktree keeps its local branch unless the branch is merged, so no commit is lost.

  worktrees.py [root]            report only (root defaults to ~/Documents/GitHub)
  worktrees.py [root] --remove   also remove the "delete" ones

Reviewed by GPT Astra on 2026-12-23; the guards marked "review" below come from that review.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

QUIET_HOURS = 24
HOUR = 3600
ORDER = {"delete": 0, "ask": 1, "keep": 2}
UNFINISHED = ("rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG")


@dataclass
class Row:
    repo: Path
    path: Path
    branch: str | None  # None: detached HEAD
    head: str
    default: str | None  # origin's default branch, e.g. "origin/main"; None: no origin
    dirty: int  # modified or untracked files, and files whose edits git status is told to hide
    unfinished: bool  # a rebase, merge, cherry-pick, revert or bisect was started and not finished
    unmerged: int | None  # commits not in the default branch; None: no default branch to compare with
    unpushed: int  # commits on no remote
    pr_merged: bool  # a pull request was merged at exactly this commit
    touched: float  # latest of: last commit, a changed file, a checkout, its creation
    size_kb: int
    in_use: bool  # a process has its working directory inside
    problem: str  # a check that failed for this row
    verdict: str = ""

    @property
    def merged(self):
        # review: after a failed check the refs may be old, so nothing counts as merged
        return not self.problem and (self.unmerged == 0 or self.pr_merged)


def run(*cmd, cwd=None):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    return subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True, env=env)


def git(cwd, *args):
    r = run("git", "-C", cwd, *args)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(str(a) for a in args)}: {r.stderr.strip()}")
    return r.stdout.rstrip("\n")


def find_repos(root):
    for folder, subdirs, files in os.walk(root):
        if ".git" in subdirs:
            yield Path(folder)
            subdirs[:] = []
        elif ".git" in files:  # a worktree or submodule; its repository is found on its own
            subdirs[:] = []
        else:
            subdirs[:] = sorted(d for d in subdirs if d != "node_modules" and not d.startswith("."))


def list_worktrees(repo):
    """(path, branch, head) of every linked worktree whose folder exists; the main checkout is not included."""
    found = []
    for block in git(repo, "worktree", "list", "--porcelain").split("\n\n")[1:]:
        fields = dict(line.partition(" ")[::2] for line in block.splitlines())
        if "prunable" in fields or "bare" in fields:
            continue
        branch = fields.get("branch", "").removeprefix("refs/heads/") or None
        found.append((Path(fields["worktree"]), branch, fields["HEAD"]))
    return found


def default_branch(repo):
    r = run("git", "-C", repo, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    if r.returncode == 0:
        return r.stdout.strip()
    for name in ("main", "master"):
        # review: the full ref name, so a local branch called "origin/main" is not taken for the remote one
        if run("git", "-C", repo, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{name}").returncode == 0:
            return f"origin/{name}"
    return None


def changed_files(worktree):
    """Every path that may hold uncommitted work, including what `git status` can be told to hide (review)."""
    # --untracked-files=all: a repository may set status.showUntrackedFiles=no, and each file is listed with its own time
    status = git(worktree, "--no-optional-locks", "status", "--porcelain", "-z", "--untracked-files=all")
    entries = [e for e in status.split("\0") if e]
    paths = []
    while entries:
        entry = entries.pop(0)
        if "R" in entry[:2] or "C" in entry[:2]:
            entries.pop(0)  # the path it was renamed or copied from
        paths.append(worktree / entry[3:])
    # files flagged assume-unchanged (lower-case tag) or skip-worktree (S): their edits never show in git status
    flagged = [e for e in git(worktree, "ls-files", "-v", "-z").split("\0") if e[:1].islower() or e[:1] == "S"]
    return paths + [worktree / e[2:] for e in flagged]


def admin_dir(worktree):
    return Path(git(worktree, "rev-parse", "--absolute-git-dir"))


def inside(folder, worktree):
    return folder == str(worktree) or folder.startswith(f"{worktree}/")


def last_touched(worktree, changed):
    """Latest sign of work: the last commit, a changed file, a checkout (HEAD), or the folder's creation.

    The index and the reflog are left out on purpose: `git status` rewrites the one and `git gc` the other, so both
    change without anybody working there.
    """
    folder = worktree.stat()
    times = [int(git(worktree, "log", "-1", "--format=%ct")), getattr(folder, "st_birthtime", folder.st_ctime),
             (admin_dir(worktree) / "HEAD").stat().st_mtime]
    times += [p.lstat().st_mtime for p in changed if p.is_symlink() or p.exists()]
    return max(times)


def gh_merged_prs(repo):
    """Head commits of the repository's merged pull requests."""
    r = run("gh", "pr", "list", "--state", "merged", "--limit", "1000", "--json", "headRefOid", cwd=repo)
    if r.returncode != 0:
        raise RuntimeError(f"gh pr list: {r.stderr.strip()}")
    return {pr["headRefOid"] for pr in json.loads(r.stdout)}


def running_cwds():
    r = run("lsof", "-a", "-d", "cwd", "-u", getpass.getuser(), "-Fn")
    cwds = [line[1:] for line in r.stdout.splitlines() if line.startswith("n")]
    if not cwds:
        raise RuntimeError(f"lsof listed no working directories: {r.stderr.strip()}")
    return cwds


def folder_kb(path):
    out = run("du", "-sk", path).stdout.split()
    if not out:
        raise RuntimeError(f"du gave no size for {path}")
    return int(out[0])


def verdict(row, now):
    if row.in_use or now - row.touched < QUIET_HOURS * HOUR:
        return "keep"
    # A detached worktree's commits must be merged: a remote branch that only happens to hold them can be deleted
    # tomorrow (review). On a branch they stay reachable, because the branch is kept unless it is merged.
    commits_are_safe = row.branch is not None or row.merged
    if row.dirty == 0 and not row.unfinished and commits_are_safe:
        return "delete"
    return "ask"


def audit(root, now, fetch=True, merged_prs=gh_merged_prs, cwds=running_cwds):
    in_use_dirs = cwds()
    rows = []
    for repo in find_repos(root):
        worktrees = list_worktrees(repo)
        if not worktrees:
            continue
        print(f"checking {repo} ({len(worktrees)} worktrees)", file=sys.stderr)
        fetch_problem = ""
        if fetch and "origin" in git(repo, "remote").split():
            try:
                git(repo, "fetch", "--prune", "--quiet", "origin")
            except RuntimeError as e:
                # Not swallowed: the row carries the error and main() exits 1. With old refs a merge is missed, so a
                # merged branch is kept instead of deleted; nothing is removed that should stay.
                fetch_problem = str(e)
        default = default_branch(repo)
        repo_rows = []
        for path, branch, head in worktrees:
            changed = changed_files(path)
            repo_rows.append(Row(
                repo=repo, path=path, branch=branch, head=head, default=default, dirty=len(changed),
                unfinished=any((admin_dir(path) / name).exists() for name in UNFINISHED),
                unmerged=int(git(path, "rev-list", "--count", f"refs/remotes/{default}..HEAD")) if default else None,
                unpushed=int(git(path, "rev-list", "--count", "HEAD", "--not", "--remotes")),
                pr_merged=False, touched=last_touched(path, changed), size_kb=folder_kb(path),
                in_use=any(inside(d, path) for d in in_use_dirs), problem=fetch_problem,
            ))
        candidates = [r for r in repo_rows if r.dirty == 0 and r.unmerged]
        if candidates:
            try:
                merged_heads = merged_prs(repo)
            except RuntimeError as e:
                # Not swallowed: same as the fetch above. Without the pull requests these branches count as unmerged
                # and are kept.
                merged_heads = set()
                for r in candidates:
                    r.problem = f"{r.problem} {e}".strip()
            for r in candidates:
                r.pr_merged = r.head in merged_heads
        for r in repo_rows:
            r.verdict = verdict(r, now)
        rows += repo_rows
    return sorted(rows, key=lambda r: (ORDER[r.verdict], -r.size_kb))


def remove(rows, cwds=running_cwds):
    """Remove every "delete" worktree, and its local branch when merged. Returns one line per worktree that stayed.

    The audit of many repositories takes minutes, so what can change meanwhile is checked again here (review).
    """
    failures = []
    for r in rows:
        if r.verdict != "delete":
            continue
        try:
            if git(r.path, "rev-parse", "HEAD") != r.head:
                raise RuntimeError("got a new commit since it was checked")
            if (run("git", "-C", r.path, "symbolic-ref", "--quiet", "--short", "HEAD").stdout.strip() or None) != r.branch:
                raise RuntimeError("is on another branch than when it was checked")
            if any(inside(d, r.path) for d in cwds()):
                raise RuntimeError("a process is running inside now")
            # Without --force git refuses if a file is modified or untracked; the setting makes it see untracked
            # files in a repository that hides them.
            git(r.repo, "-c", "status.showUntrackedFiles=all", "worktree", "remove", r.path)
            still_there = r.branch and git(r.repo, "rev-parse", f"refs/heads/{r.branch}") == r.head
            if r.merged and still_there and f"origin/{r.branch}" != r.default:
                git(r.repo, "branch", "-D", r.branch)
        except RuntimeError as e:
            failures.append(f"{r.path}: {e}")  # reported by main(), which then exits 1
    return failures


def gb(kb):
    return f"{kb / 1024 / 1024:.1f} GB"


def quiet(seconds):
    return f"{seconds / HOUR:.0f} h" if seconds < 48 * HOUR else f"{seconds / HOUR / 24:.0f} d"


def table(rows, now):
    home = str(Path.home())
    lines = [f"{'VERDICT':8}{'SIZE':>9}{'QUIET':>7}{'DIRTY':>7}{'UNMERGED':>10}{'UNPUSHED':>10}  {'NOTE':10}  WORKTREE (branch)"]
    for r in rows:
        unmerged = "?" if r.unmerged is None else str(r.unmerged)
        note = ", ".join(n for n in ("PR merged" if r.pr_merged else "", "in use" if r.in_use else "",
                                     "unfinished" if r.unfinished else "") if n)
        path = str(r.path).replace(home, "~", 1)
        lines.append(f"{r.verdict:8}{gb(r.size_kb):>9}{quiet(now - r.touched):>7}{r.dirty:>7}{unmerged:>10}{r.unpushed:>10}  {note:10}  "
                     f"{path} ({r.branch or 'detached'})")
        if r.problem:
            lines.append(f"{'':8}check failed: {r.problem}")
    lines.append("")
    for name in ORDER:
        group = [r for r in rows if r.verdict == name]
        lines.append(f"{name:8}{len(group):>4} worktrees {gb(sum(r.size_kb for r in group)):>9}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("root", nargs="?", type=Path, default=Path.home() / "Documents" / "GitHub")
    parser.add_argument("--remove", action="store_true", help='remove the "delete" worktrees')
    args = parser.parse_args()

    now = time.time()
    rows = audit(args.root.expanduser().resolve(), now=now)
    print(table(rows, now), flush=True)  # the plan is on screen (or in the log) before anything is removed
    failures = remove(rows) if args.remove else []
    if args.remove:
        print(f"\nremoved {sum(r.verdict == 'delete' for r in rows) - len(failures)} worktrees")
    for line in failures:
        print(f"NOT removed: {line}", file=sys.stderr)
    sys.exit(1 if failures or any(r.problem for r in rows) else 0)


if __name__ == "__main__":
    main()
