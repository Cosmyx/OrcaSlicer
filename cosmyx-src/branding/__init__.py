"""Cosmyx branding engine.

The OrcaSlicer tree stays untouched in git: the Cosmyx branding (vendored
images, colours, product name) is applied to the checked-out tree at build
time from the tables under `cosmyx-src/branding/`, as one step of the step
list `cosmyx_steps.py` (`cosmyx-src/branding/apply_branding.py`),
and undone locally with `revert`.

Modules:

- `manifest`: the image tables (`manifest/<group>.json`), discovery and sync.
- `overlay`: the Cosmyx images (`overlay/<repo-relative path>`).
- `textpatch`: exact, counted, all-or-nothing text replacements.
- `guards`: the checks G2-G8, run before and after apply.
- `apply`: the apply / revert pipeline and its stages.
- `cli`: the command line (`check`, `apply`, `revert`, `sync`).
- `derive`: the rasters derived from the SVG master in a pinned resvg image.

The colour stage (`colours.json`) and the product-name stage (`product-name/`)
run only when their table exists; neither is shipped yet.

The feature folder is itself the `branding` package: the build step, the
scripts and the tests put `cosmyx-src/` on `sys.path` and import `branding`.
The modules `manifest.py` and `overlay.py` sit beside the data folders
`manifest/` and `overlay/`; those folders hold no `__init__.py`, so Python
imports the modules.

The engine's state and report sit under `build/cosmyx/`, which Orca's
`.gitignore` excludes, so the build's local commit holds the branded files
only. A step that renames files must run after this one: a row whose `dest`
is gone is skipped, and the Orca image it named is no longer replaced.

Workflow: put a Cosmyx image anywhere under `cosmyx-src/branding/` and point
the row of the OrcaSlicer file it replaces at it (`src`); `just brand-apply`
brands the checkout to look at it, `just brand-revert` restores every file
byte for byte, and `just brand-check` lists every finding
(`COSMYX_BRAND_REF=refs/heads/release/x` checks as a release build). After
an upstream merge, the build report lists any new OrcaSlicer image: give it
a `src`, or run `just brand-sync` to keep it (`{"dest": ...}`).

This file holds what every module shares: paths, errors, findings, hashing,
canonical JSON and the hex colour rule. Standard library only, Python 3.9+.
"""

from __future__ import annotations

import colorsys
import fnmatch
import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from collections.abc import Iterable

# Repository-relative locations, always written with forward slashes.
BRAND_DIR = "cosmyx-src/branding"
MANIFEST_DIR = f"{BRAND_DIR}/manifest"
OVERLAY_DIR = f"{BRAND_DIR}/overlay"
COLOURS_FILE = f"{BRAND_DIR}/colours.json"
PRODUCT_NAME_DIR = f"{BRAND_DIR}/product-name"
STATE_DIR = "build/cosmyx/branding-state"
REPORT_FILE = "build/cosmyx/branding-report.json"

GROUPS = ("logos", "icons-a-m", "icons-n-z", "web")

# Files tracked by the Cosmyx fork itself, where Cosmyx colours and names may
# appear. Everything else is upstream-owned and must stay Orca-branded in git
# (guard G7). Patterns use fnmatch on the repository-relative POSIX path.
# `.github/` is Orca's own folder with a few hand edits, so it stays
# upstream-owned; the Cosmyx workflows match `*cosmyx*`. `ci.py` is the runner
# of the step list.
COSMYX_PATHS = (
    "cosmyx-src/*",
    "src/*/Cosmyx/*",
    "tests/cosmyx/*",
    "resources/cosmyx/*",
    "*cosmyx*",
    "ci.py",
    "CHANGELOG.md",
    "justfile",
)

# The teal family the Orca brand colours belong to, used when colours.json is
# absent or does not set its own `family` and `ignore`.
DEFAULT_FAMILY = {"hue": [160, 190], "min_saturation": 0.25, "min_lightness": 0.15}
DEFAULT_IGNORE = ("#00AE42", "#1F8EEA")

