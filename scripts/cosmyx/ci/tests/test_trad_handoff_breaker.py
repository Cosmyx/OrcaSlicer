"""Breaker tests for the translations hand-off (decision 0258) and the shipped
translations check (content.py): inputs trad.py accepts or never writes, read
back the way the CI reads them."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

CI_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = CI_DIR.parents[2]
sys.path.insert(0, str(CI_DIR))

from artifact_checks import content  # noqa: E402
from common import CosmyxCIError  # noqa: E402
from test_artifact_checks_content import canonical, write_mo  # noqa: E402


def load_prepare():
    spec = importlib.util.spec_from_file_location("cosmyx_prepare_action_breaker",
                                                  REPO_ROOT / ".github" / "actions" / "prepare" / "prepare.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prepare = load_prepare()


class TranslationIndexBreakerTest(unittest.TestCase):
    def test_a_code_with_a_trailing_newline_is_refused(self) -> None:
        # LANGUAGE_RE ends with `$`, which also matches before a final "\n": "fr\n" passes
        # as a language folder code, although the docstring says anything else is refused.
        # It names a folder "fr\n" under localization/i18n (invalid on Windows).
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "trad.json").write_text(json.dumps({"languages": ["fr\n"]}), encoding="utf-8")
            with self.assertRaises(CosmyxCIError):
                prepare.read_translation_index(directory)


class ShippedTranslationsLineBreakerTest(unittest.TestCase):
    """trad.py splits a jsonl file on LF only and accepts U+0085, U+2028 and U+2029 inside
    a string (json.dumps with ensure_ascii=False writes them raw). content.read_entries
    uses str.splitlines(), which also breaks on them, so a valid file fails the check."""

    def test_unicode_line_separators_inside_a_string(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subject, resources = root / "subject", root / "app" / "resources"
            trad = subject / "cosmyx-src" / "trad"
            trad.mkdir(parents=True)
            (resources / "profiles").mkdir(parents=True)
            entries = [{"msgid": f"Line {n}", "msgstr": f"Ligne{sep}{n}"}
                       for n, sep in enumerate((" ", " ", "\x85"))]
            (trad / "fr.jsonl").write_bytes("".join(canonical(e) + "\n" for e in entries).encode("utf-8"))
            write_mo(resources / "i18n" / "fr" / "OrcaSlicer.mo", {e["msgid"]: e["msgstr"] for e in entries})
            records = content.translation_records("linux", "app", resources, subject)
            self.assertEqual([(r.path, r.status) for r in records], [("i18n/fr/OrcaSlicer.mo", "pass")],
                             [r.reason for r in records])


if __name__ == "__main__":
    unittest.main()
