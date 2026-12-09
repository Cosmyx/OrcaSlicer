"""Keep the Catch2 tests that need a display off a macOS runner without one,
and run exactly those tests on a macOS runner that has one.

    display_tests.py prepare --test-dir build/arm64/tests [--sources tests] [--bundle PATH]
    display_tests.py run --bundle PATH [--workspace .] [--link-build-root]

Upstream marks every Catch2 test that opens a window with the same guard:
`SKIP("This test needs a display (for example, xvfb-run).")`, taken on Linux
when neither DISPLAY nor WAYLAND_DISPLAY is set. On macOS the guard is never
taken, because upstream's runners always have a screen. A macOS runner without
one (the self-hosted Mac runs as a LaunchDaemon, with no GUI session) has no
NSScreen, and AppKit stops those tests with SIGTRAP ("Array index out of
range"). `prepare` keeps them off such a Mac: it lists them in the test
folder's CTestCustom.cmake (CTEST_CUSTOM_TESTS_IGNORE), so
`scripts/run_unit_tests.sh` does not run them, and names each one in a warning
and in the job summary. Every other test runs. With `--bundle`, it also packs
the list (each test's executable, Catch2 arguments and working folder, as
ctest registered them) with the folders of those executables into one tar
file, and sets the step output `skipped=true`; `run` unpacks that tar on a
GitHub-hosted Mac, which has a GUI session, runs exactly those tests and fails
when one fails or is not found.

The set is read from the test sources, so a test upstream adds with that
guard is covered without a change here. Each test case is parsed with its own
brace-matched body (of a preprocessor conditional, only the first branch's
braces count); a guard counts for the case whose body holds it, or, when it
sits in a helper function (or a fixture's constructor), for the cases of the
same translation unit that call that helper. A guard whose owner cannot be
resolved ignores nothing and is named in a warning. Each guarded case is then
mapped to the name Catch2 gives it ("Scenario: " prefix, one "<name> - <type>"
case per template type) and, when ctest can list the build's tests
(`--show-only=json-v1`, read with this script's own ignore list set aside),
kept only if ctest registered that exact name.

Only a probe that reports 0 screens keeps tests off: when the probe fails or
is missing, every test runs and a warning says so. With a screen, or on
another OS, `prepare` only removes a file it wrote before (the self-hosted
runner keeps its build folder between runs). A headless Mac whose sources
carry no guard at all is an error: upstream changed its marker and this
script must follow.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from typing import Callable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import EXIT_OK, CosmyxCIError, annotate, run_main, set_output, write_summary  # noqa: E402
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
# Name of the list inside the bundle `prepare --bundle` writes and `run` reads.
MANIFEST = "cosmyx-display-tests.json"
MANIFEST_VERSION = 1
# Catch2 exit codes that mean the listed test did not run (catch_session.hpp):
# no test ran, a test spec matched nothing, every test was skipped.
NOT_RUN_CODES = {2: "not found", 3: "not found", 4: "skipped"}
TEST_TIMEOUT = 900
# Largest bundle `run` unpacks, on disk and unpacked: the display tests of one
# build weigh a few hundred MiB, so anything past this is not a bundle of ours.
MAX_BUNDLE_BYTES = 2 * 1024 ** 3
INCLUDE = re.compile(r'(?m)^[ \t]*#[ \t]*include[ \t]*["<]([^">\n]+)[">]')
CONDITIONAL = re.compile(r"[ \t]*#[ \t]*(if|ifdef|ifndef|elif|elifdef|elifndef|else|endif)\b")
HEADER_SUFFIXES = (".h", ".hpp")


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


def _first_branches(masked: str) -> str:
    """masked with the braces of every #elif and #else branch blanked: the
    compiler sees one branch, and each branch usually opens or closes the
    same braces, so counting them all unbalances the bodies. Only braces are
    blanked: a guard or a case in another branch is still found, and one that
    no longer has a body is named in a warning, never dropped silently."""
    lines, stack = [], []
    for line in masked.splitlines(keepends=True):
        directive = CONDITIONAL.match(line)
        if directive:
            word = directive.group(1)
            if word.startswith("if"):
                stack.append(False)
            elif word == "endif":
                if stack:
                    stack.pop()
            elif stack:
                stack[-1] = True
        elif any(stack):
            line = line.replace("{", " ").replace("}", " ")
        lines.append(line)
    return "".join(lines)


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
    a lambda). A constructor's member initializer list (`F() : m(x), n{y} {`)
    is skipped, so the name is the constructor's."""
    # Only a member initializer may end with a brace: `m{x}` must be followed
    # by more of the list, never taken for a function's parameter list.
    head, closers = masked[max(0, brace - 2000):brace], ")}"
    while True:
        head = head.rstrip()
        while True:
            trimmed = FUNCTION_SUFFIX.sub("", head)
            if trimmed == head:
                break
            head = trimmed.rstrip()
        if not head or head[-1] not in closers:
            return None
        close, open_ = head[-1], "(" if head[-1] == ")" else "{"
        depth, k = 0, len(head) - 1
        while k >= 0:
            depth += 1 if head[k] == close else -1 if head[k] == open_ else 0
            if depth == 0:
                break
            k -= 1
        if k < 0:
            return None
        before = head[:k].rstrip()
        if before.endswith(">"):
            # A base class initializer with template arguments: Base<T>(x).
            depth, k = 0, len(before) - 1
            while k >= 0:
                depth += 1 if before[k] == ">" else -1 if before[k] == "<" else 0
                if depth == 0:
                    break
                k -= 1
            before = before[:max(k, 0)].rstrip()
        name = IDENTIFIER.search(before)
        if not name or name.group(0) in CONTROL_WORDS:
            return None
        prefix = before[:name.start()].rstrip()
        if prefix.endswith(","):
            head, closers = prefix[:-1], ")}"  # an earlier member initializer
        elif prefix.endswith(":") and not prefix.endswith("::"):
            head, closers = prefix[:-1], ")"  # the constructor's parameter list
        elif close == "}":
            return None
        else:
            return name.group(0)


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
    masked = _first_branches(_mask(text))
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


