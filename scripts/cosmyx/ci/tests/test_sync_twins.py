"""Tests for twin CI branches: twin.py rebuild and sync.py twin, on throwaway local repositories."""

from __future__ import annotations

import io
import json
import os
import re
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from test_sync_support import CI_DIR, CONFIG, SyncCase, targets_json

sys.path.insert(0, str(CI_DIR))

import sync  # noqa: E402
import twin  # noqa: E402
from sync_lib import targets as targets_lib  # noqa: E402
from sync_lib import trailers  # noqa: E402
from sync_lib import twins  # noqa: E402

TWIN = "ci/cosmyx-1.0"
TWIN_TARGET = {"branch": "DEV", "upstream_ref": "v1.0", "replay": [TWIN], "previous": "DEV-previous"}
CONFIG_TEXT = targets_json(("ci/cosmyx",), branch="Upstream", previous="Upstream-previous", extra=[TWIN_TARGET])


class NamesTest(unittest.TestCase):
    def test_twin_name_and_source(self) -> None:
        self.assertEqual(twins.twin_name("ci/cosmyx", "v2.5.3"), "ci/cosmyx-2.5.3")
        self.assertEqual(twins.twin_name("ci/cosmyx", "2.5.3"), "ci/cosmyx-2.5.3")
        config = targets_lib.parse(CONFIG_TEXT)
        source, target = twins.source_of(config, TWIN)
        self.assertEqual((source, target.branch), ("ci/cosmyx", "DEV"))
        self.assertIsNone(twins.source_of(config, "ci/cosmyx"))
        # A branch that does not extend another target's branch with the tag is no twin.
        other = targets_lib.parse(targets_json(("ci/cosmyx",), branch="Upstream", previous="Upstream-previous",
                                               extra=[dict(TWIN_TARGET, replay=["ci/other"])]))
        self.assertIsNone(twins.source_of(other, "ci/other"))

    def test_only_marked_or_replayed_commits_may_sit_on_a_twin(self) -> None:
        replayed = ("a" * 40, [], "ci: x\n\nCosmyx-Replayed-From: " + "b" * 40)
        marked = ("c" * 40, [], f"ci: adapt\n\nWhy.\n\n{twins.ADAPTATION}: {TWIN}")
        self.assertEqual(twins.adaptations([replayed, marked], TWIN), [marked])
        for bad in (("d" * 40, [], "ci: hand-made\n\nWhy."),
                    ("e" * 40, [], f"ci: adapt\n\nWhy.\n\n{twins.ADAPTATION}: ci/cosmyx-9.9")):
            with self.subTest(bad[2]), self.assertRaises(twins.CosmyxCIError) as caught:
                twins.adaptations([replayed, bad], TWIN)
            self.assertIn(bad[0][:12], str(caught.exception))


class TwinCase(SyncCase):
    def setUp(self) -> None:
        super().setUp()
        self.up1 = self.make_upstream()
        self.upstream_tag(self.up1, "v1.0")
        self.ci1 = self.make_ci(self.up1, replay=CONFIG_TEXT)
        self.config = self.tmp / "sync-targets.json"
        self.config.write_text(CONFIG_TEXT, encoding="utf-8")
        # The twin starts as the tag's rename commit, as the sync computes it.
        self.checkout(self.up1, new_branch=TWIN)
        self.run_git(["mv", ".github", ".github_from_upstream"], cwd=self.work)
        self.commit({}, trailers.rename_message(self.up1, []))
        cwd = os.getcwd()
        os.chdir(self.work)
        self.addCleanup(os.chdir, cwd)

    def rebuild(self, *args: str) -> int:
        with redirect_stdout(io.StringIO()) as out:
            code = twin.main(["rebuild", TWIN, "--config", str(self.config), *args])
        self.stdout = out.getvalue()
        return code

    def local(self, ref: str) -> str:
        return self.run_git(["rev-parse", "-q", "--verify", ref], cwd=self.work, check=False)

    def adapt(self, files, subject: str = "ci(build): adapt the twin") -> str:
        self.checkout(TWIN)
        return self.commit(files, f"{subject}\n\nThe tag's build differs.\n\n{twins.ADAPTATION}: {TWIN}")

    def messages(self, ref: str, count: int) -> list:
        out = self.run_git(["log", f"-{count}", "--format=%B%x1e", ref], cwd=self.work)
        return [m.strip() for m in out.split("\x1e") if m.strip()]


