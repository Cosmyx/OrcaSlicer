"""Breaker tests for scripts/cosmyx/ci/guard.py.

Each test states the behaviour the contract (.coordination plan, contract 1.3,
1.7, 1.9 and task T2) or the guard's own documentation asks for. They run on
throwaway local git repositories only: no remote is contacted, gh is faked.
"""

from __future__ import annotations

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Sequence
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import common  # noqa: E402
import guard  # noqa: E402
from test_guard import COPIED, OUTSIDE, STATE, FakeGh, GuardRepo, GuardTestCase, run_git  # noqa: E402


class BreakerTestCase(GuardTestCase):
    def run_guarded(self, *argv: str) -> tuple[int, str]:
        """Run the CLI; an exception escaping main() is a traceback for the user."""
        try:
            return self.run_cli(*argv)
        except Exception as error:  # noqa: BLE001
            self.fail(f"guard.py {' '.join(argv[:1])} raised {type(error).__name__} instead of a clean exit: {error}")

    def state_bytes(self) -> bytes:
        return (self.repo.path / STATE).read_bytes()


class StateValidationBreakerTest(BreakerTestCase):
    def test_duplicate_file_key_is_refused(self) -> None:
        # Contract 1.7: one entry per upstream path; T2 breakers: malformed JSON state.
        # json.loads keeps the last duplicate silently, so one entry (and its blob) is lost.
        canonical = guard.dump_state(self.repo.initial_state())
        entry_start = canonical.index(f'    "{COPIED}"')
        entry_end = canonical.index("    },\n", entry_start) + len("    },\n")
        duplicated = canonical[:entry_end] + canonical[entry_start:entry_end] + canonical[entry_end:]
        self.repo.write(str(STATE), duplicated)
        code, stdout = self.run_guarded("check", "--upstream-ref", self.repo.base)
        self.assertEqual(code, 1, "a state file with a duplicate key must be refused as malformed")
        self.assertIn("upstream-github.json", stdout)

    def test_schema_must_be_the_integer_one(self) -> None:
        # Contract 1.7: "schema": 1. true and 1.0 compare equal to 1 in Python but are not schema 1.
        for value in (True, 1.0):
            with self.subTest(schema=value):
                state = self.repo.initial_state()
                state["schema"] = value
                self.repo.write_state(state)
                code, _ = self.run_guarded("check", "--upstream-ref", self.repo.base)
                self.assertEqual(code, 1, f"schema {value!r} must be refused as malformed")

    def test_non_normalised_file_key_is_refused(self) -> None:
        # Contract 1.7: keys are upstream paths as upstream has them. `./x` or `a/../x` is a second
        # spelling of a tracked file (file tracked twice) that git resolves relative to the cwd.
        for key in ("./" + COPIED, ".github/workflows/../workflows/build_all.yml", ".github//workflows/x.yml"):
            with self.subTest(key=key):
                state = self.repo.initial_state()
                state["files"][key] = dict(state["files"][COPIED])
                self.repo.write_state(state)
                code, stdout = self.run_guarded("check", "--upstream-ref", self.repo.base)
                self.assertEqual(code, 1, f"file key {key!r} must be refused as malformed")
                self.assertIn("malformed", stdout, f"file key {key!r} must be refused as malformed")


class AckBreakerTest(BreakerTestCase):
    def test_partial_ack_does_not_hide_another_files_rename(self) -> None:
        # T2 / plan "Acknowledging": acking one file records only that file. A tracked file upstream
        # renamed in the same range must still be reported as renamed, and a later `ack` must move it
        # to its new path, not drop it as deleted (the guard would stop watching a file we copy).
        new = ".github/workflows/build_everything.yml"

        def edit(r: GuardRepo) -> None:
            (r.path / COPIED).rename(r.path / new)
            r.write(OUTSIDE, "new sign\n")
        head = self.repo.upstream_commit("rename and edit", edit)
        self.assertEqual(self.run_guarded("ack", OUTSIDE, "--upstream-ref", head)[0], 0)
        report = self.tmp / "report.md"
        self.assertEqual(self.run_guarded("check", "--upstream-ref", head, "--report", str(report))[0], 1)
        self.assertIn(f"`{COPIED}`: renamed to `{new}`", report.read_text(encoding="utf-8"))
        self.assertEqual(self.run_guarded("ack", "--upstream-ref", head)[0], 0)
        files = self.repo.state()["files"]
        self.assertIn(new, files, "the renamed file must stay tracked under its new path")
        self.assertEqual(files[new]["copies"], [".github/workflows/build.yml"])

    def test_ack_refuses_an_upstream_ref_older_than_the_reviewed_commit(self) -> None:
        # Plan "Acknowledging": ack writes the *current* upstream blob. A stale upstream ref (an ancestor
        # of reviewed_commit, e.g. a remote not fetched lately) must be refused, not rewind the state and
        # record old blobs that turn the next sync red.
        newer = self.repo.upstream_commit("newer", lambda r: r.write(COPIED, "newer build\n"))
        self.assertEqual(self.run_guarded("ack", "--upstream-ref", newer)[0], 0)
        self.repo.commit("ci: ack newer")
        before = self.state_bytes()
        code, stdout = self.run_guarded("ack", "--upstream-ref", self.repo.base)
        self.assertNotEqual(code, 0, "an upstream ref behind the reviewed commit must be refused")
        self.assertEqual(self.state_bytes(), before, "a refused ack must leave the state file unchanged")
        self.assertNotIn("Traceback", stdout)

    def test_default_remote_must_match_the_whole_repository_name(self) -> None:
        # guard.md: the default ref is `<remote>/main` of the remote that points to OrcaSlicer/OrcaSlicer.
        # A fork whose owner merely ends with "OrcaSlicer" is not upstream: usage error (exit 2).
        head = self.repo.upstream_commit("edit", lambda r: r.write(COPIED, "fork build\n"))
        run_git(self.repo.path, "remote", "add", "fork", "https://github.com/MyOrcaSlicer/OrcaSlicer.git")
        run_git(self.repo.path, "update-ref", "refs/remotes/fork/main", head)
        before = self.state_bytes()
        code, _ = self.run_guarded("ack")
        self.assertEqual(code, 2, "a remote of MyOrcaSlicer/OrcaSlicer must not be taken for upstream")
        self.assertEqual(self.state_bytes(), before)

    def test_ack_accepts_os_spellings_of_a_tracked_path(self) -> None:
        # CLAUDE.local.md OS neutral rule + contract 1.3 (paths through pathlib): on Windows a shell
        # completes `.\.github\workflows\build_all.yml`; ack must take it as the tracked upstream path.
        head = self.repo.upstream_commit("edit", lambda r: r.write(COPIED, "win build\n"))
        for spelling in (COPIED.replace("/", "\\"), "./" + COPIED, ".\\" + COPIED.replace("/", "\\")):
            with self.subTest(spelling=spelling):
                self.repo.write_state(self.repo.initial_state())
                code, _ = self.run_guarded("ack", spelling, "--upstream-ref", head)
                self.assertEqual(code, 0, f"{spelling!r} names the tracked file {COPIED}")
                self.assertEqual(self.repo.state()["files"][COPIED]["blob"], self.repo.blob(head, COPIED))


