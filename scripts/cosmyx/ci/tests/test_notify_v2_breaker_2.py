"""Breaker tests, round 2, for notification schema 2 (decision 0253, wiki/cosmyx-ci/notify.md).

Contract held: enrich() never raises on a lookup answer (notify.py), and a REST
value it cannot use is unknown (null) plus a summary note, never a crash of the
notification.
"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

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
RUN_PATH = f"repos/{REPO}/actions/runs/123"


class FakeApi:
    """Stands for GitHubApi: answers by path; a missing path is a LookupFailed."""

    usable = True
    repository = REPO

    def __init__(self, answers: dict) -> None:
        self.answers = answers

    def get_json(self, path: str):
        if path not in self.answers:
            raise notify_github.LookupFailed("HTTP 404")
        return self.answers[path]

    def get_log(self, job_id: int) -> str:
        raise notify_github.LookupFailed("HTTP 410")


class RunStartOutOfRangeTest(unittest.TestCase):
    """A run start that is a valid ISO string but out of datetime's UTC range
    must leave started_at and duration_seconds null, not escape make_payload."""

    def test_out_of_range_run_start_degrades_to_null(self) -> None:
        for started in ("9999-12-31T23:59:59-14:00", "0001-01-01T00:00:00+14:00"):
            with self.subTest(started):
                api = FakeApi({RUN_PATH: {"run_started_at": started}})
                try:
                    payload, _ = notify.make_payload("build-failed", "[]", "", "{}", ENV, api, NOW)
                except Exception as error:  # noqa: BLE001
                    self.fail(f"{type(error).__name__} escaped make_payload: the notification is lost")
                self.assertIsNone(payload["context"]["started_at"])
                self.assertIsNone(payload["context"]["duration_seconds"])


if __name__ == "__main__":
    unittest.main()