class RebuildTest(TwinCase):
    def test_rebuild_replays_the_source_then_the_adaptations(self) -> None:
        old = self.local(TWIN)
        self.assertEqual(self.rebuild(), 0, self.stdout)
        first = self.local(TWIN)
        # The rebuilt twin lands by a push with a lease on the old tip, never by merging its pull request.
        self.assertIn(f"git push --force-with-lease={TWIN}:{old} origin {first}:{TWIN}", self.stdout)
        self.assertIn("without merging", self.stdout)
        # tag -> rename -> 2 replayed CI commits.
        chain = self.messages(TWIN, 4)
        self.assertTrue(all(trailers.values(m, trailers.REPLAYED_FROM) for m in chain[:2]))
        self.assertTrue(trailers.is_rename(chain[2]))
        self.assertEqual(self.local(f"{TWIN}~3"), self.up1)
        self.assertIn("2 CI commits of ci/cosmyx", self.stdout)
        self.assertIn("nothing pushed", self.stdout)

        adaptation = self.adapt({"scripts/cosmyx/ci/tool.py": "print('v1 on the tag')\n"})
        ci2 = self.ci_commit({"wiki/cosmyx-ci/upstream-sync.md": "# Sync\n\nMore.\n"})
        self.assertEqual(self.rebuild(), 0, self.stdout)
        second = self.local(TWIN)
        chain = self.messages(TWIN, 2)
        # The adaptation stays last, with its trailer; the new CI commit is replayed under it.
        self.assertEqual(trailers.values(chain[0], twins.ADAPTATION), [TWIN])
        self.assertEqual(trailers.values(chain[1], trailers.REPLAYED_FROM), [ci2])
        self.assertEqual(self.run_git(["show", f"{TWIN}:scripts/cosmyx/ci/tool.py"], cwd=self.work),
                         "print('v1 on the tag')")
        self.assertIn(f"adaptation {adaptation[:12]}", self.stdout)
        self.assertNotEqual(first, second)
        # Rebuilding an up-to-date twin gives the same commits.
        self.assertEqual(self.rebuild(), 0, self.stdout)
        self.assertEqual(self.local(TWIN), second)
        self.assertIn("Same tree as before.", self.stdout)
        self.assertIn("nothing to land", self.stdout)
        self.assertNotIn("git push", self.stdout)

    def test_dry_run_and_into_change_only_what_they_say(self) -> None:
        before = self.local(TWIN)
        self.assertEqual(self.rebuild("--dry-run"), 0, self.stdout)
        self.assertEqual(self.local(TWIN), before)
        self.assertIn("Dry run", self.stdout)
        self.assertEqual(self.rebuild("--into", "scratch/twin"), 0, self.stdout)
        self.assertEqual(self.local(TWIN), before)
        self.assertTrue(self.local("scratch/twin"))
        self.assertEqual(self.tip(self.origin, TWIN), None)  # never pushed

    def test_a_conflicting_adaptation_stops_with_the_steps_to_finish(self) -> None:
        self.assertEqual(self.rebuild(), 0, self.stdout)
        adaptation = self.adapt({"scripts/cosmyx/ci/tool.py": "print('tag')\n"})
        before = self.local(TWIN)
        self.ci_commit({"scripts/cosmyx/ci/tool.py": "print('v2')\n"})
        self.assertEqual(self.rebuild(), 1)
        self.assertEqual(self.local(TWIN), before)
        partial = self.local(f"twin-rebuild/{TWIN}")
        self.assertTrue(partial)
        self.assertIn("scripts/cosmyx/ci/tool.py", self.stdout)
        self.assertIn(f"git cherry-pick {adaptation}", self.stdout)
        self.assertIn(f"git branch -f {TWIN} twin-rebuild/{TWIN}", self.stdout)
        # The partial branch holds the source replayed, without the adaptation.
        self.assertEqual(self.run_git(["show", f"{partial}:scripts/cosmyx/ci/tool.py"], cwd=self.work),
                         "print('v2')")

    def test_an_unmarked_commit_on_the_twin_is_refused(self) -> None:
        self.checkout(TWIN)
        stray = self.commit({"scripts/cosmyx/ci/tool.py": "print('stray')\n"}, "ci: hand-made\n\nWhy.")
        self.assertEqual(self.rebuild(), 1)
        self.assertIn(stray[:12], self.stdout)
        self.assertIn(twins.ADAPTATION, self.stdout)
        self.assertEqual(self.local(TWIN), stray)

    def test_a_worktree_holding_the_twin_moves_only_when_clean(self) -> None:
        self.checkout("ci/cosmyx")
        tree = self.tmp / "twin-tree"
        self.run_git(["worktree", "add", "-q", str(tree), TWIN], cwd=self.work)
        (tree / "README.md").write_text("dirty\n", encoding="utf-8")
        before = self.local(TWIN)
        self.assertEqual(self.rebuild(), 1)
        self.assertIn("uncommitted changes", self.stdout)
        self.assertEqual(self.local(TWIN), before)
        self.run_git(["checkout", "--", "README.md"], cwd=tree)
        self.assertEqual(self.rebuild(), 0, self.stdout)
        self.assertEqual(self.run_git(["rev-parse", "HEAD"], cwd=tree), self.local(TWIN))
        self.assertTrue((tree / CONFIG).is_file())

    def test_usage_errors(self) -> None:
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(twin.main(["rebuild", "ci/cosmyx", "--config", str(self.config)]), 2)
        self.assertIn("not a twin", out.getvalue())
        self.run_git(["tag", "-d", "v1.0"], cwd=self.work)
        self.assertEqual(self.rebuild(), 2)
        self.assertIn("git fetch", self.stdout)
        self.assertEqual(self.rebuild("--upstream", self.up1), 0, self.stdout)


