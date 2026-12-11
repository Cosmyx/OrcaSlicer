"""Tests of scripts/cosmyx/trad.py (decision 0257).

The build tests need GNU gettext (msgcat, msgmerge, msgattrib, msgfmt: the
tools in trad.TOOLS). When one is missing they skip with that reason, unless
COSMYX_REQUIRE_GETTEXT=1 (the Linux CI tests job sets it), which turns the skip
into a failure. The union tests run real git merges
in temporary repositories carrying the committed cosmyx-src/trad/.gitattributes.
"""

from __future__ import annotations

import gettext
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
TRAD = REPO / "scripts" / "cosmyx" / "trad.py"
FIXTURES = HERE / "fixtures" / "trad" / "i18n"
ATTRIBUTES = REPO / "cosmyx-src" / "trad" / ".gitattributes"

sys.path.insert(0, str(TRAD.parent))
import trad  # noqa: E402


def line(**obj) -> str:
    return trad.canonical(obj)


def header(lang: str, forms: str = "nplurals=2; plural=(n != 1);") -> str:
    return trad.canonical({"header": {"Language": lang, "Plural-Forms": forms}})


def require_gettext() -> None:
    if all(shutil.which(tool) for tool in trad.TOOLS):
        return
    if os.environ.get("COSMYX_REQUIRE_GETTEXT", "").strip() == "1":
        raise AssertionError("GNU gettext is required (COSMYX_REQUIRE_GETTEXT=1) but one of " + ", ".join(trad.TOOLS) + " is missing")
    raise unittest.SkipTest("GNU gettext (" + ", ".join(trad.TOOLS) + ") is not installed; the Linux tests job runs these with it")


def make_root(base: Path) -> Path:
    root = base / "root"
    shutil.copytree(FIXTURES, root / "localization" / "i18n")
    (root / "cosmyx-src" / "trad").mkdir(parents=True)
    return root


def write_jsonl(root: Path, lang: str, lines: list[str]) -> Path:
    path = root / "cosmyx-src" / "trad" / f"{lang}.jsonl"
    path.write_bytes("".join(f"{text}\n" for text in lines).encode("utf-8"))
    return path


def run(*args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TRAD), *args], capture_output=True, text=True,
                          encoding="utf-8", env=env)


def load_mo(po: Path, work: Path) -> gettext.GNUTranslations:
    mo = work / "check.mo"
    subprocess.run(["msgfmt", "-c", "-o", str(mo), str(po)], check=True)
    with mo.open("rb") as handle:
        return gettext.GNUTranslations(handle)


class TempCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root = make_root(self.base)
        self.out = self.base / "out"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def check(self) -> subprocess.CompletedProcess:
        return run("check", "--root", str(self.root))

    def build(self, env: dict | None = None) -> subprocess.CompletedProcess:
        return run("build", "--root", str(self.root), "--out", str(self.out), env=env)

    def languages(self) -> list[str]:
        return json.loads((self.out / "trad.json").read_text(encoding="utf-8"))["languages"]


