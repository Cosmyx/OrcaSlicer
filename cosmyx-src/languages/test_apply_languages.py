"""Tests for apply_languages.py, the build step that writes the Cosmyx translations."""
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
import apply_languages  # noqa: E402

HEADER = (
    'msgid ""\n'
    'msgstr ""\n'
    '"Project-Id-Version: OrcaSlicer\\n"\n'
    '"Content-Type: text/plain; charset=UTF-8\\n"\n'
    '"Plural-Forms: nplurals={n}; plural=(n != 1);\\n"\n'
    "\n"
)

FR = HEADER.format(n=2) + (
    'msgid "Print"\n'
    'msgstr "Imprimer"\n'
    "\n"
    "#, fuzzy, c-format\n"
    '#| msgid "Old %s"\n'
    'msgid "Open %s"\n'
    'msgstr "Ouvrir ancien %s"\n'
    "\n"
    'msgctxt "Navigation"\n'
    'msgid "Back"\n'
    'msgstr "Retour"\n'
    "\n"
    'msgid "%1% object"\n'
    'msgid_plural "%1% objects"\n'
    'msgstr[0] "%1% objet"\n'
    'msgstr[1] "%1% objets"\n'
)

ADDED = HEADER.format(n=2) + 'msgid "Print"\nmsgstr "Udskriv"\n'


class ApplyLanguagesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.write("localization/i18n/fr/OrcaSlicer_fr.po", FR)
        self.write("cosmyx-src/languages/addition/OrcaSlicer_da_DK.po", ADDED)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, relative, text, newline="\n"):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.replace("\n", newline).encode("utf-8"))
        return path

    def feature(self, name, content):
        self.write(f"cosmyx-src/{name}/I18N.json", json.dumps(content, ensure_ascii=False))

    def po(self, lang):
        return (self.root / f"localization/i18n/{lang}/OrcaSlicer_{lang}.po").read_text(encoding="utf-8")

    def run_step(self):
        lines, err = [], io.StringIO()
        with redirect_stderr(err):
            code = apply_languages.main(["--root", str(self.root)], out=lines.append)
        return code, "".join(lines), err.getvalue()

    def assert_fails(self, *fragments):
        before = {p: p.read_bytes() for p in self.root.rglob("*.po")}
        code, _, err = self.run_step()
        self.assertEqual(code, 1)
        for fragment in fragments:
            self.assertIn(fragment, err)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*.po")})
        return err

    def test_copies_added_language_byte_for_byte(self):
        code, out, _ = self.run_step()
        self.assertEqual(code, 0)
        target = self.root / "localization/i18n/da_DK/OrcaSlicer_da_DK.po"
        self.assertEqual(target.read_bytes(), ADDED.encode("utf-8"))
        self.assertEqual(out, "apply_languages: 1 catalogue(s) copied; entries: none")

    def test_refuses_when_orca_ships_the_language(self):
        self.write("localization/i18n/da_DK/OrcaSlicer_da_DK.po", HEADER.format(n=2))
        self.assert_fails("localization/i18n/da_DK already exists", "Orca now ships da_DK")

    def test_refuses_when_orca_ships_the_folder_only(self):
        (self.root / "localization/i18n/da_DK").mkdir(parents=True)
        self.assert_fails("already exists")

    def test_refuses_a_language_subfolder_in_the_addition(self):
        self.write("cosmyx-src/languages/addition/el_GR/OrcaSlicer_el_GR.po", ADDED)
        self.assert_fails("addition/el_GR", "OrcaSlicer_<lang>.po")

    def test_refuses_a_misnamed_file_in_the_addition(self):
        self.write("cosmyx-src/languages/addition/el_GR.po", ADDED)
        self.assert_fails("addition/el_GR.po", "OrcaSlicer_<lang>.po")

    def test_sets_existing_msgstr_and_clears_fuzzy(self):
        self.feature("cloud", {"fr": [{"msgid": "Open %s", "msgstr": "Ouvrir %s"},
                                      {"msgid": "Print", "msgstr": "Imprimer"}]})
        code, out, _ = self.run_step()
        self.assertEqual(code, 0)
        expected = FR.replace('#, fuzzy, c-format\n#| msgid "Old %s"\n', "#, c-format\n") \
                     .replace("Ouvrir ancien %s", "Ouvrir %s")
        self.assertEqual(self.po("fr"), expected)
        self.assertIn("fr 1 set/0 added", out)

    def test_appends_new_entry_without_touching_others(self):
        self.feature("cloud", {"fr": [{"msgid": "Cosmyx cloud", "msgstr": "Cloud « Cosmyx »\nligne"}]})
        self.assertEqual(self.run_step()[0], 0)
        self.assertEqual(self.po("fr"), FR + '\nmsgid "Cosmyx cloud"\n'
                         'msgstr ""\n"Cloud « Cosmyx »\\n"\n"ligne"\n')

    def test_context_separates_entries(self):
        self.feature("cloud", {"fr": [{"msgctxt": "Navigation", "msgid": "Back", "msgstr": "Précédent"},
                                      {"msgctxt": "Camera View", "msgid": "Back", "msgstr": "Arrière"}]})
        code, out, _ = self.run_step()
        self.assertEqual(code, 0)
        po = self.po("fr")
        self.assertIn('msgctxt "Navigation"\nmsgid "Back"\nmsgstr "Précédent"\n', po)
        self.assertTrue(po.endswith('msgctxt "Camera View"\nmsgid "Back"\nmsgstr "Arrière"\n'))
        self.assertIn("fr 1 set/1 added", out)

    def test_plural_entries(self):
        self.feature("cloud", {"fr": [
            {"msgid": "%1% object", "msgid_plural": "%1% objects", "msgstr": ["%1% pièce", "%1% pièces"]},
            {"msgid": "%1% printer", "msgid_plural": "%1% printers", "msgstr": ["%1% imprimante", "%1% imprimantes"]},
        ]})
        self.assertEqual(self.run_step()[0], 0)
        po = self.po("fr")
        self.assertIn('msgstr[0] "%1% pièce"\nmsgstr[1] "%1% pièces"\n', po)
        self.assertTrue(po.endswith('msgid "%1% printer"\nmsgid_plural "%1% printers"\n'
                                    'msgstr[0] "%1% imprimante"\nmsgstr[1] "%1% imprimantes"\n'))

    def test_plural_count_must_match_header(self):
        self.feature("cloud", {"fr": [{"msgid": "%1% printer", "msgid_plural": "%1% printers",
                                       "msgstr": ["%1% imprimante"]}]})
        self.assert_fails("1 plural forms", "nplurals=2")

    def test_plural_against_singular_is_an_error(self):
        self.feature("cloud", {"fr": [{"msgid": "Print", "msgid_plural": "Prints", "msgstr": ["a", "b"]}]})
        self.assert_fails("singular in the catalogue")

    def test_unknown_language(self):
        self.feature("cloud", {"xx_YY": [{"msgid": "Print", "msgstr": "?"}]})
        self.assert_fails("unknown language folder 'xx_YY'")

    def test_malformed_entry(self):
        self.feature("cloud", {"fr": [{"msgid": "Print", "msgstr": "x", "comment": "no"}]})
        self.assert_fails("cloud/I18N.json fr entry 1", "unknown key(s) comment")

    def test_duplicate_conflict_names_both_features(self):
        self.feature("alpha", {"fr": [{"msgid": "Cloud", "msgstr": "Nuage"}]})
        self.feature("beta", {"fr": [{"msgid": "Cloud", "msgstr": "Cloud"}]})
        self.assert_fails("translated differently by alpha and beta")

    def test_same_translation_in_two_features_is_fine(self):
        self.feature("alpha", {"fr": [{"msgid": "Cloud", "msgstr": "Nuage"}]})
        self.feature("beta", {"fr": [{"msgid": "Cloud", "msgstr": "Nuage"}]})
        self.assertEqual(self.run_step()[0], 0)
        self.assertEqual(self.po("fr").count('msgid "Cloud"'), 1)

    def test_entries_go_into_added_language(self):
        self.feature("cloud", {"da_DK": [{"msgid": "Cloud", "msgstr": "Sky"}]})
        code, out, _ = self.run_step()
        self.assertEqual(code, 0)
        self.assertTrue(self.po("da_DK").endswith('msgid "Cloud"\nmsgstr "Sky"\n'))
        self.assertEqual(out, "apply_languages: 1 catalogue(s) copied; entries: da_DK 0 set/1 added")

    def test_idempotent(self):
        self.feature("cloud", {"fr": [{"msgid": "Open %s", "msgstr": "Ouvrir %s"},
                                      {"msgid": "Cloud", "msgstr": "Nuage"}],
                               "da_DK": [{"msgid": "Cloud", "msgstr": "Sky"}]})
        self.assertEqual(self.run_step()[0], 0)
        first = {p: p.read_bytes() for p in self.root.rglob("*.po")}
        code, out, _ = self.run_step()
        self.assertEqual(code, 0)
        self.assertEqual(first, {p: p.read_bytes() for p in self.root.rglob("*.po")})
        self.assertEqual(out, "apply_languages: 0 catalogue(s) copied; entries: da_DK 0 set/0 added, "
                              "fr 0 set/0 added")

    def test_crlf_catalogue_keeps_crlf(self):
        self.write("localization/i18n/fr/OrcaSlicer_fr.po", FR, newline="\r\n")
        self.feature("cloud", {"fr": [{"msgid": "Print", "msgstr": "Lancer"},
                                      {"msgid": "Cloud", "msgstr": "Nuage"}]})
        self.assertEqual(self.run_step()[0], 0)
        data = (self.root / "localization/i18n/fr/OrcaSlicer_fr.po").read_bytes()
        self.assertEqual(data.count(b"\n"), data.count(b"\r\n"))
        self.assertIn(b'msgid "Print"\r\nmsgstr "Lancer"\r\n', data)
        self.assertTrue(data.endswith(b'\r\n\r\nmsgid "Cloud"\r\nmsgstr "Nuage"\r\n'))

    def test_other_encoding_is_kept(self):
        text = FR.replace("charset=UTF-8", "charset=ISO-8859-1")
        (self.root / "localization/i18n/fr/OrcaSlicer_fr.po").write_bytes(text.encode("latin-1"))
        self.feature("cloud", {"fr": [{"msgid": "Cloud", "msgstr": "Nuagé"}]})
        self.assertEqual(self.run_step()[0], 0)
        data = (self.root / "localization/i18n/fr/OrcaSlicer_fr.po").read_bytes()
        self.assertIn('msgstr "Nuagé"'.encode("latin-1"), data)
        self.assertTrue(data.startswith(text.encode("latin-1")))


