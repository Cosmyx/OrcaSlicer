"""Tests for scripts/cosmyx/ci/guard.py, on throwaway local git repositories."""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Sequence
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import common  # noqa: E402
import guard  # noqa: E402

STATE = Path(".github") / "cosmyx" / "upstream-github.json"
COPIED = ".github/workflows/build_all.yml"
OUTSIDE = "scripts/sign_windows.ps1"
OTHER = ".github/workflows/stale.yml"


def run_git(repo: Path, *args: str) -> str:
    return common.git(list(args), cwd=repo).stdout.strip()


class GuardRepo:
    """One repository: upstream history on `main`, the Cosmyx state on `cosmyx`."""

    def __init__(self, root: Path) -> None:
        self.path = root
        root.mkdir(parents=True)
        run_git(root, "init", "-q", "-b", "main")
        run_git(root, "config", "user.name", "Test")
        run_git(root, "config", "user.email", "test@example.invalid")
        run_git(root, "config", "commit.gpgsign", "false")
        run_git(root, "config", "core.autocrlf", "false")
        self.write(COPIED, "name: Build all\non: push\n")
        self.write(OTHER, "name: Stale\n")
        self.write(OUTSIDE, "$ErrorActionPreference = 'Stop'\n")
        self.write("README.md", "upstream\n")
        self.base = self.commit("upstream base")
        run_git(root, "checkout", "-q", "-b", "cosmyx")
        self.write_state(self.initial_state())
        self.state_commit = self.commit("ci: record reviewed upstream")

    # -- files and commits -------------------------------------------------
    def write(self, rel: str, text: str | bytes) -> None:
        target = self.path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            target.write_bytes(text)
        else:
            target.write_text(text, encoding="utf-8", newline="\n")

    def commit(self, message: str) -> str:
        run_git(self.path, "add", "-A")
        run_git(self.path, "commit", "-q", "--allow-empty", "-m", message)
        return run_git(self.path, "rev-parse", "HEAD")

    def upstream_commit(self, message: str, edit) -> str:
        """Make a commit on upstream `main`, then return to `cosmyx`."""
        run_git(self.path, "checkout", "-q", "main")
        edit(self)
        sha = self.commit(message)
        run_git(self.path, "checkout", "-q", "cosmyx")
        return sha

    def blob(self, commit: str, rel: str) -> str:
        return run_git(self.path, "rev-parse", f"{commit}:{rel}")

    def initial_state(self) -> dict:
        return {
            "schema": 1,
            "upstream": {"repository": "OrcaSlicer/OrcaSlicer", "branch": "main"},
            "reviewed_commit": self.base,
            "reviewed_tree": self.blob(self.base, ".github"),
            "files": {
                COPIED: {"blob": self.blob(self.base, COPIED), "copies": [".github/workflows/build.yml"]},
                OUTSIDE: {"blob": self.blob(self.base, OUTSIDE),
                          "copies": [".github/actions/sign-windows/sign_windows.ps1"]},
            },
        }

    def write_state(self, state: dict) -> None:
        self.write(str(STATE), guard.dump_state(state))

    def state(self) -> dict:
        return json.loads((self.path / STATE).read_text(encoding="utf-8"))


class FakeGh:
    """Records gh calls; answers the list queries from canned issues and labels."""

    def __init__(self, issues: list[dict] | None = None, labels: list[str] | None = None) -> None:
        self.issues = issues or []
        self.labels = labels or []
        self.calls: list[list[str]] = []
        self.bodies: list[str] = []

    def __call__(self, args: Sequence[str]) -> str:
        args = list(args)
        self.calls.append(args)
        if "--body-file" in args:
            self.bodies.append(Path(args[args.index("--body-file") + 1]).read_text(encoding="utf-8"))
        if args[:2] == ["issue", "list"]:
            return json.dumps(self.issues)
        if args[:2] == ["label", "list"]:
            return json.dumps([{"name": n} for n in self.labels])
        return ""

    def verbs(self) -> list[tuple[str, str]]:
        return [(c[0], c[1]) for c in self.calls]


class GuardTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="cosmyx-guard-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = GuardRepo(self.tmp / "repo")
        self.output = self.tmp / "output.txt"
        self.summary = self.tmp / "summary.md"
        env = {k: v for k, v in os.environ.items() if k not in common.SECRET_ENV_NAMES}
        env.update({"GITHUB_OUTPUT": str(self.output), "GITHUB_STEP_SUMMARY": str(self.summary),
                    "GITHUB_REPOSITORY": "Cosmyx/OrcaSlicer", "GITHUB_SERVER_URL": "https://github.com",
                    "GITHUB_RUN_ID": "42"})
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    # -- helpers -----------------------------------------------------------
    def run_cli(self, *argv: str) -> tuple[int, str]:
        buffer = io.StringIO()
        with redirect_stdout(buffer), mock.patch("sys.stderr", io.StringIO()):
            code = guard.main(list(argv), cwd=self.repo.path)
        return code, buffer.getvalue()

    def check(self, ref: str, *extra: str) -> tuple[int, str]:
        return self.run_cli("check", "--upstream-ref", ref, *extra)

    def outputs(self) -> dict[str, str]:
        result = {}
        for line in self.output.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            result[name] = value
        return result

    def summary_text(self) -> str:
        return self.summary.read_text(encoding="utf-8")


