"""Breaker tests for the guard on a twin CI branch (ci/cosmyx-<tag>).

A twin CI branch pins its state file to an upstream tag and holds its own
copies (wiki/cosmyx-ci/upstream-sync.md, "Twin CI branches"). The guard docs
say `ack` is run on the CI branch the report names: `ci/cosmyx`, or
`ci/cosmyx-2.5.3` for DEV (wiki/cosmyx-ci/guard.md, "Acknowledging a
change"). What `ack` then prints must send the state commit to that branch,
not to `ci/cosmyx`, whose state is pinned to upstream `main`.
"""

from __future__ import annotations

import unittest

from test_guard import COPIED, OTHER, OUTSIDE, STATE, GuardRepo, GuardTestCase, run_git

import guard


class TwinAckTest(GuardTestCase):
    def test_ack_on_a_twin_names_the_twin_branch_to_commit_on(self) -> None:
        # The CI branch of a state pinned to v9.9.9, as the twin naming rule spells it.
        run_git(self.repo.path, "branch", "-m", "cosmyx", "ci/cosmyx-9.9.9")

        def edit(r: GuardRepo) -> None:
            r.write(COPIED, "new build\n")
            r.write(OUTSIDE, "new sign\n")
            r.write(OTHER, "new stale\n")

        run_git(self.repo.path, "checkout", "-q", "main")
        edit(self.repo)
        head = self.repo.commit("release")
        run_git(self.repo.path, "checkout", "-q", "ci/cosmyx-9.9.9")
        state = self.repo.state()
        state["upstream"]["branch"] = "v9.9.9"
        (self.repo.path / STATE).write_text(guard.dump_state(state), encoding="utf-8", newline="\n")
        run_git(self.repo.path, "remote", "add", "orca", "https://github.com/OrcaSlicer/OrcaSlicer.git")
        run_git(self.repo.path, "tag", "-a", "-m", "release", "v9.9.9", head)

        code, stdout = self.run_cli("ack")

        self.assertEqual(code, 0, stdout)
        self.assertEqual(self.repo.state()["reviewed_commit"], head)
        # Expected: the closing instruction names the twin branch holding this state.
        self.assertIn("ci/cosmyx-9.9.9", stdout,
                      "ack on a twin CI branch tells the user to commit the state on ci/cosmyx, "
                      "whose state is pinned to upstream main, instead of on ci/cosmyx-9.9.9")


if __name__ == "__main__":
    unittest.main()
