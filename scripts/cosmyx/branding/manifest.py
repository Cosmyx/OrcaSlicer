"""The branding image tables: `cosmyx-src/branding/manifest/<group>.json`.

Each file is `{"schema": 2, "group": "<group>", "rows": [...]}` with rows
sorted by `dest`. A row is one of:

- `{"dest": "<repo path>", "src": "<path under cosmyx-src/branding/>"}`: the
  build copies the bytes of `src` over `dest`. `src` may have any name (it is
  how a Cosmyx image is renamed to what OrcaSlicer expects), but the same
  extension as `dest`: bytes are copied, never converted.
- `{"dest": "<repo path>"}`: an OrcaSlicer image that is known and kept.

`usage` (a free-text note shown in the review tables) is the only other field
allowed. Anything else, a path no checkout on every OS can hold
(`check_relative`), a `dest` that is a symlink or under a symlinked folder,
and a `src` file that is missing, a symlink, or with another extension than
`dest`, is a table error. Tables written in the older
schema 1 (`path`, `status`, hashes...) are refused.

`brand-sync` adds `{"dest": ...}` for every new OrcaSlicer image and never
writes a `src`.

Groups: `logos` holds the branding images (found by LOGO_PATTERNS), `web` the
teal SVGs under resources/web, `icons-a-m` and `icons-n-z` the teal SVGs under
resources/images split on the first letter of the path below that folder.
"""

from __future__ import annotations

import fnmatch
import re
import struct
from dataclasses import dataclass
from pathlib import Path

from . import (
    DEFAULT_IGNORE,
    GROUPS,
    BRAND_DIR,
    MANIFEST_DIR,
    BrandingError,
    check_relative,
    dump_json,
    file_format,
    find_hexes,
    in_family,
    load_json,
    relative_posix,
    repo_path,
    symlinked,
    write_text,
)

SCHEMA = 2
ROW_KEYS = ("dest", "src", "usage")
FORMATS = ("svg", "png", "ico", "icns", "gif")

# Branding images, found by name so that a new upstream variant (for example
# another OrcaSlicer_* size) is reported until it has a row.
LOGO_PATTERNS = (
    "resources/Icon.icns",
    "resources/images/OrcaSlicer*",
    "resources/images/splash_logo*",
    "resources/images/studio_logo*",
    "resources/images/stl.icns",
    "resources/images/gcode.icns",
    "resources/web/image/logo*",
    "scripts/msix/assets/*",
)
TEAL_ROOTS = ("resources/images", "resources/web")


# ---------------------------------------------------------------- rows


def new_row(dest: str) -> dict:
    """The row `brand-sync` writes for a new OrcaSlicer image."""
    return {"dest": dest}


def src_path(root: Path, src: str) -> Path:
    """The on-disk path of a row's `src`, relative to cosmyx-src/branding/."""
    return repo_path(root, f"{BRAND_DIR}/{src}")


def symlink_in(root: Path, src: str) -> bool:
    """True when `src`, or a folder between it and cosmyx-src/branding/, is a
    symlink. Git checks a symlink out as a plain text file holding its target
    on Windows, so its content would differ by OS."""
    return symlinked(repo_path(root, BRAND_DIR), src)


def is_logo_path(path: str) -> bool:
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in LOGO_PATTERNS) and file_format(path) in FORMATS


def group_for(path: str) -> str:
    """The group a new row goes to."""
    if is_logo_path(path):
        return "logos"
    if path.startswith("resources/web/"):
        return "web"
    if path.startswith("resources/images/"):
        first = path[len("resources/images/") :][:1].lower()
        return "icons-n-z" if "n" <= first <= "z" else "icons-a-m"
    return "logos"


def group_allows(group: str, path: str) -> bool:
    """Whether `path` may live in `group` (rows are never moved by sync)."""
    if group == "logos":
        return True
    return group_for(path) == group


# ---------------------------------------------------------------- tables


@dataclass
class Manifest:
    """Every group's rows, keyed by group name."""

    groups: dict

    def rows(self):
        for group in GROUPS:
            for row in self.groups.get(group, []):
                yield group, row

    def by_dest(self) -> dict:
        return {row["dest"]: (group, row) for group, row in self.rows()}

    def count(self) -> dict:
        return {group: len(self.groups.get(group, [])) for group in GROUPS}


def manifest_file(root: Path, group: str) -> Path:
    return repo_path(root, f"{MANIFEST_DIR}/{group}.json")


def serialise(group: str, rows: list) -> str:
    """A group file: rows sorted by `dest`, fields in ROW_KEYS order."""
    ordered = sorted(rows, key=lambda row: row["dest"])
    return dump_json({"schema": SCHEMA, "group": group, "rows": [{k: r[k] for k in ROW_KEYS if k in r} for r in ordered]})