TEXT_FORMATS = frozenset({"svg"})


class BrandingError(Exception):
    """A table or a tree is not in the state the engine needs."""


@dataclass(frozen=True)
class Finding:
    """One guard result. `level` is `error`, `warning` or `info`; only an
    error fails apply."""

    guard: str
    level: str
    path: str
    message: str

    def as_dict(self) -> dict:
        return {"guard": self.guard, "level": self.level, "path": self.path, "message": self.message}

    def __str__(self) -> str:
        where = f" {self.path}:" if self.path else ""
        return f"{self.level}: {self.guard}{where} {self.message}"


def errors(findings: Iterable[Finding]) -> list[Finding]:
    return [finding for finding in findings if finding.level == "error"]


# ---------------------------------------------------------------- paths


# Characters and names no Windows checkout can hold. A table naming one
# validates on macOS and Linux but cannot be checked out on Windows, or (`a:b`)
# writes an NTFS alternate stream instead of the file, so every OS refuses it.
# The device names are the ones Git for Windows refuses to check out: COM and
# LPT take the digits 1-9 and the superscripts 1, 2 and 3 (COM0, LPT0 are
# free), and the console has CONIN$ and CONOUT$.
NON_PORTABLE_CHARS = frozenset('<>:"|?*')
_DEVICE_DIGITS = "123456789\u00b9\u00b2\u00b3"
RESERVED_NAMES = frozenset(
    ["CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"]
    + [f"{port}{digit}" for port in ("COM", "LPT") for digit in _DEVICE_DIGITS]
)

# Git refuses to check out a path with a `.git` component on every OS
# (core.protectNTFS and core.protectHFS, on by default): `.git` in any case,
# its Windows 8.3 short name `git~1`, either with trailing dots or spaces
# (which NTFS drops), and `.git` with the Unicode characters HFS+ ignores.
# A table row naming one would write into the repository's own metadata.
_HFS_IGNORABLE = frozenset(
    chr(code)
    for first, last in ((0x200C, 0x200F), (0x202A, 0x202E), (0x206A, 0x206F), (0xFEFF, 0xFEFF))
    for code in range(first, last + 1)
)

# The files Git reads from the checkout itself to decide how it treats the
# tree (attributes, submodules, ignore rules, author mapping), each with the
# hashed prefix of its NTFS 8.3 fallback short name, as Git's own
# is_ntfs_dot<name> checks spell them. A table row rewriting one would change
# how Git converts, diffs, ignores or fetches the tree.
_GIT_READ_FILES = {
    "gitattributes": "gi7d29",
    "gitmodules": "gi7eba",
    "gitignore": "gi250a",
    "mailmap": "maba30",
}


def _git_name(part: str) -> str:
    """`part` as Git compares it: lowercased, without the HFS+ ignorables."""
    return "".join(char for char in part if char not in _HFS_IGNORABLE).lower()


def _only_dots_and_spaces(rest: str) -> bool:
    return rest.rstrip(". ") == ""


def _is_ntfs_dot_generic(name: str, stem: str, short_prefix: str) -> bool:
    """Git's is_ntfs_dot_generic on a lowercased name: `.<stem>`, its short
    name `<first 6 of stem>~1`..`~4`, or the fallback short name: up to 6
    characters of `short_prefix`, `~`, a digit 1-9, then digits to 8
    characters; each followed by nothing but dots and spaces."""
    if name.startswith("." + stem):
        return _only_dots_and_spaces(name[len(stem) + 1 :])
    if name[:6] == stem[:6] and name[6:7] == "~" and name[7:8] in ("1", "2", "3", "4"):
        return _only_dots_and_spaces(name[8:])
    if len(name) < 8:
        return False
    index, saw_tilde = 0, False
    while index < 8:
        char = name[index]
        if saw_tilde:
            if not char.isdigit() or not char.isascii():
                return False
        elif char == "~":
            index += 1
            if name[index : index + 1] not in tuple("123456789"):
                return False
            saw_tilde = True
        elif index >= 6 or char != short_prefix[index]:
            return False
        index += 1
    return saw_tilde and _only_dots_and_spaces(name[8:])