class CliRobustnessBreakerTest(BreakerTestCase):
    def test_state_path_that_is_a_folder_exits_cleanly(self) -> None:
        # Contract 1.3: no traceback for expected failures; a wrong --state is refused (exit 1 or 2).
        folder = self.tmp / "state-folder"
        folder.mkdir()
        code, _ = self.run_guarded("check", "--upstream-ref", self.repo.base, "--state", str(folder))
        self.assertIn(code, (1, 2))

    def test_report_in_a_missing_folder_exits_cleanly(self) -> None:
        # Contract 1.3: no traceback for expected failures (a bad --report path is a usage error).
        report = self.tmp / "missing" / "report.md"
        code, _ = self.run_guarded("check", "--upstream-ref", self.repo.base, "--report", str(report))
        self.assertIn(code, (0, 1, 2))


class IssueBreakerTest(BreakerTestCase):
    def run_issue(self, ref: str, fake) -> int:
        args = guard.build_parser().parse_args(["check", "--upstream-ref", ref, "--issue"])
        with redirect_stdout(io.StringIO()):
            return common.run_main(lambda: guard.cmd_check(args, self.repo.path, fake))

    def test_gh_answer_that_is_not_json_exits_cleanly(self) -> None:
        # Contract 1.3: no traceback for expected failures. gh may print a warning or an HTML error page.
        def broken_gh(args: Sequence[str]) -> str:
            return "<html>rate limited</html>"
        try:
            code = self.run_issue(self.repo.base, broken_gh)
        except Exception as error:  # noqa: BLE001
            self.fail(f"a non-JSON gh answer raised {type(error).__name__}: {error}")
        self.assertEqual(code, 1)

    def test_shallow_clone_does_not_cite_a_wrong_ack_commit(self) -> None:
        # Contract 1.9: the guard issue is closed "with a link to the ci/cosmyx commit that changed
        # upstream-github.json". In a shallow clone (actions/checkout default) `git log -1 -- state`
        # returns the shallow root, which did not change the file: the link must not name it.
        self.repo.write("ci-note.txt", "later CI commit\n")
        later = self.repo.commit("ci: unrelated later commit")
        clone = self.tmp / "shallow"
        run_git(self.tmp, "clone", "-q", "--depth", "1", "--branch", "cosmyx",
                self.repo.path.resolve().as_uri(), str(clone))
        run_git(clone, "fetch", "-q", "--depth", "1", "origin", "main")
        fake = FakeGh(issues=[{"number": 7, "title": guard.ISSUE_TITLE}])
        args = guard.build_parser().parse_args(["check", "--upstream-ref", self.repo.base, "--issue"])
        with redirect_stdout(io.StringIO()):
            code = common.run_main(lambda: guard.cmd_check(args, clone, fake))
        self.assertEqual(code, 0)
        close = next(c for c in fake.calls if c[:2] == ["issue", "close"])
        text = close[close.index("--comment") + 1]
        self.assertNotIn(later, text, "the shallow root did not change the state file")


class RenameBackTest(BreakerTestCase):
    def test_rename_then_rename_back_is_followed(self) -> None:
        # T2 breakers: upstream renames a copied file. Rename, ack, rename back, ack: tracked again
        # under the original path, guard green.
        new = ".github/workflows/build_everything.yml"
        head = self.repo.upstream_commit("rename", lambda r: (r.path / COPIED).rename(r.path / new))
        self.assertEqual(self.run_guarded("ack", "--upstream-ref", head)[0], 0)
        self.repo.commit("ci: ack rename")
        back = self.repo.upstream_commit("rename back", lambda r: (r.path / new).rename(r.path / COPIED))
        report = self.tmp / "report.md"
        self.assertEqual(self.run_guarded("check", "--upstream-ref", back, "--report", str(report))[0], 1)
        self.assertIn(f"`{new}`: renamed to `{COPIED}`", report.read_text(encoding="utf-8"))
        self.assertEqual(self.run_guarded("ack", "--upstream-ref", back)[0], 0)
        self.assertIn(COPIED, self.repo.state()["files"])
        self.assertEqual(self.run_guarded("check", "--upstream-ref", back)[0], 0)


if __name__ == "__main__":
    unittest.main()
