"""Apply the Cosmyx build-time edits to the checked-out tree (prepare action).

    python3 .github/actions/prepare/prepare.py [--mode dev|release] [--root DIR] [--trad-dir DIR]
    python3 .github/actions/prepare/prepare.py [--mode dev|release] [--root DIR] --trad-out DIR
    python3 .github/actions/prepare/prepare.py [--mode dev|release] [--root DIR] --only-brand-mode

The edits belong to feature branches, not to the CI (decision 0243): the
translation build (scripts/cosmyx/trad.py), the branding engine
(scripts/cosmyx/branding/cli.py) and the helper that hides the edited files
from `git diff` (scripts/cosmyx/worktree_clean.py). Each one runs as a
program, never imported, and only when the built branch carries it: a dev
build of a branch without it skips that step with a notice (once per script);
a release build fails at the first missing script, in the order below, and
names it, so a release never ships unbranded or without its translations.

Translations (decision 0258): the Cosmyx translations are built once per run,
on Linux, in the plan job of build.yml, and every build leg copies the result.
`--trad-out DIR` is the plan job's half: it runs `trad.py check` then
`trad.py build --out DIR`, which writes `DIR/<lang>/OrcaSlicer_<lang>.po` for
every language with Cosmyx entries and `DIR/trad.json` (`{"languages": [...]}`).
Without trad.py it writes an empty `trad.json` in dev mode and fails in
release mode. `--trad-dir DIR` is the legs' half: it copies the .po files of
every language listed in `DIR/trad.json` into `localization/i18n/<lang>/`
(a language Orca lacks gets its folder), where Orca's own run_gettext compiles
them. Languages Cosmyx lacks are left as they are.

Order (decision 0256): the committed tree is restored first, then the fast
tests of the edit scripts (COSMYX_TEST_PROFILE=prepare, each file only when the
branch has it), then the translations are copied in, then branding apply, and
hide last so it covers every edit.

Restoring the committed tree: a self-hosted runner keeps its workspace from one
run to the next, and `hide` leaves git's skip-worktree bit on every file an
earlier run edited or deleted. actions/checkout's reset and clean leave those
files alone, so before its first edit prepare clears every skip-worktree bit and
checks the files out of HEAD. This is done here, not by worktree_clean.py: that
script belongs to the feature branches and may be absent.

The branding mode is chosen before the tests and exported as COSMYX_BRAND_MODE
(to the scripts run here and, through GITHUB_ENV, to the later steps): always
`strict` in release mode; in dev mode what `branding/cli.py mode` prints, and
left as it is when the branch has no branding engine. `--only-brand-mode`
chooses and exports the mode and does nothing else: the shared tests action
uses it (through the `brand-mode` recipe), so the feature tests see the same
mode as the build.

Exit 0 when everything ran or was skipped, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Sequence

CI_DIR = Path(__file__).resolve().parents[3] / "scripts" / "cosmyx" / "ci"
sys.path.insert(0, str(CI_DIR))

from common import EXIT_OK, CosmyxCIError, annotate, run_main, write_summary  # noqa: E402

MODES = ("dev", "release")
TESTS_DIR = "scripts/cosmyx/tests"
# Test files of the edit scripts, run before the edits (glob patterns). The translation
# tests (test_trad.py) need gettext: they run in the tests job, not here.
TEST_PATTERNS = ("test_worktree_clean.py", "test_branding_*.py")
BRANDING = "scripts/cosmyx/branding/cli.py"
TRAD = "scripts/cosmyx/trad.py"
TRAD_INDEX = "trad.json"
I18N_DIR = "localization/i18n"
# Orca's language folder codes (`fr`, `pt_BR`); anything else in trad.json is refused,
# so a listed name can never point outside the language folders.
LANGUAGE_RE = re.compile(r"^[a-z]{2,3}(_[A-Z]{2})?$")
# The edits, in order: (name, script, arguments). Hide stays last. The translations are
# copied in before them (copy_translations), from what the plan job built.
EDITS = (
    ("Apply the Cosmyx branding", BRANDING, ("apply", "--ci")),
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


def restore_committed_tree(root: Path) -> int:
    """Clear the skip-worktree bits an earlier run left and check those files out of HEAD.

    Returns the number of files restored. Nothing to do when `root` holds no git
    repository (a test tree) or no file carries the bit."""
    if not (root / ".git").exists():
        return 0

    def git(*args: str, stdin: bytes | None = None) -> bytes:
        # GIT_LITERAL_PATHSPECS: the listing holds exact file names, so a `*`, `?`
        # or `[` in a name never matches another file.
        try:
            done = subprocess.run(["git", "-C", str(root), *args], input=stdin, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, env={**os.environ, "GIT_LITERAL_PATHSPECS": "1"},
                                  check=False)
        except OSError as error:
            raise CosmyxCIError(f"Cannot run git to restore the committed tree: {error}.") from error
        if done.returncode != 0:
            message = done.stderr.decode("utf-8", "replace").strip()
            raise CosmyxCIError(f"git {args[0]} failed while restoring the files an earlier run hid "
                                f"(exit {done.returncode}): {message}")
        return done.stdout

    hidden = [entry[2:] for entry in git("ls-files", "-v", "-z").split(b"\0") if entry.startswith(b"S ")]
    if not hidden:
        return 0
    listing = b"\0".join(hidden) + b"\0"
    git("update-index", "--no-skip-worktree", "-z", "--stdin", stdin=listing)
    git("checkout", "HEAD", "--pathspec-from-file=-", "--pathspec-file-nul", stdin=listing)
    return len(hidden)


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


def choose_brand_mode(root: Path, mode: str, python: str, run: Runner) -> str | None:
    """Choose the branding mode and export it (nothing when the branch has no engine)."""
    chosen = brand_mode(root, mode, python, run)
    if chosen:
        print(f"Cosmyx branding mode: {chosen}", flush=True)
        export_env(BRAND_MODE_ENV, chosen)
    return chosen


def build_translations(root: Path, mode: str, out: Path, python: str, run: Runner) -> list[str]:
    """Plan job: build the Cosmyx catalogues into `out` with trad.py; return the languages built."""
    script = root / Path(*TRAD.split("/"))
    if not script.is_file():
        missing(TRAD, mode)
        out.mkdir(parents=True, exist_ok=True)
        (out / TRAD_INDEX).write_text(json.dumps({"languages": []}) + "\n", encoding="utf-8", newline="\n")
        return []
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    for title, arguments in (("Check the Cosmyx translations", ("check", "--root", str(root))),
                             ("Build the Cosmyx translations", ("build", "--out", str(out), "--root", str(root)))):
        print(f"{title}: {TRAD} {arguments[0]}", flush=True)
        done = run([python, str(script), *arguments], cwd=root, env=env, check=False)
        if done.returncode != 0:
            raise CosmyxCIError(f"{title} failed ({TRAD} exit {done.returncode}); see the log above.")
    languages = read_translation_index(out)
    write_summary("### Cosmyx translations\n\n"
                  + (f"Built: {', '.join(languages)}\n" if languages else "No Cosmyx translation.\n"))
    return languages


def read_translation_index(directory: Path) -> list[str]:
    """The languages listed in `directory/trad.json`, each checked to be a language folder code."""
    index = directory / TRAD_INDEX
    try:
        data = json.loads(index.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise CosmyxCIError(f"Cannot read the Cosmyx translations index {index}: {error}. The plan job writes "
                            "it in every run (cosmyx-trad artifact).") from error
    languages = data.get("languages") if isinstance(data, dict) else None
    if not isinstance(languages, list) or not all(isinstance(code, str) and LANGUAGE_RE.fullmatch(code)
                                                  for code in languages):
        raise CosmyxCIError(f"{index} is not {{\"languages\": [<language code>, ...]}}: {data!r}")
    return languages


def copy_translations(root: Path, trad_dir: Path) -> list[str]:
    """Build leg: copy the catalogues the plan job built into Orca's language folders."""
    languages = read_translation_index(trad_dir)
    for code in languages:
        catalogues = sorted((trad_dir / code).glob("*.po"))
        if not catalogues:
            raise CosmyxCIError(f"{trad_dir / code} holds no .po file, yet {TRAD_INDEX} lists {code}.")
        target = root / Path(*I18N_DIR.split("/")) / code
        target.mkdir(parents=True, exist_ok=True)
        for catalogue in catalogues:
            # Byte copy: the file is already LF and UTF-8, as trad.py wrote it.
            shutil.copyfile(catalogue, target / catalogue.name)
    if languages:
        print(f"Copied the Cosmyx translations into {I18N_DIR}: {', '.join(languages)}", flush=True)
    return languages