class SchemaTests(TempCase):
    def refused(self, lang: str, lines: list[str], where: str, words: str) -> None:
        write_jsonl(self.root, lang, lines)
        done = self.check()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn(where, done.stderr)
        self.assertIn(words, done.stderr)

    def test_valid_file_passes(self):
        write_jsonl(self.root, "fr", [line(msgid="A", msgstr="a"), line(msgctxt="Ctx", msgid="A", msgstr="b")])
        done = self.check()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("2 entries in 1 language", done.stdout)

    def test_identical_lines_are_folded(self):
        same = line(msgid="A", msgstr="a")
        write_jsonl(self.root, "fr", [same, line(msgid="B", msgstr="b"), same])
        done = self.check()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("2 entries", done.stdout)

    def test_same_key_different_translation_names_both_lines(self):
        self.refused("fr", [line(msgid="A", msgstr="a"), line(msgid="B", msgstr="b"), line(msgid="A", msgstr="z")],
                     "fr.jsonl:3", "as line 1")

    def test_not_json(self):
        self.refused("fr", [line(msgid="A", msgstr="a"), "{oops"], "fr.jsonl:2", "not JSON")

    def test_not_an_object(self):
        self.refused("fr", ['["A"]'], "fr.jsonl:1", "not a JSON object")

    def test_not_canonical(self):
        self.refused("fr", ['{"msgstr": "a", "msgid": "A"}'], "fr.jsonl:1", "not canonical")

    def test_ascii_escape_is_not_canonical(self):
        self.refused("fr", ['{"msgid":"A","msgstr":"\\u00e9"}'], "fr.jsonl:1", "not canonical")

    def test_blank_line(self):
        self.refused("fr", [line(msgid="A", msgstr="a"), ""], "fr.jsonl:2", "blank line")

    def test_bom(self):
        path = write_jsonl(self.root, "fr", [line(msgid="A", msgstr="a")])
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
        done = self.check()
        self.assertEqual(done.returncode, 1)
        self.assertIn("BOM", done.stderr)

    def test_crlf(self):
        path = write_jsonl(self.root, "fr", [line(msgid="A", msgstr="a")])
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        done = self.check()
        self.assertEqual(done.returncode, 1)
        self.assertIn("CR found", done.stderr)

    def test_no_final_newline(self):
        path = write_jsonl(self.root, "fr", [line(msgid="A", msgstr="a")])
        path.write_bytes(path.read_bytes().rstrip(b"\n"))
        done = self.check()
        self.assertEqual(done.returncode, 1)
        self.assertIn("no final newline", done.stderr)

    def test_not_utf8(self):
        path = write_jsonl(self.root, "fr", [])
        path.write_bytes(b'{"msgid":"A","msgstr":"\xe9"}\n')
        done = self.check()
        self.assertEqual(done.returncode, 1)
        self.assertIn("not UTF-8", done.stderr)

    def test_unknown_key(self):
        self.refused("fr", [line(msgid="A", msgstr="a", note="x")], "fr.jsonl:1", "unknown key(s) note")

    def test_missing_msgid(self):
        self.refused("fr", [line(msgstr="a")], "fr.jsonl:1", "needs msgid")

    def test_empty_msgid(self):
        self.refused("fr", [line(msgid="", msgstr="a")], "fr.jsonl:1", "msgid must be a non-empty string")

    def test_empty_msgstr(self):
        self.refused("fr", [line(msgid="A", msgstr="")], "fr.jsonl:1", "msgstr must be a non-empty string")

    def test_missing_msgstr(self):
        self.refused("fr", [line(msgid="A")], "fr.jsonl:1", "needs msgstr")

    def test_empty_msgctxt(self):
        self.refused("fr", [line(msgctxt="", msgid="A", msgstr="a")], "fr.jsonl:1", "msgctxt must be")

    def test_comment_not_a_string(self):
        self.refused("fr", [line(msgid="A", msgstr="a", comment=["x"])], "fr.jsonl:1", "comment must be")

    def test_msgstr_beside_plural(self):
        obj = {"msgid": "A", "msgid_plural": "As", "msgstr": "a", "msgstr[0]": "a", "msgstr[1]": "b"}
        self.refused("fr", [trad.canonical(obj)], "fr.jsonl:1", "unknown key(s) msgstr")

    def test_plural_missing_form_pl(self):
        obj = {"msgid": "A", "msgid_plural": "As", "msgstr[0]": "a", "msgstr[1]": "b"}
        self.refused("pl", [trad.canonical(obj)], "pl.jsonl:1", "nplurals=3")

    def test_plural_extra_form_ja(self):
        obj = {"msgid": "A", "msgid_plural": "As", "msgstr[0]": "a", "msgstr[1]": "b"}
        self.refused("ja", [trad.canonical(obj)], "ja.jsonl:1", "unknown key(s) msgstr[1]")

    def test_plural_empty_form(self):
        obj = {"msgid": "A", "msgid_plural": "As", "msgstr[0]": "a", "msgstr[1]": ""}
        self.refused("fr", [trad.canonical(obj)], "fr.jsonl:1", "msgstr[1] must be a non-empty string")

    def test_fuzzy_flag(self):
        self.refused("fr", [line(msgid="A", msgstr="a", flags=["fuzzy"])], "fr.jsonl:1", "sorted subset")

    def test_unsorted_flags(self):
        self.refused("fr", [line(msgid="A", msgstr="a", flags=["no-c-format", "boost-format"])],
                     "fr.jsonl:1", "sorted subset")

    def test_empty_flags(self):
        self.refused("fr", [line(msgid="A", msgstr="a", flags=[])], "fr.jsonl:1", "non-empty list")

    def test_header_refused_for_orca_language(self):
        self.refused("fr", [header("fr"), line(msgid="A", msgstr="a")], "fr.jsonl:1", "Orca already has fr")

    def test_new_language_needs_header(self):
        self.refused("eo", [line(msgid="A", msgstr="a")], "eo.jsonl", "needs a header line")

    def test_header_wrong_language(self):
        self.refused("eo", [header("de"), line(msgid="A", msgstr="a")], "eo.jsonl:1", "Language must be eo")

    def test_header_bad_plural_forms(self):
        self.refused("eo", [header("eo", "two forms"), line(msgid="A", msgstr="a")], "eo.jsonl:1", "Plural-Forms")

    def test_header_extra_field(self):
        bad = trad.canonical({"header": {"Language": "eo", "Plural-Forms": "nplurals=1; plural=0;", "X": "y"}})
        self.refused("eo", [bad, line(msgid="A", msgstr="a")], "eo.jsonl:1", "header line must be")

    def test_two_different_headers(self):
        self.refused("eo", [header("eo"), line(msgid="A", msgstr="a"), header("eo", "nplurals=1; plural=0;")],
                     "eo.jsonl:3", "second header line")

    def test_identical_headers_are_folded(self):
        write_jsonl(self.root, "eo", [header("eo"), line(msgid="A", msgstr="a"), header("eo")])
        self.assertEqual(self.check().returncode, 0)

    def test_case_twin_of_orca_language(self):
        self.refused("FR", [line(msgid="A", msgstr="a")], "FR.jsonl", "only by case")

    def test_bad_language_code(self):
        self.refused("french", [line(msgid="A", msgstr="a")], "french.jsonl", "must match")

    def test_nul_character_refused(self):
        # gettext cuts a string at NUL, so the shipped msgstr would be silently truncated.
        self.refused("fr", [line(msgid="A", msgstr="a"), line(msgid="B", msgstr="b\u0000c")], "fr.jsonl:2", "")

    def test_contradictory_format_flags_refused(self):
        self.refused("fr", [line(msgid="%d A", msgstr="%d a", flags=["c-format", "no-c-format"])],
                     "fr.jsonl:1", "contradict")

    def test_other_control_character_refused(self):
        self.refused("fr", [line(msgid="A", msgstr="a\u001bb")], "fr.jsonl:1", "control character")

    def test_header_plural_forms_trailing_newline_refused(self):
        # A trailing newline slips past a `$` anchor and adds an empty field to the built header.
        self.refused("eo", [header("eo", "nplurals=2; plural=(n != 1);\n"), line(msgid="A", msgstr="a")],
                     "eo.jsonl:1", "Plural-Forms")

    def test_header_nplurals_zero_refused(self):
        # nplurals=0 makes a plural entry valid with no msgstr form at all; gettext rejects it at build.
        obj = {"msgid": "%d file", "msgid_plural": "%d files"}
        self.refused("eo", [header("eo", "nplurals=0; plural=0;"), trad.canonical(obj)], "eo.jsonl:1", "Plural-Forms")

    @unittest.skipIf(os.name == "nt", "Windows file names cannot hold a newline")
    def test_language_code_with_trailing_newline_refused(self):
        # A `$` anchor accepts "eo\n", so the build would create an output folder named "eo\n".
        path = self.root / "cosmyx-src" / "trad" / "eo\n.jsonl"
        forms = "nplurals=1; plural=0;"
        path.write_bytes((trad.canonical({"header": {"Language": "eo\n", "Plural-Forms": forms}}) + "\n"
                          + line(msgid="A", msgstr="a") + "\n").encode("utf-8"))
        done = self.check()
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("must match", done.stderr)

    def test_extension_case_variant_is_not_silently_ignored(self):
        # *.jsonl globbing is case-sensitive on Linux and macOS but not on Windows, so fr.JSONL
        # would be built on one OS and silently dropped on the others.
        (self.root / "cosmyx-src" / "trad" / "fr.JSONL").write_bytes((line(msgid="A", msgstr="a") + "\n").encode())
        done = self.check()
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("fr.JSONL", done.stderr)

    def test_crlf_orca_catalogue_is_read(self):
        # The root .gitattributes leaves *.po at text=auto, so a Windows checkout (core.autocrlf=true)
        # has CRLF Orca catalogues; their header block must still be found.
        po = self.root / "localization" / "i18n" / "fr" / "OrcaSlicer_fr.po"
        po.write_bytes(po.read_bytes().replace(b"\n", b"\r\n"))
        write_jsonl(self.root, "fr", [line(msgid="A", msgstr="a")])
        done = self.check()
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_canonical_form_round_trip(self):
        text = '{"comment":"AI Translated","flags":["c-format"],"msgctxt":"Ctx","msgid":"%d é","msgstr":"%d 🎉"}'
        self.assertEqual(trad.canonical(json.loads(text)), text)
        write_jsonl(self.root, "fr", [text])
        self.assertEqual(self.check().returncode, 0)


