"""Checks of the Cosmyx-first vendor order in the setup guide printer list
(decision 0242): the hook line sits right after upstream's own ordering, and
running upstream's ordering followed by the hook puts Cosmyx first, then
Custom, then the other vendors in alphabetical order."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
GUIDE_JS = REPO_ROOT / "resources" / "web" / "guide" / "21" / "common.js"
HOOK = '\tpModel = [...pModel.filter(i=>i.vendor === "Cosmyx"), ...pModel.filter(i=>i.vendor !== "Cosmyx")]; // Cosmyx'


def ordering_lines(lines: list[str]) -> list[str]:
    """Upstream's ordering statements in HandleModelList, then the hook line."""
    start = lines.index('\tpModel = pModel.sort((a, b)=>(a["vendor"].localeCompare(b["vendor"])))')
    end = next(index for index, line in enumerate(lines) if line.startswith(HOOK))
    return lines[start : end + 1]


class HookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.lines = GUIDE_JS.read_text(encoding="utf-8").splitlines()

    def test_one_hook_line(self) -> None:
        self.assertEqual(len([line for line in self.lines if line.startswith(HOOK)]), 1)

    def test_hook_follows_the_custom_first_block(self) -> None:
        index = next(index for index, line in enumerate(self.lines) if line.startswith(HOOK))
        self.assertEqual(self.lines[index - 1], "\t];")
        self.assertEqual(self.lines[index - 2], '\t\t...pModel.filter(i=>i.vendor !== "Custom")')


class OrderTests(unittest.TestCase):
    def test_cosmyx_then_custom_then_alphabetical(self) -> None:
        node = shutil.which("node")
        if node is None:
            self.skipTest("node is not installed; the hook line itself is pinned by HookTests")
        models = [
            {"vendor": "Voron", "model": "V2"},
            {"vendor": "Cosmyx", "model": "Nova"},
            {"vendor": "Anker", "model": "M5"},
            {"vendor": "Custom", "model": "Generic"},
            {"vendor": "Cosmyx", "model": "SuperNova"},
            {"vendor": "BBL", "model": "X1"},
        ]
        body = "\n".join(ordering_lines(GUIDE_JS.read_text(encoding="utf-8").splitlines()))
        script = f"let pModel = {json.dumps(models)};\n{body}\nconsole.log(JSON.stringify(pModel));"
        result = subprocess.run([node, "-e", script], capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        order = [(model["vendor"], model["model"]) for model in json.loads(result.stdout)]
        self.assertEqual(
            order,
            [
                ("Cosmyx", "Nova"),
                ("Cosmyx", "SuperNova"),
                ("Custom", "Generic"),
                ("Anker", "M5"),
                ("BBL", "X1"),
                ("Voron", "V2"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
