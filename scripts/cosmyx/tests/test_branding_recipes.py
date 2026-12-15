"""Checks of the branding recipe layout: scripts/cosmyx/branding/branding.just
holds every branding recipe and the root justfile imports it, so `just`
lists them (decision 0268)."""

from __future__ import annotations

import re
import shutil
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
ROOT_JUSTFILE = REPO_ROOT / "justfile"
BRANDING = REPO_ROOT / "scripts" / "cosmyx" / "branding" / "branding.just"
IMPORT = "import 'scripts/cosmyx/branding/branding.just'"
EXPECTED = [
    "brand-check",
    "brand-apply",
    "brand-revert",
    "brand-sync",
    "brand-table",
    "brand-derive",
    "brand-derive-check",
    "brand-derive-stable",
]

# A recipe header: its name, then optional parameters (defaults included), then a colon.
RECIPE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*)(?:\s[^:\n]*)?:(?!=)", flags=re.MULTILINE)


def recipes(path: Path) -> list[str]:
    return RECIPE.findall(path.read_text(encoding="utf-8"))


class BrandingRecipeLayoutTests(unittest.TestCase):
    def test_root_justfile_imports_the_branding_recipes_once(self) -> None:
        lines = ROOT_JUSTFILE.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines.count(IMPORT), 1)

    def test_branding_file_holds_every_recipe_once(self) -> None:
        self.assertEqual(recipes(BRANDING), EXPECTED)

    def test_every_recipe_has_a_comment(self) -> None:
        lines = BRANDING.read_text(encoding="utf-8").splitlines()
        for index, line in enumerate(lines):
            if RECIPE.match(line):
                with self.subTest(recipe=line):
                    self.assertTrue(lines[index - 1].startswith("# "), line)

    def test_no_recipe_name_is_taken_twice(self) -> None:
        names = recipes(ROOT_JUSTFILE) + recipes(BRANDING)
        self.assertEqual(len(names), len(set(names)), names)

    @unittest.skipIf(shutil.which("just") is None, "just is not installed on this machine")
    def test_just_lists_every_recipe(self) -> None:
        result = subprocess.run(
            ["just", "--summary"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        listed = set(result.stdout.split())
        for name in EXPECTED:
            with self.subTest(recipe=name):
                self.assertIn(name, listed)


if __name__ == "__main__":
    unittest.main()
