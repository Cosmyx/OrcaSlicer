"""What the shipped app carries from the Cosmyx sources (decision 0252).

- translations: every entry of cosmyx-src/trad/<lang>.jsonl of the built
  commit reads the same from the shipped i18n/<lang>/OrcaSlicer.mo (gettext;
  each plural form through a count that selects it). The jsonl lines are read
  with json here, never through the feature-owned trad.py; the header line
  of a new language carries no entry and is ignored;
- models: every file of resources/cosmyx/ of the built commit is shipped
  with the same SHA-256;
- names: inventory.names_records.

A part whose sources are not in the built commit is skipped and says so.
"""

from __future__ import annotations

import gettext
import json
import os
import subprocess
import sys
from pathlib import Path

from .records import Record, iter_files, posix_relative, sha256_file

VERSION_INC = Path("version.inc")
VERSION_HEADER = Path("src", "slic3r", "GUI", "Cosmyx", "logic", "CosmyxVersion.hpp")
MAX_LISTED = 20


def find_resources(root: Path) -> Path | None:
    """The shipped resources folder: the one holding i18n/ and profiles/."""
    for folder, dirs, _files in sorted(os.walk(root, followlinks=False)):
        if "i18n" in dirs and "profiles" in dirs:
            return Path(folder)
    return None


def display_version(tools: Path, subject: Path, run=subprocess.run) -> str | None:
    """The Cosmyx display version of the built commit (T6), or None before T6.

    cosmyx_version.py belongs to a feature branch, so it is run as a program
    (`--root SUBJECT version`), never imported: its internals may change
    without breaking the checks. A script that fails names its error.
    """
    if not (subject / VERSION_HEADER).is_file():
        return None
    script = tools / "scripts" / "cosmyx" / "cosmyx_version.py"
    if not script.is_file():
        return None
    done = run([sys.executable, "-I", str(script), "--root", str(subject), "version"],
               capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if done.returncode != 0:
        raise RuntimeError(f"{script.name} failed: {(done.stderr or done.stdout).strip()}")
    return done.stdout.strip()


TRAD_DIR = Path("cosmyx-src", "trad")
PLURAL_COUNTS = range(1000)


def read_entries(jsonl: Path) -> dict[tuple, dict]:
    """The entries of one jsonl file by (msgctxt, msgid); the header line is
    skipped. Raises ValueError naming the line of a malformed one."""
    entries = {}
    # Split on LF only, as trad.py does: str.splitlines() also breaks on U+0085,
    # U+2028 and U+2029, which are valid inside a JSON string.
    lines = jsonl.read_text(encoding="utf-8").split("\n")
    if lines[-1] == "":
        lines.pop()
    for number, line in enumerate(lines, 1):
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"{jsonl.name}:{number}: not JSON ({error.msg})") from None
        if not isinstance(entry, dict) or not isinstance(entry.get("msgid"), str):
            if isinstance(entry, dict) and "header" in entry:
                continue
            raise ValueError(f"{jsonl.name}:{number}: neither an entry nor a header line")
        entries[(entry.get("msgctxt"), entry["msgid"])] = entry
    return entries


def wrong_forms(entry: dict, translations: gettext.GNUTranslations) -> list[str]:
    """The forms of one entry the catalogue does not return as written."""
    msgctxt, msgid = entry.get("msgctxt"), entry["msgid"]
    if "msgid_plural" not in entry:
        shipped = translations.pgettext(msgctxt, msgid) if msgctxt is not None else translations.gettext(msgid)
        return [] if shipped == entry.get("msgstr") else ["msgstr"]
    wrong = []
    for index in range(sum(1 for key in entry if key.startswith("msgstr["))):
        count = next((n for n in PLURAL_COUNTS if translations.plural(n) == index), None)
        if count is None:
            continue  # no count selects this form in the shipped catalogue
        if msgctxt is not None:
            shipped = translations.npgettext(msgctxt, msgid, entry["msgid_plural"], count)
        else:
            shipped = translations.ngettext(msgid, entry["msgid_plural"], count)
        if shipped != entry[f"msgstr[{index}]"]:
            wrong.append(f"msgstr[{index}]")
    return wrong


def translation_records(os_name: str, artifact: str, resources: Path, subject: Path) -> list[Record]:
    trad_dir = subject / TRAD_DIR
    if not trad_dir.is_dir():
        return [Record(os_name, artifact, "", "translations", "skip", "no cosmyx-src/trad on the built commit")]
    records = []
    for jsonl in sorted(trad_dir.glob("*.jsonl")):
        language = jsonl.stem
        path = f"i18n/{language}/OrcaSlicer.mo"
        try:
            entries = read_entries(jsonl)
        except ValueError as error:
            records.append(Record(os_name, artifact, path, "translations", "fail", str(error)))
            continue
        if not entries:
            continue
        mo = resources / "i18n" / language / "OrcaSlicer.mo"
        if not mo.is_file():
            records.append(Record(os_name, artifact, path, "translations", "fail",
                                  f"catalogue missing; {len(entries)} Cosmyx entries not shipped"))
            continue
        with open(mo, "rb") as handle:
            translations = gettext.GNUTranslations(handle)
        wrong = []
        for entry in entries.values():
            forms = wrong_forms(entry, translations)
            if forms:
                context = f"{entry['msgctxt']!r} " if entry.get("msgctxt") is not None else ""
                wrong.append(f"{context}{entry['msgid']!r} ({', '.join(forms)})")
        if wrong:
            records.append(Record(os_name, artifact, path, "translations", "fail",
                                  f"{len(wrong)} of {len(entries)} Cosmyx entries not shipped as translated",
                                  {"entries": wrong[:MAX_LISTED]}))
        else:
            records.append(Record(os_name, artifact, path, "translations", "pass",
                                  f"{len(entries)} Cosmyx entries shipped"))
    if not records:
        return [Record(os_name, artifact, "", "translations", "skip", "no entry in cosmyx-src/trad")]
    return records


def model_records(os_name: str, artifact: str, resources: Path, subject: Path) -> list[Record]:
    source = subject / "resources" / "cosmyx"
    if not source.is_dir():
        return [Record(os_name, artifact, "", "models", "skip", "T5 not merged: no resources/cosmyx")]
    missing, different, files = [], [], iter_files(source)
    for file in files:
        rel = posix_relative(file, source)
        shipped = resources / "cosmyx" / Path(*rel.split("/"))
        if not shipped.is_file():
            missing.append(rel)
        elif sha256_file(shipped) != sha256_file(file):
            different.append(rel)
    details = {"missing": missing[:MAX_LISTED], "different": different[:MAX_LISTED], "files": len(files)}
    if missing or different:
        return [Record(os_name, artifact, "cosmyx/", "models", "fail",
                       f"{len(missing)} missing, {len(different)} different of {len(files)} files", details)]
    return [Record(os_name, artifact, "cosmyx/", "models", "pass", f"{len(files)} files shipped unchanged", details)]


def tree_records(os_name: str, artifact: str, tree: Path, subject: Path) -> list[Record]:
    """Translations and models of one unpacked app."""
    resources = find_resources(tree)
    if resources is None:
        return [Record(os_name, artifact, "", check, "fail", "no resources folder (i18n/ and profiles/) in the app")
                for check in ("translations", "models")]
    return translation_records(os_name, artifact, resources, subject) + \
        model_records(os_name, artifact, resources, subject)