class CheckTest(GuardTestCase):
    def test_green_when_nothing_changed(self) -> None:
        code, _ = self.check(self.repo.base)
        self.assertEqual(code, 0)
        out = self.outputs()
        self.assertEqual(json.loads(out["copied_changed"]), [])
        self.assertEqual(json.loads(out["other_changed"]), [])
        self.assertEqual(json.loads(out["notify_items"]), [])
        self.assertIn("Copied upstream files: unchanged.", self.summary_text())

    def test_red_when_a_copied_file_changed(self) -> None:
        head = self.repo.upstream_commit("edit build_all", lambda r: r.write(COPIED, "name: Build all\non: pull\n"))
        report = self.tmp / "report.md"
        code, stdout = self.check(head, "--report", str(report))
        self.assertEqual(code, 1)
        out = self.outputs()
        self.assertEqual(json.loads(out["copied_changed"]), [COPIED])
        items = json.loads(out["notify_items"])
        self.assertEqual([(i["kind"], i["id"]) for i in items], [("file", COPIED)])
        self.assertIn("1 copied upstream file(s) changed", out["notify_summary"])
        text = report.read_text(encoding="utf-8")
        self.assertIn(f"`{COPIED}`: changed", text)
        self.assertIn("`.github/workflows/build.yml`", text)
        self.assertIn("-on: push", text)
        self.assertIn("+on: pull", text)
        self.assertIn("ack", text)
        self.assertIn("::error", stdout)

    def test_notify_items_carry_the_upstream_commits_and_lines_changed(self) -> None:
        self.repo.upstream_commit("unrelated", lambda r: r.write("README.md", "other\n"))
        first = self.repo.upstream_commit("ci: first edit", lambda r: r.write(COPIED, "name: Build all\non: pull\n"))
        head = self.repo.upstream_commit("ci: second edit",
                                         lambda r: r.write(COPIED, "name: Build all\non: pull\njobs: {}\n"))
        self.assertEqual(self.check(head)[0], 1)
        details = json.loads(self.outputs()["notify_items"])[0]["details"]
        commits = details["upstream_commits"]
        self.assertEqual([c["title"] for c in commits], ["ci: second edit", "ci: first edit"])
        self.assertEqual([c["sha"] for c in commits], [head, first])
        self.assertEqual(commits[0]["author"], run_git(self.repo.path, "log", "-1", "--format=%an", head))
        self.assertTrue(commits[0]["url"].endswith(f"/commit/{head}"))
        self.assertEqual(details["lines_changed"], 3)

    def test_upstream_commit_list_and_line_count_helpers(self) -> None:
        self.assertIsNone(guard.lines_changed(None))
        self.assertEqual(guard.lines_changed("--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n c\n"), 2)
        self.assertIsNone(guard.upstream_commits("0" * 40, self.repo.base, [COPIED], "u", self.repo.path))
        for n in range(guard.NOTIFY_COMMITS + 5):
            head = self.repo.upstream_commit(f"edit {n}", lambda r, n=n: r.write(COPIED, f"v{n}\n"))
        listed = guard.upstream_commits(self.repo.base, head, [COPIED], "u", self.repo.path)
        self.assertEqual(len(listed), guard.NOTIFY_COMMITS + 1)

    def test_red_when_the_tracked_file_outside_github_changed(self) -> None:
        head = self.repo.upstream_commit("edit sign", lambda r: r.write(OUTSIDE, "# changed\n"))
        code, _ = self.check(head)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(self.outputs()["copied_changed"]), [OUTSIDE])

    def test_other_github_change_is_listed_only(self) -> None:
        def edit(r: GuardRepo) -> None:
            r.write(OTHER, "name: Stale v2\n")
            r.write(".github/ISSUE_TEMPLATE/bug.yml", "name: Bug\n")
            r.write("src/main.cpp", "int main() {}\n")
        head = self.repo.upstream_commit("other", edit)
        code, _ = self.check(head)
        self.assertEqual(code, 0)
        out = self.outputs()
        self.assertEqual(json.loads(out["copied_changed"]), [])
        self.assertEqual(json.loads(out["other_changed"]), [".github/ISSUE_TEMPLATE/bug.yml", OTHER])
        self.assertIn(f"- `{OTHER}`", self.summary_text())

    def test_copied_file_deleted_upstream(self) -> None:
        def edit(r: GuardRepo) -> None:
            (r.path / COPIED).unlink()
        head = self.repo.upstream_commit("delete", edit)
        report = self.tmp / "report.md"
        code, _ = self.check(head, "--report", str(report))
        self.assertEqual(code, 1)
        self.assertIn(f"`{COPIED}`: deleted", report.read_text(encoding="utf-8"))
        self.assertIn("-name: Build all", report.read_text(encoding="utf-8"))

    def test_copied_file_renamed_upstream(self) -> None:
        new = ".github/workflows/build_everything.yml"

        def edit(r: GuardRepo) -> None:
            (r.path / COPIED).rename(r.path / new)
        head = self.repo.upstream_commit("rename", edit)
        report = self.tmp / "report.md"
        code, _ = self.check(head, "--report", str(report))
        self.assertEqual(code, 1)
        self.assertIn(f"`{COPIED}`: renamed to `{new}`", report.read_text(encoding="utf-8"))

    def test_deleted_file_with_an_older_twin_is_not_a_rename(self) -> None:
        self.repo.upstream_commit("twin", lambda r: r.write(".github/twin.yml", "name: Build all\non: push\n"))
        state = self.repo.initial_state()
        main = run_git(self.repo.path, "rev-parse", "main")
        state["reviewed_commit"] = main
        state["reviewed_tree"] = self.repo.blob(main, ".github")
        self.repo.write_state(state)
        self.repo.commit("ci: ack twin")
        head = self.repo.upstream_commit("delete", lambda r: (r.path / COPIED).unlink())
        report = self.tmp / "report.md"
        self.check(head, "--report", str(report))
        self.assertIn(f"`{COPIED}`: deleted", report.read_text(encoding="utf-8"))

    def test_copied_file_renamed_and_edited_upstream(self) -> None:
        new = ".github/workflows/build_everything.yml"
        body = "".join(f"line {i}\n" for i in range(40))
        self.repo.upstream_commit("grow", lambda r: r.write(COPIED, body))
        state = self.repo.initial_state()
        main = run_git(self.repo.path, "rev-parse", "main")
        state["reviewed_commit"] = main
        state["files"][COPIED]["blob"] = self.repo.blob(main, COPIED)
        self.repo.write_state(state)
        self.repo.commit("ci: ack grow")

        def edit(r: GuardRepo) -> None:
            (r.path / COPIED).unlink()
            r.write(new, body + "line 40\n")
        head = self.repo.upstream_commit("rename and edit", edit)
        report = self.tmp / "report.md"
        self.check(head, "--report", str(report))
        self.assertIn(f"renamed to `{new}`", report.read_text(encoding="utf-8"))

    def test_binary_copied_file(self) -> None:
        self.repo.upstream_commit("bin", lambda r: r.write(COPIED, b"\x00\x01\x02binary"))
        head = run_git(self.repo.path, "rev-parse", "main")
        code, _ = self.check(head)
        self.assertEqual(code, 1)
        self.assertIn("Binary files", self.summary_text())

    def test_unicode_paths_are_listed_raw(self) -> None:
        name = ".github/workflows/caf\u00e9 \u4e2d.yml"
        head = self.repo.upstream_commit("unicode", lambda r: r.write(name, "x: 1\n"))
        self.check(head)
        self.assertIn(name, json.loads(self.outputs()["other_changed"]))

    def test_upstream_without_github_folder(self) -> None:
        def edit(r: GuardRepo) -> None:
            shutil.rmtree(r.path / ".github")
        head = self.repo.upstream_commit("no github", edit)
        code, _ = self.check(head)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(self.outputs()["copied_changed"]), [COPIED])
        self.assertEqual(json.loads(self.outputs()["other_changed"]), [OTHER])

    def test_missing_recorded_blob_links_to_history(self) -> None:
        state = self.repo.initial_state()
        state["files"][COPIED]["blob"] = "1" * 40
        self.repo.write_state(state)
        code, _ = self.check(self.repo.base)
        self.assertEqual(code, 1)
        self.assertIn("is not in this clone", self.summary_text())

    def test_unknown_reviewed_tree(self) -> None:
        state = self.repo.initial_state()
        state["reviewed_tree"] = "2" * 40
        self.repo.write_state(state)
        code, _ = self.check(self.repo.base)
        self.assertEqual(code, 0)
        self.assertIn("unknown", self.summary_text())

    def test_diff_with_backticks_gets_a_longer_fence(self) -> None:
        head = self.repo.upstream_commit("fence", lambda r: r.write(COPIED, "run: |\n  echo ```` x\n"))
        self.check(head)
        self.assertIn("`````diff", self.summary_text())


