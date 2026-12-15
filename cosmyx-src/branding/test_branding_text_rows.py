"""Tests of the apply-time triage of the text rows: a row is applied to the
file as the earlier stages left it, and each row the tables ask for is either
in the shipped tree or named by its own finding."""

from __future__ import annotations

import json
import unittest

from branding_fixture import DEV, RELEASE, TreeCase, branding, guards, read, snapshot, svg

WIDGET = "src/slic3r/GUI/Widget.cpp"


class ChainedStageRowTest(TreeCase):
    """A row whose file an earlier stage replaced (here the overlay brands the
    image a colour literal names) no longer finds its text at apply time. The
    build then fails or names the row in a finding; it never reports the row
    as applied in silence."""

    use_git = True

    def test_a_row_the_overlay_made_stale_is_reported(self) -> None:
        self.add_image("resources/images/apple.svg", svg("#8000FF"))
        self.write_json(
            branding.COLOURS_FILE,
            {
                "schema": 1,
                "literals": [
                    {"file": "resources/images/apple.svg", "old": "#009688", "new": "#8000FF", "count": 1, "reason": "x"}
                ],
            },
        )
        self.commit("tables")
        code, _ = self.apply()
        report = json.loads(read(self.root, branding.REPORT_FILE))
        named = [f for f in report["findings"] if f["path"] == "resources/images/apple.svg" and f["level"] != "info"]
        self.assertTrue(code != 0 or named, report["findings"])


class ApplyTimeTriageTest(TreeCase):
    """The apply-time triage (`apply.apply_rows`) judges each row by its
    position, across the stages: rows designed to chain apply, a duplicate row
    is one stale finding, and a row an earlier stage made applicable is not
    reported skipped."""

    use_git = True

    def colours(self, *rows) -> None:
        literals = [{"file": WIDGET, "count": 1, **row} for row in rows]
        self.write_json(branding.COLOURS_FILE, {"schema": 1, "literals": literals})

    def report(self) -> dict:
        return json.loads(read(self.root, branding.REPORT_FILE))

    def test_a_row_chained_on_the_previous_one_applies_and_is_idempotent(self) -> None:
        # Row 2's old is row 1's new, designed to chain.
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
        # already replaced the text) and stale at apply time, so it gets one
        # info finding and the release build passes. Row 2 is never taken
        # for row 1 and reported twice with contradicting findings.
        row = {"old": "wxColour(0, 150, 136)", "new": "wxColour(1, 2, 3)"}
        self.colours(row, row)
        self.commit("tables")
        code, _ = self.apply(RELEASE)
        named = [f for f in self.report()["findings"] if f["path"] == WIDGET]
        self.assertEqual(code, 0, named)
        self.assertEqual([f["level"] for f in named], ["info"], named)

    def test_a_row_an_earlier_stage_made_applicable_is_not_reported_skipped(self) -> None:
        # A product-name row whose old is the text a colour row writes: stale
        # on the unbranded tree, applied at apply time, so the report does
        # not keep a "skipped" finding for a row that is in the shipped tree.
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


class DistinctRowsSameMessageTest(TreeCase):
    """Rows are known by their position: two different rows of one table
    whose finding reads the same (the message names `old` and the reason, not
    `new`) each keep their own finding in the apply report, as in `check`, so
    no row is ever dropped without a finding."""

    use_git = True

    def test_each_stale_row_keeps_its_own_finding(self) -> None:
        row = {"file": "missing/absent.cpp", "old": "wxColour(0, 150, 136)", "count": 1}
        self.write_json(
            branding.COLOURS_FILE,
            {"schema": 1, "literals": [{**row, "new": "wxColour(1, 2, 3)"}, {**row, "new": "wxColour(4, 5, 6)"}]},
        )
        self.commit("tables")
        checked = [finding for finding in guards.run(self.ctx(), "pre") if finding.guard == "G5"]
        self.assertEqual(len(checked), 2, checked)
        code, _ = self.apply(DEV)
        self.assertEqual(code, 0)
        report = json.loads(read(self.root, branding.REPORT_FILE))
        applied = [finding for finding in report["findings"] if finding["guard"] == "G5"]
        self.assertEqual(len(applied), len(checked), applied)


if __name__ == "__main__":
    unittest.main()
