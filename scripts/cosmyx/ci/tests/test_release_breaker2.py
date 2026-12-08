"""Breaker tests, round 2, for scripts/cosmyx/ci/release.py, release_lib and the
marker profiles.py reads back (task T4, decisions 0250 and 0251).

Each test pins a behaviour the release mode must have and that the
implementation at the end of round 1 misses. The expected behaviour is cited
in each test. GitHub is a fake: nothing leaves the machine.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import profiles  # noqa: E402
import test_profiles  # noqa: E402
import test_release  # noqa: E402
from release_lib import plan, publish  # noqa: E402


class HandEditedBodyBreakerTests(unittest.TestCase):
    def test_text_added_below_the_marker_keeps_the_recorded_version(self) -> None:
        # Contract 1.11: the latest recorded version is the marker line `publish` writes in
        # the body of the release. `publish` makes a draft that a person publishes by hand
        # on GitHub (wiki release.md: "Publishing the draft stays a manual step"), and the
        # release editor lets them add text below it (a footer, GitHub's "Generate release
        # notes", which appends a "Full Changelog" line). The marker is then no longer the
        # last non-blank line and is ignored: the check falls back to Cosmyx.json at the
        # tag, which holds the unstamped AA.BB.00.00 (the stamp is never committed), so the
        # lower bound silently drops from 02.01.00.42 to nothing or to 02.01.00.00 and a
        # restarted run number passes again (plan section 2 "safety net").
        body = publish.release_body("# CosmoSlice 2.5.2-9\n\n- A change.\n", "02.01.00.42")
        body += "\n**Full Changelog**: https://example.invalid/compare/v2.5.2.8...v2.5.2.9\n"
        fake = test_profiles.FakeGh(release={"tag_name": "v2.5.2.9", "body": body},
                                    contents='{"version": "02.01.00.00"}')
        version, _ = profiles.latest_recorded_version("o/r", fake)
        self.assertEqual(str(version), "02.01.00.42")


class PreviousReleaseBreakerTests(unittest.TestCase):
    def test_the_notes_start_from_the_last_published_release_not_an_abandoned_tag(self) -> None:
        # release_lib/notes.py: the notes list the entries "absent from the CHANGELOG of the
        # previous release"; Plan.previous_tag is "the release the notes start from". A
        # failed release run leaves its tag (the CI never deletes one), and when the base
        # has moved the plan refuses it and advises "or bump patch_version". The next
        # release then takes that never-published tag as its previous release: its notes
        # say "Changes since v2.5.2.8" and drop every entry made between v2.5.2.7 (the
        # release users have) and the abandoned tag.
        state = test_release.remote({"v2.5.2.7": "7" * 40, "v2.5.2.8": "8" * 40}, {"DEV": test_release.BASE})
        made = plan.make_plan("2.5.2-9", "refs/heads/DEV", state, ["v2.5.2.7"], test_release.DAY,
                              test_release.BASE, test_release.no_parent)
        self.assertEqual(made.previous_tag, "v2.5.2.7")


if __name__ == "__main__":
    unittest.main()
