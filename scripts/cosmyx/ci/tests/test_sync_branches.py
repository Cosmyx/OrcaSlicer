"""Tests for sync.py branches: the open pull requests are tested against the regenerated target, never pushed."""

from __future__ import annotations

import io
import json
import os
import sys
import time
import unittest
from contextlib import redirect_stdout
from typing import List, Optional
from unittest import mock

from test_sync_support import CI_DIR, SyncCase

sys.path.insert(0, str(CI_DIR))

import sync  # noqa: E402
from common import BOT_EMAIL, BOT_NAME  # noqa: E402
from sync_lib import branches as branches_lib  # noqa: E402
from sync_lib.gitops import WorkRepo  # noqa: E402
from sync_lib.github import CONFLICT_MARKER, PullRequest  # noqa: E402

REPO = "Owner/Repo"


class BranchesCase(SyncCase):
    def setUp(self) -> None:
        super().setUp()
        self.up1 = self.make_upstream()
        self.make_ci(self.up1)
        self.regenerate()
        self.old_dev = self.tip(self.origin, "DEV")
        self.pulls: List[PullRequest] = []
        self.fake = mock.Mock()
        self.fake.open_pulls.side_effect = lambda base: list(self.pulls)
        self.scratch = self.tmp / "scratch"
        self.outcome: Optional[branches_lib.Outcome] = None

    def regenerate(self, *extra: str) -> None:
        with redirect_stdout(io.StringIO()):
            code = sync.main(["regenerate", "--origin", str(self.origin), "--upstream", str(self.upstream),
                              "--config", str(self.config_file()), "--target", "DEV", *extra])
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
        """Run the command; the outcome and the scratch repository stay readable afterwards."""
        real = branches_lib.test_pulls

        def keep(*args, **kwargs):
            self.outcome = real(*args, **kwargs)
            return self.outcome

        with mock.patch.object(sync, "make_github", return_value=self.fake), \
                mock.patch.object(branches_lib, "test_pulls", keep), redirect_stdout(io.StringIO()) as out:
            code = sync.main(["branches", "--origin", str(self.origin), "--repo", REPO, "--config",
                              str(self.config_file()), "--target", "DEV", "--work-dir", str(self.scratch), *extra])
        self.stdout = out.getvalue()
        return code

    def local(self, number: int) -> str:
        """Tip of the local rebase of pull request `number` (scratch repository)."""
        assert self.outcome is not None
        return self.outcome.new_tips[number]

    def scratch_git(self, *args: str) -> str:
        return self.run_git(list(args), cwd=self.scratch)

    def move_upstream(self, files=None) -> str:
        self.upstream_commit(files or {"src/c.txt": "c\n"})
        self.regenerate()
        return self.tip(self.origin, "DEV")


