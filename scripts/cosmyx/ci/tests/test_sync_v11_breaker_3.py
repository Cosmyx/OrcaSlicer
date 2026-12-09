"""Breaker tests, round 3, for the V1.1 sync targets (decision 0254): `regenerate || detect`.

Round 2 made every step after the regeneration read regenerate's outputs first
and detect's only when the regeneration was skipped. These tests check the
edges of that rule: a regeneration that fails must name nothing it did not
build, and a step that reads regenerate's outputs must still have a value
when the regeneration was skipped. Each test states the expected behaviour it
checks; a failing test is a hole.
"""

from __future__ import annotations

import re
import sys
from unittest import mock

import test_sync_regenerate
from test_sync_support import CI_DIR

sys.path.insert(0, str(CI_DIR))

from sync_lib import regenerate as regen  # noqa: E402

WORKFLOW = CI_DIR.parents[2] / ".github" / "workflows" / "upstream-sync.yml"


def _named_step(workflow: str, name: str) -> str:
    """Text of the workflow step called `name`, up to the next step."""
    match = re.search(rf"\n      - name: {re.escape(name)}\n(.*?)(?=\n      - |\n      #|\Z)", workflow, re.S)
    assert match, f"no step {name!r} in upstream-sync.yml"
    return match.group(0)


class FailedRegenerationOutputsBreakerTest(test_sync_regenerate.RegenerateCase):
    def test_lease_refused_regeneration_names_no_built_config(self) -> None:
        """A regeneration whose push is refused (DEV moved during the run).

        Expected (contract of test_failed_regeneration_names_nothing_built and
        upstream-sync.md: the later steps fall back to detect's outputs when
        the regeneration did not build the target): a failed regeneration
        outputs nothing of what it computed, `config` included. Today `config`
        is written before the push, so a regeneration that fails on the lease
        (or on any push error) still outputs `config`, naming the targets file
        of a target that was never pushed.
        """
        self.sync("regenerate")
        self.upstream_commit({"src/c.txt": "c\n"})
        intruder = self.ci_commit({"scripts/cosmyx/ci/other.py": "z\n"})
        real_build = regen.build

        def racing_build(*args, **kwargs):
            result = real_build(*args, **kwargs)
            self.push(self.origin, intruder, "DEV")  # someone pushes DEV meanwhile
            return result

        self.outputs_file.write_text("", encoding="utf-8")
        built = self.tmp / "built" / "sync-targets.json"
        with mock.patch.object(regen, "build", racing_build):
            self.assertEqual(self.sync("regenerate", "--built-config", str(built)), 1)
        self.assertIn("lease", self.stdout)
        out = self.outputs()
        for key in ("upstream_ref", "upstream_sha", "ci_branch", "ci_sha", "config"):
            with self.subTest(key=key):
                self.assertNotIn(key, out, f"a regeneration refused on the lease still outputs {key}")


class SkippedRegenerationFallbackBreakerTest(test_sync_regenerate.RegenerateCase):
    def test_conflict_notification_names_the_target_tip_when_nothing_moved(self) -> None:
        """The prs-in-conflict notification of a run where the target did not move.

        The `branches` step runs on every run, also when the regeneration is
        skipped (nothing moved), and tests the pull requests against the
        target's current tip. Expected (notify.md: `dev_sha` is the target's tip
        after the run): the notification's dev_sha reads regenerate's output and
        falls back to detect's (the current tip) when the regeneration was
        skipped, like every other value of that context. Today it reads only
        `steps.regenerate.outputs.dev_sha`, so on a run where nothing moved the
        conflict notification carries an empty dev_sha.
        """
        step = _named_step(WORKFLOW.read_text(encoding="utf-8"), "Notify the pull requests in conflict")
        line = next(line for line in step.splitlines() if '"dev_sha"' in line)
        self.assertIn("steps.regenerate.outputs.dev_sha || steps.detect.outputs.dev_sha", line,
                      "the conflict notification has no dev_sha when the regeneration was skipped")


if __name__ == "__main__":
    import unittest

    unittest.main()
