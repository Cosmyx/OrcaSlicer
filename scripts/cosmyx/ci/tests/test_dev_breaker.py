"""Breaker tests for the manual rebuild of DEV (.github/workflows/dev.yml, dev.py, sync.py --manual).

Each test describes behaviour the Cosmyx DEV workflow promises (wiki/cosmyx-ci/upstream-sync.md,
"Cosmyx DEV"; wiki/cosmyx-ci/notify.md; decision 0254) and runs the job's steps the way dev.yml calls
them, on throwaway local repositories with a mocked GitHub.
"""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path
from typing import Dict
from unittest import mock

from test_dev import BUILT, LOCAL_TWIN, DevCase
from test_sync_support import CI_DIR
from test_sync_twins import TWIN

sys.path.insert(0, str(CI_DIR))

import dev  # noqa: E402
import sync  # noqa: E402

REPO_ROOT = CI_DIR.parents[2]
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
REPO = "Owner/Repo"


def _concurrency_group(path: Path) -> str:
    """The workflow-level concurrency group of a workflow file (top-level `concurrency:` block)."""
    text = path.read_text(encoding="utf-8")
    match = re.search(r"^concurrency:\s*\n\s+group:\s*(\S+)", text, re.MULTILINE)
    assert match is not None, f"{path.name} has no workflow-level concurrency group"
    return match.group(1)


class DevJobCase(DevCase):
    def setUp(self) -> None:
        super().setUp()
        self.fake = mock.Mock()
        self.fake.open_pulls.side_effect = lambda base: []

    def full_job(self, dry_run: bool = False) -> Dict[str, dict]:
        """The job's steps as dev.yml runs them, the pull request test included (fresh runner each time)."""
        steps = self.job(dry_run=dry_run)
        if steps["regenerate"]["outcome"] != "success":
            return steps
        flag = ["--dry-run"] if dry_run else []
        config = steps["regenerate"]["outputs"].get("config")
        self.outputs_file.write_text("", encoding="utf-8")
        with mock.patch.object(sync, "make_github", return_value=self.fake):
            code = self.call(sync.main, [
                "branches", "--target", "DEV", "--config", config or str(self.config), "--origin", str(self.origin),
                "--repo", REPO, "--base-ref", BUILT, *flag])
        steps["branches"] = {"outcome": "success" if code == 0 else "failure", "outputs": self.outputs()}
        return steps

    def fresh_runner(self) -> None:
        """A new dispatch runs on a new runner: nothing the previous run kept locally survives."""
        for ref in (BUILT, f"refs/heads/{LOCAL_TWIN}"):
            self.run_git(["update-ref", "-d", ref], cwd=self.work, check=False)


class UnchangedDispatchTest(DevJobCase):
    def test_a_dispatch_with_nothing_new_tests_the_pull_requests_and_reports_success(self) -> None:
        # Expected (upstream-sync.md, Cosmyx DEV): `regenerate` keeps the computed DEV locally as
        # refs/cosmyx/dev/built and `branches` tests the open pull requests against it. A second
        # dispatch with no new input (DEV already built from these inputs) must still do that and
        # notify sync-done "Nothing moved"; the regeneration's early return skips --keep-local, so
        # the pull request test finds no refs/cosmyx/dev/built and the run fails.
        self.ci_commit({"wiki/cosmyx-ci/upstream-sync.md": "# Sync\n\nMore.\n"})
        self.checkout(TWIN)
        first = self.full_job()
        self.assertEqual(first["branches"]["outcome"], "success", first)
        self.fresh_runner()
        second = self.full_job()
        self.assertEqual(second["regenerate"]["outputs"].get("pushed"), "false")
        self.assertEqual(second["branches"]["outcome"], "success", self.stdout)
        out = self.outcome(second)
        self.assertEqual((out["problem"], out["outcome"]), ("sync-done", "success"), out["summary"])


class LeaseNotificationTest(DevJobCase):
    def test_a_refused_twin_lease_does_not_report_a_stale_twin_tip(self) -> None:
        # Expected (notify.md, context): `twin_sha` is "the twin CI branch's tip on the fork once the
        # run ended", and an unknown value is null, never a guessed one. When someone pushes the twin
        # during the run, `land` is refused by its lease and nothing moves; the notification must not
        # name the tip read at the start of the run, which is no longer the fork's.
        self.ci_commit({"wiki/cosmyx-ci/upstream-sync.md": "# Sync\n\nMore.\n"})
        self.checkout(TWIN)
        real_land = dev.cmd_land
        moved: Dict[str, str] = {}

        def someone_pushes_first(args):
            moved["sha"] = self.adapt({"wiki/cosmyx-ci/build.md": "# Build\n"})
            self.push(self.origin, moved["sha"], TWIN)
            return real_land(args)

        with mock.patch.dict(dev.COMMANDS, {"land": someone_pushes_first}):
            steps = self.job()
        self.assertEqual(steps["land"]["outcome"], "failure")
        self.assertEqual(self.tip(self.origin, TWIN), moved["sha"])
        context = json.loads(self.outcome(steps)["context"])
        self.assertIn(context["twin_sha"], (None, moved["sha"]),
                      "twin_sha names the twin's old tip although the fork's twin moved during the run")


class ConcurrencyTest(unittest.TestCase):
    def test_a_scheduled_sync_can_never_cancel_a_queued_dev_dispatch(self) -> None:
        # GitHub keeps at most one running and one pending run per concurrency group: a newly queued
        # run cancels the pending one before it starts, so it sends no notification. With one shared
        # group, a Cosmyx DEV dispatch waiting behind a running sync is silently dropped as soon as the
        # next scheduled (or dispatched) sync queues. Expected (decision 0253: every run notifies; the
        # brief: no skipped DEV job): a scheduled sync never cancels a queued DEV rebuild.
        dev_group = _concurrency_group(WORKFLOWS / "dev.yml")
        sync_group = _concurrency_group(WORKFLOWS / "upstream-sync.yml")
        self.assertNotEqual(dev_group, sync_group,
                            "Cosmyx DEV shares the sync's concurrency group: a queued dispatch is cancelled "
                            "without notification when the next sync queues")


if __name__ == "__main__":
    unittest.main()
