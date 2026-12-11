"""content: the jsonl translations against a .mo written at runtime, models,
the display version."""

from __future__ import annotations

import struct
import sys
import json
import tempfile
import unittest
from pathlib import Path

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

from artifact_checks import content  # noqa: E402

def write_mo(path: Path, messages: dict[str, str], plural_forms: str = "nplurals=2; plural=(n > 1);") -> None:
    """A GNU .mo catalogue (no hash table)."""
    messages = dict(messages)
    messages[""] = f"Content-Type: text/plain; charset=UTF-8\nPlural-Forms: {plural_forms}\n"
    keys = sorted(messages)
    ids = [k.encode("utf-8") for k in keys]
    strs = [messages[k].encode("utf-8") for k in keys]
    count = len(keys)
    start = 7 * 4 + count * 16
    offsets_ids, offsets_strs, blob = [], [], b""
    for data in ids:
        offsets_ids.append((len(data), start + len(blob)))
        blob += data + b"\0"
    for data in strs:
        offsets_strs.append((len(data), start + len(blob)))
        blob += data + b"\0"
    out = struct.pack("<7I", 0x950412DE, 0, count, 28, 28 + count * 8, 0, 0)
    for length, offset in offsets_ids + offsets_strs:
        out += struct.pack("<2I", length, offset)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out + blob)


FR_ENTRIES = [
    {"msgid": "Nozzle", "msgstr": "Buse", "comment": "AI Translated"},
    {"msgctxt": "Camera View", "msgid": "Back", "msgstr": "Arrière"},
    {"msgid": "%d plate", "msgid_plural": "%d plates", "msgstr[0]": "%d plateau", "msgstr[1]": "%d plateaux",
     "flags": ["c-format"]},
]


