"""Rename the product OrcaSlicer to CosmoSlice in a checkout (decision 0132).

`run(root)` applies the tables of `cosmyx-src/rename/` (see `tables`), in
this order:

1. the patch rows, exact text replacements in build, packaging and resource
   files;
2. the rename rows, in every C++ literal under `src/` (Cosmyx folders left
   out) and every hint, and as msgids in the template and every catalogue,
   with the product name in their translations (decision 0134);
3. then it reports, never fails on, what the tables do not cover
   (decision 0135): stale rows, translations that keep an inflected name for
   want of an inflection row, and visible texts that still name the product.

It is idempotent: a second run finds nothing left to rename and changes no
byte. Only a malformed table or an unreadable input stops it (RenameError).
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from . import cpp, hints, po, tables
from .files import RenameError, read, write
from .tokens import inflection_map, unresolved, visible_name

SOURCE_DIR = "src"
CATALOGUE_DIR = "localization/i18n"
CPP_SUFFIXES = frozenset({".cpp", ".hpp", ".h", ".mm", ".c", ".cc", ".cxx", ".hxx"})
# A file without these cannot name either product.
_CANDIDATE = re.compile(r"Orc|ORCA|CosmoSlice")

__all__ = ["RenameError", "run"]


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def apply_patches(root: Path, rows: list, report: list) -> int:
    """Apply the patch rows; returns how many were applied.

    A row whose `old` is found `count` times is applied. A row whose `new` is
    already there was applied before (a second run). A row whose file or text
    is absent is stale, and one found another number of times is left out:
    both are reported."""
    by_file: dict = {}
    for row in rows:
        by_file.setdefault(row["file"], []).append(row)
    applied = 0
    for relative, file_rows in sorted(by_file.items()):
        path = root / relative
        if not path.is_file():
            report += [f"stale patch row (file absent): {relative}: {row['old'][:60]!r}" for row in file_rows]
            continue
        text, eol = read(path)
        original = text
        for row in file_rows:
            old, new, count = row["old"], row["new"], row["count"]
            # When old is part of new, a second run still finds old: look for
            # new first. Otherwise new may be part of old: look for old first.
            done = text.count(new) >= count
            found = text.count(old)
            if (old in new and done) or (old not in new and not found and done):
                continue
            if found == count:
                text = text.replace(old, new)
                applied += 1
            elif found == 0:
                report.append(f"stale patch row (text absent): {relative}: {old[:60]!r}")
            else:
                report.append(f"patch row left out: {relative}: {old[:60]!r} found {found} times, expected {count}")
        if text != original:
            write(path, text, eol)
    return applied


def source_files(root: Path) -> list[Path]:
    base = root / SOURCE_DIR
    found = []
    for path in sorted(base.rglob("*")) if base.is_dir() else []:
        if path.suffix in CPP_SUFFIXES and "Cosmyx" not in path.relative_to(root).parts and path.is_file():
            found.append(path)
    return found


def catalogue_files(root: Path) -> list[tuple[Path, str | None]]:
    """(path, language) of the template(s) (language None) and every
    `<lang>/*.po`; the language is the catalogue's folder name."""
    base = root / CATALOGUE_DIR
    if not base.is_dir():
        return []
    pots = [(path, None) for path in sorted(base.glob("*.pot"))]
    return pots + [(path, path.parent.name) for path in sorted(base.glob("*/*.po"))]


def run(root: Path, out=print) -> int:
    root = Path(root)
    patches = tables.patch_rows(tables.load(root, "patches"))
    mapping = tables.rename_rows(tables.load(root, "rename"))
    inflection_list = tables.inflection_rows(tables.load(root, "inflections"))
    inflections = inflection_map(inflection_list)
    kept_msgids, kept_literals = tables.allow_rows(tables.load(root, "allowlist"))
    report: list[str] = []

    patched = apply_patches(root, patches, report)

    # Literals and hints, renamed in memory first, then written.
    hits: Counter = Counter()
    literal_texts: Counter = Counter()
    residue_literals: list[str] = []
    sources = 0
    for path in source_files(root):
        text, eol = read(path, "surrogateescape")
        if not _CANDIDATE.search(text):
            continue
        new_text, counts = cpp.rename(text, mapping, _relative(root, path))
        hits.update(counts)
        if counts:
            write(path, new_text, eol, "surrogateescape")
            sources += 1
        for group in cpp.groups(new_text):
            literal_texts[group.value] += 1
            for piece in group.pieces:
                if (
                    visible_name(piece.raw)
                    and not piece.is_log
                    and not piece.is_include
                    and (_relative(root, path), piece.raw) not in kept_literals
                    and group.value not in kept_msgids
                ):
                    residue_literals.append(f"{_relative(root, path)}:{piece.line}: {piece.raw[:80]!r}")
    hint_path = root / hints.HINTS_FILE
    if hint_path.is_file():
        text, eol = read(hint_path)
        new_text, counts = hints.rename_hints(text, mapping)
        hits.update(counts)
        if counts:
            write(hint_path, new_text, eol)
        literal_texts.update(hints.decode_hint(raw) for _, _, raw in hints.hint_lines(new_text))

    # Catalogues.
    entries = 0
    needs: dict = {}
    template_msgids: set = set()
    for path, language in catalogue_files(root):
        text, eol = read(path)
        new_text, renamed, skipped, translations = po.rename(text, mapping, language, inflections)
        report += [f"rename row skipped in {_relative(root, path)}: the new msgid already exists: {old[:60]!r}" for old in skipped]
        if renamed:
            write(path, new_text, eol)
            entries += renamed
        if language is None:
            parsed = [po.parse_block(lines) for lines in po.blocks(text)]
            hits.update(e.value("msgid") for e in parsed if e.value("msgid") in mapping)
            template_msgids |= {po.parse_block(lines).value("msgid") for lines in po.blocks(new_text)}
        for value in translations:
            for form in unresolved(value, language, inflections):
                needs.setdefault(language, set()).add(form)

    # Report.
    stale = [old for old in mapping if not hits[old]]
    already = [old for old in stale if literal_texts[mapping[old]] or mapping[old] in template_msgids]
    report += [f"stale rename row: {old[:70]!r}" for old in stale if old not in already]
    for language, forms in sorted(needs.items()):
        report.append(f"needs inflection row ({language}): {', '.join(sorted(forms))}")
    residue_msgids = sorted(
        msgid
        for msgid in template_msgids
        if msgid and literal_texts[msgid] and msgid not in kept_msgids and visible_name(msgid)
    )
    report += [f"msgid still names the product: {msgid[:80]!r}" for msgid in residue_msgids]
    report += [f"literal still names the product: {where}" for where in residue_literals]

    out(
        f"rename: {patched} patch rows applied, {sum(1 for old in mapping if hits[old])} of {len(mapping)} rename rows "
        f"applied, {sources} source files and {entries} catalogue entries renamed, {len(inflection_list)} inflection rows"
    )
    for line in report:
        out(f"rename: {line}")
    return 0
