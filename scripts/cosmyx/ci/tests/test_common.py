"""Tests for scripts/cosmyx/ci/common.py and the shared .github/cosmyx files."""

from __future__ import annotations

import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import common  # noqa: E402

ROOT = common.repo_root()


def clean_env(**extra: str) -> dict[str, str]:
    """os.environ without the Actions files and secrets, plus `extra`."""
    env = {k: v for k, v in os.environ.items()
           if k not in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY", *common.SECRET_ENV_NAMES)}
    env.update(extra)
    return env


class RedactTest(unittest.TestCase):
    def test_url_user_info_is_masked(self) -> None:
        text = "fatal: https://x-access-token:abc123@github.com/Cosmyx/OrcaSlicer.git"
        self.assertEqual(common.redact(text, {}), "fatal: https://***@github.com/Cosmyx/OrcaSlicer.git")

    def test_github_tokens_are_masked(self) -> None:
        for token in ("ghp_" + "a" * 36, "ghs_" + "B1" * 18, "github_pat_" + "x_9" * 10):
            self.assertNotIn(token, common.redact(f"token {token} end", {}))

    def test_secret_env_values_are_masked(self) -> None:
        env = {"COSMYX_WEB_CREDENTIALS": "s3cr:et:value", "COSMYX_WEBHOOK_URL": "https://n8n.example/hook/abc"}
        out = common.redact("sent s3cr:et:value to https://n8n.example/hook/abc", env)
        self.assertNotIn("s3cr:et:value", out)
        self.assertNotIn("n8n.example/hook/abc", out)

    def test_multiline_secret_is_masked_whole_and_by_line(self) -> None:
        env = {"UPSTREAM_SYNC_TOKEN": "first-line\nsecond-line\n"}
        self.assertEqual(common.redact("a first-line\nsecond-line b", env), "a *** b")
        self.assertEqual(common.redact("only second-line here", env), "only *** here")

    def test_short_secret_is_not_masked(self) -> None:
        self.assertEqual(common.redact("abc", {"GH_TOKEN": "abc"}), "abc")

    def test_auth_header_value_is_masked(self) -> None:
        self.assertEqual(common.redact("Authorization: Bearer xyz", {}), "Authorization: ***")
        self.assertEqual(common.redact("token: abcdef", {}), "token: ***")

    def test_plain_text_is_unchanged(self) -> None:
        text = "Replay of ci/cosmyx failed on upstream 8f7fe7b \u00e9\u4e2d"
        self.assertEqual(common.redact(text, {}), text)
        self.assertEqual(common.redact("", {}), "")


class OutputTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / "output"
        self.summary = Path(self.tmp.name) / "summary"

    def test_set_output_single_line(self) -> None:
        with mock.patch.dict(os.environ, clean_env(GITHUB_OUTPUT=str(self.out)), clear=True):
            common.set_output("changed", "true")
        self.assertEqual(self.out.read_bytes(), b"changed=true\n")

    def test_set_output_multiline_uses_a_delimiter(self) -> None:
        value = "line one\nline two\nEOF"
        with mock.patch.dict(os.environ, clean_env(GITHUB_OUTPUT=str(self.out)), clear=True):
            common.set_output("notes", value)
        text = self.out.read_text(encoding="utf-8")
        match = re.fullmatch(r"notes<<(COSMYX_EOF_[0-9a-f]+)\n(.*)\n\1\n", text, re.DOTALL)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(2), value)

    def test_set_output_prints_without_actions(self) -> None:
        buffer = io.StringIO()
        with mock.patch.dict(os.environ, clean_env(), clear=True), redirect_stdout(buffer):
            common.set_output("sha", "abc")
        self.assertEqual(buffer.getvalue(), "sha=abc\n")

    def test_set_output_rejects_bad_names(self) -> None:
        for name in ("", "a=b", "a\nb"):
            with self.assertRaises(ValueError):
                common.set_output(name, "x")

    def test_write_summary_appends_utf8_lf_and_redacts(self) -> None:
        env = clean_env(GITHUB_STEP_SUMMARY=str(self.summary), COSMYX_WEB_CREDENTIALS="topsecret")
        with mock.patch.dict(os.environ, env, clear=True):
            common.write_summary("### A\n")
            common.write_summary("caf\u00e9 topsecret")
        self.assertEqual(self.summary.read_bytes(), "### A\ncaf\u00e9 ***\n".encode("utf-8"))

    def test_write_summary_prints_without_actions(self) -> None:
        buffer = io.StringIO()
        with mock.patch.dict(os.environ, clean_env(), clear=True), redirect_stdout(buffer):
            common.write_summary("hello")
        self.assertEqual(buffer.getvalue(), "hello\n")

    def test_annotate_escapes_message_and_title(self) -> None:
        buffer = io.StringIO()
        with mock.patch.dict(os.environ, clean_env(), clear=True), redirect_stdout(buffer):
            common.annotate("error", "50% done\nnext", title="a:b,c")
        self.assertEqual(buffer.getvalue(), "::error title=a%3Ab%2Cc::50%25 done%0Anext\n")

    def test_annotate_rejects_unknown_level(self) -> None:
        with self.assertRaises(ValueError):
            common.annotate("debug", "x")


