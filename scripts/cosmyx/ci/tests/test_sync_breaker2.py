"""Breaker tests, round 2, for `sync.py branches` (T1): each test describes a hole.

Every test runs on throwaway local repositories (see test_sync_support) and
states, in its docstring, the behaviour the contract, the wiki page
(wiki/cosmyx-ci/upstream-sync.md, "How the pull requests are rebased") or the
T1 brief expects.

`git rebase` stamps the current time as committer date, so two rebases of the
same commits made in different seconds give different shas. Real runs rebase
~48 branches over minutes; the tests sleep past a second boundary where that
matters, so a duplicated commit cannot hide behind an identical sha.
"""

from __future__ import annotations

import json
import sys
import time
import unittest
from typing import List
from unittest import mock

from test_sync_branches import BranchesCase
from test_sync_support import CI_DIR

sys.path.insert(0, str(CI_DIR))

from sync_lib import branches as branches_lib  # noqa: E402
from sync_lib.gitops import WorkRepo  # noqa: E402


class StackBreakerTest(BranchesCase):
    def subjects(self, revs: str) -> List[str]:
        out = self.run_git(["log", "--format=%s", revs], cwd=self.origin)
        return out.splitlines() if out else []

    def test_rerun_after_an_interrupted_run_keeps_the_child_on_its_rebased_parent(self) -> None:
        """Brief angle: a run interrupted midway, then rerun, stays recoverable with no duplicated commit.

        The run pushes the parent of a stack, then stops before the child (job
        cancelled, timeout, runner lost: pushes are per branch, not atomic).
        The rerun finds the parent already on DEV, so it is no longer a
        candidate, and the child (still on the parent's old tip) is rebased as
        a stack root onto DEV with its own copy of the parent's commit. The
        child must instead end on the parent's rebased tip, carrying only its
        own commit, or be reported for a manual rebase; it must never get a
        second copy of the parent's commit.
        """
        parent = self.pr(40, "feat/foundation", {"src/foundation.txt": "f\n"})
        self.pr(41, "feat/on-foundation", {"src/feature.txt": "x\n"}, base=parent, target="feat/foundation")
        self.move_upstream()
        real_push = WorkRepo.push

        def push_then_stop(repo, remote, refspecs, leases=()):
            if any("feat/on-foundation" in spec for spec in refspecs):
                raise KeyboardInterrupt("runner lost")
            return real_push(repo, remote, refspecs, leases)

        with mock.patch.object(WorkRepo, "push", push_then_stop):
            with self.assertRaises(KeyboardInterrupt):
                self.branches()
        new_parent = self.tip(self.origin, "feat/foundation")
        self.assertNotEqual(new_parent, parent)
        time.sleep(1.1)
        self.assertEqual(self.branches(), 0, self.stdout)
        new_child = self.tip(self.origin, "feat/on-foundation")
        conflicts = json.loads(self.outputs()["conflicts"])
        if 41 in conflicts:
            return
        self.assertEqual(self.subjects(f"{new_parent}..{new_child}"), ["feat: pull request 41"],
                         "the rerun gave the child its own copy of the parent's commit instead of stacking it "
                         "on the parent's rebased tip")

    def test_child_branched_before_the_parents_last_commit_is_not_mangled(self) -> None:
        """Brief angle: realistic stacks. A child branched from an older commit of its parent.

        The child PR (GitHub base: the parent's branch) was branched, then the
        parent got a review fix. The parent's head is no longer in the child,
        so the sync takes the child for a stack root and rebases it onto DEV
        with a private copy of the parent's first commit: the child no longer
        shares that commit with its base branch, and its pull request now
        shows the parent's work as its own. Expected: the child keeps sharing
        the parent's rebased commits (only its own commit is new compared with
        the rebased parent's history), or it is reported for a manual rebase;
        never silently rewritten into a divergent copy.
        """
        first = self.pr(42, "feat/parent", {"src/parent.txt": "p1\n"})
        self.pr(43, "feat/child", {"src/child.txt": "c\n"}, base=first, target="feat/parent")
        self.checkout(first, new_branch="feat/parent")
        fix = self.commit({"src/parent.txt": "p2\n"}, "fix: review of the parent")
        self.push(self.origin, fix, "feat/parent")
        self.move_upstream()
        real_rebase = branches_lib._rebase

        def later_rebase(*args, **kwargs):
            time.sleep(1.1)
            return real_rebase(*args, **kwargs)

        with mock.patch.object(branches_lib, "_rebase", later_rebase):
            self.assertEqual(self.branches(), 0, self.stdout)
        conflicts = json.loads(self.outputs()["conflicts"])
        if 43 in conflicts:
            return
        new_parent, new_child = self.tip(self.origin, "feat/parent"), self.tip(self.origin, "feat/child")
        base = self.run_git(["merge-base", new_parent, new_child], cwd=self.origin)
        self.assertEqual(self.subjects(f"{base}..{new_child}"), ["feat: pull request 43"],
                         "the child got its own copy of the parent's first commit")

    def test_child_of_a_parent_emptied_by_upstream_is_rebased_not_left_forever(self) -> None:
        """Brief angle: a parent with nothing of its own left; the child must go onto DEV directly.

        Upstream lands the very change of the foundation PR, so its rebase onto
        the new DEV is empty: the parent is left alone ("no commit of its own"),
        which is fine. Its child is then left too ("blocked by #44, which was
        not rebased in this run"): not a conflict, so no comment, no issue, no
        notification, and the same happens on every later run, so the child
        stays on the old DEV for good. Expected: the parent's new tip is DEV,
        so the child is rebased onto DEV (or at least reported as a conflict).
        """
        parent = self.pr(44, "feat/upstreamed", {"src/fix.txt": "fix\n"})
        child = self.pr(45, "feat/on-upstreamed", {"src/more.txt": "more\n"}, base=parent,
                        target="feat/upstreamed")
        dev = self.move_upstream({"src/fix.txt": "fix\n"})
        self.assertEqual(self.branches(), 0, self.stdout)
        conflicts = json.loads(self.outputs()["conflicts"])
        if 45 in conflicts:
            return
        new_child = self.tip(self.origin, "feat/on-upstreamed")
        self.assertNotEqual(new_child, child, "the child was left on the old DEV without being reported")
        self.assertEqual(self.subjects(f"{dev}..{new_child}"), ["feat: pull request 45"])
        self.assertEqual(self.subjects(f"{new_child}..{dev}"), [], "the child is not on the new DEV")


if __name__ == "__main__":
    unittest.main()
