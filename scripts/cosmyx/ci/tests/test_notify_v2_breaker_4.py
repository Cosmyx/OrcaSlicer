"""Breaker tests, round 4, for notification schema 2 (decision 0253, wiki/cosmyx-ci/notify.md).

Contract held: every run summary note is masked, flattened to one line and cut
to 300 characters, "so error text quoted in a note can never add a line"
(notify.md, "Bounds"); a delivery failure writes one
`Notification failed: <reason>` line (notify.md, "Delivery").

The delivery failure line still quotes the raw exception text: only masked,
never flattened or bounded. A webhook that answers with a malformed status
line makes http.client raise BadStatusLine carrying that line verbatim (up to
64 KiB, carriage returns included), so the server can forge extra summary
lines such as a fake "Notification sent (HTTP 200)." and flood the summary.
"""

from __future__ import annotations

import os
import socket
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import notify  # noqa: E402

NOW = datetime(2026, 12, 9, 10, 30, 0, tzinfo=timezone.utc)
FORGED = "Notification sent (HTTP 200)."
# Room for the fixed text around the bounded reason on the failure line.
FIXED_TEXT = len("Notification failed: ") + len(". The job result is unchanged.")


def serve_bad_status_line(status_line: bytes) -> tuple[str, threading.Thread]:
    """A one-shot webhook that reads the request and answers `status_line`."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    def answer() -> None:
        try:
            conn, _ = listener.accept()
            with conn:
                conn.settimeout(5)
                data = b""
                while b"\r\n\r\n" not in data:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data += chunk
                conn.sendall(status_line)
        finally:
            listener.close()

    thread = threading.Thread(target=answer, daemon=True)
    thread.start()
    return f"http://127.0.0.1:{port}/hook", thread


class DeliveryFailureLineIsBoundedTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.summary = Path(self.tmp.name) / "summary.md"
        patcher = mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(self.summary)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def summary_lines(self) -> list[str]:
        return self.summary.read_text(encoding="utf-8").splitlines()

    def assert_one_bounded_failure_line(self) -> None:
        lines = self.summary_lines()
        # Heading plus the failure line: no notes are expected without lookups.
        self.assertEqual(len(lines), 2, f"failure text added summary lines: {[line[:80] for line in lines[:4]]!r}")
        self.assertTrue(lines[1].startswith("Notification failed:"), lines[1][:80])
        self.assertNotIn(FORGED, lines[1:])
        self.assertLessEqual(len(lines[1]), notify.MAX_NOTE + FIXED_TEXT,
                             f"failure line is {len(lines[1])} characters long")

    def test_malformed_status_line_from_the_webhook_stays_one_bounded_line(self) -> None:
        status_line = ("XTTP/1.1 200 OK\r" + FORGED + "\r" + "x" * 5000 + "\r\n\r\n").encode("ascii")
        url, thread = serve_bad_status_line(status_line)
        env = {"COSMYX_WEBHOOK_URL": url, "COSMYX_WEB_CREDENTIALS": "cred-value-123"}
        with mock.patch("sys.stdout"):
            code = notify.send("build-failed", "[]", "", False, environ=env, lookup=False, now=NOW)
        thread.join(5)
        self.assertEqual(code, 0)
        self.assert_one_bounded_failure_line()

    def test_multi_line_delivery_error_stays_one_bounded_line(self) -> None:
        error = OSError("boom\n" + FORGED + "\n" + "x" * 5000)
        env = {"COSMYX_WEBHOOK_URL": "https://example.invalid/hook", "COSMYX_WEB_CREDENTIALS": "cred-value-123"}
        with mock.patch.object(notify, "post", side_effect=error), mock.patch("sys.stdout"):
            code = notify.send("build-failed", "[]", "", False, environ=env, lookup=False, now=NOW)
        self.assertEqual(code, 0)
        self.assert_one_bounded_failure_line()


if __name__ == "__main__":
    unittest.main()