def canonical(entry: dict) -> str:
    return json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class TranslationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.subject, self.resources = root / "subject", root / "app" / "resources"
        self.trad = self.subject / "cosmyx-src" / "trad"
        self.trad.mkdir(parents=True)
        self.write_trad("fr", FR_ENTRIES)
        (self.resources / "profiles").mkdir(parents=True)
        self.good = {"Nozzle": "Buse", "Camera View\x04Back": "Arrière",
                     "%d plate\x00%d plates": "%d plateau\x00%d plateaux",
                     "Back": "Retour"}

    def write_trad(self, language: str, entries: list[dict]) -> None:
        (self.trad / f"{language}.jsonl").write_bytes("".join(canonical(e) + "\n" for e in entries).encode("utf-8"))

    def records(self):
        return content.translation_records("linux", "app", self.resources, self.subject)

    def test_shipped_catalogue_passes(self) -> None:
        write_mo(self.resources / "i18n" / "fr" / "OrcaSlicer.mo", self.good)
        records = self.records()
        self.assertEqual([(r.path, r.status) for r in records], [("i18n/fr/OrcaSlicer.mo", "pass")])
        self.assertIn("3 Cosmyx entries", records[0].reason)

    def test_wrong_msgstr_context_and_plural_fail(self) -> None:
        for key, wrong, form in (("Nozzle", "Bec", "msgstr"), ("Camera View\x04Back", "Retour", "msgstr"),
                                 ("%d plate\x00%d plates", "%d plateau\x00%d plaques", "msgstr[1]"),
                                 ("%d plate\x00%d plates", "%d plaque\x00%d plateaux", "msgstr[0]")):
            with self.subTest(key=key, wrong=wrong):
                messages = dict(self.good)
                messages[key] = wrong
                write_mo(self.resources / "i18n" / "fr" / "OrcaSlicer.mo", messages)
                record = self.records()[0]
                self.assertEqual(record.status, "fail")
                self.assertEqual(len(record.details["entries"]), 1)
                self.assertIn(form, record.details["entries"][0])

    def test_context_is_kept_apart(self) -> None:
        # The same msgid without its context must not stand in for the context entry.
        messages = dict(self.good)
        del messages["Camera View\x04Back"]
        messages["Back"] = "Arrière"
        write_mo(self.resources / "i18n" / "fr" / "OrcaSlicer.mo", messages)
        record = self.records()[0]
        self.assertEqual(record.status, "fail")
        self.assertIn("'Camera View' 'Back'", record.details["entries"][0])

    def test_every_plural_form_follows_the_catalogue(self) -> None:
        # Polish: three forms, each reached through a count that selects it.
        rule = "nplurals=3; plural=(n==1 ? 0 : n%10>=2 && n%10<=4 && (n%100<10 || n%100>=20) ? 1 : 2);"
        self.write_trad("pl", [{"msgid": "%d file", "msgid_plural": "%d files",
                                "msgstr[0]": "%d plik", "msgstr[1]": "%d pliki", "msgstr[2]": "%d plików"}])
        good = {"%d file\x00%d files": "%d plik\x00%d pliki\x00%d plików"}
        write_mo(self.resources / "i18n" / "fr" / "OrcaSlicer.mo", self.good)
        write_mo(self.resources / "i18n" / "pl" / "OrcaSlicer.mo", good, rule)
        self.assertEqual([r.status for r in self.records()], ["pass", "pass"])
        write_mo(self.resources / "i18n" / "pl" / "OrcaSlicer.mo", {"%d file\x00%d files": "%d plik\x00%d pliki\x00%d pliki"}, rule)
        record = self.records()[1]
        self.assertEqual((record.path, record.status), ("i18n/pl/OrcaSlicer.mo", "fail"))
        self.assertIn("msgstr[2]", record.details["entries"][0])

    def test_missing_mo_fails(self) -> None:
        for make_folder in (True, False):
            with self.subTest(folder=make_folder):
                if make_folder:
                    (self.resources / "i18n" / "fr").mkdir(parents=True)
                record = self.records()[0]
                self.assertEqual((record.path, record.status), ("i18n/fr/OrcaSlicer.mo", "fail"))
                self.assertIn("catalogue missing", record.reason)
                if make_folder:
                    (self.resources / "i18n" / "fr").rmdir()

    def test_header_line_is_ignored(self) -> None:
        header = {"header": {"Language": "eo", "Plural-Forms": "nplurals=2; plural=(n != 1);"}}
        self.write_trad("eo", [header, {"msgid": "Nozzle", "msgstr": "Ajuto"}])
        write_mo(self.resources / "i18n" / "fr" / "OrcaSlicer.mo", self.good)
        write_mo(self.resources / "i18n" / "eo" / "OrcaSlicer.mo", {"Nozzle": "Ajuto"})
        records = self.records()
        self.assertEqual([(r.path, r.status) for r in records],
                         [("i18n/eo/OrcaSlicer.mo", "pass"), ("i18n/fr/OrcaSlicer.mo", "pass")])
        self.assertIn("1 Cosmyx entries", records[0].reason)

    def test_identical_lines_count_once(self) -> None:
        self.write_trad("fr", FR_ENTRIES + FR_ENTRIES[:1])
        write_mo(self.resources / "i18n" / "fr" / "OrcaSlicer.mo", self.good)
        self.assertIn("3 Cosmyx entries", self.records()[0].reason)

    def test_malformed_line_fails_with_its_number(self) -> None:
        (self.trad / "fr.jsonl").write_text(canonical(FR_ENTRIES[0]) + "\n{oops\n", encoding="utf-8")
        record = self.records()[0]
        self.assertEqual(record.status, "fail")
        self.assertIn("fr.jsonl:2", record.reason)

    def test_no_trad_skips(self) -> None:
        records = content.translation_records("linux", "app", self.resources, self.subject / "none")
        self.assertEqual([r.status for r in records], ["skip"])
        self.assertIn("cosmyx-src/trad", records[0].reason)
        (self.trad / "fr.jsonl").write_bytes(b"")
        self.write_trad("eo", [{"header": {"Language": "eo", "Plural-Forms": "nplurals=2; plural=(n != 1);"}}])
        self.assertEqual([r.status for r in self.records()], ["skip"])


