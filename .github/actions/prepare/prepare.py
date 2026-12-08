"""Apply the Cosmyx build-time edits to the checked-out tree (prepare action).

    python3 .github/actions/prepare/prepare.py [--mode dev|release] [--root DIR]

The edits belong to feature branches, not to the CI (decision 0243): the
translation graft (scripts/cosmyx/i18n_graft.py), the branding engine
(scripts/cosmyx/branding/cli.py) and the helper that hides the edited files
from `git diff` (scripts/cosmyx/worktree_clean.py). Each one runs as a
program, never imported, and only when the built branch carries it: a dev
build of a branch without it skips that step with a notice; a release build
fails and names the missing file, so a release never ships unbranded.

Before the edits, the fast tests of those scripts run (COSMYX_TEST_PROFILE=
prepare), each file only when the branch has it. The hide step runs last so it
covers every edit. Exit 0 when everything ran or was skipped, 1 otherwise.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Callable, Sequence

CI_DIR = Path(__file__).resolve().parents[3] / "scripts" / "cosmyx" / "ci"
sys.path.insert(0, str(CI_DIR))

from common import EXIT_OK, CosmyxCIError, annotate, run_main, write_summary  # noqa: E402

MODES = ("dev", "release")
TESTS_DIR = "scripts/cosmyx/tests"
# Test files of the edit scripts, run before the edits (glob patterns).
TEST_PATTERNS = ("test_i18n_graft.py", "test_worktree_clean.py", "test_branding_*.py")
# The edits, in order: (name, script, arguments). Hide stays last.
EDITS = (
    ("Graft the Cosmyx translations", "scripts/cosmyx/i18n_graft.py", ()),
    ("Apply the Cosmyx branding", "scripts/cosmyx/branding/cli.py", ("apply", "--ci")),
    ("Hide the build-time edits from git diff", "scripts/cosmyx/worktree_clean.py", ("hide",)),
)

Runner = Callable[..., subprocess.CompletedProcess]


def missing(relative: str, mode: str) -> None:
    """A feature script this branch lacks: skipped in dev, refused in release."""
    if mode == "release":
        raise CosmyxCIError(f"{relative} is not on this branch, and a release build needs it: build a branch "
                            "that carries it (the integration branch).")
    annotate("notice", f"Skipped: {relative} is not on this branch")
    write_summary(f"Skipped: {relative} is not on this branch")


def run_tests(root: Path, python: str, run: Runner) -> None:
    tests = root / Path(*TESTS_DIR.split("/"))
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "COSMYX_TEST_PROFILE": "prepare"}
    for pattern in TEST_PATTERNS:
        if not tests.is_dir() or not any(tests.glob(pattern)):
            continue
        done = run([python, "-m", "unittest", "discover", "-s", str(tests), "-p", pattern, "-t", str(tests)],
                   cwd=root, env=env, check=False)
        if done.returncode != 0:
            raise CosmyxCIError(f"The tests {TESTS_DIR}/{pattern} failed: the build-time edits were not applied.")


def prepare(root: Path, mode: str, python: str = sys.executable, run: Runner = subprocess.run) -> int:
    run_tests(root, python, run)
    applied = []
    for title, relative, arguments in EDITS:
        script = root / Path(*relative.split("/"))
        if not script.is_file():
            missing(relative, mode)
            continue
        print(f"{title}: {relative}", flush=True)
        done = run([python, str(script), *arguments], cwd=root,
                   env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, check=False)
        if done.returncode != 0:
            raise CosmyxCIError(f"{title} failed ({relative} exit {done.returncode}); see the log above.")
        applied.append(title)
    write_summary("### Prepare: Cosmyx build-time edits\n\n"
                  + ("\n".join(f"- {title}" for title in applied) if applied else "Nothing applied.") + "\n")
    return EXIT_OK


def main(argv: Sequence[str] | None = None, run: Runner = subprocess.run) -> int:
    parser = argparse.ArgumentParser(prog="prepare.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("--mode", choices=MODES, default="dev")
    parser.add_argument("--root", type=Path, default=CI_DIR.parents[2])
    args = parser.parse_args(argv)
    python = os.environ.get("COSMYX_PYTHON") or sys.executable
    return run_main(lambda: prepare(args.root.resolve(), args.mode, python, run))


if __name__ == "__main__":
    sys.exit(main())
