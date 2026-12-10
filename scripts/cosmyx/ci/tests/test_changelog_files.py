"""The CosmoSlice changelogs of cosmyx-src/changelog/ parse as the release notes read them.

The "Cosmyx release" workflow builds its notes from these two files only
(release_lib/notes.py): a file that drifts from the format silently drops its
entries from the next release. These tests read the files of the branch.
"""

from __future__ import annotations

import re
import sys
import unittest

from test_sync_support import CI_DIR

sys.path.insert(0, str(CI_DIR))

import common  # noqa: E402
from release_lib import notes  # noqa: E402

ROOT = common.repo_root()
TWIN_AREA = "CI - DEV twin"


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class GlobalChangelogTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = read(notes.GLOBAL_PATH)
        self.entries = notes.parse(self.text)

    def test_the_ci_entries_are_read_under_unreleased(self) -> None:
        self.assertTrue(self.entries, "the global changelog holds no entry the release notes read")
        periods = re.findall(r"(?m)^## (.+)$", self.text)
        self.assertEqual(periods[:2], ["Rules", "Unreleased"])
        self.assertTrue({entry.area for entry in self.entries} <= {"CI", TWIN_AREA})
        self.assertTrue(any(entry.area == "CI" for entry in self.entries))

    def test_every_line_under_a_period_is_read(self) -> None:
        # A line the parser skips (a missing indent, a stray paragraph) loses text from the notes.
        visible = notes.visible_lines(self.text)
        start = visible.index("## Unreleased")
        for number, line in enumerate(visible[start + 1:], start + 2):
            if line.strip() and not line.startswith(("## ", "### ", "- ", "  ")):
                self.fail(f"{notes.GLOBAL_PATH}:{number}: line outside any entry: {line!r}")

    def test_the_twin_section_is_the_last_one(self) -> None:
        headings = re.findall(r"(?m)^##+ .+$", self.text)
        self.assertEqual(headings[-1], f"### {TWIN_AREA}")
        self.assertEqual(headings.count(f"### {TWIN_AREA}"), 1)

    def test_the_notes_render_every_entry(self) -> None:
        rendered = notes.render("2.5.3.1", "v2.5.3", None, self.entries, [])
        self.assertIn("## Changelog\n\n### Breaking changes, removals and migrations\n", rendered)
        self.assertIn("\n### CI\n", rendered)
        for entry in self.entries:
            self.assertIn(entry.text, rendered)


class ProfilesChangelogTest(unittest.TestCase):
    def test_it_starts_with_an_empty_unreleased_period(self) -> None:
        text = read(notes.PROFILES_PATH)
        self.assertEqual(re.findall(r"(?m)^## (.+)$", text), ["Rules", "Unreleased"])
        self.assertEqual(notes.parse(text), [])
        rendered = notes.render("2.5.3.1", "v2.5.3", None, [], notes.parse(text))
        self.assertIn("## Profiles changelog\n\nNo change recorded since the previous release.\n", rendered)


if __name__ == "__main__":
    unittest.main()