class BranchesTest(BranchesCase):
    def test_clean_pr_is_reported_clean_and_never_pushed(self) -> None:
        old = self.pr(10, "feat/one", {"src/feature.txt": "f\n"},
                      author={"GIT_AUTHOR_NAME": "Zo\u00eb \u00d8stergaard", "GIT_AUTHOR_EMAIL": "zoe@example.invalid"})
        dev = self.move_upstream()
        with mock.patch.object(WorkRepo, "push", side_effect=AssertionError("the sync pushed a PR branch")):
            self.assertEqual(self.branches(), 0, self.stdout)
        self.assertEqual(self.tip(self.origin, "feat/one"), old)
        self.assertEqual(self.scratch_git("rev-parse", f"{self.local(10)}^"), dev)
        out = self.outputs()
        self.assertEqual(json.loads(out["clean"]), [10])
        self.assertEqual(json.loads(out["conflicts"]), [])
        self.assertNotIn("rebased", out)
        self.assertIn("Clean #10", self.summary())
        self.assertIn("Nothing is pushed", self.summary())
        # A clean pull request only gets an existing conflict comment updated, never a new one.
        self.fake.upsert_marked_comment.assert_called_once()
        self.assertEqual(self.fake.upsert_marked_comment.call_args[0][:2], (10, CONFLICT_MARKER))
        self.assertIn("now rebases cleanly", self.fake.upsert_marked_comment.call_args[0][2])
        self.assertIs(self.fake.upsert_marked_comment.call_args[1]["create"], False)

    def test_conflict_is_reported_with_the_command_in_one_comment_and_no_issue(self) -> None:
        old = self.pr(11, "feat/conflict", {"src/a.txt": "mine\n"})
        self.move_upstream({"src/a.txt": "theirs\n"})
        self.assertEqual(self.branches(), 0)
        self.assertEqual(self.tip(self.origin, "feat/conflict"), old)
        out = self.outputs()
        self.assertEqual(json.loads(out["conflicts"]), [11])
        command = f"git rebase --rebase-merges --onto origin/DEV {self.old_dev} feat/conflict"
        self.assertEqual(json.loads(out["notify_items"]),
                         [{"kind": "pr", "id": "11", "url": "https://example.invalid/pull/11",
                           "details": {"head": "feat/conflict", "parent_pr": None, "conflict_files": ["src/a.txt"],
                                       "rebase_command": command}}])
        self.fake.upsert_marked_comment.assert_called_once()
        number, marker, body = self.fake.upsert_marked_comment.call_args[0]
        self.assertEqual((number, marker), (11, CONFLICT_MARKER))
        self.assertIs(self.fake.upsert_marked_comment.call_args[1]["create"], True)
        self.assertIn("src/a.txt", body)
        self.assertIn(command, body)
        self.assertIn("never changes the branch", body)
        self.assertIn(command, self.summary())
        self.assertIn("::warning::", self.stdout)
        # The sync opens no issue (decision 0254): only the comment and the notification.
        self.assertEqual([c[0] for c in self.fake.method_calls], ["open_pulls", "upsert_marked_comment"])

    def test_comment_failure_never_fails_the_run(self) -> None:
        self.pr(11, "feat/conflict", {"src/a.txt": "mine\n"})
        self.move_upstream({"src/a.txt": "theirs\n"})
        self.fake.upsert_marked_comment.side_effect = sync.CosmyxCIError("HTTP 502")
        self.assertEqual(self.branches(), 0)
        self.assertIn("Could not comment on #11", self.stdout)

    def test_replayed_branches_of_any_target_and_forks_are_left_alone(self) -> None:
        self.pulls.append(PullRequest(1, "u1", "ci/cosmyx", self.tip(self.origin, "ci/cosmyx"), REPO))
        fork = self.pr(2, "feat/fork", {"src/f.txt": "x\n"}, head_repo="Someone/Fork")
        self.move_upstream()
        self.assertEqual(self.branches(), 0)
        self.assertEqual(self.tip(self.origin, "feat/fork"), fork)
        self.assertEqual(json.loads(self.outputs()["clean"]), [])
        self.assertIn("replayed by the sync", self.summary())
        self.assertIn("another repository", self.summary())
        # A pull request left alone only gets an existing comment updated to say so, never a new one.
        calls = {c[0][0]: c for c in self.fake.upsert_marked_comment.call_args_list}
        self.assertEqual(set(calls), {1, 2})
        for number, why in ((1, "replayed by the sync"), (2, "another repository")):
            self.assertIs(calls[number][1]["create"], False)
            self.assertIn("was not tested (", calls[number][0][2])
            self.assertIn(why, calls[number][0][2])

    def test_pr_with_nothing_of_its_own_is_left(self) -> None:
        self.checkout(self.old_dev, new_branch="feat/empty")
        self.push(self.origin, self.old_dev, "feat/empty")
        self.pulls.append(PullRequest(3, "u3", "feat/empty", self.old_dev, REPO))
        self.move_upstream()
        self.assertEqual(self.branches(), 0)
        self.assertEqual(self.tip(self.origin, "feat/empty"), self.old_dev)
        self.assertIn("no commit of its own", self.summary())
        self.fake.upsert_marked_comment.assert_called_once()
        self.assertIn("up to date with `DEV`", self.fake.upsert_marked_comment.call_args[0][2])
        self.assertIs(self.fake.upsert_marked_comment.call_args[1]["create"], False)

    def test_pr_already_on_target_is_skipped(self) -> None:
        dev = self.move_upstream()
        sha = self.pr(4, "feat/fresh", {"src/f.txt": "x\n"}, base=dev)
        self.assertEqual(self.branches(), 0)
        self.assertEqual(self.tip(self.origin, "feat/fresh"), sha)
        self.assertIn("already on DEV", self.summary())

    def test_pr_not_based_on_a_regenerated_target_is_a_conflict(self) -> None:
        sha = self.pr(5, "feat/stale", {"src/f.txt": "x\n"}, base=self.up1)
        self.move_upstream()
        self.assertEqual(self.branches(), 0)
        self.assertEqual(self.tip(self.origin, "feat/stale"), sha)
        self.assertEqual(json.loads(self.outputs()["conflicts"]), [5])

    def test_pr_with_merge_commit_keeps_it_in_the_test(self) -> None:
        self.checkout(self.old_dev, new_branch="side")
        side = self.commit({"src/side.txt": "s\n"}, "side")
        self.checkout(self.old_dev, new_branch="feat/merge")
        self.commit({"src/main.txt": "m\n"}, "main")
        self.run_git(["merge", "-q", "--no-ff", "-m", "merge side", side], cwd=self.work)
        head = self.run_git(["rev-parse", "HEAD"], cwd=self.work)
        self.push(self.origin, head, "feat/merge")
        self.pulls.append(PullRequest(6, "u6", "feat/merge", head, REPO))
        dev = self.move_upstream()
        self.assertEqual(self.branches(), 0, self.stdout)
        self.assertEqual(self.tip(self.origin, "feat/merge"), head)
        self.assertEqual(json.loads(self.outputs()["clean"]), [6])
        self.assertEqual(len(self.scratch_git("rev-list", "--merges", f"{dev}..{self.local(6)}").split()), 1)

    def test_dry_run_comments_nothing(self) -> None:
        self.pr(7, "feat/clean", {"src/f.txt": "x\n"})
        self.pr(8, "feat/bad", {"src/a.txt": "mine\n"})
        dev = self.move_upstream({"src/a.txt": "theirs\n"})
        self.pr(9, "feat/fresh", {"src/g.txt": "g\n"}, base=dev)
        self.assertEqual(self.branches("--dry-run"), 0)
        self.assertIn("already on DEV", self.summary())
        self.assertEqual(json.loads(self.outputs()["clean"]), [7])
        self.assertEqual(json.loads(self.outputs()["conflicts"]), [8])
        self.fake.upsert_marked_comment.assert_not_called()

    def test_comment_flag_is_gone(self) -> None:
        self.assertEqual(self.branches("--comment"), 2)

    def test_without_previous_nothing_happens(self) -> None:
        sha = self.pr(12, "feat/x", {"src/f.txt": "x\n"})
        self.assertEqual(self.branches(), 0)
        self.assertEqual(self.tip(self.origin, "feat/x"), sha)
        self.assertIn("Skipped: DEV-previous does not exist", self.summary())

    def test_base_ref_tests_against_a_computed_tip_not_pushed(self) -> None:
        # The Cosmyx DEV dry run tests the pull requests against the DEV it computed and kept locally.
        cwd = os.getcwd()
        os.chdir(self.work)
        self.addCleanup(os.chdir, cwd)
        self.pr(8, "feat/bad", {"src/a.txt": "mine\n"})
        self.upstream_commit({"src/a.txt": "theirs\n"})
        self.regenerate("--dry-run", "--keep-local", "refs/cosmyx/dev/built")
        self.assertEqual(self.tip(self.origin, "DEV"), self.old_dev)
        self.assertEqual(self.branches("--dry-run", "--base-ref", "refs/cosmyx/dev/built"), 0, self.stdout)
        self.assertEqual(json.loads(self.outputs()["conflicts"]), [8])
        # Without it the fork's DEV is the base: no DEV-previous yet, nothing to test.
        self.assertEqual(self.branches("--dry-run"), 0)
        self.assertIn("Skipped: DEV-previous does not exist", self.summary())

    def test_missing_repo_is_usage_error(self) -> None:
        with redirect_stdout(io.StringIO()):
            self.assertEqual(sync.main(["branches", "--origin", str(self.origin), "--config",
                                        str(self.config_file()), "--target", "DEV"]), 2)

    def test_unknown_target_is_usage_error(self) -> None:
        with redirect_stdout(io.StringIO()):
            self.assertEqual(sync.main(["branches", "--origin", str(self.origin), "--repo", REPO, "--config",
                                        str(self.config_file()), "--target", "Nope"]), 2)

    def test_branch_with_slashes_and_unicode(self) -> None:
        self.pr(14, "feat/caf\u00e9/deep/name", {"src/u.txt": "u\n"})
        self.move_upstream()
        self.assertEqual(self.branches(), 0, self.stdout)
        self.assertEqual(json.loads(self.outputs()["clean"]), [14])


