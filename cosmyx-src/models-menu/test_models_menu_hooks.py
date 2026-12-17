"""Checks of the hook lines of the Cosmyx 3D models menu.

The menu needs wxWidgets and the application, which the Catch2 target of this
feature does not build, so these tests read the sources and pin the facts the
menu relies on: GUI_Factories.cpp carries exactly one include and two calls,
each call right after the "Add Handy models" item (the anchor the submenu goes
back after when the printer flips back to a Cosmyx machine), the menu follows
the Cosmyx machine flag, and the test and extraction lists name the feature.
"""

from __future__ import annotations

import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
FACTORIES = REPO_ROOT / "src" / "slic3r" / "GUI" / "GUI_Factories.cpp"
MENU = REPO_ROOT / "src" / "slic3r" / "GUI" / "Cosmyx" / "CosmyxModelsMenu.hpp"
TESTS_CMAKE = REPO_ROOT / "tests" / "CMakeLists.txt"
LIST_TXT = REPO_ROOT / "localization" / "i18n" / "list.txt"

INCLUDE = '#include "Cosmyx/CosmyxModelsMenu.hpp" // Cosmyx'
CALLS = {
    "&m_default_menu": "    Cosmyx::append_models_submenu(&m_default_menu, m_parent); // Cosmyx",
    "menu": "    Cosmyx::append_models_submenu(menu, m_parent); // Cosmyx",
}
HANDY = '    append_submenu({menu}, sub_menu_handy, wxID_ANY, _L("Add Handy models"), "", "menu_add_part",'
HANDY_END = "        []() {return true; }, m_parent);"
TESTS_HOOK = ("add_subdirectory(${CMAKE_SOURCE_DIR}/cosmyx-src/models-menu/tests "
              "${CMAKE_CURRENT_BINARY_DIR}/cosmyx_models_menu) # Cosmyx")
EXTRACTED = ["src/slic3r/GUI/Cosmyx/CosmyxModels.hpp", "src/slic3r/GUI/Cosmyx/CosmyxModelsMenu.hpp"]


def read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


class FactoriesHookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.lines = read_lines(FACTORIES)

    def test_feature_lines_are_the_three_hooks(self) -> None:
        mine = [line for line in self.lines if "CosmyxModelsMenu" in line or "append_models_submenu" in line]
        self.assertEqual(mine, [INCLUDE, CALLS["&m_default_menu"], CALLS["menu"]])

    def test_include_is_line_two(self) -> None:
        # Upstream rarely edits the top of the include block.
        self.assertEqual(self.lines[1], INCLUDE)

    def test_each_call_follows_the_handy_models_item(self) -> None:
        for menu, call in CALLS.items():
            with self.subTest(menu=menu):
                self.assertEqual(self.lines.count(call), 1)
                index = self.lines.index(call)
                self.assertEqual(self.lines[index - 2], HANDY.format(menu=menu))
                self.assertEqual(self.lines[index - 1], HANDY_END)

    def test_calls_are_in_the_two_context_menus(self) -> None:
        text = "\n".join(self.lines)
        for function, call in (("void MenuFactory::create_default_menu()", CALLS["&m_default_menu"]),
                               ("void MenuFactory::create_plate_menu()", CALLS["menu"])):
            with self.subTest(function=function):
                start = text.index(function)
                end = text.index("\n}\n", start)
                self.assertIn(call, text[start:end])


class MenuWiringTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = MENU.read_text(encoding="utf-8")

    def test_menu_reads_and_follows_the_machine_flag(self) -> None:
        self.assertIn('#include "slic3r/GUI/Cosmyx/CosmyxMachineHook.hpp"', self.text)
        self.assertIn("subscribe_printer_is_cosmyx(apply_printer_is_cosmyx);", self.text)
        self.assertIn("if (current_printer_is_cosmyx())", self.text)

    def test_reinsertion_uses_the_saved_slot(self) -> None:
        self.assertIn("slot_insert_position(ids, slot.anchor_id, slot.saved_index)", self.text)
        self.assertIn("build_models_submenu(menu, slot.parent, int(pos))", self.text)

    def test_items_are_found_by_id(self) -> None:
        self.assertNotIn("FindItem(_", self.text)
        self.assertIn("FindChildItem(slot.item_id)", self.text)

    def test_menus_are_forgotten_with_their_window(self) -> None:
        self.assertIn("parent->Bind(wxEVT_DESTROY", self.text)

    def test_gui_macros_come_before_the_catalogue(self) -> None:
        # CosmyxModels.hpp defines its own L() only when none is defined yet.
        self.assertLess(self.text.index('#include "slic3r/GUI/I18N.hpp"'),
                        self.text.index('#include "slic3r/GUI/Cosmyx/CosmyxModels.hpp"'))


class ListHookTests(unittest.TestCase):
    def test_tests_hook_line(self) -> None:
        lines = read_lines(TESTS_CMAKE)
        self.assertEqual(lines.count(TESTS_HOOK), 1)
        # Its own spot, apart from the other Cosmyx test lines, so merges with
        # the other features never touch the same lines.
        index = lines.index(TESTS_HOOK)
        self.assertEqual(lines[index - 1], "add_subdirectory(slic3rutils)")

    def test_sources_are_extracted(self) -> None:
        lines = read_lines(LIST_TXT)
        index = lines.index("src/slic3r/GUI/GUI_Factories.cpp")
        self.assertEqual(lines[index + 1:index + 3], EXTRACTED)
        for rel in EXTRACTED:
            self.assertTrue((REPO_ROOT / rel).is_file(), rel)


if __name__ == "__main__":
    unittest.main()