class EmptyTests(TempCase):
    def test_no_trad_folder(self):
        shutil.rmtree(self.root / "cosmyx-src")
        self.assertEqual(self.check().returncode, 0)
        done = self.build()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.languages(), [])
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["trad.json"])

    def test_empty_file(self):
        write_jsonl(self.root, "fr", [])
        done = self.build()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.languages(), [])

    def test_empty_needs_no_gettext(self):
        empty = self.base / "nobin"
        empty.mkdir()
        env = dict(os.environ, PATH=str(empty), COSMYX_GETTEXT_BIN=str(empty))
        self.assertEqual(self.build(env).returncode, 0)

    def test_missing_tool_fails_naming_it(self):
        write_jsonl(self.root, "fr", [line(msgid="A", msgstr="a")])
        empty = self.base / "nobin"
        empty.mkdir()
        done = self.build(dict(os.environ, PATH=str(empty), COSMYX_GETTEXT_BIN=str(empty)))
        self.assertEqual(done.returncode, 1)
        self.assertIn("msgcat not found", done.stderr)
        self.assertIn("install GNU gettext", done.stderr)
        self.assertFalse((self.out / "fr").exists())

    def test_check_failure_builds_nothing(self):
        write_jsonl(self.root, "fr", [line(msgid="A")])
        self.assertEqual(self.build().returncode, 1)
        self.assertFalse(self.out.exists())

    def test_usage_error(self):
        self.assertEqual(run("build").returncode, 2)


