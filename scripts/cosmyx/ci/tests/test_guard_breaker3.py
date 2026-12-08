"""Third breaker round for scripts/cosmyx/ci/guard.py.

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

from test_guard import COPIED, OUTSIDE, GuardRepo  # noqa: E402
from test_guard_breaker import BreakerTestCase  # noqa: E402

NEW = ".github/workflows/build_everything.yml"
BODY = "".join(f"step {i}: run the build\n" for i in range(40))


class RenamedDiffBreaker3Test(BreakerTestCase):
    def test_renamed_and_edited_file_shows_the_upstream_edits(self) -> None:
        # T2 / plan "Acknowledging" step 1: the report gives, per file, "the upstream diff since the recorded
        # blob", and ack then records the new blob. For a file upstream renamed and edited, the diff must be
        # recorded blob -> blob at the new path, so the edit to port is visible. Diffing against the empty
        # blob shows every line removed and hides the one real change, which ack then records unseen.
        self.repo.upstream_commit("grow", lambda r: r.write(COPIED, BODY))
        main = self.repo.upstream_commit("noop", lambda r: None)
        state = self.repo.initial_state()
        state["reviewed_commit"] = main
        state["files"][COPIED]["blob"] = self.repo.blob(main, COPIED)
        self.repo.write_state(state)
        self.repo.commit("ci: ack grow")

        def edit(r: GuardRepo) -> None:
            (r.path / COPIED).unlink()
            r.write(NEW, BODY.replace("step 7: run the build", "step 7: run the build with --secure"))
        head = self.repo.upstream_commit("rename and edit", edit)
        report = self.tmp / "report.md"
        self.assertEqual(self.run_guarded("check", "--upstream-ref", head, "--report", str(report))[0], 1)
        text = report.read_text(encoding="utf-8")
        self.assertIn(f"`{COPIED}`: renamed to `{NEW}`", text)
        self.assertIn("+step 7: run the build with --secure", text, "the upstream edit must be in the report")
        self.assertNotIn("-step 0: run the build", text,
                         "unchanged lines must not show as removed: the diff is against the renamed file")


class SplitRenamePartialAckBreaker3Test(BreakerTestCase):
    def test_split_rename_then_partial_ack_keeps_tracking_the_file(self) -> None:
        # guard.md: "A file upstream renamed moves to its new path, even when the rename spans several commits
        # (copy, then delete) or another file was acked after the rename". Both together: upstream copies then
        # deletes the copied file, another tracked file is acked alone, then the guard must still report a
        # rename and ack must move the entry, not drop it as deleted (the guard would stop watching our copy).
        self.repo.upstream_commit("copy", lambda r: r.write(NEW, (r.path / COPIED).read_text(encoding="utf-8")))

        def delete(r: GuardRepo) -> None:
            (r.path / COPIED).unlink()
            r.write(OUTSIDE, "new sign\n")
        head = self.repo.upstream_commit("delete old, edit sign", delete)
        self.assertEqual(self.run_guarded("ack", OUTSIDE, "--upstream-ref", head)[0], 0)
        report = self.tmp / "report.md"
        self.assertEqual(self.run_guarded("check", "--upstream-ref", head, "--report", str(report))[0], 1)
        self.assertIn(f"`{COPIED}`: renamed to `{NEW}`", report.read_text(encoding="utf-8"))
        self.assertEqual(self.run_guarded("ack", "--upstream-ref", head)[0], 0)
        self.assertIn(NEW, self.repo.state()["files"], "the renamed file must stay tracked under its new path")


if __name__ == "__main__":
    unittest.main()