class CheckRefusalTest(GuardTestCase):
    def test_wrong_length_sha_is_a_usage_error(self) -> None:
        code, stdout = self.check("abc1234567")
        self.assertEqual(code, 2)
        self.assertIn("not a commit in this clone", stdout)

    def test_option_like_ref_is_a_usage_error(self) -> None:
        code, _ = self.check("--version")
        self.assertEqual(code, 2)

    def test_missing_argument_is_a_usage_error(self) -> None:
        with redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(guard.main(["check"], cwd=self.repo.path), 2)

    def test_malformed_state_is_refused(self) -> None:
        cases = {
            "not json": "{",
            "wrong keys": json.dumps({"schema": 1}),
            "short sha": None,
            "empty copies": None,
            "short file reviewed_commit": None,
            "unknown file key": None,
            "not utf-8": b"\xff\xfe",
        }
        for label, content in cases.items():
            with self.subTest(label):
                state = self.repo.initial_state()
                if label == "short sha":
                    state["reviewed_commit"] = "abc"
                    content = guard.dump_state(state)
                elif label == "empty copies":
                    state["files"][COPIED]["copies"] = []
                    content = guard.dump_state(state)
                elif label == "short file reviewed_commit":
                    state["files"][COPIED]["reviewed_commit"] = "abc"
                    content = guard.dump_state(state)
                elif label == "unknown file key":
                    state["files"][COPIED]["commit"] = self.repo.base
                    content = guard.dump_state(state)
                self.repo.write(str(STATE), content)
                code, stdout = self.check(self.repo.base)
                self.assertEqual(code, 1)
                self.assertIn("upstream-github.json", stdout)
                self.assertNotIn("Traceback", stdout)


