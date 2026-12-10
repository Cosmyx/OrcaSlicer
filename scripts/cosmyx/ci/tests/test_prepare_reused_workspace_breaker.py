"""Breaker tests of decision 0256: prepare on a reused workspace.

`prepare` ends with `worktree_clean.py hide`, which sets git's skip-worktree
bit on every file the build-time edits changed or deleted (the graft, the
branding and, since decision 0256, `languages.py drop`). A self-hosted runner
(the Mac of COSMYX_MACOS_RUNNER) keeps its workspace from one run to the next,
and nothing clears those bits:

- `actions/checkout` on the kept workspace runs `git clean -ffdx`,
  `git reset --hard HEAD`, then `git checkout --force <sha>`. None of them
  touches a skip-worktree file, so the next build starts from the previous
  run's branded files and without the catalogues it dropped, whatever the
  next branch's language table offers.
- When the next commit changes one of those files, `git checkout --force`
  stops with "Entry '<file>' not uptodate. Cannot merge." (exit 128), so the
  build fails at its checkout.

Each test reproduces one of these; it fails until the code is fixed.
"""

from __future__ import annotations

import importlib.util
import io
import os
import shutil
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
APP = REPO_ROOT / ".github" / "workflows" / "build-app.yml"

try:
    import yaml
except ImportError:  # pragma: no cover - depends on the interpreter
    yaml = None

DROPPED = "localization/i18n/ca/OrcaSlicer_ca.po"
BRANDED = "resources/images/logo.svg"


def load_prepare():
    spec = importlib.util.spec_from_file_location("cosmyx_prepare_reused_breaker", PREPARE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prepare = load_prepare()


def git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    return subprocess.run(["git", "-C", str(root), *args], env=env, check=check,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")


@unittest.skipIf(shutil.which("git") is None, "git is not installed")
class ReusedWorkspaceBreakerTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "work space"
        self.root.mkdir()
        git(self.root, "init", "-q")
        git(self.root, "config", "core.autocrlf", "false")
        for relative, text in ((DROPPED, "msgid \"\"\nmsgstr \"\"\n"), (BRANDED, "<svg>orca</svg>\n")):
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        # What an earlier prepare run leaves in the workspace: the branding
        # rewrote a tracked file, `languages.py drop` deleted a catalogue, and
        # `worktree_clean.py hide` marked both skip-worktree.
        (self.root / BRANDED).write_text("<svg>cosmyx</svg>\n", encoding="utf-8", newline="\n")
        (self.root / DROPPED).unlink()
        git(self.root, "update-index", "--skip-worktree", BRANDED, DROPPED)
        # The checkout of the next run on the kept workspace.
        git(self.root, "clean", "-ffdx")
        git(self.root, "reset", "--hard", "-q", "HEAD")
        git(self.root, "checkout", "-q", "--force", "HEAD")

    def test_prepare_starts_from_the_committed_tree(self) -> None:
        # Precondition: the leftovers survive the checkout sequence.
        self.assertFalse((self.root / DROPPED).exists())
        env = {key: value for key, value in os.environ.items()
               if key not in ("GITHUB_ENV", "GITHUB_STEP_SUMMARY", "COSMYX_BRAND_MODE")}
        with mock.patch.dict(os.environ, env, clear=True), redirect_stdout(io.StringIO()):
            # The branch carries no feature script: every edit is skipped, so
            # whatever is on disk afterwards came from the workspace.
            prepare.prepare(self.root, "dev", python=sys.executable)
        hidden = [line for line in git(self.root, "ls-files", "-v").stdout.splitlines() if line.startswith("S ")]
        self.assertEqual(hidden, [], "skip-worktree bits of an earlier run are still set")
        self.assertTrue((self.root / DROPPED).is_file(),
                        f"{DROPPED}, dropped by an earlier run, is still missing from the build")
        self.assertEqual((self.root / BRANDED).read_text(encoding="utf-8"), "<svg>orca</svg>\n",
                         f"{BRANDED} still holds the earlier run's branding")

    def test_build_job_clears_the_leftovers_before_its_checkout(self) -> None:
        # The next commit changes a file the earlier run hid: the checkout
        # itself fails, before prepare can do anything.
        work = Path(tempfile.mkdtemp(dir=self.root.parent))
        git(self.root, "worktree", "add", "-q", "--detach", str(work), "HEAD")
        (work / BRANDED).write_text("<svg>orca v2</svg>\n", encoding="utf-8", newline="\n")
        git(work, "commit", "-q", "-am", "upstream changes the logo")
        nxt = git(work, "rev-parse", "HEAD").stdout.strip()
        reproduced = git(self.root, "checkout", "--force", nxt, check=False)
        self.assertNotEqual(reproduced.returncode, 0, "git no longer refuses this checkout: revisit this test")
        if yaml is None:
            if os.environ.get("COSMYX_REQUIRE_YAML", "").strip() == "1":
                raise AssertionError("PyYAML is required (COSMYX_REQUIRE_YAML=1) but is not installed")
            self.skipTest("PyYAML is not installed; the Linux tests job runs this with it")
        steps = yaml.safe_load(APP.read_text(encoding="utf-8"))["jobs"]["build_orca"]["steps"]
        checkout = next(i for i, step in enumerate(steps) if str(step.get("uses", "")).startswith("actions/checkout"))
        clears = [step for step in steps[:checkout] if "skip-worktree" in str(step.get("run", ""))]
        self.assertTrue(clears, "build_orca runs prepare (which hides edits with skip-worktree) on a runner that may "
                                "keep its workspace, but clears no skip-worktree bit before actions/checkout: "
                                f"{reproduced.stderr.strip()}")


if __name__ == "__main__":
    unittest.main()
