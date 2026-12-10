"""Breaker tests, round 2, for the manual rebuild of DEV (.github/workflows/dev.yml, dev.py).

Each test describes behaviour the Cosmyx DEV workflow promises (wiki/cosmyx-ci/upstream-sync.md,
"Cosmyx DEV"; wiki/cosmyx-ci/notify.md; decision 0253) and runs the job's steps the way dev.yml
calls them, on throwaway local repositories.
"""

from __future__ import annotations

import json
import re
import unittest
from typing import Dict
from unittest import mock

from test_dev_breaker import WORKFLOWS, DevJobCase, dev
from test_sync_twins import TWIN


class UnchangedTwinRaceTest(DevJobCase):
    def test_twin_sha_is_the_forks_tip_when_the_twin_moved_during_a_run_that_did_not_rebuild_it(self) -> None:
        # Expected (notify.md, context): `twin_sha` is "the twin CI branch's tip on the fork once the
        # run ended", null when unknown, never a guessed one. Round 1 fixed this for a refused twin
        # push only. When the rebuild leaves the twin unchanged (nothing new on ci/cosmyx), `land`
        # pushes nothing and checks nothing, so a twin adaptation pushed during the run goes
        # unnoticed: DEV is built without it and the notification names the old tip as the fork's.
        real_land = dev.cmd_land
        moved: Dict[str, str] = {}

        def someone_pushes_first(args):
            self.checkout(TWIN)
            moved["sha"] = self.adapt({"wiki/cosmyx-ci/build.md": "# Build\n"})
            self.push(self.origin, moved["sha"], TWIN)
            return real_land(args)

        with mock.patch.dict(dev.COMMANDS, {"land": someone_pushes_first}):
            steps = self.job()
        self.assertEqual(steps["twin"]["outputs"].get("changed"), "false", steps["twin"])
        self.assertEqual(self.tip(self.origin, TWIN), moved["sha"])
        context = json.loads(self.outcome(steps)["context"])
        self.assertIn(context["twin_sha"], (None, moved["sha"]),
                      "twin_sha names the twin's old tip although the fork's twin moved during the run")


class DryRunConcurrencyTest(unittest.TestCase):
    def test_a_dry_run_dispatch_never_cancels_a_pending_real_rebuild(self) -> None:
        # GitHub keeps one pending run per concurrency group: a newly queued run cancels the pending
        # one before it starts, and the cancelled run sends no notification (against decision 0253,
        # every run notifies). dev.yml puts dry runs in the same group `cosmyx-dev` as real rebuilds,
        # so a dry run dispatched while a rebuild runs silently drops a real rebuild waiting behind
        # it. A dry run pushes and comments nothing, so it needs no place in the rebuilds' queue.
        # Expected: the group of a dry run differs from the group of a real rebuild.
        text = (WORKFLOWS / "dev.yml").read_text(encoding="utf-8")
        match = re.search(r"^concurrency:\s*\n\s+group:\s*(.+)$", text, re.MULTILINE)
        self.assertIsNotNone(match, "dev.yml has no workflow-level concurrency group")
        self.assertIn("dry_run", match.group(1),
                      "a dry run shares the rebuilds' concurrency group: it cancels a pending real rebuild "
                      "without notification")


if __name__ == "__main__":
    unittest.main()