class BranchesBaseTest(BranchesCase):
    """Old base read from each branch, stacks and manual rebases (decisions 0246, 0254)."""

    def comment_for(self, number: int) -> str:
        for call in self.fake.upsert_marked_comment.call_args_list:
            if call[0][0] == number:
                return call[0][2]
        self.fail(f"no comment for #{number}")

    def command_of(self, number: int) -> str:
        items = {int(i["id"]): i for i in json.loads(self.outputs()["notify_items"])}
        return items[number]["details"]["rebase_command"]

    def test_branch_on_an_older_target_is_tested_from_its_own_base(self) -> None:
        """The PR is on DEV 1, DEV-previous is DEV 2: its own history gives its old base."""
        self.pr(20, "feat/late", {"src/late.txt": "l\n"})
        self.move_upstream({"src/c.txt": "c\n"})
        dev3 = self.move_upstream({"src/d.txt": "d\n"})
        self.assertNotEqual(self.tip(self.origin, "DEV-previous"), self.old_dev)
        self.assertEqual(self.branches(), 0, self.stdout)
        self.assertEqual(self.scratch_git("rev-parse", f"{self.local(20)}^"), dev3)
        self.assertEqual(json.loads(self.outputs()["clean"]), [20])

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
        command = f"git rebase --rebase-merges --onto origin/DEV {self.old_dev} feat/updated"
        self.assertEqual(self.command_of(21), command)
        comment = self.comment_for(21)
        self.assertIn(command, comment)
        self.assertIn("Update branch", comment)
        self.assertIn("manual rebase", self.summary())

    def test_stack_by_base_branch_tests_the_child_on_its_parents_new_tip(self) -> None:
        parent = self.pr(23, "feat/p", {"src/p.txt": "p\n"})
        child = self.pr(22, "feat/c", {"src/c2.txt": "c\n"}, base=parent, target="feat/p")
        self.move_upstream()
        self.assertEqual(self.branches(), 0, self.stdout)
        self.assertEqual((self.tip(self.origin, "feat/p"), self.tip(self.origin, "feat/c")), (parent, child))
        self.assertEqual(self.scratch_git("rev-parse", f"{self.local(22)}^"), self.local(23))
        self.assertEqual(json.loads(self.outputs()["clean"]), [22, 23])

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

    def test_stacked_conflict_command_names_the_parent_branch(self) -> None:
        parent = self.pr(28, "feat/base", {"src/b.txt": "b\n"})
        self.checkout(parent, new_branch="feat/top")
        top = self.commit({"src/a.txt": "mine\n"}, "feat: pull request 29")
        self.push(self.origin, top, "feat/top")
        self.pulls.append(PullRequest(29, "u29", "feat/top", top, REPO, "feat/base"))
        self.move_upstream({"src/a.txt": "theirs\n"})
        self.assertEqual(self.branches(), 0, self.stdout)
        self.assertEqual(json.loads(self.outputs()["conflicts"]), [29])
        command = f"git rebase --rebase-merges --onto origin/feat/base {parent} feat/top"
        self.assertEqual(self.command_of(29), command)
        self.assertIn("parent pull request must be rebased and pushed first", self.comment_for(29))


