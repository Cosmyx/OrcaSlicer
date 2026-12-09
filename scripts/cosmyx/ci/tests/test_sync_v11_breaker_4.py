"""Breaker tests, round 4, for the V1.1 sync targets (decision 0254): outputs after the push.

Round 3 moved the built targets file and its `config` output after the push,
so a failed regeneration names nothing it built. This test checks the other
side of that move: a push that succeeds before the run fails. It states the
expected behaviour it checks; a failing test is a hole.
"""

from __future__ import annotations

from unittest import mock

import test_sync_regenerate
from test_sync_regenerate import sync


class AfterPushOutputsBreakerTest(test_sync_regenerate.RegenerateCase):
    def moved(self) -> str:
        """DEV regenerated once, then the upstream moves; returns the old DEV tip."""
        self.assertEqual(self.sync("regenerate"), 0, self.stdout)
        old = self.tip(self.origin, "DEV")
        self.upstream_commit({"src/c.txt": "c\n"})
        self.outputs_file.write_text("", encoding="utf-8")
        return old

    def test_push_that_succeeded_is_named_even_if_writing_the_config_fails(self) -> None:
        """The push succeeds, then the built targets file cannot be written.

        Since round 3 the file is written after the push. Expected (notify.md:
        `dev_sha` is the target's tip after the run, `dev_changed` whether it
        moved): once DEV moved on the repository, the outputs say so (dev_sha
        is the pushed tip, pushed is true), or the file is checked before the
        push so nothing moves. Today the write error escapes after the push with
        no output at all: the notification falls back to detect's dev_sha, the
        old tip, and reports a failed run whose target in fact moved.
        """
        old = self.moved()
        blocker = self.tmp / "not-a-folder"
        blocker.write_text("x\n", encoding="utf-8")
        built = blocker / "sync-targets.json"
        try:
            self.sync("regenerate", "--built-config", str(built))
        except OSError:
            pass
        tip = self.tip(self.origin, "DEV")
        if tip == old:
            return  # Refused before the push: nothing to name.
        out = self.outputs()
        self.assertEqual((out.get("dev_sha"), out.get("pushed")), (tip, "true"),
                         "DEV was pushed but the outputs do not name the pushed tip")

    def test_generic_failure_after_the_push_still_names_the_pushed_tip(self) -> None:
        """Any failure after the push (here, the summary) reports a failure that names the moved target."""
        old = self.moved()
        with mock.patch.object(sync, "write_summary", side_effect=RuntimeError("summary broke")):
            self.assertEqual(self.sync("regenerate"), 1)
        tip = self.tip(self.origin, "DEV")
        self.assertNotEqual(tip, old)
        out = self.outputs()
        self.assertEqual((out.get("dev_sha"), out.get("pushed"), out.get("old_sha")), (tip, "true", old))
        self.assertEqual(out.get("problem"), "sync-replay-failed")
        self.assertIn(f"moved to `{tip[:12]}`", out.get("notify_summary", ""))
        self.assertIn("writing the summary failed: summary broke", out.get("notify_summary", ""))


if __name__ == "__main__":
    import unittest

    unittest.main()