class IssueTest(GuardTestCase):
    def red_head(self) -> str:
        return self.repo.upstream_commit("edit", lambda r: r.write(COPIED, "changed\n"))

    def run_issue(self, ref: str, fake: FakeGh) -> int:
        args = guard.build_parser().parse_args(["check", "--upstream-ref", ref, "--issue"])
        with redirect_stdout(io.StringIO()):
            return common.run_main(lambda: guard.cmd_check(args, self.repo.path, fake))

    def test_red_opens_the_issue_and_the_label(self) -> None:
        fake = FakeGh()
        self.assertEqual(self.run_issue(self.red_head(), fake), 1)
        self.assertIn(("label", "create"), fake.verbs())
        create = next(c for c in fake.calls if c[:2] == ["issue", "create"])
        self.assertEqual(create[create.index("--title") + 1], guard.ISSUE_TITLE)
        self.assertEqual(create[create.index("--label") + 1], guard.ISSUE_LABEL)
        self.assertIn(COPIED, fake.bodies[0])

    def test_red_with_existing_label_does_not_recreate_it(self) -> None:
        fake = FakeGh(labels=[guard.ISSUE_LABEL])
        self.run_issue(self.red_head(), fake)
        self.assertNotIn(("label", "create"), fake.verbs())

    def test_red_updates_the_open_issue(self) -> None:
        fake = FakeGh(issues=[{"number": 3, "title": "Something else"}, {"number": 7, "title": guard.ISSUE_TITLE}])
        self.run_issue(self.red_head(), fake)
        self.assertIn(["issue", "edit", "7", "--body-file"], [c[:4] for c in fake.calls])
        comment = next(c for c in fake.calls if c[:2] == ["issue", "comment"])
        self.assertEqual(comment[2], "7")
        self.assertIn("actions/runs/42", comment[-1])
        self.assertNotIn(("issue", "create"), fake.verbs())

    def test_green_closes_the_issue_with_the_ack_commit(self) -> None:
        fake = FakeGh(issues=[{"number": 7, "title": guard.ISSUE_TITLE}])
        self.assertEqual(self.run_issue(self.repo.base, fake), 0)
        close = next(c for c in fake.calls if c[:2] == ["issue", "close"])
        self.assertEqual(close[2], "7")
        text = close[close.index("--comment") + 1]
        self.assertIn(f"https://github.com/Cosmyx/OrcaSlicer/commit/{self.repo.state_commit}", text)
        self.assertIn("actions/runs/42", text)

    def test_green_without_issue_does_nothing(self) -> None:
        fake = FakeGh()
        self.run_issue(self.repo.base, fake)
        self.assertEqual(fake.verbs(), [("issue", "list")])

    def test_green_without_issue_flag_never_calls_gh(self) -> None:
        with mock.patch.object(guard, "gh", side_effect=AssertionError("gh called")):
            code, _ = self.check(self.repo.base)
        self.assertEqual(code, 0)


