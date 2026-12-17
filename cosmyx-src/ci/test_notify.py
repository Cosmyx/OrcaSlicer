"""Tests for notify.py: the payload sent to the Cosmyx n8n webhook, its bounds and its delivery.

No test reaches a real webhook or GitHub: delivery goes to a local HTTP server
and every lookup to a fake fetch.
"""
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

CI_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(CI_DIR))

import notify  # noqa: E402
import notify_github as gh  # noqa: E402

NOTIFY = CI_DIR / "notify.py"
API = "https://api.github.com"
REPO = "Cosmyx/OrcaSlicer"
TOKEN = "ghs_" + "t" * 36
GITHUB_ENV = {
    "GITHUB_REPOSITORY": REPO,
    "GITHUB_WORKFLOW": "Cosmyx notify",
    "GITHUB_SERVER_URL": "https://github.com",
    "GITHUB_RUN_ID": "123",
    "GITHUB_REF_NAME": "DEV_V8",
    "GITHUB_SHA": "a" * 40,
}
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
# A workflow_run object as GitHub sends it, cut to the fields notify.py reads.
WATCHED = {
    "id": 777, "name": "Build all", "run_attempt": 1, "run_number": 42, "event": "workflow_dispatch",
    "head_branch": "feat/x", "head_sha": "b" * 40, "conclusion": "failure",
    "run_started_at": "2026-12-17T10:00:00Z", "updated_at": "2026-12-17T11:00:00Z",
    "html_url": f"https://github.com/{REPO}/actions/runs/777",
    "actor": {"login": "alice"}, "triggering_actor": {"login": "bob"},
    "pull_requests": [], "head_repository": {"full_name": REPO},
}


