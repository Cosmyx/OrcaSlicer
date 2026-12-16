"""Checks of the hook lines of the temporary cloud in development feature.

The message needs wxWidgets and the application, which the Catch2 target of
this feature does not build, so these tests read the sources and pin the facts
the feature relies on: every cloud login goes through the hook in
ShowUserLogin, the home page Login buttons through the hook in
handle_web_request (before the stealth mode dialog), the home page Cloud entry
through the hook in open_orca_cloud, the login side panel stays hidden, and the
test and extraction lists name the feature.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
GUI_APP = REPO_ROOT / "src" / "slic3r" / "GUI" / "GUI_App.cpp"
APP_CONFIG = REPO_ROOT / "src" / "libslic3r" / "AppConfig.cpp"
TESTS_CMAKE = REPO_ROOT / "tests" / "CMakeLists.txt"
LIST_TXT = REPO_ROOT / "localization" / "i18n" / "list.txt"

INCLUDE = '#include "Cosmyx/CloudInDevelopment.hpp" // Cosmyx'
LOGIN_HOOK = "        if (Cosmyx::show_cloud_in_development()) return; // Cosmyx: cloud login in development"
HOMEPAGE_HOOK = ('            if (stealth_blocked_login_commands.count(command_str) && '
                 'Cosmyx::show_cloud_in_development(true)) return ""; // Cosmyx: cloud login in development')
PANE_HOOK = "    if (Cosmyx::block_cloud_pane()) return; // Cosmyx: cloud pane in development"
SIDE_PANEL_HOOK = "    return true; // Cosmyx: login side panel hidden while the cloud is in development"
TESTS_HOOK = ("add_subdirectory(${CMAKE_SOURCE_DIR}/cosmyx-src/cloud-in-development/tests "
              "${CMAKE_CURRENT_BINARY_DIR}/cosmyx_cloud_in_development) # Cosmyx")
EXTRACTED = "src/slic3r/GUI/Cosmyx/CloudInDevelopment.hpp"


def read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


class GuiAppHookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.lines = read_lines(GUI_APP)

    def test_feature_lines_are_the_four_hooks(self) -> None:
        mine = [line for line in self.lines
                if "CloudInDevelopment" in line or "show_cloud_in_development" in line or "block_cloud_pane" in line]
        self.assertEqual(mine, [INCLUDE, LOGIN_HOOK, HOMEPAGE_HOOK, PANE_HOOK])

    def test_include_follows_the_login_dialog_header(self) -> None:
        index = self.lines.index(INCLUDE)
        self.assertEqual(self.lines[index - 1], '#include "WebUserLoginDialog.hpp"')

    def test_login_hook_opens_the_show_branch(self) -> None:
        start = self.lines.index("void GUI_App::ShowUserLogin(bool show, const std::string& provider)")
        index = self.lines.index(LOGIN_HOOK)
        self.assertEqual(self.lines[index - 1], "    if (show) {")
        self.assertLess(start, index)
        self.assertLess(index, start + 5)

    def test_login_dialog_is_built_only_after_the_login_hook(self) -> None:
        # Every cloud login funnels into ShowUserLogin: the dialog is built there only.
        creations = [i for i, line in enumerate(self.lines) if re.search(r"new ZUserLogin\(", line)]
        self.assertEqual(len(creations), 1)
        self.assertGreater(creations[0], self.lines.index(LOGIN_HOOK))

    def test_homepage_hook_follows_the_login_command_set(self) -> None:
        # Right after the set, not next to the stealth dialog test below, which upstream edits.
        index = self.lines.index(HOMEPAGE_HOOK)
        self.assertEqual(self.lines[index - 2:index],
                         ['                "homepage_bambu_login_or_register",', "            };"])

    def test_homepage_hook_runs_before_the_stealth_dialog(self) -> None:
        index = self.lines.index(HOMEPAGE_HOOK)
        dialog = next(i for i, line in enumerate(self.lines)
                      if "stealth_blocked_login_commands.count(command_str)) {" in line)
        self.assertLess(index, dialog)
        self.assertLess(dialog, index + 10)

    def test_homepage_hook_matches_the_login_commands_only(self) -> None:
        text = "\n".join(self.lines)
        match = re.search(r"stealth_blocked_login_commands = \{(.*?)\};", text, flags=re.DOTALL)
        self.assertIsNotNone(match)
        self.assertEqual(set(re.findall(r'"([^"]+)"', match.group(1))),
                         {"homepage_login_or_register", "homepage_orca_login_or_register",
                          "homepage_bambu_login_or_register"})

    def test_pane_hook_opens_open_orca_cloud(self) -> None:
        index = self.lines.index(PANE_HOOK)
        self.assertEqual(self.lines[index - 2], "void GUI_App::open_orca_cloud(const std::string& next)")
        self.assertEqual(self.lines[index - 1], "{")

    def test_homepage_cloud_entry_reaches_the_pane_hook(self) -> None:
        text = "\n".join(self.lines)
        self.assertRegex(text, r'command_str\.compare\("homepage_open_cloud"\) == 0\) \{\s*this->open_orca_cloud\(\);')


class AppConfigHookTests(unittest.TestCase):
    def test_login_side_panel_stays_hidden(self) -> None:
        lines = read_lines(APP_CONFIG)
        start = lines.index("bool AppConfig::get_hide_login_side_panel()")
        self.assertEqual(lines[start + 1], "{")
        self.assertEqual(lines[start + 2], SIDE_PANEL_HOOK)
        self.assertEqual(lines.count(SIDE_PANEL_HOOK), 1)


class ListsTests(unittest.TestCase):
    def test_catch2_tests_are_added_after_the_cli_block(self) -> None:
        lines = read_lines(TESTS_CMAKE)
        self.assertEqual(lines.count(TESTS_HOOK), 1)
        index = lines.index(TESTS_HOOK)
        self.assertEqual(lines[index - 2:index], ["    add_subdirectory(cli)", "endif ()"])

    def test_header_is_extracted_for_translation(self) -> None:
        lines = read_lines(LIST_TXT)
        self.assertEqual(lines.count(EXTRACTED), 1)
        self.assertEqual(lines[lines.index(EXTRACTED) - 1], "src/slic3r/GUI/WebUserLoginDialog.cpp")


if __name__ == "__main__":
    unittest.main()