def load(root: Path) -> Manifest:
    """Read every group file. A missing file is an empty group. Rows are
    returned as written; `validate` (guard G6) checks them."""
    groups = {}
    for group in GROUPS:
        path = manifest_file(root, group)
        if not path.is_file():
            groups[group] = []
            continue
        data = load_json(path)
        if not isinstance(data, dict) or not isinstance(data.get("rows"), list):
            raise BrandingError(f"{path}: expected an object with a 'rows' list")
        if data.get("schema") != SCHEMA:
            raise BrandingError(f"{MANIFEST_DIR}/{group}.json: schema {data.get('schema')!r}, expected {SCHEMA} (schema 2, see wiki/cosmyx/branding.md)")
        rows = data["rows"]
        if not all(isinstance(row, dict) and isinstance(row.get("dest"), str) for row in rows):
            raise BrandingError(f"{MANIFEST_DIR}/{group}.json: every row needs a 'dest' string")
        groups[group] = rows
    return Manifest(groups)


def save(root: Path, manifest: Manifest) -> None:
    for group in GROUPS:
        write_text(manifest_file(root, group), serialise(group, manifest.groups.get(group, [])))


def validate(root: Path) -> list[str]:
    """Problems that keep the tables from being used: a missing or malformed
    file, an older schema, a row with an unknown field, an unclean,
    non-portable, symlinked or duplicate `dest`, unsorted rows, a row in the wrong group, a `src` that is
    missing, a symlink, or with another extension than `dest`.

    Returns human-readable messages; empty when the tables are sound.
    """
    problems = []
    seen = {}
    # Paths that differ only by case name one file on macOS and Windows.
    folded: dict = {}
    for group in GROUPS:
        path = manifest_file(root, group)
        name = f"{group}.json"
        if not path.is_file():
            problems.append(f"{MANIFEST_DIR}/{name} is missing")
            continue
        try:
            data = load_json(path)
        except BrandingError as error:
            problems.append(str(error))
            continue
        if not isinstance(data, dict) or data.get("group") != group:
            problems.append(f"{name}: expected schema {SCHEMA} and group {group!r}")
            continue
        if data.get("schema") != SCHEMA:
            problems.append(f"{name}: schema {data.get('schema')!r}, expected {SCHEMA} (schema 2, see wiki/cosmyx/branding.md)")
            continue
        rows = data.get("rows")
        if not isinstance(rows, list):
            problems.append(f"{name}: 'rows' must be a list")
            continue
        own = []
        for row in rows:
            row_problems = validate_row(root, group, row)
            own.extend(f"{name}: {message}" for message in row_problems)
            if row_problems:
                continue
            dest = row["dest"]
            if dest in seen:
                own.append(f"{dest} is listed in {seen[dest]} and {group}")
            else:
                other = folded.get(dest.casefold())
                if other is not None:
                    own.append(f"{dest} ({group}) and {other[0]} ({other[1]}) differ only by case")
                folded[dest.casefold()] = (dest, group)
            seen[dest] = group
        dests = [row.get("dest") for row in rows if isinstance(row, dict)]
        if dests != sorted(dests, key=str):
            own.append(f"{name}: rows are not sorted by dest")
        problems.extend(own)
    return problems


def validate_row(root: Path, group: str, row) -> list[str]:
    if not isinstance(row, dict):
        return [f"row is not an object: {row!r}"]
    unknown = sorted(set(row) - set(ROW_KEYS))
    if unknown:
        return [f"row {row.get('dest', row.get('path'))!r}: unknown field(s) {', '.join(unknown)} (schema 2, see wiki/cosmyx/branding.md)"]
    dest = row.get("dest")
    try:
        check_relative(dest)
    except BrandingError as error:
        return [f"dest: {error}"]
    if symlinked(root, dest):
        return [f"{dest}: dest is a symlink or under a symlinked folder; the overlay writes only regular files of the tree"]
    if not group_allows(group, dest):
        return [f"{dest}: belongs to group {group_for(dest)}, not {group}"]
    if "usage" in row and not isinstance(row["usage"], str):
        return [f"{dest}: usage must be a string"]
    if "src" not in row:
        return []
    src = row["src"]
    try:
        check_relative(src)
    except BrandingError as error:
        return [f"{dest}: src: {error}"]
    if symlink_in(root, src):
        return [f"{dest}: src {src} is a symlink; commit the file itself"]
    if not src_path(root, src).is_file():
        return [f"{dest}: src {src} does not exist under {BRAND_DIR}"]
    if file_format(src) != file_format(dest):
        return [f"{dest}: src {src} is not a .{file_format(dest)} file; bytes are copied, not converted"]
    return []