def is_git_folder(part: str) -> bool:
    """True when Git treats the path component `part` as its `.git` folder."""
    return _git_name(part).rstrip(". ") in (".git", "git~1")


def git_reads(part: str) -> bool:
    """True when Git reads the path component `part` as one of its own files:
    `.gitattributes`, `.gitmodules`, `.gitignore` or `.mailmap`, under any
    spelling Git itself matches."""
    name = _git_name(part)
    return any(_is_ntfs_dot_generic(name, stem, prefix) for stem, prefix in _GIT_READ_FILES.items())


def portable_problem(part: str) -> str:
    """Why the path component `part` cannot exist on every OS, or ""."""
    if any(char in NON_PORTABLE_CHARS or ord(char) < 32 for char in part):
        return 'holds a control character or one of < > : " | ? *'
    if is_git_folder(part):
        return "names the .git folder, which Git refuses to check out"
    if git_reads(part):
        return "names a file Git reads from the checkout (.gitattributes, .gitmodules, .gitignore or .mailmap)"
    # Windows ignores the spaces and dots after a device name, so `CON .svg`
    # and `CON..svg` open the console just like `CON.svg`.
    if part.split(".", 1)[0].rstrip(" ").upper() in RESERVED_NAMES:
        return "is a reserved device name on Windows"
    if part.endswith((".", " ")):
        return "ends with a dot or a space"
    return ""


def check_relative(path: str) -> str:
    """Return `path` if it is a clean, portable repository-relative POSIX
    path, else raise.

    Rejected: empty, absolute (`/x`, `C:/x`, `C:x`), backslashes, `.` or `..`
    parts, empty parts and trailing slashes, and a part no checkout on macOS,
    Linux and Windows alike can hold (`portable_problem`).
    """
    if not isinstance(path, str) or not path:
        raise BrandingError(f"path must be a non-empty string: {path!r}")
    if "\\" in path:
        raise BrandingError(f"path must use forward slashes: {path!r}")
    if path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        raise BrandingError(f"path must be relative to the repository root: {path!r}")
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise BrandingError(f"path must not contain empty, '.' or '..' parts: {path!r}")
    for part in parts:
        problem = portable_problem(part)
        if problem:
            # The path is named as written (not repr'd), so a reader can search
            # the table for it; the report escapes what the log or the step
            # summary cannot show as is.
            raise BrandingError(f"path is not portable to every OS ({part!r} {problem}): {path}")
    return path


def repo_path(root: Path, relative: str) -> Path:
    """The on-disk path of a checked repository-relative path."""
    return root.joinpath(*check_relative(relative).split("/"))


def spelled_as_on_disk(root: Path, relative: str) -> bool:
    """True when every part of `relative` names an entry of its folder under
    that exact spelling. A case-insensitive macOS or Windows disk opens
    `Grey.svg` for `grey.svg` while Linux does not; comparing with the
    directory entries makes every OS see the same tree."""
    current = root
    for part in relative.split("/"):
        try:
            if part not in os.listdir(current):
                return False
        except OSError:
            return False
        current = current / part
    return True


def symlinked(base: Path, relative: str) -> bool:
    """True when `relative`, or a folder between it and `base`, is a symlink."""
    current = base
    for part in relative.split("/"):
        current = current / part
        if current.is_symlink():
            return True
    return False


