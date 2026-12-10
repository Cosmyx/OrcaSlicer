"""Tests for scripts/cosmyx/ci/notify_github.py: the GitHub lookups of a notification."""

from __future__ import annotations

import http.client
import json
import os
import re
import ssl
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import build_plan  # noqa: E402
import notify_github as gh  # noqa: E402
from sync_lib import targets as sync_targets  # noqa: E402

try:
    import yaml
except ImportError:  # pragma: no cover - depends on the interpreter
    yaml = None

WORKFLOWS = CI_DIR.parents[2] / ".github" / "workflows"

API = "https://api.github.com"
REPO = "Cosmyx/OrcaSlicer"
ENV = {"GH_TOKEN": "ghs_" + "t" * 36, "GITHUB_REPOSITORY": REPO}


class FakeFetch:
    """Answers GET requests from a dict of URL -> (status, headers, body); records each call."""

    def __init__(self, answers: dict) -> None:
        self.answers = answers
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url, headers):
        self.calls.append((url, dict(headers)))
        answer = self.answers.get(url)
        if answer is None:
            return 404, {}, b""
        if isinstance(answer, BaseException):
            raise answer
        status, headers_out, body = answer
        if not isinstance(body, bytes):
            body = json.dumps(body).encode("utf-8")
        return status, headers_out, body


def api(answers: dict, env: dict | None = None) -> tuple[gh.GitHubApi, FakeFetch]:
    fetch = FakeFetch(answers)
    return gh.GitHubApi(ENV if env is None else env, fetch), fetch


class ClientTest(unittest.TestCase):
    def test_usable_needs_token_and_repository(self) -> None:
        self.assertTrue(gh.GitHubApi(ENV).usable)
        self.assertTrue(gh.GitHubApi({"GITHUB_TOKEN": "x" * 10, "GITHUB_REPOSITORY": REPO}).usable)
        self.assertFalse(gh.GitHubApi({"GITHUB_REPOSITORY": REPO}).usable)
        self.assertFalse(gh.GitHubApi({"GH_TOKEN": "  "}).usable)

    def test_token_goes_in_the_header_and_api_url_is_honoured(self) -> None:
        client, fetch = api({"https://ghe.invalid/api/v3/x": (200, {}, {"ok": 1})},
                            dict(ENV, GITHUB_API_URL="https://ghe.invalid/api/v3/"))
        self.assertEqual(client.get_json("/x"), {"ok": 1})
        self.assertEqual(fetch.calls[0][1]["Authorization"], f"Bearer {ENV['GH_TOKEN']}")

    def test_errors_become_lookup_failed(self) -> None:
        client, _ = api({f"{API}/a": (500, {}, b""), f"{API}/b": (200, {}, b"not json"),
                         f"{API}/c": OSError("down")})
        for path in ("a", "b", "c", "missing"):
            with self.subTest(path), self.assertRaises(gh.LookupFailed):
                client.get_json(path)

    def test_log_redirect_is_followed_without_the_token(self) -> None:
        storage = "https://storage.invalid/log?sig=1"
        client, fetch = api({f"{API}/repos/{REPO}/actions/jobs/7/logs": (302, {"Location": storage}, b""),
                             storage: (200, {}, b"line\n")})
        self.assertEqual(client.get_log(7), "line\n")
        self.assertEqual(fetch.calls[1][0], storage)
        self.assertNotIn("Authorization", fetch.calls[1][1])

    def test_log_redirect_to_plain_http_is_refused(self) -> None:
        client, fetch = api({f"{API}/repos/{REPO}/actions/jobs/7/logs": (302, {"location": "http://x.invalid/"}, b"")})
        with self.assertRaises(gh.LookupFailed):
            client.get_log(7)
        self.assertEqual(len(fetch.calls), 1)

    def test_real_client_never_follows_a_redirect_with_the_token(self) -> None:
        seen: list[str] = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                seen.append(self.headers.get("Authorization") or "")
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:1/elsewhere")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        client = gh.GitHubApi(dict(ENV, GITHUB_API_URL=f"http://127.0.0.1:{server.server_address[1]}"))
        with self.assertRaises(gh.LookupFailed):
            client.get_log(1)
        self.assertEqual(len(seen), 1)


