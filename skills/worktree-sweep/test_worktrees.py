import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import worktrees

HOUR = 3600
START = time.time()
A_DAY_LATER = START + 25 * HOUR  # everything a test creates is then untouched for more than 24 hours
IDENT = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def git(cwd, *args, at=START):
    stamp = f"{int(at)} +0000"
    env = dict(os.environ, **IDENT, GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp)
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True, env=env).stdout.strip()


def make_repo(tmp, with_origin=True):
    """<tmp>/code/repo with one commit on main; pushed to the bare <tmp>/origin.git unless with_origin=False."""
    repo = Path(tmp).resolve() / "code" / "repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-b", "main")
    (repo / "README").write_text("hi")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "first")
    if with_origin:
        origin = Path(tmp).resolve() / "origin.git"
        git(repo, "init", "--bare", "-b", "main", str(origin))
        git(repo, "remote", "add", "origin", str(origin))
        git(repo, "push", "-u", "origin", "main")
        git(repo, "remote", "set-head", "origin", "main")
    return repo


def add_worktree(repo, name, detached=False):
    path = repo.parent / "repo.worktrees" / name
    git(repo, "worktree", "add", *(["--detach"] if detached else ["-b", name]), str(path))
    return path


def commit(worktree, filename, at=START):
    (worktree / filename).write_text("x")
    git(worktree, "add", ".")
    git(worktree, "commit", "-m", filename, at=at)


def audit(tmp, now=A_DAY_LATER, **kwargs):
    options = {"fetch": False, "merged_prs": lambda repo: set(), "cwds": lambda: []}
    options.update(kwargs)
    return worktrees.audit(Path(tmp).resolve() / "code", now=now, **options)


def branches(repo):
    return git(repo, "branch", "--format=%(refname:short)").split()


