"""A reused runner workspace starts every build from the committed tree (decision 0256).

prepare hides its edits with git's skip-worktree bit, and a self-hosted runner
keeps its workspace from one run to the next. Two layers undo that:

- every job that may run on such a runner clears the bits before
  actions/checkout (the "Clear the skip-worktree bits of an earlier run" step),
  so the checkout's reset and clean restore the tree and never stop on
  "not uptodate";
- prepare.py itself clears them and checks the files out of HEAD before its
  first edit.

The breaker tests (test_prepare_reused_workspace_breaker.py) reproduce the two
failures; these tests pin the details: every such job, file names with spaces
and glob characters, a fresh workspace, a git failure, and the translations
copied over the restored tree (decision 0258).
"""

from __future__ import annotations

import importlib.util
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
ROOT = CI_DIR.parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
PREPARE = ROOT / ".github" / "actions" / "prepare" / "prepare.py"
MARK = " # Cosmyx"
STEP_NAME = "Clear the skip-worktree bits of an earlier run"

try:
    import yaml
except ImportError:  # pragma: no cover - depends on the interpreter
    yaml = None

# The jobs whose runner may be the self-hosted Mac (COSMYX_MACOS_RUNNER), and
# so may find an earlier run's workspace: the app and deps builds, and the
# artifact checks (their steps are one YAML anchor shared by the three OS).
JOBS = (("build-app.yml", "build_orca"), ("build-deps.yml", "build_deps"), ("build.yml", "checks-linux"),
        ("build.yml", "checks-windows"), ("build.yml", "checks-macos"))

# Names git and the shell must keep intact: spaces, glob characters, non-ASCII.
HIDDEN = ("resources/images/logo.svg", "localization/i18n/ca/OrcaSlicer_ca.po", "resources/with space/a [1]*.txt",
          "resources/Δ/é.txt")


def require_yaml() -> None:
    if yaml is None:
        if os.environ.get("COSMYX_REQUIRE_YAML", "").strip() == "1":
            raise AssertionError("PyYAML is required (COSMYX_REQUIRE_YAML=1) but is not installed")
        raise unittest.SkipTest("PyYAML is not installed; the Linux tests job runs these with it")


def job_steps(workflow: str, job: str) -> list[dict]:
    require_yaml()
    return yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))["jobs"][job]["steps"]


def clear_script() -> str:
    """The run script of the clear step of build_orca, its markers removed."""
    step = next(step for step in job_steps("build-app.yml", "build_orca") if step.get("name") == STEP_NAME)
    return "\n".join(line[:-len(MARK)] if line.endswith(MARK) else line for line in step["run"].split("\n"))