class NetworkErrorTest(unittest.TestCase):
    def test_every_protocol_error_is_a_lookup_failure(self) -> None:
        errors = [http.client.IncompleteRead(b"", 5), http.client.RemoteDisconnected("gone"),
                  ssl.SSLError("bad record"), UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad"),
                  ConnectionResetError("reset")]
        for error in errors:
            with self.subTest(type(error).__name__):
                client, _ = api({f"{API}/x": error})
                with self.assertRaises(gh.LookupFailed):
                    client.get_json("x")

    def test_non_finite_numbers_and_deep_nesting_are_not_json(self) -> None:
        client, _ = api({f"{API}/nan": (200, {}, b'{"n": NaN}'), f"{API}/inf": (200, {}, b"[-Infinity]"),
                         f"{API}/deep": (200, {}, b"[" * 100000 + b"]" * 100000)})
        for path in ("nan", "inf", "deep"):
            with self.subTest(path), self.assertRaises(gh.LookupFailed):
                client.get_json(path)


class LogTailFetchTest(unittest.TestCase):
    """A job log is read from its end, and the cut is reported."""

    def serve(self, body: bytes, honour_range: bool) -> tuple[gh.GitHubApi, list[str]]:
        ranges: list[str] = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                wanted = self.headers.get("Range") or ""
                ranges.append(wanted)
                match = re.fullmatch(r"bytes=-(\d+)", wanted)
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

            def log_message(self, *args) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        return gh.GitHubApi(dict(ENV, GITHUB_API_URL=f"http://127.0.0.1:{server.server_address[1]}")), ranges

    def big_log(self) -> bytes:
        return b"compiling unit\n" * (gh.LOG_FETCH_BYTES // 10) + b"##[error]the real failure\n"

    def test_range_answer_gives_the_end_and_marks_the_cut(self) -> None:
        for honour in (True, False):
            with self.subTest(honour_range=honour):
                client, ranges = self.serve(self.big_log(), honour)
                log = client.get_log(3)
                self.assertEqual(ranges, [f"bytes=-{gh.LOG_FETCH_BYTES}"])
                self.assertTrue(log.cut)
                self.assertLessEqual(len(log), gh.LOG_FETCH_BYTES)
                self.assertTrue(log.startswith("compiling unit\n"))
                self.assertIn("the real failure", gh.log_tail(log))

    def test_short_log_is_whole_and_not_cut(self) -> None:
        for honour in (True, False):
            with self.subTest(honour_range=honour):
                client, _ = self.serve(b"one\n##[error]two\n", honour)
                log = client.get_log(3)
                self.assertEqual(log, "one\n##[error]two\n")
                self.assertFalse(log.cut)

    def test_fetch_that_returns_the_whole_log_is_cut_to_its_end(self) -> None:
        client, _ = api({f"{API}/repos/{REPO}/actions/jobs/7/logs": (200, {}, self.big_log())})
        log = client.get_log(7)
        self.assertTrue(log.cut)
        self.assertTrue(log.endswith("##[error]the real failure\n"))


class ShapeTest(unittest.TestCase):
    """Answers of the wrong shape degrade field by field to None."""

    def test_wrong_types_become_none(self) -> None:
        client, _ = api({
            f"{API}/repos/{REPO}/actions/runs/5": (200, {}, {
                "run_started_at": 5, "event": ["x"], "run_number": 1.5, "run_attempt": True,
                "actor": "alice", "triggering_actor": {"login": 7}}),
            f"{API}/repos/{REPO}/pulls/3": (200, {}, {"title": {"t": 1}, "user": "zoe", "head": ["x"]}),
            f"{API}/repos/{REPO}/actions/runs/5/artifacts?per_page=100&page=1": (200, {}, {"artifacts": [
                {"id": "1", "name": 3, "size_in_bytes": 1.5, "expires_at": None, "archive_download_url": 9}]}),
        })
        self.assertEqual(gh.run_info(client, "5"), dict.fromkeys(
            ("started_at", "event", "actor", "triggering_actor", "run_number", "run_attempt")))
        self.assertEqual(gh.pull_info(client, "3"), {"title": None, "author": None, "head": None})
        found, _ = gh.run_artifacts(client, "5", "https://github.com", 5)
        self.assertEqual(found, [dict.fromkeys(("name", "size_bytes", "expires_at", "url", "api_download_url"))])
        self.assertIsNone(gh.failed_step({"steps": "abc"}))
        self.assertIsNone(gh.failed_step({"steps": [{"name": 5, "conclusion": "failure"}]}))


def _require_yaml() -> None:
    if yaml is None:
        if os.environ.get("COSMYX_REQUIRE_YAML", "").strip() == "1":
            raise AssertionError("PyYAML is required (COSMYX_REQUIRE_YAML=1) but is not installed")
        raise unittest.SkipTest("PyYAML is not installed; the Linux tests job runs these with it")


def _expanded_names(job: dict) -> set[str]:
    """Every display name a workflow job can take, its matrix expanded."""
    template = job.get("name")
    expression = re.search(r"\$\{\{\s*matrix\.(\w+)\s*\}\}", template)
    if expression is None:
        return {template}
    matrix = (job.get("strategy") or {}).get("matrix")
    if isinstance(matrix, dict) and "needs.targets.outputs.names" in str(matrix[expression.group(1)]):
        # The sync matrix: one leg per target of the sync targets file.
        config = sync_targets.parse((WORKFLOWS.parents[1] / sync_targets.CONFIG_PATH).read_text(encoding="utf-8"))
        values = [target.branch for target in config.targets]
    elif isinstance(matrix, dict):
        values = matrix[expression.group(1)]
    else:
        family = re.search(r"needs\.plan\.outputs\.(\w+)_matrix", matrix).group(1)
        values = [leg[expression.group(1)] for leg in build_plan.LEGS[family]]
    return {template.replace(expression.group(0), str(value)) for value in values}


class JobNamesTest(unittest.TestCase):
    """Every job id of the Cosmyx workflows resolves to its GitHub display name."""

    def test_sync_names_come_from_the_targets_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(gh.sync_job_names(root), ())  # no file: no name, no failure
            config = root / sync_targets.CONFIG_PATH
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps({"schema": 1, "targets": [
                {"branch": "Next", "upstream_ref": "main", "replay": ["ci/x"], "previous": "Next-previous"},
                {"branch": "DEV", "upstream_ref": "v1", "replay": ["ci/y"], "previous": "DEV-previous"}]}),
                encoding="utf-8")
            self.assertEqual(gh.sync_job_names(root), ("Sync Next", "Sync DEV"))
            config.write_text("{", encoding="utf-8")
            self.assertEqual(gh.sync_job_names(root), ())
        tree = sync_targets.parse((WORKFLOWS.parents[1] / sync_targets.CONFIG_PATH).read_text(encoding="utf-8"))
        self.assertEqual(gh.JOB_NAMES["sync"], tuple(f"Sync {t.branch}" for t in tree.targets))

    def test_every_workflow_job_resolves_to_its_name(self) -> None:
        _require_yaml()
        for workflow in ("build.yml", "upstream-sync.yml", "dev.yml", "integration.yml", "release.yml"):
            jobs = yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))["jobs"]
            keys = list(jobs)
            for key, job in jobs.items():
                with self.subTest(workflow=workflow, job=key):
                    names = _expanded_names(job)
                    self.assertEqual(set(gh.JOB_NAMES.get(key, ())), names)
                    github_jobs = [{"id": n, "name": name} for n, name in enumerate(sorted(names))]
                    github_jobs += [{"id": 99, "name": f"{sorted(names)[0]} / Build OrcaSlicer"}]
                    matched = gh.match_jobs(keys, github_jobs)
                    self.assertEqual(matched[key], github_jobs)
                    self.assertTrue(all(not found for other, found in matched.items() if other != key))

    def test_unknown_names_and_keys_match_nothing(self) -> None:
        matched = gh.match_jobs(["targets", "nope"], [{"name": "Rebase"}, {"name": 5}, {}])
        self.assertEqual(matched, {"targets": [], "nope": []})

    def test_a_display_name_key_matches_only_that_job(self) -> None:
        jobs = [{"id": 1, "name": "Sync Upstream"}, {"id": 2, "name": "Sync DEV"}]
        self.assertEqual(gh.match_jobs(["Sync DEV"], jobs), {"Sync DEV": [jobs[1]]})


