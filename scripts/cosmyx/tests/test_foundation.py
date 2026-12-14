"""Checks of the Cosmyx foundation files: justfile, decisions, the script test
runner, and what the base no longer carries."""

from __future__ import annotations

import importlib.util
import io
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

COSMYX_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = COSMYX_DIR.parents[1]


def load_module(name: str):
    """Import a script of scripts/cosmyx by file name."""
    spec = importlib.util.spec_from_file_location(name, COSMYX_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


decisions = load_module("decisions")
run_script_tests = load_module("run_script_tests")


# Feature recipe files the base justfile loads when a branch brings them.
FEATURE_IMPORTS = ("branding", "goldens", "languages")

# Recipes the base itself provides.
BASE_RECIPES = ("default", "test-scripts", "decisions")


class JustfileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = (REPO_ROOT / "justfile").read_text(encoding="utf-8")

    def recipes(self) -> list[str]:
        return re.findall(r"(?m)^([a-z][a-z0-9-]*)(?:\s+[A-Z_]+)*\s*:(?!=)", self.text)

    def test_imports_are_the_optional_feature_files(self) -> None:
        # Feature recipe files are created by their own branch, so every import
        # must be optional for the justfile to load before they exist. The CI
        # recipes (signing, sync, tests, version) live in the CI justfile.
        imports = re.findall(r"^(import\??)\s+'([^']+)'", self.text, flags=re.MULTILINE)
        expected = [("import?", f"scripts/cosmyx/just/{name}.just") for name in FEATURE_IMPORTS]
        self.assertEqual(imports, expected)

    def test_every_recipe_has_a_comment(self) -> None:
        lines = self.text.splitlines()
        for index, line in enumerate(lines):
            match = re.match(r"^([a-z][a-z0-9-]*)(\s+[A-Z_]+)*\s*:(?!=)", line)
            if match is None:
                continue
            with self.subTest(recipe=match.group(1)):
                self.assertGreater(index, 0)
                self.assertTrue(lines[index - 1].startswith("# "))

    def test_base_recipes_exist(self) -> None:
        recipes = self.recipes()
        for recipe in BASE_RECIPES:
            with self.subTest(recipe=recipe):
                self.assertIn(recipe, recipes)

    def test_upstream_workflow_recipes_are_gone(self) -> None:
        # build-all and build-status dispatched the upstream build_all.yml.
        recipes = self.recipes()
        for recipe in ("build-all", "build-status"):
            with self.subTest(recipe=recipe):
                self.assertNotIn(recipe, recipes)
        self.assertNotIn("build_all.yml", self.text)


class DroppedFilesTests(unittest.TestCase):
    """The rebuilt base leaves out what the later phases or the CI own."""

    def test_no_root_changelog(self) -> None:
        # Features write cosmyx-src/changelog/, seeded by the CI.
        self.assertFalse((REPO_ROOT / "CHANGELOG.md").exists())

    def test_no_feature_stubs(self) -> None:
        # Each feature branch brings its own extender.
        module = REPO_ROOT / "src" / "libslic3r" / "Cosmyx"
        for stem in ("BedTemperatureOff", "ChtNozzle", "IroningTemperature"):
            with self.subTest(stem=stem):
                self.assertEqual(sorted(module.glob(f"{stem}.*")), [])

    def test_no_dropped_decisions(self) -> None:
        # 0003 (root changelog slots) and 0005 (flatpak test assets) are not carried.
        directory = REPO_ROOT / "wiki" / "decisions"
        for number in ("0003", "0005"):
            with self.subTest(number=number):
                self.assertEqual(sorted(directory.glob(f"{number}-*.md")), [])

    def test_no_translation_graft(self) -> None:
        # Translations come from cosmyx-src/trad/ (decision 0257), not a graft.
        self.assertFalse((COSMYX_DIR / "i18n_graft.py").exists())
        self.assertFalse((REPO_ROOT / "localization" / "cosmyx").exists())
        for path in (REPO_ROOT / "justfile", COSMYX_DIR / "run_script_tests.py", COSMYX_DIR / "decisions.py"):
            text = path.read_text(encoding="utf-8")
            for name in ("i18n_graft", "localization/cosmyx", "i18n.just"):
                with self.subTest(path=path.name, name=name):
                    self.assertNotIn(name, text)


class DecisionTests(unittest.TestCase):
    def test_register_is_valid(self) -> None:
        found, errors = decisions.list_decisions(decisions.DECISIONS_DIR)
        self.assertEqual(errors, [])
        numbers = [number for number, _, _ in found]
        for number in ("0001", "0002", "0004", "0262"):
            self.assertIn(number, numbers)

    def test_bad_names_and_duplicates_are_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "README.md").write_text("# Register\n", encoding="utf-8")
            (directory / "0010-good-one.md").write_text("# 0010. Good one\n", encoding="utf-8")
            (directory / "0010-same-number.md").write_text("# 0010. Same number\n", encoding="utf-8")
            (directory / "11-Bad Name.md").write_text("# Bad\n", encoding="utf-8")
            (directory / "0012-no-title.md").write_text("no heading\n", encoding="utf-8")
            found, errors = decisions.list_decisions(directory)
        self.assertEqual([name for _, _, name in found], ["0010-good-one.md", "0010-same-number.md"])
        self.assertEqual(found[0][1], "Good one")
        self.assertIn("bad file name: 11-Bad Name.md", errors)
        self.assertIn("no title: 0012-no-title.md", errors)
        self.assertIn("duplicate number: 0010", errors)


class RunnerTests(unittest.TestCase):
    def run_pester(self, *, with_file: bool, powershell, require: bool) -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            if with_file:
                (directory / "Sample.Tests.ps1").write_text("Describe 'x' {}\n", encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                ok = run_script_tests.run_pester_tests(directory, powershell, require)
        return ok, out.getvalue() + err.getvalue()

    def test_no_pester_files_is_a_pass(self) -> None:
        ok, output = self.run_pester(with_file=False, powershell=None, require=True)
        self.assertTrue(ok)
        self.assertIn("nothing to run", output)

    def test_missing_powershell_skips_with_a_message(self) -> None:
        ok, output = self.run_pester(with_file=True, powershell=None, require=False)
        self.assertTrue(ok)
        self.assertIn("Pester skipped", output)

    def test_missing_powershell_fails_when_required(self) -> None:
        ok, output = self.run_pester(with_file=True, powershell=None, require=True)
        self.assertFalse(ok)
        self.assertIn("required", output)


if __name__ == "__main__":
    unittest.main()