def prepare(root: Path, mode: str, python: str = sys.executable, run: Runner = subprocess.run,
            trad_dir: Path | None = None) -> int:
    restored = restore_committed_tree(root)
    if restored:
        print(f"Restored {restored} file(s) an earlier run hid from git (skip-worktree).", flush=True)
    chosen = choose_brand_mode(root, mode, python, run)
    run_tests(root, python, run)
    applied = []
    if trad_dir is not None:
        languages = copy_translations(root, trad_dir)
        applied.append("Copy the Cosmyx translations"
                       + (f" ({', '.join(languages)})" if languages else " (none built)"))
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
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--only-brand-mode", action="store_true",
                        help="choose and export the branding mode, apply no edit")
    action.add_argument("--trad-out", type=Path, metavar="DIR",
                        help="plan job: build the Cosmyx translations into DIR, apply no edit")
    parser.add_argument("--trad-dir", type=Path, metavar="DIR",
                        help="copy the translations the plan job built (DIR) into localization/i18n")
    args = parser.parse_args(argv)
    if args.trad_dir is not None and (args.only_brand_mode or args.trad_out is not None):
        parser.error("--trad-dir applies the edits: it cannot go with --only-brand-mode or --trad-out")
    python = os.environ.get("COSMYX_PYTHON") or sys.executable
    root = args.root.resolve()

    def body() -> int:
        if args.only_brand_mode:
            choose_brand_mode(root, args.mode, python, run)
            return EXIT_OK
        if args.trad_out is not None:
            build_translations(root, args.mode, args.trad_out.resolve(), python, run)
            return EXIT_OK
        trad_dir = args.trad_dir.resolve() if args.trad_dir is not None else None
        return prepare(root, args.mode, python, run, trad_dir)

    return run_main(body)


if __name__ == "__main__":
    sys.exit(main())
