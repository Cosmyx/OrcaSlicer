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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import common  # noqa: E402
import notify  # noqa: E402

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
            self.assertEqual(payload, {
                "schema": "cosmyx-ci-notify/1",
                "repository": "Cosmyx/OrcaSlicer",
                "workflow": "Cosmyx upstream sync",
                "problem": problem,
                "summary": "Replay of ci/cosmyx failed",
                "run_url": "https://github.com/Cosmyx/OrcaSlicer/actions/runs/123",
                "branch": "DEV",
                "sha": "a" * 40,
                "items": items,
            })

    def test_problem_list_is_the_contract(self) -> None:
        self.assertEqual(set(notify.PROBLEMS), {
            "sync-replay-failed", "sync-safety-refused", "guard-upstream-changed",
            "prs-in-conflict", "build-failed", "release-failed"})
        self.assertEqual(set(notify.ITEM_KINDS), {"pr", "file", "job", "commit"})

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
        self.assertEqual(options, {"help", "problem", "items_json", "summary", "dry_run"})

    def test_action_passes_secrets_and_inputs_through_env_only(self) -> None:
        text = ACTION.read_text(encoding="utf-8")
        self.assertNotIn("\r", text)
        self.assertNotIn("secrets.", text)
        run_block = text.split("run: |", 1)[1]
        self.assertNotIn("${{", run_block)
        self.assertNotIn("COSMYX_WEB", run_block)
        self.assertIn("just -f scripts/cosmyx/ci/justfile notify", run_block)
        for name in ("problem", "items", "summary"):
            self.assertIn(f"${{{{ inputs.{name} }}}}", text)
        self.assertIn("continue-on-error: true", text)
        self.assertIn("|| echo", run_block)


if __name__ == "__main__":
    unittest.main()