class SyncTwinTest(TwinCase):
    def check(self, target: str = "DEV") -> int:
        # Each check starts from empty outputs, so a key written twice shows.
        self.outputs_file.write_text("", encoding="utf-8")
        with redirect_stdout(io.StringIO()) as out:
            code = sync.main(["twin", "--target", target, "--origin", str(self.origin),
                              "--config", str(self.config)])
        self.stdout = out.getvalue()
        return code

    def test_a_twin_behind_its_source_is_reported(self) -> None:
        self.assertEqual(self.rebuild(), 0, self.stdout)
        self.push(self.origin, self.local(TWIN), TWIN)
        self.assertEqual(self.check(), 0)
        self.assertEqual(self.outputs()["behind"], "false")
        self.assertIn("has replayed every CI commit", self.summary())

        ci2 = self.ci_commit({"wiki/cosmyx-ci/upstream-sync.md": "# Sync\n\nMore.\n"}, "docs: more")
        os.environ["GITHUB_REPOSITORY"] = "owner/repo"
        self.assertEqual(self.check(), 0)
        out = self.outputs()
        self.assertEqual(out["behind"], "true")
        self.assertEqual(json.loads(out["notify_items"]),
                         [{"kind": "commit", "id": ci2, "url": f"https://github.com/owner/repo/commit/{ci2}"}])
        self.assertIn("twin-rebuild ci/cosmyx-1.0", out["notify_summary"])
        self.assertIn("has not replayed 1 CI commit of ci/cosmyx;", out["notify_summary"])
        self.assertIn("docs: more", self.summary())
        self.assertIn("force-with-lease", self.summary())
        self.assertEqual(self.writes("behind"), 1)

        self.ci_commit({"wiki/cosmyx-ci/upstream-sync.md": "# Sync\n\nEven more.\n"}, "docs: even more")
        self.assertEqual(self.check(), 0)
        self.assertIn("has not replayed 2 CI commits of ci/cosmyx;", self.outputs()["notify_summary"])
        self.assertEqual(self.writes("behind"), 1)

    def writes(self, key: str) -> int:
        """How many times this check wrote `key` to GITHUB_OUTPUT."""
        text = self.outputs_file.read_text(encoding="utf-8")
        return len(re.findall(rf"(?m)^{key}(=|<<)", text))

    def test_a_target_without_twin_is_not_checked(self) -> None:
        self.assertEqual(self.check("Upstream"), 0)
        self.assertEqual(self.outputs()["behind"], "false")
        self.assertIn("replays no twin", self.summary())
        self.assertNotIn("problem", self.outputs())

    def assert_broken(self, reason: str) -> None:
        """The check fails with problem twin-behind, which the outcome step sends (not a mere warning)."""
        self.assertEqual(self.check(), 1)
        out = self.outputs()
        self.assertEqual((out["behind"], out["problem"]), ("false", "twin-behind"))
        self.assertIn("Could not compare", out["notify_summary"])
        self.assertIn(reason, out["notify_summary"])
        self.assertIn("Could not compare", self.summary())
        self.assertEqual(self.writes("behind"), 1)

    def test_a_twin_missing_on_the_fork_fails_the_check(self) -> None:
        self.assert_broken("twin-rebuild ci/cosmyx-1.0")

    def test_a_merged_twin_pull_request_fails_the_check(self) -> None:
        # A rebuilt twin merged through GitHub instead of pushed with a lease.
        self.assertEqual(self.rebuild(), 0, self.stdout)
        rebuilt = self.local(TWIN)
        self.push(self.origin, rebuilt, TWIN)
        self.checkout(TWIN)
        self.run_git(["checkout", "-q", "-b", "side"], cwd=self.work)
        self.commit({"wiki/cosmyx-ci/side.md": "side\n"}, "docs: side\n\nWhy.")
        self.checkout(TWIN)
        self.run_git(["merge", "-q", "--no-ff", "-m", "Merge pull request #1", "side"], cwd=self.work)
        self.push(self.origin, self.local(TWIN), TWIN)
        self.assert_broken("merge commits")

    def test_a_squashed_twin_pull_request_fails_the_check(self) -> None:
        self.assertEqual(self.rebuild(), 0, self.stdout)
        self.checkout(TWIN)
        squash = self.commit({"wiki/cosmyx-ci/squash.md": "squash\n"}, "ci: rebuild the twin (#2)\n\nSquashed.")
        self.push(self.origin, squash, TWIN)
        self.assert_broken(squash[:12])


if __name__ == "__main__":
    unittest.main()