def git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    return subprocess.run(["git", "-C", str(root), *args], env=env, check=check, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")


def hidden(root: Path) -> list[str]:
    listing = subprocess.run(["git", "-C", str(root), "ls-files", "-v", "-z"], stdout=subprocess.PIPE,
                             check=True).stdout
    return sorted(entry[2:].decode("utf-8") for entry in listing.split(b"\0") if entry.startswith(b"S "))


class ClearStepWiringTest(unittest.TestCase):
    def test_every_job_clears_the_bits_first(self) -> None:
        script = clear_script()
        for workflow, job in JOBS:
            with self.subTest(workflow=workflow, job=job):
                steps = job_steps(workflow, job)
                self.assertEqual(steps[0].get("name"), STEP_NAME)
                self.assertTrue(str(steps[1].get("uses", "")).startswith("actions/checkout@"))
                self.assertEqual(steps[0]["shell"], "bash")
                self.assertNotIn("if", steps[0])
                run = "\n".join(line[:-len(MARK)] if line.endswith(MARK) else line
                                for line in steps[0]["run"].split("\n"))
                self.assertEqual(run, script, "the clear step drifted from build_orca's")

    def test_takes_no_expression_and_reads_nul_separated_names(self) -> None:
        script = clear_script()
        self.assertNotIn("${{", script)
        self.assertIn("git ls-files -v -z", script)
        self.assertIn("git update-index --no-skip-worktree -z --stdin", script)


@unittest.skipIf(shutil.which("git") is None or shutil.which("bash") is None, "git and bash are needed")
class ClearStepRunTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "work space"
        self.root.mkdir()
        (self.tmp / "step.sh").write_bytes(clear_script().encode("utf-8"))

    def run_step(self) -> subprocess.CompletedProcess:
        env = {**os.environ, "RUNNER_TEMP": str(self.tmp)}
        return subprocess.run([shutil.which("bash"), "--noprofile", "--norc", "-eo", "pipefail",
                               str(self.tmp / "step.sh")], cwd=self.root, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", check=False)

    def test_a_fresh_workspace_is_left_alone(self) -> None:
        done = self.run_step()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_the_next_checkout_restores_the_committed_tree(self) -> None:
        git(self.root, "init", "-q")
        git(self.root, "config", "core.autocrlf", "false")
        git(self.root, "config", "core.quotepath", "false")
        for relative in HIDDEN:
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("committed\n", encoding="utf-8", newline="\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        # The next commit changes a file the earlier run hid.
        (self.root / HIDDEN[0]).write_text("next\n", encoding="utf-8", newline="\n")
        git(self.root, "commit", "-q", "-am", "next")
        nxt = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "checkout", "-q", "--detach", "HEAD~1")
        # What an earlier prepare left: edited and deleted files, hidden.
        (self.root / HIDDEN[0]).write_text("branded\n", encoding="utf-8", newline="\n")
        for relative in HIDDEN[1:]:
            (self.root / relative).unlink()
        git(self.root, "update-index", "--skip-worktree", "--", *HIDDEN)
        self.assertEqual(hidden(self.root), sorted(HIDDEN))

        done = self.run_step()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(hidden(self.root), [])
        # actions/checkout on the kept workspace.
        git(self.root, "clean", "-ffdx")
        git(self.root, "reset", "--hard", "-q", "HEAD")
        checkout = git(self.root, "checkout", "-q", "--force", nxt, check=False)
        self.assertEqual(checkout.returncode, 0, checkout.stderr)
        self.assertEqual((self.root / HIDDEN[0]).read_text(encoding="utf-8"), "next\n")
        for relative in HIDDEN[1:]:
            self.assertEqual((self.root / relative).read_text(encoding="utf-8"), "committed\n", relative)

    def test_a_failing_update_index_is_a_warning_not_a_failed_job(self) -> None:
        git(self.root, "init", "-q")
        (self.root / "a.txt").write_text("a\n", encoding="utf-8", newline="\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        git(self.root, "update-index", "--skip-worktree", "a.txt")
        # A git that lists the index but cannot write it, whatever the cause.
        shim_dir = self.tmp / "shim"
        shim_dir.mkdir()
        shim = shim_dir / "git"
        real = Path(shutil.which("git")).as_posix()
        shim.write_bytes(('#!/usr/bin/env bash\n'
                          'if [ "$1" = update-index ]; then cat >/dev/null; echo "fatal: cannot write" >&2; exit 128; fi\n'
                          f'exec "{real}" "$@"\n').encode("utf-8"))
        shim.chmod(0o755)
        env = {**os.environ, "RUNNER_TEMP": str(self.tmp),
               "PATH": str(shim_dir) + os.pathsep + os.environ.get("PATH", "")}
        done = subprocess.run([shutil.which("bash"), "--noprofile", "--norc", "-eo", "pipefail",
                               str(self.tmp / "step.sh")], cwd=self.root, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("::warning::git cannot clear the skip-worktree bits", done.stdout)

    def test_a_stale_index_lock_is_removed_and_the_bits_cleared(self) -> None:
        git(self.root, "init", "-q")
        (self.root / "a.txt").write_text("a\n", encoding="utf-8", newline="\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        git(self.root, "update-index", "--skip-worktree", "a.txt")
        (self.root / ".git" / "index.lock").write_bytes(b"")
        done = self.run_step()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("::warning::", done.stdout)
        self.assertFalse((self.root / ".git" / "index.lock").exists())
        self.assertEqual(hidden(self.root), [])

    def test_a_lock_that_cannot_be_removed_is_a_warning_not_a_failed_job(self) -> None:
        # The step must never fail the job before actions/checkout. Under the
        # runner's `bash -eo pipefail`, a failing `rm` (a .git folder the runner
        # user cannot write, or a lock another process holds open on Windows)
        # stops the step at once with no warning.
        git(self.root, "init", "-q")
        (self.root / "a.txt").write_text("a\n", encoding="utf-8", newline="\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        (self.root / ".git" / "index.lock").write_bytes(b"")
        shim_dir = self.tmp / "shim"
        shim_dir.mkdir()
        shim = shim_dir / "rm"
        shim.write_bytes(b'#!/usr/bin/env bash\necho "rm: .git/index.lock: Permission denied" >&2\nexit 1\n')
        shim.chmod(0o755)
        env = {**os.environ, "RUNNER_TEMP": str(self.tmp),
               "PATH": str(shim_dir) + os.pathsep + os.environ.get("PATH", "")}
        done = subprocess.run([shutil.which("bash"), "--noprofile", "--norc", "-eo", "pipefail",
                               str(self.tmp / "step.sh")], cwd=self.root, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("::warning::", done.stdout)


def load_prepare():
    spec = importlib.util.spec_from_file_location("cosmyx_prepare_reused", PREPARE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prepare = load_prepare()


@unittest.skipIf(shutil.which("git") is None, "git is not installed")
class PrepareRestoreTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "work space"
        self.root.mkdir()

    def test_no_repository_is_nothing_to_do(self) -> None:
        self.assertEqual(prepare.restore_committed_tree(self.root), 0)

    def test_names_with_spaces_and_glob_characters_are_restored_exactly(self) -> None:
        git(self.root, "init", "-q")
        git(self.root, "config", "core.autocrlf", "false")
        for relative in (*HIDDEN, "resources/with space/a 1x.txt"):
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("committed\n", encoding="utf-8", newline="\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        for relative in HIDDEN:
            (self.root / relative).unlink()
        # Not hidden: an edit git shows, which prepare must leave alone (the glob
        # `a [1]*.txt` would match it if names were read as patterns).
        (self.root / "resources/with space/a 1x.txt").write_text("local\n", encoding="utf-8", newline="\n")
        git(self.root, "update-index", "--skip-worktree", "--", *HIDDEN)

        self.assertEqual(prepare.restore_committed_tree(self.root), len(HIDDEN))
        self.assertEqual(hidden(self.root), [])
        for relative in HIDDEN:
            self.assertEqual((self.root / relative).read_text(encoding="utf-8"), "committed\n", relative)
        self.assertEqual((self.root / "resources/with space/a 1x.txt").read_text(encoding="utf-8"), "local\n")

    def test_the_translations_are_copied_over_the_restored_tree(self) -> None:
        # Decision 0258: an earlier run copied Cosmyx catalogues in and hid them. The
        # next run restores them from HEAD first, then copies its own build: a
        # language the new build no longer lists goes back to Orca's file.
        git(self.root, "init", "-q")
        git(self.root, "config", "core.autocrlf", "false")
        orca = {code: self.root / "localization" / "i18n" / code / f"OrcaSlicer_{code}.po" for code in ("fr", "ca")}
        for code, path in orca.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"# orca {code}\n", encoding="utf-8", newline="\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        for code, path in orca.items():
            path.write_text(f"# earlier run {code}\n", encoding="utf-8", newline="\n")
        git(self.root, "update-index", "--skip-worktree", "--",
            *(path.relative_to(self.root).as_posix() for path in orca.values()))
        built = Path(tempfile.mkdtemp(dir=self.root.parent))
        (built / "fr").mkdir()
        (built / "fr" / "OrcaSlicer_fr.po").write_text("# this run fr\n", encoding="utf-8", newline="\n")
        (built / "trad.json").write_text('{"languages": ["fr"]}', encoding="utf-8")
        env = {key: value for key, value in os.environ.items()
               if key not in ("GITHUB_ENV", "GITHUB_STEP_SUMMARY", "COSMYX_BRAND_MODE")}
        with mock.patch.dict(os.environ, env, clear=True), redirect_stdout(io.StringIO()):
            code = prepare.main(["--mode", "dev", "--root", str(self.root), "--trad-dir", str(built)])
        self.assertEqual(code, 0)
        self.assertEqual(hidden(self.root), [])
        self.assertEqual(orca["fr"].read_text(encoding="utf-8"), "# this run fr\n")
        self.assertEqual(orca["ca"].read_text(encoding="utf-8"), "# orca ca\n")

    def test_a_git_failure_is_an_error_not_a_traceback(self) -> None:
        (self.root / ".git").write_text("gitdir: nowhere\n", encoding="utf-8")
        env = {key: value for key, value in os.environ.items() if key not in ("GITHUB_ENV", "GITHUB_STEP_SUMMARY")}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), redirect_stdout(out):
            code = prepare.main(["--mode", "dev", "--root", str(self.root)])
        self.assertEqual(code, 1)
        self.assertIn("::error::git ls-files failed while restoring the files an earlier run hid", out.getvalue())


if __name__ == "__main__":
    unittest.main()
