"""Breaker tests for notification schema 2 (decision 0253, wiki/cosmyx-ci/notify.md).

Each test states the contract it holds the code to: the payload is always
valid JSON under MAX_PAYLOAD_BYTES, a lookup failure of any kind degrades to
null plus a summary note and never fails the step, secrets never reach the
payload, and every workflow job can be matched to its GitHub job.
"""

from __future__ import annotations

import http.client
import io
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import common  # noqa: E402
import notify  # noqa: E402
import notify_github  # noqa: E402
from sync_lib import outcome as sync_outcome  # noqa: E402

ROOT = common.repo_root()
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
JOBS_PATH = f"repos/{REPO}/actions/runs/123/attempts/1/jobs?per_page=100&page=1"
ARTIFACTS_PATH = f"repos/{REPO}/actions/runs/123/artifacts?per_page=100&page=1"


class FakeApi:
    """Stands for GitHubApi: answers by path; a missing path is a LookupFailed."""

    def __init__(self, answers: dict, logs: dict | None = None) -> None:
        self.answers = answers
        self.logs = logs or {}
        self.usable = True
        self.repository = REPO

    def get_json(self, path: str):
        if path not in self.answers:
            raise notify_github.LookupFailed("HTTP 404")
        return self.answers[path]

    def get_log(self, job_id: int) -> str:
        if job_id not in self.logs:
            raise notify_github.LookupFailed("HTTP 410")
        return self.logs[job_id]


def _strict_json(body: bytes):
    def refuse(name: str):
        raise ValueError(f"{name} is not JSON")
    return json.loads(body.decode("utf-8"), parse_constant=refuse)


class _Response:
    """A urllib response whose read() behaves as told."""

    def __init__(self, status: int, body: bytes = b"", error: BaseException | None = None) -> None:
        self.status = status
        self.headers = {}
        self._body = body
        self._error = error

    def read(self, amount: int | None = None) -> bytes:
        if self._error is not None:
            raise self._error
        return self._body if amount is None else self._body[:amount]

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None


class _Opener:
    def __init__(self, response: _Response) -> None:
        self.response = response

    def open(self, request, timeout=None):
        return self.response