class BuildTests(TempCase):
    def setUp(self) -> None:
        require_gettext()
        super().setUp()

    def built(self, lang: str) -> Path:
        return self.out / lang / f"OrcaSlicer_{lang}.po"

    def build_ok(self) -> None:
        done = self.build()
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_escaping_round_trip(self):
        tricky = 'Say "hi" \\ back\nnext\ttab\rcr %1% 100%% é 🎉'
        write_jsonl(self.root, "fr", [line(msgid=tricky, msgstr=tricky + " fr")])
        self.build_ok()
        self.assertEqual(load_mo(self.built("fr"), self.base).gettext(tricky), tricky + " fr")

    def test_plural_forms_fr_pl_ja(self):
        counts = {"fr": 2, "pl": 3, "ja": 1}
        for lang, n in counts.items():
            obj = {"msgid": "%d file", "msgid_plural": "%d files", "flags": ["c-format"]}
            obj.update({f"msgstr[{i}]": f"%d {lang}{i}" for i in range(n)})
            write_jsonl(self.root, lang, [trad.canonical(obj)])
        self.build_ok()
        self.assertEqual(self.languages(), ["fr", "ja", "pl"])
        fr = load_mo(self.built("fr"), self.base)
        self.assertEqual([fr.ngettext("%d file", "%d files", k) for k in (1, 2)], ["%d fr0", "%d fr1"])
        pl = load_mo(self.built("pl"), self.base)
        self.assertEqual([pl.ngettext("%d file", "%d files", k) for k in (1, 3, 5)], ["%d pl0", "%d pl1", "%d pl2"])
        ja = load_mo(self.built("ja"), self.base)
        self.assertEqual(ja.ngettext("%d file", "%d files", 7), "%d ja0")

    def test_orca_header_bytes_kept(self):
        write_jsonl(self.root, "fr", [line(msgid="A", msgstr="a")])
        self.build_ok()
        orca = (FIXTURES / "fr" / "OrcaSlicer_fr.po").read_bytes()
        head = orca.split(b"\n\n", 1)[0] + b"\n\n"
        self.assertTrue(self.built("fr").read_bytes().startswith(head))

    def test_cosmyx_wins_over_translated_and_fuzzy(self):
        write_jsonl(self.root, "fr", [line(msgid="Translated", msgstr="Cosmyx"),
                                      line(msgid="Fuzzy", msgstr="Cosmyx fuzzy")])
        self.build_ok()
        catalogue = load_mo(self.built("fr"), self.base)
        self.assertEqual(catalogue.gettext("Translated"), "Cosmyx")
        self.assertEqual(catalogue.gettext("Fuzzy"), "Cosmyx fuzzy")
        self.assertEqual(catalogue.gettext("Untouched"), "Orca untouched fr")
        self.assertNotIn("Orca fr", self.built("fr").read_text(encoding="utf-8"))

    def test_msgctxt_kept_apart(self):
        write_jsonl(self.root, "fr", [line(msgctxt="Navigation", msgid="Back", msgstr="Retour")])
        self.build_ok()
        catalogue = load_mo(self.built("fr"), self.base)
        self.assertEqual(catalogue.pgettext("Navigation", "Back"), "Retour")
        self.assertEqual(catalogue.pgettext("Camera View", "Back"), "Orca back view fr")

    def test_comment_and_flags_written(self):
        write_jsonl(self.root, "fr", [line(msgid="%d A", msgstr="%d a", flags=["c-format"],
                                           comment="AI Translated\nNeeds human review: wording")])
        self.build_ok()
        text = self.built("fr").read_text(encoding="utf-8")
        self.assertIn("# AI Translated\n# Needs human review: wording\n#, c-format\nmsgid \"%d A\"", text)

    def test_msgfmt_failure_names_language_and_writes_nothing_for_it(self):
        write_jsonl(self.root, "fr", [line(msgid="%d A", msgstr="a", flags=["c-format"])])
        write_jsonl(self.root, "ja", [line(msgid="A", msgstr="a")])
        done = self.build()
        self.assertEqual(done.returncode, 1)
        self.assertIn("fr: msgfmt failed", done.stderr)
        self.assertFalse(self.built("fr").exists())
        self.assertTrue(self.built("ja").exists())
        self.assertEqual(self.languages(), ["ja"])

    def test_new_language_from_header_line(self):
        write_jsonl(self.root, "eo", [header("eo"), line(msgid="Hi", msgstr="Saluton ĉ")])
        self.build_ok()
        text = self.built("eo").read_text(encoding="utf-8")
        self.assertIn('"Language: eo\\n"', text)
        self.assertEqual(load_mo(self.built("eo"), self.base).gettext("Hi"), "Saluton ĉ")

    def test_in_place_output(self):
        write_jsonl(self.root, "fr", [line(msgid="Translated", msgstr="Cosmyx")])
        i18n = self.root / "localization" / "i18n"
        done = run("build", "--root", str(self.root), "--out", str(i18n))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(load_mo(i18n / "fr" / "OrcaSlicer_fr.po", self.base).gettext("Translated"), "Cosmyx")

    def test_override_keeps_orca_format_check(self):
        # Orca's entry is c-format; a Cosmyx override without flags must not drop that check,
        # or a wrong placeholder ships and crashes the formatting call at runtime.
        po = self.root / "localization" / "i18n" / "fr" / "OrcaSlicer_fr.po"
        po.write_bytes(po.read_bytes() + b'\n#, c-format\nmsgid "%d items"\nmsgstr "%d elements"\n')
        write_jsonl(self.root, "fr", [line(msgid="%d items", msgstr="%s elements")])
        done = self.build()
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("fr:", done.stderr)
        self.assertFalse(self.built("fr").exists())

    def test_in_place_build_of_a_new_language_can_run_again(self):
        # `just trad-build` writes into localization/i18n; the new language folder it creates must
        # not turn the header line into "Orca already has eo" on the next check or build.
        write_jsonl(self.root, "eo", [header("eo"), line(msgid="Hi", msgstr="Saluton")])
        i18n = self.root / "localization" / "i18n"
        for _ in range(2):
            done = run("build", "--root", str(self.root), "--out", str(i18n))
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.check().returncode, 0)

    def test_crlf_orca_catalogue_builds(self):
        po = self.root / "localization" / "i18n" / "fr" / "OrcaSlicer_fr.po"
        po.write_bytes(po.read_bytes().replace(b"\n", b"\r\n"))
        write_jsonl(self.root, "fr", [line(msgid="Translated", msgstr="Cosmyx")])
        self.build_ok()
        catalogue = load_mo(self.built("fr"), self.base)
        self.assertEqual(catalogue.gettext("Translated"), "Cosmyx")
        self.assertEqual(catalogue.gettext("Untouched"), "Orca untouched fr")

    def test_two_runs_are_byte_identical(self):
        write_jsonl(self.root, "fr", [line(msgid="A", msgstr="a é")])
        write_jsonl(self.root, "eo", [header("eo"), line(msgid="A", msgstr="a")])
        self.build_ok()
        first = {p.relative_to(self.out): p.read_bytes() for p in self.out.rglob("*") if p.is_file()}
        shutil.rmtree(self.out)
        self.build_ok()
        second = {p.relative_to(self.out): p.read_bytes() for p in self.out.rglob("*") if p.is_file()}
        self.assertEqual(first, second)
        self.assertEqual(len(first), 3)


