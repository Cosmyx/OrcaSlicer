"""Tests for sync.py branches: rebase of the open pull requests onto the regenerated DEV."""

from __future__ import annotations

import io
import json
import sys
import time
import unittest
from contextlib import redirect_stdout
from typing import List
from unittest import mock

from test_sync_support import CI_DIR, SyncCase, replay_json

sys.path.insert(0, str(CI_DIR))

import sync  # noqa: E402
from common import BOT_EMAIL, BOT_NAME  # noqa: E402
from sync_lib import branches as branches_lib  # noqa: E402
from sync_lib.gitops import WorkRepo  # noqa: E402
from sync_lib.github import CONFLICT_MARKER, TITLE_CONFLICTS, PullRequest  # noqa: E402

REPO = "Owner/Repo"


class BranchesCase(SyncCase):
    def setUp(self) -> None:
        super().setUp()
        self.up1 = self.make_upstream()
        self.make_ci(self.up1, replay=replay_json(rebase_prs=True))
        self.regenerate()
        self.old_dev = self.tip(self.origin, "DEV")
        self.pulls: List[PullRequest] = []
        self.fake = mock.Mock()
        self.fake.open_pulls.side_effect = lambda base: list(self.pulls)

    def regenerate(self, *extra: str) -> None:
        with redirect_stdout(io.StringIO()):
            code = sync.main(["regenerate", "--origin", str(self.origin), "--upstream", str(self.upstream),
                              "--replay", str(self.replay_file()), *extra])
        self.assertEqual(code, 0)

    def pr(self, number: int, branch: str, files, base=None, head_repo: str = REPO, author=None,
           target=None) -> str:
        self.checkout(base or self.old_dev, new_branch=branch)
        sha = self.commit(files, f"feat: pull request {number}", author=author)
        self.push(self.origin, sha, branch)
        self.pulls.append(PullRequest(number, f"https://example.invalid/pull/{number}", branch, sha, head_repo,
                                      target))
        return sha

    def branches(self, *extra: str) -> int:
        with mock.patch.object(sync, "make_github", return_value=self.fake), \
                redirect_stdout(io.StringIO()) as out:
            code = sync.main(["branches", "--origin", str(self.origin), "--repo", REPO, *extra])
        self.stdout = out.getvalue()
        return code

    def move_upstream(self, files=None) -> str:
        self.upstream_commit(files or {"src/c.txt": "c\n"})
        self.regenerate()
        return self.tip(self.origin, "DEV")


