"""Tests of the OrcaSlicer -> CosmoSlice rename (cosmyx-src/rename/rename_to_cosmoslice.py).

The token rule, the C++ lexer, the hints and catalogue rename (never fuzzy),
the tables, the patch rows, a run on a fixture tree (report, idempotence,
line endings), and a run on a copy of the real tree.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "cosmyx-src"))

from rename import RenameError, cpp, hints, po, run, tables, tokens  # noqa: E402

SCRIPT = Path(__file__).resolve().parent / "rename_to_cosmoslice.py"


def write(root: Path, relative: str, text: str, newline: str = "\n") -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\n", newline).encode("utf-8"))
    return path


def read(root: Path, relative: str) -> str:
    return (root / relative).read_bytes().decode("utf-8")


def snapshot(root: Path) -> dict:
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}


# ---------------------------------------------------------------- tokens


class TokenTest(unittest.TestCase):
    def test_matches_product_name(self) -> None:
        for text in ["OrcaSlicer", "Orca Slicer", "Orca will", "ORCA", "\\nOrca will", "(Orca)", "restarting Orca.",
                     "Orca-PA", "Orcslicer", "Orc Slicer", "Orcaslicer", "OrcaSlicer's"]:  # fmt: skip
            with self.subTest(text=text):
                self.assertTrue(tokens.has_token(text))

    def test_ignores_other_words_and_identifiers(self) -> None:
        for text in ["orca_slicer", "orcaslicer.com", "Orcas", "TorcaSlicer", "CosmoSlice", "orca",
                     "OrcaSlicerVersion", "ORCA_CAD_GLYPH", "OrcaSlicer_192px", "_OrcaTee", "OrcaSliced"]:  # fmt: skip
            with self.subTest(text=text):
                self.assertFalse(tokens.has_token(text))

    def test_replace_keeps_urls_files_ids_and_kept_names(self) -> None:
        kept = [
            "https://github.com/OrcaSlicer/OrcaSlicer/wiki",
            "www.OrcaSlicer.com",
            "OrcaSlicer.exe",
            "Open OrcaSlicer.conf",
            "Drag OrcaSlicer.app to Applications",
            "Run OrcaSlicer.AppImage",
            "Roaming\\\\OrcaSlicer",
            "%1%/images/%2%OrcaSlicer%3%.png",
            "orca/OrcaCube_v2.3mf",
            "OrcaSlicer/build",
            "com.orcaslicer.OrcaSlicer",
            "  // ORCA: Apply bias",
            "Orca Cube",
            "Orca YOLO Flow Calibration",
            "OrcaSliced Combo",
        ]
        for text in kept:
            with self.subTest(text=text):
                self.assertEqual(tokens.replace_tokens(text), text)
                self.assertFalse(tokens.visible_name(text))

    def test_replace_prose(self) -> None:
        cases = {
            "About OrcaSlicer": "About CosmoSlice",
            "Orca Slicer will be set up": "CosmoSlice will be set up",
            "\\nOrca will cap": "\\nCosmoSlice will cap",
            "Restart Orca.": "Restart CosmoSlice.",
            "ORCASLICER ORCA SLICER ORCA": "CosmoSlice CosmoSlice CosmoSlice",
            "Orca Cloud and OrcaSlicer": "Cosmyx Cloud and CosmoSlice",
            "Unlike OrcaSlicer, see https://orcaslicer.com/OrcaSlicer": "Unlike CosmoSlice, see https://orcaslicer.com/OrcaSlicer",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(tokens.replace_tokens(text), expected)
                self.assertTrue(tokens.visible_name(text))

    def test_combining_mark_makes_another_word(self) -> None:
        self.assertFalse(tokens.visible_name("OrcaSliceŕ"))
        self.assertEqual(tokens.replace_tokens("Orcá OrcaSlicer"), "Orcá CosmoSlice")

    def test_native_spellings(self) -> None:
        self.assertEqual(tokens.replace_tokens("오르카 슬라이서 시작", "ko"), "CosmoSlice 시작")
        self.assertEqual(tokens.replace_tokens("欢迎使用逆戟鲸", "zh_CN"), "欢迎使用CosmoSlice")
        self.assertEqual(tokens.replace_tokens("欢迎使用逆戟鲸", "fr"), "欢迎使用逆戟鲸")

    def test_cloud_suffix_kept_and_elision_needs_a_row(self) -> None:
        self.assertEqual(tokens.replace_tokens("Orca Cloudba", "hu", inflections={}), "Cosmyx Cloudba")
        self.assertEqual(tokens.replace_tokens("OrcaCloudServiceAgent"), "OrcaCloudServiceAgent")
        self.assertEqual(tokens.unresolved("perfils d'OrcaCloud?", "ca", {}), ["d'OrcaCloud"])
        rows = tokens.inflection_map([{"language": "ca", "old": "d'OrcaCloud", "new": "de Cosmyx Cloud"}])
        self.assertEqual(tokens.replace_tokens("perfils d'OrcaCloud?", "ca", inflections=rows), "perfils de Cosmyx Cloud?")


ROWS = tokens.inflection_map(
    [
        {"language": "hu", "old": "az OrcaSlicer", "new": "a CosmoSlice"},
        {"language": "hu", "old": "az OrcaSlicerrel", "new": "a CosmoSlice-szal"},
        {"language": "fi_FI", "old": "OrcaSlicerin", "new": "CosmoSlicen"},
        {"language": "da_DK", "old": "OrcaSlicers", "new": "CosmoSlices"},
    ]
)


class InflectionTest(unittest.TestCase):
    def test_inflected_name_is_seen_only_in_a_translation(self) -> None:
        self.assertEqual(tokens.unresolved("verze OrcaSliceru", "cs", {}), ["OrcaSliceru"])
        self.assertEqual(tokens.replace_tokens("verze OrcaSliceru", "cs", inflections={}), "verze OrcaSliceru")
        self.assertFalse(tokens.visible_name("Orcas swim"))

    def test_rows_apply_longest_first_whole_words_in_their_language(self) -> None:
        rename = lambda text, lang: tokens.replace_tokens(text, lang, inflections=ROWS)  # noqa: E731
        self.assertEqual(rename("az OrcaSlicerrel és az OrcaSlicer", "hu"), "a CosmoSlice-szal és a CosmoSlice")
        self.assertEqual(rename("haz OrcaSlicer", "hu"), "haz CosmoSlice")
        self.assertEqual(rename("az OrcaSlicer", "de"), "az CosmoSlice")
        self.assertEqual(rename("OrcaSlicerin asetukset", "fi_FI"), "CosmoSlicen asetukset")
        self.assertEqual(rename("OrcaSlicers plugin", "da_DK"), "CosmoSlices plugin")
        self.assertEqual(rename("OrcaSlicers plugin", "nb_NO"), "OrcaSlicers plugin")
        self.assertEqual(rename("https://example.org/OrcaSlicerin", "fi_FI"), "https://example.org/OrcaSlicerin")

    def test_korean_particle_is_not_an_inflection(self) -> None:
        self.assertEqual(tokens.replace_tokens("OrcaSlicer는", "ko", inflections={}), "CosmoSlice는")


# ---------------------------------------------------------------- lexer


class LexerTest(unittest.TestCase):
    def test_skips_comments_and_chars(self) -> None:
        source = '// "OrcaSlicer"\n/* "OrcaSlicer"\n */ char c = \'"\'; int n = 1\'000; auto s = "real";'
        self.assertEqual([lit.raw for lit in cpp.literals(source)], ["real"])

    def test_raw_string_and_context(self) -> None:
        source = 'auto r = R"js(var x = "Orca"; )js";\nBOOST_LOG_TRIVIAL(info) << "Orca log";\n#include "OrcaSlicer.hpp"\n'
        found = cpp.literals(source)
        self.assertEqual(found[0].value, 'var x = "Orca"; ')
        self.assertEqual([(lit.is_log, lit.is_include) for lit in found], [(False, False), (True, False), (False, True)])

    def test_rename_keeps_the_layout_when_it_can(self) -> None:
        source = 'show(_L("Orca will "\n        "cap it"));\n'
        renamed, counts = cpp.rename(source, {"Orca will cap it": "CosmoSlice will cap it"})
        self.assertEqual(renamed, 'show(_L("CosmoSlice will "\n        "cap it"));\n')
        self.assertEqual(counts, {"Orca will cap it": 1})

    def test_rename_falls_back_to_one_literal(self) -> None:
        renamed, _ = cpp.rename('show(_L("Orca "\n   "Slicer is great"));\n', {"Orca Slicer is great": "CosmoSlice is great"})
        self.assertEqual(renamed, 'show(_L("CosmoSlice is great"));\n')

    def test_rename_only_whole_values(self) -> None:
        source = 'a("About OrcaSlicer"); b("About OrcaSlicer today");'
        renamed, counts = cpp.rename(source, {"About OrcaSlicer": "About CosmoSlice"})
        self.assertEqual(renamed, 'a("About CosmoSlice"); b("About OrcaSlicer today");')
        self.assertEqual(counts, {"About OrcaSlicer": 1})


class HintsTest(unittest.TestCase):
    def test_hint_rename(self) -> None:
        text = '# OrcaSlicer comment\n[hint:A]\ntext = Title\\nSay \\"OrcaSlicer\\"\n\n[hint:B]\ntext = Other OrcaSlicer\n'
        renamed, counts = hints.rename_hints(text, {'Title\nSay "OrcaSlicer"': 'Title\nSay "CosmoSlice"'})
        self.assertEqual(renamed, text.replace('\\"OrcaSlicer\\"', '\\"CosmoSlice\\"'))
        self.assertEqual(counts, {'Title\nSay "OrcaSlicer"': 1})


# ---------------------------------------------------------------- catalogues

PO = '''msgid ""
msgstr ""
"Language: ko\\n"
"Plural-Forms: nplurals=1; plural=0;\\n"

#: src/a.cpp:1
msgid "About OrcaSlicer"
msgstr "오르카 슬라이서 정보"

#, fuzzy
msgid "Restart Orca"
msgstr "오르카 재시작"

msgctxt "Menu"
msgid "Quit OrcaSlicer"
msgstr "OrcaSlicer 종료, https://github.com/OrcaSlicer/OrcaSlicer 참조"

msgid "%d Orca object"
msgid_plural "%d Orca objects"
msgstr[0] "%d 오르카 개체"

msgid ""
"Line one\\n"
"OrcaSlicer is "
"great"
msgstr ""
"Un\\n"
"OrcaSlicer "
"est bien"

msgid "Untouched OrcaSlicer"
msgstr  "그대로  OrcaSlicer"

#~ msgid "About OrcaSlicer"
#~ msgstr "obsolete"
'''
MAPPING = {
    "About OrcaSlicer": "About CosmoSlice",
    "Restart Orca": "Restart CosmoSlice",
    "Quit OrcaSlicer": "Quit CosmoSlice",
    "%d Orca object": "%d CosmoSlice object",
    "%d Orca objects": "%d CosmoSlice objects",
    "Line one\nOrcaSlicer is great": "Line one\nCosmoSlice is great",
}


class CatalogueTest(unittest.TestCase):
    def test_renames_msgids_and_translations_line_by_line(self) -> None:
        text, renamed, skipped, _ = po.rename(PO, MAPPING, "ko")
        self.assertEqual((renamed, skipped), (5, []))
        expected = (
            PO.replace('"About OrcaSlicer"\nmsgstr "오르카 슬라이서 정보"', '"About CosmoSlice"\nmsgstr "CosmoSlice 정보"')
            .replace('"Restart Orca"\nmsgstr "오르카 재시작"', '"Restart CosmoSlice"\nmsgstr "CosmoSlice 재시작"')
            .replace('"Quit OrcaSlicer"\nmsgstr "OrcaSlicer 종료', '"Quit CosmoSlice"\nmsgstr "CosmoSlice 종료')
            .replace('"%d Orca object"\nmsgid_plural "%d Orca objects"\nmsgstr[0] "%d 오르카 개체"',
                     '"%d CosmoSlice object"\nmsgid_plural "%d CosmoSlice objects"\nmsgstr[0] "%d CosmoSlice 개체"')
            .replace('"OrcaSlicer is "', '"CosmoSlice is "')
            .replace('"OrcaSlicer "\n"est', '"CosmoSlice "\n"est')
        )  # fmt: skip
        self.assertEqual(text, expected)

    def test_never_fuzzy_and_obsolete_untouched(self) -> None:
        text = po.rename(PO, MAPPING, "ko")[0]
        self.assertEqual(text.count("fuzzy"), 1)
        self.assertIn('#~ msgid "About OrcaSlicer"\n#~ msgstr "obsolete"\n', text)
        self.assertIn('msgid "Untouched OrcaSlicer"\nmsgstr  "그대로  OrcaSlicer"\n', text)

    def test_template_keeps_empty_msgstr(self) -> None:
        pot = 'msgid ""\nmsgstr ""\n\nmsgid "About OrcaSlicer"\nmsgstr ""\n'
        self.assertEqual(po.rename(pot, MAPPING, None)[0], 'msgid ""\nmsgstr ""\n\nmsgid "About CosmoSlice"\nmsgstr ""\n')

    def test_rewraps_when_lines_cannot_be_renamed_one_by_one(self) -> None:
        text = 'msgid ""\n"Orca "\n"Slicer is here"\nmsgstr ""\n"Orca "\n"Slicer est là"\n'
        renamed = po.rename(text, {"Orca Slicer is here": "CosmoSlice is here"}, "fr")[0]
        self.assertEqual(renamed, 'msgid "CosmoSlice is here"\nmsgstr "CosmoSlice est là"\n')

    def test_existing_new_msgid_skips_the_row(self) -> None:
        text = PO + '\nmsgid "About CosmoSlice"\nmsgstr ""\n'
        renamed, _, skipped, _ = po.rename(text, MAPPING, "ko")
        self.assertEqual(skipped, ["About OrcaSlicer"])
        self.assertIn('msgid "About OrcaSlicer"\nmsgstr "오르카 슬라이서 정보"', renamed)

    def test_format_string_wraps_like_gettext(self) -> None:
        self.assertEqual(po.format_string("msgid", "a\nb"), ['msgid ""', '"a\\n"', '"b"'])
        self.assertEqual(po.format_string("msgstr", "short"), ['msgstr "short"'])


# ---------------------------------------------------------------- tables


class TablesTest(unittest.TestCase):
    def test_rename_rejections(self) -> None:
        bad = [
            [{"old": "About OrcaSlicer", "new": "About OrcaSlicer"}],
            [{"old": "About", "new": "About CosmoSlice"}],
            [{"old": "About OrcaSlicer", "new": "About it"}],
            [{"old": "About OrcaSlicer", "new": "About CosmoSlice", "kind": "msgid"}],
            [{"old": "A OrcaSlicer", "new": "A CosmoSlice"}, {"old": "A OrcaSlicer", "new": "B CosmoSlice"}],
            [{"old": "A OrcaSlicer", "new": "A CosmoSlice"}, {"old": "A Orca", "new": "A CosmoSlice"}],
        ]
        for rows in bad:
            with self.subTest(rows=rows), self.assertRaises(RenameError):
                tables.rename_rows(rows)

    def test_inflection_rejections(self) -> None:
        bad = [
            {"language": "hu", "old": "Orca Slicer", "new": "CosmoSlice"},  # bare plain name
            {"language": "hu", "old": "az Slicer", "new": "a CosmoSlice"},  # no upstream name
            {"language": "hu", "old": " az OrcaSlicer", "new": "a CosmoSlice"},  # stray space
            {"language": "hu", "old": "az OrcaSlicer", "new": "a Slice"},  # new lacks the stem
            {"language": "Czech", "old": "OrcaSliceru", "new": "CosmoSlicu"},
            {"language": "ca", "old": "d'OrcaCloud", "new": "de CosmoSlice"},  # new lacks the cloud name
        ]
        for row in bad:
            with self.subTest(row=row), self.assertRaises(RenameError):
                tables.inflection_rows([row])

    def test_patch_rejections(self) -> None:
        row = {"file": "a.txt", "old": "x", "new": "y", "count": 1, "reason": "r"}
        for change in ({"count": 0}, {"count": True}, {"file": "../a"}, {"file": "/a"}, {"reason": ""}):
            with self.subTest(change=change), self.assertRaises(RenameError):
                tables.patch_rows([{**row, **change}])

    def test_committed_tables_are_valid(self) -> None:
        tables.patch_rows(tables.load(REPO, "patches"))
        mapping = tables.rename_rows(tables.load(REPO, "rename"))
        tables.inflection_rows(tables.load(REPO, "inflections"))
        tables.allow_rows(tables.load(REPO, "allowlist"))
        self.assertGreater(len(mapping), 100)

    def test_rename_keeps_texts_asserted_by_upstream_tests(self) -> None:
        # Renaming a text an upstream Catch2 test asserts would break that test.
        sources = "\n".join(path.read_text("utf-8", "replace") for path in (REPO / "tests").rglob("*.cpp"))
        for old in tables.rename_rows(tables.load(REPO, "rename")):
            with self.subTest(old=old[:60]):
                self.assertNotIn(cpp.encode(old), sources)


# ---------------------------------------------------------------- runs on a fixture tree


def tables_tree(root: Path, rename=(), inflections=(), patches=(), allowlist=()) -> None:
    for name, rows in (("rename", rename), ("inflections", inflections), ("patches", patches), ("allowlist", allowlist)):
        write(root, f"{tables.TABLE_DIR}/{name}.json", json.dumps({"schema": 1, "rows": list(rows)}))


class FixtureRunTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        tables_tree(
            self.root,
            rename=[
                {"old": "About OrcaSlicer", "new": "About CosmoSlice"},
                {"old": "Gone from OrcaSlicer", "new": "Gone from CosmoSlice"},
            ],
            inflections=[{"language": "cs", "old": "OrcaSliceru", "new": "CosmoSlicu"}],
            patches=[
                {"file": "version.inc", "old": 'set(SLIC3R_APP_NAME "OrcaSlicer")', "new": 'set(SLIC3R_APP_NAME "CosmoSlice")', "count": 1, "reason": "name"},
                {"file": "version.inc", "old": 'KEY "OrcaSlicer")\n', "new": 'KEY "OrcaSlicer")\nset(EXTRA "CosmoSlice")\n', "count": 1, "reason": "old inside new"},
                {"file": "a.cpp", "old": "//\tshow();", "new": "\tshow();", "count": 1, "reason": "new inside old"},
                {"file": "absent.txt", "old": "x", "new": "y", "count": 1, "reason": "stale"},
                {"file": "a.cpp", "old": "twice", "new": "once", "count": 1, "reason": "mismatch"},
            ],
            allowlist=[{"msgid": "Kept OrcaSlicer credit", "reason": "credit"}],
        )
        write(self.root, "version.inc", 'set(SLIC3R_APP_NAME "OrcaSlicer")\nset(SLIC3R_APP_KEY "OrcaSlicer")\n')
        write(
            self.root,
            "src/a.cpp",
            'show(_L("About OrcaSlicer"));\nBOOST_LOG_TRIVIAL(info) << "OrcaSlicer log";\n'
            'show(_L("New OrcaSlicer text"));\nshow(_L("Kept OrcaSlicer credit"));\n',
            "\r\n",
        )
        write(self.root, "a.cpp", "//\tshow(); twice twice\n")
        write(self.root, "src/slic3r/GUI/Cosmyx/b.cpp", 'show(_L("About OrcaSlicer"));\n')
        write(self.root, hints.HINTS_FILE, "[hint:A]\ntext = About OrcaSlicer\n")
        header = 'msgid ""\nmsgstr ""\n"Language: {lang}\\n"\n\n'
        write(self.root, "localization/i18n/OrcaSlicer.pot", header.format(lang="") + 'msgid "About OrcaSlicer"\nmsgstr ""\n\nmsgid "New OrcaSlicer text"\nmsgstr ""\n')
        write(self.root, "localization/i18n/cs/OrcaSlicer_cs.po", header.format(lang="cs") + 'msgid "About OrcaSlicer"\nmsgstr "O OrcaSliceru"\n')
        write(self.root, "localization/i18n/sk/OrcaSlicer_sk.po", header.format(lang="sk") + 'msgid "About OrcaSlicer"\nmsgstr "O OrcaSliceri"\n')
        self.lines: list[str] = []

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_rename(self) -> int:
        self.lines = []
        return run(self.root, self.lines.append)

    def test_renames_everything_together(self) -> None:
        self.assertEqual(self.run_rename(), 0)
        self.assertEqual(read(self.root, "version.inc"), 'set(SLIC3R_APP_NAME "CosmoSlice")\nset(SLIC3R_APP_KEY "OrcaSlicer")\nset(EXTRA "CosmoSlice")\n')
        self.assertEqual(read(self.root, "a.cpp"), "\tshow(); twice twice\n")
        source = read(self.root, "src/a.cpp")
        self.assertIn('show(_L("About CosmoSlice"));\r\n', source)
        self.assertIn('"OrcaSlicer log"', source)
        self.assertNotIn("\n", source.replace("\r\n", ""), "a CRLF file stays CRLF")
        self.assertIn("About OrcaSlicer", read(self.root, "src/slic3r/GUI/Cosmyx/b.cpp"))
        self.assertEqual(read(self.root, hints.HINTS_FILE), "[hint:A]\ntext = About CosmoSlice\n")
        self.assertIn('msgid "About CosmoSlice"\nmsgstr ""', read(self.root, "localization/i18n/OrcaSlicer.pot"))
        self.assertIn('msgid "About CosmoSlice"\nmsgstr "O CosmoSlicu"', read(self.root, "localization/i18n/cs/OrcaSlicer_cs.po"))
        self.assertIn('msgid "About CosmoSlice"\nmsgstr "O OrcaSliceri"', read(self.root, "localization/i18n/sk/OrcaSlicer_sk.po"))

    def test_reports_what_the_tables_do_not_cover(self) -> None:
        self.run_rename()
        report = "\n".join(self.lines)
        self.assertIn("3 patch rows applied, 1 of 2 rename rows applied", report)
        self.assertIn("stale patch row (file absent): absent.txt", report)
        self.assertIn("patch row left out: a.cpp: 'twice' found 2 times, expected 1", report)
        self.assertIn("stale rename row: 'Gone from OrcaSlicer'", report)
        self.assertIn("needs inflection row (sk): OrcaSliceri", report)
        self.assertIn("msgid still names the product: 'New OrcaSlicer text'", report)
        self.assertIn("literal still names the product: src/a.cpp:3: 'New OrcaSlicer text'", report)
        self.assertNotIn("Kept OrcaSlicer credit", report)
        self.assertNotIn("OrcaSlicer log", report)

    def test_second_run_changes_nothing(self) -> None:
        self.run_rename()
        first = snapshot(self.root)
        self.run_rename()
        self.assertEqual(snapshot(self.root), first)
        self.assertIn("0 patch rows applied, 0 of 2 rename rows applied", self.lines[0])
        self.assertNotIn("stale rename row: 'About OrcaSlicer'", "\n".join(self.lines))

    def test_malformed_table_fails_cleanly(self) -> None:
        write(self.root, f"{tables.TABLE_DIR}/rename.json", "{not json")
        result = subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("rename: error:", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


# ---------------------------------------------------------------- the real tree

REAL_INPUTS = ("src", "localization", "resources/data", "resources/web", "scripts/msix", "scripts/flatpak",
               "cosmyx-src/rename", "CMakeLists.txt", "version.inc")  # fmt: skip


class RealTreeTest(unittest.TestCase):
    """The script on a copy of this checkout's relevant files."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name)
        for relative in REAL_INPUTS:
            source = REPO / relative
            if source.is_dir():
                shutil.copytree(source, cls.root / relative)
            elif source.is_file():
                (cls.root / relative).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, cls.root / relative)
        cls.lines: list[str] = []
        cls.code = run(cls.root, cls.lines.append)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def text(self, relative: str) -> str:
        return read(self.root, relative)

    def test_runs_and_reports(self) -> None:
        self.assertEqual(self.code, 0)
        self.assertRegex(self.lines[0], r"rename: \d+ patch rows applied, \d+ of \d+ rename rows applied")

    def test_display_name_changes_and_the_app_key_stays(self) -> None:
        version = self.text("version.inc")
        self.assertIn('set(SLIC3R_APP_NAME "CosmoSlice")', version)
        self.assertIn('set(SLIC3R_APP_KEY "OrcaSlicer")', version)
        self.assertIn('set(MACOSX_BUNDLE_BUNDLE_NAME "CosmoSlice")', self.text("src/CMakeLists.txt"))
        self.assertIn('OUTPUT_NAME "orca-slicer"', self.text("src/CMakeLists.txt"))
        self.assertIn("SetAppName(SLIC3R_APP_KEY)", self.text("src/slic3r/GUI/GUI_App.cpp"))

    def test_machine_read_names_keep_the_app_key(self) -> None:
        self.assertIn("orcaslicer_gcode_header += SLIC3R_APP_KEY;", self.text("src/libslic3r/Config.cpp"))
        self.assertIn('std::string(SLIC3R_APP_KEY " " SoftFever_VERSION)', self.text("src/libslic3r/utils.cpp"))
        self.assertIn("{ EProducer::OrcaSlicer, SLIC3R_APP_KEY }", self.text("src/libslic3r/GCode/GCodeProcessor.cpp"))

    def test_packaging_file_names_stay(self) -> None:
        cmake = self.text("CMakeLists.txt")
        self.assertIn('CPACK_PACKAGE_FILE_NAME "OrcaSlicer_Windows_Installer_V', cmake)
        self.assertIn('set(CPACK_PACKAGE_EXECUTABLES "orca-slicer;CosmoSlice")', cmake)
        appimage = self.text("src/dev-utils/platform/unix/build_appimage.sh.in")
        self.assertIn('APP_IMAGE="@SLIC3R_APP_KEY@_Linux_V@SoftFever_VERSION@.AppImage"', appimage)
        # appimagetool names its output after Name=: the mv must follow it.
        name = re.search(r"\nName=(\S+)\n", appimage).group(1)
        self.assertIn(f"mv {name}-$(uname -m).AppImage ${{APP_IMAGE}}", appimage)
        manifest = self.text("scripts/msix/AppxManifest.xml")
        self.assertIn("<DisplayName>CosmoSlice</DisplayName>", manifest)
        self.assertIn('Executable="orca-slicer.exe"', manifest)

    def test_ui_strings_and_catalogues_renamed_never_fuzzy(self) -> None:
        app = self.text("src/slic3r/GUI/GUI_App.cpp")
        self.assertNotIn("OrcaSlicer got an unhandled exception", app)
        self.assertIn("CosmoSlice got an unhandled exception", app)
        pot = self.text("localization/i18n/OrcaSlicer.pot")
        self.assertIn('msgid "CosmoSlice got an unhandled exception: %1%"', pot)
        fr = self.text("localization/i18n/fr/OrcaSlicer_fr.po")
        self.assertIn('msgid "CosmoSlice got an unhandled exception: %1%"\nmsgstr "CosmoSlice a reçu', fr)
        before = (REPO / "localization/i18n/fr/OrcaSlicer_fr.po").read_text("utf-8").count("#, fuzzy")
        self.assertEqual(fr.count("#, fuzzy"), before)

    def test_every_catalogue_translation_is_renamed(self) -> None:
        report = "\n".join(self.lines)
        self.assertNotIn("needs inflection row", report)
        self.assertNotIn("msgid still names the product", report)

    def test_catalogues_compile(self) -> None:
        msgfmt = shutil.which("msgfmt")
        if msgfmt is None:
            self.skipTest("msgfmt (gettext) is not installed")
        for path in sorted((self.root / "localization/i18n").glob("*/*.po")):
            with self.subTest(catalogue=path.parent.name):
                result = subprocess.run([msgfmt, "--check-format", "--check-header", "-o", "-", str(path)], capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace")[:500])

    def test_second_run_changes_nothing(self) -> None:
        first = snapshot(self.root / "localization") | snapshot(self.root / "src")
        lines: list[str] = []
        run(self.root, lines.append)
        self.assertEqual(snapshot(self.root / "localization") | snapshot(self.root / "src"), first)
        self.assertIn("0 patch rows applied, 0 of", lines[0])


class StepListTest(unittest.TestCase):
    def test_the_rename_is_a_listed_step(self) -> None:
        sys.path.insert(0, str(REPO))
        import ci

        steps = ci.parse_steps((REPO / "cosmyx_steps.py").read_text(encoding="utf-8"))
        self.assertIn("cosmyx-src/rename/rename_to_cosmoslice.py", steps)


if __name__ == "__main__":
    unittest.main()
