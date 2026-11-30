"""Tests of the scoped colour mappings (schema 2, decision 0230): row
precedence by files and context, tuple literal rows counted after the
hand-written rows, the dark-map key guard, and the charter checks of the
committed colours.json."""

from __future__ import annotations

import copy

import unittest

from branding_fixture import DEV, REPO_ROOT, TreeCase, branding, read, write
from branding import colours

PLUGINS = {"colours": [colours]}
WIDGET = "src/slic3r/GUI/Widget.cpp"
BAR = "src/slic3r/GUI/Widgets/ProgressBar.cpp"
DARK_MAP = colours.DARK_MAP_FILE


def row(source, target, **scope) -> dict:
    return dict({"from": source, "to": target, "role": "test", "source": "derived", "status": "validated"}, **scope)


PALETTE = {"blue": "#1567D8", "blue_dark": "#3D8BFF", "violet": "#8000FF", "violet_dark": "#A472F5", "green": "#007D37", "fill": "#2463C9"}

TABLE = {
    "schema": 2,
    "palette": PALETTE,
    "mappings": [
        row("#009688", "#1567D8"),
        row("#00675B", "#3D8BFF"),
        row("#009688", "#8000FF", files=["src/slic3r/GUI/Widgets/Progress*"]),
        row("#009688", "#A472F5", files=["src/slic3r/GUI/Widgets/Progress*"], context=r"SetPen"),
        row("#009688", "#2463C9", context=r"StateColor::Normal"),
    ],
    "ignore": ["#00AE42", "#1F8EEA"],
    "scopes": ["src/slic3r/*.cpp", "!src/slic3r/GUI/Cosmyx/*", "resources/web/*.css"],
    "literals": [],
    "snippets": [],
    "allow_residue": [],
}


