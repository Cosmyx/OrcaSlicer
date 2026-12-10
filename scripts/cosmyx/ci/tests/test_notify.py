"""Tests for scripts/cosmyx/ci/notify.py and the notify composite action."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import common  # noqa: E402
import notify  # noqa: E402
import notify_github  # noqa: E402

ROOT = common.repo_root()
NOTIFY = CI_DIR / "notify.py"
ACTION = ROOT / ".github" / "actions" / "notify" / "action.yml"

GITHUB_ENV = {
    "GITHUB_REPOSITORY": "Cosmyx/OrcaSlicer",
    "GITHUB_WORKFLOW": "Cosmyx upstream sync",
    "GITHUB_SERVER_URL": "https://github.com",
    "GITHUB_RUN_ID": "123",
    "GITHUB_REF_NAME": "DEV",
    "GITHUB_SHA": "a" * 40,
}


class Recorder:
    def __init__(self) -> None:
        self.requests: list[dict] = []


def make_server(status: int = 200, delay: float = 0.0, location: str | None = None):
    recorder = Recorder()

    class Handler(BaseHTTPRequestHandler):
        def _handle(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            recorder.requests.append({"method": self.command, "path": self.path,
                                      "headers": self.headers, "body": body})
            if delay:
                time.sleep(delay)
            self.send_response(status)
            if location:
                self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_POST = _handle
        do_GET = _handle

        def log_message(self, *args) -> None:  # keep the test output quiet
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/webhook/cosmyx"
    return server, url, recorder


class NotifyTestCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.summary = Path(tmp.name) / "summary.md"
        self.env = dict(GITHUB_ENV, GITHUB_STEP_SUMMARY=str(self.summary))
        patcher = mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(self.summary)})
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in common.SECRET_ENV_NAMES + ("GITHUB_OUTPUT",):
            os.environ.pop(name, None)

    def serve(self, **kwargs):
        server, url, recorder = make_server(**kwargs)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return url, recorder

    def send(self, env: dict, problem: str = "build-failed", items: str = "[]",
             summary: str = "Build failed", dry_run: bool = False) -> tuple[int, str]:
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = notify.send(problem, items, summary, dry_run, environ=env)
        return code, buffer.getvalue()

    def summary_text(self) -> str:
        return self.summary.read_text(encoding="utf-8") if self.summary.exists() else ""


class PayloadTest(NotifyTestCase):
    def test_payload_for_each_problem(self) -> None:
        items = [{"kind": "pr", "id": "126", "url": "https://github.com/Cosmyx/OrcaSlicer/pull/126"}]
        for problem in notify.PROBLEMS:
            payload = notify.build_payload(problem, items, "Replay of ci/cosmyx failed", GITHUB_ENV)
            context = dict.fromkeys(notify.CONTEXT_KEYS)
            context.update(workflow="Cosmyx upstream sync", branch="DEV")
            self.assertEqual(payload, {
                "schema": "cosmyx-ci-notify/2",
                "repository": "Cosmyx/OrcaSlicer",
                "workflow": "Cosmyx upstream sync",
                "problem": problem,
                "outcome": "success" if problem in ("sync-done", "build-done", "release-done",
                                                   "upstream-release-available", "twin-behind",
                                                   "integration-report")
                else "failure",
                "summary": "Replay of ci/cosmyx failed",
                "run_url": "https://github.com/Cosmyx/OrcaSlicer/actions/runs/123",
                "branch": "DEV",
                "sha": "a" * 40,
                "context": context,
                "items": [dict(items[0], details={"title": None, "head": None, "author": None,
                                                  "parent_pr": None, "conflict_files": None,
                                                  "rebase_command": None, "mergeable": None,
                                                  "conflicts_with": None, "attribution": None,
                                                  "reason": None})],
                "artifacts": None,
                "release": None,
                "truncated": False,
            })

    def test_every_v1_field_keeps_its_meaning(self) -> None:
        payload = notify.build_payload("build-failed", [], "s", GITHUB_ENV)
        for key in ("schema", "repository", "workflow", "problem", "summary", "run_url", "branch", "sha", "items"):
            self.assertIn(key, payload)
        self.assertEqual(list(payload)[:5], ["schema", "repository", "workflow", "problem", "outcome"])

    def test_problem_list_is_the_contract(self) -> None:
        self.assertEqual(set(notify.PROBLEMS), {
            "sync-replay-failed", "sync-safety-refused", "guard-upstream-changed",
            "prs-in-conflict", "build-failed", "release-failed", "sync-done", "build-done", "release-done",
            "upstream-release-available", "twin-behind", "twin-conflict",
            "integration-report"})
        self.assertEqual(set(notify.OUTCOMES), {"success", "failure", "cancelled"})
        self.assertEqual(set(notify.ITEM_KINDS), {"pr", "file", "job", "commit", "release"})

    def test_unknown_problem_is_a_usage_error(self) -> None:
        with self.assertRaises(notify.UsageError):
            notify.build_payload("nope", [], "", GITHUB_ENV)

    def test_missing_github_env_gives_empty_fields(self) -> None:
        payload = notify.build_payload("build-failed", [], "x", {})
        for key in ("repository", "workflow", "run_url", "branch", "sha"):
            self.assertEqual(payload[key], "", key)

    def test_pull_request_run_reports_head_branch(self) -> None:
        env = dict(GITHUB_ENV, GITHUB_HEAD_REF="feat/x", GITHUB_REF_NAME="140/merge")
        self.assertEqual(notify.build_payload("build-failed", [], "", env)["branch"], "feat/x")

    def test_summary_is_one_bounded_line_and_keeps_unicode(self) -> None:
        payload = notify.build_payload("build-failed", [], "caf\u00e9\nsecond\tline \U0001f600", GITHUB_ENV)
        self.assertEqual(payload["summary"], "caf\u00e9 second line \U0001f600")
        long = notify.build_payload("build-failed", [], "x" * 5000, GITHUB_ENV)["summary"]
        self.assertLessEqual(len(long), notify.MAX_SUMMARY)

    def test_encoded_payload_is_utf8_json(self) -> None:
        payload = notify.build_payload("build-failed", [], "\u4e2d\u6587", GITHUB_ENV)
        self.assertEqual(json.loads(notify.encode_payload(payload).decode("utf-8")), payload)

    def test_items_validation(self) -> None:
        good, dropped = notify.parse_items('[{"kind": "file", "id": ".github/x.yml"}, {"kind": "commit", "id": 7}]')
        self.assertEqual(good, [{"kind": "file", "id": ".github/x.yml"}, {"kind": "commit", "id": "7"}])
        self.assertEqual(dropped, 0)
        for bad in ("{", "{}", "[1]", '[{"kind": "x", "id": "1"}]', '[{"kind": "pr"}]',
                    '[{"kind": "pr", "id": "1", "body": "file contents"}]', '[{"kind": "pr", "id": true}]',
                    '[{"kind": "pr", "id": "1", "url": 3}]'):
            with self.assertRaises(notify.UsageError, msg=bad):
                notify.parse_items(bad)

    def test_huge_item_list_is_capped(self) -> None:
        many = json.dumps([{"kind": "pr", "id": str(n), "url": "u" * 10000} for n in range(5000)])
        items, dropped = notify.parse_items(many)
        self.assertEqual(len(items), notify.MAX_ITEMS)
        self.assertEqual(dropped, 5000 - notify.MAX_ITEMS)
        self.assertLessEqual(max(len(item["url"]) for item in items), notify.MAX_FIELD)

    def test_item_values_with_newlines_become_one_line(self) -> None:
        items, _ = notify.parse_items(json.dumps([{"kind": "job", "id": "a\nb\r\nc"}]))
        self.assertEqual(items[0]["id"], "a b c")


class SendTest(NotifyTestCase):
    def test_dry_run_prints_payload_and_sends_nothing(self) -> None:
        url, recorder = self.serve()
        env = dict(self.env, COSMYX_WEBHOOK_URL=url, COSMYX_WEB_CREDENTIALS="cred-value")
        code, out = self.send(env, dry_run=True)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["problem"], "build-failed")
        self.assertEqual(recorder.requests, [])
        self.assertIn("Dry run: notification not sent.", self.summary_text())

    def test_no_secret_skips_with_summary_line(self) -> None:
        code, _ = self.send(dict(self.env))
        self.assertEqual(code, 0)
        self.assertIn("Notification skipped: COSMYX_WEBHOOK_URL is not set", self.summary_text())

    def test_blank_secret_counts_as_unset(self) -> None:
        code, _ = self.send(dict(self.env, COSMYX_WEBHOOK_URL="  \n"))
        self.assertEqual(code, 0)
        self.assertIn("Notification skipped: COSMYX_WEBHOOK_URL is not set", self.summary_text())

    def test_missing_credentials_skip(self) -> None:
        url, recorder = self.serve()
        code, _ = self.send(dict(self.env, COSMYX_WEBHOOK_URL=url))
        self.assertEqual(code, 0)
        self.assertEqual(recorder.requests, [])
        self.assertIn("Notification skipped: COSMYX_WEB_CREDENTIALS is not set", self.summary_text())

    def test_success_posts_json_with_token_header(self) -> None:
        url, recorder = self.serve()
        env = dict(self.env, COSMYX_WEBHOOK_URL=url, COSMYX_WEB_CREDENTIALS="abc:def==\n")
        items = json.dumps([{"kind": "pr", "id": "126", "url": "https://github.com/Cosmyx/OrcaSlicer/pull/126"}])
        code, _ = self.send(env, problem="prs-in-conflict", items=items, summary="2 PRs in conflict")
        self.assertEqual(code, 0)
        self.assertEqual(len(recorder.requests), 1)
        request = recorder.requests[0]
        self.assertEqual(request["method"], "POST")
        self.assertEqual(request["path"], "/webhook/cosmyx")
        self.assertEqual(request["headers"].get("token"), "abc:def==")
        self.assertEqual(request["headers"].get("Content-Type"), "application/json")
        body = json.loads(request["body"].decode("utf-8"))
        self.assertEqual(body["problem"], "prs-in-conflict")
        self.assertEqual(body["items"][0]["id"], "126")
        self.assertIn("Notification sent (HTTP 200).", self.summary_text())

    def test_credentials_with_inner_line_break_are_refused_without_sending(self) -> None:
        url, recorder = self.serve()
        env = dict(self.env, COSMYX_WEBHOOK_URL=url, COSMYX_WEB_CREDENTIALS="abc\ndef")
        code, out = self.send(env)
        self.assertEqual(code, 0)
        self.assertEqual(recorder.requests, [])
        self.assertIn("contains a line break", self.summary_text())
        self.assertNotIn("abc", out + self.summary_text())

    def assert_failure_is_reported(self, env: dict, expected: str) -> str:
        code, out = self.send(env)
        self.assertEqual(code, 0)
        text = self.summary_text()
        self.assertIn("Notification failed:", text)
        self.assertIn(expected, text)
        self.assertIn("The job result is unchanged.", text)
        for secret in (env.get("COSMYX_WEBHOOK_URL", ""), env.get("COSMYX_WEB_CREDENTIALS", "")):
            if secret:
                self.assertNotIn(secret, out + text)
        return text

    def test_server_errors_are_reported_and_exit_0(self) -> None:
        for status in (400, 401, 404, 500, 503):
            with self.subTest(status=status):
                self.summary.unlink(missing_ok=True)
                url, _ = self.serve(status=status)
                env = dict(self.env, COSMYX_WEBHOOK_URL=url, COSMYX_WEB_CREDENTIALS="cred-value")
                self.assert_failure_is_reported(env, f"HTTP {status}")

    def test_redirect_is_not_followed(self) -> None:
        target, target_recorder = self.serve()
        for status in (301, 302, 307, 308):
            with self.subTest(status=status):
                self.summary.unlink(missing_ok=True)
                url, _ = self.serve(status=status, location=target)
                env = dict(self.env, COSMYX_WEBHOOK_URL=url, COSMYX_WEB_CREDENTIALS="cred-value")
                self.assert_failure_is_reported(env, f"HTTP {status}")
        self.assertEqual(target_recorder.requests, [])

    def test_timeout_is_reported(self) -> None:
        url, _ = self.serve(delay=1.0)
        env = dict(self.env, COSMYX_WEBHOOK_URL=url, COSMYX_WEB_CREDENTIALS="cred-value")
        with mock.patch.object(notify, "TIMEOUT_SECONDS", 0.2):
            self.assert_failure_is_reported(env, "timed out")

    def test_connection_refused_is_reported(self) -> None:
        server, url, _ = make_server()
        # Stop the serving thread before closing its socket: closing it under a
        # running select() fails on Windows (WinError 10038).
        server.shutdown()
        server.server_close()
        env = dict(self.env, COSMYX_WEBHOOK_URL=url, COSMYX_WEB_CREDENTIALS="cred-value")
        self.assert_failure_is_reported(env, "Error")

    def test_tls_error_is_reported(self) -> None:
        # An https URL pointed at a plain-HTTP server fails the TLS handshake.
        url, _ = self.serve()
        env = dict(self.env, COSMYX_WEBHOOK_URL=url.replace("http://", "https://"), COSMYX_WEB_CREDENTIALS="cred-value")
        self.assert_failure_is_reported(env, "Error")

    def test_bad_scheme_and_malformed_url_are_reported(self) -> None:
        for url in ("file:///etc/passwd", "not a url", "https://"):
            with self.subTest(url=url):
                self.summary.unlink(missing_ok=True)
                env = dict(self.env, COSMYX_WEBHOOK_URL=url, COSMYX_WEB_CREDENTIALS="cred-value")
                code, _ = self.send(env)
                self.assertEqual(code, 0)
                self.assertIn("Notification failed:", self.summary_text())

    def test_url_secret_is_redacted_from_failure(self) -> None:
        url, _ = self.serve(status=500)
        secret_url = url.replace("127.0.0.1", "user:pass@127.0.0.1")
        env = dict(self.env, COSMYX_WEBHOOK_URL=secret_url, COSMYX_WEB_CREDENTIALS="cred-value")
        code, out = self.send(env)
        self.assertEqual(code, 0)
        self.assertNotIn("pass", out + self.summary_text())


class CommandLineTest(NotifyTestCase):
    def run_cli(self, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
        full_env = {k: v for k, v in os.environ.items() if k not in common.SECRET_ENV_NAMES}
        full_env.update(env or {})
        return subprocess.run([sys.executable, str(NOTIFY), *args], capture_output=True, text=True,
                              encoding="utf-8", env=full_env, check=False)

    def test_no_secret_exits_0(self) -> None:
        result = self.run_cli("send", "--problem", "release-failed", "--summary", "x")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Notification skipped: COSMYX_WEBHOOK_URL is not set", self.summary_text())

    def test_usage_errors_exit_2_without_traceback(self) -> None:
        for args in (["send"], ["send", "--problem", "nope"], ["send", "--problem", "build-failed", "--items-json", "{"]):
            with self.subTest(args=args):
                result = self.run_cli(*args)
                self.assertEqual(result.returncode, 2)
                self.assertNotIn("Traceback", result.stdout + result.stderr)

    def test_webhook_failure_exits_0_through_the_cli(self) -> None:
        url, _ = self.serve(status=500)
        result = self.run_cli("send", "--problem", "build-failed",
                              env={"COSMYX_WEBHOOK_URL": url, "COSMYX_WEB_CREDENTIALS": "cred-value"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("cred-value", result.stdout + result.stderr + self.summary_text())


class SecretsStayOffTheCommandLineTest(unittest.TestCase):
    def test_script_has_no_secret_option_and_spawns_nothing(self) -> None:
        source = NOTIFY.read_text(encoding="utf-8")
        self.assertNotIn("import subprocess", source)
        options = {a.dest for a in notify.build_parser()._subparsers._group_actions[0].choices["send"]._actions}
        self.assertEqual(options, {"help", "problem", "items_json", "items_file", "summary", "summary_file",
                                   "dry_run", "outcome", "context_json", "release_json", "no_lookup"})

    def test_action_passes_secrets_and_inputs_through_env_only(self) -> None:
        text = ACTION.read_text(encoding="utf-8")
        self.assertNotIn("\r", text)
        self.assertNotIn("secrets.", text)
        run_block = text.split("run: |", 1)[1]
        self.assertNotIn("${{", run_block)
        self.assertNotIn("COSMYX_WEB", run_block)
        self.assertIn("just -f scripts/cosmyx/ci/justfile notify", run_block)
        for name in ("problem", "outcome", "items", "summary", "context", "release"):
            self.assertIn(f"${{{{ inputs.{name} }}}}", text)
        # The job token reads the run for the lookups; never a secret.
        self.assertIn("GH_TOKEN: ${{ github.token }}", text)
        self.assertIn("continue-on-error: true", text)
        self.assertIn("|| echo", run_block)


# ---------------------------------------------------------------------------
# Schema 2: context, details, artifacts, release, bounds
# ---------------------------------------------------------------------------

NOW = datetime(2026, 12, 9, 10, 30, 0, tzinfo=timezone.utc)
RUN_ENV = dict(GITHUB_ENV, GITHUB_EVENT_NAME="schedule", GITHUB_ACTOR="alice", GITHUB_TRIGGERING_ACTOR="bob",
               GITHUB_RUN_NUMBER="41", GITHUB_RUN_ATTEMPT="2", GH_TOKEN="ghs_" + "k" * 36)
REPO = "Cosmyx/OrcaSlicer"


class FakeApi:
    """Stands for notify_github.GitHubApi: answers by path, raises LookupFailed when told to."""

    def __init__(self, answers: dict | None = None, logs: dict | None = None, usable: bool = True) -> None:
        self.answers = answers or {}
        self.logs = logs or {}
        self.usable = usable
        self.repository = REPO
        self.paths: list[str] = []

    def get_json(self, path: str):
        self.paths.append(path)
        answer = self.answers.get(path)
        if answer is None or isinstance(answer, Exception):
            raise notify_github.LookupFailed("HTTP 404" if answer is None else str(answer))
        return answer

    def get_log(self, job_id: int) -> str:
        self.paths.append(f"log/{job_id}")
        answer = self.logs.get(job_id)
        if answer is None:
            raise notify_github.LookupFailed("HTTP 410")
        return answer


def run_answer(**extra) -> dict:
    answer = {"run_started_at": "2026-12-09T10:00:00Z", "event": "schedule", "run_number": 41, "run_attempt": 2,
              "actor": {"login": "alice"}, "triggering_actor": {"login": "bob"}}
    answer.update(extra)
    return {f"repos/{REPO}/actions/runs/123": answer}


JOBS_PATH = f"repos/{REPO}/actions/runs/123/attempts/2/jobs?per_page=100&page=1"
ARTIFACTS_PATH = f"repos/{REPO}/actions/runs/123/artifacts?per_page=100&page=1"
BASE_PATH = f"repos/{REPO}/pulls?state=open&head=Cosmyx%3ADEV&per_page=1"


class ContextTest(unittest.TestCase):
    def test_context_from_env_and_run_lookup(self) -> None:
        api = FakeApi(dict(run_answer(), **{BASE_PATH: []}))
        payload, notes = notify.make_payload("sync-done", "[]", "ok", "{}", RUN_ENV, api, NOW)
        context = payload["context"]
        self.assertEqual(list(context), list(notify.CONTEXT_KEYS))
        self.assertEqual(context["workflow"], "Cosmyx upstream sync")
        self.assertEqual(context["event"], "schedule")
        self.assertIs(context["rerun"], True)
        self.assertEqual((context["actor"], context["triggering_actor"]), ("alice", "bob"))
        self.assertEqual((context["run_number"], context["run_attempt"]), (41, 2))
        self.assertEqual(context["started_at"], "2026-12-09T10:00:00Z")
        self.assertEqual(context["duration_seconds"], 1800)
        self.assertEqual(context["branch"], "DEV")
        self.assertIsNone(context["parent_branch"])
        self.assertEqual(payload["outcome"], "success")
        self.assertIsNone(payload["artifacts"])
        self.assertEqual(notes, [])

    def test_first_attempt_is_not_a_rerun_and_unknown_is_null(self) -> None:
        context = notify.base_context({"GITHUB_RUN_ATTEMPT": "1"})
        self.assertIs(context["rerun"], False)
        self.assertIsNone(notify.base_context({})["rerun"])
        self.assertTrue(all(value is None for key, value in notify.base_context({}).items()))

    def test_started_at_is_normalised_and_bad_dates_are_null(self) -> None:
        run = {"started_at": "2026-12-09T11:00:00+01:00"}
        self.assertEqual(notify.base_context({}, None, run, NOW)["started_at"], "2026-12-09T10:00:00Z")
        for bad in ("yesterday", "2026-12-09T10:00:00", 12, None):
            self.assertIsNone(notify.base_context({}, None, {"started_at": bad}, NOW)["started_at"])
        future = {"started_at": "2026-12-09T11:00:00Z"}
        self.assertIsNone(notify.base_context({}, None, future, NOW)["duration_seconds"])

    def test_pull_request_run_takes_its_base_and_others_look_it_up(self) -> None:
        env = dict(RUN_ENV, GITHUB_HEAD_REF="feat/x", GITHUB_BASE_REF="DEV")
        api = FakeApi(run_answer())
        payload, _ = notify.make_payload("build-failed", "[]", "", "{}", env, api, NOW)
        self.assertEqual(payload["context"]["parent_branch"], "DEV")
        self.assertFalse(any("pulls?" in path for path in api.paths))
        env = dict(RUN_ENV, GITHUB_REF_NAME="feat/y")
        api = FakeApi(dict(run_answer(), **{f"repos/{REPO}/pulls?state=open&head=Cosmyx%3Afeat%2Fy&per_page=1":
                                            [{"base": {"ref": "feat/x"}}]}))
        payload, _ = notify.make_payload("build-failed", "[]", "", "{}", env, api, NOW)
        self.assertEqual(payload["context"]["parent_branch"], "feat/x")

    def test_workflow_context_wins_and_is_validated(self) -> None:
        given = {"mode": "release", "os": "all", "dry_run": "true", "version": "2.5.2-9", "profile_version": "",
                 "parent_branch": "main", "upstream_sha": "b" * 40, "dev_sha": None, "previous_dev_sha": "c" * 40,
                 "dev_changed": False, "rebased_prs": [140, 141], "guard_other_changed": [".github/x.yml"]}
        payload, _ = notify.make_payload("build-done", "[]", "", json.dumps(given), GITHUB_ENV, None, NOW)
        context = payload["context"]
        self.assertEqual((context["mode"], context["os"], context["dry_run"]), ("release", "all", True))
        self.assertIsNone(context["profile_version"])
        self.assertEqual(context["parent_branch"], "main")
        self.assertEqual(context["rebased_prs"], [140, 141])
        self.assertIs(context["dev_changed"], False)
        for bad in ("[]", "{", '{"secret": "x"}', '{"dry_run": "maybe"}', '{"mode": {"a": 1}}',
                    '{"rebased_prs": ["1"]}', '{"guard_other_changed": [1]}', '{"rebased_prs": [true]}'):
            with self.subTest(bad), self.assertRaises(notify.UsageError):
                notify.parse_context(bad)

    def test_context_lists_are_capped_and_marked(self) -> None:
        context, capped = notify.parse_context(json.dumps({"rebased_prs": list(range(50))}))
        self.assertTrue(capped)
        self.assertEqual(len(context["rebased_prs"]), notify.MAX_LIST)
        payload, _ = notify.make_payload("sync-done", "[]", "", json.dumps({"rebased_prs": list(range(50))}),
                                         GITHUB_ENV, None, NOW)
        self.assertTrue(payload["truncated"])


class OutcomeTest(unittest.TestCase):
    def test_default_and_explicit_outcome(self) -> None:
        for problem in notify.PROBLEMS:
            payload, _ = notify.make_payload(problem, "[]", "", "{}", GITHUB_ENV, None, NOW)
            self.assertEqual(payload["outcome"], "success" if problem in notify.DONE_PROBLEMS else "failure")
        payload, _ = notify.make_payload("build-failed", "[]", "", "{}", GITHUB_ENV, None, NOW, "cancelled")
        self.assertEqual(payload["outcome"], "cancelled")
        with self.assertRaises(notify.UsageError):
            notify.make_payload("build-failed", "[]", "", "{}", GITHUB_ENV, None, NOW, "maybe")


class DetailsTest(unittest.TestCase):
    def test_producer_details_are_validated(self) -> None:
        items, cut = notify.parse_items(json.dumps([
            {"kind": "pr", "id": "7", "details": {"head": "feat/a", "parent_pr": 6, "conflict_files": ["a", "b"]}},
            {"kind": "file", "id": ".github/x.yml", "details": {"lines_changed": 4, "upstream_commits": [
                {"sha": "d" * 40, "title": "ci: x", "author": "Upstream Dev", "url": "https://github.com/u/c"}]}},
        ]))
        self.assertEqual(cut, 0)
        self.assertEqual(items[0]["details"], {"head": "feat/a", "parent_pr": 6, "conflict_files": ["a", "b"]})
        self.assertEqual(items[1]["details"]["upstream_commits"][0]["author"], "Upstream Dev")
        for bad in ('[{"kind": "pr", "id": "1", "details": []}]',
                    '[{"kind": "pr", "id": "1", "details": {"title": "set by lookup"}}]',
                    '[{"kind": "pr", "id": "1", "details": {"parent_pr": "6"}}]',
                    '[{"kind": "pr", "id": "1", "details": {"conflict_files": "a"}}]',
                    '[{"kind": "file", "id": "1", "details": {"upstream_commits": [{"diff": "x"}]}}]',
                    '[{"kind": "file", "id": "1", "details": {"contents": "x"}}]',
                    '[{"kind": "job", "id": "1", "details": {"log_tail": "x"}}]',
                    '[{"kind": "commit", "id": "1", "details": {}}]'):
            with self.subTest(bad), self.assertRaises(notify.UsageError):
                notify.parse_items(bad)

    def test_detail_lists_are_capped_and_marked(self) -> None:
        many = [{"kind": "pr", "id": "1", "details": {"conflict_files": [f"f{n}" for n in range(60)]}}]
        payload, notes = notify.make_payload("prs-in-conflict", json.dumps(many), "", "{}", GITHUB_ENV, None, NOW)
        self.assertEqual(len(payload["items"][0]["details"]["conflict_files"]), notify.MAX_LIST)
        self.assertTrue(payload["truncated"])
        self.assertTrue(any("cut" in note for note in notes))

    def test_every_pr_file_and_job_item_has_all_its_detail_keys(self) -> None:
        items = [{"kind": kind, "id": "1"} for kind in notify.ITEM_KINDS]
        payload = notify.build_payload("build-failed", items, "", GITHUB_ENV)
        for item in payload["items"]:
            if item["kind"] == "commit":
                self.assertNotIn("details", item)
            else:
                self.assertEqual(list(item["details"]), list(notify.DETAIL_KEYS[item["kind"]]))


class EnrichTest(NotifyTestCase):
    LOG = "\n".join([f"2026-12-09T10:0{n % 10}:00.0000000Z step line {n}" for n in range(50)]
                    + ["2026-12-09T10:10:00.0000000Z ##[error]Process completed with exit code 1.",
                       "2026-12-09T10:10:01.0000000Z Post job cleanup."])

    def build_api(self, **overrides) -> FakeApi:
        answers = dict(run_answer(), **{
            BASE_PATH: [],
            JOBS_PATH: {"jobs": [
                {"id": 11, "name": "Tests (windows-latest)", "conclusion": "failure",
                 "html_url": "https://github.com/x/job/11",
                 "steps": [{"name": "Set up job", "conclusion": "success"},
                           {"name": "Run the Cosmyx CI script tests", "conclusion": "failure"}]},
                {"id": 12, "name": "Plan", "conclusion": "success"},
            ]},
            ARTIFACTS_PATH: {"artifacts": [
                {"id": 5, "name": "CosmoSlice_Linux_ubuntu_2404_V2.5.2-9", "size_in_bytes": 123,
                 "expires_at": "2026-12-16T10:00:00Z", "created_at": "2026-12-09T10:20:00Z",
                 "archive_download_url": f"https://api.github.com/repos/{REPO}/actions/artifacts/5/zip"}]},
            f"repos/{REPO}/pulls/140": {"title": "feat: thing", "user": {"login": "zoe"}, "head": {"ref": "feat/t"}},
        })
        answers.update(overrides)
        return FakeApi(answers, logs={11: self.LOG})

    def test_job_details_from_the_run(self) -> None:
        items = json.dumps([{"kind": "job", "id": "tests: failure", "url": "u"}])
        payload, notes = notify.make_payload("build-failed", items, "", "{}", RUN_ENV, self.build_api(), NOW)
        details = payload["items"][0]["details"]
        self.assertEqual(details["job_name"], "Tests (windows-latest)")
        self.assertEqual(details["job_url"], "https://github.com/x/job/11")
        self.assertEqual(details["failed_step"], "Run the Cosmyx CI script tests")
        lines = details["log_tail"].split("\n")
        self.assertEqual(len(lines), notify_github.LOG_TAIL_LINES)
        self.assertEqual(lines[-1], "##[error]Process completed with exit code 1.")
        self.assertEqual(payload["artifacts"][0]["url"],
                         f"https://github.com/{REPO}/actions/runs/123/artifacts/5")
        self.assertEqual(payload["artifacts"][0]["size_bytes"], 123)
        self.assertEqual(notes, [])

    def test_artifacts_only_for_build_problems(self) -> None:
        for problem in notify.PROBLEMS:
            api = self.build_api()
            payload, _ = notify.make_payload(problem, "[]", "", "{}", RUN_ENV, api, NOW)
            with self.subTest(problem):
                self.assertEqual(payload["artifacts"] is not None, problem in notify.BUILD_PROBLEMS)
                self.assertEqual(ARTIFACTS_PATH in api.paths, problem in notify.BUILD_PROBLEMS)

    def test_pr_details_merge_producer_and_lookup(self) -> None:
        items = json.dumps([{"kind": "pr", "id": "140", "url": "u",
                             "details": {"head": "feat/t", "parent_pr": None, "conflict_files": ["src/a.cpp"]}}])
        payload, _ = notify.make_payload("prs-in-conflict", items, "", "{}", RUN_ENV, self.build_api(), NOW)
        self.assertEqual(payload["items"][0]["details"], {
            "title": "feat: thing", "head": "feat/t", "author": "zoe", "parent_pr": None,
            "conflict_files": ["src/a.cpp"], "rebase_command": None, "mergeable": None, "conflicts_with": None,
            "attribution": None, "reason": None})

    def test_every_lookup_failure_degrades_to_null_with_a_note(self) -> None:
        api = FakeApi({})
        items = json.dumps([{"kind": "job", "id": "app-linux: failure"}, {"kind": "pr", "id": "9"}])
        payload, notes = notify.make_payload("build-failed", items, "", "{}", RUN_ENV, api, NOW)
        self.assertIsNone(payload["context"]["started_at"])
        self.assertEqual(payload["context"]["actor"], "alice")
        self.assertIsNone(payload["items"][0]["details"]["failed_step"])
        self.assertIsNone(payload["items"][1]["details"]["title"])
        self.assertIsNone(payload["artifacts"])
        text = "\n".join(notes)
        for what in ("run", "failed jobs", "pull request 9", "artifacts", "Artifacts unknown"):
            self.assertIn(what, text)

    def test_missing_log_keeps_the_step(self) -> None:
        api = self.build_api()
        api.logs = {}
        payload, notes = notify.make_payload("build-failed", '[{"kind": "job", "id": "tests: failure"}]', "", "{}",
                                             RUN_ENV, api, NOW)
        details = payload["items"][0]["details"]
        self.assertEqual(details["failed_step"], "Run the Cosmyx CI script tests")
        self.assertIsNone(details["log_tail"])
        self.assertTrue(any("log of Tests" in note for note in notes))

    def test_no_token_skips_every_lookup(self) -> None:
        api = notify_github.GitHubApi({"GITHUB_REPOSITORY": REPO})
        payload, notes = notify.make_payload("build-done", "[]", "", "{}", GITHUB_ENV, api, NOW)
        self.assertIsNone(payload["context"]["started_at"])
        self.assertTrue(any("Lookups skipped" in note for note in notes))

    def test_secrets_in_a_log_tail_are_masked(self) -> None:
        token = "ghp_" + "s" * 36
        api = self.build_api()
        api.logs = {11: f"export X={token}\nAuthorization: Bearer abc\n##[error]boom"}
        env = dict(RUN_ENV, COSMYX_WEB_CREDENTIALS="very-secret-cred")
        api.logs[11] += "\nvery-secret-cred"
        payload, _ = notify.make_payload("build-failed", '[{"kind": "job", "id": "tests: failure"}]', "", "{}",
                                         env, api, NOW)
        text = notify.encode_payload(payload).decode("utf-8")
        self.assertNotIn(token, text)
        self.assertNotIn("very-secret-cred", text)
        self.assertNotIn("Bearer abc", text)

    def test_send_never_fails_when_lookups_raise(self) -> None:
        class Broken(FakeApi):
            def get_json(self, path):
                raise notify_github.LookupFailed("boom")
        code, out = self.send_with(Broken(), dict(self.env, GH_TOKEN="x" * 20), dry_run=True)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["schema"], "cosmyx-ci-notify/2")
        self.assertIn("Lookup failed", self.summary_text())

    def test_a_log_read_from_its_end_is_noted(self) -> None:
        api = self.build_api()
        log = notify_github.LogText(self.LOG)
        log.cut = True
        api.logs = {11: log}
        payload, notes = notify.make_payload("build-failed", '[{"kind": "job", "id": "tests: failure"}]', "", "{}",
                                             RUN_ENV, api, NOW)
        self.assertIsNotNone(payload["items"][0]["details"]["log_tail"])
        self.assertTrue(any("only its last" in note for note in notes))

    def test_a_wrong_typed_job_url_is_null(self) -> None:
        for bad in (11, ["https://github.com/x/job/11"], {"href": "u"}, True):
            api = self.build_api()
            api.answers[JOBS_PATH]["jobs"][0]["html_url"] = bad
            payload, _ = notify.make_payload("build-failed", '[{"kind": "job", "id": "tests: failure"}]', "", "{}",
                                             RUN_ENV, api, NOW)
            with self.subTest(bad):
                details = payload["items"][0]["details"]
                self.assertIsNone(details["job_url"])
                self.assertEqual(details["job_name"], "Tests (windows-latest)")

    def test_an_unexpected_lookup_error_is_noted_and_left_null(self) -> None:
        class Broken(FakeApi):
            def get_json(self, path):
                raise RuntimeError("unexpected")
        payload, notes = notify.make_payload("build-failed", '[{"kind": "job", "id": "tests: failure"}]', "", "{}",
                                             RUN_ENV, Broken(), NOW)
        self.assertIsNone(payload["context"]["started_at"])
        self.assertIsNone(payload["artifacts"])
        self.assertIsNone(payload["items"][0]["details"]["job_url"])
        self.assertTrue(any("Lookup error (run): RuntimeError" in note for note in notes))

    def test_an_error_outside_a_lookup_never_loses_the_notification(self) -> None:
        with mock.patch.object(notify_github, "match_jobs", side_effect=KeyError("jobs")):
            payload, notes = notify.make_payload("build-failed", '[{"kind": "job", "id": "tests: failure"}]', "",
                                                 "{}", RUN_ENV, self.build_api(), NOW)
        self.assertEqual(payload["schema"], "cosmyx-ci-notify/2")
        self.assertIsNone(payload["context"]["started_at"])
        self.assertEqual(payload["context"]["workflow"], "Cosmyx upstream sync")
        self.assertTrue(any("Lookups stopped (KeyError" in note for note in notes))

    def send_with(self, api, env, dry_run=False):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = notify.send("build-failed", '[{"kind": "job", "id": "tests: failure"}]', "x", dry_run,
                               environ=env, api=api, now=NOW)
        return code, buffer.getvalue()


class ReleaseTest(unittest.TestCase):
    def test_release_is_validated_and_capped(self) -> None:
        self.assertEqual(notify.parse_release(""), (None, False))
        self.assertEqual(notify.parse_release("null"), (None, False))
        release, cut = notify.parse_release(json.dumps({"url": "https://github.com/r/1", "assets": [
            {"name": f"a{n}", "url": f"https://github.com/r/a{n}"} for n in range(30)]}))
        self.assertTrue(cut)
        self.assertEqual(len(release["assets"]), notify.MAX_RELEASE_ASSETS)
        for bad in ("{", "[]", '{"url": 1}', '{"assets": [{"size": 1}]}', '{"other": 1}'):
            with self.subTest(bad), self.assertRaises(notify.UsageError):
                notify.parse_release(bad)
        payload, _ = notify.make_payload("build-done", "[]", "", "{}", GITHUB_ENV, None, NOW,
                                         release_json='{"url": "https://github.com/r/1", "assets": []}')
        self.assertEqual(payload["release"], {"url": "https://github.com/r/1", "assets": [], "changelog": None})

    def test_the_release_changelog_keeps_its_lines_is_masked_and_bounded(self) -> None:
        env = dict(GITHUB_ENV, COSMYX_WEBHOOK_URL="https://hooks.example.invalid/secret-hook")
        text = "# CosmoSlice 2.5.2-9\r\n\n## Changelog\n\n- see https://hooks.example.invalid/secret-hook\n"
        release, cut = notify.parse_release(json.dumps({"url": None, "assets": [], "changelog": text}), env)
        self.assertFalse(cut)
        self.assertTrue(release["changelog"].startswith("# CosmoSlice 2.5.2-9\n\n## Changelog\n\n- see "))
        self.assertNotIn("secret-hook", release["changelog"])
        release, cut = notify.parse_release(json.dumps({"changelog": "x\n" * notify.MAX_CHANGELOG}))
        self.assertTrue(cut)
        self.assertEqual(len(release["changelog"]), notify.MAX_CHANGELOG)
        with self.assertRaises(notify.UsageError):
            notify.parse_release('{"changelog": 5}')
        payload, notes = notify.make_payload("release-done", "[]", "", "{}", GITHUB_ENV, None, NOW,
                                             release_json=json.dumps({"url": "u", "assets": [], "changelog": "c"}))
        self.assertEqual((payload["problem"], payload["outcome"]), ("release-done", "success"))
        self.assertEqual(payload["release"]["changelog"], "c")

    def test_the_changelog_goes_before_the_items_when_the_payload_is_too_big(self) -> None:
        items = [{"kind": "commit", "id": "c" * 400} for _ in range(100)]
        payload = notify.build_payload("release-done", items, "x", GITHUB_ENV,
                                       release={"url": "u", "assets": [], "changelog": "n" * 6000})
        fitted = notify.fit_payload(payload, limit=len(notify.encode_payload(payload)) - 100)
        self.assertIsNone(fitted["release"]["changelog"])
        self.assertEqual(len(fitted["items"]), 100)
        self.assertTrue(fitted["truncated"])


class BoundsTest(unittest.TestCase):
    def big_payload(self, items: int = 100, log_lines: int = 30) -> dict:
        log = "\n".join("L" * 300 for _ in range(log_lines))
        job_items = [{"kind": "job", "id": f"job{n}", "url": "u" * 400,
                      "details": {"job_name": "n" * 400, "job_url": "j" * 400, "failed_step": "s" * 400,
                                  "log_tail": log}} for n in range(items)]
        return notify.build_payload("build-failed", job_items, "x", GITHUB_ENV)

    def test_small_payload_is_untouched(self) -> None:
        payload = notify.build_payload("build-failed", [], "x", GITHUB_ENV)
        self.assertIs(notify.fit_payload(payload), payload)
        self.assertFalse(payload["truncated"])

    def test_big_payload_is_cut_under_the_limit_and_marked(self) -> None:
        for items in (8, 10, 100):
            with self.subTest(items=items):
                fitted = notify.fit_payload(self.big_payload(items))
                self.assertLessEqual(len(notify.encode_payload(fitted)), notify.MAX_PAYLOAD_BYTES)
                self.assertTrue(fitted["truncated"])

    def test_log_tails_go_first_then_details_then_items(self) -> None:
        fitted = notify.fit_payload(self.big_payload(8))
        self.assertEqual(len(fitted["items"]), 8)
        tails = [item["details"]["log_tail"] for item in fitted["items"]]
        self.assertTrue(all(t is None or len(t.split("\n")) <= notify.SHORT_LOG_LINES for t in tails))
        many = notify.fit_payload(self.big_payload(100, log_lines=0))
        self.assertLessEqual(len(notify.encode_payload(many)), notify.MAX_PAYLOAD_BYTES)
        self.assertTrue(any(item.get("details") is None for item in many["items"]) or len(many["items"]) < 100)

    def test_send_posts_a_bounded_payload(self) -> None:
        items = [{"kind": "pr", "id": str(n), "url": "u" * 500,
                  "details": {"head": "h" * 500, "conflict_files": ["f" * 500] * 20}} for n in range(100)]
        payload, notes = notify.make_payload("prs-in-conflict", json.dumps(items), "", "{}", GITHUB_ENV, None, NOW)
        self.assertLessEqual(len(notify.encode_payload(payload)), notify.MAX_PAYLOAD_BYTES)
        self.assertTrue(payload["truncated"])
        self.assertTrue(any("cut" in note for note in notes))


class StrictJsonTest(unittest.TestCase):
    """The payload always encodes as strict JSON in UTF-8."""

    def test_non_finite_numbers_and_lone_surrogates_are_encoded(self) -> None:
        payload = {"a": float("nan"), "b": [float("inf"), "x\ud800y"], "c": {"\udfff": 1.5}, "d": object()}
        text = notify.encode_payload(payload).decode("utf-8")
        data = json.loads(text, parse_constant=lambda name: self.fail(f"{name} in the payload"))
        self.assertIsNone(data["a"])
        self.assertIsNone(data["b"][0])
        self.assertTrue(data["b"][1].startswith("x") and data["b"][1].endswith("y"))
        self.assertIn("\ufffd", data["b"][1])
        self.assertEqual(list(data["c"].values()), [1.5])
        self.assertIsInstance(data["d"], str)

    def test_lone_surrogates_in_inputs_are_replaced(self) -> None:
        payload, _ = notify.make_payload("build-failed", '[{"kind": "pr", "id": "\\ud800"}]', "s\udc80",
                                         '{"version": "\\udfff"}', GITHUB_ENV, None, NOW)
        for value in (payload["items"][0]["id"], payload["summary"], payload["context"]["version"]):
            value.encode("utf-8")


class RedactBeforeCutTest(unittest.TestCase):
    """No bound leaves the start of a secret unmasked."""

    SECRET = "Kq7Zx9Wv" * 6

    def test_one_line_masks_before_it_cuts(self) -> None:
        env = {"COSMYX_WEB_CREDENTIALS": self.SECRET}
        text = notify._one_line("p" * 20 + self.SECRET, 30, env)
        self.assertNotIn(self.SECRET[:5], text)

    def test_summary_and_items_cut_after_masking(self) -> None:
        env = dict(GITHUB_ENV, COSMYX_WEB_CREDENTIALS=self.SECRET)
        summary = "s" * (notify.MAX_SUMMARY - 10) + self.SECRET
        items = json.dumps([{"kind": "pr", "id": "i" * (notify.MAX_FIELD - 10) + self.SECRET}])
        payload, _ = notify.make_payload("prs-in-conflict", items, summary, "{}", env, None, NOW)
        self.assertNotIn(self.SECRET[:5], notify.encode_payload(payload).decode("utf-8"))

    def test_log_tail_masks_before_it_cuts_lines(self) -> None:
        env = {"COSMYX_WEB_CREDENTIALS": self.SECRET}
        line = "p" * (notify_github.LOG_LINE_CHARS - 5) + self.SECRET
        self.assertNotIn(self.SECRET[:5], notify_github.log_tail(line + "\n##[error]x\n", env))


class FitOrderTest(unittest.TestCase):
    """fit_payload cuts artifacts, then release assets, then items, then strings."""

    def payload(self, artifacts: int, assets: int, items: int, long: int = 400) -> dict:
        artifact = {"name": "n" * long, "size_bytes": 1, "expires_at": None, "url": "u" * long,
                    "api_download_url": "a" * long}
        return notify.build_payload(
            "build-done", [{"kind": "commit", "id": f"{n}" + "c" * long} for n in range(items)], "x", GITHUB_ENV,
            artifacts=[dict(artifact) for _ in range(artifacts)],
            release={"url": "r", "assets": [{"name": "a" * long, "url": "b" * long} for _ in range(assets)]})

    def test_artifacts_go_before_release_assets_before_items(self) -> None:
        fitted = notify.fit_payload(self.payload(50, 20, 10), limit=30000)
        self.assertLessEqual(len(notify.encode_payload(fitted)), 30000)
        self.assertTrue(fitted["truncated"])
        self.assertEqual(len(fitted["items"]), 10)
        self.assertEqual(len(fitted["release"]["assets"]), 20)
        self.assertLess(len(fitted["artifacts"]), 50)
        fitted = notify.fit_payload(self.payload(50, 20, 10), limit=8000)
        self.assertEqual(fitted["artifacts"], [])
        self.assertLess(len(fitted["release"]["assets"]), 20)
        self.assertEqual(len(fitted["items"]), 10)

    def test_strings_are_cut_last_and_the_bound_holds(self) -> None:
        env = dict(GITHUB_ENV, GITHUB_REPOSITORY="r" * 100000)
        payload = notify.build_payload("build-done", [], "x", env)
        fitted = notify.fit_payload(payload)
        self.assertLessEqual(len(notify.encode_payload(fitted)), notify.MAX_PAYLOAD_BYTES)
        self.assertTrue(fitted["truncated"])
        self.assertLessEqual(len(fitted["repository"]), notify.MIN_STRING)


class CommandLineV2Test(NotifyTestCase):
    def test_dry_run_with_context_outcome_and_release(self) -> None:
        env = {k: v for k, v in os.environ.items() if k not in common.SECRET_ENV_NAMES}
        env.update(GITHUB_ENV, GITHUB_STEP_SUMMARY=str(self.summary))
        result = subprocess.run(
            [sys.executable, str(NOTIFY), "send", "--problem", "build-done", "--outcome", "success",
             "--context-json", '{"mode": "dev", "os": "all", "dry_run": false}',
             "--release-json", "", "--dry-run"],
            capture_output=True, text=True, encoding="utf-8", env=env, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["context"]["mode"], "dev")
        self.assertIs(payload["context"]["dry_run"], False)
        self.assertEqual(payload["outcome"], "success")
        self.assertIn("Lookups skipped", self.summary_text())
        bad = subprocess.run([sys.executable, str(NOTIFY), "send", "--problem", "build-done",
                              "--context-json", '{"nope": 1}'], capture_output=True, text=True,
                             encoding="utf-8", env=env, check=False)
        self.assertEqual(bad.returncode, 2)


class SyncTargetsPayloadTest(NotifyTestCase):
    """Schema 2 additions of the sync targets (decision 0254)."""

    def test_target_and_upstream_ref_in_context(self) -> None:
        given = {"target": "DEV", "upstream_ref": "v2.5.3", "dry_run": False}
        payload, _ = notify.make_payload("sync-done", "[]", "", json.dumps(given), GITHUB_ENV, None, NOW)
        context = payload["context"]
        self.assertEqual((context["target"], context["upstream_ref"]), ("DEV", "v2.5.3"))
        keys = list(notify.CONTEXT_KEYS)
        self.assertEqual(keys[keys.index("parent_branch"):keys.index("parent_branch") + 3],
                         ["parent_branch", "target", "upstream_ref"])
        with self.assertRaises(notify.UsageError):
            notify.parse_context('{"target": ["DEV"]}')

    def test_upstream_release_available_is_a_success_with_its_release_item(self) -> None:
        items = json.dumps([{"kind": "release", "id": "v2.5.4", "url": "https://example.invalid/v2.5.4",
                             "details": {"name": "OrcaSlicer 2.5.4", "published_at": "2026-12-01T10:00:00Z"}}])
        payload, _ = notify.make_payload("upstream-release-available", items, "x", "{}", GITHUB_ENV, None, NOW)
        self.assertEqual(payload["outcome"], "success")
        self.assertEqual(payload["items"], [{"kind": "release", "id": "v2.5.4", "url": "https://example.invalid/v2.5.4",
                                             "details": {"name": "OrcaSlicer 2.5.4",
                                                         "published_at": "2026-12-01T10:00:00Z"}}])
        for bad in ('{"name": 5}', '{"published_at": []}', '{"tag": "v1"}'):
            with self.subTest(bad), self.assertRaises(notify.UsageError):
                notify.parse_items(json.dumps([{"kind": "release", "id": "v1", "details": json.loads(bad)}]))

    def test_issue_free_details_of_conflicts_and_guard(self) -> None:
        items = json.dumps([
            {"kind": "pr", "id": "7", "details": {"rebase_command": "git rebase --onto origin/DEV a b"}},
            {"kind": "file", "id": ".github/x.yml", "details": {
                "change": "renamed", "renamed_to": ".github/y.yml", "copies": [".github/workflows/build.yml"],
                "compare_url": "https://github.com/O/R/compare/a...b"}}])
        parsed, _ = notify.parse_items(items)
        self.assertEqual(parsed[0]["details"]["rebase_command"], "git rebase --onto origin/DEV a b")
        self.assertEqual(parsed[1]["details"]["copies"], [".github/workflows/build.yml"])
        self.assertEqual(parsed[1]["details"]["renamed_to"], ".github/y.yml")
        for bad in ({"kind": "pr", "id": "7", "details": {"rebase_command": 1}},
                    {"kind": "file", "id": "f", "details": {"copies": "a"}},
                    {"kind": "file", "id": "f", "details": {"compare_url": None, "change": 3}}):
            with self.subTest(bad), self.assertRaises(notify.UsageError):
                notify.parse_items(json.dumps([bad]))


if __name__ == "__main__":
    unittest.main()
