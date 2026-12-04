"""The branding image tables: `cosmyx-src/branding/manifest/<group>.json`.

Each file is `{"schema": 1, "group": "<group>", "rows": [...]}` with rows
sorted by path. A row names one target path: the repository-relative POSIX
path of an OrcaSlicer image.

- When `overlay/<path>` exists, the build copies it over the target (when the
  tree has the target; otherwise the row is skipped and reported).
- When it does not, the row only records an OrcaSlicer image that is known
  and kept as it is.

A row needs `path` only; `brand-sync` writes `{"path": ...}`. Any other field
(the `status`, hashes, `size`, `usage`, `kind`, `source`, `format` of older
tables) is accepted, kept as written and ignored by the engine, except
`usage`, which the review tables show when present.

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
    MANIFEST_DIR,
    OVERLAY_DIR,
    BrandingError,
    check_relative,
    dump_json,
    file_format,
    find_hexes,
    in_family,
    load_json,
    relative_posix,
    repo_path,
    write_text,
)

SCHEMA = 1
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


def new_row(path: str) -> dict:
    """The row `brand-sync` writes for a new target."""
    return {"path": path}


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

    def by_path(self) -> dict:
        return {row["path"]: (group, row) for group, row in self.rows()}

    def count(self) -> dict:
        return {group: len(self.groups.get(group, [])) for group in GROUPS}


def manifest_file(root: Path, group: str) -> Path:
    return repo_path(root, f"{MANIFEST_DIR}/{group}.json")


def serialise(group: str, rows: list) -> str:
    """A group file: rows sorted by path, `path` first, other fields kept."""
    ordered = sorted(rows, key=lambda row: row["path"])
    return dump_json({"schema": SCHEMA, "group": group, "rows": [{"path": r["path"], **r} for r in ordered]})


def load(root: Path) -> Manifest:
    """Read every group file. A missing file is an empty group."""
    groups = {}
    for group in GROUPS:
        path = manifest_file(root, group)
        if not path.is_file():
            groups[group] = []
            continue
        data = load_json(path)
        if not isinstance(data, dict) or not isinstance(data.get("rows"), list):
            raise BrandingError(f"{path}: expected an object with a 'rows' list")
        groups[group] = data["rows"]
    return Manifest(groups)


def save(root: Path, manifest: Manifest) -> None:
    for group in GROUPS:
        write_text(manifest_file(root, group), serialise(group, manifest.groups.get(group, [])))


def validate(root: Path) -> list[str]:
    """Problems that keep the tables from being read: a missing or malformed
    file, a row without a clean path, duplicate or unsorted paths, a row in the
    wrong group. Fields other than `path` are not checked.

    Returns human-readable messages; empty when the tables are sound.
    """
    problems = []
    seen = {}
    # Paths that differ only by case name one file on macOS and Windows.
    folded: dict = {}
    for group in GROUPS:
        path = manifest_file(root, group)
        if not path.is_file():
            problems.append(f"{MANIFEST_DIR}/{group}.json is missing")
            continue
        try:
            data = load_json(path)
        except BrandingError as error:
            problems.append(str(error))
            continue
        if not isinstance(data, dict) or data.get("schema") != SCHEMA or data.get("group") != group:
            problems.append(f"{group}.json: expected schema {SCHEMA} and group {group!r}")
            continue
        rows = data.get("rows")
        if not isinstance(rows, list):
            problems.append(f"{group}.json: 'rows' must be a list")
            continue
        own = []
        for row in rows:
            row_problems = validate_row(group, row)
            own.extend(f"{group}.json: {message}" for message in row_problems)
            if row_problems:
                continue
            if row["path"] in seen:
                own.append(f"{row['path']} is listed in {seen[row['path']]} and {group}")
            else:
                other = folded.get(row["path"].casefold())
                if other is not None:
                    own.append(f"{row['path']} ({group}) and {other[0]} ({other[1]}) differ only by case")
                folded[row["path"].casefold()] = (row["path"], group)
            seen[row["path"]] = group
        paths = [row.get("path") for row in rows if isinstance(row, dict)]
        if paths != sorted(paths, key=str):
            own.append(f"{group}.json: rows are not sorted by path")
        problems.extend(own)
    return problems


def validate_row(group: str, row) -> list[str]:
    if not isinstance(row, dict):
        return [f"row is not an object: {row!r}"]
    path = row.get("path")
    try:
        check_relative(path)
    except BrandingError as error:
        return [str(error)]
    if not group_allows(group, path):
        return [f"{path}: belongs to group {group_for(path)}, not {group}"]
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


def overlay_files(root: Path) -> list[str]:
    """Repository-relative paths that have an overlay file (`.gitkeep` excluded)."""
    base = repo_path(root, OVERLAY_DIR)
    if not base.is_dir():
        return []
    result = []
    for path in sorted(base.rglob("*")):
        if path.is_file() and path.name != ".gitkeep":
            result.append(relative_posix(base, path))
    return result


def overlay_path(root: Path, path: str) -> Path:
    return repo_path(root, f"{OVERLAY_DIR}/{path}")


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

    - adds a row for every discovered OrcaSlicer image and every overlay file
      without one;
    - drops a row that has neither an overlay file nor a target in the tree;
    - keeps every other row exactly as written, older fields included.
    """
    manifest = load(root)
    discovered = discover(root, family, ignore)
    overlays = set(overlay_files(root))
    stats = {"added": 0, "dropped": 0}
    result = {group: [] for group in GROUPS}
    known = set()
    for group, row in manifest.rows():
        path = row["path"]
        known.add(path)
        if path not in overlays and not repo_path(root, path).is_file():
            stats["dropped"] += 1
            continue
        result[group].append(row)
    for path in sorted((set(discovered) | overlays) - known):
        try:
            result[discovered.get(path) or group_for(path)].append(new_row(check_relative(path)))
        except BrandingError:
            continue
        stats["added"] += 1
    save(root, Manifest(result))
    stats.update(load(root).count())
    return stats
