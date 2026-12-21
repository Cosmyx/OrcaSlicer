"""Check the feature changelogs and assemble the CosmoSlice changelog from them.

Usage, from the repository root (or with --root DIR):

    changelog.py assemble [--write] [--release-date YYYY-MM-DD] [--app-version A.B.C-D]
    changelog.py check [--app-version A.B.C-D]
    changelog.py tags --version A.B.C-D

Every Cosmyx feature keeps its own changelog, cosmyx-src/<feature>/CHANGELOG.md, in its own branch:

    # <Readable name> changelog

    Feature `<feature>`, pull request [#<n>](https://github.com/Cosmyx/OrcaSlicer/pull/<n>).

    <optional: Maintainers only: this feature is not listed in the CosmoSlice changelog.>

    <free paragraphs: the standard sentences, "How it is built: ...", "To remove it: ...">

    ## <version> - YYYY-MM-DD {#v<version, dots as dashes>}

    For CosmoSlice <A.B.C-D>.

    <optional note paragraphs>

    ### Breaking {#v<...>-breaking}

    - <a Breaking bullet is lifted whole into the global changelog, with what you have to do>
      <continuation lines indented by two spaces>

    ### New {#v<...>-new}

    - <first sentence, lifted into the global changelog> <details>
      <continuation lines indented by two spaces>

    ### Fixed {#v<...>-fixed}

The version is semver, except for `profiles`, which uses the Cosmyx vendor bundle version (02.00.00.08). A version
with no git tag `<feature>/v<version>` is open: at most one per feature, the newest one, targeting the app version.
A tagged version is frozen: its block must stay identical to the one in the tagged commit. Versions with no "For"
line, or targeting a release older than FIRST_RELEASE (the first one made under these rules), are history and exempt
from the tag rules.

The global changelog, cosmyx-src/CHANGELOG.md, exists only in DEV_V<n> and is generated, never hand-written: the open
app version is assembled from every feature block that targets it (each Breaking bullet whole, since what you have
to do follows its first sentence, and the first sentence of each New and Fixed bullet, sorted by pull request then
file order), and every released app version (tag v<A.B.C-D>) is copied verbatim from the tagged file,
so a feature dropped later stays in the release it shipped in. A feature whose preamble holds the MAINTAINERS_ONLY
line only matters to the fork's maintainers (its CI, for example): it is left out of the global changelog, but its
file is still checked and its tag still created, since it is released all the same.

The app version is SoftFever_VERSION in version.inc when it already ends in a patch number, as in 2.5.3-8 (a tree the
build steps ran on), else that version followed by a dash and the patch number of cosmyx-src/version/patch.txt. A
feature branch has no patch.txt: `check` then only asks the open version to target a release of version.inc's Orca
version, and `assemble` needs --app-version.

`tags` prints the feature tags the release flow creates for an app version; this script never creates a tag.
Errors are printed as `path:line: message`; exit 1 on an error, 2 on a usage error. Standard library only.
"""

from __future__ import annotations

import sys

# Run as a build step, the tree is committed afterwards: leave no bytecode in it.
sys.dont_write_bytecode = True

import argparse  # noqa: E402
import datetime  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402
from pathlib import Path  # noqa: E402

SRC = Path("cosmyx-src")
GLOBAL = SRC / "CHANGELOG.md"
PATCH_FILE = SRC / "version" / "patch.txt"
VERSION_INC = Path("version.inc")
PROFILES = "profiles"
# The first CosmoSlice release made under these rules: targets older than this are history.
FIRST_RELEASE = "2.5.3-8"
WIDTH = 120
PR_URL = "https://github.com/Cosmyx/OrcaSlicer/pull/"

GROUPS = ("Breaking", "New", "Fixed")
# Groups whose bullets are copied whole into the global changelog: what you have to do follows the first sentence.
WHOLE_GROUPS = ("Breaking",)
# This exact line in a feature's preamble keeps the feature out of the global changelog.
MAINTAINERS_ONLY = "Maintainers only: this feature is not listed in the CosmoSlice changelog."

GLOBAL_PREAMBLE = """# CosmoSlice changelog

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
This file is assembled from the changelog of every feature: each line names its pull request and the feature's
version.

Versions up to 2.5.2-8 were released before the changelog was kept by version; their changes are not listed here."""