class TruncateTest(unittest.TestCase):
    def test_short_body_is_unchanged(self) -> None:
        self.assertEqual(guard.truncate_body("abc\n", "https://x"), "abc\n")

    def test_long_body_is_cut_and_its_fence_closed(self) -> None:
        body = "### head\n\n```diff\n" + "+line\n" * 20000 + "```\n"
        cut = guard.truncate_body(body, "https://github.com/a/b/compare/x...y")
        self.assertLessEqual(len(cut), guard.ISSUE_BODY_LIMIT)
        self.assertEqual(cut.count("```") % 2, 0)
        self.assertIn("compare/x...y", cut)
        self.assertIn("truncated", cut)

    def test_huge_diff_in_the_issue_is_truncated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = GuardRepo(Path(tmp) / "repo")
            head = repo.upstream_commit("huge", lambda r: r.write(COPIED, "".join(f"l{i}\n" for i in range(30000))))
            fake = FakeGh()
            args = guard.build_parser().parse_args(["check", "--upstream-ref", head, "--issue"])
            env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY")}
            with mock.patch.dict(os.environ, env, clear=True), redirect_stdout(io.StringIO()):
                common.run_main(lambda: guard.cmd_check(args, repo.path, fake))
            self.assertLessEqual(len(fake.bodies[0]), guard.ISSUE_BODY_LIMIT)
            self.assertIn(f"compare/{repo.base}...{head}", fake.bodies[0])


