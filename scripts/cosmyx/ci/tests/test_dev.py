"""Tests for the manual rebuild of DEV (dev.py, sync.py regenerate --manual), on throwaway local repositories.

Each test runs the steps of .github/workflows/dev.yml in their order, the way
the job calls them: inputs, twin rebuild, land, regenerate, outcome.
"""

from __future__ import annotations

import io
import json
import re
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Dict, Optional
from unittest import mock

from test_sync_support import CI_DIR
from test_sync_twins import CONFIG_TEXT, TWIN, TwinCase

sys.path.insert(0, str(CI_DIR))

import dev  # noqa: E402
import sync  # noqa: E402
import twin  # noqa: E402
from sync_lib import outcome as outcome_lib  # noqa: E402

BUILT = "refs/cosmyx/dev/built"
LOCAL_TWIN = "cosmyx-dev/twin"


class DevCase(TwinCase):
    def setUp(self) -> None:
        super().setUp()
        # The twin exists on the fork, rebuilt once from ci/cosmyx.
        with redirect_stdout(io.StringIO()):
            self.assertEqual(twin.main(["rebuild", TWIN, "--config", str(self.config)]), 0)
        self.twin1 = self.local(TWIN)
        self.push(self.origin, self.twin1, TWIN)

    def call(self, main, args) -> int:
        with redirect_stdout(io.StringIO()) as out:
            code = main(args)
        self.stdout = out.getvalue()
        return code

    def remotes(self):
        return ["--origin", str(self.origin)]

    def inputs(self, *args: str) -> int:
        return self.call(dev.main, ["inputs", "--target", "DEV", "--config", str(self.config), *self.remotes(),
                                    "--upstream", str(self.upstream), *args])

    def job(self, dry_run: bool = False, inputs=()) -> Dict[str, dict]:
        """Run the job's steps in order, as dev.yml gates them; {step id: {outcome, outputs}}."""
        steps: Dict[str, dict] = {"publisher": {"outcome": "success", "outputs": {}}}
        flag = ["--dry-run"] if dry_run else []

        def step(name: str, run, condition: bool = True) -> None:
            if not condition:
                steps[name] = {"outcome": "skipped", "outputs": {}}
                return
            self.outputs_file.write_text("", encoding="utf-8")
            code = run()
            steps[name] = {"outcome": "success" if code == 0 else "failure", "outputs": self.outputs()}

        def ok(name: str) -> bool:
            return steps[name]["outcome"] == "success"

        step("inputs", lambda: self.inputs(*inputs))
        got = steps["inputs"]["outputs"]
        step("twin", lambda: self.call(twin.main, [
            "rebuild", got["twin"], "--config", str(self.config), "--source-ref", got["ci_sha"],
            "--twin-ref", got["twin_sha"], "--upstream", got["upstream_sha"], "--into", LOCAL_TWIN]),
            ok("inputs"))
        step("land", lambda: self.call(dev.main, [
            "land", "--twin", got["twin"], "--old", got["twin_sha"], "--new", steps["twin"]["outputs"]["tip"],
            *self.remotes(), *flag]), ok("twin"))
        step("regenerate", lambda: self.call(sync.main, [
            "regenerate", "--target", "DEV", "--manual", "--upstream-ref", got["upstream_ref"],
            "--replay-ref", f"{got['twin']}=refs/heads/{LOCAL_TWIN}", "--keep-local", BUILT,
            "--config", str(self.config), *self.remotes(), "--upstream", str(self.upstream), *flag]), ok("land"))
        for name in ("guard", "branches"):
            steps[name] = {"outcome": "skipped", "outputs": {}}
        return steps

    def outcome(self, steps: dict, dry_run: bool = False) -> Dict[str, str]:
        self.outputs_file.write_text("", encoding="utf-8")
        args = ["outcome", "--target", "DEV", "--steps-json", json.dumps(steps)] + (["--dry-run"] if dry_run else [])
        self.assertEqual(self.call(dev.main, args), 0)
        out = self.outputs()
        # The notify action reads the items and the summary from the files these outputs name.
        self.assertNotIn("items", out)
        out["items"] = Path(out["notify_items_file"]).read_text(encoding="utf-8")
        out["summary"] = Path(out["notify_summary_file"]).read_text(encoding="utf-8")
        return out