H1 = re.compile(r"^# (\S.*) changelog$")
FEATURE_LINE = re.compile(r"^Feature `([^`]+)`, pull request \[#(\d+)\]\((\S+)\)\.$")
VERSION_HEADING = re.compile(r"^## (\S+) - (\S+) \{#v([0-9a-z-]+)\}$")
GROUP_HEADING = re.compile(r"^### (\S+) \{#v([0-9a-z-]+)\}$")
FOR_LINE = re.compile(r"^For CosmoSlice (\S+)\.$")
APP_VERSION = re.compile(r"^\d+\.\d+\.\d+-\d+$")
SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
BUNDLE = re.compile(r"^\d{2}\.\d{2}\.\d{2}\.\d{2}$")
VERSION_INC_LINE = re.compile(r'^set\(SoftFever_VERSION "(\d+\.\d+\.\d+)(?:-(\d+)(?=["+]))?'
                              r'(?:[-+][0-9A-Za-z.+-]*)?"\)\s*(?:#.*)?$')
APP_TAG = re.compile(r"^v(\d+\.\d+\.\d+-\d+)$")

# Words whose final dot never ends a sentence, whatever follows.
ABBREVIATIONS = ("e.g.", "i.e.", "vs.", "cf.", "approx.", "Mr.", "Mrs.", "Dr.", "St.", "No.", "Fig.")


class UsageError(Exception):
    pass


def version_key(version: str) -> tuple[int, ...]:
    """The numbers of 2.5.3-8, 1.0.0 or 02.00.00.08: the patch after the dash counts as a fourth number."""
    return tuple(int(part) for part in version.replace("-", ".").split("."))


def anchor(version: str) -> str:
    return "v" + version.replace(".", "-")


# --- Reading a feature changelog -------------------------------------------------------------------------------


@dataclass
class Bullet:
    line: int
    lines: list[str]

    @property
    def text(self) -> str:
        return " ".join(part.strip() for part in self.lines)[2:].strip()


@dataclass
class Group:
    name: str
    line: int
    bullets: list[Bullet] = field(default_factory=list)


@dataclass
class Block:
    version: str
    date: str
    line: int
    target: str | None = None
    target_line: int = 0
    groups: list[Group] = field(default_factory=list)
    raw: list[str] = field(default_factory=list)

    @property
    def history(self) -> bool:
        if self.target is None or not APP_VERSION.match(self.target):
            return self.target is None
        return version_key(self.target) < version_key(FIRST_RELEASE)


@dataclass
class Changelog:
    path: str
    feature: str
    name: str | None = None
    pr: int | None = None
    maintainers_only: bool = False
    blocks: list[Block] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def error(self, line: int, message: str) -> None:
        self.errors.append(f"{self.path}:{line}: {message}")


def block_text(lines: list[str], start: int) -> list[str]:
    """The lines of the section whose heading is lines[start], up to the next `## ` heading, trailing blanks off."""
    end = start + 1
    while end < len(lines) and not lines[end].startswith("## "):
        end += 1
    out = lines[start:end]
    while out and not out[-1].strip():
        out.pop()
    return out