class BranchesTest(BranchesCase):
    def test_clean_pr_is_rebased_and_pushed_keeping_author(self) -> None:
        old = self.pr(10, "feat/one", {"src/feature.txt": "f\n"},
                      author={"GIT_AUTHOR_NAME": "Zo\u00eb \u00d8stergaard", "GIT_AUTHOR_EMAIL": "zoe@example.invalid"})
        dev = self.move_upstream()
        self.assertEqual(self.branches(), 0, self.stdout)
        new = self.tip(self.origin, "feat/one")
        self.assertNotEqual(new, old)
        self.assertEqual(self.run_git(["rev-parse", f"{new}^"], cwd=self.origin), dev)
        self.assertEqual(self.run_git(["log", "-1", "--format=%an|%ad|%s", "--date=raw", new], cwd=self.origin),
                         self.run_git(["log", "-1", "--format=%an|%ad|%s", "--date=raw", old], cwd=self.origin))
        out = self.outputs()
        self.assertEqual(json.loads(out["rebased"]), [10])
        self.assertEqual(json.loads(out["conflicts"]), [])
        self.fake.close_issue.assert_called_once()
        self.assertEqual(self.fake.close_issue.call_args[0][0], TITLE_CONFLICTS)

    def test_conflict_leaves_pr_untouched_comments_and_opens_issue(self) -> None:
        old = self.pr(11, "feat/conflict", {"src/a.txt": "mine\n"})
        self.move_upstream({"src/a.txt": "theirs\n"})
        self.assertEqual(self.branches(), 0)
        self.assertEqual(self.tip(self.origin, "feat/conflict"), old)
        out = self.outputs()
        self.assertEqual(json.loads(out["conflicts"]), [11])
        self.assertEqual(json.loads(out["notify_items"]),
                         [{"kind": "pr", "id": "11", "url": "https://example.invalid/pull/11",
                           "details": {"head": "feat/conflict", "parent_pr": None, "conflict_files": ["src/a.txt"]}}])
        self.fake.upsert_marked_comment.assert_called_once()
        number, marker, body = self.fake.upsert_marked_comment.call_args[0]
        self.assertEqual((number, marker), (11, CONFLICT_MARKER))
        self.assertIn("src/a.txt", body)
        self.fake.report_issue.assert_called_once()
        self.assertEqual(self.fake.report_issue.call_args[0][0], TITLE_CONFLICTS)
        self.assertIn("::warning::", self.stdout)

    def test_replayed_entries_and_forks_are_left_alone(self) -> None:
        self.pulls.append(PullRequest(1, "u1", "ci/cosmyx", self.tip(self.origin, "ci/cosmyx"), REPO))
        fork = self.pr(2, "feat/fork", {"src/f.txt": "x\n"}, head_repo="Someone/Fork")
        self.move_upstream()
        self.assertEqual(self.branches(), 0)
        self.assertEqual(self.tip(self.origin, "feat/fork"), fork)
        self.assertEqual(json.loads(self.outputs()["rebased"]), [])
        self.assertIn("replayed on DEV", self.summary())
        self.assertIn("another repository", self.summary())

    def test_pr_with_nothing_of_its_own_is_not_pushed(self) -> None:
        self.checkout(self.old_dev, new_branch="feat/empty")
        self.push(self.origin, self.old_dev, "feat/empty")
        self.pulls.append(PullRequest(3, "u3", "feat/empty", self.old_dev, REPO))
        self.move_upstream()
        self.assertEqual(self.branches(), 0)
        self.assertEqual(self.tip(self.origin, "feat/empty"), self.old_dev)
        self.assertIn("no commit of its own", self.summary())

    def test_pr_already_on_dev_is_skipped(self) -> None:
        dev = self.move_upstream()
        sha = self.pr(4, "feat/fresh", {"src/f.txt": "x\n"}, base=dev)
        self.assertEqual(self.branches(), 0)
        self.assertEqual(self.tip(self.origin, "feat/fresh"), sha)
        self.assertIn("already on DEV", self.summary())

    def test_pr_not_based_on_previous_is_a_conflict(self) -> None:
        sha = self.pr(5, "feat/stale", {"src/f.txt": "x\n"}, base=self.up1)
        self.move_upstream()
        self.assertEqual(self.branches(), 0)
        self.assertEqual(self.tip(self.origin, "feat/stale"), sha)
        self.assertEqual(json.loads(self.outputs()["conflicts"]), [5])

    def test_pr_with_merge_commit_keeps_it(self) -> None:
        self.checkout(self.old_dev, new_branch="side")
        side = self.commit({"src/side.txt": "s\n"}, "side")
        self.checkout(self.old_dev, new_branch="feat/merge")
        self.commit({"src/main.txt": "m\n"}, "main")
        self.run_git(["merge", "-q", "--no-ff", "-m", "merge side", side], cwd=self.work)
        head = self.run_git(["rev-parse", "HEAD"], cwd=self.work)
        self.push(self.origin, head, "feat/merge")
        self.pulls.append(PullRequest(6, "u6", "feat/merge", head, REPO))
        self.move_upstream()
        self.assertEqual(self.branches(), 0, self.stdout)
        new = self.tip(self.origin, "feat/merge")
        self.assertNotEqual(new, head)
        self.assertEqual(len(self.run_git(["rev-list", "--merges", f"DEV..{new}"], cwd=self.origin).split()), 1)

    def test_dry_run_pushes_and_comments_nothing(self) -> None:
        clean = self.pr(7, "feat/clean", {"src/f.txt": "x\n"})
        conflict = self.pr(8, "feat/bad", {"src/a.txt": "mine\n"})
        self.move_upstream({"src/a.txt": "theirs\n"})
        self.assertEqual(self.branches("--dry-run"), 0)
        self.assertEqual(self.tip(self.origin, "feat/clean"), clean)
        self.assertEqual(self.tip(self.origin, "feat/bad"), conflict)
        self.assertEqual(json.loads(self.outputs()["rebased"]), [7])
        self.assertIn("Would rebase #7", self.summary())
        self.fake.upsert_marked_comment.assert_not_called()
        self.fake.report_issue.assert_not_called()
        self.fake.close_issue.assert_not_called()

    def test_rebase_prs_false_is_a_no_op(self) -> None:
        self.ci_commit({".github/cosmyx/dev-replay.json": replay_json(rebase_prs=False)})
        sha = self.pr(9, "feat/off", {"src/f.txt": "x\n"})
        self.move_upstream()
        self.assertEqual(self.branches(), 0)
        self.assertEqual(self.tip(self.origin, "feat/off"), sha)
        self.assertIn("Skipped: rebase_prs is false", self.summary())
        self.assertEqual(json.loads(self.outputs()["rebased"]), [])
        self.fake.open_pulls.assert_called_once()
        self.fake.report_issue.assert_not_called()

    def test_without_previous_nothing_happens(self) -> None:
        sha = self.pr(12, "feat/x", {"src/f.txt": "x\n"})
        self.assertEqual(self.branches(), 0)
        self.assertEqual(self.tip(self.origin, "feat/x"), sha)
        self.assertIn("Skipped: DEV-previous does not exist", self.summary())

    def test_branch_moved_during_run_is_not_overwritten(self) -> None:
        self.pr(13, "feat/race", {"src/f.txt": "x\n"})
        self.move_upstream()
        # The pull request list is older than the branch: someone pushed meanwhile.
        self.checkout(self.tip(self.origin, "feat/race"), new_branch="feat/race")
        pushed = self.commit({"src/g.txt": "g\n"}, "pushed meanwhile")
        from sync_lib import branches as branches_lib
        real_fetch = branches_lib.fetch_pulls

        def racing_fetch(repo, origin, pulls):
            fetched = real_fetch(repo, origin, pulls)
            self.push(self.origin, pushed, "feat/race")
            return fetched

        with mock.patch.object(branches_lib, "fetch_pulls", racing_fetch):
            self.assertEqual(self.branches(), 0)
        self.assertEqual(self.tip(self.origin, "feat/race"), pushed)
        self.assertIn("moved during the run", self.summary())

    def test_missing_repo_is_usage_error(self) -> None:
        with redirect_stdout(io.StringIO()):
            self.assertEqual(sync.main(["branches", "--origin", str(self.origin)]), 2)

    def test_branch_with_slashes_and_unicode(self) -> None:
        self.pr(14, "feat/caf\u00e9/deep/name", {"src/u.txt": "u\n"})
        self.move_upstream()
        self.assertEqual(self.branches(), 0, self.stdout)
        self.assertEqual(json.loads(self.outputs()["rebased"]), [14])