def _units(scans: Sequence[Scan]) -> dict[str, set[str]]:
    """Each scanned file mapped to the scanned files its translation unit holds:
    itself and the headers it includes, transitively. An include matches every
    scanned file whose path ends with it."""
    direct: dict[str, set[str]] = {}
    for scan in scans:
        targets = set()
        for include in INCLUDE.findall(scan.text):
            include = include.strip().replace("\\", "/")
            targets |= {other.path for other in scans
                        if other.path == include or other.path.endswith("/" + include.lstrip("./"))}
        direct[scan.path] = targets
    units: dict[str, set[str]] = {}
    for scan in scans:
        seen, todo = {scan.path}, list(direct[scan.path])
        while todo:
            current = todo.pop()
            if current not in seen:
                seen.add(current)
                todo.extend(direct.get(current, ()))
        units[scan.path] = seen
    return units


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
    by_path = {scan.path: scan for scan in scans}
    units = _units(scans)

    def visible(helper: tuple[str, str], user: Scan) -> bool:
        """Whether code of user can call the helper (file, name): the helper's
        file is in user's translation unit, or, for a function a source file
        defines, a header of that unit declares it. A static helper of another
        source file with the same name is not the same function."""
        path, name = helper
        if path in units[user.path]:
            return True
        if path.endswith(HEADER_SUFFIXES):
            return False
        return any(other.endswith(HEADER_SUFFIXES) and _calls(by_path[other].masked, name)
                   for other in units[user.path])

    # A helper (file, name) is guarded when it holds a guard or calls a guarded helper it can see.
    functions = [(scan, f) for scan in scans for f in scan.functions]
    calls_into: dict[tuple[str, str], set[tuple[str, str]]] = {}
    helpers = {(scan.path, name) for scan, _, name in helper_guards}
    todo = set(helpers)
    while todo:
        target = todo.pop()
        for scan, function in functions:
            if visible(target, scan) and _calls(scan.body(function), target[1]):
                caller = (scan.path, function.name)
                calls_into.setdefault(target, set()).add(caller)
                if caller not in helpers:
                    helpers.add(caller)
                    todo.add(caller)
    reached: set[tuple[str, str]] = set()
    for scan in scans:
        for case in scan.cases:
            fixture = re.sub(r"<.*", "", case.fixture).split("::")[-1].strip()
            called = {h for h in helpers if visible(h, scan) and (h[1] == fixture or _calls(scan.body(case), h[1]))}
            if called and case not in guarded:
                guarded.append(case)
            reached |= called
    for scan, at, name in helper_guards:
        # Reached when a case calls it, or calls a helper that leads to it.
        seen, todo = set(), {(scan.path, name)}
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


