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
guard is covered without a change here. Each test case is parsed with its own
brace-matched body; a guard counts for the case whose body holds it, or, when
it sits in a helper function (or a fixture's constructor), for the cases that
call that helper. A guard whose owner cannot be resolved ignores nothing and is
named in a warning. Each guarded case is then mapped to the name Catch2 gives
it ("Scenario: " prefix, one "<name> - <type>" case per template type) and,
when ctest can list the build's tests (`--show-only=json-v1`), kept only if
ctest registered that exact name.

Only a probe that reports 0 screens keeps tests off: when the probe fails or
is missing, every test runs and a warning says so. With a screen, or on
another OS, `prepare` only removes a file it wrote before (the self-hosted
runner keeps its build folder between runs). A headless Mac whose sources
carry no guard at all is an error: upstream changed its marker and this
script must follow.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import EXIT_OK, CosmyxCIError, annotate, run_main, write_summary  # noqa: E402
from utf8_stdio import use_utf8_stdio  # noqa: E402

Runner = Callable[..., subprocess.CompletedProcess]

CUSTOM_FILE = "CTestCustom.cmake"
# First line of the file this script writes; a file without it is never touched.
HEADER = "# Written by scripts/cosmyx/ci/display_tests.py: tests that need a display, on a runner without one."
SOURCE_SUFFIXES = (".cpp", ".cc", ".cxx", ".h", ".hpp")
STRING = r'"(?:[^"\\\n]|\\.)*"'
# A Catch2 test case macro at the beginning of a line.
CASE_START = re.compile(r"(?m)^[ \t]*([A-Z_]*(?:TEST_CASE|SCENARIO)[A-Z_]*)\s*\(")
# Macro: (index of the name argument, index of the first template type or None, name prefix).
CASE_MACROS = {
    "TEST_CASE": (0, None, ""),
    "TEST_CASE_METHOD": (1, None, ""),
    "SCENARIO": (0, None, "Scenario: "),
    "SCENARIO_METHOD": (1, None, "Scenario: "),
    "TEMPLATE_TEST_CASE": (0, 2, ""),
    "TEMPLATE_TEST_CASE_METHOD": (1, 3, ""),
}
DISPLAY_GUARD = re.compile(r'SKIP\s*\(\s*"[^"\n]*\bneeds a display\b')
IDENTIFIER = re.compile(r"[A-Za-z_]\w*$")
# One word that may follow a function's parameter list before its body.
FUNCTION_SUFFIX = re.compile(r"\s*(?:\b(?:const|noexcept|override|final|volatile)|&&?)\s*\Z")
CONTROL_WORDS = {"if", "for", "while", "switch", "catch", "return", "sizeof", "decltype"}
# The screens AppKit gives a process started like the tests (JavaScript for Automation).
SCREEN_PROBE = ["osascript", "-l", "JavaScript", "-e", 'ObjC.import("AppKit"); $.NSScreen.screens.count']
CTEST_LIST = ["ctest", "--show-only=json-v1"]


def _decode(literals: str) -> str:
    """The text of adjacent C++ string literals, simple escapes undone."""
    parts = re.findall(STRING, literals)
    return "".join(re.sub(r"\\(.)", r"\1", part[1:-1]) for part in parts)


# Comments, raw strings, strings and character literals (a quote after a word
# character is a digit separator, as in 1'000).
NOT_CODE = re.compile(r'//[^\n]*|/\*.*?(?:\*/|\Z)|R"([^(\s"\\]{0,16})\(.*?\)\1"|"(?:[^"\\\n]|\\.)*"?'
                      r"|(?<!\w)'(?:[^'\\\n]|\\.)*'?", re.S)


def _mask(text: str) -> str:
    """text with comments and the inside of literals blanked (newlines kept),
    so brackets and commas count only in code. Same length as text."""
    def blank(match: re.Match) -> str:
        found = match.group(0)
        keep = 1 if found[0] in "\"'R" else 0
        if found[0] == "R":
            keep = 2
        inner = re.sub(r"[^\n]", " ", found[keep:len(found) - (1 if keep and len(found) > keep else 0)])
        return found[:keep] + inner + (found[-1] if keep and len(found) > keep else "")
    return NOT_CODE.sub(blank, text)


def _close_paren(masked: str, at: int) -> int:
    """Index of the parenthesis closing the one at `at`, or -1."""
    depth = 0
    for k in range(at, len(masked)):
        if masked[k] == "(":
            depth += 1
        elif masked[k] == ")":
            depth -= 1
            if depth == 0:
                return k
    return -1


def _braces(masked: str) -> dict[int, int]:
    """Each opening brace's index mapped to its closing brace's (unclosed ones left out)."""
    pairs, stack = {}, []
    for match in re.finditer(r"[{}]", masked):
        if match.group(0) == "{":
            stack.append(match.start())
        elif stack:
            pairs[stack.pop()] = match.start()
    return pairs


def _split_args(text: str, masked: str) -> list[str]:
    """Macro arguments as the preprocessor splits them: on commas outside parentheses."""
    args, depth, begin = [], 0, 0
    for k, c in enumerate(masked):
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif c == "," and depth == 0:
            args.append(text[begin:k])
            begin = k + 1
    return args + [text[begin:]]


def _type_name(arg: str) -> str:
    """A template type as Catch2 stringizes it: outer parentheses removed, blanks collapsed."""
    arg = arg.strip()
    if arg.startswith("(") and arg.endswith(")"):
        arg = arg[1:-1]
    return re.sub(r"\s+", " ", arg.strip())


def _function_name(masked: str, brace: int) -> str | None:
    """The name of the function whose body opens at brace, or None when the
    brace does not open a function body (a class, a namespace, a statement,
    a lambda)."""
    head = masked[max(0, brace - 2000):brace].rstrip()
    while True:
        trimmed = FUNCTION_SUFFIX.sub("", head)
        if trimmed == head:
            break
        head = trimmed
    if not head.endswith(")"):
        return None
    depth = 0
    for k in range(len(head) - 1, -1, -1):
        depth += {")": 1, "(": -1}.get(head[k], 0)
        if depth == 0:
            name = IDENTIFIER.search(head[:k].rstrip())
            return name.group(0) if name and name.group(0) not in CONTROL_WORDS else None
    return None


@dataclass
class Case:
    names: list[str] | None  # the names Catch2 registers; None when they cannot be read
    label: str  # how a warning names the case
    start: int
    end: int
    fixture: str = ""


@dataclass
class Function:
    name: str
    start: int
    end: int


@dataclass
class Scan:
    path: str
    text: str
    masked: str
    cases: list[Case] = field(default_factory=list)
    functions: list[Function] = field(default_factory=list)
    guards: list[int] = field(default_factory=list)

    def line(self, at: int) -> int:
        return self.text.count("\n", 0, at) + 1

    def body(self, block: Case | Function) -> str:
        return self.masked[block.start:block.end]


def _scan(text: str, path: str = "<source>") -> Scan:
    masked = _mask(text)
    found = Scan(path, text, masked)
    pairs = _braces(masked)
    for match in CASE_START.finditer(masked):
        macro, open_paren = match.group(1), match.end() - 1
        close_paren = _close_paren(masked, open_paren)
        brace = close_paren + 1
        while 0 < brace < len(masked) and masked[brace].isspace():
            brace += 1
        if close_paren < 0 or brace not in pairs:
            continue  # a declaration or a macro use without a body
        args = _split_args(text[open_paren + 1:close_paren], masked[open_paren + 1:close_paren])
        where = f"{path}:{found.line(match.start(1))}"
        names, label, fixture = None, f"{macro} at {where}", ""
        if macro in CASE_MACROS:
            name_at, types_at, prefix = CASE_MACROS[macro]
            fixture = args[0].strip() if name_at else ""
            if len(args) > name_at and re.fullmatch(r"\s*(?:" + STRING + r"\s*)+", args[name_at]):
                base = prefix + _decode(args[name_at])
                label = f'"{base}" ({where})'
                if types_at is None:
                    names = [base]
                elif len(args) > types_at:
                    names = [f"{base} - {_type_name(t)}" for t in args[types_at:]]
        found.cases.append(Case(names, label, brace, pairs[brace], fixture))
    for brace, end in pairs.items():
        if any(c.start <= brace <= c.end for c in found.cases):
            continue
        name = _function_name(masked, brace)
        if name:
            found.functions.append(Function(name, brace, end))
    found.guards = [m.start() for m in DISPLAY_GUARD.finditer(text) if masked.startswith("SKIP", m.start())]
    return found


def _calls(body: str, name: str) -> bool:
    return re.search(r"\b" + re.escape(name) + r"\s*\(", body) is not None


def _resolve(scans: Sequence[Scan]) -> tuple[list[str], list[str], int]:
    """(Catch2 names of the guarded cases, warnings for the guards that keep
    no test off, number of guards) across the scanned sources."""
    guarded: list[Case] = []
    helper_guards: list[tuple[Scan, int, str]] = []
    warnings: list[str] = []
    count = 0
    for scan in scans:
        for at in scan.guards:
            count += 1
            owner = next((c for c in scan.cases if c.start <= at <= c.end), None)
            # Else the outermost named function holding it: a block inside is its own code.
            holder = min((f for f in scan.functions if f.start <= at <= f.end), key=lambda f: f.start, default=None)
            if owner is not None:
                guarded.append(owner)
            elif holder is not None:
                helper_guards.append((scan, at, holder.name))
            else:
                warnings.append(f"a display guard at {scan.path}:{scan.line(at)} is in no test case and no named "
                                "function: no test is kept off for it")
    # A helper is guarded when it holds a guard or calls a guarded helper.
    functions = [(scan, f) for scan in scans for f in scan.functions]
    calls_into: dict[str, set[str]] = {}
    helpers = {name for _, _, name in helper_guards}
    todo = set(helpers)
    while todo:
        target = todo.pop()
        for scan, function in functions:
            if _calls(scan.body(function), target):
                calls_into.setdefault(target, set()).add(function.name)
                if function.name not in helpers:
                    helpers.add(function.name)
                    todo.add(function.name)
    reached: set[str] = set()
    for scan in scans:
        for case in scan.cases:
            fixture = re.sub(r"<.*", "", case.fixture).split("::")[-1].strip()
            called = {h for h in helpers if h == fixture or _calls(scan.body(case), h)}
            if called and case not in guarded:
                guarded.append(case)
            reached |= called
    for scan, at, name in helper_guards:
        # Reached when a case calls it, or calls a helper that leads to it.
        seen, todo = set(), {name}
        while todo and not seen & reached:
            current = todo.pop()
            seen.add(current)
            todo |= calls_into.get(current, set()) - seen
        if not seen & reached:
            warnings.append(f"a display guard at {scan.path}:{scan.line(at)} is in {name}(), which no test case "
                            "calls: no test is kept off for it")
    names: set[str] = set()
    for case in guarded:
        if case.names is None:
            warnings.append(f"the display-guarded case {case.label} has a name this script cannot read: "
                            "it is not kept off")
        else:
            names.update(case.names)
    return sorted(names), warnings, count


def guarded_in(text: str) -> list[str]:
    """Catch2 names of the test cases of one source the display guard keeps off."""
    return _resolve([_scan(text)])[0]


def display_tests(sources: Path) -> tuple[list[str], list[str], int]:
    """(Catch2 names of every display-guarded case under the sources, warnings,
    number of guards found)."""
    scans = [_scan(path.read_text(encoding="utf-8", errors="replace"), path.as_posix())
             for path in sorted(sources.rglob("*")) if path.suffix in SOURCE_SUFFIXES and path.is_file()]
    return _resolve(scans)


def registered_tests(test_dir: Path, run: Runner = subprocess.run) -> set[str] | None:
    """Names ctest registered in the built test folder; None when it cannot list them."""
    try:
        done = run(CTEST_LIST, cwd=str(test_dir), capture_output=True, text=True, encoding="utf-8",
                   errors="replace", check=False, timeout=300)
        tests = json.loads(done.stdout or "")["tests"] if done.returncode == 0 else None
        return {test["name"] for test in tests} if isinstance(tests, list) else None
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        return None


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
    if platform != "darwin" or screens != 0:
        remove_ours(test_dir)
        if platform == "darwin" and screens is None:
            # A failure stays loud: a test that needs a screen may trap, rather than be hidden.
            annotate("warning", "the screen probe (osascript) failed: every Catch2 test runs, including those "
                                "that need a display")
        return []
    names, warnings, guards = display_tests(sources)
    if not guards:
        raise CosmyxCIError(f"this Mac has no screen, and no test under {sources} carries upstream's "
                            "'needs a display' guard any more: update display_tests.py to upstream's new marker")
    registered = registered_tests(test_dir, run)
    if registered is None:
        warnings.append("ctest could not list the registered tests: the names read from the sources are used as is")
    else:
        for name in names:
            if name not in registered:
                warnings.append(f'"{name}" is not a test ctest registered here: nothing to keep off for it')
        names = [name for name in names if name in registered]
    for warning in warnings:
        annotate("warning", warning)
    target = test_dir / CUSTOM_FILE
    if target.is_file() and not remove_ours(test_dir):
        raise CosmyxCIError(f"{target} exists and was not written by display_tests.py: not overwritten")
    if names:
        target.write_text(custom_file(names), encoding="utf-8", newline="\n")
    annotate("warning", f"{len(names)} Catch2 tests that need a display are not run: this Mac has no screen "
                        "(upstream skips them the same way on a Linux runner without a display).")
    write_summary("\n".join(["### Catch2 tests not run on this Mac (no screen)", ""]
                            + [f"- {name}" for name in names]
                            + ([""] + [f"> {warning}" for warning in warnings] if warnings else [])))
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