class ModelTests(unittest.TestCase):
    def test_models(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "subject" / "resources" / "cosmyx" / "models"
            shipped = root / "res" / "cosmyx" / "models"
            source.mkdir(parents=True)
            shipped.mkdir(parents=True)
            (source / "cube.3mf").write_bytes(b"cube")
            (shipped / "cube.3mf").write_bytes(b"cube")
            self.assertEqual(content.model_records("macos", "a", root / "res", root / "subject")[0].status, "pass")
            (shipped / "cube.3mf").write_bytes(b"other")
            (source / "extra.stl").write_bytes(b"x")
            record = content.model_records("macos", "a", root / "res", root / "subject")[0]
            self.assertEqual(record.status, "fail")
            self.assertEqual((record.details["missing"], record.details["different"]), (["models/extra.stl"], ["models/cube.3mf"]))
            self.assertEqual(content.model_records("macos", "a", root / "res", root / "none")[0].status, "skip")

    def test_find_resources(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            res = root / "OrcaSlicer.app" / "Contents" / "Resources"
            (res / "i18n").mkdir(parents=True)
            (res / "profiles").mkdir()
            self.assertEqual(content.find_resources(root), res)
            self.assertIsNone(content.find_resources(res / "i18n"))
            records = content.tree_records("macos", "a", res / "i18n", root)
            self.assertEqual({r.status for r in records}, {"fail"})


class VersionTests(unittest.TestCase):
    def test_display_version_uses_the_tool_script(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "tools" / "scripts" / "cosmyx" / "cosmyx_version.py"
            script.parent.mkdir(parents=True)
            # A program, as the feature script is: --root SUBJECT version.
            script.write_text(
                "import sys\n"
                "from pathlib import Path\n"
                "args = sys.argv[1:]\n"
                "assert args[0] == '--root' and args[2] == 'version', args\n"
                "print('v-' + Path(args[1]).name)\n", encoding="utf-8")
            subject = root / "subject"
            self.assertIsNone(content.display_version(root / "tools", subject))
            header = subject / content.VERSION_HEADER
            header.parent.mkdir(parents=True)
            header.write_text("inline constexpr int patch_version = 8;\n", encoding="utf-8")
            self.assertEqual(content.display_version(root / "tools", subject), "v-subject")

    def test_display_version_is_never_imported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "tools" / "scripts" / "cosmyx" / "cosmyx_version.py"
            script.parent.mkdir(parents=True)
            # Importing this file would define display_version; running it prints a fixed value.
            script.write_text("def display_version(root):\n    return 'imported'\n"
                              "if __name__ == '__main__':\n    print('ran')\n", encoding="utf-8")
            header = root / "subject" / content.VERSION_HEADER
            header.parent.mkdir(parents=True)
            header.write_text("inline constexpr int patch_version = 8;\n", encoding="utf-8")
            self.assertEqual(content.display_version(root / "tools", root / "subject"), "ran")
            self.assertNotIn("cosmyx_version_for_checks", sys.modules)

    def test_display_version_absent_script_is_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            header = root / "subject" / content.VERSION_HEADER
            header.parent.mkdir(parents=True)
            header.write_text("inline constexpr int patch_version = 8;\n", encoding="utf-8")
            self.assertIsNone(content.display_version(root / "tools", root / "subject"))

    def test_display_version_failure_names_the_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "tools" / "scripts" / "cosmyx" / "cosmyx_version.py"
            script.parent.mkdir(parents=True)
            script.write_text("import sys\nprint('bad patch_version', file=sys.stderr)\nsys.exit(1)\n",
                              encoding="utf-8")
            header = root / "subject" / content.VERSION_HEADER
            header.parent.mkdir(parents=True)
            header.write_text("x\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "bad patch_version"):
                content.display_version(root / "tools", root / "subject")


if __name__ == "__main__":
    unittest.main()
