"""Tests for the notification the upstream sync sends at the end of every run (sync.py outcome)."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import sync  # noqa: E402
from sync_lib import outcome  # noqa: E402

UP, OLD, NEW = "a" * 40, "b" * 40, "c" * 40
RUN = "https://github.com/Cosmyx/OrcaSlicer/actions/runs/9"


def needs(detect="success", regenerate="success", branches="success", guard="success", **outputs) -> dict:
    """toJSON(needs) of the notify job; keyword outputs go to the job named before the double underscore."""
    jobs = {"detect": detect, "regenerate": regenerate, "branches": branches, "guard": guard}
    result = {job: {"result": res, "outputs": {}} for job, res in jobs.items()}
    result["detect"]["outputs"] = {"upstream_sha": UP, "dev_sha": OLD, "upstream_branch": "main"}
    for key, value in outputs.items():
        job, name = key.split("__", 1)
        result[job]["outputs"][name] = value
    return result


class DecideTest(unittest.TestCase):
    def test_dev_changed(self) -> None:
        got = outcome.decide(needs(regenerate__dev_sha=NEW, regenerate__old_sha=OLD, regenerate__pushed="true",
                                   branches__rebased="[140]", guard__other_changed='[".github/x.yml"]',
                                   guard__copied_changed="[]"), False, RUN, "main")
        self.assertEqual((got["problem"], got["outcome"], got["skip"]), ("sync-done", "success", False))
        self.assertEqual(got["items"], [])
        self.assertEqual(got["context"], {
            "parent_branch": "main", "dry_run": False, "upstream_sha": UP, "dev_sha": NEW,
            "previous_dev_sha": OLD, "dev_changed": True, "rebased_prs": [140],
            "guard_other_changed": [".github/x.yml"]})
        self.assertIn("DEV regenerated: bbbbbbbbbb -> cccccccccc", got["summary"])
        self.assertIn("1 pull request(s) rebased", got["summary"])

    def test_nothing_moved(self) -> None:
        got = outcome.decide(needs(regenerate="skipped", branches="skipped"), False, RUN, "main")
        self.assertEqual((got["problem"], got["outcome"]), ("sync-done", "success"))
        context = got["context"]
        self.assertIs(context["dev_changed"], False)
        self.assertEqual((context["dev_sha"], context["previous_dev_sha"]), (OLD, OLD))
        self.assertIsNone(context["rebased_prs"])
        self.assertTrue(got["summary"].startswith("Nothing moved: DEV unchanged"))

    def test_dry_run_is_reported_not_filtered(self) -> None:
        got = outcome.decide(needs(regenerate__dev_sha=NEW, regenerate__old_sha=OLD, regenerate__pushed="false"),
                             True, RUN, "main")
        self.assertEqual(got["problem"], "sync-done")
        self.assertIs(got["context"]["dry_run"], True)
        self.assertIs(got["context"]["dev_changed"], False)
        self.assertTrue(got["summary"].startswith("Dry run: DEV computed at cccccccccc"))

    def test_regeneration_failure_sends_its_problem_and_the_failed_jobs(self) -> None:
        got = outcome.decide(needs(regenerate="failure", branches="skipped", regenerate__problem="sync-safety-refused",
                                   regenerate__notify_summary="DEV regeneration failed: x"), False, RUN, "main")
        self.assertEqual((got["problem"], got["outcome"], got["skip"]), ("sync-safety-refused", "failure", False))
        self.assertEqual(got["items"], [{"kind": "job", "id": "regenerate: failure", "url": RUN}])
        self.assertEqual(got["summary"], "DEV regeneration failed: x Jobs: detect success, regenerate failure, "
                                         "branches skipped, guard success.")
        self.assertIsNone(got["context"]["dev_changed"])

    def test_cancelled_only_is_cancelled(self) -> None:
        got = outcome.decide(needs(branches="cancelled"), False, "", "main")
        self.assertEqual((got["problem"], got["outcome"]), ("sync-replay-failed", "cancelled"))
        self.assertEqual(got["items"], [{"kind": "job", "id": "branches: cancelled"}])

    def test_guard_red_alone_is_left_to_the_guard(self) -> None:
        got = outcome.decide(needs(guard="failure", guard__copied_changed='[".github/workflows/x.yml"]'),
                             False, RUN, "main")
        self.assertTrue(got["skip"])
        both = outcome.decide(needs(guard="failure", detect="failure",
                                    guard__copied_changed='[".github/workflows/x.yml"]'), False, RUN, "main")
        self.assertFalse(both["skip"])
        self.assertEqual([i["id"] for i in both["items"]], ["detect: failure"])
        # A guard that failed before comparing anything is a sync failure.
        broken = outcome.decide(needs(guard="failure"), False, RUN, "main")
        self.assertEqual((broken["skip"], broken["problem"]), (False, "sync-replay-failed"))

    def test_garbage_outputs_are_null(self) -> None:
        got = outcome.decide({"detect": {"result": "failure"}, "guard": None}, False, RUN, "")
        context = got["context"]
        self.assertIsNone(context["parent_branch"])
        self.assertIsNone(context["upstream_sha"])
        bad = outcome.decide(needs(branches__rebased="{", guard__other_changed="[1, \"a\"]"), False, RUN, "main")
        self.assertIsNone(bad["context"]["rebased_prs"])
        self.assertEqual(bad["context"]["guard_other_changed"], ["a"])


class CommandTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.output = Path(tmp.name) / "out.txt"
        env = {"GITHUB_OUTPUT": str(self.output), "GITHUB_STEP_SUMMARY": str(Path(tmp.name) / "s.md"),
               "GITHUB_REPOSITORY": "Cosmyx/OrcaSlicer", "GITHUB_RUN_ID": "9", "GITHUB_SERVER_URL": "https://github.com"}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("NEEDS_JSON", None)

    def run_cli(self, *argv: str) -> int:
        with redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            return sync.main(["outcome", *argv])

    def outputs(self) -> dict:
        return dict(line.split("=", 1) for line in self.output.read_text(encoding="utf-8").splitlines())

    def test_outputs_for_the_notify_action(self) -> None:
        os.environ["NEEDS_JSON"] = json.dumps(needs(regenerate="failure", branches="skipped"))
        self.assertEqual(self.run_cli("--dry-run"), 0)
        out = self.outputs()
        self.assertEqual(set(out), {"skip", "problem", "outcome", "summary", "items", "context"})
        self.assertEqual(json.loads(out["items"])[0]["url"], RUN)
        self.assertIs(json.loads(out["context"])["dry_run"], True)

    def test_bad_needs_is_a_usage_error(self) -> None:
        for bad in ("{", "[]"):
            with self.subTest(bad):
                self.assertEqual(self.run_cli("--needs-json", bad), 2)


if __name__ == "__main__":
    unittest.main()
