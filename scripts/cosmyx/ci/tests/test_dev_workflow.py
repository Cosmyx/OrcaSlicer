"""Checks on .github/workflows/dev.yml, the manual rebuild of DEV.

Text level like test_sync_workflow.py; the trigger is also read with PyYAML
when it is installed (required with COSMYX_REQUIRE_YAML=1).
"""

from __future__ import annotations

import os
import re
import sys
import unittest

from test_sync_workflow import job_block

from test_sync_support import CI_DIR

sys.path.insert(0, str(CI_DIR))

import common  # noqa: E402
import dev  # noqa: E402
import notify_github  # noqa: E402
import sync  # noqa: E402
import twin  # noqa: E402
from sync_lib import outcome  # noqa: E402

try:
    import yaml
except ImportError:  # pragma: no cover - depends on the machine
    yaml = None

ROOT = common.repo_root()
WORKFLOW = ROOT / ".github" / "workflows" / "dev.yml"
BUILD = ROOT / ".github" / "workflows" / "build.yml"
JUSTFILE = CI_DIR / "justfile"
RECIPE = re.compile(r"just -f (?:guard-src/)?scripts/cosmyx/ci/justfile ([\w-]+)")


class DevWorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.raw = WORKFLOW.read_bytes()
        cls.text = cls.raw.decode("utf-8")
        cls.job = job_block(cls.text, "dev")

    def step(self, step_id: str) -> str:
        match = re.search(rf"(?ms)^      - name: [^\n]*\n        id: {step_id}\n(.*?)(?=^      - |\Z)", self.job)
        assert match, f"step {step_id} not found"
        return match.group(0)

    def test_lf_only_ascii_and_name(self) -> None:
        self.assertNotIn(b"\r", self.raw)
        self.assertTrue(self.raw.isascii())
        # Never confused with an upstream workflow: upstream's live in .github_from_upstream.
        self.assertRegex(self.text, r"(?m)^name: Cosmyx DEV$")

    def test_dispatch_only(self) -> None:
        on = self.text.split("\non:\n", 1)[1].split("\n\n", 1)[0]
        self.assertEqual(re.findall(r"(?m)^  (\w+):", on), ["workflow_dispatch"])
        for trigger in ("schedule", "push:", "pull_request", "workflow_run", "cron"):
            self.assertNotIn(trigger, on)
        self.assertRegex(on, r"(?ms)^      upstream_ref:\n.*?type: string\n\s+default: ''")
        self.assertRegex(on, r"(?ms)^      ci_ref:\n.*?type: string\n\s+default: ''")
        self.assertRegex(on, r"(?ms)^      dry_run:\n.*?type: boolean\n\s+default: false")

    def test_dispatch_only_parsed(self) -> None:
        if yaml is None:
            if os.environ.get("COSMYX_REQUIRE_YAML", "").strip() == "1":
                raise AssertionError("PyYAML is required (COSMYX_REQUIRE_YAML=1) but is not installed")
            self.skipTest("PyYAML is not installed")
        data = yaml.safe_load(self.text)
        # PyYAML reads the key `on` as the boolean True.
        trigger = data.get("on", data.get(True))
        self.assertEqual(list(trigger), ["workflow_dispatch"])
        self.assertEqual(set(trigger["workflow_dispatch"]["inputs"]), {"upstream_ref", "ci_ref", "dry_run"})
        self.assertEqual(list(data["jobs"]), ["dev"])

    def test_one_job_named_in_the_notification_table(self) -> None:
        self.assertEqual(re.findall(r"(?m)^  ([a-z][\w-]*):\n", self.text.split("\njobs:\n", 1)[1]), ["dev"])
        self.assertRegex(self.job, r"(?m)^    name: Rebuild DEV$")
        self.assertEqual(notify_github.JOB_NAMES["dev"], (outcome.DEV_JOB,))
        self.assertRegex(self.job, r"(?m)^    timeout-minutes: 90$")
        self.assertIn("TARGET: DEV", self.job)

    def test_permissions_and_own_concurrency(self) -> None:
        self.assertNotIn("issues: write", self.text)
        # Its own group, never cancelled: two real rebuilds of DEV never push at once, a queued sync
        # (group cosmyx-upstream-sync, which pushes Upstream only) cannot replace a pending rebuild, and
        # a dry run (its own group, keyed on dry_run) cannot replace a pending real rebuild either.
        for line in ("contents: write", "pull-requests: write", "actions: read",
                     "group: cosmyx-dev-${{ inputs.dry_run || false }}", "cancel-in-progress: false"):
            self.assertIn(line, self.text)
        self.assertNotIn("cosmyx-upstream-sync", self.text)

    def test_steps_in_order(self) -> None:
        ids = re.findall(r"(?m)^        id: (\w+)$", self.job)
        self.assertEqual(ids, ["publisher", "inputs", "twin", "land", "regenerate", "guard", "branches", "outcome"])
        self.assertEqual(list(outcome.DEV_STEPS), ids[:-1])
        # The publisher check is the first step after the checkout and the just install.
        first = self.job.index("\n      - name: ")
        self.assertEqual(self.job[first:].split("\n", 2)[1], "      - name: Restrict to the release publishers")

    def test_publisher_gate_is_the_release_gate(self) -> None:
        gate = self.step("publisher")
        self.assertNotIn("if:", gate)
        # A re-run keeps github.actor as the first dispatcher: the attempt's
        # triggering_actor is checked too, so a re-run by anyone else is refused.
        self.assertIn("ACTOR: ${{ github.triggering_actor }}", gate)
        self.assertIn("FIRST_ACTOR: ${{ github.actor }}", gate)
        self.assertIn("PUBLISHERS: ${{ vars.RELEASE_PUBLISHER }}", gate)
        self.assertIn('release-publisher --actor="$ACTOR" --actor="$FIRST_ACTOR" --publishers="$PUBLISHERS"', gate)
        build = BUILD.read_text(encoding="utf-8")
        # The release build also names the first actor and the release run (bot dispatch from release.yml).
        self.assertRegex(build, r'release-publisher --actor="\$ACTOR" .*--publishers="\$PUBLISHERS"')
        self.assertIn("PUBLISHERS: ${{ vars.RELEASE_PUBLISHER }}", build)

    def test_a_failed_step_pushes_nothing_after_it(self) -> None:
        # The twin push and the regeneration run only when every earlier step succeeded (no if:): a
        # refused publisher, a bad input or a conflicting adaptation pushes nothing.
        for step in ("inputs", "twin", "land", "regenerate"):
            with self.subTest(step=step):
                block = self.step(step)
                self.assertNotIn("if:", block)
                self.assertNotIn("continue-on-error", block)
        self.assertNotIn("continue-on-error", self.text)
        self.assertIn("if: always() && steps.twin.outcome == 'success'", self.step("guard"))
        self.assertIn("if: always() && steps.regenerate.outcome == 'success'", self.step("branches"))
        self.assertIn("if: always()", self.step("outcome"))

    def test_the_twin_and_dev_are_built_from_the_same_inputs(self) -> None:
        twin_step = self.step("twin")
        for needle in ('--source-ref "$CI_SHA"', '--twin-ref "$TWIN_SHA"', '--upstream "$UPSTREAM_SHA"',
                       "--into cosmyx-dev/twin"):
            self.assertIn(needle, twin_step)
        self.assertNotIn("--dry-run", twin_step)  # local only; the regeneration builds DEV from it
        land = self.step("land")
        self.assertIn("NEW: ${{ steps.twin.outputs.tip }}", land)
        self.assertIn("OLD: ${{ steps.inputs.outputs.twin_sha }}", land)
        regenerate = self.step("regenerate")
        for needle in ("--manual", '--upstream-ref "$UPSTREAM_REF"', '--replay-ref "$TWIN=refs/heads/cosmyx-dev/twin"',
                       "--keep-local refs/cosmyx/dev/built"):
            self.assertIn(needle, regenerate)
        self.assertIn("--base-ref refs/cosmyx/dev/built", self.step("branches"))
        self.assertIn('--ci-branch "$TWIN"', self.step("guard"))
        self.assertIn("git worktree add --detach guard-src \"$TWIN_TIP\"", self.job)
        for step in ("land", "regenerate", "branches", "outcome"):
            self.assertIn('if [ "$DRY_RUN" = "true" ]; then args=--dry-run; fi', self.step(step))

    def test_inputs_and_secrets_never_reach_a_command_line(self) -> None:
        for line in self.text.splitlines():
            if "secrets." in line:
                self.assertRegex(line.strip(), r"^[A-Z_]+: \$\{\{ secrets\.[A-Z_]+ \}\}$")
        runs = re.findall(r"(?ms)^ +run: \|\n(.*?)(?=^ {0,8}\S|^      - |\Z)", self.text)
        runs += re.findall(r"(?m)^ +run: (?!\|)(.*)$", self.text)
        for block in runs:
            self.assertNotIn("${{", block)
        for step in ("inputs", "land", "regenerate", "branches"):
            self.assertIn("UPSTREAM_SYNC_TOKEN: ${{ secrets.UPSTREAM_SYNC_TOKEN }}", self.step(step))

    def test_checkout_never_keeps_credentials(self) -> None:
        self.assertEqual(self.text.count("uses: actions/checkout@"), 1)
        self.assertEqual(self.text.count("persist-credentials: false"), 1)

    def test_every_outcome_notifies(self) -> None:
        self.assertIn("STEPS_JSON: ${{ toJSON(steps) }}", self.step("outcome"))
        self.assertIn('dev-outcome --target "$TARGET" $args', self.step("outcome"))
        self.assertIn("if: always() && steps.outcome.outputs.skip != 'true'", self.job)
        self.assertIn("problem: ${{ steps.outcome.outputs.problem || 'sync-replay-failed' }}", self.job)
        for problem in ("guard-upstream-changed", "prs-in-conflict"):
            self.assertIn(f"problem: {problem}", self.job)
        self.assertEqual(self.text.count('"target": "DEV"'), 2)
        self.assertEqual(self.text.count('"ci_ref": ${{ toJSON(steps.inputs.outputs.ci_sha) }}'), 2)

    def test_recipes_exist_and_flags_are_accepted(self) -> None:
        recipes = set(re.findall(r"(?m)^([a-z][\w-]*)(?: [^:]*)?:", JUSTFILE.read_text(encoding="utf-8")))
        used = set(RECIPE.findall(self.text))
        self.assertEqual(used, {"release-publisher", "dev-inputs", "twin-rebuild", "dev-land", "sync-regenerate",
                                "guard", "sync-branches", "dev-outcome"})
        self.assertTrue(used <= recipes, used - recipes)

        def commands(parser):
            return next(a for a in parser._actions if a.choices).choices

        parsers = {"sync": commands(sync.build_parser()), "dev": commands(dev.build_parser()),
                   "twin": commands(twin.build_parser())}
        recipe_map = {"dev-inputs": ("dev", "inputs"), "dev-land": ("dev", "land"), "dev-outcome": ("dev", "outcome"),
                      "twin-rebuild": ("twin", "rebuild"), "sync-regenerate": ("sync", "regenerate"),
                      "sync-branches": ("sync", "branches")}
        blocks = re.findall(r"(?ms)^ +run: \|\n(.*?)(?=^ {0,8}\S|^      - |\Z)", self.text)
        blocks += re.findall(r"(?m)^ +run: (?!\|)(.*)$", self.text)
        checked = set()
        for block in blocks:
            for recipe in RECIPE.findall(block):
                if recipe not in recipe_map:
                    continue
                script, command = recipe_map[recipe]
                parser = parsers[script][command]
                flags = set(re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", block))
                unknown = flags - set(parser._option_string_actions)
                self.assertFalse(unknown, f"{script}.py {command} does not accept {sorted(unknown)}")
                checked.add(recipe)
        self.assertEqual(checked, set(recipe_map))


if __name__ == "__main__":
    unittest.main()