def registered_tests(test_dir: Path, run: Runner = subprocess.run) -> dict[str, dict] | None:
    """ctest's entry (`command`, `properties`) of every test registered in the
    built test folder, by name; None when ctest cannot list them."""
    try:
        done = run(CTEST_LIST, cwd=str(test_dir), capture_output=True, text=True, encoding="utf-8",
                   errors="replace", check=False, timeout=300)
        tests = json.loads(done.stdout or "")["tests"] if done.returncode == 0 else None
        if not isinstance(tests, list):
            return None
        return {test["name"]: test for test in tests if isinstance(test, dict) and isinstance(test.get("name"), str)}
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
    # CMake splits a list on every unescaped semicolon, bracket arguments
    # included: "\;" keeps a name with a semicolon in one entry.
    lines = [HEADER, "list(APPEND CTEST_CUSTOM_TESTS_IGNORE"]
    lines += [f"  {_bracket(name.replace(';', chr(92) + ';'))}" for name in names]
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


def _relative(path: str, roots: Sequence[Path], what: str) -> str:
    """path relative to the first root that holds it, as a POSIX path."""
    for root in roots:
        try:
            return Path(path).relative_to(root).as_posix()
        except ValueError:
            continue
    raise CosmyxCIError(f"{what} {path} is outside the workspace {roots[0]}: it cannot be run elsewhere")


def manifest(names: Sequence[str], registered: dict[str, dict], workspace: Path) -> dict:
    """The list `run` reads: each test's executable and working folder
    (relative to the workspace), and its arguments, as ctest registered them."""
    roots = list(dict.fromkeys([Path(os.path.abspath(workspace)), workspace.resolve()]))
    tests = []
    for name in names:
        entry = registered[name]
        command = entry.get("command")
        if not isinstance(command, list) or not command or not all(isinstance(arg, str) for arg in command):
            raise CosmyxCIError(f'ctest gives no command for "{name}": it cannot be run elsewhere')
        properties = {item.get("name"): item.get("value") for item in entry.get("properties") or []
                      if isinstance(item, dict)}
        folder = properties.get("WORKING_DIRECTORY")
        tests.append({
            "name": name,
            "executable": _relative(command[0], roots, "the test executable"),
            "args": command[1:],
            "working_directory": _relative(folder, roots, "the working folder") if isinstance(folder, str) and folder
            else None,
        })
    return {"version": MANIFEST_VERSION, "workspace": roots[0].as_posix(), "tests": tests}


def write_bundle(target: Path, data: dict, workspace: Path) -> None:
    """One tar holding the list and the folder of every listed executable
    (CMakeFiles left out: object files and precompiled headers only). A tar,
    as upstream's test artifacts: an artifact upload keeps no file mode."""
    folders = sorted({Path(test["executable"]).parent.as_posix() for test in data["tests"]})
    for test in data["tests"]:
        if not (workspace / test["executable"]).is_file():
            raise CosmyxCIError(f"the test executable {test['executable']} is not in {workspace}")
    payload = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(target, "w") as tar:
        info = tarfile.TarInfo(MANIFEST)
        info.size, info.mode = len(payload), 0o644
        tar.addfile(info, io.BytesIO(payload))
        for folder in folders:
            tar.add(str(workspace / folder), arcname=folder,
                    filter=lambda member: None if "CMakeFiles" in Path(member.name).parts else member)