def git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.org",
               GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.org")
    done = subprocess.run(["git", "-c", "core.autocrlf=false", *args], cwd=cwd, capture_output=True,
                          text=True, encoding="utf-8", env=env)
    if check and done.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {done.stdout}{done.stderr}")
    return done


BASE = line(msgid="Base", msgstr="base")
SHARED = line(msgid="Shared", msgstr="shared")
EO = header("eo")


class UnionTests(unittest.TestCase):
    """Two branches append to the same jsonl files and both add a new language."""

    def setUp(self) -> None:
        if shutil.which("git") is None:
            self.skipTest("git is not installed")
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def repo(self, attributes: bool = True, a_lines=None, b_lines=None) -> Path:
        repo = make_root(self.base)
        git(repo, "init", "-q", "-b", "main")
        if attributes:
            shutil.copyfile(ATTRIBUTES, repo / "cosmyx-src" / "trad" / ".gitattributes")
        write_jsonl(repo, "fr", [BASE])
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "base")
        for branch, extra, eo in (("a", a_lines, "A eo"), ("b", b_lines, "B eo")):
            git(repo, "checkout", "-q", "-b", branch, "main")
            lines = extra if extra is not None else [line(msgid=f"From {branch}", msgstr=branch), SHARED]
            write_jsonl(repo, "fr", [BASE] + lines)
            write_jsonl(repo, "eo", [EO, line(msgid=eo, msgstr=eo.lower())])
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "-m", branch)
        return repo

    def assert_union(self, fr: str, eo: str) -> None:
        fr_lines, eo_lines = fr.splitlines(), eo.splitlines()
        expected = [BASE, line(msgid="From a", msgstr="a"), line(msgid="From b", msgstr="b"), SHARED]
        self.assertEqual(sorted(fr_lines), sorted(expected))
        self.assertEqual(sorted(eo_lines), sorted([EO, line(msgid="A eo", msgstr="a eo"),
                                                   line(msgid="B eo", msgstr="b eo")]))

    def assert_tree_ok(self, repo: Path) -> None:
        trad_dir = repo / "cosmyx-src" / "trad"
        self.assert_union((trad_dir / "fr.jsonl").read_text(encoding="utf-8"),
                          (trad_dir / "eo.jsonl").read_text(encoding="utf-8"))
        done = run("check", "--root", str(repo))
        self.assertEqual(done.returncode, 0, done.stderr)
        require_gettext()
        done = run("build", "--root", str(repo), "--out", str(self.base / "out"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads((self.base / "out" / "trad.json").read_text())["languages"], ["eo", "fr"])

    def test_merge(self):
        repo = self.repo()
        git(repo, "checkout", "-q", "a")
        git(repo, "merge", "-q", "--no-edit", "b")
        self.assert_tree_ok(repo)

    def test_rebase(self):
        repo = self.repo()
        git(repo, "checkout", "-q", "b")
        git(repo, "rebase", "-q", "a")
        self.assert_tree_ok(repo)

    def test_cherry_pick(self):
        repo = self.repo()
        git(repo, "checkout", "-q", "a")
        git(repo, "cherry-pick", "b")
        self.assert_tree_ok(repo)

    def test_bare_merge_tree_with_attr_tree(self):
        repo = self.repo()
        bare = self.base / "bare.git"
        git(self.base, "clone", "-q", "--bare", str(repo), str(bare))
        # An unborn HEAD gives no attributes: only attr.tree supplies them.
        git(bare, "symbolic-ref", "HEAD", "refs/heads/unborn")
        self.assertNotEqual(git(bare, "merge-tree", "--write-tree", "a", "b", check=False).returncode, 0)
        tree = git(bare, "-c", "attr.tree=a", "merge-tree", "--write-tree", "a", "b").stdout.split()[0]
        show = lambda name: git(bare, "cat-file", "-p", f"{tree}:cosmyx-src/trad/{name}").stdout  # noqa: E731
        self.assert_union(show("fr.jsonl"), show("eo.jsonl"))

    def test_control_without_attribute_conflicts(self):
        repo = self.repo(attributes=False)
        git(repo, "checkout", "-q", "a")
        self.assertNotEqual(git(repo, "merge", "--no-edit", "b", check=False).returncode, 0)

    def test_same_key_different_msgstr_merges_then_check_fails(self):
        repo = self.repo(a_lines=[line(msgid="Key", msgstr="from a")], b_lines=[line(msgid="Key", msgstr="from b")])
        git(repo, "checkout", "-q", "a")
        git(repo, "merge", "-q", "--no-edit", "b")
        done = run("check", "--root", str(repo))
        self.assertEqual(done.returncode, 1)
        self.assertIn("same msgctxt and msgid as line", done.stderr)


class FlagUnionBreakerTests(TempCase):
    """An override must keep Orca's format check whatever state Orca's entry is in.

    Upstream's run_gettext merges new msgids untranslated and may leave entries
    fuzzy; a Cosmyx translation of such an entry is the common case. If its
    c-format flag is dropped, a wrong placeholder ships and the formatting call
    reads the wrong argument type at runtime.
    """

    def setUp(self) -> None:
        require_gettext()
        super().setUp()
        self.po = self.root / "localization" / "i18n" / "fr" / "OrcaSlicer_fr.po"

    def assert_wrong_placeholder_fails(self, orca_entry: str, cosmyx_line: str) -> None:
        self.po.write_bytes(self.po.read_bytes() + b"\n" + orca_entry.encode("utf-8"))
        write_jsonl(self.root, "fr", [cosmyx_line])
        done = self.build()
        built = self.out / "fr" / "OrcaSlicer_fr.po"
        self.assertEqual(done.returncode, 1, built.read_text(encoding="utf-8") if built.exists() else done.stderr)
        self.assertIn("fr:", done.stderr)
        self.assertFalse(built.exists())

    def test_override_of_untranslated_orca_entry_keeps_format_check(self):
        self.assert_wrong_placeholder_fails('#, c-format\nmsgid "Empty %d"\nmsgstr ""\n',
                                            line(msgid="Empty %d", msgstr="Vide %s"))

    def test_override_of_fuzzy_orca_entry_keeps_format_check(self):
        self.assert_wrong_placeholder_fails('#, fuzzy, c-format\nmsgid "Fuzzy %d"\nmsgstr "Flou %d"\n',
                                            line(msgid="Fuzzy %d", msgstr="Flou %s"))

    def test_override_of_fuzzy_orca_entry_with_context_keeps_format_check(self):
        self.assert_wrong_placeholder_fails('#, fuzzy, c-format\nmsgctxt "K"\nmsgid "Ctx %d"\nmsgstr "Ctx %d"\n',
                                            line(msgctxt="K", msgid="Ctx %d", msgstr="Ctx %s"))

    def test_override_of_fuzzy_orca_plural_entry_keeps_format_check(self):
        orca = ('#, fuzzy, c-format\nmsgid "%d part"\nmsgid_plural "%d parts"\n'
                'msgstr[0] "%d piece"\nmsgstr[1] "%d pieces"\n')
        cosmyx = trad.canonical({"msgid": "%d part", "msgid_plural": "%d parts",
                                 "msgstr[0]": "%s piece", "msgstr[1]": "%s pieces"})
        self.assert_wrong_placeholder_fails(orca, cosmyx)


class PipelineBreakerTests(TempCase):
    def setUp(self) -> None:
        require_gettext()
        super().setUp()

    def test_fuzzy_orca_header_is_kept_byte_for_byte_with_an_override(self):
        # Decision 0257 copies Orca's header block byte for byte. A fuzzy header
        # (as msginit writes it) keeps its mark when Cosmyx only adds strings,
        # but loses it when Cosmyx overrides one: the msgattrib --clear-fuzzy
        # step runs on the header too, and its output goes first in the merge.
        po = self.root / "localization" / "i18n" / "fr" / "OrcaSlicer_fr.po"
        po.write_bytes(po.read_bytes().replace(b'msgid ""\nmsgstr ""', b'#, fuzzy\nmsgid ""\nmsgstr ""', 1))
        head = po.read_bytes().split(b"\n\n", 1)[0] + b"\n\n"
        for msgid in ("Cosmyx only", "Translated"):
            with self.subTest(msgid=msgid):
                write_jsonl(self.root, "fr", [line(msgid=msgid, msgstr="Cosmyx")])
                done = self.build()
                self.assertEqual(done.returncode, 0, done.stderr)
                built = self.out / "fr" / "OrcaSlicer_fr.po"
                self.assertTrue(built.read_bytes().startswith(head), built.read_bytes()[:400])


if __name__ == "__main__":
    unittest.main()