def readable_tree_file(root: Path, relative: str) -> bool:
    """True when `relative` is a regular file of the tree the engine may read:
    spelled exactly as on disk (`spelled_as_on_disk`), reached through no
    symlink from `root` down (the file itself included), resolving inside
    `root`, and in no `.git` folder. A committed symlink such as
    `meta -> .git`, or one leaving the repository, would otherwise let a scan
    read the repository metadata or files outside the tree; and a
    case-insensitive or normalisation-insensitive disk (macOS, Windows) would
    open `Teal.svg` for `teal.svg`, so a path would be read on one OS and not
    on Linux, and listed under a name the tree does not have."""
    parts = relative.split("/")
    if any(is_git_folder(part) for part in parts) or not spelled_as_on_disk(root, relative):
        return False
    if symlinked(root, relative):
        return False
    path = root.joinpath(*parts)
    try:
        inside = path.resolve().relative_to(root.resolve())
    except (OSError, ValueError):
        return False
    return not any(is_git_folder(part) for part in inside.parts) and path.is_file()


def tree_files(root: Path, top: Path) -> list[str]:
    """Repository-relative POSIX paths of the regular files under `top`,
    sorted, never descending into a `.git` folder (the repository's own
    metadata is no part of the tree) nor through a symlink: a `top` that is
    or lies under a symlinked folder, is not spelled as on disk, or resolves
    outside `root` or into a `.git` folder yields nothing, and a symlinked
    file is left out.

    Only `top` gets the full `readable_tree_file` checks. Below it, the walk
    never follows a symlinked folder (they are pruned, as `.git` folders
    are), and its names come from the directory listings, so each file needs
    only its own symlink and regular-file test: checking every component
    from the root down for each file made a scope `*` about four times
    slower."""
    try:
        start = relative_posix(root, top)
    except ValueError:
        return []
    if start != ".":
        parts = start.split("/")
        if any(is_git_folder(part) for part in parts) or not spelled_as_on_disk(root, start):
            return []
        if symlinked(root, start):
            return []
        try:
            inside = top.resolve().relative_to(root.resolve())
        except (OSError, ValueError):
            return []
        if any(is_git_folder(part) for part in inside.parts):
            return []
    found = []
    for folder, subfolders, files in os.walk(top):
        subfolders[:] = [
            name for name in subfolders if not is_git_folder(name) and not os.path.islink(os.path.join(folder, name))
        ]
        prefix = relative_posix(root, Path(folder))
        prefix = "" if prefix == "." else prefix + "/"
        for name in files:
            path = os.path.join(folder, name)
            if is_git_folder(name) or os.path.islink(path) or not os.path.isfile(path):
                continue
            found.append(prefix + name)
    # Part by part, as pathlib orders paths, so `a/b` sorts before `a-b/c`.
    return sorted(found, key=lambda relative: relative.split("/"))


def tree_path(root: Path, relative: str) -> Path:
    """The on-disk path of `relative`, checked to be a real file of the tree
    under that exact spelling, for a file the engine writes into.

    Refused: a path that resolves outside `root` (a symlink escaping the
    tree), and a path whose on-disk name differs only by case (`src/file.txt`
    for `src/File.txt`): a case-insensitive macOS or Windows disk would open
    it while Linux would not, so every OS refuses it. Missing files are left
    to the caller.
    """
    path = repo_path(root, relative)
    base = root.resolve()
    try:
        path.resolve().relative_to(base)
    except ValueError:
        raise BrandingError(f"{relative}: resolves outside the repository (symlink?)") from None
    current = root
    for part in relative.split("/"):
        try:
            names = os.listdir(current)
        except OSError:
            break
        if part not in names:
            folded = [name for name in names if name.casefold() == part.casefold()]
            if folded:
                raise BrandingError(f"{relative}: the file on disk is spelled {folded[0]!r}, not {part!r}")
            break
        current = current / part
    return path


def relative_posix(root: Path, path: Path) -> str:
    return PurePosixPath(*path.relative_to(root).parts).as_posix()


def is_cosmyx_path(relative: str) -> bool:
    return any(fnmatch.fnmatchcase(relative, pattern) for pattern in COSMYX_PATHS)


# ---------------------------------------------------------------- hashing
#
# The engine itself no longer records hashes; the helpers stay for the tools
# that compare files (logo derivation checks, SVG candidates).


