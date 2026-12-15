"""The rename tables of `cosmyx-src/rename/`, read and checked.

Each file is `{"schema": 1, "rows": [...]}`.

- `patches.json`: `{"file", "old", "new", "count", "reason"}`, an exact text
  replacement in one file, for what is not a string of the interface: build
  and packaging files, the display-name macros, the machine-read sites that
  must keep the app key, the setup-guide pages.
- `rename.json`: `{"old", "new"}`, a text of the interface. Every C++ literal
  (adjacent literals joined) and every hint whose value is `old` becomes
  `new`, and so does the msgid `old` in the template and every catalogue,
  whose translations get the new name too.
- `inflections.json`: `{"language", "old", "new"}`, in the translations of
  one catalogue language, the exact text `old` (an inflected name, or a phrase
  around the name whose words must change with it) becomes `new`. Written by
  a speaker of that language: an inflection is never guessed.
- `allowlist.json`: `{"msgid", "reason"}` or `{"file", "literal", "reason"}`,
  a text that keeps the upstream name on purpose. It only quiets the residue
  report.

A malformed row is a RenameError: the tables are ours, so a broken one is a
bug to fix, not drift.
"""

from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath

from .files import RenameError
from .tokens import CLOUD_NAME, CLOUD_TOKEN, NEW_NAME, TOKEN, has_cloud_token, has_token

TABLE_DIR = "cosmyx-src/rename"
_LANGUAGE = re.compile(r"[a-z]{2,3}(?:_[A-Z]{2})?")
# Every inflected form of the new name starts with this stem.
NEW_STEM = NEW_NAME[:-1]


def load(root: Path, name: str) -> list:
    path = root / TABLE_DIR / f"{name}.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RenameError(f"{TABLE_DIR}/{name}.json: {error}") from error
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("rows"), list):
        raise RenameError(f'{TABLE_DIR}/{name}.json: expected {{"schema": 1, "rows": [...]}}')
    return data["rows"]


def _keys(row, required: tuple, optional: tuple = ()) -> dict:
    if not isinstance(row, dict) or any(not isinstance(row.get(key), str) or not row[key] for key in required if key != "count"):
        raise RenameError(f"row needs non-empty string {required}: {row!r}")
    unknown = set(row) - set(required) - set(optional)
    if unknown:
        raise RenameError(f"row has unknown key(s) {sorted(unknown)}: {row!r}")
    return row


def patch_rows(rows: list) -> list[dict]:
    for row in rows:
        _keys(row, ("file", "old", "new", "count", "reason"))
        count = row.get("count")
        if not isinstance(count, int) or isinstance(count, bool) or count < 1:
            raise RenameError(f"patch row count must be a positive integer: {row!r}")
        path = PurePosixPath(row["file"])
        if path.is_absolute() or ".." in path.parts or "\\" in row["file"]:
            raise RenameError(f"patch row file must be a relative POSIX path: {row!r}")
    return rows


def rename_rows(rows: list) -> dict:
    """{old: new}: no identity, no duplicate, no chain."""
    mapping: dict = {}
    for row in rows:
        _keys(row, ("old", "new"))
        old, new = row["old"], row["new"]
        if old == new:
            raise RenameError(f"rename row with identical old and new: {old!r}")
        if not has_token(old) and not has_cloud_token(old):
            raise RenameError(f"rename row old does not name the upstream product or its cloud: {old!r}")
        if NEW_NAME not in new and CLOUD_NAME not in new:
            raise RenameError(f"rename row new does not name {NEW_NAME} or {CLOUD_NAME}: {new!r}")
        if old in mapping:
            raise RenameError(f"duplicate rename old: {old!r}")
        mapping[old] = new
    news = list(mapping.values())
    duplicates = sorted({new for new in news if news.count(new) > 1})
    if duplicates:
        raise RenameError(f"duplicate rename new: {duplicates!r}")
    chained = sorted(set(mapping) & set(news))
    if chained:
        raise RenameError(f"rename chain (a new text is also an old one): {chained!r}")
    return mapping


def inflection_rows(rows: list) -> list[dict]:
    """`old` names the upstream product (inflected, or in a phrase: never the
    bare plain name) or its cloud; `new` names neither and carries the new
    stem; one row per (language, old)."""
    seen = set()
    for row in rows:
        _keys(row, ("language", "old", "new"))
        language, old, new = row["language"], row["old"], row["new"]
        if not _LANGUAGE.fullmatch(language):
            raise RenameError(f"inflection row language must be a catalogue folder such as cs or pt_BR: {row!r}")
        if old != old.strip():
            raise RenameError(f"inflection row old has leading or trailing space: {old!r}")
        if CLOUD_TOKEN.search(old):
            if CLOUD_TOKEN.fullmatch(old):
                raise RenameError(f"inflection row old is the plain cloud name, which needs no row: {old!r}")
            if TOKEN.search(new) or CLOUD_TOKEN.search(new) or CLOUD_NAME not in new:
                raise RenameError(f"inflection row new must name {CLOUD_NAME} and not the upstream names: {new!r}")
        else:
            match = TOKEN.fullmatch(old)
            if not TOKEN.search(old) or (match and not match.group("suffix")):
                raise RenameError(f"inflection row old must be an inflected name or a phrase around the name: {old!r}")
            if TOKEN.search(new) or NEW_STEM not in new:
                raise RenameError(f"inflection row new must name {NEW_NAME} and not the upstream product: {new!r}")
        if (language, old) in seen:
            raise RenameError(f"duplicate inflection row: {language} {old!r}")
        seen.add((language, old))
    return rows


def allow_rows(rows: list) -> tuple[set, set]:
    """(kept msgids, kept (file, literal) pairs)."""
    msgids, literals = set(), set()
    for row in rows:
        if isinstance(row, dict) and "msgid" in row:
            msgids.add(_keys(row, ("msgid", "reason"))["msgid"])
        else:
            _keys(row, ("file", "literal", "reason"))
            literals.add((row["file"], row["literal"]))
    return msgids, literals