def prepare(test_dir: Path, sources: Path, platform: str = sys.platform,
            run: Runner = subprocess.run, bundle: Path | None = None, workspace: Path = Path(".")) -> list[str]:
    """Write or remove the ignore list, and with bundle the tar `run` reads;
    returns the tests it keeps off."""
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
    target = test_dir / CUSTOM_FILE
    if target.is_file() and not remove_ours(test_dir):
        raise CosmyxCIError(f"{target} exists and was not written by display_tests.py: not overwritten")
    # Listed only now: ctest applies the ignore list of a previous run (kept
    # with the build folder) to its listing, which would hide those tests.
    registered = registered_tests(test_dir, run)
    if registered is None:
        if bundle is not None:
            raise CosmyxCIError("ctest could not list the registered tests: the display tests cannot be packed "
                                "to run on another Mac")
        warnings.append("ctest could not list the registered tests: the names read from the sources are used as is")
    else:
        for name in names:
            if name not in registered:
                warnings.append(f'"{name}" is not a test ctest registered here: nothing to keep off for it')
        names = [name for name in names if name in registered]
    for warning in warnings:
        annotate("warning", warning)
    if bundle is not None and names:
        write_bundle(bundle, manifest(names, registered or {}, workspace), workspace)
    if names:
        target.write_text(custom_file(names), encoding="utf-8", newline="\n")
    if bundle is not None and names:
        set_output("skipped", "true")
        set_output("count", str(len(names)))
    elsewhere = " They run on a GitHub-hosted Mac (job display-tests-macos)." if bundle is not None and names else ""
    annotate("warning", f"{len(names)} Catch2 tests that need a display are not run: this Mac has no screen "
                        "(upstream skips them the same way on a Linux runner without a display)." + elsewhere)
    write_summary("\n".join(["### Catch2 tests not run on this Mac (no screen)", ""]
                            + [f"- {name}" for name in names]
                            + ([""] + [f"> {warning}" for warning in warnings] if warnings else [])))
    return names


def read_manifest(tar: tarfile.TarFile) -> dict:
    """The list of a bundle, checked: every path relative and inside the workspace."""
    try:
        handle = tar.extractfile(MANIFEST)
        data = json.loads(handle.read().decode("utf-8")) if handle else None
    except (KeyError, ValueError, UnicodeDecodeError):
        data = None
    tests = data.get("tests") if isinstance(data, dict) else None
    if not isinstance(tests, list) or not tests or data.get("version") != MANIFEST_VERSION \
            or not isinstance(data.get("workspace"), str):
        raise CosmyxCIError(f"the bundle holds no valid {MANIFEST}")
    for test in tests:
        paths = [test.get("executable"), test.get("working_directory") or "."] if isinstance(test, dict) else []
        if not paths or not isinstance(test.get("name"), str) \
                or not isinstance(test.get("args"), list) or not all(isinstance(a, str) for a in test["args"]) \
                or not all(isinstance(p, str) and p and not Path(p).is_absolute() and ".." not in Path(p).parts
                           for p in paths):
            raise CosmyxCIError(f"the bundle's {MANIFEST} holds an invalid test entry: {test!r}")
    return data


