"""Exact, counted text replacements: the one row format of the colour and
product-name tables.

A text row is `{"file", "old", "new", "count"}` plus an optional `"reason"`:
`old` must occur exactly `count` times in `file` (a repository-relative
path), and every occurrence becomes `new`. Any other key is a table error.

`triage` sorts the rows of a table against the tree:

- found exactly `count` times: applied;
- found 0 times, or the file is absent (a stale row, expected when the tables
  are newer than the OrcaSlicer base being built): skipped, an info finding;
- found another number of times: not applied, a warning on a development
  build and an error on a release build (`release_level`).

`findings` turns a triage into guard findings; `apply` writes the applicable
rows. The pipeline triages the rows twice: before any write (the
pre-guards), and again on the files as the earlier stages left them, right
before it applies them, so no row is ever dropped without a finding. Rows on the same file are checked in order, each on the text left by
the applied rows before it. Patched files must be UTF-8. Matching is done on
LF text and a patched file is written back with its own dominant line ending,
so a CRLF checkout (Windows, core.autocrlf) patches exactly like an LF one.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import BrandingError, Finding, check_relative, decode_text, encode_text, release_level, tree_path

KEYS = ("file", "old", "new", "count")
OPTIONAL_KEYS = ("reason",)


@dataclass(frozen=True)
class Patch:
    file: str
    old: str
    new: str
    count: int
    reason: str = ""


def normalise(row: dict) -> Patch:
    """A Patch from a text row; raises BrandingError on a malformed row."""
    if not isinstance(row, dict):
        raise BrandingError(f"text row is not an object: {row!r}")
    missing = [key for key in KEYS if key not in row]
    if missing:
        raise BrandingError(f"text row {row!r} lacks {', '.join(missing)}")
    unknown = sorted(set(row) - set(KEYS) - set(OPTIONAL_KEYS))
    if unknown:
        raise BrandingError(f"text row {row!r}: unknown key(s) {', '.join(unknown)}")
    if not isinstance(row["old"], str) or not row["old"]:
        raise BrandingError(f"text row {row!r}: old must be a non-empty string")
    if not isinstance(row["new"], str):
        raise BrandingError(f"text row {row!r}: new must be a string")
    count = row["count"]
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        raise BrandingError(f"text row {row!r}: count must be a positive integer")
    reason = row.get("reason", "")
    if not isinstance(reason, str):
        raise BrandingError(f"text row {row!r}: reason must be a string")
    return Patch(check_relative(row["file"]), row["old"], row["new"], count, reason)


def read_text_eol(root: Path, relative: str) -> tuple[str, str]:
    """(LF text, the file's line ending). The path must be a file of the tree
    under its exact spelling (see `tree_path`)."""
    path = tree_path(root, relative)
    try:
        data = path.read_bytes()
    except OSError as error:
        raise BrandingError(f"{relative}: cannot read: {error}") from error
    try:
        return decode_text(data)
    except UnicodeDecodeError as error:
        raise BrandingError(f"{relative}: not UTF-8: {error}") from error


def read_text(root: Path, relative: str) -> str:
    """The file's text with LF line endings."""
    return read_text_eol(root, relative)[0]


@dataclass
class Triage:
    """Rows sorted by what the tree holds (see the module docstring)."""

    applicable: list = field(default_factory=list)
    stale: list = field(default_factory=list)  # [(Patch, why)]
    mismatched: list = field(default_factory=list)  # [(Patch, found)]
    # The position in the table of each applicable and each stale row, in the
    # same order. A row is identified by its position, never by its value, so
    # two equal rows of one table are judged each on its own.
    applicable_at: list = field(default_factory=list)
    stale_at: list = field(default_factory=list)


def triage(root: Path, patches: list[Patch]) -> Triage:
    """Sort `patches` against the tree. An unreadable or non-UTF-8 file, or an
    unsafe path, raises BrandingError."""
    result = Triage()
    texts: dict = {}
    for index, patch in enumerate(patches):
        if patch.file not in texts:
            # tree_path refuses an unsafe path or a case-only spelling.
            texts[patch.file] = read_text(root, patch.file) if tree_path(root, patch.file).is_file() else None
        text = texts[patch.file]
        found = 0 if text is None else text.count(patch.old)
        if text is None:
            result.stale.append((patch, "file is absent"))
            result.stale_at.append(index)
        elif found == 0:
            result.stale.append((patch, "text not found"))
            result.stale_at.append(index)
        elif found != patch.count:
            result.mismatched.append((patch, found))
        else:
            result.applicable.append(patch)
            result.applicable_at.append(index)
            texts[patch.file] = text.replace(patch.old, patch.new)
    return result


def describe(patch: Patch) -> str:
    text = f"{patch.old[:60]!r}"
    return f"{text} ({patch.reason})" if patch.reason else text


def findings(guard: str, kind: str, triaged: Triage, applicable_before=frozenset()) -> list[Finding]:
    """Info for a stale row, `release_level(kind)` for a count mismatch.

    `applicable_before` holds the positions in the table of the rows the
    pre-guards found applicable on the unbranded tree. Such a row no longer
    found as expected at apply time was not made stale by a newer OrcaSlicer
    base: an earlier stage (the overlay, another row) changed its file. The
    tables conflict with themselves, so it is reported at
    `release_level(kind)`, like any other count."""
    level = release_level(kind)
    stale = list(zip(triaged.stale, triaged.stale_at))
    result = [
        Finding(guard, level, patch.file, f"{describe(patch)}: {why} once the earlier stages had written the file; row not applied")
        for (patch, why), index in stale
        if index in applicable_before
    ]
    result += [
        Finding(guard, "info", patch.file, f"stale row skipped: {why}: {describe(patch)}")
        for (patch, why), index in stale
        if index not in applicable_before
    ]
    result += [
        Finding(
            guard,
            release_level(kind),
            patch.file,
            f"{describe(patch)} found {found} time(s), expected {patch.count}; row not applied",
        )
        for patch, found in triaged.mismatched
    ]
    return result


def plan(root: Path, patches: list[Patch]) -> dict:
    """{relative path: new text} for the applicable rows of `patches`."""
    texts: dict = {}
    for patch in triage(root, patches).applicable:
        text = texts.get(patch.file)
        if text is None:
            text = read_text(root, patch.file)
        texts[patch.file] = text.replace(patch.old, patch.new)
    return texts


def apply(root: Path, patches: list[Patch], before_write=None) -> list[str]:
    """Apply the applicable rows (see `triage`); stale and mismatched rows are
    left out. `before_write(path)` runs before each write (the pipeline backs
    the file up there). Returns the patched paths."""
    texts = plan(root, patches)
    for relative in sorted(texts):
        if before_write is not None:
            before_write(relative)
        _, eol = read_text_eol(root, relative)
        tree_path(root, relative).write_bytes(encode_text(texts[relative], eol))
    return sorted(texts)