class BranchesBaseTest(BranchesCase):
    """Old base read from each branch, stacks and manual rebases (decision 0246)."""

    def comment_for(self, number: int) -> str:
        for call in self.fake.upsert_marked_comment.call_args_list:
            if call[0][0] == number:
                return call[0][2]
        self.fail(f"no comment for #{number}")

    def test_branch_skipped_by_a_failed_run_is_rebased_by_the_next(self) -> None:
        """The PR is on DEV 1, DEV-previous is DEV 2: its own history gives its old base."""
        self.pr(20, "feat/late", {"src/late.txt": "l\n"})
        self.move_upstream({"src/c.txt": "c\n"})
        dev3 = self.move_upstream({"src/d.txt": "d\n"})
        self.assertNotEqual(self.tip(self.origin, "DEV-previous"), self.old_dev)
        self.assertEqual(self.branches(), 0, self.stdout)
        new = self.tip(self.origin, "feat/late")
        self.assertEqual(self.run_git(["rev-parse", f"{new}^"], cwd=self.origin), dev3)
        self.assertEqual(json.loads(self.outputs()["rebased"]), [20])

    def test_update_branch_merge_needs_a_manual_rebase(self) -> None:
        self.pr(21, "feat/updated", {"src/u.txt": "u\n"})
        self.move_upstream({"src/c.txt": "c\n"})
        self.checkout("feat/updated")
        self.run_git(["merge", "-q", "--no-ff", "-m", "Merge branch 'DEV' into feat/updated",
                      "refs/remotes/origin/DEV"], cwd=self.work)
        merged = self.run_git(["rev-parse", "HEAD"], cwd=self.work)
        self.push(self.origin, merged, "feat/updated")
        self.move_upstream({"src/d.txt": "d\n"})
        self.assertEqual(self.branches(), 0, self.stdout)
        self.assertEqual(self.tip(self.origin, "feat/updated"), merged)
        self.assertEqual(json.loads(self.outputs()["conflicts"]), [21])
        body = self.comment_for(21)
        self.assertIn(f"git rebase --rebase-merges --onto origin/DEV {self.old_dev} feat/updated", body)
        self.assertIn("Update branch", body)
        self.assertIn("manual rebase", self.summary())

    def test_stack_by_base_branch_is_rebased_parent_first(self) -> None:
        parent = self.pr(23, "feat/p", {"src/p.txt": "p\n"})
        child = self.pr(22, "feat/c", {"src/c2.txt": "c\n"}, base=parent, target="feat/p")
        self.move_upstream()
        self.assertEqual(self.branches(), 0, self.stdout)
        new_parent, new_child = self.tip(self.origin, "feat/p"), self.tip(self.origin, "feat/c")
        self.assertNotEqual(new_child, child)
        self.assertEqual(self.run_git(["rev-parse", f"{new_child}^"], cwd=self.origin), new_parent)
        self.assertEqual(json.loads(self.outputs()["rebased"]), [22, 23])

    def test_child_of_a_conflicting_parent_is_blocked(self) -> None:
        parent = self.pr(24, "feat/bad-parent", {"src/a.txt": "mine\n"})
        child = self.pr(25, "feat/child", {"src/c2.txt": "c\n"}, base=parent, target="feat/bad-parent")
        self.move_upstream({"src/a.txt": "theirs\n"})
        self.assertEqual(self.branches(), 0, self.stdout)
        self.assertEqual(self.tip(self.origin, "feat/bad-parent"), parent)
        self.assertEqual(self.tip(self.origin, "feat/child"), child)
        self.assertEqual(json.loads(self.outputs()["conflicts"]), [24, 25])
        details = {int(i["id"]): i["details"] for i in json.loads(self.outputs()["notify_items"])}
        self.assertEqual((details[24]["parent_pr"], details[25]["parent_pr"]), (None, 24))
        self.assertEqual(details[25]["head"], "feat/child")
        self.assertIn("blocked by #24", self.comment_for(25))
        self.assertIn("blocked by #24", self.summary())

    def test_pull_request_to_another_base_is_ignored(self) -> None:
        sha = self.pr(26, "feat/release", {"src/r.txt": "r\n"}, target="main")
        self.move_upstream()
        self.assertEqual(self.branches(), 0, self.stdout)
        self.assertEqual(self.tip(self.origin, "feat/release"), sha)
        self.assertNotIn("#26", self.summary())

    def test_conflict_comment_gives_the_exact_command(self) -> None:
        self.pr(27, "feat/clash", {"src/a.txt": "mine\n"})
        self.move_upstream({"src/a.txt": "theirs\n"})
        self.assertEqual(self.branches(), 0)
        self.assertIn(f"git rebase --rebase-merges --onto origin/DEV {self.old_dev} feat/clash",
                      self.comment_for(27))