class Verdicts(unittest.TestCase):
    def test_clean_merged_worktree_untouched_for_a_day_is_marked_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            done = add_worktree(repo, "done")
            commit(done, "a.txt")
            git(done, "push", "origin", "done:main")

            rows = audit(tmp)

            self.assertEqual([(r.branch, r.verdict) for r in rows], [("done", "delete")])

    def test_worktree_made_an_hour_ago_is_kept_even_when_merged(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            done = add_worktree(repo, "done")
            commit(done, "a.txt")
            git(done, "push", "origin", "done:main")

            rows = audit(tmp, now=START + HOUR)

            self.assertEqual([r.verdict for r in rows], ["keep"])

    def test_commit_made_in_the_last_day_keeps_the_worktree(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            done = add_worktree(repo, "done")
            commit(done, "a.txt", at=A_DAY_LATER - HOUR)
            git(done, "push", "origin", "done:main")

            rows = audit(tmp)

            self.assertEqual([r.verdict for r in rows], ["keep"])

    def test_uncommitted_file_edited_in_the_last_day_keeps_the_worktree(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            wip = add_worktree(repo, "wip")
            (wip / "draft.txt").write_text("in progress")
            os.utime(wip / "draft.txt", (A_DAY_LATER - HOUR, A_DAY_LATER - HOUR))

            rows = audit(tmp)

            self.assertEqual([r.verdict for r in rows], ["keep"])

    def test_checkout_in_the_last_day_keeps_the_worktree(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            add_worktree(repo, "deploy", detached=True)
            head_file = repo / ".git" / "worktrees" / "deploy" / "HEAD"
            os.utime(head_file, (A_DAY_LATER - HOUR, A_DAY_LATER - HOUR))

            rows = audit(tmp)

            self.assertEqual([r.verdict for r in rows], ["keep"])

    def test_git_status_or_housekeeping_inside_does_not_count_as_touched(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            add_worktree(repo, "done")
            admin = repo / ".git" / "worktrees" / "done"
            os.utime(admin / "index", (A_DAY_LATER - HOUR, A_DAY_LATER - HOUR))
            os.utime(admin / "logs" / "HEAD", (A_DAY_LATER - HOUR, A_DAY_LATER - HOUR))

            rows = audit(tmp)

            self.assertEqual([r.verdict for r in rows], ["delete"])

    def test_worktree_with_a_running_process_inside_is_kept_however_old(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            busy = add_worktree(repo, "busy")
            add_worktree(repo, "idle")

            rows = audit(tmp, cwds=lambda: [str(busy / "apps")])

            self.assertEqual({r.branch: r.verdict for r in rows}, {"busy": "keep", "idle": "delete"})

    def test_old_worktree_with_an_uncommitted_file_is_marked_ask(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            done = add_worktree(repo, "done")
            commit(done, "a.txt")
            git(done, "push", "origin", "done:main")
            (done / "notes.txt").write_text("not committed")

            rows = audit(tmp)

            self.assertEqual([(r.verdict, r.dirty) for r in rows], [("ask", 1)])

    def test_old_clean_worktree_whose_commits_are_pushed_but_not_merged_is_marked_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            open_pr = add_worktree(repo, "open-pr")
            commit(open_pr, "a.txt")
            git(open_pr, "push", "origin", "open-pr")

            rows = audit(tmp)

            self.assertEqual([(r.verdict, r.unmerged, r.unpushed) for r in rows], [("delete", 1, 0)])

    def test_old_clean_worktree_whose_commits_are_only_on_its_local_branch_is_marked_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            local = add_worktree(repo, "local")
            commit(local, "a.txt")

            rows = audit(tmp)

            self.assertEqual([(r.verdict, r.unpushed) for r in rows], [("delete", 1)])

    def test_old_detached_worktree_with_a_commit_that_exists_nowhere_else_is_marked_ask(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            loose = add_worktree(repo, "loose", detached=True)
            commit(loose, "a.txt")

            rows = audit(tmp)

            self.assertEqual([(r.branch, r.verdict) for r in rows], [(None, "ask")])

    def test_old_detached_worktree_at_a_merged_commit_is_marked_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            add_worktree(repo, "deploy", detached=True)

            rows = audit(tmp)

            self.assertEqual([(r.branch, r.verdict) for r in rows], [(None, "delete")])

    def test_merge_done_on_origin_since_the_last_fetch_is_seen(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            done = add_worktree(repo, "done")
            commit(done, "a.txt")
            git(done, "push", "origin", "done")
            git(Path(tmp).resolve() / "origin.git", "update-ref", "refs/heads/main", "refs/heads/done")

            rows = audit(tmp, fetch=True)

            self.assertEqual([r.unmerged for r in rows], [0])

    def test_main_checkout_is_never_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_repo(tmp)

            rows = audit(tmp)

            self.assertEqual(rows, [])

    def test_unreadable_pull_requests_show_as_a_failed_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            wip = add_worktree(repo, "wip")
            commit(wip, "a.txt")

            def no_access(repo):
                raise RuntimeError("gh pr list: HTTP 404")

            rows = audit(tmp, merged_prs=no_access)

            self.assertEqual([r.problem for r in rows], ["gh pr list: HTTP 404"])

    def test_untracked_file_is_seen_even_when_the_repository_hides_untracked_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            done = add_worktree(repo, "done")
            git(repo, "config", "status.showUntrackedFiles", "no")
            (done / "notes.txt").write_text("not committed")

            rows = audit(tmp)

            self.assertEqual([(r.verdict, r.dirty) for r in rows], [("ask", 1)])

    def test_edit_that_git_status_hides_behind_assume_unchanged_is_marked_ask(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            done = add_worktree(repo, "done")
            git(done, "update-index", "--assume-unchanged", "README")
            (done / "README").write_text("a local edit nobody committed")

            rows = audit(tmp)

            self.assertEqual([r.verdict for r in rows], ["ask"])

    def test_worktree_paused_in_the_middle_of_a_rebase_is_marked_ask(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            wip = add_worktree(repo, "wip")
            commit(wip, "a.txt")
            pause = dict(os.environ, **IDENT, GIT_SEQUENCE_EDITOR="sh -c 'echo break > \"$0\"'")
            subprocess.run(["git", "-C", str(wip), "rebase", "-i", "HEAD~1"], check=True, capture_output=True, env=pause)

            rows = audit(tmp)

            self.assertEqual([r.verdict for r in rows], ["ask"])

    def test_old_detached_worktree_at_a_pushed_but_unmerged_commit_is_marked_ask(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            review = add_worktree(repo, "review", detached=True)
            commit(review, "a.txt")
            git(review, "push", "origin", "HEAD:refs/heads/someone-elses-branch")

            rows = audit(tmp)

            self.assertEqual([(r.unpushed, r.verdict) for r in rows], [(0, "ask")])


class Remove(unittest.TestCase):
    def test_merged_worktree_goes_with_its_branch_and_recent_ones_stay(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            done = add_worktree(repo, "done")
            commit(done, "a.txt")
            git(done, "push", "origin", "done:main")
            wip = add_worktree(repo, "wip")
            commit(wip, "b.txt", at=A_DAY_LATER - HOUR)

            failures = worktrees.remove(audit(tmp), cwds=lambda: [])

            self.assertEqual(failures, [])
            self.assertEqual((done.exists(), wip.exists()), (False, True))
            self.assertEqual(branches(repo), ["main", "wip"])

    def test_worktree_with_unmerged_commits_goes_but_its_branch_and_commits_stay(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            local = add_worktree(repo, "local")
            commit(local, "a.txt")
            head = git(local, "rev-parse", "HEAD")

            failures = worktrees.remove(audit(tmp), cwds=lambda: [])

            self.assertEqual(failures, [])
            self.assertFalse(local.exists())
            self.assertEqual(git(repo, "rev-parse", "local"), head)

    def test_branch_of_a_pull_request_merged_at_this_commit_is_deleted_with_the_worktree(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            squashed = add_worktree(repo, "squashed")
            commit(squashed, "a.txt")
            head = git(squashed, "rev-parse", "HEAD")

            worktrees.remove(audit(tmp, merged_prs=lambda repo: {head}), cwds=lambda: [])

            self.assertEqual(branches(repo), ["main"])

    def test_branch_with_a_commit_made_after_its_pull_request_was_merged_is_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            squashed = add_worktree(repo, "squashed")
            commit(squashed, "a.txt")
            merged_head = git(squashed, "rev-parse", "HEAD")
            commit(squashed, "b.txt")

            worktrees.remove(audit(tmp, merged_prs=lambda repo: {merged_head}), cwds=lambda: [])

            self.assertEqual(branches(repo), ["main", "squashed"])

    def test_branch_is_kept_when_the_pull_requests_could_not_be_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            wip = add_worktree(repo, "wip")
            commit(wip, "a.txt")

            def no_access(repo):
                raise RuntimeError("gh pr list: HTTP 404")

            worktrees.remove(audit(tmp, merged_prs=no_access), cwds=lambda: [])

            self.assertEqual(branches(repo), ["main", "wip"])

    def test_worktree_that_got_a_commit_after_the_audit_is_reported_and_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            done = add_worktree(repo, "done")
            commit(done, "a.txt")
            git(done, "push", "origin", "done:main")
            rows = audit(tmp)
            commit(done, "late.txt")

            failures = worktrees.remove(rows, cwds=lambda: [])

            self.assertEqual(len(failures), 1)
            self.assertTrue(done.exists())

    def test_worktree_that_got_an_uncommitted_file_after_the_audit_is_reported_and_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            done = add_worktree(repo, "done")
            commit(done, "a.txt")
            git(done, "push", "origin", "done:main")
            rows = audit(tmp)
            (done / "late.txt").write_text("new work")

            failures = worktrees.remove(rows, cwds=lambda: [])

            self.assertEqual(len(failures), 1)
            self.assertTrue((done / "late.txt").exists())

    def test_untracked_file_added_after_the_audit_survives_even_when_git_hides_untracked_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            done = add_worktree(repo, "done")
            git(repo, "config", "status.showUntrackedFiles", "no")
            rows = audit(tmp)
            (done / "late.txt").write_text("new work")

            failures = worktrees.remove(rows, cwds=lambda: [])

            self.assertEqual(len(failures), 1)
            self.assertTrue((done / "late.txt").exists())

    def test_process_that_entered_after_the_audit_keeps_the_worktree(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            done = add_worktree(repo, "done")
            rows = audit(tmp)

            failures = worktrees.remove(rows, cwds=lambda: [str(done / "apps")])

            self.assertEqual(len(failures), 1)
            self.assertTrue(done.exists())

    def test_branch_that_was_moved_to_unmerged_work_after_the_audit_is_not_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            done = add_worktree(repo, "done")
            wip = add_worktree(repo, "wip")
            commit(wip, "b.txt", at=A_DAY_LATER - HOUR)
            rows = audit(tmp)
            git(done, "checkout", "--detach")
            git(repo, "branch", "-f", "done", "wip")

            worktrees.remove(rows, cwds=lambda: [])

            self.assertEqual(git(repo, "rev-parse", "done"), git(repo, "rev-parse", "wip"))

    def test_branch_is_kept_when_the_fetch_failed_although_old_refs_call_it_merged(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            done = add_worktree(repo, "done")
            commit(done, "a.txt")
            git(done, "push", "origin", "done:main")
            git(repo, "remote", "set-url", "origin", str(Path(tmp) / "gone.git"))

            rows = audit(tmp, fetch=True)
            worktrees.remove(rows, cwds=lambda: [])

            self.assertEqual([bool(r.problem) for r in rows], [True])
            self.assertEqual(branches(repo), ["done", "main"])

    def test_local_branch_that_is_named_like_the_remote_default_is_not_taken_for_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp, with_origin=False)
            path = repo.parent / "repo.worktrees" / "odd"
            git(repo, "worktree", "add", "-b", "origin/main", str(path))
            commit(path, "a.txt")

            worktrees.remove(audit(tmp), cwds=lambda: [])

            self.assertEqual(branches(repo), ["main", "origin/main"])




def audit_branches(tmp, now=A_DAY_LATER, **kwargs):
    options = {"fetch": False, "merged_prs": lambda repo: set()}
    options.update(kwargs)
    return worktrees.audit_branches(Path(tmp).resolve() / "code", now=now, **options)


def branch_from_main(repo, name, filename=None, at=START):
    """A local branch that is checked out nowhere, with one commit of its own when a filename is given."""
    git(repo, "branch", name)
    if filename:
        path = add_worktree_for(repo, name)
        commit(path, filename, at=at)
        git(repo, "worktree", "remove", str(path))


def add_worktree_for(repo, branch):
    path = repo.parent / "repo.worktrees" / branch.replace("/", "-")
    git(repo, "worktree", "add", str(path), branch)
    return path


class Branches(unittest.TestCase):
    def test_merged_branch_without_a_worktree_untouched_for_a_day_is_marked_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            branch_from_main(repo, "feat/VAULT-1-done", "a.txt")
            git(repo, "push", "origin", "feat/VAULT-1-done:main")
            git(repo, "fetch", "origin")

            rows = audit_branches(tmp)

            self.assertEqual([(r.name, r.verdict) for r in rows], [("feat/VAULT-1-done", "delete")])

    def test_unmerged_branch_is_marked_open_and_never_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            branch_from_main(repo, "feat/VAULT-2-half", "a.txt")

            rows = audit_branches(tmp)

            self.assertEqual([(r.name, r.verdict, r.unmerged) for r in rows], [("feat/VAULT-2-half", "open", 1)])

    def test_merged_branch_with_a_commit_in_the_last_day_is_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            branch_from_main(repo, "feat/VAULT-3-fresh", "a.txt", at=A_DAY_LATER - HOUR)
            git(repo, "push", "origin", "feat/VAULT-3-fresh:main")
            git(repo, "fetch", "origin")

            rows = audit_branches(tmp)

            self.assertEqual([r.verdict for r in rows], ["keep"])

    def test_branch_checked_out_in_the_main_folder_or_a_worktree_is_not_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            add_worktree(repo, "in-a-worktree")

            self.assertEqual(audit_branches(tmp), [])

    def test_local_default_branch_is_not_listed_when_another_branch_is_checked_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            git(repo, "checkout", "-b", "work")

            self.assertEqual(audit_branches(tmp), [])

    def test_branch_of_a_pull_request_merged_at_its_commit_is_marked_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            branch_from_main(repo, "feat/VID-9-squashed", "a.txt")
            head = git(repo, "rev-parse", "feat/VID-9-squashed")

            rows = audit_branches(tmp, merged_prs=lambda repo: {head})

            self.assertEqual([r.verdict for r in rows], ["delete"])

    def test_nothing_counts_as_merged_when_the_pull_requests_could_not_be_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            branch_from_main(repo, "feat/VID-9-squashed", "a.txt")

            def broken(repo):
                raise RuntimeError("gh pr list: no network")

            rows = audit_branches(tmp, merged_prs=broken)

            self.assertEqual([(r.verdict, bool(r.problem)) for r in rows], [("open", True)])

    def test_ticket_is_read_from_the_branch_name_in_any_case(self):
        self.assertEqual(worktrees.ticket("feat/vault-103-passkeys"), "VAULT-103")
        self.assertEqual(worktrees.ticket("task/MKT-28"), "MKT-28")
        self.assertEqual(worktrees.ticket("fix/pms-docs5-findings"), "")
        self.assertEqual(worktrees.ticket(None), "")
        self.assertEqual(worktrees.ticket("ch-paas/cloud-backup-20260806"), "")
        self.assertEqual(worktrees.ticket("experiment/replica-scaling-fix-2026-05-26"), "")

    def test_remote_branches_already_merged_are_listed_without_the_default_branch(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            git(repo, "push", "origin", "main:old-and-merged")
            branch_from_main(repo, "still-open", "a.txt")
            git(repo, "push", "origin", "still-open")
            git(repo, "fetch", "origin")

            self.assertEqual(worktrees.merged_remote_branches(repo), ["old-and-merged"])


class RemoveBranches(unittest.TestCase):
    def test_delete_branches_go_and_open_ones_stay(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            branch_from_main(repo, "done", "a.txt")
            git(repo, "push", "origin", "done:main")
            git(repo, "fetch", "origin")
            branch_from_main(repo, "half", "b.txt")

            failures = worktrees.remove_branches(audit_branches(tmp))

            self.assertEqual(failures, [])
            self.assertEqual(branches(repo), ["half", "main"])

    def test_branch_that_got_a_commit_after_the_audit_is_reported_and_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            branch_from_main(repo, "done", "a.txt")
            git(repo, "push", "origin", "done:main")
            git(repo, "fetch", "origin")
            rows = audit_branches(tmp)
            path = add_worktree_for(repo, "done")
            commit(path, "late.txt")
            git(repo, "worktree", "remove", str(path))

            failures = worktrees.remove_branches(rows)

            self.assertEqual(len(failures), 1)
            self.assertIn("done", branches(repo))

    def test_branch_that_was_checked_out_after_the_audit_is_reported_and_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            branch_from_main(repo, "done", "a.txt")
            git(repo, "push", "origin", "done:main")
            git(repo, "fetch", "origin")
            rows = audit_branches(tmp)
            add_worktree_for(repo, "done")

            failures = worktrees.remove_branches(rows)

            self.assertEqual(len(failures), 1)
            self.assertIn("done", branches(repo))

    def test_branch_that_shares_its_name_with_a_tag_is_still_judged(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            branch_from_main(repo, "release", "a.txt")
            git(repo, "tag", "release", "main")

            rows = audit_branches(tmp)

            self.assertEqual([(r.name, r.verdict) for r in rows], [("release", "open")])

    def test_nothing_is_deleted_when_origin_has_another_default_branch_than_recorded_here(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            branch_from_main(repo, "done", "a.txt")
            git(repo, "push", "origin", "done:main")
            git(repo, "push", "origin", "main:trunk")
            git(Path(tmp).resolve() / "origin.git", "symbolic-ref", "HEAD", "refs/heads/trunk")

            rows = audit_branches(tmp, fetch=True)

            self.assertEqual([(r.verdict, bool(r.problem)) for r in rows], [("open", True)])

    def test_fetch_does_not_prune_local_branches_of_a_repository_that_fetches_into_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(tmp)
            branch_from_main(repo, "only-here", "a.txt")
            git(repo, "config", "remote.origin.fetch", "+refs/heads/*:refs/heads/*")

            audit_branches(tmp, fetch=True)

            self.assertIn("only-here", branches(repo))

if __name__ == "__main__":
    unittest.main()