class InputsTest(DevCase):
    def test_defaults_resolve_from_the_source_tip(self) -> None:
        self.assertEqual(self.inputs(), 0, self.stdout)
        out = self.outputs()
        self.assertEqual((out["target"], out["upstream_ref"], out["upstream_sha"]), ("DEV", "v1.0", self.up1))
        self.assertEqual((out["source"], out["ci_sha"]), ("ci/cosmyx", self.ci1))
        self.assertEqual((out["twin"], out["twin_sha"]), (TWIN, self.twin1))
        for ref, sha in ((dev.SOURCE_REF, self.ci1), (dev.TWIN_REF, self.twin1)):
            self.assertEqual(self.local(ref), sha)
        self.assertEqual(self.local(f"{dev.UPSTREAM_REF}^{{commit}}"), self.up1)

    def test_explicit_ci_ref_and_upstream_sha(self) -> None:
        ci2 = self.ci_commit({"wiki/cosmyx-ci/upstream-sync.md": "# Sync\n\nMore.\n"})
        self.checkout(TWIN)
        self.assertEqual(self.inputs("--ci-ref", self.ci1, "--upstream-ref", self.up1), 0, self.stdout)
        out = self.outputs()
        self.assertEqual((out["ci_sha"], out["upstream_ref"], out["upstream_sha"]), (self.ci1, self.up1, self.up1))
        self.assertNotEqual(ci2, self.ci1)

    def test_refusals(self) -> None:
        # A ci_ref that is not on the source, an automatic target, an invalid reference name.
        self.checkout(self.up1, new_branch="elsewhere")
        stray = self.commit({"x.txt": "x\n"}, "elsewhere")
        for args, needle in ((("--ci-ref", stray), "is not a commit of ci/cosmyx"),
                             (("--ci-ref", "nope"), "is not a commit of ci/cosmyx"),
                             (("--upstream-ref", "a b"), "not a valid reference")):
            with self.subTest(args=args):
                self.assertEqual(self.inputs(*args), 2)
                self.assertIn(needle, self.stdout)
        self.assertEqual(self.call(dev.main, ["inputs", "--target", "Upstream", "--config", str(self.config),
                                              *self.remotes()]), 2)
        self.assertIn('not marked "mode": "manual"', self.stdout)

    def test_a_twin_missing_on_the_fork_is_refused(self) -> None:
        self.run_git(["update-ref", "-d", f"refs/heads/{TWIN}"], cwd=self.origin)
        self.assertEqual(self.inputs(), 1)
        self.assertIn(f"{TWIN} does not exist on the repository", self.stdout)