class PrecedenceTest(unittest.TestCase):
    def table(self, relative: str):
        return colours.Resolver(TABLE).for_file(relative)

    def test_global_row_applies_everywhere(self) -> None:
        self.assertEqual(self.table(WIDGET).get("#009688", 'auto h = "#009688";'), "#1567D8")
        self.assertEqual(self.table(WIDGET).get("#00675B"), "#3D8BFF")
    def test_files_beat_global_and_context(self) -> None:
        table = self.table(BAR)
        self.assertEqual(table.get("#009688", "x"), "#8000FF")
        self.assertEqual(table.get("#009688", "c.append(0x009688, StateColor::Normal);"), "#8000FF")

    def test_files_and_context_beat_files(self) -> None:
        self.assertEqual(self.table(BAR).get("#009688", "dc.SetPen(wxPen(c));"), "#A472F5")

    def test_context_beats_global(self) -> None:
        self.assertEqual(self.table(WIDGET).get("#009688", "c.append(0x009688, StateColor::Normal);"), "#2463C9")

    def test_unmapped_colour_and_unmatched_file(self) -> None:
        self.assertIsNone(self.table(WIDGET).get("#123456"))
        scoped_only = dict(TABLE, mappings=[row("#009688", "#8000FF", files=["src/slic3r/GUI/Widgets/*"])])
        self.assertFalse(colours.Resolver(scoped_only).for_file(WIDGET))

    def test_longer_glob_wins_between_files_rows(self) -> None:
        table = dict(TABLE, mappings=[row("#009688", "#1567D8", files=["*.svg"]), row("#009688", "#8000FF", files=["*_hover*.svg"])])
        resolver = colours.Resolver(table)
        self.assertEqual(resolver.for_file("resources/images/a.svg").get("#009688"), "#1567D8")
        self.assertEqual(resolver.for_file("resources/images/a_hover.svg").get("#009688"), "#8000FF")

    def test_excluded_file_falls_back(self) -> None:
        table = dict(TABLE, mappings=[row("#009688", "#1567D8"), row("#009688", "#8000FF", files=["src/*", "!src/slic3r/GUI/Widget.cpp"])])
        resolver = colours.Resolver(table)
        self.assertEqual(resolver.for_file(WIDGET).get("#009688"), "#1567D8")
        self.assertEqual(resolver.for_file(BAR).get("#009688"), "#8000FF")

    def test_tie_on_one_line_is_an_error(self) -> None:
        table = dict(TABLE, mappings=[row("#009688", "#1567D8", context="a"), row("#009688", "#8000FF", context="b")])
        resolved = colours.Resolver(table).for_file(WIDGET)
        self.assertEqual(resolved.get("#009688", "a only"), "#1567D8")
        with self.assertRaises(branding.BrandingError):
            resolved.get("#009688", "a and b")

    def test_tie_with_the_same_target_is_not_ambiguous(self) -> None:
        # radio_off_hover.svg matches both `radio_*` and `*_hover*`, two
        # globs of the same length that both say blue.
        table = dict(
            TABLE,
            mappings=[
                row("#009688", "#1567D8", files=["resources/images/radio_*.svg"]),
                row("#009688", "#1567D8", files=["resources/images/*_hover*.svg"]),
            ],
        )
        resolved = colours.Resolver(table).for_file("resources/images/radio_off_hover.svg")
        self.assertEqual(resolved.get("#009688"), "#1567D8")
        self.assertEqual(resolved.hits, {0: 1})

    def test_hex_rewrite_uses_the_line(self) -> None:
        data = b'auto a = "#009688";\r\nc.append(wxColour("#009688"), StateColor::Normal);\n'
        new, counts = colours.rewrite_hex(data, self.table(WIDGET))
        self.assertEqual(new, b'auto a = "#1567D8";\r\nc.append(wxColour("#2463C9"), StateColor::Normal);\n')
        self.assertEqual(counts, {"#009688": 2})

    def test_global_table_keeps_only_global_rows(self) -> None:
        self.assertEqual(colours.mapping_table(TABLE), {"#009688": "#1567D8", "#00675B": "#3D8BFF"})
        self.assertEqual(colours.mapped_sources(TABLE), {"#009688", "#00675B"})

    def test_svg_only_rows(self) -> None:
        self.assertTrue(colours.svg_only(row("#009688", "#1567D8", files=["resources/images/*.svg", "!x.svg"])))
        self.assertFalse(colours.svg_only(row("#009688", "#1567D8", files=["src/*.cpp"])))
        self.assertFalse(colours.svg_only(row("#009688", "#1567D8")))


class ScopedTableProblemsTest(unittest.TestCase):
    def problems(self, mappings, schema=2) -> list:
        return colours.table_problems(dict(copy.deepcopy(TABLE), mappings=mappings, schema=schema))

    def test_sample_table_is_valid(self) -> None:
        self.assertEqual(colours.table_problems(TABLE), [])

    def test_same_colour_in_different_scopes_is_fine(self) -> None:
        self.assertEqual(self.problems(TABLE["mappings"]), [])

    def test_same_scope_twice_is_refused(self) -> None:
        twice = [row("#009688", "#1567D8", files=["a/*"]), row("#009688", "#8000FF", files=["a/*"])]
        self.assertTrue(any("for the same scope" in problem for problem in self.problems(twice)))
        self.assertTrue(self.problems([row("#009688", "#1567D8"), row("#009688", "#8000FF")]))

    def test_bad_scopes(self) -> None:
        self.assertTrue(self.problems([row("#009688", "#1567D8", files="a/*")]))
        self.assertTrue(self.problems([row("#009688", "#1567D8", files=[])]))
        self.assertTrue(self.problems([row("#009688", "#1567D8", files=["!a/*"])]))
        self.assertTrue(self.problems([row("#009688", "#1567D8", context="(")]))
        self.assertTrue(self.problems([row("#009688", "#1567D8", context="")]))

    def test_schema_1_holds_global_rows_only(self) -> None:
        self.assertEqual(self.problems([row("#009688", "#1567D8")], schema=1), [])
        self.assertTrue(self.problems([row("#009688", "#8000FF", files=["a/*"])], schema=1))


