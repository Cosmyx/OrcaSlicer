"""Tests for the notification each sync target sends at the end of every run (sync.py outcome)."""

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


def steps(detect="success", regenerate="success", branches="success", releases="success", twin="success",
          guard="success", **outputs) -> dict:
    """toJSON(steps) of a target job; keyword outputs go to the step named before the double underscore."""
    ran = {"detect": detect, "regenerate": regenerate, "branches": branches, "releases": releases, "twin": twin,
           "guard": guard}
    result = {step: {"outcome": res, "conclusion": res, "outputs": {}} for step, res in ran.items()}
    result["detect"]["outputs"] = {"upstream_sha": UP, "dev_sha": OLD, "upstream_ref": "v2.5.3"}
    for key, value in outputs.items():
        step, name = key.split("__", 1)
        result[step]["outputs"][name] = value
    return result


def decide(data: dict, dry_run: bool = False, link: str = RUN, target: str = "DEV", ref: str = "v2.5.3") -> dict:
    return outcome.decide(data, dry_run, link, target, ref)


class DecideTest(unittest.TestCase):
    def test_target_changed(self) -> None:
        got = decide(steps(regenerate__dev_sha=NEW, regenerate__old_sha=OLD, regenerate__pushed="true",
                           branches__clean="[140]", guard__other_changed='[".github/x.yml"]',
                           guard__copied_changed="[]"))
        self.assertEqual((got["problem"], got["outcome"], got["skip"]), ("sync-done", "success", False))
        self.assertEqual(got["items"], [])
        self.assertEqual(got["context"], {
            "parent_branch": "v2.5.3", "target": "DEV", "upstream_ref": "v2.5.3", "dry_run": False,
            "upstream_sha": UP, "dev_sha": NEW, "previous_dev_sha": OLD, "dev_changed": True, "rebased_prs": [],
            "guard_other_changed": [".github/x.yml"]})
        self.assertEqual(got["summary"], "DEV regenerated: bbbbbbbbbb -> cccccccccc (upstream v2.5.3 aaaaaaaaaa)")

    def test_nothing_moved_names_the_target(self) -> None:
        got = decide(steps(regenerate="skipped", branches="skipped"), target="Upstream", ref="main")
        self.assertEqual((got["problem"], got["outcome"]), ("sync-done", "success"))
        context = got["context"]
        self.assertEqual((context["target"], context["upstream_ref"]), ("Upstream", "main"))
        self.assertIs(context["dev_changed"], False)
        self.assertEqual((context["dev_sha"], context["previous_dev_sha"]), (OLD, OLD))
        self.assertEqual(context["rebased_prs"], [])
        self.assertTrue(got["summary"].startswith("Nothing moved: Upstream unchanged"))

    def test_dry_run_is_reported_not_filtered(self) -> None:
        got = decide(steps(regenerate__dev_sha=NEW, regenerate__old_sha=OLD, regenerate__pushed="false"), True)
        self.assertEqual(got["problem"], "sync-done")
        self.assertIs(got["context"]["dry_run"], True)
        self.assertIs(got["context"]["dev_changed"], False)
        self.assertTrue(got["summary"].startswith("Dry run: DEV computed at cccccccccc"))

    def test_regeneration_failure_sends_its_problem_and_the_target_job(self) -> None:
        got = decide(steps(regenerate="failure", branches="skipped", regenerate__problem="sync-safety-refused",
                           regenerate__notify_summary="DEV regeneration failed: x"))
        self.assertEqual((got["problem"], got["outcome"], got["skip"]), ("sync-safety-refused", "failure", False))
        self.assertEqual(got["items"], [{"kind": "job", "id": "Sync DEV: failure", "url": RUN}])
        self.assertEqual(got["summary"], "DEV: DEV regeneration failed: x Steps: detect success, regenerate failure, "
                                         "branches skipped, releases success, twin success, guard success.")
        self.assertIsNone(got["context"]["dev_changed"])

    def test_a_failed_twin_check_sends_twin_behind_as_a_failure(self) -> None:
        got = decide(steps(twin="failure", twin__behind="false", twin__problem="twin-behind",
                           twin__notify_summary="Could not compare ci/cosmyx-2.5.3 with ci/cosmyx: merge."))
        self.assertEqual((got["problem"], got["outcome"], got["skip"]), ("twin-behind", "failure", False))
        self.assertEqual(got["items"], [{"kind": "job", "id": "Sync DEV: failure", "url": RUN}])
        self.assertTrue(got["summary"].startswith("DEV: Could not compare ci/cosmyx-2.5.3 with ci/cosmyx: merge. "))
        self.assertIn("twin failure", got["summary"])
        # The regeneration's own problem comes first in run order.
        both = decide(steps(regenerate="failure", twin="failure", regenerate__problem="sync-safety-refused",
                            twin__problem="twin-behind"))
        self.assertEqual(both["problem"], "sync-safety-refused")

    def test_cancelled_only_is_cancelled(self) -> None:
        got = decide(steps(branches="cancelled"), link="")
        self.assertEqual((got["problem"], got["outcome"]), ("sync-replay-failed", "cancelled"))
        self.assertEqual(got["items"], [{"kind": "job", "id": "Sync DEV: cancelled"}])

    def test_releases_failure_is_a_sync_failure(self) -> None:
        got = decide(steps(releases="failure"))
        self.assertEqual((got["problem"], got["outcome"]), ("sync-replay-failed", "failure"))

    def test_guard_red_alone_is_left_to_the_guard(self) -> None:
        got = decide(steps(guard="failure", guard__copied_changed='[".github/workflows/x.yml"]'))
        self.assertTrue(got["skip"])
        both = decide(steps(guard="failure", detect="failure", guard__copied_changed='[".github/workflows/x.yml"]'))
        self.assertFalse(both["skip"])
        self.assertEqual([i["id"] for i in both["items"]], ["Sync DEV: failure"])
        # A guard that failed before comparing anything is a sync failure.
        broken = decide(steps(guard="failure"))
        self.assertEqual((broken["skip"], broken["problem"]), (False, "sync-replay-failed"))

    def test_garbage_outputs_are_null(self) -> None:
        got = decide({"detect": {"outcome": "failure"}, "guard": None, "branches": "x"}, ref="")
        context = got["context"]
        self.assertIsNone(context["parent_branch"])
        self.assertIsNone(context["upstream_ref"])
        self.assertIsNone(context["upstream_sha"])
        bad = decide(steps(guard__other_changed="[1, \"a\"]", detect__dev_sha=5))
        self.assertEqual(bad["context"]["guard_other_changed"], ["a"])

    def test_upstream_sha_is_the_commit_regenerate_built_on(self) -> None:
        # A run that moves the target to a new tag: regenerate built on NEW, detect read the old tag's UP.
        got = decide(steps(regenerate__pushed="true", regenerate__dev_sha=NEW, regenerate__old_sha=OLD,
                           regenerate__upstream_ref="v2.5.4", regenerate__upstream_sha=NEW), ref="v2.5.4")
        self.assertEqual((got["context"]["upstream_ref"], got["context"]["upstream_sha"]), ("v2.5.4", NEW))
        self.assertIn(f"(upstream v2.5.4 {NEW[:10]})", got["summary"])

    def test_upstream_sha_falls_back_to_detect_when_regenerate_was_skipped(self) -> None:
        got = decide(steps(regenerate="skipped"))
        self.assertEqual(got["context"]["upstream_sha"], UP)

    def test_job_name_matches_the_workflow(self) -> None:
        text = (CI_DIR.parents[2] / ".github" / "workflows" / "upstream-sync.yml").read_text(encoding="utf-8")
        self.assertIn("name: Sync ${{ matrix.target }}", text)
        self.assertEqual(outcome.job_name("DEV"), "Sync DEV")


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
        os.environ.pop("STEPS_JSON", None)

    def run_cli(self, *argv: str) -> int:
        with redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            return sync.main(["outcome", *argv])

    def outputs(self) -> dict:
        return dict(line.split("=", 1) for line in self.output.read_text(encoding="utf-8").splitlines())

    def test_outputs_for_the_notify_action(self) -> None:
        os.environ["STEPS_JSON"] = json.dumps(steps(regenerate="failure", branches="skipped"))
        self.assertEqual(self.run_cli("--target", "DEV", "--upstream-ref", "v2.5.3", "--dry-run"), 0)
        out = self.outputs()
        self.assertEqual(set(out), {"skip", "problem", "outcome", "summary", "items", "context"})
        self.assertEqual(json.loads(out["items"])[0]["url"], RUN)
        context = json.loads(out["context"])
        self.assertIs(context["dry_run"], True)
        self.assertEqual((context["target"], context["upstream_ref"]), ("DEV", "v2.5.3"))

    def test_bad_steps_is_a_usage_error(self) -> None:
        for bad in ("{", "[]"):
            with self.subTest(bad):
                self.assertEqual(self.run_cli("--target", "DEV", "--steps-json", bad), 2)

    def test_target_is_required(self) -> None:
        self.assertEqual(self.run_cli("--steps-json", "{}"), 2)


if __name__ == "__main__":
    unittest.main()