class FakeFetch:
    """Answers GET requests from a dict of URL -> (status, headers, body); records each URL."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def __call__(self, url, headers):
        self.calls.append(url)
        answer = self.answers.get(url)
        if answer is None:
            return 404, {}, b""
        if isinstance(answer, BaseException):
            raise answer
        status, headers_out, body = answer
        return status, headers_out, body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")


def fake_api(answers, env=None):
    return gh.GitHubApi(dict(GITHUB_ENV, GH_TOKEN=TOKEN) if env is None else env, FakeFetch(answers))


def page(path):
    sep = "&" if "?" in path else "?"
    return f"{API}/{path}{sep}per_page=100&page=1"


def make_server(status=200, delay=0.0, location=None, reason=None):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            requests.append({"path": self.path, "headers": self.headers, "body": self.rfile.read(length)})
            if delay:
                time.sleep(delay)
            self.send_response(status, reason)
            if location:
                self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):  # keep the test output quiet
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/webhook/cosmyx", requests


class NotifyTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.summary = self.tmp / "summary.md"
        patcher = mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(self.summary)})
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in notify.SECRET_ENV_NAMES + ("GITHUB_OUTPUT",):
            os.environ.pop(name, None)
        self.env = dict(GITHUB_ENV)

    def serve(self, **kwargs):
        server, url, requests = make_server(**kwargs)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return url, requests

    def secrets(self, url, credentials="cred-value"):
        return dict(self.env, COSMYX_WEBHOOK_URL=url, COSMYX_WEB_CREDENTIALS=credentials)

    def send(self, env, problem="build-failed", items="[]", summary="Build failed", dry_run=False, **kwargs):
        kwargs.setdefault("lookup", False)
        out = io.StringIO()
        with redirect_stdout(out):
            code = notify.send(problem, items, summary, dry_run, environ=env, now=NOW, **kwargs)
        return code, out.getvalue()

    def summary_text(self):
        return self.summary.read_text(encoding="utf-8") if self.summary.exists() else ""


class PayloadTest(NotifyTestCase):
    def test_payload_keeps_the_v2_schema(self):
        items = [{"kind": "job", "id": "build_linux: failure"}]
        payload = notify.build_payload("build-failed", items, "Build all failed", GITHUB_ENV)
        context = dict.fromkeys(notify.CONTEXT_KEYS)
        context.update(workflow="Cosmyx notify", branch="DEV_V8")
        self.assertEqual(payload, {
            "schema": "cosmyx-ci-notify/2", "repository": REPO, "workflow": "Cosmyx notify",
            "problem": "build-failed", "outcome": "failure", "summary": "Build all failed",
            "run_url": f"https://github.com/{REPO}/actions/runs/123", "branch": "DEV_V8", "sha": "a" * 40,
            "context": context,
            "items": [dict(items[0], details=dict.fromkeys(("job_name", "job_url", "failed_step", "log_tail")))],
            "artifacts": None, "release": None, "truncated": False,
        })

    def test_context_keeps_every_v2_key_in_order(self):
        self.assertEqual(notify.CONTEXT_KEYS[:3], ("workflow", "event", "rerun"))
        self.assertEqual(len(notify.CONTEXT_KEYS), 27)
        self.assertEqual(list(notify.base_context({})), list(notify.CONTEXT_KEYS))

    def test_problems_reuse_the_receiver_names(self):
        known = {"sync-replay-failed", "sync-safety-refused", "guard-upstream-changed", "prs-in-conflict",
                 "build-failed", "release-failed", "sync-done", "build-done", "release-done",
                 "upstream-release-available", "twin-behind", "twin-conflict", "integration-report"}
        self.assertLessEqual(set(notify.PROBLEMS), known)

    def test_default_and_explicit_outcome(self):
        self.assertEqual(notify.build_payload("build-done", [], "", {})["outcome"], "success")
        self.assertEqual(notify.build_payload("upstream-release-available", [], "", {})["outcome"], "success")
        self.assertEqual(notify.build_payload("release-failed", [], "", {})["outcome"], "failure")
        self.assertEqual(notify.build_payload("build-failed", [], "", {}, outcome="cancelled")["outcome"],
                         "cancelled")
        for problem, outcome in (("nope", ""), ("build-failed", "maybe")):
            with self.subTest(problem=problem), self.assertRaises(notify.UsageError):
                notify.build_payload(problem, [], "", {}, outcome=outcome)

    def test_missing_github_env_gives_empty_fields(self):
        payload = notify.build_payload("build-failed", [], "x", {})
        self.assertEqual((payload["repository"], payload["run_url"], payload["branch"], payload["sha"]),
                         ("", "", "", ""))

    def test_summary_is_one_bounded_line_and_keeps_unicode(self):
        payload = notify.build_payload("build-failed", [], "\u00e9\nline\t" + "x" * 1000, {})
        self.assertNotIn("\n", payload["summary"])
        self.assertTrue(payload["summary"].startswith("\u00e9 line"))
        self.assertLessEqual(len(payload["summary"]), notify.MAX_SUMMARY)

    def test_items_are_validated(self):
        bad = ['{', '{}', '[1]', '[{"kind": "pr", "id": 1}]', '[{"kind": "job"}]', '[{"kind": "job", "id": true}]',
               '[{"kind": "job", "id": 1, "extra": 1}]', '[{"kind": "job", "id": 1, "url": 3}]',
               '[{"kind": "job", "id": 1, "details": {"log_tail": "x"}}]',
               '[{"kind": "release", "id": "v1", "details": {"body": "file contents"}}]',
               '[{"kind": "release", "id": "v1", "details": {"name": 3}}]']
        for text in bad:
            with self.subTest(text=text), self.assertRaises(notify.UsageError):
                notify.parse_items(text)
        items, cut = notify.parse_items('[{"kind": "release", "id": "v2", "details": {"name": "a\\nb"}}]')
        self.assertEqual((items[0]["details"], cut), ({"name": "a b"}, 0))

    def test_huge_item_list_is_capped(self):
        items, cut = notify.parse_items(json.dumps([{"kind": "job", "id": i} for i in range(500)]))
        self.assertEqual((len(items), cut), (notify.MAX_ITEMS, 400))

    def test_context_is_validated(self):
        self.assertEqual(notify.parse_context('{"dry_run": "true", "target": "DEV_V8", "mode": null}'),
                         {"dry_run": True, "target": "DEV_V8", "mode": None})
        for text in ('[]', '{"workflow": "x"}', '{"dry_run": 3}', '{"target": ["x"]}', '{"rebased_prs": [1]}'):
            with self.subTest(text=text), self.assertRaises(notify.UsageError):
                notify.parse_context(text)

    def test_context_from_env_and_run(self):
        env = dict(GITHUB_ENV, GITHUB_RUN_ATTEMPT="2", GITHUB_EVENT_NAME="schedule", GITHUB_BASE_REF="DEV_V8")
        context = notify.base_context(env, {"target": "UPSTREAM/main"},
                                      {"started_at": "2026-12-17T11:00:00+00:00"}, NOW)
        self.assertEqual((context["rerun"], context["run_attempt"], context["event"], context["parent_branch"],
                          context["target"], context["started_at"], context["duration_seconds"]),
                         (True, 2, "schedule", "DEV_V8", "UPSTREAM/main", "2026-12-17T11:00:00Z", 3600))

    def test_bad_dates_are_null(self):
        for value in ("yesterday", "2026-12-17T10:00:00", "0001-01-01T00:00:00+14:00", 5):
            with self.subTest(value=value):
                context = notify.base_context({}, None, {"started_at": value}, NOW)
                self.assertIsNone(context["started_at"])
                self.assertIsNone(context["duration_seconds"])

    def test_encoding_never_fails(self):
        payload = notify.build_payload("build-failed", [], "x", {})
        payload["context"]["mode"] = "\udcff"
        payload["artifacts"] = [{"size_bytes": float("nan")}]
        decoded = json.loads(notify.encode_payload(payload).decode("utf-8"))
        self.assertEqual(decoded["artifacts"][0]["size_bytes"], None)
        self.assertTrue(decoded["context"]["mode"].startswith("\ufffd"))


class MaskingTest(NotifyTestCase):
    def test_secrets_tokens_and_url_credentials_are_masked(self):
        env = {"COSMYX_WEB_CREDENTIALS": "s3cret-value", "GH_TOKEN": "tok-value"}
        text = notify.redact("a s3cret-value b tok-value https://u:p@host/x Authorization: Bearer zzz "
                             "ghp_" + "A" * 30, env)
        for leak in ("s3cret-value", "tok-value", "u:p", "zzz", "ghp_"):
            self.assertNotIn(leak, text)

    def test_one_line_masks_before_it_cuts(self):
        env = {"COSMYX_WEB_CREDENTIALS": "abcdefghij"}
        text = notify._one_line("x" * 5 + "abcdefghij", 8, env)
        self.assertNotIn("abcd", text)

    def test_payload_is_masked_everywhere(self):
        env = dict(GITHUB_ENV, COSMYX_WEBHOOK_URL="https://hook.invalid/secret-path")
        items = json.dumps([{"kind": "job", "id": "https://hook.invalid/secret-path"}])
        payload, _ = notify.make_payload("build-failed", items, "see https://hook.invalid/secret-path",
                                         '{"target": "https://hook.invalid/secret-path"}', env, None, NOW)
        self.assertNotIn("secret-path", notify.encode_payload(payload).decode("utf-8"))

    def test_log_tail_strips_timestamps_colours_and_keeps_the_last_error(self):
        log = ("2026-12-17T10:00:00.1234567Z \x1b[31mstep one\x1b[0m\n"
               "2026-12-17T10:00:01Z ##[error]boom with tok-value\n"
               "2026-12-17T10:00:02Z Post job cleanup.\n")
        tail = notify.log_tail(log, {"GH_TOKEN": "tok-value"})
        self.assertEqual(tail, "step one\n##[error]boom with ***")

    def test_log_tail_is_bounded_and_masks_before_cutting(self):
        secret = "s" * 40
        log = "\n".join(["x" * (notify.LOG_LINE_CHARS - 10) + secret] * 200)
        tail = notify.log_tail(log, {"GH_TOKEN": secret})
        self.assertNotIn("ssss", tail)
        self.assertLessEqual(len(tail.split("\n")), notify.LOG_TAIL_LINES)
        self.assertLessEqual(len(tail), notify.LOG_TAIL_CHARS)


class BoundsTest(NotifyTestCase):
    def big_payload(self):
        items = [{"kind": "job", "id": f"job {i}", "details": {"job_name": "n" * 400, "log_tail": "l" * 6000}}
                 for i in range(notify.MAX_ITEMS)]
        artifacts = [{"name": "a" * 400}] * notify.MAX_ARTIFACTS
        release = {"url": "u", "assets": [{"name": "r" * 400, "url": "u" * 400}] * notify.MAX_RELEASE_ASSETS,
                   "changelog": "c" * notify.MAX_CHANGELOG}
        return notify.build_payload("release-failed", items, "s" * 1000, GITHUB_ENV, None, False, "",
                                    artifacts, release)

    def test_small_payload_is_untouched(self):
        payload = notify.build_payload("build-done", [], "ok", GITHUB_ENV)
        self.assertIs(notify.fit_payload(payload), payload)

    def test_big_payload_is_cut_under_the_limit_and_marked(self):
        fitted = notify.fit_payload(self.big_payload())
        self.assertLessEqual(len(notify.encode_payload(fitted)), notify.MAX_PAYLOAD_BYTES)
        self.assertTrue(fitted["truncated"])

    def test_log_tails_go_before_items(self):
        payload = notify.build_payload("build-failed", [
            {"kind": "job", "id": f"job {i}", "details": {"log_tail": "\n".join(["l" * 200] * 30)}}
            for i in range(20)], "x", GITHUB_ENV)
        fitted = notify.fit_payload(payload, limit=40000)
        self.assertEqual(len(fitted["items"]), 20)
        self.assertLessEqual(len(notify.encode_payload(fitted)), 40000)

    def test_strings_are_cut_last_and_the_bound_holds(self):
        fitted = notify.fit_payload(self.big_payload(), limit=4096)
        self.assertLessEqual(len(notify.encode_payload(fitted)), 4096)


class DeliveryTest(NotifyTestCase):
    def test_dry_run_prints_payload_and_sends_nothing(self):
        url, requests = self.serve()
        code, out = self.send(self.secrets(url), dry_run=True)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["problem"], "build-failed")
        self.assertEqual(requests, [])
        self.assertIn("Dry run: notification not sent.", self.summary_text())

    def test_missing_or_blank_secrets_skip_with_a_warning(self):
        url, requests = self.serve()
        for env, name in ((self.env, "COSMYX_WEBHOOK_URL"), (dict(self.env, COSMYX_WEBHOOK_URL=" \n"),
                                                             "COSMYX_WEBHOOK_URL"),
                          (dict(self.env, COSMYX_WEBHOOK_URL=url), "COSMYX_WEB_CREDENTIALS")):
            with self.subTest(name=name):
                code, out = self.send(env)
                self.assertEqual(code, 0)
                self.assertIn(f"::warning::Notification skipped: {name} is not set", out)
        self.assertEqual(requests, [])

    def test_success_posts_json_with_token_header(self):
        url, requests = self.serve()
        code, _ = self.send(self.secrets(url, "abc:def==\n"))
        self.assertEqual(code, 0)
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]["path"], "/webhook/cosmyx")
        self.assertEqual(requests[0]["headers"].get("token"), "abc:def==")
        self.assertEqual(requests[0]["headers"].get("Content-Type"), "application/json")
        self.assertEqual(json.loads(requests[0]["body"])["schema"], "cosmyx-ci-notify/2")
        self.assertIn("Notification sent (HTTP 200).", self.summary_text())

    def test_credentials_with_inner_line_break_are_refused(self):
        url, requests = self.serve()
        code, out = self.send(self.secrets(url, "abc\ndef"))
        self.assertEqual((code, requests), (0, []))
        self.assertIn("contains a line break", self.summary_text())
        self.assertNotIn("abc", out + self.summary_text())

    def assert_failure_reported(self, env, expected):
        code, out = self.send(env)
        self.assertEqual(code, 0)
        text = self.summary_text()
        self.assertIn("Notification failed:", text)
        self.assertIn(expected, text)
        self.assertIn("The job result is unchanged.", text)
        for secret in (env["COSMYX_WEBHOOK_URL"], env["COSMYX_WEB_CREDENTIALS"]):
            self.assertNotIn(secret, out + text)

    def test_http_errors_and_redirects_are_reported_and_exit_0(self):
        target, target_requests = self.serve()
        for status in (400, 401, 500, 503, 301, 302, 307, 308):
            with self.subTest(status=status):
                self.summary.unlink(missing_ok=True)
                url, _ = self.serve(status=status, location=target)
                self.assert_failure_reported(self.secrets(url), f"HTTP {status}")
        self.assertEqual(target_requests, [])

    def test_timeout_and_refused_connection_are_reported(self):
        url, _ = self.serve(delay=1.0)
        with mock.patch.object(notify, "TIMEOUT_SECONDS", 0.2):
            self.assert_failure_reported(self.secrets(url), "timed out")
        server, url, _ = make_server()
        # Stop the serving thread before closing its socket (WinError 10038 otherwise).
        server.shutdown()
        server.server_close()
        self.summary.unlink(missing_ok=True)
        self.assert_failure_reported(self.secrets(url), "Error")

    def test_bad_urls_are_reported(self):
        for url in ("file:///etc/passwd", "not a url", "https://"):
            with self.subTest(url=url):
                self.summary.unlink(missing_ok=True)
                code, _ = self.send(self.secrets(url))
                self.assertEqual(code, 0)
                self.assertIn("Notification failed:", self.summary_text())

    def test_url_credentials_never_show_in_a_failure(self):
        url, _ = self.serve(status=500)
        code, out = self.send(self.secrets(url.replace("127.0.0.1", "user:pass@127.0.0.1")))
        self.assertEqual(code, 0)
        self.assertNotIn("pass", out + self.summary_text())

    def test_multi_line_delivery_error_stays_one_bounded_line(self):
        with mock.patch.object(notify, "post", side_effect=RuntimeError("line1\nline2 " + "x" * 2000)):
            code, _ = self.send(self.secrets("https://hook.invalid/x"))
        self.assertEqual(code, 0)
        line = next(l for l in self.summary_text().splitlines() if l.startswith("Notification failed"))
        self.assertIn("line1 line2", line)
        self.assertLessEqual(len(line), notify.MAX_NOTE + 60)


class LookupTest(NotifyTestCase):
    def answers(self):
        run = "repos/Cosmyx/OrcaSlicer/actions/runs/123"
        return {
            f"{API}/{run}": (200, {}, {"run_started_at": "2026-12-17T11:00:00Z", "actor": {"login": "alice"}}),
            page(f"{run}/jobs"): (200, {}, {"jobs": [
                {"id": 9, "name": "build_linux (, ubuntu-24.04) / Build", "conclusion": "failure",
                 "html_url": "https://github.com/job/9", "steps": [{"name": "Build", "conclusion": "failure"}]},
                {"id": 10, "name": "Windows x64", "conclusion": "success"},
            ]}),
            f"{API}/repos/{REPO}/actions/jobs/9/logs": (200, {}, b"compile\n##[error]boom\n"),
            page(f"{run}/artifacts"): (200, {}, {"artifacts": [
                {"id": 5, "name": "OrcaSlicer_Linux", "size_in_bytes": 10, "expires_at": "x",
                 "archive_download_url": "https://api/zip"}]}),
            f"{API}/repos/{REPO}/pulls?state=open&head=Cosmyx%3ADEV_V8&per_page=1": (200, {}, [{"base": {"ref": "X"}}]),
        }

    def test_failed_jobs_replace_the_fallback_job_items(self):
        items = json.dumps([{"kind": "job", "id": "Build all: failure"}])
        payload, notes = notify.make_payload("build-failed", items, "x", "{}", GITHUB_ENV,
                                             fake_api(self.answers()), NOW)
        self.assertEqual(notes, [])
        self.assertEqual(payload["items"], [{
            "kind": "job", "id": "build_linux (, ubuntu-24.04) / Build: failure", "url": "https://github.com/job/9",
            "details": {"job_name": "build_linux (, ubuntu-24.04) / Build", "job_url": "https://github.com/job/9",
                        "failed_step": "Build", "log_tail": "compile\n##[error]boom"}}])
        self.assertEqual(payload["artifacts"][0]["url"], f"https://github.com/{REPO}/actions/runs/123/artifacts/5")
        self.assertEqual(payload["context"]["actor"], "alice")
        self.assertEqual(payload["context"]["parent_branch"], "X")

    def test_no_failed_job_keeps_the_given_items(self):
        answers = self.answers()
        answers[page("repos/Cosmyx/OrcaSlicer/actions/runs/123/jobs")] = (200, {}, {"jobs": []})
        items = json.dumps([{"kind": "job", "id": "mirror: failure"}])
        payload, _ = notify.make_payload("sync-replay-failed", items, "x", "{}", GITHUB_ENV, fake_api(answers), NOW)
        self.assertEqual([i["id"] for i in payload["items"]], ["mirror: failure"])
        self.assertIsNone(payload["artifacts"])

    def test_every_lookup_failure_degrades_to_null_with_a_note(self):
        items = json.dumps([{"kind": "job", "id": "Build all: failure"}])
        payload, notes = notify.make_payload("build-failed", items, "x", "{}", GITHUB_ENV, fake_api({}), NOW)
        self.assertEqual(payload["items"][0]["id"], "Build all: failure")
        self.assertIsNone(payload["artifacts"])
        self.assertTrue(notes)
        self.assertTrue(all("\n" not in n and len(n) <= notify.MAX_NOTE for n in notes))

    def test_no_token_skips_every_lookup(self):
        api = fake_api({}, dict(GITHUB_ENV))
        _, notes = notify.make_payload("build-failed", "[]", "x", "{}", GITHUB_ENV, api, NOW)
        self.assertEqual(api._fetch.calls, [])
        self.assertIn("Lookups skipped", notes[0])

    def test_unexpected_errors_never_lose_the_notification(self):
        url, requests = self.serve()
        with mock.patch.object(gh, "run_info", side_effect=KeyError("x\ny")), \
                mock.patch.object(gh, "run_artifacts", side_effect=RecursionError()):
            code, _ = self.send(self.secrets(url), lookup=True, api=fake_api(self.answers()))
        self.assertEqual((code, len(requests)), (0, 1))
        with mock.patch.object(notify, "enrich", side_effect=RuntimeError("boom")):
            code, _ = self.send(self.secrets(url), lookup=True, api=fake_api({}))
        self.assertEqual((code, len(requests)), (0, 2))
        self.assertIn("Lookups stopped", self.summary_text())

    def test_secrets_in_a_log_tail_are_masked(self):
        answers = self.answers()
        answers[f"{API}/repos/{REPO}/actions/jobs/9/logs"] = (200, {}, f"##[error]token {TOKEN}\n".encode())
        payload, _ = notify.make_payload("build-failed", '[{"kind": "job", "id": "x"}]', "x", "{}",
                                         dict(GITHUB_ENV, GH_TOKEN=TOKEN), fake_api(answers), NOW)
        self.assertNotIn(TOKEN, notify.encode_payload(payload).decode("utf-8"))


class WatchedRunTest(NotifyTestCase):
    def run_payload(self, run, done="build-done", failed="build-failed", release=False, api=None):
        code, out = self.send_run(run, done, failed, release, api)
        self.assertEqual(code, 0)
        return json.loads(out) if out.strip() else None

    def send_run(self, run, done="build-done", failed="build-failed", release=False, api=None):
        out = io.StringIO()
        with redirect_stdout(out):
            code = notify.send_run(json.dumps(run), done, failed, release, True, self.env,
                                   lookup=api is not None, api=api, now=NOW)
        return code, out.getvalue()

    def test_failed_run_is_described_as_the_watched_run(self):
        payload = self.run_payload(WATCHED)
        self.assertEqual((payload["problem"], payload["outcome"], payload["workflow"], payload["branch"],
                          payload["sha"], payload["run_url"]),
                         ("build-failed", "failure", "Build all", "feat/x", "b" * 40,
                          f"https://github.com/{REPO}/actions/runs/777"))
        self.assertEqual(payload["items"][0]["id"], "Build all: failure")
        self.assertEqual(payload["summary"], "Build all failed")
        context = payload["context"]
        self.assertEqual((context["run_number"], context["actor"], context["triggering_actor"],
                          context["event"], context["duration_seconds"], context["rerun"]),
                         (42, "alice", "bob", "workflow_dispatch", 3600, False))

    def test_conclusions_map_to_outcomes(self):
        for conclusion, problem, outcome in (("success", "build-done", "success"),
                                             ("cancelled", "build-failed", "cancelled"),
                                             ("timed_out", "build-failed", "failure"),
                                             ("startup_failure", "build-failed", "failure")):
            with self.subTest(conclusion=conclusion):
                payload = self.run_payload(dict(WATCHED, conclusion=conclusion))
                self.assertEqual((payload["problem"], payload["outcome"]), (problem, outcome))
        self.assertEqual(self.run_payload(dict(WATCHED, conclusion="success"))["items"], [])

    def test_skipped_runs_send_nothing(self):
        for conclusion in ("skipped", "neutral", None):
            with self.subTest(conclusion=conclusion):
                self.assertIsNone(self.run_payload(dict(WATCHED, conclusion=conclusion)))
        self.assertIn("Nothing sent", self.summary_text())

    def test_pull_request_run_takes_its_base(self):
        run = dict(WATCHED, event="pull_request", pull_requests=[{"number": 3, "base": {"ref": "DEV_V8"}}])
        self.assertEqual(self.run_payload(run)["context"]["parent_branch"], "DEV_V8")

    def test_bad_run_json_is_a_usage_error(self):
        for text in ("", "{", "[]", '{"id": "7"}', '{"id": true}'):
            with self.subTest(text=text), self.assertRaises(notify.UsageError):
                notify.watched_run(text, {})

    def test_lookups_use_the_watched_run(self):
        run = "repos/Cosmyx/OrcaSlicer/actions/runs/777"
        api = fake_api({page(f"{run}/attempts/1/jobs"): (200, {}, {"jobs": [
            {"id": 1, "name": "Linux x86_64", "conclusion": "cancelled"}]})})
        payload = self.run_payload(dict(WATCHED, conclusion="cancelled"), api=api)
        self.assertEqual(payload["items"][0]["id"], "Linux x86_64: cancelled")
        self.assertNotIn(f"{API}/{run}", api._fetch.calls)  # the event already carries the run

    def test_release_run_describes_the_release_it_uploaded_to(self):
        releases = [
            {"tag_name": "v2.5.3.7", "html_url": "https://r/7", "body": "old",
             "assets": [{"name": "old.dmg", "updated_at": "2026-12-01T10:00:00Z"}]},
            {"tag_name": "v2.5.3.8", "name": "2.5.3.8", "html_url": "https://r/8", "body": "notes\r\n- a",
             "assets": [{"name": "app.dmg", "browser_download_url": "https://r/8/app.dmg",
                         "updated_at": "2026-12-17T10:30:00Z"}]},
        ]
        api = fake_api({page(f"repos/{REPO}/releases"): (200, {}, releases)})
        payload = self.run_payload(dict(WATCHED, name="Publish to draft release", conclusion="success"),
                                   "release-done", "release-failed", True, api)
        self.assertEqual(payload["problem"], "release-done")
        self.assertEqual(payload["release"], {"url": "https://r/8", "changelog": "notes\n- a",
                                              "assets": [{"name": "app.dmg", "url": "https://r/8/app.dmg"}]})
        self.assertEqual(payload["context"]["version"], "2.5.3.8")
        self.assertEqual(payload["artifacts"], [] if payload["artifacts"] is not None else None)

    def test_release_not_found_is_null_with_a_note(self):
        api = fake_api({page(f"repos/{REPO}/releases"): (200, {}, [])})
        payload = self.run_payload(dict(WATCHED, name="Publish to draft release"),
                                   "release-done", "release-failed", True, api)
        self.assertIsNone(payload["release"])
        self.assertIn("No release got assets", self.summary_text())

    def test_release_is_capped_and_its_changelog_bounded_and_masked(self):
        release, cut = notify._release_payload({"url": "u", "body": "x" * 10000 + TOKEN,
                                                "assets": [{"name": "a", "url": "b"}] * 50},
                                               {"GH_TOKEN": TOKEN})
        self.assertTrue(cut)
        self.assertEqual(len(release["assets"]), notify.MAX_RELEASE_ASSETS)
        self.assertLessEqual(len(release["changelog"]), notify.MAX_CHANGELOG)


class UpstreamReleaseTest(NotifyTestCase):
    def answers(self, latest="v2.5.4", branches=("UPSTREAM/main", "UPSTREAM/2.5.3", "UPSTREAM/2.5.2")):
        return {
            f"{API}/repos/OrcaSlicer/OrcaSlicer/releases/latest": (200, {}, {
                "tag_name": latest, "name": f"OrcaSlicer {latest}", "html_url": f"https://u/{latest}",
                "published_at": "2026-12-10T00:00:00Z"}),
            page(f"repos/{REPO}/git/matching-refs/heads/UPSTREAM/"): (200, {}, [
                {"ref": f"refs/heads/{name}"} for name in branches]),
            f"{API}/repos/{REPO}": (200, {}, {"default_branch": "DEV_V8"}),
        }

    def test_newer_release_is_reported_against_the_highest_frozen_branch(self):
        items, summary, context = notify.upstream_release(fake_api(self.answers()), "OrcaSlicer/OrcaSlicer",
                                                          "UPSTREAM/", GITHUB_ENV)
        self.assertEqual(json.loads(items), [{"kind": "release", "id": "v2.5.4", "url": "https://u/v2.5.4",
                                              "details": {"name": "OrcaSlicer v2.5.4",
                                                          "published_at": "2026-12-10T00:00:00Z"}}])
        self.assertEqual(json.loads(context), {"target": "DEV_V8", "upstream_ref": "UPSTREAM/2.5.3"})
        self.assertIn("v2.5.4", summary)

    def test_same_or_older_release_reports_nothing(self):
        for latest in ("v2.5.3", "2.5.2", "v2.5"):
            with self.subTest(latest=latest):
                self.assertIsNone(notify.upstream_release(fake_api(self.answers(latest)), "OrcaSlicer/OrcaSlicer",
                                                          "UPSTREAM/", GITHUB_ENV))

    def test_versions_compare_as_numbers(self):
        self.assertGreater(notify.version_of("v2.10.0"), notify.version_of("2.9.9"))
        for name in ("main", "v2.5.4-beta", "", "2..5"):
            self.assertIsNone(notify.version_of(name))

    def test_unusable_answers_raise_a_lookup_failure(self):
        for answers in (self.answers(latest="nightly"), self.answers(branches=("UPSTREAM/main",)), {}):
            with self.subTest(answers=len(answers)), self.assertRaises(gh.LookupFailed):
                notify.upstream_release(fake_api(answers), "OrcaSlicer/OrcaSlicer", "UPSTREAM/", GITHUB_ENV)

    def test_cli_without_token_checks_nothing_and_exits_0(self):
        result = subprocess.run([sys.executable, str(NOTIFY), "upstream-release"], capture_output=True, text=True,
                                encoding="utf-8", env=clean_env(GITHUB_REPOSITORY=REPO), check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Not checked", self.summary_text())


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items()
           if k not in notify.SECRET_ENV_NAMES and not k.startswith("GITHUB_")}
    env["GITHUB_STEP_SUMMARY"] = os.environ["GITHUB_STEP_SUMMARY"]
    env.update(extra)
    return env


class CommandLineTest(NotifyTestCase):
    def run_cli(self, *args, **env):
        return subprocess.run([sys.executable, str(NOTIFY), *args], capture_output=True, text=True,
                              encoding="utf-8", env=clean_env(**env), check=False)

    def test_no_secret_exits_0(self):
        result = self.run_cli("send", "--problem", "release-failed", "--summary", "x")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Notification skipped: COSMYX_WEBHOOK_URL is not set", self.summary_text())

    def test_usage_errors_exit_2_without_traceback(self):
        for args in (["send"], ["send", "--problem", "nope"], ["send", "--problem", "build-failed", "--items-json", "{"],
                     ["run", "--done", "build-done", "--failed", "build-failed"]):
            with self.subTest(args=args):
                result = self.run_cli(*args)
                self.assertEqual(result.returncode, 2)
                self.assertNotIn("Traceback", result.stdout + result.stderr)

    def test_webhook_failure_exits_0_through_the_cli(self):
        url, _ = self.serve(status=500)
        result = self.run_cli("send", "--problem", "build-failed", "--no-lookup",
                              COSMYX_WEBHOOK_URL=url, COSMYX_WEB_CREDENTIALS="cred-value")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("cred-value", result.stdout + result.stderr + self.summary_text())

    def test_run_command_reads_the_event_from_the_environment(self):
        url, requests = self.serve()
        result = self.run_cli("run", "--done", "build-done", "--failed", "build-failed", "--no-lookup",
                              COSMYX_RUN_JSON=json.dumps(WATCHED), COSMYX_WEBHOOK_URL=url,
                              COSMYX_WEB_CREDENTIALS="cred-value", GITHUB_REPOSITORY=REPO)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(requests[0]["body"])["context"]["run_number"], 42)

    def test_lone_surrogate_never_crashes_the_cli(self):
        result = self.run_cli("send", "--problem", "build-failed", "--no-lookup", "--dry-run",
                              "--summary", "bad \udcff byte")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_no_secret_option_and_nothing_spawned(self):
        text = NOTIFY.read_text(encoding="utf-8") + (CI_DIR / "notify_github.py").read_text(encoding="utf-8")
        for needle in ("--webhook", "--credentials", "--token", "subprocess", "os.system"):
            self.assertNotIn(needle, text)


class FilesTest(NotifyTestCase):
    def test_files_win_over_the_inline_values(self):
        items = self.tmp / "items.json"
        items.write_text('[{"kind": "job", "id": "from file"}]', encoding="utf-8")
        self.assertEqual(notify.read_input_file(str(items), "[]", "items"), '[{"kind": "job", "id": "from file"}]')
        self.assertEqual(notify.read_input_file("", "inline", "summary"), "inline")

    def test_an_unreadable_file_falls_back_to_the_inline_value(self):
        bad = self.tmp / "bad.txt"
        bad.write_bytes(b"\xff\xfe\x00bad")
        for path in (str(self.tmp / "missing.json"), str(bad), str(self.tmp)):
            with self.subTest(path=path):
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(notify.read_input_file(path, "inline", "items"), "inline")
                self.assertIn("::warning::", out.getvalue())

    def test_cli_reads_the_files(self):
        items = self.tmp / "items.json"
        summary = self.tmp / "summary.txt"
        items.write_text(json.dumps([{"kind": "job", "id": i} for i in range(2000)]), encoding="utf-8")
        summary.write_text("from the file", encoding="utf-8")
        result = subprocess.run([sys.executable, str(NOTIFY), "send", "--problem", "build-failed", "--no-lookup",
                                 "--dry-run", "--items-file", str(items), "--summary-file", str(summary)],
                                capture_output=True, text=True, encoding="utf-8", env=clean_env(), check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual((payload["summary"], len(payload["items"]), payload["truncated"]),
                         ("from the file", notify.MAX_ITEMS, True))


if __name__ == "__main__":
    unittest.main()