class DarkMapKeysTest(unittest.TestCase):
    TEXT = (
        "static std::map<wxColour, wxColour> gDarkColors{\n"
        '    {"#8000FF", "#A472F5"}, // Cosmyx\n'
        '    {"#009688", "#00675b"}, // rgb(0, 150, 136)\n'
        '    //{"#009688", "#4C4C54"},\n'
        '    {"#ffffff", "#2D2D31"},\n'
        "};\n"
        'auto other = {"#009688", "#000000"};\n'
    )

    def test_keys_in_order_without_comments(self) -> None:
        self.assertEqual(colours.dark_map_keys(self.TEXT), ["#8000FF", "#009688", "#FFFFFF"])
        self.assertEqual(colours.duplicate_dark_keys(self.TEXT), [])

    def test_duplicate_key_any_case(self) -> None:
        text = self.TEXT.replace('{"#ffffff"', '{"#00968A"').replace("};\n", '    {"#00968a", "#111113"},\n};\n', 1)
        self.assertEqual(colours.duplicate_dark_keys(text), ["#00968A"])

    def test_no_map(self) -> None:
        self.assertEqual(colours.dark_map_keys("int x;\n"), [])


class ScopedStageTest(TreeCase):
    """Scoped rows inside the engine pipeline, on the fake tree."""

    def setUp(self) -> None:
        super().setUp()
        write(self.root, BAR, 'dc.SetPen(wxPen(wxColour(0, 150, 136)));\nauto k = "#009688";\nc.append(wxColour(0, 150, 136), StateColor::Normal);\n')
        write(self.root, DARK_MAP, 'static std::map<wxColour, wxColour> gDarkColors{\n    {"#009688", "#00675b"},\n    {"#F0F0F1", "#333337"},\n};\n')
        self.table = copy.deepcopy(TABLE)
        self.table["literals"] = colours.literal_rows(self.root, self.table)
        self.save()

    def save(self) -> None:
        self.write_json(branding.COLOURS_FILE, self.table)

    def test_proposed_rows_follow_the_scope(self) -> None:
        bar = {(r["find"], r["replace"], r["count"]) for r in self.table["literals"] if r["file"] == BAR}
        # One text, two colours in one file: one row per line, the line as find.
        self.assertEqual(
            bar,
            {
                ("dc.SetPen(wxPen(wxColour(0, 150, 136)));", "dc.SetPen(wxPen(wxColour(164, 114, 245)));", 1),
                ("c.append(wxColour(0, 150, 136), StateColor::Normal);", "c.append(wxColour(128, 0, 255), StateColor::Normal);", 1),
            },
        )
        widget = [(r["find"], r["replace"]) for r in self.table["literals"] if r["file"] == WIDGET]
        self.assertEqual(widget, [("wxColour(0, 150, 136", "wxColour(21, 103, 216")])

    def test_apply_rewrites_per_scope(self) -> None:
        code, lines = self.apply(plugins=PLUGINS)
        self.assertEqual(code, 0, lines)
        self.assertEqual(
            read(self.root, BAR),
            b'dc.SetPen(wxPen(wxColour(164, 114, 245)));\nauto k = "#8000FF";\nc.append(wxColour(128, 0, 255), StateColor::Normal);\n',
        )
        self.assertEqual(read(self.root, WIDGET), b'auto c = wxColour(21, 103, 216); // brand\nauto h = "#1567D8";\n')

    def test_literal_rows_are_counted_after_hand_rows(self) -> None:
        hand = {"file": WIDGET, "find": "auto c = wxColour(0, 150, 136); // brand", "replace": "auto c = wxColour(0, 150, 136); // brand\nauto d = wxColour(0, 150, 136);", "count": 1, "reason": "hand row adding a use"}
        self.table["literals"] = [hand]
        rows = colours.literal_rows(self.root, self.table)
        self.assertEqual(rows[0], hand)
        widget = [r for r in rows[1:] if r["file"] == WIDGET]
        # The hand row added a second tuple: the generated row counts both.
        self.assertEqual([(r["find"], r["count"]) for r in widget], [("wxColour(0, 150, 136", 2)])
        self.table["literals"] = rows
        self.save()
        code, lines = self.apply(plugins=PLUGINS)
        self.assertEqual(code, 0, lines)
        self.assertEqual(read(self.root, WIDGET).count(b"wxColour(21, 103, 216)"), 2)

    def test_whole_line_rows_tell_nested_lines_apart(self) -> None:
        write(self.root, BAR, "    dc.SetPen(wxPen(wxColour(0, 150, 136)));\n        dc.SetPen(wxPen(wxColour(0, 150, 136)));\nc.append(wxColour(0, 150, 136), StateColor::Normal);\n")
        rows = colours.propose_literals(self.root, self.table)
        self.table["literals"] = rows
        self.save()
        code, lines = self.apply(plugins=PLUGINS)
        self.assertEqual(code, 0, lines)
        self.assertEqual(read(self.root, BAR).count(b"wxColour(164, 114, 245)"), 2)
        self.assertEqual(read(self.root, BAR).count(b"wxColour(128, 0, 255)"), 1)

    def test_duplicate_dark_key_after_apply_fails_and_reverts(self) -> None:
        # Two light keys mapped onto one colour: std::map would drop one.
        self.table["mappings"].append(row("#F0F0F1", "#1567D8"))
        self.save()
        before = read(self.root, DARK_MAP)
        code, lines = self.apply(plugins=PLUGINS)
        self.assertEqual(code, 1)
        self.assertTrue(any("gDarkColors key #1567D8" in line for line in lines), lines)
        self.assertEqual(read(self.root, DARK_MAP), before)

    def test_dead_scoped_row_warns(self) -> None:
        self.table["mappings"].append(row("#009688", "#8000FF", files=["src/slic3r/GUI/Nowhere.cpp"]))
        self.table["mappings"].append(row("#009688", "#8000FF", files=["resources/images/*.svg"]))
        self.save()
        findings = [f for f in colours.guards(self.ctx(DEV, PLUGINS), "pre") if "matches nothing" in f.message]
        self.assertEqual([f.level for f in findings if "Nowhere.cpp" in f.message], ["warning"])
        # SVG-only rows serve the icon candidates, never the code scopes.
        self.assertFalse([f for f in findings if ".svg" in f.message])

    def test_snippet_anchor_is_checked_after_the_literal_rows(self) -> None:
        self.table["snippets"] = [
            {"file": BAR, "anchor": 'auto k = "#009688";', "insert": "// after k", "count": 1, "reason": "test"},
            {"file": BAR, "anchor": "dc.SetPen(wxPen(wxColour(0, 150, 136)));", "insert": "// gone", "count": 1, "reason": "test"},
        ]
        self.save()
        errors = [f.message for f in colours.guards(self.ctx(DEV, PLUGINS), "pre") if f.level == "error"]
        # The second anchor only exists before its literal row runs.
        self.assertEqual(len(errors), 1)
        self.assertIn("dc.SetPen", errors[0])