class RebuildTest(DevCase):
    def test_the_job_lands_the_twin_then_dev(self) -> None:
        ci2 = self.ci_commit({"wiki/cosmyx-ci/upstream-sync.md": "# Sync\n\nMore.\n"})
        self.checkout(TWIN)
        steps = self.job()
        self.assertEqual({k: v["outcome"] for k, v in steps.items()},
                         {"publisher": "success", "inputs": "success", "twin": "success", "land": "success",
                          "regenerate": "success", "guard": "skipped", "branches": "skipped"})
        twin2 = steps["twin"]["outputs"]["tip"]
        self.assertEqual(self.tip(self.origin, TWIN), twin2)
        self.assertEqual(steps["land"]["outputs"]["pushed"], "true")
        dev_tip = self.tip(self.origin, "DEV")
        self.assertEqual(steps["regenerate"]["outputs"]["dev_sha"], dev_tip)
        self.assertEqual(self.local(BUILT), dev_tip)
        # DEV = the tag -> rename -> the rebuilt twin's commits; the newest replays the twin's tip.
        self.assertEqual(self.run_git(["rev-parse", f"{dev_tip}^{{tree}}"], cwd=self.origin),
                         self.run_git(["rev-parse", f"{twin2}^{{tree}}"], cwd=self.origin))
        self.assertIn(ci2, self.run_git(["log", "-1", "--format=%B", twin2], cwd=self.origin))

        out = self.outcome(steps)
        context = json.loads(out["context"])
        self.assertEqual((out["problem"], out["outcome"]), ("sync-done", "success"))
        self.assertEqual((context["target"], context["upstream_ref"], context["ci_ref"]), ("DEV", "v1.0", ci2))
        self.assertEqual((context["twin_sha"], context["previous_twin_sha"]), (twin2, self.twin1))
        self.assertTrue(context["dev_changed"])
        self.assertIn(f"{TWIN} moved too", out["summary"])

        # A second dispatch with nothing new pushes nothing and says so.
        steps = self.job()
        self.assertEqual(steps["land"]["outputs"]["pushed"], "false")
        self.assertEqual(steps["regenerate"]["outputs"]["pushed"], "false")
        self.assertEqual(self.tip(self.origin, "DEV"), dev_tip)
        context = json.loads(self.outcome(steps)["context"])
        self.assertEqual((context["twin_sha"], context["previous_twin_sha"]), (twin2, None))
        self.assertFalse(context["dev_changed"])
        # DEV-previous only exists once DEV moved from an older tip.
        self.assertIsNone(self.tip(self.origin, "DEV-previous"))

    def test_a_dry_run_pushes_nothing(self) -> None:
        self.ci_commit({"wiki/cosmyx-ci/upstream-sync.md": "# Sync\n\nMore.\n"})
        self.checkout(TWIN)
        steps = self.job(dry_run=True)
        self.assertTrue(all(v["outcome"] in ("success", "skipped") for v in steps.values()), steps)
        self.assertEqual(self.tip(self.origin, TWIN), self.twin1)
        self.assertIsNone(self.tip(self.origin, "DEV"))
        # The computed DEV is kept locally for the pull request test.
        self.assertTrue(self.local(BUILT))
        out = self.outcome(steps, dry_run=True)
        self.assertEqual(out["problem"], "sync-done")
        self.assertTrue(json.loads(out["context"])["dry_run"])
        self.assertIsNone(json.loads(out["context"])["previous_twin_sha"])

    def test_a_conflicting_adaptation_pushes_nothing(self) -> None:
        adaptation = self.adapt({"scripts/cosmyx/ci/tool.py": "print('tag')\n"})
        self.push(self.origin, adaptation, TWIN)
        self.ci_commit({"scripts/cosmyx/ci/tool.py": "print('v2')\n"})
        self.checkout(TWIN)
        steps = self.job()
        self.assertEqual((steps["twin"]["outcome"], steps["land"]["outcome"], steps["regenerate"]["outcome"]),
                         ("failure", "skipped", "skipped"))
        self.assertEqual(self.tip(self.origin, TWIN), adaptation)
        self.assertIsNone(self.tip(self.origin, "DEV"))
        out = self.outcome(steps)
        self.assertEqual((out["problem"], out["outcome"]), ("twin-conflict", "failure"))
        items = json.loads(out["items"])
        self.assertEqual(items[0]["id"], f"{outcome_lib.DEV_JOB}: failure")
        self.assertEqual(items[1:], [{"kind": "commit", "id": adaptation},
                                     {"kind": "file", "id": "scripts/cosmyx/ci/tool.py"}])
        self.assertIn("nothing was pushed", out["summary"])
        context = json.loads(out["context"])
        self.assertEqual((context["twin_sha"], context["previous_twin_sha"]), (adaptation, None))

    def test_a_twin_moved_during_the_run_is_not_overwritten(self) -> None:
        self.ci_commit({"wiki/cosmyx-ci/upstream-sync.md": "# Sync\n\nMore.\n"})
        self.checkout(TWIN)
        self.assertEqual(self.inputs(), 0)
        old = self.outputs()["twin_sha"]
        moved = self.adapt({"wiki/cosmyx-ci/build.md": "# Build\n"})
        self.push(self.origin, moved, TWIN)
        self.assertEqual(self.call(dev.main, ["land", "--twin", TWIN, "--old", old, "--new", self.ci1,
                                              *self.remotes()]), 1)
        self.assertIn(f"{TWIN} changed on the repository during the run", self.stdout)
        self.assertEqual(self.tip(self.origin, TWIN), moved)
        outputs = self.outputs()
        self.assertEqual((outputs["problem"], outputs["fork_tip"]), ("twin-conflict", moved))
        self.assertIn("dispatch again", outputs["notify_summary"])

    def test_a_twin_moved_during_the_run_stops_unchanged_and_dry_runs_too(self) -> None:
        # The check does not depend on a push: an unchanged rebuild and a dry run refuse as well.
        self.checkout(TWIN)
        self.assertEqual(self.inputs(), 0)
        old = self.outputs()["twin_sha"]
        moved = self.adapt({"wiki/cosmyx-ci/build.md": "# Build\n"})
        self.push(self.origin, moved, TWIN)
        for args in (["--new", old], ["--new", self.ci1, "--dry-run"]):
            with self.subTest(args=args):
                self.outputs_file.write_text("", encoding="utf-8")
                self.assertEqual(self.call(dev.main, ["land", "--twin", TWIN, "--old", old, *args,
                                                      *self.remotes()]), 1)
                outputs = self.outputs()
                self.assertEqual((outputs["problem"], outputs["fork_tip"]), ("twin-conflict", moved))
                self.assertNotIn("pushed", outputs)
        self.assertEqual(self.tip(self.origin, TWIN), moved)


