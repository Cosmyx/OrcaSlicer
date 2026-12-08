"""Fourth breaker round for scripts/cosmyx/ci/guard.py.

Each test states the behaviour the contract (task T2), the plan's
"Acknowledging" section or wiki/cosmyx-ci/guard.md asks for, and fails on the
code it was written against. They run on throwaway local git repositories
only: no remote is contacted.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from test_guard import COPIED, GuardRepo, run_git  # noqa: E402
from test_guard_breaker import BreakerTestCase  # noqa: E402

NEW = ".github/workflows/build_everything.yml"
BODY = "".join(f"step {i}: run the build\n" for i in range(40))
# Past git's default diff.renameLimit (1000): sources x destinations > 1000 x 1000.
BULK = 1001


class RenameLimitBreaker4Test(BreakerTestCase):
    def test_rename_is_found_when_the_rest_of_the_repository_churns(self) -> None:
        # guard.md: "A file upstream renamed moves to its new path"; the report names the new path and ack
        # moves the entry. find_rename diffs the whole upstream tree over the reviewed range, so git gives up
        # inexact rename detection once more than 1000 files are deleted and 1000 added anywhere (warning
        # "exhaustive rename detection was skipped"). OrcaSlicer holds thousands of profile files and a review
        # can lag weeks: a profile reorganisation in that window turns a renamed-and-edited workflow into
        # "deleted", and ack drops the entry, so the guard stops watching a file we copy. Unrelated changes
        # outside .github must not decide whether a rename of a tracked file is seen.
        def seed(r: GuardRepo) -> None:
            r.write(COPIED, BODY)
            for i in range(BULK):
                r.write(f"resources/profiles/Old/p{i}.json", f'{{"old": {i}, "seed": "{i * 7919}"}}\n')
        main = self.repo.upstream_commit("seed", seed)
        state = self.repo.initial_state()
        state["reviewed_commit"] = main
        state["files"][COPIED]["blob"] = self.repo.blob(main, COPIED)
        self.repo.write_state(state)
        self.repo.commit("ci: ack seed")

        def churn(r: GuardRepo) -> None:
            run_git(r.path, "rm", "-r", "-q", "resources/profiles/Old")
            for i in range(BULK):
                r.write(f"resources/profiles/New/q{i}.json", f'{{"new": {i}, "other": "{i * 104729}"}}\n')
            (r.path / COPIED).unlink()
            r.write(NEW, BODY.replace("step 7: run the build", "step 7: run the build with --secure"))
        head = self.repo.upstream_commit("reorganise profiles, rename build_all", churn)
        report = self.tmp / "report.md"
        self.assertEqual(self.run_guarded("check", "--upstream-ref", head, "--report", str(report))[0], 1)
        self.assertIn(f"`{COPIED}`: renamed to `{NEW}`", report.read_text(encoding="utf-8"))
        self.assertEqual(self.run_guarded("ack", "--upstream-ref", head)[0], 0)
        self.assertIn(NEW, self.repo.state()["files"], "the renamed file must stay tracked under its new path")


if __name__ == "__main__":
    unittest.main()
