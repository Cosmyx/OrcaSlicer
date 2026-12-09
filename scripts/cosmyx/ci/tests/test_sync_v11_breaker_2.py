"""Breaker tests, round 2, for the V1.1 sync targets (decision 0254): the run that moves a tag.

Moving DEV is a reviewed change of `upstream_ref` on its replayed branch while
the cron still reads the old targets file. Round 1 made compute() rebuild DEV
on the new tag in that same run. These tests check that the rest of the run
(outcome, guard, release check) follows the reference DEV was actually built
on, not the stale one detect read. Each test states the expected behaviour it
checks; a failing test is a hole.
"""

from __future__ import annotations

import json
import re
import sys

import test_sync_regenerate
from test_sync_support import CI_DIR, CONFIG, targets_json

sys.path.insert(0, str(CI_DIR))

from sync_lib import outcome as outcome_lib  # noqa: E402

WORKFLOW = CI_DIR.parents[2] / ".github" / "workflows" / "upstream-sync.yml"


def _step(workflow: str, step_id: str) -> str:
    """Text of the workflow step whose id is `step_id`, up to the next step."""
    match = re.search(rf"\n      - name: [^\n]*\n        id: {re.escape(step_id)}\n(.*?)(?=\n      - |\Z)",
                      workflow, re.S)
    assert match, f"no step {step_id} in upstream-sync.yml"
    return match.group(0)


class TagMoveRunBreakerTest(test_sync_regenerate.RegenerateCase):
    def move_tag(self) -> str:
        """DEV built on v1.2.3, then the twin branch moves it to v1.2.4; returns the v1.2.4 commit."""
        self.upstream_tag(self.up1, "v1.2.3")
        up2 = self.upstream_commit({"src/c.txt": "c\n"})
        self.upstream_tag(up2, "v1.2.4")
        self.old = str(self.config_file(upstream_ref="v1.2.3"))
        self.ci_commit({CONFIG: targets_json(upstream_ref="v1.2.3")})
        self.assertEqual(self.sync("regenerate", "--config", self.old), 0, self.stdout)
        self.ci_commit({CONFIG: targets_json(upstream_ref="v1.2.4")}, "ci: move DEV to v1.2.4")
        return up2

    def step_outputs(self, *args: str) -> dict:
        self.outputs_file.write_text("", encoding="utf-8")
        self.assertEqual(self.sync(*args), 0, self.stdout)
        return self.outputs()

    def test_outcome_names_the_commit_of_the_reference_it_names(self) -> None:
        """The sync-done notification of the run that moves DEV to v1.2.4.

        The workflow builds the outcome from toJSON(steps) and passes
        `regenerate.outputs.upstream_ref || detect.outputs.upstream_ref`.
        Expected: the context's upstream_sha is the commit of the upstream_ref it
        names (v1.2.4, the base DEV was built on). Today upstream_ref is v1.2.4
        (from regenerate) but upstream_sha is detect's v1.2.3 commit, so the
        notification and the summary pair the new tag with the old commit.
        """
        up2 = self.move_tag()
        detect = self.step_outputs("detect", "--config", self.old)
        regenerate = self.step_outputs("regenerate", "--config", self.old)
        self.assertEqual(regenerate.get("upstream_ref"), "v1.2.4")
        steps = {"detect": {"outcome": "success", "outputs": detect},
                 "regenerate": {"outcome": "success", "outputs": regenerate},
                 "branches": {"outcome": "success", "outputs": {}},
                 "releases": {"outcome": "success", "outputs": {}},
                 "guard": {"outcome": "success", "outputs": {}}}
        ref = regenerate.get("upstream_ref") or detect["upstream_ref"]
        got = outcome_lib.decide(steps, False, "", "DEV", ref)
        self.assertEqual(got["context"]["upstream_ref"], "v1.2.4")
        self.assertEqual(got["context"]["upstream_sha"], up2,
                         "the notification names v1.2.4 with the commit of v1.2.3")

    def test_guard_checks_the_upstream_commit_the_target_was_built_on(self) -> None:
        """The guard step of the run that moves DEV to a new tag.

        The CI branch it reads (detect's ci_sha) is the twin branch adjusted to
        the new tag, its upstream-github.json pinned to it. Expected: the guard
        compares it with the upstream commit DEV was built on in this run, as
        the outcome now prefers regenerate's reference. Today the guard always
        gets detect's upstream_sha (the old tag's commit), so the run that moves
        DEV compares the new copies with the old tag's .github and sends a false
        guard-upstream-changed (and the sync-done notification is skipped).
        """
        guard = _step(WORKFLOW.read_text(encoding="utf-8"), "guard")
        sha_line = next(line for line in guard.splitlines() if "UPSTREAM_SHA:" in line)
        self.assertIn("steps.regenerate.outputs.", sha_line,
                      "the guard always compares with detect's upstream commit, the old tag on a tag move")

    def test_release_check_uses_the_reference_the_target_was_built_on(self) -> None:
        """The release check of the run that moves DEV to v1.2.4.

        Expected: once DEV is rebuilt on v1.2.4, the release check of that run
        compares with v1.2.4, so v1.2.4 is not reported as a newer release that
        "DEV stays away from". Today the check reads only the running targets
        file (still v1.2.3): the very run that moves DEV notifies
        upstream-release-available for v1.2.4, saying DEV stays on v1.2.3.
        """
        releases = _step(WORKFLOW.read_text(encoding="utf-8"), "releases")
        self.assertIn("steps.regenerate.outputs.upstream_ref", releases,
                      "the release check ignores the reference DEV was rebuilt on in this run")


if __name__ == "__main__":
    import unittest

    unittest.main()