class RealTreeTest(unittest.TestCase):
    """The step on a copy of this checkout's catalogues and languages folder."""

    def test_real_catalogues_round_trip(self):
        for po in sorted((REPO / "localization" / "i18n").glob("*/*.po")) + sorted(HERE.glob("addition/*.po")):
            data = po.read_bytes()
            self.assertEqual(apply_languages.Catalogue(data, po.name).data(), data, po.name)

    def test_real_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(REPO / "localization" / "i18n", root / "localization" / "i18n")
            shutil.copytree(HERE, root / "cosmyx-src" / "languages",
                            ignore=shutil.ignore_patterns("__pycache__"))
            for path in sorted((REPO / "cosmyx-src").glob("*/I18N.json")):
                target = root / "cosmyx-src" / path.parent.name / "I18N.json"
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
            sample = root / "cosmyx-src" / "zz_sample" / "I18N.json"
            sample.parent.mkdir(parents=True)
            sample.write_text(json.dumps({
                "fr": [{"msgid": "Print", "msgstr": "Imprimer"},
                       {"msgid": "Cosmyx sample", "msgstr": "Exemple Cosmyx"}],
                "ga_IE": [{"msgid": "%1% sample", "msgid_plural": "%1% samples",
                           "msgstr": ["%1% a", "%1% b", "%1% c", "%1% d", "%1% e"]}],
            }), encoding="utf-8")
            additions = sorted(p.name[len("OrcaSlicer_"):-len(".po")] for p in (HERE / "addition").glob("*.po"))
            self.assertEqual(apply_languages.main(["--root", str(root)], out=lambda _: None), 0)
            for lang in additions:
                self.assertTrue((root / f"localization/i18n/{lang}/OrcaSlicer_{lang}.po").is_file(), lang)
            msgfmt = shutil.which("msgfmt")
            if not msgfmt:
                self.skipTest("msgfmt not installed")
            for po in sorted((root / "localization" / "i18n").glob("*/*.po")):
                result = subprocess.run([msgfmt, "--check-format", "--check-header",
                                         "-o", str(root / "out.mo"), str(po)],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, f"{po.name}: {result.stderr}")


if __name__ == "__main__":
    unittest.main()
