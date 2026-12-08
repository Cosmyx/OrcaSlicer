"""Second breaker round for scripts/cosmyx/ci/guard.py.

Each test states the behaviour the contract (.coordination plan, contract 1.7
and task T2), the plan's "Acknowledging" section or wiki/cosmyx-ci/guard.md
asks for, and fails on the code it was written against. They run on throwaway
local git repositories only: no remote is contacted.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from test_guard import COPIED, STATE, GuardRepo, run_git  # noqa: E402
from test_guard_breaker import BreakerTestCase  # noqa: E402


class StateValidationBreaker2Test(BreakerTestCase):
    def test_sha_with_a_trailing_newline_is_refused(self) -> None:
        # T2 breakers: "sha of wrong length"; guard.md and load_state: a sha is exactly 40 lowercase
        # hex characters. `^...$` with re.match also accepts a trailing "\n" (41 characters), so the
        # malformed state is taken as valid and the check runs on it.
        for field in ("reviewed_commit", "blob"):
            with self.subTest(field=field):
                state = self.repo.initial_state()
                if field == "blob":
                    state["files"][COPIED]["blob"] += "\n"
                else:
                    state[field] += "\n"
                self.repo.write_state(state)
                code, stdout = self.run_guarded("check", "--upstream-ref", self.repo.base)
                self.assertEqual(code, 1, f"a 41-character {field} must be refused")
                self.assertIn("malformed", stdout, f"a 41-character {field} must be refused as malformed")

    def test_upstream_repository_must_be_owner_slash_name(self) -> None:
        # Contract 1.7: "upstream": {"repository": "OrcaSlicer/OrcaSlicer"}; guard.md: the default ref is
        # the remote whose URL ends with the whole owner/name. A repository without an owner matches
        # any remote named .../OrcaSlicer, here the Cosmyx fork, whose main is then acked as upstream.
        head = self.repo.upstream_commit("edit", lambda r: r.write(COPIED, "upstream build\n"))
        state = self.repo.initial_state()
        state["upstream"]["repository"] = "OrcaSlicer"
        self.repo.write_state(state)
        self.repo.commit("ci: state without owner")
        run_git(self.repo.path, "remote", "add", "origin", "git@github.com:Cosmyx/OrcaSlicer.git")
        run_git(self.repo.path, "update-ref", "refs/remotes/origin/main", head)
        before = self.state_bytes()
        code, _ = self.run_guarded("ack")
        self.assertNotEqual(code, 0, "the Cosmyx fork must not be taken for the upstream repository")
        self.assertEqual(self.state_bytes(), before)


class DefaultRefBreaker2Test(BreakerTestCase):
    def test_default_ref_is_the_remote_tracking_branch(self) -> None:
        # guard.md / plan "Acknowledging": ack records "the current upstream sha", by default from
        # `<remote>/main` of the upstream remote. A local branch named `upstream/main` (a stale copy)
        # shadows refs/remotes/upstream/main in rev-parse, so the stale commit is acked instead.
        head = self.repo.upstream_commit("edit", lambda r: r.write(COPIED, "current build\n"))
        run_git(self.repo.path, "remote", "add", "upstream", "https://github.com/OrcaSlicer/OrcaSlicer.git")
        run_git(self.repo.path, "update-ref", "refs/remotes/upstream/main", head)
        run_git(self.repo.path, "branch", "upstream/main", self.repo.base)
        code, _ = self.run_guarded("ack")
        self.assertEqual(code, 0)
        state = self.repo.state()
        self.assertEqual(state["reviewed_commit"], head, "the remote-tracking ref is upstream, not the local branch")
        self.assertEqual(state["files"][COPIED]["blob"], self.repo.blob(head, COPIED))


class RenameBreaker2Test(BreakerTestCase):
    def test_rename_split_over_two_upstream_commits_is_a_rename(self) -> None:
        # T2 breakers: "upstream renames a copied file"; guard.md: "A file upstream renamed moves to its
        # new path". Copy in one commit, delete in the next (a PR merged with its commits): across the
        # reviewed range git sees a rename, and the new file did not exist when it was reviewed. Taking
        # the commit before the deletion as the base makes the new file a "twin" and reports a deletion,
        # so ack drops the entry and the guard stops watching a file we copy.
        new = ".github/workflows/build_everything.yml"

        def copy(r: GuardRepo) -> None:
            r.write(new, (r.path / COPIED).read_text(encoding="utf-8"))

        self.repo.upstream_commit("copy", copy)
        head = self.repo.upstream_commit("delete old", lambda r: (r.path / COPIED).unlink())
        diff = run_git(self.repo.path, "diff-tree", "-r", "-M", "--name-status", self.repo.base, head)
        self.assertIn(new, diff, "precondition: git pairs the two paths as a rename over the range")
        report = self.tmp / "report.md"
        self.assertEqual(self.run_guarded("check", "--upstream-ref", head, "--report", str(report))[0], 1)
        self.assertIn(f"`{COPIED}`: renamed to `{new}`", report.read_text(encoding="utf-8"))
        self.assertEqual(self.run_guarded("ack", "--upstream-ref", head)[0], 0)
        self.assertIn(new, self.repo.state()["files"], "the renamed file must stay tracked under its new path")


if __name__ == "__main__":
    unittest.main()
