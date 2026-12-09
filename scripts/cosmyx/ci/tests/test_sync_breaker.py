"""Breaker tests for the upstream sync (T1): each test describes a hole in sync.py.

Every test runs on throwaway local repositories (see test_sync_support) and
states, in its docstring, the behaviour the contract (or the T1 brief) expects.
"""

from __future__ import annotations

import io
import subprocess
import sys
import time
import unittest
from contextlib import redirect_stdout
from typing import List
from unittest import mock

from test_sync_support import CI_DIR, SyncCase

sys.path.insert(0, str(CI_DIR))

import sync  # noqa: E402
from sync_lib import branches as branches_lib  # noqa: E402
from sync_lib.github import PullRequest  # noqa: E402

REPO = "Owner/Repo"


class BreakerCase(SyncCase):
    def setUp(self) -> None:
        super().setUp()
        self.up1 = self.make_upstream()

    def sync(self, *args: str) -> int:
        common_args = ["--origin", str(self.origin), "--upstream", str(self.upstream)]
        if args[0] in ("detect", "regenerate", "branches"):
            common_args += ["--config", str(self.config_file()), "--target", "DEV"]
        with redirect_stdout(io.StringIO()) as out:
            code = sync.main([args[0], *common_args, *args[1:]])
        self.stdout = out.getvalue()
        return code

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        return subprocess.run(["git", "merge-base", "--is-ancestor", ancestor, descendant],
                              cwd=str(self.origin), capture_output=True).returncode == 0


class ReplayRangeBreakerTest(BreakerCase):
    def test_forged_rename_trailer_skips_only_that_commit(self) -> None:
        """Contract 1.5: the replay range skips the commits carrying `Cosmyx-Generated: rename`.

        A feature commit of ci/cosmyx whose message ends with that trailer must
        not shift the range: the commits before it (here the one adding
        upstream-sync.yml and `a.py`) are still replayed. Today everything up
        to the newest such commit is dropped, so DEV loses them (here the
        safety check then refuses the whole regeneration).
        """
        self.make_ci(self.up1)
        self.ci_commit({"scripts/cosmyx/ci/a.py": "a\n"}, "ci: add a")
        self.ci_commit({"scripts/cosmyx/ci/b.py": "b\n"},
                       "ci: document the rename trailer\n\nCosmyx-Generated: rename")
        self.ci_commit({"scripts/cosmyx/ci/c.py": "c\n"}, "ci: add c")
        self.assertEqual(self.sync("regenerate"), 0, self.stdout)
        dev = self.tip(self.origin, "DEV")
        self.assertTrue(self.exists(self.origin, dev, "scripts/cosmyx/ci/a.py"))
        self.assertTrue(self.exists(self.origin, dev, "scripts/cosmyx/ci/c.py"))

    def test_upstream_force_push_over_merge_history_still_regenerates(self) -> None:
        """Brief angle "upstream force-push": only commits after the rename commit are replayed.

        When upstream rewrites history, the merge base of ci/cosmyx drops below
        its rename commit and the abandoned upstream commits enter the range;
        regenerate.replay_range slices them off, but its merge-commit refusal
        runs first, over the whole range. An upstream merge commit in the
        abandoned history (upstream main has merges) must not refuse the replay.
        """
        self.checkout(self.up1, new_branch="topic")
        topic = self.commit({"src/t.txt": "t\n"}, "topic")
        self.checkout(self.up1, new_branch="main")
        self.commit({"src/m.txt": "m\n"}, "m")
        self.run_git(["merge", "-q", "--no-ff", "-m", "Merge topic", topic], cwd=self.work)
        up2 = self.run_git(["rev-parse", "HEAD"], cwd=self.work)
        self.push(self.upstream, up2, "main")
        self.make_ci(up2)
        self.assertEqual(self.sync("regenerate"), 0, self.stdout)
        # Upstream force-pushes main back below the merge.
        self.checkout(self.up1, new_branch="main")
        rewritten = self.commit({"src/r.txt": "r\n"}, "rewritten")
        self.push(self.upstream, rewritten, "main")
        self.assertEqual(self.sync("regenerate"), 0, self.stdout)
        dev = self.tip(self.origin, "DEV")
        self.assertTrue(self.exists(self.origin, dev, "src/r.txt"))
        self.assertFalse(self.exists(self.origin, dev, "src/m.txt"))


class BranchesBreakerTest(BreakerCase):
    def setUp(self) -> None:
        super().setUp()
        self.make_ci(self.up1)
        self.assertEqual(self.sync("regenerate"), 0)
        self.old_dev = self.tip(self.origin, "DEV")
        self.pulls: List[PullRequest] = []
        self.fake = mock.Mock()
        self.fake.open_pulls.side_effect = lambda base: list(self.pulls)
        self.scratch = self.tmp / "scratch"

    def branches(self) -> int:
        real = branches_lib.test_pulls

        def keep(*args, **kwargs):
            self.outcome = real(*args, **kwargs)
            return self.outcome

        with mock.patch.object(sync, "make_github", return_value=self.fake), \
                mock.patch.object(branches_lib, "test_pulls", keep), redirect_stdout(io.StringIO()) as out:
            code = sync.main(["branches", "--origin", str(self.origin), "--repo", REPO, "--config",
                              str(self.config_file()), "--target", "DEV", "--work-dir", str(self.scratch)])
        self.stdout = out.getvalue()
        return code

    def test_stacked_pull_request_is_tested_on_its_parents_new_tip(self) -> None:
        """Brief angle "PR based on another PR": the child is tested after its parent, onto its new tip.

        Both PRs target DEV and the child carries the parent's commit. Today
        each PR is rebased on its own onto DEV (in PR-number order), so the
        child gets its own copy of the parent's commit and is no longer stacked
        on the parent's rebased branch. Real runs rebase ~48 PRs, so the two
        rebases never share a second; the sleep reproduces that.
        """
        self.checkout(self.old_dev, new_branch="feat/parent")
        parent = self.commit({"src/parent.txt": "p\n"}, "feat: parent")
        self.push(self.origin, parent, "feat/parent")
        child = self.commit({"src/child.txt": "c\n"}, "feat: child")
        self.push(self.origin, child, "feat/child")
        self.pulls += [PullRequest(30, "u30", "feat/child", child, REPO),
                       PullRequest(31, "u31", "feat/parent", parent, REPO)]
        self.upstream_commit({"src/z.txt": "z\n"})
        self.assertEqual(self.sync("regenerate"), 0, self.stdout)
        real_rebase = branches_lib._rebase

        def later_rebase(*args, **kwargs):
            time.sleep(1.1)
            return real_rebase(*args, **kwargs)

        with mock.patch.object(branches_lib, "_rebase", later_rebase):
            self.assertEqual(self.branches(), 0, self.stdout)
        new_parent, new_child = self.outcome.new_tips[31], self.outcome.new_tips[30]
        self.assertNotEqual(new_parent, parent)
        self.assertEqual(subprocess.run(["git", "merge-base", "--is-ancestor", new_parent, new_child],
                                        cwd=str(self.scratch), capture_output=True).returncode, 0,
                         "the rebased child no longer contains the rebased parent")


if __name__ == "__main__":
    unittest.main()
