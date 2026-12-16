"""Checks of the Cosmyx-first vendor order on the printer page of the setup guide.

The page sorts vendors alphabetically and moves Custom to the top; one hook
line right after that moves the Cosmyx vendor (its bundle id, which is what
WebGuideDialog sends as "vendor") in front. These tests pin the hook line and
its place, and run upstream's ordering plus the hook with node on a sample
list: Cosmyx, then Custom, then the other vendors in alphabetical order.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
GUIDE_JS = REPO_ROOT / "resources" / "web" / "guide" / "21" / "common.js"
SORT = '\tpModel = pModel.sort((a, b)=>(a["vendor"].localeCompare(b["vendor"])))'
HOOK = ('\tpModel = [...pModel.filter(i=>i.vendor === "Cosmyx"), '
        '...pModel.filter(i=>i.vendor !== "Cosmyx")]; // Cosmyx: Cosmyx machines first')


def read_lines() -> list[str]:
    return GUIDE_JS.read_text(encoding="utf-8").splitlines()


class HookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.lines = read_lines()

    def test_one_hook_line(self) -> None:
        self.assertEqual(self.lines.count(HOOK), 1)

    def test_hook_follows_the_custom_first_block(self) -> None:
        index = self.lines.index(HOOK)
        self.assertEqual(self.lines[index - 1], "\t];")
        self.assertEqual(self.lines[index - 2], '\t\t...pModel.filter(i=>i.vendor !== "Custom")')

    def test_hook_is_in_handle_model_list(self) -> None:
        start = self.lines.index("function HandleModelList( pVal )")
        self.assertLess(start, self.lines.index(SORT))
        self.assertLess(self.lines.index(SORT), self.lines.index(HOOK))


class OrderTests(unittest.TestCase):
    def test_cosmyx_then_custom_then_alphabetical(self) -> None:
        node = shutil.which("node")
        if node is None:
            self.skipTest("node is not installed; HookTests pin the hook line itself")
        lines = read_lines()
        body = "\n".join(lines[lines.index(SORT): lines.index(HOOK) + 1])
        models = [
            {"vendor": "Voron", "model": "V2"},
            {"vendor": "Cosmyx", "model": "Nova"},
            {"vendor": "Anker", "model": "M5"},
            {"vendor": "Custom", "model": "Generic"},
            {"vendor": "Cosmyx", "model": "SuperNova"},
            {"vendor": "BBL", "model": "X1"},
        ]
        script = f"let pModel = {json.dumps(models)};\n{body}\nconsole.log(JSON.stringify(pModel));"
        result = subprocess.run([node, "-e", script], capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        order = [(model["vendor"], model["model"]) for model in json.loads(result.stdout)]
        self.assertEqual(order, [
            ("Cosmyx", "Nova"),
            ("Cosmyx", "SuperNova"),
            ("Custom", "Generic"),
            ("Anker", "M5"),
            ("BBL", "X1"),
            ("Voron", "V2"),
        ])


if __name__ == "__main__":
    unittest.main()