class GitTest(unittest.TestCase):
    def test_bot_identity(self) -> None:
        identity = common.bot_identity()
        self.assertEqual(identity["GIT_AUTHOR_NAME"], "github-actions[bot]")
        self.assertEqual(identity["GIT_COMMITTER_EMAIL"], "41898283+github-actions[bot]@users.noreply.github.com")
        self.assertEqual(set(identity), {"GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"})

    def test_git_commits_with_bot_identity_and_env_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, clean_env(), clear=True):
            for key in common.bot_identity():
                os.environ.pop(key, None)
            repo = Path(tmp)
            common.git(["init", "-q"], cwd=repo)
            common.git(["commit", "-q", "--allow-empty", "-m", "x"], cwd=repo)
            line = common.git(["log", "-1", "--format=%an <%ae>|%cn"], cwd=repo).stdout.strip()
            self.assertEqual(line, "github-actions[bot] <41898283+github-actions[bot]@users.noreply.github.com>|github-actions[bot]")
            common.git(["commit", "-q", "--allow-empty", "-m", "y"], cwd=repo,
                       env={"GIT_AUTHOR_NAME": "Someone", "GIT_AUTHOR_EMAIL": "someone@example.com"})
            line = common.git(["log", "-1", "--format=%an|%cn"], cwd=repo).stdout.strip()
            self.assertEqual(line, "Someone|github-actions[bot]")

    def test_git_failure_raises_redacted_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(common.CosmyxCIError) as caught:
                common.git(["ls-remote", "https://user:pw123@invalid.invalid/x.git"], cwd=Path(tmp))
        self.assertNotIn("pw123", str(caught.exception))
        self.assertEqual(caught.exception.exit_code, common.EXIT_FAILED)

    def test_git_check_false_returns_result(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = common.git(["rev-parse", "HEAD"], cwd=Path(tmp), check=False)
        self.assertNotEqual(result.returncode, 0)

    def test_missing_tool_is_an_expected_failure(self) -> None:
        with self.assertRaises(common.CosmyxCIError):
            common._run("cosmyx-no-such-tool-xyz", [], None, True, None, None)

    def test_gh_missing_is_an_expected_failure(self) -> None:
        with tempfile.TemporaryDirectory() as empty, mock.patch.dict(os.environ, {"PATH": empty}):
            with self.assertRaises(common.CosmyxCIError):
                common.gh(["--version"])


class EntryPointTest(unittest.TestCase):
    def test_repo_root(self) -> None:
        self.assertTrue((ROOT / "scripts" / "cosmyx" / "ci" / "common.py").is_file())

    def test_run_main_turns_expected_failures_into_exit_codes(self) -> None:
        def boom() -> int:
            raise common.CosmyxCIError("refused: do this", exit_code=common.EXIT_SAFETY)

        buffer = io.StringIO()
        with redirect_stdout(buffer):
            self.assertEqual(common.run_main(boom), 3)
            self.assertEqual(common.run_main(lambda: 0), 0)
        self.assertIn("::error::refused: do this", buffer.getvalue())


class CosmyxConfigFilesTest(unittest.TestCase):
    """The shared files under .github/cosmyx written by the scaffold."""

    HEX40 = re.compile(r"[0-9a-f]{40}")

    def test_upstream_github_is_canonical(self) -> None:
        raw = (ROOT / ".github" / "cosmyx" / "upstream-github.json").read_bytes()
        self.assertNotIn(b"\r", raw)
        data = json.loads(raw.decode("utf-8"))
        self.assertEqual(raw.decode("utf-8"), json.dumps(data, indent=2, sort_keys=True) + "\n")

    def test_upstream_github_content(self) -> None:
        data = json.loads((ROOT / ".github" / "cosmyx" / "upstream-github.json").read_text(encoding="utf-8"))
        self.assertEqual(set(data), {"schema", "upstream", "reviewed_commit", "reviewed_tree", "files"})
        self.assertEqual(data["schema"], 1)
        # Twin CI branch: the state is pinned to the tag the DEV target replays it on.
        self.assertEqual(data["upstream"], {"repository": "OrcaSlicer/OrcaSlicer", "branch": "v2.5.3"})
        self.assertRegex(data["reviewed_commit"], self.HEX40)
        self.assertRegex(data["reviewed_tree"], self.HEX40)
        expected = {
            ".github/workflows/build_all.yml", ".github/workflows/build_check_cache.yml",
            ".github/workflows/build_deps.yml", ".github/workflows/build_orca.yml",
            ".github/workflows/unit_tests.yml", ".github/workflows/publish_release.yml",
            ".github/actions/apt-install-deps/action.yml",
            # Outside .github: the Windows signing script the build replaces
            # by its copy (orchestrator decision on open issue 3).
            "scripts/sign_windows.ps1",
        }
        self.assertEqual(set(data["files"]), expected)
        for path, entry in data["files"].items():
            self.assertEqual(set(entry), {"blob", "copies"}, path)
            self.assertRegex(entry["blob"], self.HEX40)
            self.assertTrue(entry["copies"], path)
            for copy in entry["copies"]:
                self.assertTrue(copy.startswith(".github/"), copy)

    def test_upstream_github_matches_the_reviewed_commit(self) -> None:
        data = json.loads((ROOT / ".github" / "cosmyx" / "upstream-github.json").read_text(encoding="utf-8"))
        commit = data["reviewed_commit"]
        # A shallow CI checkout may not hold the upstream commit: the check then
        # runs only where the object exists (always in a full clone).
        if common.git(["cat-file", "-e", f"{commit}^{{commit}}"], cwd=ROOT, check=False).returncode != 0:
            self.skipTest(f"upstream commit {commit} is not in this clone (shallow checkout)")
        self.assertEqual(common.git(["rev-parse", f"{commit}:.github"], cwd=ROOT).stdout.strip(), data["reviewed_tree"])
        for path, entry in data["files"].items():
            self.assertEqual(common.git(["rev-parse", f"{commit}:{path}"], cwd=ROOT).stdout.strip(), entry["blob"], path)

    def test_upstream_github_is_pinned_to_its_tag(self) -> None:
        data = json.loads((ROOT / ".github" / "cosmyx" / "upstream-github.json").read_text(encoding="utf-8"))
        tag = data["upstream"]["branch"]
        targets = json.loads((ROOT / ".github" / "cosmyx" / "sync-targets.json").read_text(encoding="utf-8"))
        self.assertIn(tag, [target["upstream_ref"] for target in targets["targets"]])
        done = common.git(["rev-parse", "-q", "--verify", f"refs/tags/{tag}^{{commit}}"], cwd=ROOT, check=False)
        if done.returncode != 0:
            self.skipTest(f"tag {tag} is not in this clone")
        self.assertEqual(data["reviewed_commit"], done.stdout.strip())

    def test_sync_targets(self) -> None:
        raw = (ROOT / ".github" / "cosmyx" / "sync-targets.json").read_bytes()
        self.assertNotIn(b"\r", raw)
        self.assertTrue(raw.endswith(b"}\n"))
        data = json.loads(raw.decode("utf-8"))
        self.assertEqual(set(data), {"schema", "targets", "decisions"})
        self.assertEqual(data["schema"], 1)
        self.assertEqual(data["targets"], [
            {"branch": "Upstream", "upstream_ref": "main", "replay": ["ci/cosmyx"], "previous": "Upstream-previous"},
            {"branch": "DEV", "upstream_ref": "v2.5.3", "replay": ["ci/cosmyx-dev"], "previous": "DEV-previous",
             "mode": "manual", "twin_of": "ci/cosmyx"},
        ])
        self.assertFalse((ROOT / ".github" / "cosmyx" / "dev-replay.json").exists())

if __name__ == "__main__":
    unittest.main()