class DeterministicRebaseTest(BranchesCase):
    """The local test rebase stamps the bot and the author date, so its shas depend on the inputs only."""

    def test_rebase_stamps_the_bot_and_the_author_date(self) -> None:
        self.pr(50, "feat/stamp", {"src/s.txt": "s\n"})
        self.move_upstream()
        with mock.patch.dict("os.environ", {"GIT_COMMITTER_NAME": "Someone", "GIT_COMMITTER_EMAIL": "s@x.invalid"}):
            self.assertEqual(self.branches(), 0, self.stdout)
        fields = self.scratch_git("log", "-1", "--format=%cn|%ce|%ad|%cd", "--date=raw", self.local(50)).split("|")
        self.assertEqual(fields[:2], [BOT_NAME, BOT_EMAIL])
        self.assertEqual(fields[2], fields[3])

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
        self.assertEqual(self.scratch_git("rev-parse", f"{self.local(54)}^"),
                         self.scratch_git("rev-parse", f"{self.local(53)}^"))

    def test_parent_emptied_by_upstream_sends_the_grandchild_through(self) -> None:
        """grandparent (upstreamed) <- parent <- child: the parent goes onto DEV, the child onto the parent."""
        grand = self.pr(55, "feat/g", {"src/g.txt": "g\n"})
        parent = self.pr(56, "feat/gp", {"src/gp.txt": "p\n"}, base=grand, target="feat/g")
        self.pr(57, "feat/gc", {"src/gc.txt": "c\n"}, base=parent, target="feat/gp")
        dev = self.move_upstream({"src/g.txt": "g\n"})
        self.assertEqual(self.branches(), 0, self.stdout)
        self.assertEqual(self.tip(self.origin, "feat/g"), grand)
        self.assertEqual(self.scratch_git("rev-parse", f"{self.local(56)}^"), dev)
        self.assertEqual(self.scratch_git("rev-parse", f"{self.local(57)}^"), self.local(56))
        self.assertEqual(json.loads(self.outputs()["clean"]), [56, 57])


if __name__ == "__main__":
    unittest.main()
