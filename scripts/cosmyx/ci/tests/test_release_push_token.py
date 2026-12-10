"""The release pushes with UPSTREAM_SYNC_TOKEN (review I2, decision 0255).

The job token cannot push commits that change .github/workflows, and the
release branch and tag sit on DEV commits. `release.py` must push them with
the sync token, sent through the env only, and replace the job token the
checkout persisted for the host instead of sending both. The header test runs
`git ls-remote` against a local HTTP server that records the Authorization
headers it receives; nothing leaves the machine.
"""

from __future__ import annotations

import base64
import http.server
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))
sys.path.insert(0, str(TESTS_DIR.parent))

import release  # noqa: E402
import test_build_workflows as wf  # noqa: E402


def basic(token: str) -> str:
    return "basic " + base64.b64encode(f"x-access-token:{token}".encode("utf-8")).decode("ascii")


class PushEnvTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def set_origin(self, url: str) -> None:
        subprocess.run(["git", "remote", "add", "origin", url], cwd=self.root, check=True)

    def test_the_sync_token_replaces_the_persisted_header_of_the_host(self) -> None:
        self.set_origin("https://github.com/owner/repo.git")
        env = release.push_env(self.root, "origin", {"UPSTREAM_SYNC_TOKEN": "s3cret"})
        key = "http.https://github.com/.extraheader"
        self.assertEqual(env, {"GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": key, "GIT_CONFIG_VALUE_0": "",
                               "GIT_CONFIG_KEY_1": key,
                               "GIT_CONFIG_VALUE_1": f"AUTHORIZATION: {basic('s3cret')}"})

    def test_a_local_remote_gets_no_header(self) -> None:
        self.set_origin(str(self.root / "remote.git"))
        self.assertEqual(release.push_env(self.root, "origin", {"UPSTREAM_SYNC_TOKEN": "s3cret"}), {})

    def test_no_token_warns_and_keeps_the_job_token(self) -> None:
        self.set_origin("https://github.com/owner/repo.git")
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(release.push_env(self.root, "origin", {}), {})
        self.assertIn("::warning", out.getvalue())
        self.assertIn("UPSTREAM_SYNC_TOKEN is not set", out.getvalue())

    def test_only_the_sync_token_reaches_the_server(self) -> None:
        seen: list = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 (http.server API)
                seen.append(self.headers.get_all("Authorization") or [])
                self.send_response(404)
                self.end_headers()

            def log_message(self, *args) -> None:
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            host = f"http://127.0.0.1:{server.server_address[1]}"
            self.set_origin(f"{host}/owner/repo.git")
            # What actions/checkout persists: the job token for the host.
            subprocess.run(["git", "config", f"http.{host}/.extraheader", f"AUTHORIZATION: {basic('job')}"],
                           cwd=self.root, check=True)
            env = release.push_env(self.root, "origin", {"UPSTREAM_SYNC_TOKEN": "s3cret"})
            release.git(["ls-remote", "origin"], cwd=self.root, check=False, env=env)
        finally:
            server.shutdown()
            server.server_close()
        self.assertTrue(seen)
        for headers in seen:
            self.assertEqual(headers, [basic("s3cret")])


class WorkflowTokenTests(unittest.TestCase):
    def test_the_release_pushes_get_the_sync_token(self) -> None:
        for path, job, name in ((wf.RELEASE, "prepare", "Cut the release branch"),
                                (wf.BUILD, "plan", "Plan the release")):
            with self.subTest(name):
                step = wf.find(wf.load(path), job, name)
                self.assertEqual(step["env"]["UPSTREAM_SYNC_TOKEN"], "${{ secrets.UPSTREAM_SYNC_TOKEN }}")
                # Env only: the secret is never on the command line.
                self.assertNotIn("secrets.", step["run"])
                self.assertNotIn("UPSTREAM_SYNC_TOKEN", step["run"])


if __name__ == "__main__":
    unittest.main()
