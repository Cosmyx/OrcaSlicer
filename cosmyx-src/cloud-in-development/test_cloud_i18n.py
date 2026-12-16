"""Checks of the translations of the temporary cloud in development message.

The languages step (cosmyx-src/languages/) writes I18N.json into the
catalogues at build time. These tests read the msgids the header marks for
xgettext (L, _L, _u8L) and check that I18N.json translates exactly those, in
the format the step reads, with every placeholder and line break kept.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
SOURCES = [REPO_ROOT / "src" / "slic3r" / "GUI" / "Cosmyx" / "CloudInDevelopment.hpp"]
I18N = HERE / "I18N.json"

# A marker call, then one or more adjacent string literals.
CALL = re.compile(r'\b(?:L|_L|_u8L)\(\s*((?:"(?:[^"\\]|\\.)*"\s*)+)\)')
LITERAL = re.compile(r'"((?:[^"\\]|\\.)*)"')
ESCAPES = {"n": "\n", "t": "\t", '"': '"', "'": "'", "\\": "\\"}
PLACEHOLDER = re.compile(r"%\d+%|%[-+ #0]*\d*(?:\.\d+)?[sdifuxXc%]")


def unescape(body: str) -> str:
    return re.sub(r"\\(.)", lambda m: ESCAPES[m.group(1)], body)


def source_msgids() -> set[str]:
    found = set()
    for path in SOURCES:
        text = path.read_text(encoding="utf-8")
        for match in CALL.finditer(text):
            found.add("".join(unescape(lit) for lit in LITERAL.findall(match.group(1))))
    return found


class TranslationsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data = json.loads(I18N.read_text(encoding="utf-8"))
        self.msgids = source_msgids()

    def test_sources_mark_strings(self) -> None:
        self.assertEqual(self.msgids, {
            "Cosmyx Cloud",
            "This feature is in development. It will be available in a future version.",
        })

    def test_format_is_the_one_the_step_reads(self) -> None:
        self.assertIsInstance(self.data, dict)
        addition = REPO_ROOT / "cosmyx-src" / "languages" / "addition"
        for lang, entries in self.data.items():
            with self.subTest(lang=lang):
                self.assertRegex(lang, r"^[A-Za-z]{2,3}(?:_[A-Za-z0-9]+)*$")
                # The languages Cosmyx adds (da_DK, el_GR...) come from the languages
                # feature, which this branch is not based on: their folder only exists
                # once both are merged (DEV_V8), where the languages step checks them.
                if not (REPO_ROOT / "localization" / "i18n" / lang).is_dir() and addition.is_dir():
                    self.assertTrue((addition / f"OrcaSlicer_{lang}.po").is_file(), lang)
                for entry in entries:
                    self.assertEqual(set(entry), {"msgid", "msgstr"})
                    self.assertIsInstance(entry["msgstr"], str)

    def test_french_translates_every_msgid(self) -> None:
        french = {e["msgid"]: e["msgstr"] for e in self.data["fr"]}
        self.assertEqual(len(french), len(self.data["fr"]), "duplicate msgid")
        self.assertEqual(set(french), self.msgids)
        for msgid, msgstr in french.items():
            with self.subTest(msgid=msgid):
                self.assertTrue(msgstr)

    def test_every_language_translates_exactly_the_source_msgids(self) -> None:
        for lang, entries in self.data.items():
            with self.subTest(lang=lang):
                self.assertEqual({e["msgid"] for e in entries}, self.msgids)
                self.assertTrue(all(e["msgstr"] for e in entries))

    def test_placeholders_and_line_breaks_are_kept(self) -> None:
        for lang, entries in self.data.items():
            for entry in entries:
                msgid, msgstr = entry["msgid"], entry["msgstr"]
                if not msgstr:
                    continue
                with self.subTest(lang=lang, msgid=msgid):
                    self.assertEqual(PLACEHOLDER.findall(msgid), PLACEHOLDER.findall(msgstr))
                    self.assertEqual(msgid.count("\n"), msgstr.count("\n"))


if __name__ == "__main__":
    unittest.main()