def parse(text: str, path: str, feature: str) -> Changelog:
    """Read a feature changelog, recording every structure error on the way."""
    log = Changelog(path, feature)
    lines = text.split("\n")
    if text and not text.endswith("\n"):
        log.error(len(lines), "the file must end with a newline")
    elif lines and lines[-1] == "":
        lines.pop()

    match = H1.match(lines[0]) if lines else None
    if not match:
        log.error(1, "the first line must be `# <Readable name> changelog`")
    else:
        log.name = match.group(1)

    index = 1
    while index < len(lines) and not lines[index].strip():
        index += 1
    match = FEATURE_LINE.match(lines[index]) if index < len(lines) else None
    if not match:
        log.error(index + 1, f"expected the line `Feature `{feature}`, pull request [#<n>]({PR_URL}<n>).`")
    else:
        if match.group(1) != feature:
            log.error(index + 1, f"the feature is `{match.group(1)}`, but the folder is `{feature}`")
        log.pr = int(match.group(2))
        if match.group(3) != f"{PR_URL}{match.group(2)}":
            log.error(index + 1, f"the pull request link must be {PR_URL}{match.group(2)}")

    for number, line in enumerate(lines, 1):
        if len(line) > WIDTH and " " in line[:WIDTH + 1].lstrip(" -"):
            log.error(number, f"line longer than {WIDTH} columns: wrap it")

    block: Block | None = None
    group: Group | None = None
    for number, line in enumerate(lines, 1):
        if number == 1:
            continue
        if line.startswith("## "):
            group = None
            block = parse_heading(log, line, number)
            if block:
                block.raw = block_text(lines, number - 1)
                log.blocks.append(block)
            continue
        if line.startswith("#"):
            if not line.startswith("### ") or block is None:
                log.error(number, "only `## <version>` and `### <group>` headings are allowed after the title")
                continue
            group = parse_group(log, block, line, number)
            continue
        if line == MAINTAINERS_ONLY:
            if block is not None:
                log.error(number, "the maintainers-only line belongs in the preamble, before the first version")
            log.maintainers_only = True
            continue
        if block is None or not line.strip():
            continue
        if group is not None:
            if line.startswith("- "):
                group.bullets.append(Bullet(number, [line]))
            elif line.startswith("  ") and line.strip() and group.bullets:
                group.bullets[-1].lines.append(line)
            else:
                log.error(number, "a group holds only `- ` bullets, continued on lines indented by two spaces")
            continue
        match = FOR_LINE.match(line)
        if match:
            if block.target is not None:
                log.error(number, "a second `For CosmoSlice` line")
            elif lines[block.line:number - 1] and any(s.strip() for s in lines[block.line:number - 1]):
                log.error(number, "the `For CosmoSlice` line must come right after the version heading")
            block.target, block.target_line = match.group(1), number
            if not APP_VERSION.match(block.target):
                log.error(number, f"`{block.target}` is not a CosmoSlice version A.B.C-D")
        elif line.startswith("- "):
            log.error(number, "a bullet outside a `### Breaking`, `### New` or `### Fixed` group")

    if not log.blocks and log.pr is not None:
        log.error(len(lines), "no `## <version> - YYYY-MM-DD {#v...}` section")
    for item in log.blocks:
        if not item.groups:
            log.error(item.line, f"version {item.version} has no Breaking, New or Fixed group")
        for grp in item.groups:
            if not grp.bullets:
                log.error(grp.line, f"the {grp.name} group of {item.version} is empty")
    return log


def parse_heading(log: Changelog, line: str, number: int) -> Block | None:
    match = VERSION_HEADING.match(line)
    if not match:
        log.error(number, "a version heading reads `## <version> - YYYY-MM-DD {#v<version, dots as dashes>}`")
        return None
    version, date, anchor_text = match.groups()
    pattern = BUNDLE if log.feature == PROFILES else SEMVER
    if not pattern.match(version):
        kind = "a bundle version NN.NN.NN.NN" if log.feature == PROFILES else "a semver version X.Y.Z"
        log.error(number, f"`{version}` is not {kind}")
        return None
    try:
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
            raise ValueError
        datetime.date.fromisoformat(date)
    except ValueError:
        log.error(number, f"`{date}` is not a date YYYY-MM-DD")
    if "v" + anchor_text != anchor(version):
        log.error(number, f"the anchor of {version} must be {{#{anchor(version)}}}")
    return Block(version, date, number)


def parse_group(log: Changelog, block: Block, line: str, number: int) -> Group | None:
    match = GROUP_HEADING.match(line)
    name = match.group(1) if match else None
    if not match or name not in GROUPS:
        log.error(number, "a group heading reads `### Breaking|New|Fixed {#v<version>-breaking|new|fixed}`")
        return None
    expected = f"{anchor(block.version)}-{name.lower()}"
    if "v" + match.group(2) != expected:
        log.error(number, f"the anchor of this group must be {{#{expected}}}")
    seen = [g.name for g in block.groups]
    if name in seen:
        log.error(number, f"a second {name} group in {block.version}")
    elif seen and GROUPS.index(name) < GROUPS.index(seen[-1]):
        log.error(number, f"the {name} group must come before {seen[-1]}: the order is Breaking, New, Fixed")
    group = Group(name, number)
    block.groups.append(group)
    return group


# --- First sentence and wrapping -------------------------------------------------------------------------------


