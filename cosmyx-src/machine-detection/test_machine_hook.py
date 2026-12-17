"""Checks of the hook lines of the Cosmyx machine detection.

CosmyxMachineHook.hpp needs wxGetApp(), which the Catch2 target of this
feature does not build, so these tests read the C++ source and pin the facts
the hook relies on: Tab.cpp carries exactly one include and one call, the
call sits in Tab::on_presets_changed() for the printer tab, right after
the printer agent switch, and the first preset load at startup reaches it.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
TAB = REPO_ROOT / "src" / "slic3r" / "GUI" / "Tab.cpp"
GUI_APP = REPO_ROOT / "src" / "slic3r" / "GUI" / "GUI_App.cpp"
TESTS_CMAKE = REPO_ROOT / "tests" / "CMakeLists.txt"
MACHINE = REPO_ROOT / "src" / "libslic3r" / "Cosmyx" / "CosmyxMachine.hpp"

INCLUDE = '#include "Cosmyx/CosmyxMachineHook.hpp" // Cosmyx'
CALL = ("        Cosmyx::notify_printer_changed(); "
        "// Cosmyx: tell Cosmyx-only features whether the printer is a Cosmyx machine")
TESTS_HOOK = ("add_subdirectory(${CMAKE_SOURCE_DIR}/cosmyx-src/machine-detection/tests "
              "${CMAKE_CURRENT_BINARY_DIR}/cosmyx_machine_detection) # Cosmyx")


def function_body(text: str, signature: str) -> str:
    """The brace-balanced body of the first function whose header matches signature."""
    match = re.search(signature, text)
    if match is None:
        raise AssertionError(f"no function matching {signature!r}")
    start = text.index("{", match.end())
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    raise AssertionError(f"unbalanced body for {signature!r}")


class TabHookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = TAB.read_text(encoding="utf-8")
        self.lines = self.text.splitlines()

    def test_include_follows_the_own_header(self) -> None:
        self.assertEqual(self.lines.count(INCLUDE), 1)
        self.assertEqual(self.lines[self.lines.index(INCLUDE) - 1], '#include "Tab.hpp"')

    def test_call_follows_the_printer_agent_switch(self) -> None:
        self.assertEqual(self.lines.count(CALL), 1)
        index = self.lines.index(CALL)
        self.assertEqual(self.lines[index - 1].strip(), "wxGetApp().switch_printer_agent();")
        self.assertEqual(self.lines[index - 2].strip(), "if (m_type == Preset::TYPE_PRINTER) {")

    def test_call_is_in_on_presets_changed(self) -> None:
        body = function_body(self.text, r"void Tab::on_presets_changed\(\)")
        self.assertEqual(body.count("Cosmyx::notify_printer_changed();"), 1)
        # The early return only skips the call while the plater does not exist.
        self.assertLess(body.index("if (wxGetApp().plater() == nullptr)"),
                        body.index("Cosmyx::notify_printer_changed();"))

    def test_no_other_line_of_tab_names_the_feature(self) -> None:
        found = [line for line in self.lines
                 if "CosmyxMachineHook" in line or "notify_printer_changed" in line or "is_cosmyx" in line]
        self.assertEqual(sorted(found), sorted([INCLUDE, CALL]))

    def test_startup_reaches_the_call(self) -> None:
        # GUI_App::load_current_presets() calls Tab::load_current_preset() on
        # every tab; for the printer tab that calls on_presets_changed().
        body = function_body(self.text, r"void Tab::load_current_preset\(\)")
        self.assertIn("on_presets_changed();", body)
        loader = function_body(GUI_APP.read_text(encoding="utf-8"), r"void GUI_App::load_current_presets\(")
        self.assertIn("tab->load_current_preset();", loader)


class TestsHookTests(unittest.TestCase):
    def test_the_catch2_target_is_added_by_one_line(self) -> None:
        lines = TESTS_CMAKE.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines.count(TESTS_HOOK), 1)
        self.assertEqual(lines[lines.index(TESTS_HOOK) - 1], "add_subdirectory(fff_print)")
        self.assertEqual([line for line in lines if "machine-detection" in line], [TESTS_HOOK])


class VendorIdTests(unittest.TestCase):
    def test_vendor_id_is_one_constant(self) -> None:
        source = MACHINE.read_text(encoding="utf-8")
        self.assertEqual(source.count('"Cosmyx"'), 1)
        self.assertIn('inline constexpr const char* COSMYX_VENDOR_ID = "Cosmyx";', source)


if __name__ == "__main__":
    unittest.main()