# Colours the charter forbids in a UI, and greys too ambiguous to map globally.
FORBIDDEN_TARGETS = {"#B4B9DD", "#382D43", "#DFBFFF", "#F2E6FF", "#393444"}
NEVER_GLOBAL = {"#FFFFFF", "#000000", "#909090", "#808080"}
CHARTER = {
    "violet": ("#A472F5", "#8000FF", "#834FCF"),
    "blue": ("#3D8BFF", "#2463C9", "#3E76CF", "#1F54AB", "#8AB8FF", "#1567D8"),
    "green": ("#3CCB7F", "#1F9D5C", "#007D37", "#009D55"),
    "yellow": ("#F5A623", "#D98500", "#A35900", "#C37700"),
    "red": ("#F0524F", "#C42B2B", "#CC2D31", "#EF514E"),
    "dark ramp": ("#111113", "#1C1C1F", "#2A2A2E", "#38383D", "#4A4A50", "#6B6B73", "#8E8E96", "#B4B4BB", "#DCDCE0", "#F2F2F4"),
    "light ramp": ("#DADADF", "#EDEDF0", "#F7F7F9", "#E2E2E6", "#ACACB3", "#82838B", "#626169", "#44444A", "#29282C", "#18171A"),
}


class CommittedCharterTableTest(unittest.TestCase):
    """The committed colours.json follows the charter (decision 0230)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.table = branding.load_json(REPO_ROOT / branding.COLOURS_FILE)

    def test_no_forbidden_colour(self) -> None:
        palette = set(self.table["palette"].values())
        self.assertFalse(palette & FORBIDDEN_TARGETS)
        self.assertFalse({row["to"] for row in self.table["mappings"]} & FORBIDDEN_TARGETS)
        replaced = " ".join(row["replace"].upper() for row in self.table["literals"] + [dict(replace=s["insert"]) for s in self.table["snippets"]])
        for colour in FORBIDDEN_TARGETS:
            self.assertNotIn(colour, replaced)

    def test_every_charter_colour_is_in_the_palette(self) -> None:
        palette = set(self.table["palette"].values())
        for role, values in CHARTER.items():
            self.assertEqual([value for value in values if value not in palette], [], role)

    def test_ambiguous_greys_are_never_mapped_globally(self) -> None:
        self.assertFalse(set(colours.mapping_table(self.table)) & NEVER_GLOBAL)

    def test_default_teal_is_blue_and_progress_is_violet(self) -> None:
        resolver = colours.Resolver(self.table)
        self.assertEqual(resolver.for_file("src/slic3r/GUI/Tab.cpp").get("#009688", "x"), "#1567D8")
        self.assertEqual(resolver.for_file("src/slic3r/GUI/Widgets/ProgressBar.hpp").get("#009688", "x"), "#A472F5")
        self.assertEqual(resolver.for_file("src/slic3r/GUI/Widgets/StepCtrl.cpp").get("#009688", "x"), "#8000FF")

    def test_svg_roles(self) -> None:
        resolver = colours.Resolver(self.table)

        def icon(name: str) -> str:
            return resolver.for_file(f"resources/images/{name}").get("#009688")

        # Pictograms take the charter blue (the user found grey too faint);
        # the filament-colour placeholder keeps the grey BitmapCache swaps.
        self.assertEqual(icon("cut.svg"), "#1567D8")
        self.assertEqual(icon("cut_dark.svg"), "#3D8BFF")
        self.assertEqual(icon("outlined_rect.svg"), "#44444A")
        self.assertEqual(resolver.for_file("resources/web/model/img/info_g.svg").get("#009688"), "#3D8BFF")
        self.assertEqual(icon("check_on.svg"), "#007D37")
        self.assertEqual(icon("toggle_on.svg"), "#1567D8")
        self.assertEqual(icon("radio_on.svg"), "#1567D8")
        self.assertEqual(icon("one_layer_on_hover_dark.svg"), "#3D8BFF")
        self.assertEqual(icon("step_1.svg"), "#8000FF")
        self.assertEqual(icon("completed.svg"), "#007D37")

    def test_placeholder_overlay_keeps_the_grey_the_code_swaps(self) -> None:
        # BitmapCache and the ImGui texture replace exactly #44444A with the
        # filament colour once branded; a blue placeholder would never change.
        overlay = REPO_ROOT / "cosmyx-src/branding/overlay/resources/images/outlined_rect.svg"
        if not overlay.is_file():
            self.skipTest("outlined_rect.svg has no overlay on this branch")
        text = overlay.read_text(encoding="utf-8").upper()
        self.assertIn('FILL="#44444A"', text)
        self.assertNotIn("#1567D8", text)

    def test_dark_map_snippets_add_distinct_keys(self) -> None:
        inserts = "\n".join(row["insert"] for row in self.table["snippets"] if row["file"] == DARK_MAP)
        keys = colours.dark_map_keys("gDarkColors{\n" + inserts + "\n};")
        self.assertEqual(sorted(keys), ["#007D37", "#8000FF", "#82838B"])


if __name__ == "__main__":
    unittest.main()
