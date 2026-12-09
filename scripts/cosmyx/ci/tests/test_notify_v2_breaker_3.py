"""Breaker tests, round 3, for notification schema 2 (decision 0253, wiki/cosmyx-ci/notify.md).

Contract held: a failed lookup adds one `Lookup failed (<what>): <reason>` line
to the run summary (notify.md, "Lookups"), and text taken from outside is
flattened to one line before it is shown (notify.md, "Bounds"). The catch-all
added for unexpected lookup errors and for a failing enrich() puts the raw
exception text in that note, so a multi-line message breaks the one-line note
and can forge extra lines in the summary (for example a fake
"Notification sent" line).
"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import notify  # noqa: E402
import notify_github  # noqa: E402

REPO = "Cosmyx/OrcaSlicer"
NOW = datetime(2026, 12, 9, 10, 30, 0, tzinfo=timezone.utc)
ENV = {
    "GITHUB_REPOSITORY": REPO,
    "GITHUB_WORKFLOW": "Cosmyx build",
    "GITHUB_SERVER_URL": "https://github.com",
    "GITHUB_RUN_ID": "123",
    "GITHUB_RUN_ATTEMPT": "1",
    "GITHUB_REF_NAME": "DEV",
    "GITHUB_SHA": "a" * 40,
}
FORGED = "boom\nNotification sent (HTTP 200)."


class RaisingApi:
    """Stands for GitHubApi: every lookup raises an unexpected, multi-line error."""

    usable = True
    repository = REPO

    def get_json(self, path: str):
        raise RuntimeError(FORGED)

    def get_log(self, job_id: int) -> str:
        raise notify_github.LookupFailed("HTTP 410")


class QuietApi:
    """Stands for GitHubApi: every lookup fails the expected way."""

    usable = True
    repository = REPO

    def get_json(self, path: str):
        raise notify_github.LookupFailed("HTTP 404")

    def get_log(self, job_id: int) -> str:
        raise notify_github.LookupFailed("HTTP 410")


class SummaryNotesStayOneLineTest(unittest.TestCase):
    def assert_one_line(self, notes: list[str]) -> None:
        for note in notes:
            self.assertNotIn("\n", note, f"summary note spans several lines: {note!r}")
            self.assertNotIn("\r", note, f"summary note spans several lines: {note!r}")

    def test_unexpected_lookup_error_note_is_one_line(self) -> None:
        _, notes = notify.make_payload("build-failed", "[]", "", "{}", ENV, RaisingApi(), NOW)
        self.assertTrue(any(note.startswith("Lookup error") for note in notes), notes)
        self.assert_one_line(notes)

    def test_enrich_fallback_note_is_one_line(self) -> None:
        with mock.patch.object(notify, "enrich", side_effect=RuntimeError(FORGED)):
            _, notes = notify.make_payload("build-failed", "[]", "", "{}", ENV, QuietApi(), NOW)
        self.assertTrue(any(note.startswith("Lookups stopped") for note in notes), notes)
        self.assert_one_line(notes)

    def test_note_from_huge_error_text_is_bounded(self) -> None:
        huge = "x" * 5000 + "\nNotification sent (HTTP 200)."
        with mock.patch.object(notify, "enrich", side_effect=RuntimeError(huge)):
            _, notes = notify.make_payload("build-failed", "[]", "", "{}", ENV, QuietApi(), NOW)
        stopped = [note for note in notes if note.startswith("Lookups stopped")]
        self.assertEqual(len(stopped), 1, notes)
        self.assertLessEqual(len(stopped[0]), notify.MAX_NOTE)
        self.assert_one_line(notes)


if __name__ == "__main__":
    unittest.main()