def file_format(path: str) -> str:
    return PurePosixPath(path).suffix.lower().lstrip(".")


def content_sha256(data: bytes, fmt: str) -> str:
    """SHA-256 of a file's content: text formats are hashed over LF bytes."""
    if fmt in TEXT_FORMATS:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


# Not called by the engine itself: kept for the plugins and guards that hash files.
def file_sha256(path: Path, fmt: str | None = None) -> str:
    return content_sha256(path.read_bytes(), fmt if fmt is not None else file_format(path.name))


# ---------------------------------------------------------------- JSON


def dump_json(data) -> str:
    """Canonical JSON: two-space indent, UTF-8, LF, trailing newline."""
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def load_json(path: Path):
    try:
        return json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise BrandingError(f"cannot read {path}: {error}") from error


def write_text(path: Path, text: str) -> None:
    """Write UTF-8 text with LF line endings on every OS."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


# ---------------------------------------------------------------- line endings
#
# A Windows checkout (core.autocrlf, the runners' default) has CRLF text files
# while the repository stores LF. Every text read and match works on LF text;
# every write puts back the file's own dominant line ending, never a mix; every
# comparison with expected content is made on LF.


def line_ending(data: bytes) -> bytes:
    """The dominant line ending of `data`: CRLF when most lines end with it."""
    crlf = data.count(b"\r\n")
    return b"\r\n" if crlf > data.count(b"\n") - crlf else b"\n"


def to_lf(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def decode_text(data: bytes, errors: str = "strict") -> tuple[str, str]:
    """(LF text, line ending) of a file's bytes."""
    return to_lf(data).decode("utf-8", errors), line_ending(data).decode("ascii")


# Not called by the engine itself: kept for the plugins that read text files.
def read_lf(path: Path, errors: str = "strict") -> str:
    """A text file's content with LF line endings, whatever is on disk."""
    return to_lf(path.read_bytes()).decode("utf-8", errors)


def encode_text(text: str, eol: str, errors: str = "strict") -> bytes:
    """LF `text` encoded with `eol` throughout (no mixed line endings)."""
    data = text.replace("\r\n", "\n").encode("utf-8", errors)
    return data if eol == "\n" else data.replace(b"\n", eol.encode("ascii"))


def same_text(path: Path, expected: str) -> bool:
    """True when the file holds `expected`, line endings aside."""
    return to_lf(path.read_bytes()) == expected.replace("\r\n", "\n").encode("utf-8")


# ---------------------------------------------------------------- git


# Variables that tell git where the repository, its index or its objects
# are: git's own `rev-parse --local-env-vars` list (what git clears before it
# runs in another repository), plus GIT_NAMESPACE. Git hooks and CI wrappers
# export some of them (pre-commit sets GIT_INDEX_FILE, a hook may set
# GIT_DIR), and `-C root` does not override them, so the engine drops them
# and `root` alone decides which repository and index are read.
# GIT_CONFIG_PARAMETERS and GIT_CONFIG_COUNT are kept on purpose: they carry
# config such as `safe.directory` that a CI may need to trust its workspace,
# and the `-c` options of `git_command` come after them, so they cannot
# change the output the engine reads.
GIT_LOCATION_ENV = (
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_CONFIG",
    "GIT_DIR",
    "GIT_GRAFT_FILE",
    "GIT_IMPLICIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_NAMESPACE",
    "GIT_NO_REPLACE_OBJECTS",
    "GIT_OBJECT_DIRECTORY",
    "GIT_PREFIX",
    "GIT_REPLACE_REF_BASE",
    "GIT_SHALLOW_FILE",
    "GIT_WORK_TREE",
)


def git_env() -> dict:
    """The environment of a git call the engine makes: os.environ without
    GIT_LOCATION_ENV, so `-C root` always decides which repository is read."""
    return {name: value for name, value in os.environ.items() if name not in GIT_LOCATION_ENV}