class DeterministicRebaseTest(BranchesCase):
    """Same commits rebased onto the same DEV give the same shas (decision 0246, determinism rule)."""

    def test_rebase_stamps_the_bot_and_the_author_date(self) -> None:
        self.pr(50, "feat/stamp", {"src/s.txt": "s\n"})
        self.move_upstream()
        with mock.patch.dict("os.environ", {"GIT_COMMITTER_NAME": "Someone", "GIT_COMMITTER_EMAIL": "s@x.invalid"}):
            self.assertEqual(self.branches(), 0, self.stdout)
        fields = self.run_git(["log", "-1", "--format=%cn|%ce|%ad|%cd", "--date=raw", "feat/stamp"],
                              cwd=self.origin).split("|")
        self.assertEqual(fields[:2], [BOT_NAME, BOT_EMAIL])
        self.assertEqual(fields[2], fields[3])

    def test_rebasing_twice_gives_the_same_shas(self) -> None:
        sha = self.pr(51, "feat/twice", {"src/t.txt": "t\n"})
        self.move_upstream()
        self.assertEqual(self.branches(), 0, self.stdout)
        first = self.tip(self.origin, "feat/twice")
        self.push(self.origin, sha, "feat/twice")
        time.sleep(1.1)
        self.assertEqual(self.branches(), 0, self.stdout)
        self.assertEqual(self.tip(self.origin, "feat/twice"), first)

    def test_rerun_pushes_nothing(self) -> None:
        self.pr(52, "feat/again", {"src/a2.txt": "a\n"})
        self.move_upstream()
        self.assertEqual(self.branches(), 0, self.stdout)
        first = self.tip(self.origin, "feat/again")
        with mock.patch.object(WorkRepo, "push", side_effect=AssertionError("pushed on a rerun")):
            self.assertEqual(self.branches(), 0, self.stdout)
        self.assertEqual(self.tip(self.origin, "feat/again"), first)
        self.assertEqual(json.loads(self.outputs()["rebased"]), [])

    def test_child_rebased_alone_shares_its_parents_rebased_commits(self) -> None:
        """A child branched before the parent's review fix is a stack root, yet its parent commit has the same sha."""
        first = self.pr(53, "feat/par", {"src/par.txt": "p1\n"})
        self.pr(54, "feat/chi", {"src/chi.txt": "c\n"}, base=first, target="feat/par")
        self.checkout(first, new_branch="feat/par")
        self.push(self.origin, self.commit({"src/par.txt": "p2\n"}, "fix: review of the parent"), "feat/par")
        self.move_upstream()
        real_rebase = branches_lib._rebase

        def later_rebase(*args, **kwargs):
            time.sleep(1.1)
            return real_rebase(*args, **kwargs)

        with mock.patch.object(branches_lib, "_rebase", later_rebase):
            self.assertEqual(self.branches(), 0, self.stdout)
        new_parent, new_child = self.tip(self.origin, "feat/par"), self.tip(self.origin, "feat/chi")
        self.assertEqual(self.run_git(["rev-parse", f"{new_child}^"], cwd=self.origin),
                         self.run_git(["rev-parse", f"{new_parent}^"], cwd=self.origin))

    def test_parent_emptied_by_upstream_sends_the_grandchild_through(self) -> None:
        """grandparent (upstreamed) <- parent <- child: the parent goes onto DEV, the child onto the parent."""
        grand = self.pr(55, "feat/g", {"src/g.txt": "g\n"})
        parent = self.pr(56, "feat/gp", {"src/gp.txt": "p\n"}, base=grand, target="feat/g")
        self.pr(57, "feat/gc", {"src/gc.txt": "c\n"}, base=parent, target="feat/gp")
        dev = self.move_upstream({"src/g.txt": "g\n"})
        self.assertEqual(self.branches(), 0, self.stdout)
        self.assertEqual(self.tip(self.origin, "feat/g"), grand)
        new_parent, new_child = self.tip(self.origin, "feat/gp"), self.tip(self.origin, "feat/gc")
        self.assertEqual(self.run_git(["rev-parse", f"{new_parent}^"], cwd=self.origin), dev)
        self.assertEqual(self.run_git(["rev-parse", f"{new_child}^"], cwd=self.origin), new_parent)
        self.assertEqual(json.loads(self.outputs()["rebased"]), [56, 57])


if __name__ == "__main__":
    unittest.main()
