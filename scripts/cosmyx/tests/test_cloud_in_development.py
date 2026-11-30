"""Checks of the cloud login hooks (decision 0229): the two upstream hook lines
that replace the cloud login with the "feature in development" message stay
where the C++ relies on them, and the switch keeps the login off."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
GUI_APP = REPO_ROOT / "src" / "slic3r" / "GUI" / "GUI_App.cpp"
SWITCH = REPO_ROOT / "src" / "slic3r" / "GUI" / "Cosmyx" / "logic" / "CloudInDevelopment.hpp"

INCLUDE = '#include "Cosmyx/CloudInDevelopment.hpp" // Cosmyx'
LOGIN_HOOK = "        if (Cosmyx::show_cloud_in_development()) return; // Cosmyx"
HOMEPAGE_HOOK = (
    "            if (stealth_blocked_login_commands.count(command_str)"
    ' && Cosmyx::show_cloud_in_development(true)) return ""; // Cosmyx'
)


def hook_indexes(lines: list[str], prefix: str) -> list[int]:
    return [index for index, line in enumerate(lines) if line.startswith(prefix)]


class GuiAppHookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.lines = GUI_APP.read_text(encoding="utf-8").splitlines()

    def test_include_follows_the_login_dialog_header(self) -> None:
        # Not after OrcaCloudServiceAgent.hpp: feat/cosmyx-cloud-server puts its include there.
        self.assertEqual(self.lines.count(INCLUDE), 1)
        index = self.lines.index('#include "WebUserLoginDialog.hpp"')
        self.assertEqual(self.lines[index + 1], INCLUDE)

    def test_login_hook_opens_the_show_branch(self) -> None:
        hooks = hook_indexes(self.lines, LOGIN_HOOK)
        self.assertEqual(len(hooks), 1)
        start = self.lines.index("void GUI_App::ShowUserLogin(bool show, const std::string& provider)")
        self.assertEqual(self.lines[hooks[0] - 1], "    if (show) {")
        self.assertGreater(hooks[0], start)
        self.assertLess(hooks[0], start + 5)

    def test_login_dialog_is_created_only_after_the_hook(self) -> None:
        # Every cloud login funnels into ShowUserLogin: the dialog is built there only.
        creations = [index for index, line in enumerate(self.lines) if re.search(r"new ZUserLogin\(", line)]
        self.assertEqual(len(creations), 1)
        self.assertGreater(creations[0], hook_indexes(self.lines, LOGIN_HOOK)[0])

    def test_homepage_hook_runs_before_the_stealth_dialog(self) -> None:
        hooks = hook_indexes(self.lines, HOMEPAGE_HOOK)
        self.assertEqual(len(hooks), 1)
        self.assertIn("stealth_blocked_login_commands.count(command_str)", self.lines[hooks[0] + 1])
        self.assertIn("get_stealth_mode()", self.lines[hooks[0] + 1])

    def test_homepage_hook_matches_the_login_commands_only(self) -> None:
        text = "\n".join(self.lines)
        match = re.search(r"stealth_blocked_login_commands = \{(.*?)\};", text, flags=re.DOTALL)
        self.assertIsNotNone(match)
        commands = set(re.findall(r'"([^"]+)"', match.group(1)))
        self.assertEqual(
            commands,
            {"homepage_login_or_register", "homepage_orca_login_or_register", "homepage_bambu_login_or_register"},
        )

    def test_only_three_hook_lines(self) -> None:
        # Other Cosmyx features hook this file too, so count the in-development ones only.
        own = [line for line in self.lines if "// Cosmyx" in line and ("CloudInDevelopment" in line or "show_cloud_in_development" in line)]
        self.assertEqual(len(own), 3)


class SwitchTests(unittest.TestCase):
    def test_login_stays_off(self) -> None:
        text = SWITCH.read_text(encoding="utf-8")
        self.assertIn("inline constexpr bool cloud_login_available = false;", text)


if __name__ == "__main__":
    unittest.main()
