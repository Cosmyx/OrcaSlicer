"""Apply the Cosmyx build-time edits to the checked-out tree (prepare action).

    python3 .github/actions/prepare/prepare.py [--mode dev|release] [--root DIR]

The edits belong to feature branches, not to the CI (decision 0243): the
languages (scripts/cosmyx/languages.py), the translation graft
(scripts/cosmyx/i18n_graft.py), the branding engine
(scripts/cosmyx/branding/cli.py) and the helper that hides the edited files
from `git diff` (scripts/cosmyx/worktree_clean.py). Each one runs as a
program, never imported, and only when the built branch carries it: a dev
build of a branch without it skips that step with a notice (once per script);
a release build fails at the first missing script, in the order below, and
names it, so a release never ships unbranded or with the wrong languages.

Order (decision 0256): the fast tests of those scripts (COSMYX_TEST_PROFILE=
prepare, each file only when the branch has it), then languages install, graft,
branding apply, languages drop, and hide last so it covers every edit.

The branding mode is chosen before the tests and exported as COSMYX_BRAND_MODE
(to the scripts run here and, through GITHUB_ENV, to the later steps): always
`strict` in release mode; in dev mode what `branding/cli.py mode` prints, and
left as it is when the branch has no branding engine.

Exit 0 when everything ran or was skipped, 1 otherwise.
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
TEST_PATTERNS = ("test_i18n_graft.py", "test_worktree_clean.py", "test_branding_*.py", "test_languages.py")
LANGUAGES = "scripts/cosmyx/languages.py"
BRANDING = "scripts/cosmyx/branding/cli.py"
# The edits, in order: (name, script, arguments). Languages install comes first, so the
# graft finds the catalogues it adds; drop comes after the graft and the branding; hide
# stays last.
EDITS = (
    ("Install the Cosmyx languages", LANGUAGES, ("install",)),
    ("Graft the Cosmyx translations", "scripts/cosmyx/i18n_graft.py", ()),
    ("Apply the Cosmyx branding", BRANDING, ("apply", "--ci")),
    ("Drop the languages Cosmyx does not offer", LANGUAGES, ("drop",)),
    ("Hide the build-time edits from git diff", "scripts/cosmyx/worktree_clean.py", ("hide",)),
)
BRAND_MODE_ENV = "COSMYX_BRAND_MODE"
BRAND_MODES = ("strict", "tolerant")
# `cli.py mode` only reads the branch's branding tables: a minute is plenty, and a
# hung engine must not hold the runner until the job's own timeout.
MODE_TIMEOUT_SECONDS = 60

Runner = Callable[..., subprocess.CompletedProcess]


def missing(relative: str, mode: str) -> None:
    """A feature script this branch lacks: skipped in dev, refused in release."""
    if mode == "release":
        raise CosmyxCIError(f"{relative} is not on this branch, and a release build needs it: build a branch "
                            "that carries it (the integration branch).")
    annotate("notice", f"Skipped: {relative} is not on this branch")
    write_summary(f"Skipped: {relative} is not on this branch")


def brand_mode(root: Path, mode: str, python: str, run: Runner) -> str | None:
    """The branding mode to export: strict for a release, else the engine's choice (None: no engine)."""
    if mode == "release":
        return "strict"
    script = root / Path(*BRANDING.split("/"))
    if not script.is_file():
        return None
    # errors="replace": a log line in another code page (a Windows runner's ANSI
    # output) must not crash the decoding; only the last line, the mode, matters,
    # and the check below still refuses anything that is not a known mode.
    try:
        done = run([python, str(script), "mode"], cwd=root, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                   check=False, stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                   timeout=MODE_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        raise CosmyxCIError(f"{BRANDING} mode did not finish within {MODE_TIMEOUT_SECONDS} seconds: the branding "
                            "mode cannot be chosen.") from None
    lines = [line.strip() for line in (done.stdout or "").splitlines() if line.strip()]
    value = lines[-1] if lines else ""
    if done.returncode != 0 or value not in BRAND_MODES:
        raise CosmyxCIError(f"{BRANDING} mode printed {value!r} (exit {done.returncode}), not one of "
                            f"{', '.join(BRAND_MODES)}: the branding mode cannot be chosen.")
    return value


def export_env(name: str, value: str) -> None:
    """Set a variable for the scripts run here and, in GitHub Actions, for the later steps of the job."""
    os.environ[name] = value
    target = os.environ.get("GITHUB_ENV")
    if target:
        try:
            with open(target, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(f"{name}={value}\n")
        except OSError as error:
            raise CosmyxCIError(f"Cannot write {name} to GITHUB_ENV ({target}): {error}. The later steps of the "
                                "job would not see it.") from error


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
    chosen = brand_mode(root, mode, python, run)
    if chosen:
        print(f"Cosmyx branding mode: {chosen}", flush=True)
        export_env(BRAND_MODE_ENV, chosen)
    run_tests(root, python, run)
    applied = []
    skipped: set[str] = set()
    for title, relative, arguments in EDITS:
        script = root / Path(*relative.split("/"))
        if not script.is_file():
            if relative not in skipped:
                missing(relative, mode)
                skipped.add(relative)
            continue
        print(f"{title}: {relative}", flush=True)
        done = run([python, str(script), *arguments], cwd=root,
                   env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, check=False)
        if done.returncode != 0:
            raise CosmyxCIError(f"{title} failed ({relative} exit {done.returncode}); see the log above.")
        applied.append(title)
    write_summary("### Prepare: Cosmyx build-time edits\n\n"
                  + ("\n".join(f"- {title}" for title in applied) if applied else "Nothing applied.") + "\n"
                  + (f"\nBranding mode: {chosen}\n" if chosen else ""))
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