class CollectorTest(unittest.TestCase):
    def test_run_info(self) -> None:
        client, _ = api({f"{API}/repos/{REPO}/actions/runs/5": (200, {}, {
            "run_started_at": "2026-12-09T10:00:00Z", "event": "schedule", "run_number": 12, "run_attempt": 2,
            "actor": {"login": "alice"}, "triggering_actor": {"login": "bob"}})})
        self.assertEqual(gh.run_info(client, "5"), {
            "started_at": "2026-12-09T10:00:00Z", "event": "schedule", "actor": "alice",
            "triggering_actor": "bob", "run_number": 12, "run_attempt": 2})

    def test_failed_jobs_pages_and_filters(self) -> None:
        base = f"{API}/repos/{REPO}/actions/runs/5/attempts/1/jobs?per_page=100"
        page1 = [{"id": n, "name": f"j{n}", "conclusion": "success"} for n in range(99)]
        page1.append({"id": 99, "name": "Tests (ubuntu-latest)", "conclusion": "failure"})
        client, fetch = api({f"{base}&page=1": (200, {}, {"jobs": page1}),
                             f"{base}&page=2": (200, {}, {"jobs": [{"id": 100, "name": "Plan",
                                                                    "conclusion": "cancelled"}]})})
        self.assertEqual([j["id"] for j in gh.failed_jobs(client, "5", "1")], [99, 100])
        self.assertEqual(len(fetch.calls), 2)

    def test_failed_jobs_without_attempt_and_bad_answer(self) -> None:
        url = f"{API}/repos/{REPO}/actions/runs/5/jobs?per_page=100&page=1"
        client, _ = api({url: (200, {}, {"nope": 1})})
        with self.assertRaises(gh.LookupFailed):
            gh.failed_jobs(client, "5", "")

    def test_failed_step_prefers_failure_then_cancelled(self) -> None:
        steps = [{"name": "a", "conclusion": "success"}, {"name": "b", "conclusion": "cancelled"},
                 {"name": "c", "conclusion": "failure"}]
        self.assertEqual(gh.failed_step({"steps": steps}), "c")
        self.assertEqual(gh.failed_step({"steps": steps[:2]}), "b")
        self.assertIsNone(gh.failed_step({"steps": None}))

    def test_log_tail_strips_timestamps_colours_and_post_steps(self) -> None:
        lines = [f"2026-12-09T10:00:{n:02d}.1234567Z line {n}" for n in range(40)]
        lines += ["2026-12-09T10:01:00.0000000Z \x1b[31m##[error]Process completed with exit code 1.\x1b[0m",
                  "2026-12-09T10:01:01.0000000Z Post job cleanup.", "2026-12-09T10:01:02.0000000Z done"]
        tail = gh.log_tail("\ufeff" + "\r\n".join(lines))
        out = tail.split("\n")
        self.assertEqual(len(out), gh.LOG_TAIL_LINES)
        self.assertEqual(out[-1], "##[error]Process completed with exit code 1.")
        self.assertEqual(out[0], "line 11")
        self.assertNotIn("cleanup", tail)
        self.assertNotIn("\x1b", tail)

    def test_log_tail_bounds(self) -> None:
        tail = gh.log_tail("\n".join("x" * 5000 for _ in range(100)))
        self.assertLessEqual(len(tail), gh.LOG_TAIL_CHARS)
        self.assertTrue(all(len(line) <= gh.LOG_LINE_CHARS for line in tail.split("\n")))
        self.assertIsNone(gh.log_tail(""))
        self.assertEqual(gh.log_tail("a\x00b\x07c\n"), "abc")

    def test_match_jobs_by_workflow_job_key(self) -> None:
        jobs = [{"name": "Tests (windows-latest)"}, {"name": "App macOS arm64 / Build OrcaSlicer"},
                {"name": "App macOS universal / Build OrcaSlicer"}, {"name": "Checks linux"},
                {"name": "Deps Linux x64 / Build Deps"}, {"name": "Unrelated"}]
        matched = gh.match_jobs(["tests", "app-macos", "app-macos-universal", "checks-linux", "deps-linux"], jobs)
        self.assertEqual([j["name"] for j in matched["app-macos"]], ["App macOS arm64 / Build OrcaSlicer"])
        self.assertEqual([j["name"] for j in matched["app-macos-universal"]],
                         ["App macOS universal / Build OrcaSlicer"])
        self.assertEqual(len(matched["tests"]), 1)
        self.assertEqual(len(matched["checks-linux"]), 1)
        self.assertEqual(len(matched["deps-linux"]), 1)

    def test_build_jobs_are_found_when_release_yml_calls_build_yml(self) -> None:
        jobs = [{"name": "Release build / Plan"}, {"name": "Release build / Deps Linux x64 / Build Deps"},
                {"name": "Prepare the release branch"}]
        matched = gh.match_jobs(["plan", "deps-linux"], jobs)
        self.assertEqual([j["name"] for j in matched["plan"]], ["Release build / Plan"])
        self.assertEqual([j["name"] for j in matched["deps-linux"]], ["Release build / Deps Linux x64 / Build Deps"])
        # release.yml's own notify sees its two jobs, the build as a whole.
        matched = gh.match_jobs(["prepare", "build"], jobs)
        self.assertEqual(len(matched["build"]), 2)
        self.assertEqual([j["name"] for j in matched["prepare"]], ["Prepare the release branch"])

    def test_pull_info_and_base(self) -> None:
        client, fetch = api({
            f"{API}/repos/{REPO}/pulls/12": (200, {}, {"title": "Fix", "user": {"login": "zoe"},
                                                       "head": {"ref": "feat/x"}}),
            f"{API}/repos/{REPO}/pulls?state=open&head=Cosmyx%3Afeat%2Fx&per_page=1": (200, {}, [
                {"base": {"ref": "DEV"}}]),
            f"{API}/repos/{REPO}/pulls?state=open&head=Cosmyx%3Alonely&per_page=1": (200, {}, []),
        })
        self.assertEqual(gh.pull_info(client, "12"), {"title": "Fix", "author": "zoe", "head": "feat/x"})
        self.assertEqual(gh.pull_base_of(client, "feat/x"), "DEV")
        self.assertIsNone(gh.pull_base_of(client, "lonely"))
        with self.assertRaises(gh.LookupFailed):
            gh.pull_info(client, "13")

    def test_run_artifacts(self) -> None:
        url = f"{API}/repos/{REPO}/actions/runs/5/artifacts?per_page=100&page=1"
        client, _ = api({url: (200, {}, {"artifacts": [
            {"id": 2, "name": "B", "size_in_bytes": 10, "expires_at": "2026-12-16T00:00:00Z",
             "created_at": "2026-12-09T11:00:00Z", "archive_download_url": "https://api/2/zip", "expired": False},
            {"id": 1, "name": "A", "size_in_bytes": 5, "expires_at": "2026-12-16T00:00:00Z",
             "created_at": "2026-12-09T10:00:00Z", "archive_download_url": "https://api/1/zip", "expired": False},
            {"id": 3, "name": "old", "expired": True},
        ]})})
        found, cut = gh.run_artifacts(client, "5", "https://github.com/", 1)
        self.assertTrue(cut)
        self.assertEqual(found, [{"name": "A", "size_bytes": 5, "expires_at": "2026-12-16T00:00:00Z",
                                  "url": f"https://github.com/{REPO}/actions/runs/5/artifacts/1",
                                  "api_download_url": "https://api/1/zip"}])
        self.assertEqual(len(gh.run_artifacts(client, "5", "https://github.com", 50)[0]), 2)


if __name__ == "__main__":
    unittest.main()
