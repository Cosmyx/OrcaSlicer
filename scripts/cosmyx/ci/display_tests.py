"""Keep the Catch2 tests that need a display off a macOS runner without one.

    display_tests.py prepare --test-dir build/arm64/tests [--sources tests]

Upstream marks every Catch2 test that opens a window with the same guard:
`SKIP("This test needs a display (for example, xvfb-run).")`, taken on Linux
when neither DISPLAY nor WAYLAND_DISPLAY is set. On macOS the guard is never
taken, because upstream's runners always have a screen. A macOS runner without
one (a self-hosted Mac without a monitor or a logged-in session) has no
NSScreen, and AppKit stops those tests with SIGTRAP ("Array index out of
range"). `prepare` gives them the same fate as on a Linux runner without a
display: on such a Mac it lists them in the test folder's CTestCustom.cmake
(CTEST_CUSTOM_TESTS_IGNORE), so `scripts/run_unit_tests.sh` does not run them,
and names each one in a warning and in the job summary. Every other test runs.

The set is read from the test sources, so a test upstream adds with that
guard is covered without a change here. With a screen, or on another OS,
`prepare` only removes a file it wrote before (the self-hosted runner keeps
its build folder between runs). A headless Mac whose sources carry no guard
at all is an error: upstream changed its marker and this script must follow.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import EXIT_OK, CosmyxCIError, annotate, run_main, write_summary  # noqa: E402
from utf8_stdio import use_utf8_stdio  # noqa: E402

Runner = Callable[..., subprocess.CompletedProcess]

CUSTOM_FILE = "CTestCustom.cmake"
# First line of the file this script writes; a file without it is never touched.
HEADER = "# Written by scripts/cosmyx/ci/display_tests.py: tests that need a display, on a runner without one."
SOURCE_SUFFIXES = (".cpp", ".cc", ".cxx")
# A test case starts at the beginning of a line; its body runs to the next one.
CASE_START = re.compile(r"(?m)^[ \t]*(?:TEST_CASE|TEST_CASE_METHOD|SCENARIO|TEMPLATE_TEST_CASE)\s*\(")
STRING = r'"(?:[^"\\\n]|\\.)*"'
CASE_NAME = re.compile(r"\(\s*(?:[A-Za-z_][\w:<>, ]*,\s*)?((?:" + STRING + r"\s*)+)")
DISPLAY_GUARD = re.compile(r'SKIP\s*\(\s*"[^"\n]*\bneeds a display\b')
# The screens AppKit gives a process started like the tests (JavaScript for Automation).
SCREEN_PROBE = ["osascript", "-l", "JavaScript", "-e", 'ObjC.import("AppKit"); $.NSScreen.screens.count']


def _decode(literals: str) -> str:
    """The text of adjacent C++ string literals, simple escapes undone."""
    parts = re.findall(STRING, literals)
    return "".join(re.sub(r"\\(.)", r"\1", part[1:-1]) for part in parts)


def guarded_in(text: str) -> list[str]:
    """Names of the test cases of one source whose body has the display guard."""
    names = []
    starts = [m.start() for m in CASE_START.finditer(text)] + [len(text)]
    for begin, end in zip(starts, starts[1:]):
        block = text[begin:end]
        match = CASE_NAME.search(block)
        if match and DISPLAY_GUARD.search(block):
            names.append(_decode(match.group(1)))
    return names


def display_tests(sources: Path) -> list[str]:
    """Every display-guarded test case under the sources, sorted, once each."""
    found: set[str] = set()
    for path in sorted(sources.rglob("*")):
        if path.suffix in SOURCE_SUFFIXES and path.is_file():
            found.update(guarded_in(path.read_text(encoding="utf-8", errors="replace")))
    return sorted(found)


def screen_count(run: Runner = subprocess.run) -> int | None:
    """Screens AppKit reports here; None when the probe cannot tell."""
    try:
        done = run(SCREEN_PROBE, capture_output=True, text=True, encoding="utf-8", errors="replace",
                   check=False, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (done.stdout or "").strip()
    return int(text) if done.returncode == 0 and text.isdigit() else None


def _bracket(text: str) -> str:
    """A CMake bracket argument holding text as is."""
    level = 1
    while f"]{'=' * level}]" in text:
        level += 1
    return f"[{'=' * level}[{text}]{'=' * level}]"


def custom_file(names: Sequence[str]) -> str:
    lines = [HEADER, "list(APPEND CTEST_CUSTOM_TESTS_IGNORE"]
    lines += [f"  {_bracket(name)}" for name in names]
    return "\n".join(lines + [")"]) + "\n"


def remove_ours(test_dir: Path) -> bool:
    target = test_dir / CUSTOM_FILE
    if not target.is_file():
        return False
    with target.open(encoding="utf-8", errors="replace") as handle:
        if handle.readline().rstrip("\n") != HEADER:
            return False
    target.unlink()
    return True


def prepare(test_dir: Path, sources: Path, platform: str = sys.platform,
            run: Runner = subprocess.run) -> list[str]:
    """Write or remove the ignore list; returns the tests it keeps off."""
    if not test_dir.is_dir():
        raise CosmyxCIError(f"{test_dir} is not a built test folder")
    screens = screen_count(run) if platform == "darwin" else None
    if platform != "darwin" or screens:
        remove_ours(test_dir)
        return []
    names = display_tests(sources)
    if not names:
        raise CosmyxCIError(f"this Mac has no screen, and no test under {sources} carries upstream's "
                            "'needs a display' guard any more: update display_tests.py to upstream's new marker")
    target = test_dir / CUSTOM_FILE
    if target.is_file() and not remove_ours(test_dir):
        raise CosmyxCIError(f"{target} exists and was not written by display_tests.py: not overwritten")
    target.write_text(custom_file(names), encoding="utf-8", newline="\n")
    why = "no screen" if screens == 0 else "no screen could be read"
    annotate("warning", f"{len(names)} Catch2 tests that need a display are not run: this Mac has {why} "
                        "(upstream skips them the same way on a Linux runner without a display).")
    write_summary("\n".join([f"### Catch2 tests not run on this Mac ({why})", ""]
                            + [f"- {name}" for name in names]))
    return names


def main(argv: Sequence[str] | None = None, run: Runner = subprocess.run, platform: str = sys.platform) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare", help="write or remove the display-test ignore list of a built test folder")
    p.add_argument("--test-dir", required=True, help="built tests folder ctest runs (e.g. build/arm64/tests)")
    p.add_argument("--sources", default="tests", help="Catch2 sources to read the guard from")
    args = parser.parse_args(argv)

    def body() -> int:
        prepare(Path(args.test_dir), Path(args.sources), platform, run)
        return EXIT_OK
    return run_main(body)


if __name__ == "__main__":
    use_utf8_stdio()
    sys.exit(main())