# ---------------------------------------------------------------- discovery


def walk_files(root: Path, top: str):
    base = repo_path(root, top)
    if not base.is_dir():
        return
    for path in sorted(base.rglob("*")):
        if path.is_file():
            yield relative_posix(root, path)


def is_teal_svg(path: Path, family: dict | None = None, ignore=DEFAULT_IGNORE) -> bool:
    try:
        text = path.read_bytes().decode("utf-8", "replace")
    except OSError:
        return False
    return any(in_family(colour, family, ignore) for colour in find_hexes(text))


def discover(root: Path, family: dict | None = None, ignore=DEFAULT_IGNORE) -> dict:
    """Upstream files that need a row: {path: group}."""
    found = {}
    for top in TEAL_ROOTS:
        for path in walk_files(root, top):
            if path.lower().endswith(".svg") and is_teal_svg(repo_path(root, path), family, ignore):
                found[path] = group_for(path)
    # Logo patterns are shallow: only the folders they name are listed.
    for folder in sorted({pattern.rsplit("/", 1)[0] for pattern in LOGO_PATTERNS}):
        directory = repo_path(root, folder)
        if not directory.is_dir():
            continue
        for entry in sorted(directory.iterdir()):
            relative = relative_posix(root, entry)
            if entry.is_file() and is_logo_path(relative):
                found[relative] = "logos"
    return found


# ---------------------------------------------------------------- image sizes


def _png_size(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        width, height = struct.unpack(">II", data[16:24])
        return f"{width}x{height}"
    return ""


def _gif_size(data: bytes) -> str:
    if data[:4] == b"GIF8" and len(data) >= 10:
        width, height = struct.unpack("<HH", data[6:10])
        return f"{width}x{height}"
    return ""


def _ico_size(data: bytes) -> str:
    if len(data) < 6 or data[:4] != b"\x00\x00\x01\x00":
        return ""
    (count,) = struct.unpack("<H", data[4:6])
    sizes = []
    for index in range(count):
        entry = data[6 + 16 * index : 22 + 16 * index]
        if len(entry) < 16:
            break
        sizes.append(entry[0] or 256)
    return ",".join(str(size) for size in sorted(set(sizes)))


def _svg_size(data: bytes) -> str:
    text = data[:4096].decode("utf-8", "replace")
    tag = re.search(r"<svg\b[^>]*>", text, re.DOTALL)
    if not tag:
        return ""
    view_box = re.search(r"viewBox\s*=\s*[\"']([^\"']+)[\"']", tag.group(0))
    if view_box:
        parts = view_box.group(1).replace(",", " ").split()
        if len(parts) == 4:
            return f"{_number(parts[2])}x{_number(parts[3])}"
    width = re.search(r"\bwidth\s*=\s*[\"']([0-9.]+)", tag.group(0))
    height = re.search(r"\bheight\s*=\s*[\"']([0-9.]+)", tag.group(0))
    if width and height:
        return f"{_number(width.group(1))}x{_number(height.group(1))}"
    return ""


def _number(text: str) -> str:
    try:
        value = float(text)
    except ValueError:
        return text
    return str(int(value)) if value == int(value) else f"{value:g}"


def image_size(path: Path) -> str:
    try:
        data = path.read_bytes()
    except OSError:
        return ""
    fmt = file_format(path.name)
    if fmt == "png":
        return _png_size(data)
    if fmt == "gif":
        return _gif_size(data)
    if fmt == "ico":
        return _ico_size(data)
    if fmt == "icns":
        return "multi"
    if fmt == "svg":
        return _svg_size(data)
    return ""


# ---------------------------------------------------------------- sync


def sync(root: Path, family: dict | None = None, ignore=DEFAULT_IGNORE) -> dict:
    """Bring the tables in line with the (un-branded) tree. Returns counts.

    - adds `{"dest": ...}` for every discovered OrcaSlicer image without a row
      (never a `src`: which Cosmyx image goes where is written by hand);
    - drops a row without `src` whose `dest` the tree no longer has;
    - keeps every other row exactly as written.
    """
    manifest = load(root)
    discovered = discover(root, family, ignore)
    stats = {"added": 0, "dropped": 0}
    result = {group: [] for group in GROUPS}
    known = set()
    for group, row in manifest.rows():
        known.add(row["dest"])
        if "src" not in row and not repo_path(root, row["dest"]).is_file():
            stats["dropped"] += 1
            continue
        result[group].append(row)
    for dest in sorted(set(discovered) - known):
        try:
            result[discovered[dest]].append(new_row(check_relative(dest)))
        except BrandingError:
            continue
        stats["added"] += 1
    save(root, Manifest(result))
    stats.update(load(root).count())
    return stats