def first_sentence(text: str) -> str:
    """The first sentence of a bullet: up to the first `.`, `!` or `?` that is followed by a space and a capital
    (or ends the text), outside code spans, links and brackets, and not the dot of an abbreviation."""
    depth, code = 0, False
    for i, char in enumerate(text):
        if char == "`":
            code = not code
        elif code:
            continue
        elif char in "([":
            depth += 1
        elif char in ")]":
            depth = max(0, depth - 1)
        elif char in ".!?" and depth == 0:
            end = i + 1
            while end < len(text) and text[end] in "\"'":
                end += 1
            rest = text[end:]
            if not rest.strip():
                return text[:end]
            if not rest.startswith(" "):
                continue
            nxt = rest.lstrip(" ")[:1]
            if not (nxt.isupper() or nxt in "`\"'([*_"):
                continue
            if char == "." and any(text[:end].endswith(abbr) for abbr in ABBREVIATIONS):
                continue
            return text[:end]
    return text


def wrap(text: str, first: str = "- ", rest: str = "  ", width: int = WIDTH) -> list[str]:
    """Greedy word wrap at `width` columns; a word longer than a line stays whole."""
    lines, current = [], first
    for word in text.split():
        prefix = first if not lines else rest
        if current != prefix and len(current) + 1 + len(word) > width:
            lines.append(current)
            current = rest + word
        else:
            current = current + word if current == prefix else current + " " + word
    lines.append(current)
    return lines


# --- Repository access ------------------------------------------------------------------------------------------


def git(root: Path, *args: str) -> str | None:
    """Output of a git command in root, or None when it fails (no repository, unknown ref or path)."""
    try:
        result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8")
    except OSError:
        return None
    return result.stdout if result.returncode == 0 else None


def list_tags(root: Path) -> set[str]:
    out = git(root, "tag", "--list")
    return set(out.split()) if out else set()


def show(root: Path, ref: str, path: Path) -> str | None:
    return git(root, "show", f"refs/tags/{ref}:{path.as_posix()}")


def app_version(root: Path) -> tuple[str, bool]:
    """(version, exact): the CosmoSlice version from version.inc and patch.txt. When patch.txt is missing and
    version.inc has three numbers, exact is False and the version is only Orca's A.B.C."""
    inc = root / VERSION_INC
    if not inc.is_file():
        raise UsageError(f"{VERSION_INC.as_posix()}: missing")
    for line in inc.read_text(encoding="utf-8").splitlines():
        match = VERSION_INC_LINE.match(line)
        if match:
            base, patch = match.groups()
            if patch is not None:
                return f"{base}-{patch}", True
            patch_file = root / PATCH_FILE
            if patch_file.is_file():
                text = patch_file.read_text(encoding="utf-8").strip()
                if not text.isdigit():
                    raise UsageError(f"{PATCH_FILE.as_posix()}: expected a number, found {text!r}")
                return f"{base}-{int(text)}", True
            return base, False
    raise UsageError(f"{VERSION_INC.as_posix()}: no set(SoftFever_VERSION \"X.Y.Z\") line")


def resolve_version(root: Path, override: str | None) -> tuple[str, bool]:
    if override:
        if not APP_VERSION.match(override):
            raise UsageError(f"--app-version {override!r} is not A.B.C-D")
        return override, True
    return app_version(root)


def features(root: Path) -> list[Changelog]:
    logs = []
    src = root / SRC
    if not src.is_dir():
        return logs
    for folder in sorted(p for p in src.iterdir() if p.is_dir()):
        path = folder / "CHANGELOG.md"
        if path.is_file():
            rel = path.relative_to(root).as_posix()
            logs.append(parse(path.read_text(encoding="utf-8"), rel, folder.name))
    return logs


# --- Assembling the global changelog ----------------------------------------------------------------------------


def released_sections(root: Path, tags: set[str]) -> dict[str, list[str]]:
    """version -> its section, verbatim from `git show v<version>:cosmyx-src/CHANGELOG.md`, for every app tag whose
    file is in this format and holds that version's section."""
    sections = {}
    for tag in tags:
        match = APP_TAG.match(tag)
        if not match:
            continue
        version = match.group(1)
        text = show(root, tag, GLOBAL)
        # A file from before these rules (same title, no preamble) is not copied: the preamble covers it.
        if not text or not text.startswith(GLOBAL_PREAMBLE + "\n"):
            continue
        lines = text.split("\n")
        for i, line in enumerate(lines):
            if line.startswith(f"## {version} - "):
                sections[version] = block_text(lines, i)
                break
    return sections


