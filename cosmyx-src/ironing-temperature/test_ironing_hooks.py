"""Checks of the hook lines of the Cosmyx per-filament ironing temperature.

The Catch2 target of this feature needs the dependencies built, so these tests read the
C++ source and pin the facts the hooks rely on: each Orca file carries exactly the hook
lines listed here, each at its place, and no other line names the feature.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
SRC = REPO_ROOT / "src"
PRINT_CONFIG = SRC / "libslic3r" / "PrintConfig.cpp"
GCODE = SRC / "libslic3r" / "GCode.cpp"
PRESET = SRC / "libslic3r" / "Preset.cpp"
TAB = SRC / "slic3r" / "GUI" / "Tab.cpp"
TESTS_CMAKE = REPO_ROOT / "tests" / "CMakeLists.txt"
LIST_TXT = REPO_ROOT / "localization" / "i18n" / "list.txt"
CONFIG_HEADER = SRC / "libslic3r" / "Cosmyx" / "IroningTemperature.hpp"
GCODE_HEADER = SRC / "libslic3r" / "Cosmyx" / "IroningTemperatureGCode.hpp"
I18N = HERE / "I18N.json"

PC_INCLUDE = '#include "Cosmyx/IroningTemperature.hpp" // Cosmyx'
PC_DEFINE = ("    Cosmyx::define_ironing_temperature(this->add(Cosmyx::ironing_temperature_key, coInts)); "
             "// Cosmyx")
PC_VALIDATE = ("        return Cosmyx::validate_ironing_temperature(*this, Slic3r::validate(fpc, under_cli)); "
               "// Cosmyx")

GC_INCLUDE = '#include "Cosmyx/IroningTemperatureGCode.hpp" // Cosmyx'
GC_TOWER = ("        gcode += Cosmyx::ironing_temperature_toolchange_gcode(gcodegen, "
            "gcodegen.m_print->full_print_config(), gcodegen.m_last_extrusion_role, "
            "gcodegen.on_first_layer()); // Cosmyx")
GC_EXTRUDE = ("    gcode += Cosmyx::ironing_temperature_gcode(*this, m_print->full_print_config(), "
              "m_last_extrusion_role, path.role(), this->on_first_layer()); // Cosmyx")
GC_SET_EXTRUDER = ("    gcode += Cosmyx::ironing_temperature_toolchange_gcode(*this, m_print->full_print_config(), "
                   "m_last_extrusion_role, this->on_first_layer()); // Cosmyx")

PRESET_KEY = '    "filament_ironing_temperature", // Cosmyx'
TAB_LINE = '        optgroup->append_single_option_line("filament_ironing_temperature", "", 0); // Cosmyx'
TESTS_HOOK = ("add_subdirectory(${CMAKE_SOURCE_DIR}/cosmyx-src/ironing-temperature/tests "
              "${CMAKE_CURRENT_BINARY_DIR}/cosmyx_ironing_temperature) # Cosmyx")
LIST_LINE = "src/libslic3r/Cosmyx/IroningTemperature.hpp"

FEATURE_WORDS = ("IroningTemperature", "ironing_temperature")


def read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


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


def feature_lines(lines: list[str]) -> list[str]:
    return [line for line in lines if any(word in line for word in FEATURE_WORDS)]


class PrintConfigHookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = PRINT_CONFIG.read_text(encoding="utf-8")
        self.lines = self.text.splitlines()

    def test_include_follows_the_own_header(self) -> None:
        self.assertEqual(self.lines.count(PC_INCLUDE), 1)
        self.assertEqual(self.lines[self.lines.index(PC_INCLUDE) - 1], '#include "PrintConfig.hpp"')

    def test_option_is_defined_with_the_fff_options(self) -> None:
        # Before the FFF tagging, so the option is an FFF option like its neighbours.
        body = function_body(self.text, r"PrintConfigDef::PrintConfigDef\(\)")
        self.assertEqual(body.count("Cosmyx::define_ironing_temperature("), 1)
        self.assertLess(body.index("this->init_fff_params();"), body.index("Cosmyx::define_ironing_temperature("))
        self.assertLess(body.index("Cosmyx::define_ironing_temperature("),
                        body.index("assign_printer_technology_to_unknown(this->options, ptFFF);"))
        self.assertEqual(self.lines.count(PC_DEFINE), 1)

    def test_validation_wraps_the_fff_branch(self) -> None:
        body = function_body(self.text, r"DynamicPrintConfig::validate\(bool under_cli\)")
        self.assertIn(PC_VALIDATE.strip(), body)
        self.assertNotIn("return Slic3r::validate(fpc, under_cli);", body)

    def test_no_other_line_names_the_feature(self) -> None:
        self.assertEqual(feature_lines(self.lines), [PC_INCLUDE, PC_DEFINE, PC_VALIDATE])


class GCodeHookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = GCODE.read_text(encoding="utf-8")
        self.lines = self.text.splitlines()

    def test_include_follows_the_first_include(self) -> None:
        self.assertEqual(self.lines.count(GC_INCLUDE), 1)
        self.assertEqual(self.lines.index(GC_INCLUDE), 1)

    def test_tower_hook_is_first_in_tool_change(self) -> None:
        # First thing, before append_tcr() writes the nozzle change markers the
        # pre-cooling pass anchors on.
        body = function_body(self.text, r"std::string WipeTowerIntegration::tool_change\(GCode &gcodegen, int extruder_id, bool finish_layer\)")
        self.assertTrue(body.lstrip("{ \n").startswith("std::string gcode;\n" + GC_TOWER))

    def test_extrude_hook_comes_before_the_role_is_recorded(self) -> None:
        self.assertEqual(self.lines.count(GC_EXTRUDE), 1)
        index = self.lines.index(GC_EXTRUDE)
        self.assertEqual(self.lines[index + 1], "    m_last_extrusion_role = path.role();")
        body = function_body(self.text, r"std::string GCode::_extrude_piece\(")
        self.assertIn(GC_EXTRUDE, body)

    def test_set_extruder_hook_follows_the_tool_change_retraction(self) -> None:
        self.assertEqual(self.lines.count(GC_SET_EXTRUDER), 1)
        index = self.lines.index(GC_SET_EXTRUDER)
        self.assertEqual(self.lines[index - 1], "    std::string gcode = this->retract(true, false);")
        body = function_body(self.text, r"std::string GCode::set_extruder\(unsigned int new_filament_id")
        self.assertIn(GC_SET_EXTRUDER, body)
        # In the multi-extruder path, before the T line that the pre-cooling pass anchors on
        # (the single extruder path returns earlier and has no hook: the _extrude_piece()
        # restore covers it).
        self.assertLess(body.index(GC_SET_EXTRUDER), body.rindex("m_writer.toolchange("))
        self.assertLess(body.index("m_writer.toolchange("), body.index(GC_SET_EXTRUDER))

    def test_no_other_line_names_the_feature(self) -> None:
        self.assertEqual(feature_lines(self.lines), [GC_INCLUDE, GC_TOWER, GC_EXTRUDE, GC_SET_EXTRUDER])


class GuiAndPresetHookTests(unittest.TestCase):
    def test_option_is_a_filament_preset_option(self) -> None:
        lines = read_lines(PRESET)
        self.assertEqual(lines.count(PRESET_KEY), 1)
        self.assertEqual(lines[lines.index(PRESET_KEY) - 1], '    "ironing_fan_speed",')
        self.assertEqual([line for line in lines if "filament_ironing_temperature" in line], [PRESET_KEY])

    def test_option_is_shown_under_the_nozzle_temperatures(self) -> None:
        lines = read_lines(TAB)
        self.assertEqual(lines.count(TAB_LINE), 1)
        index = lines.index(TAB_LINE)
        self.assertEqual(lines[index - 1], "        optgroup->append_line(line);")
        self.assertIn('get_option("nozzle_temperature", 0)', lines[index - 2])
        self.assertEqual([line for line in lines if "filament_ironing_temperature" in line], [TAB_LINE])

    def test_option_is_not_per_variant(self) -> None:
        # Indexed by filament id: listing it with the per-variant options would make the
        # G-code read the wrong column on a variant printer.
        body = PRINT_CONFIG.read_text(encoding="utf-8")
        start = body.index("std::set<std::string> filament_options_with_variant")
        self.assertNotIn("filament_ironing_temperature", body[start:body.index("};", start)])


class BuildAndCatalogHookTests(unittest.TestCase):
    def test_the_catch2_target_is_added_by_one_line(self) -> None:
        lines = read_lines(TESTS_CMAKE)
        self.assertEqual(lines.count(TESTS_HOOK), 1)
        self.assertEqual(lines[lines.index(TESTS_HOOK) - 1], "add_subdirectory(libnest2d)")
        self.assertEqual([line for line in lines if "ironing-temperature" in line], [TESTS_HOOK])

    def test_the_strings_are_extracted(self) -> None:
        lines = read_lines(LIST_TXT)
        self.assertEqual(lines.count(LIST_LINE), 1)
        self.assertEqual(lines[lines.index(LIST_LINE) - 1], "src/libslic3r/Preset.cpp")


class HeaderTests(unittest.TestCase):
    def test_config_header_does_not_pull_the_gcode_generator(self) -> None:
        # PrintConfig.cpp is linked into every libslic3r tool; GCode.hpp would drag the
        # G-code generator (and its 3MF/SVG dependencies) into them.
        self.assertNotIn("GCode", "\n".join(line for line in read_lines(CONFIG_HEADER) if line.startswith("#include")))

    def test_the_key_is_one_constant(self) -> None:
        text = CONFIG_HEADER.read_text(encoding="utf-8")
        self.assertEqual(text.count('"filament_ironing_temperature"'), 1)
        self.assertNotIn('"filament_ironing_temperature"', GCODE_HEADER.read_text(encoding="utf-8"))

    def test_every_new_string_has_a_french_translation(self) -> None:
        text = CONFIG_HEADER.read_text(encoding="utf-8")
        msgids = {"Ironing temperature",
                  "Nozzle temperature while this filament irons. The nozzle goes back to the print "
                  "temperature once ironing is done. 0 means no change."}
        joined = re.sub(r'"\s*\n\s*"', "", text)
        for msgid in msgids:
            self.assertIn(f'L("{msgid}")', joined)
        catalog = json.loads(I18N.read_text(encoding="utf-8"))
        french = {entry["msgid"]: entry["msgstr"] for entry in catalog["fr"]}
        self.assertEqual(set(french), msgids)
        for msgid, msgstr in french.items():
            self.assertTrue(msgstr and msgstr != msgid, msgid)


if __name__ == "__main__":
    unittest.main()