class LookupFailuresNeverFailTheStepTest(unittest.TestCase):
    """Contract: REST failures degrade to null + a summary note and never fail the step."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        summary = Path(tmp.name) / "summary.md"
        patcher = mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_truncated_http_body_is_a_lookup_failure(self) -> None:
        # response.read() raises http.client.IncompleteRead (an HTTPException, not an
        # OSError) when the connection drops mid-body: it must become LookupFailed.
        broken = _Response(200, error=http.client.IncompleteRead(b"{\"jo", 100))
        with mock.patch.object(notify_github.urllib.request, "build_opener", return_value=_Opener(broken)):
            client = notify_github.GitHubApi({"GH_TOKEN": "x" * 20, "GITHUB_REPOSITORY": REPO})
            with self.assertRaises(notify_github.LookupFailed):
                client.get_json(RUN_PATH)

    def test_send_survives_a_dropped_connection_during_lookups(self) -> None:
        broken = _Response(200, error=http.client.IncompleteRead(b"", 10))
        env = dict(ENV, GH_TOKEN="x" * 20)
        buffer = io.StringIO()
        with mock.patch.object(notify_github.urllib.request, "build_opener", return_value=_Opener(broken)), \
                redirect_stdout(buffer):
            try:
                code = notify.send("build-failed", '[{"kind": "job", "id": "tests: failure"}]', "x", True,
                                   environ=env, now=NOW)
            except Exception as error:  # noqa: BLE001
                self.fail(f"a lookup failure escaped send(): {type(error).__name__}")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(buffer.getvalue())["schema"], notify.SCHEMA)

    def test_wrong_shaped_answers_degrade_to_null(self) -> None:
        # Valid JSON of an unexpected shape (an object where a login object is
        # expected) is an unexpected answer, not a crash of the notification.
        cases = {
            "run actor is a string": {RUN_PATH: {"actor": "alice", "triggering_actor": "bob"}},
            "pull user is a string": {RUN_PATH: {}, f"repos/{REPO}/pulls/7": {"user": "zoe", "head": "x"}},
        }
        for name, answers in cases.items():
            with self.subTest(name):
                try:
                    payload, notes = notify.make_payload("prs-in-conflict", '[{"kind": "pr", "id": "7"}]', "",
                                                         "{}", ENV, FakeApi(answers), NOW)
                except Exception as error:  # noqa: BLE001
                    self.fail(f"{name}: {type(error).__name__} escaped make_payload")
                self.assertEqual(payload["schema"], notify.SCHEMA)


class PayloadAlwaysValidAndBoundedTest(unittest.TestCase):
    """Contract: the payload is always valid JSON and at most MAX_PAYLOAD_BYTES, `truncated` set when cut."""

    def test_non_finite_artifact_size_never_makes_invalid_json(self) -> None:
        answers = {RUN_PATH: {}, ARTIFACTS_PATH: {"artifacts": [
            {"id": 5, "name": "CosmoSlice_Linux", "size_in_bytes": math.nan, "expires_at": "2026-12-16T10:00:00Z",
             "created_at": "2026-12-09T10:20:00Z", "archive_download_url": "https://api.github.com/a/5/zip"}]}}
        payload, _ = notify.make_payload("build-done", "[]", "", "{}", ENV, FakeApi(answers), NOW)
        try:
            _strict_json(notify.encode_payload(payload))
        except ValueError as error:
            self.fail(f"payload is not valid JSON: {error}")

    def test_many_long_artifacts_stay_under_the_limit(self) -> None:
        artifacts = [{"id": n, "name": f"{n:03d}" + "n" * 600, "size_in_bytes": n,
                      "expires_at": "2026-12-16T10:00:00Z", "created_at": f"2026-12-09T10:{n % 60:02d}:00Z",
                      "archive_download_url": "https://api.github.com/" + "z" * 600} for n in range(99)]
        answers = {RUN_PATH: {}, ARTIFACTS_PATH: {"artifacts": artifacts}}
        release = json.dumps({"url": "https://github.com/r/1",
                              "assets": [{"name": "a" * 600, "url": "https://github.com/" + "u" * 600}] * 20})
        payload, _ = notify.make_payload("build-done", "[]", "", "{}", ENV, FakeApi(answers), NOW,
                                         release_json=release)
        self.assertLessEqual(len(notify.encode_payload(payload)), notify.MAX_PAYLOAD_BYTES)
        self.assertTrue(payload["truncated"])

    def test_lone_surrogate_never_crashes_the_cli(self) -> None:
        # JSON accepts "\ud800"; UTF-8 cannot encode it. The CLI exits 0 or 2
        # (contract of notify.py), never with a traceback.
        env = {k: v for k, v in os.environ.items() if k not in common.SECRET_ENV_NAMES}
        env.update(ENV)
        with tempfile.TemporaryDirectory() as tmp:
            env["GITHUB_STEP_SUMMARY"] = str(Path(tmp) / "summary.md")
            result = subprocess.run(
                [sys.executable, str(CI_DIR / "notify.py"), "send", "--problem", "build-failed",
                 "--items-json", '[{"kind": "commit", "id": "\\ud800"}]', "--no-lookup", "--dry-run"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=60)
        self.assertIn(result.returncode, (0, 2), result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_log_larger_than_the_read_cap_still_shows_its_last_error(self) -> None:
        # A C++ build log easily passes MAX_RESPONSE_BYTES. Reading only its
        # first bytes yields lines from the middle of the job as if they were
        # the failure: the tail must show the real end, or be null with a note.
        head = b"2026-12-09T10:00:00.0000000Z compiling unit\n" * (
            notify_github.MAX_RESPONSE_BYTES // 40 + 10)
        body = head + b"2026-12-09T10:59:00.0000000Z ##[error]the real failure\n"
        response = _Response(200, body)
        with mock.patch.object(notify_github.urllib.request, "build_opener", return_value=_Opener(response)):
            client = notify_github.GitHubApi({"GH_TOKEN": "x" * 20, "GITHUB_REPOSITORY": REPO})
            try:
                tail = notify_github.log_tail(client.get_log(11))
            except notify_github.LookupFailed:
                return
        self.assertIsNotNone(tail)
        self.assertIn("the real failure", tail)


class SecretsNeverInPayloadTest(unittest.TestCase):
    """Contract: no credential reaches the payload, not even a fragment cut by a length bound."""

    def test_secret_cut_by_the_log_line_bound_is_still_masked(self) -> None:
        secret = "Kq7" + "Zx9Wv" * 8
        env = dict(ENV, COSMYX_WEB_CREDENTIALS=secret)
        prefix = "p" * (notify_github.LOG_LINE_CHARS - 12)
        log = f"2026-12-09T10:00:00.0000000Z {prefix}{secret}\n2026-12-09T10:00:01.0000000Z ##[error]boom\n"
        answers = {RUN_PATH: {}, JOBS_PATH: {"jobs": [
            {"id": 11, "name": "Tests (ubuntu-latest)", "conclusion": "failure", "steps": []}]}}
        payload, _ = notify.make_payload("build-failed", '[{"kind": "job", "id": "tests: failure"}]', "", "{}",
                                         env, FakeApi(answers, logs={11: log}), NOW)
        text = notify.encode_payload(payload).decode("utf-8")
        self.assertNotIn(secret[:12], text)


def _job_names(workflow: Path) -> dict[str, str]:
    """{job id: name} of the top-level jobs whose name holds no expression."""
    names: dict[str, str] = {}
    current = None
    for line in workflow.read_text(encoding="utf-8").splitlines():
        line = line.split(" # Cosmyx")[0].rstrip()
        job = re.match(r"^  ([a-z][a-z0-9-]*):$", line)
        if job:
            current = job.group(1)
            continue
        name = re.match(r"^    name: (.+)$", line)
        if current and name and current not in names:
            names[current] = name.group(1).strip().strip("'\"")
    return names


class EveryJobIsMatchedTest(unittest.TestCase):
    """Contract: a failed job item gets its details (job_name, failed_step, log_tail)."""

    def test_every_sync_job_key_matches_its_github_job_name(self) -> None:
        names = _job_names(ROOT / ".github" / "workflows" / "upstream-sync.yml")
        self.assertEqual(names["sync"], "Sync ${{ matrix.target }}")
        targets = ("Upstream", "DEV")
        jobs = [{"id": n, "name": f"Sync {t}", "conclusion": "failure"} for n, t in enumerate(targets)]
        for number, target in enumerate(targets):
            with self.subTest(target):
                decided = sync_outcome.decide({"detect": {"outcome": "failure"}}, False, "", target, "main")
                key = decided["items"][0]["id"].rsplit(":", 1)[0]
                self.assertEqual(notify_github.match_jobs([key], jobs)[key], [jobs[number]],
                                 f"the item of {target} must carry the details of its own job only")


if __name__ == "__main__":
    unittest.main()
