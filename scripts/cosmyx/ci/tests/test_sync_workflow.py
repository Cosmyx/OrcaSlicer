"""Checks on .github/workflows/upstream-sync.yml (text level: the standard library has no YAML parser)."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import common  # noqa: E402
import sync  # noqa: E402
from sync_lib import outcome  # noqa: E402

ROOT = common.repo_root()
WORKFLOW = ROOT / ".github" / "workflows" / "upstream-sync.yml"
JUSTFILE = CI_DIR / "justfile"


def job_block(text: str, job: str) -> str:
    match = re.search(rf"(?ms)^  {job}:\n(.*?)(?=^  \S|\Z)", text)
    assert match, f"job {job} not found"
    return match.group(1)


class WorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.raw = WORKFLOW.read_bytes()
        cls.text = cls.raw.decode("utf-8")

    def test_lf_only_and_ascii(self) -> None:
        self.assertNotIn(b"\r", self.raw)
        self.assertTrue(self.raw.isascii())

    def test_name_schedule_and_inputs(self) -> None:
        self.assertRegex(self.text, r"(?m)^name: Cosmyx upstream sync$")
        self.assertIn("- cron: '0 23,11 * * *'", self.text)
        for name in ("dry_run", "force"):
            self.assertRegex(self.text, rf"(?ms)^      {name}:\n.*?type: boolean\n\s+default: false")

    def test_permissions_and_concurrency(self) -> None:
        # No GitHub issue any more (decision 0254): only the pull request comment needs a write scope.
        self.assertNotIn("issues: write", self.text)
        for line in ("contents: write", "pull-requests: write", "actions: read",
                     "group: cosmyx-upstream-sync", "cancel-in-progress: false"):
            self.assertIn(line, self.text)

    def step_block(self, step_id: str) -> str:
        block = job_block(self.text, "sync")
        match = re.search(rf"(?ms)^      - name: [^\n]*\n        id: {step_id}\n(.*?)(?=^      - |\Z)", block)
        assert match, f"step {step_id} not found"
        return match.group(0)

    def test_one_matrix_job_per_target(self) -> None:
        targets = job_block(self.text, "targets")
        self.assertIn("names: ${{ steps.targets.outputs.names }}", targets)
        self.assertIn("just -f scripts/cosmyx/ci/justfile sync-targets", targets)
        block = job_block(self.text, "sync")
        self.assertRegex(block, r"(?m)^    name: Sync \$\{\{ matrix\.target \}\}$")
        self.assertRegex(block, r"(?m)^    needs: targets$")
        self.assertIn("target: ${{ fromJSON(needs.targets.outputs.names) }}", block)
        self.assertIn("fail-fast: false", block)
        self.assertIn("TARGET: ${{ matrix.target }}", block)
        self.assertEqual(set(re.findall(r"(?m)^  ([a-z][\w-]*):\n", self.text.split("\njobs:\n", 1)[1])),
                         {"targets", "sync"})

    def test_steps_in_order_and_conditions(self) -> None:
        block = job_block(self.text, "sync")
        ids = re.findall(r"(?m)^        id: (\w+)$", block)
        self.assertEqual(ids, ["detect", "regenerate", "branches", "releases", "twin", "guard", "outcome"])
        self.assertIn("if: steps.detect.outputs.changed == 'true'", self.step_block("regenerate"))
        # The pull requests are tested on every run, so a comment never goes stale (decision 0254).
        self.assertIn("(steps.regenerate.outcome == 'success' || steps.regenerate.outcome == 'skipped')",
                      self.step_block("branches"))
        for step in ("releases", "twin", "guard"):
            self.assertIn("if: always() && steps.detect.outcome == 'success'", self.step_block(step))
        # A failed twin check reaches n8n through the outcome step, without stopping the later steps.
        self.assertIn("continue-on-error: true", self.step_block("twin"))
        self.assertEqual(list(outcome.STEPS), ids[:-1])
        self.assertIn("UPSTREAM_SYNC_TOKEN: ${{ secrets.UPSTREAM_SYNC_TOKEN }}", self.step_block("twin"))
        self.assertIn("if: always()", self.step_block("outcome"))
        for step in ("detect", "regenerate", "branches", "releases", "twin"):
            self.assertIn('--target "$TARGET"', self.step_block(step))

    def test_a_manual_target_is_only_reported_on(self) -> None:
        # DEV ("mode": "manual") is rebuilt by the Cosmyx DEV workflow only: here its job never regenerates
        # it (detect reports it unchanged, regenerate refuses it without --manual), and its pull request
        # test and guard run in Cosmyx DEV. Its release and twin checks run on every schedule.
        self.assertNotIn("--manual", self.text)
        self.assertIn("if: steps.detect.outputs.manual != 'true' && (", self.step_block("branches"))
        self.assertIn("&& steps.detect.outputs.manual != 'true'", self.step_block("guard"))
        block = job_block(self.text, "sync")
        self.assertEqual(block.count("steps.detect.outputs.manual != 'true'"), 4)  # branches + 3 guard steps
        for step in ("releases", "twin"):
            self.assertNotIn("manual", self.step_block(step))

    def test_guard_never_holds_a_target_back(self) -> None:
        # The guard runs after the regeneration and the pull request test, never before them.
        block = job_block(self.text, "sync")
        self.assertLess(block.index("id: branches"), block.index("id: guard"))
        guard = self.step_block("guard")
        self.assertIn('--ci-branch "$CI_BRANCH"', guard)
        self.assertIn("just -f guard-src/scripts/cosmyx/ci/justfile guard", guard)
        self.assertIn("ref: ${{ steps.regenerate.outputs.ci_sha || steps.detect.outputs.ci_sha }}", block)

    def test_later_steps_follow_what_regenerate_built(self) -> None:
        # The regeneration may build on a reference or replay the running targets file does not name yet (a
        # reviewed change on the replayed branch): every step after it reads regenerate's outputs first and
        # detect's only when the regeneration was skipped. That covers the target's tip (dev_sha) too: a run
        # where nothing moved still tests and notifies against the current tip.
        block = job_block(self.text, "sync")
        later = block[block.index("id: regenerate"):]
        later = later[later.index("\n      - "):]
        keys = ("upstream_ref", "upstream_sha", "ci_branch", "ci_sha", "dev_sha")
        for key in keys:
            with self.subTest(key=key):
                bare = re.findall(rf"(?<!\|\| )steps\.detect\.outputs\.{key}\b", later)
                self.assertEqual(bare, [], f"a later step reads detect's {key} without regenerate's")
                pairs = later.count(f"steps.regenerate.outputs.{key} || steps.detect.outputs.{key}")
                self.assertEqual(pairs, later.count(f"steps.detect.outputs.{key}"))
        self.assertEqual(set(re.findall(r"steps\.detect\.outputs\.(\w+)", later)), {*keys, "manual"})
        for step, needle in (("guard", "UPSTREAM_SHA: ${{ steps.regenerate.outputs.upstream_sha ||"),
                             ("guard", "CI_BRANCH: ${{ steps.regenerate.outputs.ci_branch ||"),
                             ("releases", "UPSTREAM_REF: ${{ steps.regenerate.outputs.upstream_ref ||"),
                             ("releases", '--upstream-ref "$UPSTREAM_REF"'),
                             ("outcome", "UPSTREAM_REF: ${{ steps.regenerate.outputs.upstream_ref ||"),
                             ("branches", "BUILT_CONFIG: ${{ steps.regenerate.outputs.config }}"),
                             ("branches", 'set -- --config "$BUILT_CONFIG"'),
                             ("regenerate", '--built-config "$RUNNER_TEMP/built-sync-targets.json"')):
            with self.subTest(step=step, needle=needle):
                self.assertIn(needle, self.step_block(step))

    def test_branches_never_pushes_a_pull_request(self) -> None:
        self.assertNotIn("rebase_prs", self.text)
        self.assertNotIn("--issue", self.text)
        self.assertIn("Report only: nothing is pushed.", self.step_block("branches"))

    def test_recipes_exist(self) -> None:
        recipes = set(re.findall(r"(?m)^([a-z][\w-]*)(?: [^:]*)?:", JUSTFILE.read_text(encoding="utf-8")))
        used = re.findall(r"just -f (?:guard-src/)?scripts/cosmyx/ci/justfile ([\w-]+)", self.text)
        self.assertEqual(set(used), {"sync-targets", "sync-detect", "sync-regenerate", "sync-branches",
                                     "sync-releases", "sync-outcome", "sync-twin", "guard"})
        self.assertTrue(set(used) <= recipes, set(used) - recipes)

    def test_push_token_and_no_secret_on_command_line(self) -> None:
        for step in ("detect", "regenerate", "branches"):
            self.assertIn("UPSTREAM_SYNC_TOKEN: ${{ secrets.UPSTREAM_SYNC_TOKEN }}", self.step_block(step))
        for line in self.text.splitlines():
            if "secrets." in line:
                self.assertRegex(line.strip(), r"^[A-Z_]+: \$\{\{ secrets\.[A-Z_]+ \}\}$")

    def test_notify_problems(self) -> None:
        self.assertIn("problem: ${{ steps.outcome.outputs.problem || 'sync-replay-failed' }}", self.text)
        for problem in ("prs-in-conflict", "guard-upstream-changed", "upstream-release-available", "twin-behind"):
            self.assertIn(f"problem: {problem}", self.text)
        self.assertIn("if: always() && steps.releases.outputs.new_release == 'true'", self.text)
        # A twin behind its source is news, sent once per run while it lags (n8n deduplicates).
        self.assertIn("if: always() && steps.twin.outputs.behind == 'true'", self.text)
        self.assertEqual(self.text.count("problem: twin-behind"), 1)
        twin_notify = self.text[self.text.index("problem: twin-behind"):]
        self.assertIn("outcome: success", twin_notify[:200])
        # Dry runs notify too (decision 0253): the payload says dry_run, n8n filters.
        self.assertEqual(self.text.count("!inputs.dry_run"), 0)
        self.assertEqual(self.text.count('{"dry_run": ${{ toJSON(inputs.dry_run || false) }}'), 5)
        # Every per-target notification names its target (decision 0254).
        self.assertEqual(self.text.count('"target": ${{ toJSON(matrix.target) }}'), 4)

    def test_every_target_notifies(self) -> None:
        block = job_block(self.text, "sync")
        self.assertIn("STEPS_JSON: ${{ toJSON(steps) }}", block)
        self.assertIn('sync-outcome --target "$TARGET" --upstream-ref "$UPSTREAM_REF"', block)
        # A tag moved by the replayed branch is built in the same run: the notification names the built one.
        self.assertIn("UPSTREAM_REF: ${{ steps.regenerate.outputs.upstream_ref || steps.detect.outputs.upstream_ref }}",
                      block)
        self.assertIn("if: always() && steps.outcome.outputs.skip != 'true'", block)
        for name in ("outcome", "items", "summary", "context"):
            self.assertIn(f"{name}: ${{{{ steps.outcome.outputs.{name}", block)
        for permission in ("contents: write", "pull-requests: write", "actions: read"):
            self.assertIn(permission, self.text)
        # A broken targets file still notifies: no target job would.
        targets = job_block(self.text, "targets")
        self.assertIn("if: failure()", targets)
        self.assertIn("uses: ./.github/actions/notify", targets)

    def test_every_job_has_a_name_and_a_timeout(self) -> None:
        # A job without timeout-minutes runs up to 6 h and holds the concurrency group that long.
        for job in re.findall(r"(?m)^  ([a-z][\w-]*):\n", self.text.split("\njobs:\n", 1)[1]):
            with self.subTest(job=job):
                block = job_block(self.text, job)
                self.assertRegex(block, r"(?m)^    name: \S")
                minutes = re.search(r"(?m)^    timeout-minutes: (\d+)$", block)
                self.assertTrue(minutes, f"{job} has no timeout-minutes")
                self.assertIn(int(minutes.group(1)), (15, 60, 90))

    def test_checkout_never_keeps_credentials(self) -> None:
        checkouts = self.text.count("uses: actions/checkout@")
        self.assertEqual(checkouts, 3)
        self.assertEqual(self.text.count("persist-credentials: false"), checkouts)


class WorkflowFlagsTest(unittest.TestCase):
    """Every flag the workflow passes to a sync.py subcommand is accepted by that subcommand's parser."""

    def test_every_flag_passed_is_accepted(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        subparsers = next(a for a in sync.build_parser()._actions if a.choices and "detect" in a.choices)
        # Each `run:` block of the workflow, as written (the shell variables hold the optional flags).
        blocks = re.findall(r"(?ms)^ +run: \|\n(.*?)(?=^ {0,8}\S|^      - |\Z)", text)
        blocks += re.findall(r"(?m)^ +run: (?!\|)(.*)$", text)
        checked = set()
        for block in blocks:
            for recipe in re.findall(r"just -f scripts/cosmyx/ci/justfile sync-([\w-]+)", block):
                command = subparsers.choices[recipe]
                flags = set(re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", block))
                unknown = flags - set(command._option_string_actions)
                self.assertFalse(unknown, f"sync.py {recipe} does not accept {sorted(unknown)}")
                checked.add(recipe)
        self.assertEqual(checked, {"targets", "detect", "regenerate", "branches", "releases", "twin", "outcome"})


if __name__ == "__main__":
    unittest.main()
