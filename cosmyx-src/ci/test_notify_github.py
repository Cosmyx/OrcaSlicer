"""Tests for notify_github.py: the read-only GitHub lookups of a notification."""
import http.client
import json
import re
import ssl
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import notify  # noqa: E402
import notify_github as gh  # noqa: E402
from test_notify import API, REPO, TOKEN, FakeFetch, page  # noqa: E402

ENV = {"GH_TOKEN": TOKEN, "GITHUB_REPOSITORY": REPO}


def api(answers, env=None):
    fetch = FakeFetch(answers)
    return gh.GitHubApi(ENV if env is None else env, fetch), fetch


def local_server(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


class ClientTest(unittest.TestCase):
    def test_usable_needs_token_and_repository(self):
        self.assertTrue(gh.GitHubApi(ENV).usable)
        self.assertTrue(gh.GitHubApi({"GITHUB_TOKEN": "x" * 10, "GITHUB_REPOSITORY": REPO}).usable)
        self.assertFalse(gh.GitHubApi({"GITHUB_REPOSITORY": REPO}).usable)
        self.assertFalse(gh.GitHubApi({"GH_TOKEN": "  "}).usable)

    def test_token_goes_in_the_header_and_api_url_is_honoured(self):
        fetch = FakeFetch({"https://ghe.invalid/api/v3/x": (200, {}, {"ok": 1})})
        client = gh.GitHubApi(dict(ENV, GITHUB_API_URL="https://ghe.invalid/api/v3/"), fetch)
        seen = []
        client._fetch = lambda url, headers: (seen.append(headers), fetch(url, headers))[1]
        self.assertEqual(client.get_json("/x"), {"ok": 1})
        self.assertEqual(seen[0]["Authorization"], f"Bearer {TOKEN}")

    def test_errors_become_lookup_failed(self):
        client, _ = api({f"{API}/a": (500, {}, b""), f"{API}/b": (200, {}, b"not json"),
                         f"{API}/c": OSError("down"), f"{API}/nan": (200, {}, b'{"n": NaN}'),
                         f"{API}/deep": (200, {}, b"[" * 100000 + b"]" * 100000)})
        for path in ("a", "b", "c", "nan", "deep", "missing"):
            with self.subTest(path), self.assertRaises(gh.LookupFailed):
                client.get_json(path)

    def test_every_protocol_error_is_a_lookup_failure(self):
        for error in (http.client.IncompleteRead(b"", 5), http.client.RemoteDisconnected("gone"),
                      ssl.SSLError("bad record"), UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad"),
                      ConnectionResetError("reset")):
            with self.subTest(type(error).__name__):
                client, _ = api({f"{API}/x": error})
                with self.assertRaises(gh.LookupFailed):
                    client.get_json("x")

    def test_pages_are_followed_and_bounded(self):
        answers = {f"{API}/l?per_page=100&page={n}": (200, {}, [{"n": n}] * 100) for n in range(1, 10)}
        client, fetch = api(answers)
        self.assertEqual(len(client.get_pages("l")), 100 * gh.MAX_PAGES)
        self.assertEqual(len(fetch.calls), gh.MAX_PAGES)
        client, _ = api({page("k"): (200, {}, {"other": []})})
        with self.assertRaises(gh.LookupFailed):
            client.get_pages("k", "items")

    def test_log_redirect_is_followed_without_the_token(self):
        storage = "https://storage.invalid/log?sig=1"
        headers_seen = []
        fetch = FakeFetch({f"{API}/repos/{REPO}/actions/jobs/7/logs": (302, {"Location": storage}, b""),
                           storage: (200, {}, b"line\n")})
        client = gh.GitHubApi(ENV, lambda url, headers: (headers_seen.append(headers), fetch(url, headers))[1])
        self.assertEqual(client.get_log(7), "line\n")
        self.assertEqual(fetch.calls[1], storage)
        self.assertNotIn("Authorization", headers_seen[1])

    def test_log_redirect_to_plain_http_is_refused(self):
        client, fetch = api({f"{API}/repos/{REPO}/actions/jobs/7/logs": (302, {"location": "http://x.invalid/"}, b"")})
        with self.assertRaises(gh.LookupFailed):
            client.get_log(7)
        self.assertEqual(len(fetch.calls), 1)

    def test_real_client_never_follows_a_redirect_with_the_token(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                seen.append(self.headers.get("Authorization") or "")
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:1/elsewhere")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        server, url = local_server(Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with self.assertRaises(gh.LookupFailed):
            gh.GitHubApi(dict(ENV, GITHUB_API_URL=url)).get_log(1)
        self.assertEqual(len(seen), 1)


class LogFetchTest(unittest.TestCase):
    """A job log is read from its end, and the cut is reported."""

    def serve(self, body, honour_range):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                match = re.fullmatch(r"bytes=-(\d+)", self.headers.get("Range") or "")
                if honour_range and match:
                    start = max(0, len(body) - int(match.group(1)))
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}")
                    part = body[start:]
                else:
                    self.send_response(200)
                    part = body
                self.send_header("Content-Length", str(len(part)))
                self.end_headers()
                self.wfile.write(part)

            def log_message(self, *args):
                pass

        server, url = local_server(Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return gh.GitHubApi(dict(ENV, GITHUB_API_URL=url))

    def big_log(self):
        return b"compiling unit\n" * (gh.LOG_FETCH_BYTES // 10) + b"##[error]the real failure\n"

    def test_a_long_log_gives_its_end_and_marks_the_cut(self):
        for honour in (True, False):
            with self.subTest(honour_range=honour):
                log = self.serve(self.big_log(), honour).get_log(3)
                self.assertTrue(log.cut)
                self.assertLessEqual(len(log), gh.LOG_FETCH_BYTES)
                self.assertTrue(log.startswith("compiling unit\n"))
                self.assertIn("the real failure", notify.log_tail(log))

    def test_short_log_is_whole_and_not_cut(self):
        for honour in (True, False):
            with self.subTest(honour_range=honour):
                log = self.serve(b"one\n##[error]two\n", honour).get_log(3)
                self.assertEqual(log, "one\n##[error]two\n")
                self.assertFalse(log.cut)

    def test_truncated_http_body_is_a_lookup_failure(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                self.send_response(200)
                self.send_header("Content-Length", "1000")
                self.end_headers()
                self.wfile.write(b'{"a": ')

            def log_message(self, *args):
                pass

        server, url = local_server(Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with self.assertRaises(gh.LookupFailed):
            gh.GitHubApi(dict(ENV, GITHUB_API_URL=url)).get_json("x")


class CollectorTest(unittest.TestCase):
    def test_wrong_types_become_none(self):
        client, _ = api({
            f"{API}/repos/{REPO}/actions/runs/5": (200, {}, {
                "run_started_at": 5, "event": ["x"], "run_number": 1.5, "run_attempt": True,
                "actor": "alice", "triggering_actor": {"login": 7}}),
            page(f"repos/{REPO}/actions/runs/5/artifacts"): (200, {}, {"artifacts": [
                {"id": "1", "name": 3, "size_in_bytes": 1.5, "expires_at": None, "archive_download_url": 9}]}),
        })
        self.assertEqual(gh.run_info(client, "5"), dict.fromkeys(
            ("started_at", "event", "actor", "triggering_actor", "run_number", "run_attempt")))
        found, _ = gh.run_artifacts(client, "5", "https://github.com", 5)
        self.assertEqual(found, [dict.fromkeys(("name", "size_bytes", "expires_at", "url", "api_download_url"))])
        self.assertIsNone(gh.failed_step({"steps": "abc"}))
        self.assertIsNone(gh.failed_step({"steps": [{"name": 5, "conclusion": "failure"}]}))

    def test_failed_jobs_use_the_attempt_and_keep_only_failures(self):
        jobs = [{"name": n, "conclusion": c} for n, c in (("a", "success"), ("b", "failure"), ("c", "timed_out"),
                                                          ("d", "cancelled"), ("e", None), ("f", "skipped"))]
        client, _ = api({page(f"repos/{REPO}/actions/runs/5/attempts/2/jobs"): (200, {}, {"jobs": jobs}),
                         page(f"repos/{REPO}/actions/runs/5/jobs"): (200, {}, {"jobs": jobs[:2]})})
        self.assertEqual([j["name"] for j in gh.failed_jobs(client, "5", "2")], ["b", "c", "d"])
        self.assertEqual([j["name"] for j in gh.failed_jobs(client, "5", "")], ["b"])

    def test_failed_step_prefers_failure_then_cancelled(self):
        steps = [{"name": "a", "conclusion": "cancelled"}, {"name": "b", "conclusion": "failure"}]
        self.assertEqual(gh.failed_step({"steps": steps}), "b")
        self.assertEqual(gh.failed_step({"steps": steps[:1]}), "a")

    def test_artifacts_are_sorted_cut_and_skip_expired(self):
        artifacts = [{"id": i, "name": f"a{i}", "created_at": f"2026-12-0{9 - i}", "expired": i == 0}
                     for i in range(5)]
        client, _ = api({page(f"repos/{REPO}/actions/runs/5/artifacts"): (200, {}, {"artifacts": artifacts})})
        found, cut = gh.run_artifacts(client, "5", "https://github.com/", 3)
        self.assertEqual(([a["name"] for a in found], cut), (["a4", "a3", "a2"], True))
        self.assertEqual(found[0]["url"], f"https://github.com/{REPO}/actions/runs/5/artifacts/4")

    def test_pull_base(self):
        url = f"{API}/repos/{REPO}/pulls?state=open&head=Cosmyx%3Afeat%2Fx&per_page=1"
        client, _ = api({url: (200, {}, [{"base": {"ref": "DEV_V8"}}])})
        self.assertEqual(gh.pull_base_of(client, "feat/x"), "DEV_V8")
        client, _ = api({url: (200, {}, [])})
        self.assertIsNone(gh.pull_base_of(client, "feat/x"))

    def test_release_uploaded_between_picks_the_latest_asset_in_the_window(self):
        releases = [
            {"tag_name": "a", "assets": [{"updated_at": "2026-12-17T10:10:00Z"}]},
            {"tag_name": "b", "assets": [{"updated_at": "2026-12-17T10:20:00Z"}, "junk"]},
            {"tag_name": "c", "assets": [{"updated_at": "2026-12-17T12:00:00Z"}]},
            {"tag_name": "d", "assets": "junk"},
        ]
        client, _ = api({page(f"repos/{REPO}/releases"): (200, {}, releases)})
        found = gh.release_uploaded_between(client, "2026-12-17T10:00:00Z", "2026-12-17T11:00:00Z")
        self.assertEqual(found["tag"], "b")
        self.assertIsNone(gh.release_uploaded_between(client, "2026-12-18T00:00:00Z", "2026-12-18T01:00:00Z"))
        self.assertIsNone(gh.release_uploaded_between(client, "", "x"))

    def test_branches_with_prefix(self):
        client, _ = api({page(f"repos/{REPO}/git/matching-refs/heads/UPSTREAM/"): (200, {}, [
            {"ref": "refs/heads/UPSTREAM/2.5.3"}, {"ref": "refs/tags/UPSTREAM/x"}, {"ref": 3}])})
        self.assertEqual(gh.branches_with_prefix(client, "UPSTREAM/"), ["UPSTREAM/2.5.3"])

    def test_latest_release_shape(self):
        client, _ = api({f"{API}/repos/O/R/releases/latest": (200, {}, json.loads(
            '{"tag_name": "v1", "assets": [{"name": "x", "browser_download_url": "u"}]}'))})
        self.assertEqual(gh.latest_release(client, "O/R")["assets"], [{"name": "x", "url": "u"}])


if __name__ == "__main__":
    unittest.main()
