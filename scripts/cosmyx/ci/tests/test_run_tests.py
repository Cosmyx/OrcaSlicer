"""Tests for scripts/cosmyx/ci/run_tests.py."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path, PureWindowsPath
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import run_tests  # noqa: E402

RUN_TESTS = CI_DIR / "run_tests.py"

PASSING = "import unittest\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n"
FAILING = "import unittest\n\nclass T(unittest.TestCase):\n    def test_ko(self):\n        self.assertTrue(False)\n"


class CliTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # A folder name with a space and non-ASCII letters, as a Windows user profile may have.
        self.tests_dir = Path(tmp.name) / "my tests \u00e9"
        self.tests_dir.mkdir()
        self.empty_bin = Path(tmp.name) / "empty bin"
        self.empty_bin.mkdir()

    def run_cli(self, require_pester: str | None = None, path: str | None = None,
                extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_STEP_SUMMARY", "GITHUB_OUTPUT")}
        env.update(extra_env or {})
        env.pop(run_tests.REQUIRE_PESTER_ENV, None)
        if require_pester is not None:
            env[run_tests.REQUIRE_PESTER_ENV] = require_pester
        if path is not None:
            env["PATH"] = path
        return subprocess.run([sys.executable, str(RUN_TESTS), "--tests-dir", str(self.tests_dir)],
                              capture_output=True, text=True, encoding="utf-8", env=env, check=False)

    def write(self, name: str, text: str) -> None:
        (self.tests_dir / name).write_bytes(text.encode("utf-8"))

    def test_passing_suite_exits_0(self) -> None:
        self.write("test_a.py", PASSING)
        result = self.run_cli(path=str(self.empty_bin))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("test_ok", result.stderr)

    def test_failing_suite_exits_1(self) -> None:
        self.write("test_a.py", PASSING)
        self.write("test_b.py", FAILING)
        result = self.run_cli(path=str(self.empty_bin))
        self.assertEqual(result.returncode, 1)
        self.assertIn("Python (unittest): FAILED", result.stdout)

    def test_import_error_exits_1(self) -> None:
        self.write("test_broken.py", "import does_not_exist_cosmyx\n")
        self.assertEqual(self.run_cli(path=str(self.empty_bin)).returncode, 1)

    def test_files_not_matching_the_pattern_are_ignored(self) -> None:
        self.write("test_a.py", PASSING)
        self.write("helper_b.py", FAILING)
        self.assertEqual(self.run_cli(path=str(self.empty_bin)).returncode, 0)

    def test_missing_tests_dir_exits_1(self) -> None:
        self.tests_dir.rmdir()
        result = self.run_cli()
        self.assertEqual(result.returncode, 1)
        self.assertIn("Tests folder not found", result.stdout)

    def test_output_is_utf8_whatever_the_locale(self) -> None:
        # A Windows runner writes pipes in cp1252: the non-ASCII folder name
        # must still reach the parent as UTF-8.
        self.tests_dir.rmdir()
        result = self.run_cli(extra_env={"PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"})
        self.assertEqual(result.returncode, 1)
        self.assertIsNotNone(result.stdout)
        self.assertIn(f"Tests folder not found: {self.tests_dir}", result.stdout)

    def test_bad_option_exits_2(self) -> None:
        result = subprocess.run([sys.executable, str(RUN_TESTS), "--nope"], capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(result.returncode, 2)

    def test_pester_files_without_powershell_are_skipped_by_default(self) -> None:
        self.write("test_a.py", PASSING)
        self.write("x.Tests.ps1", "Describe 'x' { It 'y' { 1 | Should -Be 1 } }\n")
        result = self.run_cli(path=str(self.empty_bin))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("::notice::Skipped: PowerShell is not installed", result.stdout)

    def test_pester_required_without_powershell_fails(self) -> None:
        self.write("test_a.py", PASSING)
        self.write("x.Tests.ps1", "Describe 'x' { It 'y' { 1 | Should -Be 1 } }\n")
        result = self.run_cli(require_pester="1", path=str(self.empty_bin))
        self.assertEqual(result.returncode, 1)
        self.assertIn("::error::PowerShell is not installed", result.stdout)

    def test_pester_required_fails_even_without_pester_files(self) -> None:
        self.write("test_a.py", PASSING)
        self.assertEqual(self.run_cli(require_pester="1", path=str(self.empty_bin)).returncode, 1)

    def test_only_1_requires_pester(self) -> None:
        for value in ("0", "", "true", "yes"):
            self.assertFalse(run_tests.pester_required({run_tests.REQUIRE_PESTER_ENV: value}), value)
        self.assertTrue(run_tests.pester_required({run_tests.REQUIRE_PESTER_ENV: " 1 "}))
        self.assertFalse(run_tests.pester_required({}))


class PesterTest(unittest.TestCase):
    def test_ps_quote_escapes_single_quotes(self) -> None:
        self.assertEqual(run_tests.ps_quote("C:\\Users\\O'Brien\\a b"), "'C:\\Users\\O''Brien\\a b'")
        self.assertEqual(run_tests.ps_quote("$env:X `n"), "'$env:X `n'")

    def test_pester_command_carries_windows_paths_verbatim(self) -> None:
        files = [PureWindowsPath("C:\\work dir\\tests\\a.Tests.ps1"), PureWindowsPath("D:\\it's\\b.Tests.ps1")]
        command = run_tests.pester_command("pwsh", files)
        self.assertEqual(command[:5], ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command"])
        self.assertIn("@('C:\\work dir\\tests\\a.Tests.ps1', 'D:\\it''s\\b.Tests.ps1')", command[5])
        self.assertIn("$c.Run.Exit = $true", command[5])

    def run_pester(self, tests_dir: Path, required: bool, available: bool, returncode: int) -> tuple[bool, mock.Mock]:
        runner = mock.Mock(return_value=subprocess.CompletedProcess([], returncode))
        with mock.patch.object(run_tests, "find_pwsh", return_value="pwsh"), \
                mock.patch.object(run_tests, "pester_available", return_value=available), \
                mock.patch.object(run_tests.subprocess, "run", runner), \
                redirect_stdout(io.StringIO()):
            return run_tests.run_pester(tests_dir, required), runner

    def test_pester_result_decides(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tests_dir = Path(tmp)
            (tests_dir / "a.Tests.ps1").write_text("", encoding="utf-8")
            ok, runner = self.run_pester(tests_dir, required=True, available=True, returncode=0)
            self.assertTrue(ok)
            self.assertEqual(runner.call_count, 1)
            ok, _ = self.run_pester(tests_dir, required=False, available=True, returncode=1)
            self.assertFalse(ok)

    def test_pester_module_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tests_dir = Path(tmp)
            (tests_dir / "a.Tests.ps1").write_text("", encoding="utf-8")
            ok, runner = self.run_pester(tests_dir, required=True, available=False, returncode=0)
            self.assertFalse(ok)
            runner.assert_not_called()
            ok, runner = self.run_pester(tests_dir, required=False, available=False, returncode=0)
            self.assertTrue(ok)
            runner.assert_not_called()

    def test_no_pester_files_runs_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ok, runner = self.run_pester(Path(tmp), required=False, available=True, returncode=1)
        self.assertTrue(ok)
        runner.assert_not_called()


if __name__ == "__main__":
    unittest.main()
