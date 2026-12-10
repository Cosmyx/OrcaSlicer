"""Breaker tests of decision 0256: the branding mode export of prepare.py and
the Cosmyx PR checks workflow (checks.yml).

Each test reproduces a hole found by attacking the change; it fails until the
code is fixed.
"""

from __future__ import annotations

import importlib.util
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = CI_DIR.parents[2]
PREPARE = REPO_ROOT / ".github" / "actions" / "prepare" / "prepare.py"
CHECKS = REPO_ROOT / ".github" / "workflows" / "checks.yml"

try:
    import yaml
except ImportError:  # pragma: no cover - depends on the interpreter
    yaml = None


def load_prepare():
    spec = importlib.util.spec_from_file_location("cosmyx_prepare_breaker", PREPARE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prepare = load_prepare()

# A branding engine whose `mode` prints a log line that is not UTF-8 (as a
# Windows runner's Python writes it in the ANSI code page), then the mode.
NOISY_MODE = (
    "import sys\n"
    "if sys.argv[1:] == ['mode']:\n"
    "    sys.stdout.buffer.write(b'Branding mode d\\xe9tect\\xe9\\n')\n"
    "    sys.stdout.buffer.write(b'tolerant\\n')\n"
    "    sys.stdout.flush()\n"
)
QUIET_MODE = (
    "import sys\n"
    "if sys.argv[1:] == ['mode']:\n"
    "    print('tolerant')\n"
)


class BrandModeExportBreakerTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "tree"
        self.root.mkdir()
        self.github_env = self.tmp / "github_env.txt"
        env = {k: v for k, v in os.environ.items() if k not in ("COSMYX_BRAND_MODE", "GITHUB_ACTIONS")}
        env.update(GITHUB_STEP_SUMMARY=str(self.tmp / "summary.md"), GITHUB_ENV=str(self.github_env))
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def engine(self, body: str) -> None:
        cli = self.root / "scripts" / "cosmyx" / "branding" / "cli.py"
        cli.parent.mkdir(parents=True)
        cli.write_text(body, encoding="utf-8")

    def run_prepare(self) -> tuple[int, str]:
        def quiet(args, **kwargs):
            kwargs.setdefault("stdout", subprocess.PIPE)
            kwargs.setdefault("stderr", subprocess.PIPE)
            return subprocess.run(args, **kwargs)

        out = io.StringIO()
        with redirect_stdout(out):
            code = prepare.main(["--mode", "dev", "--root", str(self.root)], run=quiet)
        return code, out.getvalue()

    def test_a_non_utf8_line_from_mode_does_not_crash_prepare(self) -> None:
        # Hole: brand_mode decodes `cli.py mode` strictly as UTF-8, so one byte of
        # another code page raises UnicodeDecodeError out of prepare.py: a
        # traceback instead of the mode (the last line) or a ::error.
        self.engine(NOISY_MODE)
        try:
            code, out = self.run_prepare()
        except UnicodeDecodeError as error:  # the hole
            self.fail(f"prepare.py crashed on the output of `cli.py mode`: {error!r}")
        if code == 0:
            self.assertEqual(self.github_env.read_text(encoding="utf-8").splitlines(),
                             ["COSMYX_BRAND_MODE=tolerant"])
        else:
            self.assertIn("::error::", out)

    def test_an_unwritable_github_env_fails_with_an_error_not_a_traceback(self) -> None:
        # Hole: export_env opens GITHUB_ENV unguarded; an OSError escapes run_main,
        # which only turns CosmyxCIError into a ::error line and exit 1.
        self.engine(QUIET_MODE)
        self.github_env.mkdir()  # opening a directory for append fails on every OS
        try:
            code, out = self.run_prepare()
        except OSError as error:  # the hole
            self.fail(f"prepare.py crashed writing GITHUB_ENV: {error!r}")
        self.assertEqual(code, 1)
        self.assertIn("::error::", out)
        self.assertIn("GITHUB_ENV", out)


class ChecksWorkflowBreakerTest(unittest.TestCase):
    def test_every_job_has_a_timeout(self) -> None:
        # Hole: the checks job has no timeout-minutes, so a pull request (a fork's
        # included) whose tests hang holds three runners, macOS among them, for
        # GitHub's default of 6 hours. The other Cosmyx workflows cap their jobs
        # (test_sync_workflow, test_dev_workflow).
        if yaml is None:
            if os.environ.get("COSMYX_REQUIRE_YAML", "").strip() == "1":
                raise AssertionError("PyYAML is required (COSMYX_REQUIRE_YAML=1) but is not installed")
            raise unittest.SkipTest("PyYAML is not installed")
        workflow = yaml.safe_load(CHECKS.read_text(encoding="utf-8"))
        for name, job in workflow["jobs"].items():
            with self.subTest(job=name):
                minutes = job.get("timeout-minutes")
                self.assertIsInstance(minutes, int, f"{name} has no timeout-minutes")
                self.assertLessEqual(minutes, 90)


if __name__ == "__main__":
    unittest.main()