def _link_build_root(recorded: str, workspace: Path, run: Runner) -> None:
    """Make the build runner's workspace path lead here: the test executables
    hold absolute paths of it (TEST_DATA_DIR, PROFILES_DIR). Only on a
    GitHub-hosted runner, a throwaway VM, and never over an existing path."""
    _require_hosted_runner()
    old, here = Path(recorded), workspace.resolve()
    if old == here or old.resolve() == here:
        return
    if os.path.lexists(old):
        raise CosmyxCIError(f"{old} exists and is not this workspace: it is never replaced, "
                            "so the paths built into the tests cannot be linked here")
    for command in (["sudo", "mkdir", "-p", str(old.parent)], ["sudo", "ln", "-s", str(here), str(old)]):
        done = run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        if done.returncode != 0:
            raise CosmyxCIError(f"could not link {old} to this workspace: {(done.stderr or '').strip()}")
    print(f"Linked {old} to {here}, for the paths built into the tests.", flush=True)


def _require_hosted_runner() -> None:
    """--link-build-root writes outside the workspace with sudo: refuse it
    anywhere but a GitHub-hosted runner."""
    if os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        raise CosmyxCIError("--link-build-root runs only on a GitHub-hosted runner (RUNNER_ENVIRONMENT="
                            f"github-hosted), not on {os.environ.get('RUNNER_ENVIRONMENT') or 'an unknown runner'}")


