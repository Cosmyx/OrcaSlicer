"""Breaker tests of decision 0256: the clear step on a workspace with a stale index.lock.

"Clear the skip-worktree bits of an earlier run" runs before actions/checkout
on every job that may find the self-hosted Mac's kept workspace. A run that is
cancelled or killed while git holds the index (prepare's
`worktree_clean.py hide` writes the index to set the bits) leaves
`.git/index.lock` behind together with the bits it already set.

actions/checkout deals with that itself: on an existing repository it deletes
`.git/index.lock` and `.git/shallow.lock` before its clean and reset. The
clear step runs first, and its `git update-index --no-skip-worktree --stdin`
stops with "Unable to create '.git/index.lock': File exists" (exit 128), so
the job fails before the checkout could repair the workspace. The step's own
contract is to leave what it cannot handle to actions/checkout.

Each test reproduces one hole; it fails until the code is fixed.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

CI_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = CI_DIR.parents[2]
APP = REPO_ROOT / ".github" / "workflows" / "build-app.yml"
MARK = " # Cosmyx"
STEP_NAME = "Clear the skip-worktree bits of an earlier run"
BRANDED = "resources/images/logo.svg"

try:
    import yaml
except ImportError:  # pragma: no cover - depends on the interpreter
    yaml = None


def clear_script() -> str:
    if yaml is None:
        if os.environ.get("COSMYX_REQUIRE_YAML", "").strip() == "1":
            raise AssertionError("PyYAML is required (COSMYX_REQUIRE_YAML=1) but is not installed")
        raise unittest.SkipTest("PyYAML is not installed; the Linux tests job runs this with it")
    steps = yaml.safe_load(APP.read_text(encoding="utf-8"))["jobs"]["build_orca"]["steps"]
    step = next(step for step in steps if step.get("name") == STEP_NAME)
    return "\n".join(line[:-len(MARK)] if line.endswith(MARK) else line for line in step["run"].split("\n"))


def git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    return subprocess.run(["git", "-C", str(root), *args], env=env, check=check, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")


@unittest.skipIf(shutil.which("git") is None or shutil.which("bash") is None, "git and bash are needed")
class ClearStepStaleLockBreakerTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "work space"
        self.root.mkdir()
        (self.tmp / "step.sh").write_bytes(clear_script().encode("utf-8"))
        git(self.root, "init", "-q")
        git(self.root, "config", "core.autocrlf", "false")
        path = self.root / BRANDED
        path.parent.mkdir(parents=True)
        path.write_text("<svg>orca</svg>\n", encoding="utf-8", newline="\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        # What a cancelled run leaves: a hidden branded file and the lock git held.
        path.write_text("<svg>cosmyx</svg>\n", encoding="utf-8", newline="\n")
        git(self.root, "update-index", "--skip-worktree", BRANDED)
        (self.root / ".git" / "index.lock").write_bytes(b"")

    def test_a_stale_index_lock_does_not_fail_the_job_before_checkout(self) -> None:
        env = {**os.environ, "RUNNER_TEMP": str(self.tmp)}
        done = subprocess.run([shutil.which("bash"), "--noprofile", "--norc", "-eo", "pipefail",
                               str(self.tmp / "step.sh")], cwd=self.root, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", check=False)
        self.assertEqual(done.returncode, 0,
                         "the clear step fails on a stale .git/index.lock, which actions/checkout would have "
                         f"removed itself: {done.stderr.strip()}")
        hidden = [line for line in git(self.root, "ls-files", "-v").stdout.splitlines() if line.startswith("S ")]
        self.assertEqual(hidden, [], "the skip-worktree bits survive, so the checkout keeps the branded file")


if __name__ == "__main__":
    unittest.main()
