"""Checks of the hook lines of the Cosmyx tool change fan order.

The Catch2 target of this feature needs the full dependency build, so these
tests read the C++ source and pin the facts the fix relies on: CoolingBuffer.cpp
carries exactly the marked hook lines, the Tn line is copied before the new
tool's fan speed is written, a pending fan resume is turned into a fresh fan
command at the tool change, and the resume tag waits for a following Tn.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
COOLING = REPO_ROOT / "src" / "libslic3r" / "GCode" / "CoolingBuffer.cpp"
HELPER = REPO_ROOT / "src" / "libslic3r" / "Cosmyx" / "ToolChangeFan.hpp"
TESTS_CMAKE = REPO_ROOT / "tests" / "CMakeLists.txt"

INCLUDE = '#include "libslic3r/Cosmyx/ToolChangeFan.hpp" // Cosmyx'
TN_FIRST = "            new_gcode.append(line_start, line_end - line_start); // Cosmyx: Tn before fan"
RESUME_AT_TN = ("                    if (std::exchange(fan_speed_change_requests[CoolingLine::TYPE_FORCE_RESUME_FAN], false)) "
                "m_current_fan_speed = -1; // Cosmyx: resume after Tn")
RESUME_WAITS = ("                need_set_fan = !Cosmyx::resume_waits_for_tool_change(std::string_view(line_end, "
                "gcode.c_str() + gcode.size() - line_end), m_toolchange_prefix, m_current_extruder, m_num_extruders); "
                "// Cosmyx: resume after Tn")
TESTS_HOOK = ("add_subdirectory(${CMAKE_SOURCE_DIR}/cosmyx-src/tool-change-fan/tests "
              "${CMAKE_CURRENT_BINARY_DIR}/cosmyx_tool_change_fan) # Cosmyx")


def block_after(text: str, header: str) -> str:
    """The brace-balanced block that opens at the end of the unique line `header`."""
    if text.count(header) != 1:
        raise AssertionError(f"expected one {header!r}, found {text.count(header)}")
    start = text.index(header) + len(header) - 1
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    raise AssertionError(f"unbalanced block after {header!r}")


class CoolingBufferHookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = COOLING.read_text(encoding="utf-8")
        self.lines = self.text.splitlines()

    def test_hook_lines_are_the_only_cosmyx_lines(self) -> None:
        found = [line for line in self.lines if "Cosmyx" in line]
        self.assertEqual(found, [INCLUDE, TN_FIRST, RESUME_AT_TN, RESUME_WAITS])

    def test_include_follows_the_first_include(self) -> None:
        self.assertEqual(self.lines.index(INCLUDE), 1)
        self.assertEqual(self.lines[0], '#include "../GCode.hpp"')

    def test_tool_change_is_written_before_the_fan(self) -> None:
        body = block_after(self.text, "        if (line->type & CoolingLine::TYPE_SET_TOOL) {")
        statements = [line for line in body.splitlines()[1:] if line.strip()]
        # The Tn is copied first, and only once: no copy is left at the end.
        self.assertEqual(statements[0], TN_FIRST)
        self.assertEqual(body.count("new_gcode.append("), 1)
        # A resume held for this Tn forces the new tool's speed out after it.
        self.assertLess(body.index(RESUME_AT_TN), body.index("change_extruder_set_fan(true);"))
        self.assertLess(body.index("m_current_extruder = new_extruder;"), body.index(RESUME_AT_TN))

    def test_resume_waits_for_a_following_tool_change(self) -> None:
        body = block_after(self.text, "        } else if (line->type & CoolingLine::TYPE_FORCE_RESUME_FAN) {")
        self.assertIn(RESUME_WAITS, body.splitlines())
        self.assertNotIn("need_set_fan = true;", body)


class HelperTests(unittest.TestCase):
    def test_helper_is_header_only(self) -> None:
        source = HELPER.read_text(encoding="utf-8")
        self.assertTrue(re.search(r"^inline bool resume_waits_for_tool_change\(", source, re.MULTILINE))
        self.assertFalse(HELPER.with_suffix(".cpp").exists())


class TestsHookTests(unittest.TestCase):
    def test_the_catch2_target_is_added_by_one_line(self) -> None:
        lines = TESTS_CMAKE.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines.count(TESTS_HOOK), 1)
        # Right after the helper functions it calls, before the blank line.
        index = lines.index(TESTS_HOOK)
        self.assertEqual(lines[index - 2:index], ["    catch_discover_tests(${TARGET} ADD_TAGS_AS_LABELS)", "endfunction()"])
        self.assertEqual(lines[index + 1], "")
        self.assertEqual([line for line in lines if "tool-change-fan" in line], [TESTS_HOOK])


if __name__ == "__main__":
    unittest.main()