class AckTest(GuardTestCase):
    def edit_both(self) -> str:
        def edit(r: GuardRepo) -> None:
            r.write(COPIED, "new build\n")
            r.write(OUTSIDE, "new sign\n")
            r.write(OTHER, "new stale\n")
        return self.repo.upstream_commit("both", edit)

    def test_ack_one_file(self) -> None:
        head = self.edit_both()
        code, _ = self.run_cli("ack", COPIED, "--upstream-ref", head)
        self.assertEqual(code, 0)
        state = self.repo.state()
        self.assertEqual(state["files"][COPIED]["blob"], self.repo.blob(head, COPIED))
        self.assertEqual(state["files"][OUTSIDE]["blob"], self.repo.blob(self.repo.base, OUTSIDE))
        self.assertEqual(state["reviewed_commit"], head)
        self.assertEqual(state["reviewed_tree"], self.repo.blob(head, ".github"))
        self.assertEqual(self.check(head)[0], 1)
        self.assertEqual(json.loads(self.outputs()["copied_changed"]), [OUTSIDE])

    def test_partial_ack_pins_the_unacked_file_until_it_is_acked(self) -> None:
        head = self.edit_both()
        self.assertEqual(self.run_cli("ack", COPIED, "--upstream-ref", head)[0], 0)
        files = self.repo.state()["files"]
        self.assertEqual(files[OUTSIDE]["reviewed_commit"], self.repo.base)
        self.assertNotIn("reviewed_commit", files[COPIED])
        self.assertEqual(self.run_cli("ack", OUTSIDE, "--upstream-ref", head)[0], 0)
        self.assertNotIn("reviewed_commit", self.repo.state()["files"][OUTSIDE])

    def test_ack_all_flagged_turns_the_guard_green(self) -> None:
        head = self.edit_both()
        self.assertEqual(self.run_cli("ack", "--upstream-ref", head)[0], 0)
        self.assertEqual(self.check(head)[0], 0)
        self.assertEqual(json.loads(self.outputs()["other_changed"]), [])

    def test_ack_with_nothing_flagged_marks_other_changes_seen(self) -> None:
        head = self.repo.upstream_commit("other", lambda r: r.write(OTHER, "v2\n"))
        before = self.repo.state()["files"]
        self.assertEqual(self.run_cli("ack", "--upstream-ref", head)[0], 0)
        self.assertEqual(self.repo.state()["files"], before)
        self.check(head)
        self.assertEqual(json.loads(self.outputs()["other_changed"]), [])

    def test_ack_unknown_file_is_a_usage_error(self) -> None:
        before = (self.repo.path / STATE).read_bytes()
        code, stdout = self.run_cli("ack", ".github/workflows/nope.yml", "--upstream-ref", self.repo.base)
        self.assertEqual(code, 2)
        self.assertIn("not tracked", stdout)
        self.assertEqual((self.repo.path / STATE).read_bytes(), before)

    def test_ack_writes_the_canonical_form(self) -> None:
        head = self.edit_both()
        self.run_cli("ack", "--upstream-ref", head)
        raw = (self.repo.path / STATE).read_bytes()
        self.assertNotIn(b"\r", raw)
        self.assertEqual(raw.decode("utf-8"), json.dumps(json.loads(raw), indent=2, sort_keys=True) + "\n")

    def test_ack_twice_is_stable(self) -> None:
        head = self.edit_both()
        self.run_cli("ack", "--upstream-ref", head)
        first = (self.repo.path / STATE).read_bytes()
        self.run_cli("ack", "--upstream-ref", head)
        self.assertEqual((self.repo.path / STATE).read_bytes(), first)

    def test_ack_moves_a_renamed_file(self) -> None:
        new = ".github/workflows/build_everything.yml"
        head = self.repo.upstream_commit("rename", lambda r: (r.path / COPIED).rename(r.path / new))
        self.assertEqual(self.run_cli("ack", COPIED, "--upstream-ref", head)[0], 0)
        files = self.repo.state()["files"]
        self.assertNotIn(COPIED, files)
        self.assertEqual(files[new]["copies"], [".github/workflows/build.yml"])
        self.assertEqual(self.check(head)[0], 0)

    def test_ack_drops_a_deleted_file_named_explicitly(self) -> None:
        head = self.repo.upstream_commit("delete", lambda r: (r.path / COPIED).unlink())
        code, stdout = self.run_cli("ack", COPIED, "--upstream-ref", head)
        self.assertEqual(code, 0)
        self.assertIn("deleted upstream, no longer tracked", stdout)
        self.assertNotIn(COPIED, self.repo.state()["files"])
        self.assertEqual(self.check(head)[0], 0)

    def test_ack_without_files_keeps_a_deleted_file(self) -> None:
        # A rename edited below git's similarity threshold looks like a deletion:
        # only an explicit name may stop watching the file.
        head = self.repo.upstream_commit("delete", lambda r: (r.path / COPIED).unlink())
        reviewed = self.repo.state()["reviewed_commit"]
        code, stdout = self.run_cli("ack", "--upstream-ref", head)
        self.assertEqual(code, 0)
        self.assertIn(f"{COPIED}: deleted upstream, still tracked", stdout)
        self.assertIn(f"ack {COPIED}", stdout)
        entry = self.repo.state()["files"][COPIED]
        self.assertEqual(entry["reviewed_commit"], reviewed)
        self.assertEqual(self.check(head)[0], 1)
        self.assertEqual(self.run_cli("ack", COPIED, "--upstream-ref", head)[0], 0)
        self.assertNotIn(COPIED, self.repo.state()["files"])
        self.assertEqual(self.check(head)[0], 0)

    def test_report_tells_how_to_drop_a_deleted_file(self) -> None:
        head = self.repo.upstream_commit("delete", lambda r: (r.path / COPIED).unlink())
        report = self.tmp / "report.md"
        self.check(head, "--report", str(report))
        text = report.read_text(encoding="utf-8")
        self.assertIn("50% similarity", text)
        self.assertIn(f"ack {COPIED}`", text)

    def test_ack_defaults_to_the_upstream_remote(self) -> None:
        head = self.edit_both()
        run_git(self.repo.path, "remote", "add", "orca", "https://github.com/OrcaSlicer/OrcaSlicer.git")
        run_git(self.repo.path, "update-ref", "refs/remotes/orca/main", head)
        self.assertEqual(self.run_cli("ack")[0], 0)
        self.assertEqual(self.repo.state()["reviewed_commit"], head)

    def test_ack_without_upstream_remote_is_a_usage_error(self) -> None:
        code, stdout = self.run_cli("ack")
        self.assertEqual(code, 2)
        self.assertIn("--upstream-ref", stdout)


class RealStateTest(unittest.TestCase):
    def test_repository_state_loads(self) -> None:
        state = guard.load_state(common.repo_root() / STATE)
        self.assertIn(OUTSIDE, state["files"])
        self.assertEqual(state["files"][OUTSIDE]["copies"], [".github/actions/sign-windows/sign_windows.ps1"])


if __name__ == "__main__":
    unittest.main()