def git_command(root: Path, *args: str) -> list[str]:
    """The argv of a git call in `root` whose output the engine reads. Run it
    with `env=git_env()`.

    The `-c` options override the user's and the system's git config (and
    GIT_CONFIG_COUNT): colour off, so `color.ui=always` or `color.grep=always`
    never wraps a path in ANSI escapes; `core.quotePath=false`, so a path is
    printed as stored; `grep.fullName=false`, so `git grep` prints paths
    relative to `root` like `ls-files` does. `--no-pager` keeps a pager out
    even on a terminal. Paths are read and given relative to `root` (never
    `--full-name`), so a root below the top of its repository is searched and
    patched as itself."""
    return [
        "git",
        "--no-pager",
        "-c",
        "color.ui=never",
        "-c",
        "color.grep=never",
        "-c",
        "core.quotePath=false",
        "-c",
        "grep.fullName=false",
        "-C",
        str(root),
        *args,
    ]


# ---------------------------------------------------------------- colours

# The hex rule of the frozen contract: `#RRGGBB` in any case, not followed by
# another hex digit (so `#RRGGBBAA` matches its first six digits and keeps the
# alpha), never inside an `href`, a `url(...)` reference or base64 data.
HEX_RE = re.compile(r"#([0-9A-Fa-f]{6})(?:[0-9A-Fa-f]{2})?(?![0-9A-Fa-f])")
_SKIP_BEFORE_RE = re.compile(r"(?:href\s*=\s*[\"']?|url\(\s*[\"']?)$", re.IGNORECASE)
_BASE64_RE = re.compile(r"base64,[A-Za-z0-9+/=\s]+")


def find_hexes(text: str) -> list[str]:
    """Every brand-relevant `#RRGGBB` colour in `text`, uppercased, in order."""
    text = _BASE64_RE.sub("base64,", text)
    found = []
    for match in HEX_RE.finditer(text):
        before = text[max(0, match.start() - 16) : match.start()]
        if _SKIP_BEFORE_RE.search(before):
            continue
        found.append("#" + match.group(1).upper())
    return found


def in_family(hex_colour: str, family: dict | None = None, ignore: Iterable[str] = DEFAULT_IGNORE) -> bool:
    """True when `#RRGGBB` belongs to the teal family (HSL hue, saturation, lightness)."""
    family = family or DEFAULT_FAMILY
    colour = hex_colour.upper()
    if colour in {item.upper() for item in ignore}:
        return False
    red, green, blue = (int(colour[i : i + 2], 16) / 255.0 for i in (1, 3, 5))
    hue, lightness, saturation = colorsys.rgb_to_hls(red, green, blue)
    low, high = family["hue"]
    return (
        low <= hue * 360.0 <= high
        and saturation >= family["min_saturation"]
        and lightness >= family["min_lightness"]
    )


# ---------------------------------------------------------------- ref policy


def ref_kind(env: dict | None = None) -> str:
    """Classify the build: `release` (release/* branches and tags) or `development`.

    Both brand the same way. The kind sets the level of the findings a
    release must not ship with (`release_level`) and is passed to the stage
    plugins.

    Pull requests are always `development`, whatever branch they target.
    `COSMYX_BRAND_REF` (a full ref such as `refs/tags/v1`) overrides the
    GitHub variables, for local runs and tests; it is stripped, and a blank
    value counts as unset so it never hides GITHUB_REF.
    """
    env = os.environ if env is None else env
    override = env.get("COSMYX_BRAND_REF", "").strip()
    if override:
        ref = override
    else:
        if env.get("GITHUB_EVENT_NAME", "").startswith("pull_request"):
            return "development"
        ref = env.get("GITHUB_REF", "")
    if ref.startswith(("refs/tags/", "refs/heads/release/")):
        return "release"
    return "development"


def release_level(kind: str) -> str:
    """Level of a finding that a release must not ship with but a development
    build may: `error` on a release build (it refuses the build), `warning`
    otherwise. Either way the finding is listed in the build report."""
    return "error" if kind == "release" else "warning"
