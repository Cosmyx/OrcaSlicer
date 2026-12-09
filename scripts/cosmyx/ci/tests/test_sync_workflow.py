"""Checks on .github/workflows/upstream-sync.yml (text level: the standard library has no YAML parser)."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import common  # noqa: E402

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
        for line in ("contents: write", "issues: write", "pull-requests: write", "actions: read",
                     "group: cosmyx-upstream-sync", "cancel-in-progress: false"):
            self.assertIn(line, self.text)

    def test_jobs_needs_and_outputs(self) -> None:
        expected = {
            "detect": (None, ("changed", "upstream_sha", "upstream_branch", "dev_sha", "replay")),
            "regenerate": ("detect", ("dev_sha", "previous_sha", "old_sha", "pushed")),
            "branches": ("regenerate", ("rebased", "conflicts")),
            "guard": ("detect", ("copied_changed", "other_changed")),
        }
        for job, (needs, outputs) in expected.items():
            block = job_block(self.text, job)
            if needs:
                self.assertRegex(block, rf"(?m)^    needs: {needs}$", job)
            else:
                self.assertNotIn("needs:", block)
            for name in outputs:
                self.assertRegex(block, rf"(?m)^      {name}: \$\{{\{{ steps\.\w+\.outputs\.{name} \}}\}}$")
        self.assertIn("if: needs.detect.outputs.changed == 'true'", job_block(self.text, "regenerate"))

    def test_guard_never_holds_dev_back(self) -> None:
        for job in ("regenerate", "branches"):
            self.assertNotIn("guard", re.findall(r"(?m)^    needs: (.*)$", job_block(self.text, job))[0])

    def test_recipes_exist(self) -> None:
        recipes = set(re.findall(r"(?m)^([a-z][\w-]*)(?: [^:]*)?:", JUSTFILE.read_text(encoding="utf-8")))
        used = re.findall(r"just -f scripts/cosmyx/ci/justfile ([\w-]+)", self.text)
        self.assertEqual(set(used), {"sync-detect", "sync-regenerate", "sync-branches", "sync-outcome", "guard"})
        self.assertTrue(set(used) <= recipes, set(used) - recipes)

    def test_push_token_and_no_secret_on_command_line(self) -> None:
        for job in ("detect", "regenerate", "branches"):
            self.assertIn("UPSTREAM_SYNC_TOKEN: ${{ secrets.UPSTREAM_SYNC_TOKEN }}", job_block(self.text, job))
        for line in self.text.splitlines():
            if "secrets." in line:
                self.assertRegex(line.strip(), r"^[A-Z_]+: \$\{\{ secrets\.[A-Z_]+ \}\}$")

    def test_notify_problems(self) -> None:
        self.assertIn("problem: ${{ steps.outcome.outputs.problem || 'sync-replay-failed' }}", self.text)
        self.assertIn("problem: prs-in-conflict", self.text)
        self.assertIn("problem: guard-upstream-changed", self.text)
        # Dry runs notify too (decision 0253): the payload says dry_run, n8n filters.
        self.assertEqual(self.text.count("!inputs.dry_run"), 0)
        self.assertEqual(self.text.count('{"dry_run": ${{ toJSON(inputs.dry_run || false) }}'), 2)

    def test_every_run_notifies(self) -> None:
        block = job_block(self.text, "notify")
        self.assertRegex(block, r"(?m)^    needs: \[detect, regenerate, branches, guard\]$")
        self.assertRegex(block, r"(?m)^    if: always\(\)$")
        for permission in ("contents: read", "actions: read", "pull-requests: read"):
            self.assertIn(permission, block)
        self.assertIn("NEEDS_JSON: ${{ toJSON(needs) }}", block)
        self.assertIn("just -f scripts/cosmyx/ci/justfile sync-outcome", block)
        self.assertIn("if: always() && steps.outcome.outputs.skip != 'true'", block)
        self.assertIn("uses: ./.github/actions/notify", block)
        for name in ("outcome", "items", "summary", "context"):
            self.assertIn(f"{name}: ${{{{ steps.outcome.outputs.{name}", block)
        # The regeneration problem reaches the notify job through job outputs.
        regenerate = job_block(self.text, "regenerate")
        for name in ("problem", "notify_summary"):
            self.assertIn(f"{name}: ${{{{ steps.regenerate.outputs.{name} }}}}", regenerate)
        self.assertNotIn("uses: ./.github/actions/notify", regenerate)

    def test_every_job_has_a_name_and_a_timeout(self) -> None:
        # A job without timeout-minutes runs up to 6 h and holds the concurrency group that long.
        for job in re.findall(r"(?m)^  ([a-z][\w-]*):\n", self.text.split("\njobs:\n", 1)[1]):
            with self.subTest(job=job):
                block = job_block(self.text, job)
                self.assertRegex(block, r"(?m)^    name: \S")
                minutes = re.search(r"(?m)^    timeout-minutes: (\d+)$", block)
                self.assertTrue(minutes, f"{job} has no timeout-minutes")
                self.assertIn(int(minutes.group(1)), (15, 60))

    def test_checkout_never_keeps_credentials_in_sync_jobs(self) -> None:
        for job in ("detect", "regenerate", "branches", "notify"):
            self.assertIn("persist-credentials: false", job_block(self.text, job))


if __name__ == "__main__":
    unittest.main()
