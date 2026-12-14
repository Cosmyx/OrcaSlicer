"""Breaker tests, round 6, of the branding engine: the portability check of
the table paths and the apply-time triage of the text rows.

Each test reproduces a hole found while attacking the round-5 fixes and fails
until the engine is fixed, except the chained-row test, a guard rail kept so
the fix of the triage does not break rows designed to chain.
"""

from __future__ import annotations

import json
import unittest

from branding_fixture import DEV, RELEASE, TreeCase, branding, read, snapshot

WIDGET = "src/slic3r/GUI/Widget.cpp"


class ReservedWindowsNamesTest(unittest.TestCase):
    """`portable_problem` refuses CON, PRN, AUX, NUL, COM1-9 and LPT1-9 with
    any extension, but Windows reserves more device names: COM and LPT with
    the superscript digits 1, 2 and 3 (`COM¹`, listed in Microsoft's naming
    rules), the console devices `CONIN$` and `CONOUT$`, and a reserved name
    followed by spaces before its extension (`CON .txt` opens the console).
    Git for Windows refuses to check such a path out, so a table naming one
    validates on macOS and Linux and breaks the Windows build."""

    def assert_refused(self, path: str) -> None:
        with self.assertRaises(branding.BrandingError, msg=path):
            branding.check_relative(path)

    def test_com_with_a_superscript_digit(self) -> None:
        self.assert_refused("overlay/COM¹.svg")

    def test_lpt_with_a_superscript_digit(self) -> None:
        self.assert_refused("overlay/lpt³/apple.svg")

    def test_console_device_names(self) -> None:
        self.assert_refused("overlay/CONIN$.svg")
        self.assert_refused("overlay/conout$")

    def test_a_reserved_name_followed_by_spaces_before_the_extension(self) -> None:
        self.assert_refused("overlay/CON .svg")


class ApplyTimeTriageTest(TreeCase):
    """The apply-time triage (`apply.apply_rows`) compares each row with the
    rows the pre-guards found applicable, by value, and only within its own
    stage's earlier rows. Two holes follow."""

    use_git = True

    def colours(self, *rows) -> None:
        literals = [{"file": WIDGET, "count": 1, **row} for row in rows]
        self.write_json(branding.COLOURS_FILE, {"schema": 1, "literals": literals})

    def report(self) -> dict:
        return json.loads(read(self.root, branding.REPORT_FILE))

    def test_a_row_chained_on_the_previous_one_applies_and_is_idempotent(self) -> None:
        # Guard rail of the fix: row 2's old is row 1's new, designed to chain.
        self.colours(
            {"old": "wxColour(0, 150, 136)", "new": "wxColour(1, 2, 3)"},
            {"old": "wxColour(1, 2, 3)", "new": "wxColour(128, 0, 255)"},
        )
        self.commit("tables")
        self.assertEqual(self.apply(RELEASE)[0], 0)
        self.assertIn(b"wxColour(128, 0, 255)", read(self.root, WIDGET))
        first = snapshot(self.root)
        self.assertEqual(self.apply(RELEASE)[0], 0)
        self.assertEqual(snapshot(self.root), first)

    def test_a_duplicate_row_is_one_stale_finding_not_a_release_error(self) -> None:
        # Row 2 is the same row again: stale on the unbranded tree (row 1
        # already replaced the text) and stale at apply time, so the documented
        # rule is one info finding. Because the pre-guard's applicable set is
        # compared by value, row 2 is taken for row 1, reported twice with
        # contradicting findings (info "stale row skipped", then an error
        # "found once the earlier stages had written the file") and the
        # release build is refused.
        row = {"old": "wxColour(0, 150, 136)", "new": "wxColour(1, 2, 3)"}
        self.colours(row, row)
        self.commit("tables")
        code, _ = self.apply(RELEASE)
        named = [f for f in self.report()["findings"] if f["path"] == WIDGET]
        self.assertEqual(code, 0, named)
        self.assertEqual([f["level"] for f in named], ["info"], named)

    def test_a_row_an_earlier_stage_made_applicable_is_not_reported_skipped(self) -> None:
        # A product-name row whose old is the text a colour row writes: the
        # pre-guards report it "stale row skipped" on the unbranded tree, the
        # apply-time triage then applies it, and the report keeps the
        # "skipped" finding for a row that is in the shipped tree.
        self.colours({"old": "wxColour(0, 150, 136)", "new": "wxColour(1, 2, 3)"})
        self.write_json(
            f"{branding.PRODUCT_NAME_DIR}/patches.json",
            {"schema": 1, "rows": [{"file": WIDGET, "old": "wxColour(1, 2, 3)", "new": "brand()", "count": 1}]},
        )
        self.commit("tables")
        code, _ = self.apply(DEV)
        self.assertEqual(code, 0)
        applied = b"brand()" in read(self.root, WIDGET)
        skipped = [f for f in self.report()["findings"] if f["guard"] == "G8" and "skipped" in f["message"]]
        self.assertFalse(applied and skipped, (applied, skipped))


if __name__ == "__main__":
    unittest.main()
