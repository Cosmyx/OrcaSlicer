"""Cosmyx profile checks and version stamp (decisions 0249 and 0250).

    profiles.py check   [--root .] [--latest-version V|none] [--run-number N]
    profiles.py compute --run-number N [--root .] [--latest-version V|none]
    profiles.py stamp   --version AA.BB.CC.DD [--root .]

OrcaSlicer reinstalls a vendor's system profiles on a user's machine only when
the bundled `resources/profiles/Cosmyx.json` version is greater than the
installed one, and reads it as `AA.BB.CC.DD` with major `AA`, minor `BB` and
patch `CC*100 + DD` (deps_src/semver/semver.c). The file keeps `AA.BB`, set by
hand; every build writes `CC.DD` from the build workflow's run number, so each
build is newer than every earlier one, up to 9999 builds per `AA.BB`.

- `check`: the version has that form, the version this run will stamp is
  greater than the one recorded with the latest GitHub release, and every
  `inherits` of a Cosmyx preset resolves to a preset Orca loads (present in a
  file and listed in Cosmyx.json, or an OrcaFilamentLibrary filament), up to
  a root, without a cycle. As in PresetBundle::install_vendor_entries, a
  parent must be listed before its child, and a name is listed only once.
- `compute`: prints the version to stamp (its only stdout line).
- `stamp`: rewrites the `version` value of Cosmyx.json, every other byte kept.

The latest recorded version is the last line of the body of the latest
published GitHub release that is exactly the marker
`<!-- cosmyx-profile-version: V -->` `release.py publish` writes (a marker
quoted inside a line is never read, text below it is ignored). A release
without it is an error: Cosmyx.json at its tag is unstamped. No release means
no lower bound. Without Cosmyx.json every command skips
with a notice and exits 0.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    EXIT_FAILED,
    EXIT_OK,
    CosmyxCIError,
    annotate,
    gh,
    repo_root,
    run_main,
    write_summary,
)
from utf8_stdio import use_utf8_stdio  # noqa: E402

VENDOR = "Cosmyx"
LIBRARY = "OrcaFilamentLibrary"
PROFILES_DIR = Path("resources", "profiles")
INDEX = PROFILES_DIR / f"{VENDOR}.json"
# Index sections that hold presets, and the preset type each one loads.
# machine_model_list holds printer models, which never inherit.
SECTIONS = (("machine_list", "machine"), ("process_list", "process"), ("filament_list", "filament"))
# ASCII digits only, two per part: Orca's strtol accepts other forms but
# compares them wrongly (02.01.00.123 reads as patch 123, newer than 02.01.01.00).
VERSION_RE = re.compile(r"([0-9]{2})\.([0-9]{2})\.([0-9]{2})\.([0-9]{2})", re.ASCII)
# The exact line `release.py publish` writes (release_lib/publish.py MARKER), alone on its line
# with nothing before it. A CHANGELOG entry cannot produce it: the notes keep only bullets
# and drop HTML comment lines, so a marker quoted in an entry is never on a line of its own.
MARKER = "<!-- cosmyx-profile-version: {} -->"
MARKER_RE = re.compile(re.escape(MARKER).replace(r"\{\}", r"(\S+)"))


def body_marker(body: str) -> str | None:
    """The version of the last line of the body that is exactly the marker `publish` writes.

    Text a person adds below it when publishing the draft (a footer, GitHub's
    "Full Changelog" line) does not hide it.
    """
    found = None
    for line in body.splitlines():
        match = MARKER_RE.fullmatch(line.rstrip())
        if match:
            found = match.group(1)
    return found


MAX_RUN_NUMBER = 9999
SUMMARY_LINE = "Cosmyx profile version: {}"

GhRunner = Callable[[Sequence[str]], "object"]


class ProfileError(CosmyxCIError):
    pass


# ---------------------------------------------------------------------------
# Version
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ProfileVersion:
    major: int
    minor: int
    cc: int
    dd: int

    @property
    def key(self) -> tuple[int, int, int]:
        """What Orca compares: major, minor, patch = CC*100 + DD."""
        return (self.major, self.minor, self.cc * 100 + self.dd)

    def __str__(self) -> str:
        return f"{self.major:02d}.{self.minor:02d}.{self.cc:02d}.{self.dd:02d}"


def parse_version(text: object, where: str = "version") -> ProfileVersion:
    if not isinstance(text, str) or not VERSION_RE.fullmatch(text):
        raise ProfileError(
            f"{where} is {text!r}: expected AA.BB.CC.DD, two ASCII digits per part (for example 02.01.00.07),"
            " the form OrcaSlicer compares as major AA, minor BB, patch CC*100+DD"
        )
    return ProfileVersion(*(int(part) for part in VERSION_RE.fullmatch(text).groups()))


def compute_version(base: ProfileVersion, run_number: int) -> ProfileVersion:
    """The file's AA.BB with CC.DD from the run number (CC = n // 100, DD = n % 100)."""
    if run_number < 1 or run_number > MAX_RUN_NUMBER:
        raise ProfileError(
            f"run number {run_number} is outside 1..{MAX_RUN_NUMBER}: raise BB (the minor part) of"
            f" {INDEX.as_posix()} by hand, then build again"
        )
    return ProfileVersion(base.major, base.minor, run_number // 100, run_number % 100)


def require_newer(candidate: ProfileVersion, latest: ProfileVersion | None, source: str) -> None:
    if latest is not None and candidate.key <= latest.key:
        raise ProfileError(
            f"profile version {candidate} is not greater than {latest}, recorded with {source}: OrcaSlicer would"
            f" not reinstall the profiles. Raise BB (the minor part) of {INDEX.as_posix()} above {latest.major:02d}."
            f"{latest.minor:02d}, or check that build.yml was not renamed (its run number restarted)"
        )


# ---------------------------------------------------------------------------
# Latest recorded version (GitHub)
# ---------------------------------------------------------------------------


def _repo(repo: str | None) -> str:
    # gh fills {owner}/{repo} from the checkout's remote when no repo is given.
    return repo or os.environ.get("GITHUB_REPOSITORY") or "{owner}/{repo}"


def _not_found(result) -> bool:
    return "HTTP 404" in (result.stderr or "") or "Not Found" in (result.stderr or "")


def latest_recorded_version(repo: str | None = None, run: GhRunner | None = None
                            ) -> tuple[ProfileVersion | None, str]:
    """(version, where it comes from) of the latest published release, or (None, reason)."""
    run = run or (lambda args: gh(args, check=False))
    repo = _repo(repo)
    result = run(["api", f"repos/{repo}/releases/latest"])
    if result.returncode != 0:
        if _not_found(result):
            return None, "no published release"
        raise ProfileError(
            f"cannot read the latest GitHub release ({(result.stderr or '').strip()}): set GH_TOKEN, or pass"
            " --latest-version AA.BB.CC.DD (or none) to check without GitHub"
        )
    release = json.loads(result.stdout or "{}")
    tag = release.get("tag_name") or "?"
    marker = body_marker(release.get("body") or "")
    if marker is not None:
        return parse_version(marker, f"the profile version recorded in release {tag}"), f"release {tag}"
    # Never fall back to Cosmyx.json at the tag: the stamp is not committed, so the file
    # holds AA.BB.00.00 and the lower bound would silently drop.
    raise ProfileError(
        f"release {tag} has no line `{MARKER.format('AA.BB.CC.DD')}` in its body, so the profile version it"
        " shipped is unknown: add that line, with the profile version that release shipped, to the release body on"
        " GitHub, or pass --latest-version AA.BB.CC.DD to check without GitHub")


def resolve_latest(option: str | None, repo: str | None = None, run: GhRunner | None = None
                   ) -> tuple[ProfileVersion | None, str]:
    if option is None:
        return latest_recorded_version(repo, run)
    if option.strip().lower() == "none":
        return None, "no lower bound (--latest-version none)"
    return parse_version(option, "--latest-version"), "--latest-version"


# ---------------------------------------------------------------------------
# Inheritance
# ---------------------------------------------------------------------------


@dataclass
class Preset:
    name: str
    kind: str
    file: str  # path relative to the repository root, with /
    inherits: str | None


@dataclass
class Tree:
    index: dict
    # kind -> name -> first listed preset of that name, the one Orca keeps.
    listed: dict[str, dict[str, Preset]] = field(default_factory=dict)
    # kind -> every listed preset, in listing order (Orca's install order).
    entries: dict[str, list[Preset]] = field(default_factory=dict)
    unlisted: dict[str, Preset] = field(default_factory=dict)  # name -> preset in a file not in the index
    nameless: dict[str, Preset] = field(default_factory=dict)  # name -> preset of an index entry without name
    library: set[str] = field(default_factory=set)  # OrcaFilamentLibrary filament names
    errors: list[str] = field(default_factory=list)


def _loads(text: str, where: str):
    try:
        return json.loads(text.lstrip("\ufeff"))
    except ValueError as error:
        raise ProfileError(f"{where} is not valid JSON: {error}") from None


def _read_json(path: Path, root: Path):
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise ProfileError(f"{_rel(path, root)} is not UTF-8") from None
    return _loads(text, _rel(path, root))


def _rel(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _preset_from_file(path: Path, root: Path, fallback_name: str, kind: str, errors: list[str]) -> Preset | None:
    try:
        data = _read_json(path, root)
    except ProfileError as error:
        errors.append(str(error))
        return None
    if not isinstance(data, dict):
        errors.append(f"{_rel(path, root)}: a preset file holds one JSON object")
        return None
    name = data.get("name") or fallback_name
    inherits = data.get("inherits")
    if inherits is not None and (not isinstance(inherits, str) or not inherits):
        errors.append(f"{_rel(path, root)}: inherits is {inherits!r}, expected the name of a preset")
        inherits = None
    return Preset(str(name), kind, _rel(path, root), inherits)


def load_tree(root: Path) -> Tree:
    profiles = root / PROFILES_DIR
    index = _read_json(root / INDEX, root)
    if not isinstance(index, dict):
        raise ProfileError(f"{INDEX.as_posix()} must hold one JSON object")
    tree = Tree(index)
    vendor_dir = profiles / VENDOR
    listed_files: set[str] = set()
    for section, kind in SECTIONS:
        names = tree.listed.setdefault(kind, {})
        ordered = tree.entries.setdefault(kind, [])
        entries = index.get(section) or []
        if not isinstance(entries, list):
            tree.errors.append(f"{INDEX.as_posix()}: {section} must be a list")
            continue
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("sub_path"), str):
                tree.errors.append(f"{INDEX.as_posix()}: {section} entry {entry!r} has no sub_path")
                continue
            path = vendor_dir / entry["sub_path"]
            if not isinstance(entry.get("name"), str) or not entry["name"]:
                # PresetBundle::parse_vendor_json (get_name_and_subpath) keeps an entry only
                # with a non-empty string name and sub_path, and drops the others silently:
                # the preset is never loaded, so a child inheriting it has no parent.
                tree.errors.append(
                    f"{INDEX.as_posix()}: {section} entry for {entry['sub_path']} has no name, so OrcaSlicer"
                    " ignores it: add its name")
                if path.is_file():
                    preset = _preset_from_file(path, root, "", kind, [])
                    if preset is not None and preset.name:
                        tree.nameless.setdefault(preset.name, preset)
                continue
            listed_files.add(path.resolve().as_posix())
            if not path.is_file():
                tree.errors.append(
                    f"{INDEX.as_posix()}: {section} lists {entry.get('name')!r} in {entry['sub_path']}, which does"
                    " not exist")
                continue
            preset = _preset_from_file(path, root, str(entry.get("name") or ""), kind, tree.errors)
            if preset is None:
                continue
            first = names.setdefault(preset.name, preset)
            if first is not preset:
                tree.errors.append(
                    f"{preset.file}: preset '{preset.name}' is already listed in {INDEX.as_posix()} with"
                    f" {first.file}; OrcaSlicer keeps only the first and refuses to install the vendor:"
                    " rename one of them")
            ordered.append(preset)
    # Files of the vendor folder the index does not list: Orca never loads them,
    # but naming them turns "not found" into the fix the reader needs.
    if vendor_dir.is_dir():
        for path in sorted(vendor_dir.rglob("*.json")):
            if path.resolve().as_posix() in listed_files:
                continue
            ignored: list[str] = []
            preset = _preset_from_file(path, root, path.stem, "unlisted", ignored)
            if preset is not None:
                tree.unlisted.setdefault(preset.name, preset)
    tree.library = load_library(root)
    return tree


def load_library(root: Path) -> set[str]:
    """Filament names of OrcaFilamentLibrary, which Orca loads before any vendor."""
    profiles = root / PROFILES_DIR
    index_path = profiles / f"{LIBRARY}.json"
    if not index_path.is_file():
        return set()
    index = _read_json(index_path, root)
    names: set[str] = set()
    for entry in (index.get("filament_list") or []) if isinstance(index, dict) else []:
        if not isinstance(entry, dict):
            continue
        path = profiles / LIBRARY / str(entry.get("sub_path") or "")
        name = entry.get("name")
        if path.is_file():
            try:
                data = _read_json(path, root)
                name = (data.get("name") if isinstance(data, dict) else None) or name
            except ProfileError:
                pass
        if isinstance(name, str) and name:
            names.add(name)
    return names


def check_inheritance(tree: Tree) -> list[str]:
    """One error per broken link, cycle or parent listed after its child, with its file and chain."""
    found: dict[tuple[str, str], tuple[int, str]] = {}
    in_cycle: set[str] = set()

    def report(key: tuple[str, str], length: int, message: str) -> None:
        if key not in found or length > found[key][0]:
            found[key] = (length, message)

    for kind in sorted(tree.listed):
        presets = tree.listed[kind]
        # Every listed file is walked, duplicates included: Orca resolves each one.
        for start in sorted(tree.entries.get(kind, []), key=lambda p: (p.file, p.name)):
            chain = [start]
            current = start
            while current.inherits is not None:
                parent = current.inherits
                names = [p.name for p in chain]
                if parent in names:
                    cycle = names[names.index(parent):] + [parent]
                    in_cycle.update(p.file for p in chain[names.index(parent):])
                    report(("cycle", "|".join(sorted(set(cycle)))), len(cycle),
                           f"{current.file}: inherits '{parent}', which closes a cycle; chain: " + " -> ".join(cycle))
                    break
                if parent in presets:
                    current = presets[parent]
                    chain.append(current)
                    continue
                if kind == "filament" and parent in tree.library:
                    break
                report((current.file, parent), len(chain),
                       f"{current.file}: inherits '{parent}', {_why_missing(tree, kind, parent)}; chain: "
                       + " -> ".join([*names, parent]))
                break
        # PresetBundle::install_vendor_entries installs a list in order and finds a
        # parent only among the presets installed before the child. A cycle is
        # already reported above, so its members are not reported again here.
        position: dict[str, int] = {}
        for index, preset in enumerate(tree.entries.get(kind, [])):
            position.setdefault(preset.name, index)
        for index, preset in enumerate(tree.entries.get(kind, [])):
            parent = preset.inherits
            if parent is None or preset.file in in_cycle or position.get(parent, -1) <= index:
                continue
            report((preset.file, parent), 1,
                   f"{preset.file}: inherits '{parent}', which is listed after it in {INDEX.as_posix()}"
                   f" ({presets[parent].file}); OrcaSlicer installs the presets in listing order and cannot find"
                   " a parent listed later: move the parent above its child in the index")
    return [message for _, message in sorted(found.values(), key=lambda item: item[1])]


def _why_missing(tree: Tree, kind: str, parent: str) -> str:
    for other_kind, presets in tree.listed.items():
        if other_kind != kind and parent in presets:
            return (f"which is a {other_kind} preset ({presets[parent].file}); a {kind} preset inherits only a"
                    f" {kind} preset")
    if parent in tree.nameless:
        return (f"whose entry in {INDEX.as_posix()} ({tree.nameless[parent].file}) has no name, so OrcaSlicer"
                " never loads it: add its name to the index")
    if parent in tree.unlisted:
        return (f"which is in {tree.unlisted[parent].file} but not listed in {INDEX.as_posix()}, so OrcaSlicer"
                " never loads it: add it to the index")
    where = f" nor in {LIBRARY}" if kind == "filament" else ""
    return f"which is no preset of {INDEX.as_posix()}{where}"


# ---------------------------------------------------------------------------
# Stamp
# ---------------------------------------------------------------------------


def _string_end(text: str, start: int) -> int:
    """Index just past the closing quote of the JSON string opening at `start`."""
    i = start + 1
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == '"':
            return i + 1
        i += 1
    raise ProfileError("unterminated string")


def top_level_string_spans(text: str, key: str) -> list[tuple[int, int]]:
    """Spans of the string values (quotes excluded) of `key` in the top-level object."""
    spans: list[tuple[int, int]] = []
    depth = 0
    i = 0
    expect_key = False
    while i < len(text):
        ch = text[i]
        if ch in "{[":
            depth += 1
            expect_key = ch == "{" and depth == 1
            i += 1
        elif ch in "}]":
            depth -= 1
            i += 1
        elif ch == ",":
            expect_key = depth == 1
            i += 1
        elif ch == '"':
            end = _string_end(text, i)
            if depth == 1 and expect_key:
                expect_key = False
                if json.loads(text[i:end]) == key:
                    j = end
                    while j < len(text) and text[j] in " \t\r\n:":
                        j += 1
                    if j < len(text) and text[j] == '"':
                        value_end = _string_end(text, j)
                        spans.append((j + 1, value_end - 1))
                        end = value_end
            i = end
        else:
            i += 1
    return spans


def stamp_text(text: str, version: ProfileVersion) -> str:
    data = _loads(text, INDEX.as_posix())
    if not isinstance(data, dict):
        raise ProfileError(f"{INDEX.as_posix()} must hold one JSON object")
    current = parse_version(data.get("version"), f"{INDEX.as_posix()} version")
    if (current.major, current.minor) != (version.major, version.minor):
        raise ProfileError(
            f"cannot stamp {version}: {INDEX.as_posix()} is at {current.major:02d}.{current.minor:02d}, and the"
            " stamp only writes CC.DD; compute the version from this same tree")
    spans = top_level_string_spans(text, "version")
    if len(spans) != 1:
        raise ProfileError(f"{INDEX.as_posix()} must have exactly one top-level \"version\" string")
    start, end = spans[0]
    return text[:start] + str(version) + text[end:]


def read_index_text(root: Path) -> str:
    # newline="" keeps CRLF as it is; a BOM stays in the text and is written back.
    try:
        with open(root / INDEX, encoding="utf-8", newline="") as handle:
            return handle.read()
    except UnicodeDecodeError:
        raise ProfileError(f"{INDEX.as_posix()} is not UTF-8") from None


def write_index_text(root: Path, text: str) -> None:
    with open(root / INDEX, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def _summary(markdown: str) -> None:
    # compute prints the version alone on stdout: outside Actions the
    # summary goes to stderr so a caller can capture stdout.
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        write_summary(markdown)
    else:
        sys.stderr.write(markdown.rstrip("\n") + "\n")


def _skip_without_index(root: Path) -> bool:
    if (root / INDEX).is_file():
        return False
    message = f"Skipped: {INDEX.as_posix()} is not on this branch"
    annotate("notice", message)
    _summary(message)
    return True


def _file_version(root: Path) -> ProfileVersion:
    data = _loads(read_index_text(root), INDEX.as_posix())
    return parse_version(data.get("version") if isinstance(data, dict) else None, f"{INDEX.as_posix()} version")


def _run_number(option: int | None) -> int | None:
    if option is not None:
        return option
    raw = os.environ.get("GITHUB_RUN_NUMBER", "").strip()
    if not raw:
        return None
    if not raw.isascii() or not raw.isdigit():
        raise ProfileError(f"GITHUB_RUN_NUMBER is {raw!r}, not a number")
    return int(raw)


def cmd_check(args: argparse.Namespace, run: GhRunner | None = None) -> int:
    root = args.root
    if _skip_without_index(root):
        return EXIT_OK
    problems: list[str] = []
    lines = ["### Tests: Cosmyx profiles", ""]
    try:
        base = _file_version(root)
        latest, source = resolve_latest(args.latest_version, args.repo, run)
        number = _run_number(args.run_number)
        if number is not None:
            candidate = compute_version(base, number)
            require_newer(candidate, latest, source)
            lines.append(f"- Version: {base} in the file, {candidate} for run {number}; latest: "
                         f"{latest or 'none'} ({source}).")
        else:
            # Without a run number: some stamp of this AA.BB must still be newer.
            require_newer(ProfileVersion(base.major, base.minor, 99, 99), latest, source)
            lines.append(f"- Version: {base} in the file; latest: {latest or 'none'} ({source}).")
    except ProfileError as error:
        problems.append(str(error))
    try:
        tree = load_tree(root)
        broken = tree.errors + check_inheritance(tree)
        problems += broken
        count = sum(len(p) for p in tree.entries.values())
        lines.append(f"- Inheritance: {count} presets, {len(broken)} problem(s).")
    except ProfileError as error:
        problems.append(str(error))
    for problem in problems:
        annotate("error", problem)
    lines += [f"- Error: {problem}" for problem in problems]
    lines.append("")
    lines.append("Profile checks passed." if not problems else f"Profile checks failed: {len(problems)} error(s).")
    _summary("\n".join(lines))
    return EXIT_FAILED if problems else EXIT_OK


def cmd_compute(args: argparse.Namespace, run: GhRunner | None = None) -> int:
    root = args.root
    if _skip_without_index(root):
        return EXIT_OK
    candidate = compute_version(_file_version(root), args.run_number)
    latest, source = resolve_latest(args.latest_version, args.repo, run)
    require_newer(candidate, latest, source)
    _summary(SUMMARY_LINE.format(candidate))
    print(candidate, flush=True)
    return EXIT_OK


def cmd_stamp(args: argparse.Namespace) -> int:
    root = args.root
    if _skip_without_index(root):
        return EXIT_OK
    version = parse_version(args.version, "--version")
    text = read_index_text(root)
    stamped = stamp_text(text, version)
    if stamped != text:
        write_index_text(root, stamped)
    _summary(SUMMARY_LINE.format(version))
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Cosmyx profile checks and version stamp.")
    sub = parser.add_subparsers(dest="command", required=True)

    def common_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--root", type=Path, default=repo_root(), help="repository root (default: this checkout)")

    def latest_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--latest-version", help="lower bound AA.BB.CC.DD, or none (default: ask GitHub)")
        p.add_argument("--repo", help="OWNER/NAME (default: $GITHUB_REPOSITORY, else the checkout's remote)")

    check = sub.add_parser("check", help="version form and increase, inheritance chains")
    common_args(check)
    latest_args(check)
    check.add_argument("--run-number", type=int, help="run number to check against (default: $GITHUB_RUN_NUMBER)")
    compute = sub.add_parser("compute", help="print the version to stamp for a run number")
    common_args(compute)
    latest_args(compute)
    compute.add_argument("--run-number", type=int, required=True)
    stamp = sub.add_parser("stamp", help="write the version into Cosmyx.json, formatting kept")
    common_args(stamp)
    stamp.add_argument("--version", required=True)
    return parser


def main(argv: Iterable[str] | None = None, run: GhRunner | None = None) -> int:
    args = build_parser().parse_args(None if argv is None else list(argv))
    args.root = args.root.resolve()

    def body() -> int:
        if args.command == "check":
            return cmd_check(args, run)
        if args.command == "compute":
            return cmd_compute(args, run)
        return cmd_stamp(args)

    return run_main(body)


if __name__ == "__main__":
    use_utf8_stdio()
    sys.exit(main())