def existing_date(root: Path, version: str) -> str | None:
    """The release date the release flow already wrote into the open section, if any."""
    path = root / GLOBAL
    if not path.is_file():
        return None
    match = re.search(rf"^## {re.escape(version)} - (\d{{4}}-\d{{2}}-\d{{2}}) ", path.read_text(encoding="utf-8"),
                      re.MULTILINE)
    return match.group(1) if match else None


def open_section(logs: list[Changelog], version: str, date: str) -> list[str]:
    entries = {name: [] for name in GROUPS}
    for log in logs:
        if log.maintainers_only:
            continue
        for block in log.blocks:
            if block.target != version:
                continue
            for group in block.groups:
                for order, bullet in enumerate(group.bullets):
                    suffix = f"([#{log.pr}]({PR_URL}{log.pr}), {log.feature} {block.version})"
                    summary = bullet.text if group.name in WHOLE_GROUPS else first_sentence(bullet.text)
                    key = (log.pr or 0, log.feature, block.line, group.line, order)
                    entries[group.name].append((key, f"{summary} {suffix}"))
    head = anchor(version)
    out = [f"## {version} - {date} {{#{head}}}", "", f"Based on OrcaSlicer {version.partition('-')[0]}."]
    for name in GROUPS:
        if entries[name]:
            out += ["", f"### {name} {{#{head}-{name.lower()}}}", ""]
            for _, text in sorted(entries[name], key=lambda item: item[0]):
                out += wrap(text)
    return out


def assemble(root: Path, version: str, logs: list[Changelog], tags: set[str], release_date: str | None) -> str:
    sections = released_sections(root, tags)
    if version not in sections:
        date = release_date or existing_date(root, version) or "Unreleased"
        sections[version] = open_section(logs, version, date)
    parts = [GLOBAL_PREAMBLE]
    for key in sorted(sections, key=version_key, reverse=True):
        parts.append("\n".join(sections[key]))
    return "\n\n".join(parts) + "\n"


# --- Checking ---------------------------------------------------------------------------------------------------


def check_versions(root: Path, log: Changelog, tags: set[str], version: str, exact: bool) -> None:
    previous: Block | None = None
    above_target: Block | None = None
    history_seen: Block | None = None
    open_blocks = []
    for index, block in enumerate(log.blocks):
        if previous and version_key(block.version) >= version_key(previous.version):
            log.error(block.line, f"{block.version} must be older than {previous.version} above it: newest first")
        previous = block
        if block.target is None:
            if index == 0:
                log.error(block.line, f"the newest version {block.version} needs a `For CosmoSlice A.B.C-D.` line")
        elif APP_VERSION.match(block.target):
            if above_target and version_key(block.target) > version_key(above_target.target):
                log.error(block.target_line, f"{block.version} targets {block.target}, newer than the "
                                             f"{above_target.target} of {above_target.version} above it")
            above_target = block
        if history_seen and not block.history:
            log.error(block.line, f"{block.version} is below the history version {history_seen.version}: it must "
                                  f"target a release older than {FIRST_RELEASE}")
        if block.history:
            history_seen = history_seen or block
            continue
        tag = f"{log.feature}/v{block.version}"
        if tag not in tags:
            open_blocks.append(block)
            continue
        tagged = show(root, tag, Path(log.path))
        lines = tagged.split("\n") if tagged else []
        start = next((i for i, line in enumerate(lines) if line.startswith(f"## {block.version} - ")), None)
        if start is None:
            log.error(block.line, f"{block.version} is tagged {tag}, but the tagged file has no such section")
        elif block_text(lines, start) != block.raw:
            log.error(block.line, f"{block.version} is tagged {tag} and frozen, but it differs from the tagged "
                                  "file: put the tagged text back and add a new version")
    for extra in open_blocks[1:]:
        log.error(extra.line, f"{extra.version} has no tag {log.feature}/v{extra.version}: at most one open "
                              f"version, and {open_blocks[0].version} already is")
    if open_blocks:
        block = open_blocks[0]
        if block is not log.blocks[0]:
            log.error(block.line, f"the open version {block.version} must be the newest one")
        if block.target and APP_VERSION.match(block.target):
            if exact and block.target != version:
                log.error(block.target_line, f"the open version {block.version} targets {block.target}, but the "
                                             f"app version is {version}")
            if not exact and not block.target.startswith(version + "-"):
                log.error(block.target_line, f"the open version {block.version} targets {block.target}, but "
                                             f"version.inc is OrcaSlicer {version}")