class ManualTargetTest(DevCase):
    def regenerate(self, target: str, *args: str) -> int:
        return self.call(sync.main, ["regenerate", "--target", target, "--config", str(self.config),
                                     *self.remotes(), "--upstream", str(self.upstream), *args])

    def test_only_the_manual_rebuild_regenerates_a_manual_target(self) -> None:
        self.assertEqual(self.regenerate("DEV"), 2)
        self.assertIn("only the Cosmyx DEV workflow rebuilds it", self.stdout)
        self.assertEqual(self.regenerate("Upstream", "--manual"), 2)
        self.assertIn("--manual is only for a manual target", self.stdout)
        self.assertIsNone(self.tip(self.origin, "DEV"))

    def test_the_schedule_never_marks_a_manual_target_changed(self) -> None:
        for force in ((), ("--force",)):
            with self.subTest(force=force):
                self.assertEqual(self.call(sync.main, [
                    "detect", "--target", "DEV", "--config", str(self.config), *self.remotes(),
                    "--upstream", str(self.upstream), *force]), 0)
                out = self.outputs()
                self.assertEqual((out["changed"], out["manual"]), ("false", "true"))
                self.assertIn("manual target", self.summary())
        self.assertEqual(self.call(sync.main, [
            "detect", "--target", "Upstream", "--config", str(self.config), *self.remotes(),
            "--upstream", str(self.upstream)]), 0)
        self.assertEqual((self.outputs()["changed"], self.outputs()["manual"]), ("true", "false"))

    def test_replay_ref_refusals(self) -> None:
        for spec in ("nope", f"ci/cosmyx=refs/heads/{TWIN}", f"{TWIN}=refs/heads/missing"):
            with self.subTest(spec=spec):
                self.assertEqual(self.regenerate("DEV", "--manual", "--replay-ref", spec), 2)
                self.assertIn("--replay-ref", self.stdout)

    def test_a_dispatched_reference_wins_over_the_file(self) -> None:
        self.upstream_tag(self.up1, "v1.1")
        self.assertEqual(self.regenerate("DEV", "--manual", "--upstream-ref", "v1.1",
                                         "--replay-ref", f"{TWIN}=refs/heads/{TWIN}"), 0, self.stdout)
        self.assertEqual(self.outputs()["upstream_ref"], "v1.1")
        self.assertTrue(self.tip(self.origin, "DEV"))