def _inside(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([root, path]) == root
    except ValueError:  # another drive on Windows
        return False


def _parts(name: str) -> tuple[str, ...]:
    return tuple(part for part in name.split("/") if part not in ("", "."))


def _absolute(name: str) -> bool:
    return os.path.isabs(name) or name.startswith(("/", "\\")) or bool(PureWindowsPath(name).drive)


def _key(parts: Sequence[str]) -> tuple[str, ...]:
    """A member path as a file system that folds case and Unicode
    normalization (the default APFS of a macOS runner) sees it."""
    return tuple(unicodedata.normalize("NFC", part).casefold() for part in parts)


def _check_members(members: list[tarfile.TarInfo], workspace: Path) -> None:
    """Refuse the whole bundle, before anything is unpacked, unless every
    member obeys rules simple enough to be obviously safe. Names are compared
    after NFC normalization and casefolding, so two spellings one file system
    takes as one entry count as one name.

    - A member is a plain file, folder, symbolic link or hard link, at a
      relative path with no ".." component, and no two members share a name.
    - No member path goes through a member that is not a folder (a link
      included): a link is always a leaf.
    - A symbolic link target is relative, with no ".." component, and goes
      through no link of the bundle (its last component may be one, itself
      checked by the same rules). With no ".." and no link on the way, the
      target can only lead below the link's own folder.
    - A hard link names an earlier file of the bundle.
    - The bundle unpacks to at most MAX_BUNDLE_BYTES."""
    root = str(workspace.resolve())
    total = 0
    kinds: dict[tuple[str, ...], tarfile.TarInfo] = {}
    for member in members:
        total += max(member.size, 0)
        if not (member.isfile() or member.isdir() or member.issym() or member.islnk()):
            raise CosmyxCIError(f"the bundle holds an unsupported member: {member.name}")
        parts = _parts(member.name)
        target = os.path.normpath(os.path.join(root, member.name))
        if _absolute(member.name) or ".." in parts or not _inside(target, root) or not (parts or member.isdir()):
            raise CosmyxCIError(f"the bundle holds a path outside the workspace: {member.name}")
        if not parts:  # the workspace folder itself
            continue
        key = _key(parts)
        if key in kinds:
            raise CosmyxCIError(f"the bundle holds two members with the same name: "
                                f"{kinds[key].name} and {member.name}")
        if member.islnk() and (_absolute(member.linkname) or not (
                (earlier := kinds.get(_key(_parts(member.linkname)))) and (earlier.isfile() or earlier.islnk()))):
            raise CosmyxCIError(f"the bundle holds a hard link to no earlier file of the bundle: "
                                f"{member.name} -> {member.linkname}")
        kinds[key] = member
    for key, member in kinds.items():
        if any(key[:i] in kinds and not kinds[key[:i]].isdir() for i in range(1, len(key))):
            raise CosmyxCIError(f"the bundle holds a path going through one of its links: {member.name}")
        if not member.issym():
            continue
        steps = [part for part in re.split(r"[/\\]", member.linkname) if part not in ("", ".")]
        if not member.linkname or _absolute(member.linkname) or ".." in steps:
            raise CosmyxCIError(f"the bundle holds a link leading outside its folder: "
                                f"{member.name} -> {member.linkname}")
        path = key[:-1] + _key(steps)
        if any(path[:i] in kinds and not kinds[path[:i]].isdir() for i in range(1, len(path))):
            raise CosmyxCIError(f"the bundle holds a link going through one of its links: "
                                f"{member.name} -> {member.linkname}")
    if total > MAX_BUNDLE_BYTES:
        raise CosmyxCIError(f"the bundle unpacks to {total} bytes, above the {MAX_BUNDLE_BYTES} byte limit")


def _extract_checked(tar: tarfile.TarFile, members: list[tarfile.TarInfo], workspace: Path) -> None:
    """Unpack the checked members one by one, for a Python without tarfile's
    extraction filters: never an unchecked extractall. Each folder a member
    goes into is checked against the disk, and nothing is written through a
    link already there."""
    workspace.mkdir(parents=True, exist_ok=True)
    root = str(workspace.resolve())
    for member in members:
        parts = _parts(member.name)
        if not parts:
            continue
        dest = Path(root).joinpath(*parts)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not _inside(os.path.realpath(dest.parent), root):
            raise CosmyxCIError(f"the bundle could not be unpacked safely: {member.name} leaves the workspace")
        if os.path.lexists(dest):
            if member.isdir() and dest.is_dir() and not dest.is_symlink():
                continue
            if dest.is_dir() and not dest.is_symlink():
                raise CosmyxCIError(f"the bundle could not be unpacked safely: {member.name} is a folder")
            dest.unlink()
        if member.isdir():
            dest.mkdir()
        elif member.issym():
            if not _inside(os.path.realpath(os.path.join(dest.parent, member.linkname)), root):
                raise CosmyxCIError(f"the bundle could not be unpacked safely: {member.name} leaves the workspace")
            os.symlink(member.linkname, dest)
        else:
            source = tar.extractfile(member)
            if source is None:
                raise CosmyxCIError(f"the bundle could not be unpacked safely: {member.name} has no content")
            with source, open(dest, "xb") as handle:  # "x" never writes through a link
                shutil.copyfileobj(source, handle)
            # As the "data" filter: no setuid/setgid/sticky, no group or other write.
            mode = (member.mode & 0o755) | 0o600
            os.chmod(dest, mode if member.mode & 0o100 else mode & ~0o111)


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


NOTHING_KEPT_OFF = "### Display tests: none was kept off on the build Mac, nothing to run"


def run_bundle(bundle: Path, workspace: Path = Path("."), link_build_root: bool = False,
               run: Runner = subprocess.run, if_present: bool = False) -> list[tuple[str, str]]:
    """Unpack the bundle into the workspace and run each listed test, alone,
    by its executable and exact Catch2 arguments; (name, result) of each.
    Fails when a test fails, does not run, or is not found. With if_present,
    a bundle that does not exist at all means the build Mac kept nothing off:
    a summary line and no test, instead of an error."""
    if if_present and not os.path.lexists(bundle):
        print(NOTHING_KEPT_OFF.lstrip("# "), flush=True)
        write_summary(NOTHING_KEPT_OFF)
        return []
    if not bundle.is_file():
        raise CosmyxCIError(f"{bundle} is not a display-test bundle")
    if bundle.stat().st_size > MAX_BUNDLE_BYTES:
        raise CosmyxCIError(f"{bundle} is above the {MAX_BUNDLE_BYTES} byte limit of a display-test bundle")
    if link_build_root:
        _require_hosted_runner()
    with tarfile.open(bundle) as tar:
        data = read_manifest(tar)
        members = [m for m in tar.getmembers() if m.name != MANIFEST]
        _check_members(members, workspace)
        try:
            if hasattr(tarfile, "data_filter"):
                # The "data" filter checks again, against the folders on disk.
                tar.extractall(workspace, members=members, filter="data")
            else:  # Python without extraction filters: never an unchecked extractall
                _extract_checked(tar, members, workspace)
        except tarfile.TarError as error:
            raise CosmyxCIError(f"the bundle could not be unpacked safely: {error}") from error
    if link_build_root:
        _link_build_root(data["workspace"], workspace, run)
    results, rows = [], []
    for test in data["tests"]:
        name, executable = test["name"], workspace / test["executable"]
        folder = workspace / (test.get("working_directory") or Path(test["executable"]).parent.as_posix())
        started = time.monotonic()
        if not executable.is_file():
            result = "not found (no executable)"
        else:
            folder.mkdir(parents=True, exist_ok=True)
            # An unmatched test spec makes Catch2 exit 3 instead of passing on zero tests.
            command = [str(executable), *test["args"], "--warn", "UnmatchedTestSpec"]
            try:
                done = run(command, cwd=str(folder), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", check=False, timeout=TEST_TIMEOUT)
                code = done.returncode
                result = "passed" if code == 0 else NOT_RUN_CODES.get(code) or (
                    f"failed (signal {-code})" if code < 0 else f"failed (exit {code})")
                output = (done.stdout or "") + (done.stderr or "")
            except subprocess.TimeoutExpired:
                result, output = f"timed out after {TEST_TIMEOUT} s", ""
            except OSError as error:
                result, output = "could not start", str(error)
            print(f"::group::{name}: {result}", flush=True)
            print(output.rstrip("\n"), flush=True)
            print("::endgroup::", flush=True)
        results.append((name, result))
        rows.append(f"| {_cell(name)} | {_cell(test['executable'])} | {result} | {time.monotonic() - started:.1f} |")
    bad = [(name, result) for name, result in results if result != "passed"]
    write_summary("\n".join([f"### Display tests on a Mac with a screen: {len(results) - len(bad)} of "
                             f"{len(results)} passed", "", "| Test | Executable | Result | Seconds |",
                             "|---|---|---|---|", *rows]))
    if bad:
        raise CosmyxCIError(f"{len(bad)} of {len(results)} display tests did not pass: "
                            + "; ".join(f'"{name}" {result}' for name, result in bad))
    return results


def main(argv: Sequence[str] | None = None, run: Runner = subprocess.run, platform: str = sys.platform) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare", help="write or remove the display-test ignore list of a built test folder")
    p.add_argument("--test-dir", required=True, help="built tests folder ctest runs (e.g. build/arm64/tests)")
    p.add_argument("--sources", default="tests", help="Catch2 sources to read the guard from")
    p.add_argument("--bundle", help="also pack the tests kept off, to run elsewhere, into this tar file")
    p.add_argument("--workspace", default=".", help="root the build paths are made relative to (default: .)")
    r = sub.add_parser("run", help="unpack a display-test bundle and run exactly its tests")
    r.add_argument("--bundle", required=True, help="tar file written by prepare --bundle")
    r.add_argument("--workspace", default=".", help="checkout of the same commit to unpack into (default: .)")
    r.add_argument("--link-build-root", action="store_true",
                   help="link the build runner's workspace path to this one (sudo, GitHub-hosted runners only), "
                        "for paths built into the tests")
    r.add_argument("--if-present", action="store_true",
                   help="a bundle that does not exist means no test was kept off: exit 0 with a summary line")
    args = parser.parse_args(argv)

    def body() -> int:
        if args.command == "prepare":
            prepare(Path(args.test_dir), Path(args.sources), platform, run,
                    Path(args.bundle) if args.bundle else None, Path(args.workspace))
        else:
            run_bundle(Path(args.bundle), Path(args.workspace), args.link_build_root, run, args.if_present)
        return EXIT_OK
    return run_main(body)


if __name__ == "__main__":
    use_utf8_stdio()
    sys.exit(main())