def first_difference(a: str, b: str) -> int:
    left, right = a.split("\n"), b.split("\n")
    for number, (x, y) in enumerate(zip(left, right), 1):
        if x != y:
            return number
    return min(len(left), len(right)) + 1


def check(root: Path, override: str | None) -> list[str]:
    version, exact = resolve_version(root, override)
    tags = list_tags(root)
    logs = features(root)
    errors = []
    for log in logs:
        if not log.errors:
            check_versions(root, log, tags, version, exact)
        errors += log.errors
    path = root / GLOBAL
    if path.is_file():
        rel = GLOBAL.as_posix()
        text = path.read_text(encoding="utf-8")
        current = text.split("\n")
        for released, section in released_sections(root, tags).items():
            start = next((i for i, line in enumerate(current) if line.startswith(f"## {released} - ")), None)
            if start is None or block_text(current, start) != section:
                errors.append(f"{rel}:{(start or 0) + 1}: the released section {released} differs from tag "
                              f"v{released}: it is copied from the tag, never edited")
        if not exact:
            errors.append(f"{rel}:1: cannot assemble: no {PATCH_FILE.as_posix()} to complete the app version")
        elif any(log.errors for log in logs):
            errors.append(f"{rel}:1: not compared with the assembled changelog: fix the feature changelogs first")
        else:
            expected = assemble(root, version, logs, tags, None)
            if text != expected:
                errors.append(f"{rel}:{first_difference(text, expected)}: differs from the assembled changelog: "
                              "run `changelog.py assemble --write`")
    return errors


def release_tags(logs: list[Changelog], version: str) -> list[str]:
    return sorted(f"{log.feature}/v{block.version}" for log in logs for block in log.blocks
                  if block.target == version)


# --- Command line -----------------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="changelog.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="repository root (default: current folder)")
    commands = parser.add_subparsers(dest="command", required=True)
    cmd = commands.add_parser("assemble", help="print the global changelog, or write it with --write")
    cmd.add_argument("--write", action="store_true", help=f"write {GLOBAL.as_posix()} instead of printing it")
    cmd.add_argument("--release-date", help="date of the open version, written by the release flow")
    cmd.add_argument("--app-version", help="app version A.B.C-D, instead of version.inc and patch.txt")
    cmd = commands.add_parser("check", help="check every feature changelog and the global one")
    cmd.add_argument("--app-version", help="app version A.B.C-D, instead of version.inc and patch.txt")
    cmd = commands.add_parser("tags", help="print the feature tags to create for an app version")
    cmd.add_argument("--version", required=True, help="app version A.B.C-D")
    args = parser.parse_args(argv)
    root = args.root.resolve()

    try:
        if args.command == "tags":
            if not APP_VERSION.match(args.version):
                raise UsageError(f"--version {args.version!r} is not A.B.C-D")
            logs = features(root)
            for log in logs:
                for message in log.errors:
                    print(message, file=sys.stderr)
            if any(log.errors for log in logs):
                return 1
            for tag in release_tags(logs, args.version):
                print(tag)
            return 0
        if args.command == "check":
            errors = check(root, args.app_version)
            for message in errors:
                print(message, file=sys.stderr)
            if not errors:
                print("changelog.py: every changelog is valid")
            return 1 if errors else 0
        # assemble
        if args.release_date:
            try:
                datetime.date.fromisoformat(args.release_date)
            except ValueError:
                raise UsageError(f"--release-date {args.release_date!r} is not YYYY-MM-DD") from None
        version, exact = resolve_version(root, args.app_version)
        if not exact:
            raise UsageError(f"no {PATCH_FILE.as_posix()}: give the app version with --app-version")
        logs = features(root)
        errors = [message for log in logs for message in log.errors]
        if errors:
            for message in errors:
                print(message, file=sys.stderr)
            return 1
        text = assemble(root, version, logs, list_tags(root), args.release_date)
        if args.write:
            (root / GLOBAL).write_text(text, encoding="utf-8", newline="\n")
        else:
            sys.stdout.write(text)
        return 0
    except UsageError as error:
        print(f"changelog.py: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