class OutcomeTest(unittest.TestCase):
    def decide(self, steps: dict, dry_run: bool = False) -> dict:
        return outcome_lib.decide(steps, dry_run, "", "DEV", "v1.0", order=outcome_lib.DEV_STEPS,
                                  job=outcome_lib.DEV_JOB, extra={"ci_ref": "c" * 40})

    def test_a_refused_publisher_is_a_failure_of_the_job(self) -> None:
        steps = {"publisher": {"outcome": "failure", "outputs": {}},
                 **{s: {"outcome": "skipped", "outputs": {}} for s in outcome_lib.DEV_STEPS[1:]}}
        got = self.decide(steps)
        self.assertEqual((got["problem"], got["outcome"]), ("sync-replay-failed", "failure"))
        self.assertEqual(got["items"], [{"kind": "job", "id": "Rebuild DEV: failure"}])
        self.assertIn("publisher failure", got["summary"])
        self.assertEqual(got["context"]["ci_ref"], "c" * 40)

    def test_a_safety_refusal_keeps_its_problem(self) -> None:
        steps = {s: {"outcome": "success", "outputs": {}} for s in outcome_lib.DEV_STEPS}
        steps["regenerate"] = {"outcome": "failure", "outputs": {"problem": "sync-safety-refused",
                                                                 "notify_summary": "DEV: no dev.yml"}}
        got = self.decide(steps)
        self.assertEqual(got["problem"], "sync-safety-refused")
        self.assertTrue(got["summary"].startswith("DEV: DEV: no dev.yml Steps: publisher success"))

    def test_the_scheduled_job_of_a_manual_target_says_it_left_it(self) -> None:
        steps = {"detect": {"outcome": "success", "outputs": {"manual": "true", "dev_sha": "d" * 40}},
                 "regenerate": {"outcome": "skipped", "outputs": {}}}
        got = outcome_lib.decide(steps, False, "", "DEV", "v1.0")
        self.assertEqual(got["problem"], "sync-done")
        self.assertIn("DEV is manual", got["summary"])
        self.assertFalse(got["context"]["dev_changed"])

    def test_a_failed_twin_push_names_the_tip_read_on_the_fork_or_null(self) -> None:
        steps = {s: {"outcome": "success", "outputs": {}} for s in outcome_lib.DEV_STEPS}
        steps["inputs"]["outputs"] = {"twin_sha": "a" * 40, "twin": TWIN}
        steps["twin"]["outputs"] = {"tip": "b" * 40}
        steps["regenerate"] = {"outcome": "skipped", "outputs": {}}
        for fork_tip, expected in (("e" * 40, "e" * 40), ("", None)):
            with self.subTest(fork_tip=fork_tip):
                steps["land"] = {"outcome": "failure", "outputs": {"fork_tip": fork_tip}}
                out = io.StringIO()
                with redirect_stdout(out), mock.patch.dict("os.environ", {"GITHUB_OUTPUT": ""}):
                    self.assertEqual(dev.main(["outcome", "--target", "DEV", "--steps-json", json.dumps(steps)]), 0)
                context = json.loads(re.search(r"(?m)^context=(.*)$", out.getvalue()).group(1))
                self.assertEqual(context["twin_sha"], expected)
                self.assertIsNone(context["previous_twin_sha"])


if __name__ == "__main__":
    unittest.main()
