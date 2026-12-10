"""Tests for sync.py releases: a newer stable upstream release than a pinned tag is notified."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import List, Optional
from unittest import mock

from test_sync_support import targets_json

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import sync  # noqa: E402
from common import CosmyxCIError  # noqa: E402
from sync_lib.github import Release  # noqa: E402


def release(tag: str, prerelease: bool = False, draft: bool = False) -> Release:
    return Release(tag, f"https://github.com/OrcaSlicer/OrcaSlicer/releases/tag/{tag}", f"OrcaSlicer {tag}",
                   "2026-12-01T10:00:00Z", prerelease, draft)


class FakeGitHub:
    """Upstream releases only: the command touches nothing else on GitHub."""

    def __init__(self, releases: List[Release]) -> None:
        self._releases = releases
        self.fail_list = False
        self.release_repo: Optional[str] = None

    def releases(self, repo: str) -> List[Release]:
        if self.fail_list:
            raise CosmyxCIError("HTTP 502")
        self.release_repo = repo
        return list(self._releases)


class ReleasesCommandTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.output = self.tmp / "out.txt"
        self.summary = self.tmp / "summary.md"
        env = {"GITHUB_OUTPUT": str(self.output), "GITHUB_STEP_SUMMARY": str(self.summary),
               "GITHUB_REPOSITORY": "Cosmyx/OrcaSlicer", "GITHUB_RUN_ID": "9", "GITHUB_SERVER_URL": "https://github.com",
               "RUNNER_TEMP": str(self.tmp)}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cli(self, fake: FakeGitHub, upstream_ref: str = "v2.5.3", *extra: str) -> int:
        config = self.tmp / "sync-targets.json"
        config.write_text(targets_json(("ci/cosmyx-dev",), upstream_ref=upstream_ref), encoding="utf-8")
        self.output.write_text("", encoding="utf-8")
        with mock.patch.object(sync, "make_github", return_value=fake), redirect_stdout(io.StringIO()) as out:
            code = sync.main(["releases", "--config", str(config), "--target", "DEV", *extra])
        self.stdout = out.getvalue()
        return code

    def outputs(self) -> dict:
        result = {}
        for line in self.output.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                name, value = line.split("=", 1)
                result[name] = value
        return result

    def notify_items(self) -> list:
        """The items handed to the notify action, read from the file the output names."""
        return json.loads(Path(self.outputs()["notify_items_file"]).read_text(encoding="utf-8"))

    def test_newer_release_is_notified(self) -> None:
        fake = FakeGitHub([release("v2.6.0", prerelease=True), release("v2.5.4"), release("v2.5.3")])
        self.assertEqual(self.run_cli(fake), 0, self.stdout)
        out = self.outputs()
        self.assertEqual(out["new_release"], "true")
        self.assertEqual(self.notify_items(), [{
            "kind": "release", "id": "v2.5.4", "url": "https://github.com/OrcaSlicer/OrcaSlicer/releases/tag/v2.5.4",
            "details": {"name": "OrcaSlicer v2.5.4", "published_at": "2026-12-01T10:00:00Z"}}])
        self.assertIn("v2.5.4", out["notify_summary"])
        self.assertEqual(fake.release_repo, "OrcaSlicer/OrcaSlicer")
        self.assertIn(".github/cosmyx/sync-targets.json", self.summary.read_text(encoding="utf-8"))

    def test_same_release_is_notified_on_every_run(self) -> None:
        """No durable marker: the receiver deduplicates on the tag (decision 0254)."""
        fake = FakeGitHub([release("v2.5.4")])
        for _ in range(2):
            self.assertEqual(self.run_cli(fake), 0)
            self.assertEqual(self.outputs()["new_release"], "true")

    def test_no_newer_release_notifies_nothing(self) -> None:
        self.assertEqual(self.run_cli(FakeGitHub([release("v2.5.4")]), "v2.5.4"), 0)
        self.assertEqual(self.outputs()["new_release"], "false")
        self.assertNotIn("notify_items_file", self.outputs())

    def test_branch_target_is_not_checked(self) -> None:
        fake = FakeGitHub([release("v9.0.0")])
        self.assertEqual(self.run_cli(fake, "main"), 0)
        self.assertEqual(self.outputs()["new_release"], "false")
        self.assertIsNone(fake.release_repo)

    def test_listing_failure_never_fails_the_run(self) -> None:
        fake = FakeGitHub([])
        fake.fail_list = True
        self.assertEqual(self.run_cli(fake), 0)
        self.assertEqual(self.outputs()["new_release"], "false")
        self.assertIn("::warning::", self.stdout)

    def test_upstream_ref_option_wins_over_the_targets_file(self) -> None:
        # The run that moved DEV to v2.5.4: the running targets file still names v2.5.3.
        fake = FakeGitHub([release("v2.5.4"), release("v2.5.3")])
        self.assertEqual(self.run_cli(fake, "v2.5.3", "--upstream-ref", "v2.5.4"), 0, self.stdout)
        self.assertEqual(self.outputs()["new_release"], "false")
        fake = FakeGitHub([release("v2.5.5"), release("v2.5.4")])
        self.assertEqual(self.run_cli(fake, "v2.5.3", "--upstream-ref", "v2.5.4"), 0, self.stdout)
        self.assertEqual(self.outputs()["notify_summary"], "Upstream release v2.5.5 is available; DEV stays on v2.5.4")

    def test_empty_upstream_ref_option_reads_the_targets_file(self) -> None:
        fake = FakeGitHub([release("v2.5.4")])
        self.assertEqual(self.run_cli(fake, "v2.5.3", "--upstream-ref", ""), 0, self.stdout)
        self.assertEqual(self.outputs()["new_release"], "true")

    def test_upstream_repo_option(self) -> None:
        fake = FakeGitHub([release("v2.5.4")])
        self.assertEqual(self.run_cli(fake, "v2.5.3", "--upstream-repo", "Some/Fork"), 0)
        self.assertEqual(fake.release_repo, "Some/Fork")


if __name__ == "__main__":
    unittest.main()
