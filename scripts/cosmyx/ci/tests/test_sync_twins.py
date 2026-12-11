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

TWIN = "ci/cosmyx-dev"
TWIN_TARGET = {"branch": "DEV", "upstream_ref": "v1.0", "replay": [TWIN], "previous": "DEV-previous",
               "mode": "manual", "twin_of": "ci/cosmyx"}
CONFIG_TEXT = targets_json(("ci/cosmyx",), branch="Upstream", previous="Upstream-previous", extra=[TWIN_TARGET])


class NamesTest(unittest.TestCase):
    def test_the_source_is_named_by_twin_of(self) -> None:
        config = targets_lib.parse(CONFIG_TEXT)
        source, target = twins.source_of(config, TWIN)
        self.assertEqual((source, target.branch), ("ci/cosmyx", "DEV"))
        self.assertIsNone(twins.source_of(config, "ci/cosmyx"))
        # Without twin_of no branch is a twin, whatever its name (the name carries no upstream version).
        other = targets_lib.parse(targets_json(("ci/cosmyx",), branch="Upstream", previous="Upstream-previous",
                                               extra=[{k: v for k, v in TWIN_TARGET.items() if k != "twin_of"}]))
        self.assertIsNone(twins.source_of(other, TWIN))

    def test_every_commit_that_is_not_replayed_is_an_adaptation(self) -> None:
        replayed = ("a" * 40, [], "ci: x\n\nCosmyx-Replayed-From: " + "b" * 40)
        marked = ("c" * 40, [], f"ci: adapt\n\nWhy.\n\n{twins.ADAPTATION}: {TWIN}")
        plain = ("d" * 40, [], "ci(build): adapt the tag's build\n\nWhy.")
        self.assertEqual(twins.adaptations([replayed, marked, plain], TWIN), [marked, plain])
        # The optional trailer must name this twin when present.
        wrong = ("e" * 40, [], f"ci: adapt\n\nWhy.\n\n{twins.ADAPTATION}: ci/other")
        with self.assertRaises(twins.CosmyxCIError) as caught:
            twins.adaptations([replayed, wrong], TWIN)
        self.assertIn(wrong[0][:12], str(caught.exception))

    def test_replayed_commits_are_unique_and_in_source_order(self) -> None:
        source = [(c * 40, [], f"ci: {c}") for c in "123"]

        def replayed(sha: str, of: str) -> tuple:
            return (sha * 40, [], f"ci: x\n\nCosmyx-Replayed-From: {of * 40}")

        twins.check_replayed([replayed("a", "1"), replayed("b", "3")], source, TWIN)
        # A replayed commit whose source commit is gone (the source was rewritten) is not ordered.
        twins.check_replayed([replayed("a", "9"), replayed("b", "1")], source, TWIN)
        for bad, needle in (([replayed("a", "1"), replayed("b", "1")], "a second time"),
                            ([replayed("a", "2"), replayed("b", "1")], "out of its source's order")):
            with self.subTest(needle), self.assertRaises(twins.CosmyxCIError) as caught:
                twins.check_replayed(bad, source, TWIN)
            self.assertIn(needle, str(caught.exception))
            self.assertIn("b" * 12, str(caught.exception))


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

    def adapt(self, files, subject: str = "ci(build): adapt the twin", marked: bool = True) -> str:
        """An adaptation, an ordinary commit on the twin; the trailer only documents it."""
        self.checkout(TWIN)
        trailer = f"\n\n{twins.ADAPTATION}: {TWIN}" if marked else ""
        return self.commit(files, f"{subject}\n\nThe tag's build differs.{trailer}")

    def messages(self, ref: str, count: int) -> list:
        out = self.run_git(["log", f"-{count}", "--format=%B%x1e", ref], cwd=self.work)
        return [m.strip() for m in out.split("\x1e") if m.strip()]


class RebuildTest(TwinCase):
    def test_rebuild_replays_the_source_then_the_adaptations(self) -> None:
        self.assertEqual(self.rebuild(), 0, self.stdout)
        first = self.local(TWIN)
        # The Cosmyx DEV workflow lands the twin; a local rebuild points to range-diff for the review.
        self.assertIn("Nothing to push by hand: the Cosmyx DEV workflow", self.stdout)
        self.assertIn("git range-diff", self.stdout)
        self.assertNotIn("git push", self.stdout)
        out = self.outputs()
        self.assertEqual((out["tip"], out["changed"]), (first, "true"))
        # tag -> rename -> 2 replayed CI commits.
        chain = self.messages(TWIN, 4)
        self.assertTrue(all(trailers.values(m, trailers.REPLAYED_FROM) for m in chain[:2]))
        self.assertTrue(trailers.is_rename(chain[2]))
        self.assertEqual(self.local(f"{TWIN}~3"), self.up1)
        self.assertIn("2 CI commits of ci/cosmyx", self.stdout)
        self.assertIn("nothing pushed", self.stdout)

        adaptation = self.adapt({"scripts/cosmyx/ci/tool.py": "print('v1 on the tag')\n"})
        plain = self.adapt({"wiki/cosmyx-ci/build.md": "# Build on the tag\n"}, "docs(build): the tag", marked=False)
        ci2 = self.ci_commit({"wiki/cosmyx-ci/upstream-sync.md": "# Sync\n\nMore.\n"})
        self.assertEqual(self.rebuild(), 0, self.stdout)
        second = self.local(TWIN)
        chain = self.messages(TWIN, 3)
        # The adaptations stay last, in order and unchanged (with or without the trailer); the new CI commit
        # is replayed under them.
        self.assertTrue(chain[0].startswith("docs(build): the tag"))
        self.assertEqual(trailers.values(chain[0], twins.ADAPTATION), [])
        self.assertEqual(trailers.values(chain[1], twins.ADAPTATION), [TWIN])
        self.assertEqual(trailers.values(chain[2], trailers.REPLAYED_FROM), [ci2])
        self.assertIn(f"adaptation {plain[:12]}", self.stdout)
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
        self.outputs_file.write_text("", encoding="utf-8")
        self.assertEqual(self.rebuild(), 1)
        self.assertEqual(self.local(TWIN), before)
        partial = self.local(f"twin-rebuild/{TWIN}")
        self.assertTrue(partial)
        self.assertIn("scripts/cosmyx/ci/tool.py", self.stdout)
        self.assertIn(f"git cherry-pick {adaptation}", self.stdout)
        self.assertIn(f"git branch -f {TWIN} twin-rebuild/{TWIN}", self.stdout)
        self.assertIn(f"git push --force-with-lease={TWIN}:{before}", self.stdout)
        # In a workflow, the outputs carry the twin-conflict notification with the commit and the files.
        out = self.outputs()
        self.assertEqual(out["problem"], "twin-conflict")
        # Items and summary are handed over as files, never inline (they grow with the files in conflict).
        self.assertNotIn("notify_items", out)
        self.assertEqual(json.loads(Path(out["notify_items_file"]).read_text(encoding="utf-8")),
                         [{"kind": "commit", "id": adaptation}, {"kind": "file", "id": "scripts/cosmyx/ci/tool.py"}])
        self.assertIn("nothing was pushed", Path(out["notify_summary_file"]).read_text(encoding="utf-8"))
        self.assertNotIn("tip", out)
        # The partial branch holds the source replayed, without the adaptation.
        self.assertEqual(self.run_git(["show", f"{partial}:scripts/cosmyx/ci/tool.py"], cwd=self.work),
                         "print('v2')")

    def test_an_adaptation_appending_to_a_union_file_reapplies_cleanly(self) -> None:
        # Decision 0261: the scratch repository is bare, so the tip's .gitattributes is read through attr.tree.
        self.ci_commit({"wiki/cosmyx-ci/.gitattributes": "log.md merge=union\n", "wiki/cosmyx-ci/log.md": "- a\n"})
        self.assertEqual(self.rebuild(), 0, self.stdout)
        self.adapt({"wiki/cosmyx-ci/log.md": "- a\n- twin\n"})
        self.ci_commit({"wiki/cosmyx-ci/log.md": "- a\n- b\n"})
        self.assertEqual(self.rebuild(), 0, self.stdout)
        self.assertEqual(sorted(self.run_git(["show", f"{TWIN}:wiki/cosmyx-ci/log.md"], cwd=self.work).splitlines()),
                         ["- a", "- b", "- twin"])

    def test_a_twin_rebased_onto_itself_is_refused(self) -> None:
        # A rebuilt twin rebased onto the old one replays the same source commit twice.
        self.assertEqual(self.rebuild(), 0, self.stdout)
        self.checkout(TWIN)
        last = self.run_git(["rev-parse", "HEAD"], cwd=self.work)
        self.run_git(["cherry-pick", "--allow-empty", "--keep-redundant-commits", f"{last}"], cwd=self.work,
                     env={"GIT_COMMITTER_DATE": "@1700000000 +0000"})
        twice = self.run_git(["rev-parse", "HEAD"], cwd=self.work)
        self.assertEqual(self.rebuild(), 1)
        self.assertIn("a second time", self.stdout)
        self.assertEqual(self.local(TWIN), twice)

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
        self.assertIn("twin_of", out.getvalue())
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
        self.assertEqual(self.notify_items(),
                         [{"kind": "commit", "id": ci2, "url": f"https://github.com/owner/repo/commit/{ci2}"}])
        # DEV is manual: the Cosmyx DEV workflow rebuilds and lands its twin.
        self.assertIn("rebuild it with: the Cosmyx DEV workflow", out["notify_summary"])
        self.assertIn("has not replayed 1 CI commit of ci/cosmyx;", out["notify_summary"])
        self.assertIn("docs: more", self.summary())
        self.assertNotIn("force-with-lease", self.summary())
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

    def test_a_twin_missing_on_the_fork_is_a_notice(self) -> None:
        # The schedule never touches DEV: a twin not created yet must not fail every run.
        self.assertEqual(self.check(), 0)
        out = self.outputs()
        self.assertEqual(out["behind"], "false")
        self.assertNotIn("problem", out)
        self.assertIn("does not exist on the repository yet", self.summary())
        self.assertIn("::notice::", self.stdout)

    def test_a_merged_twin_pull_request_fails_the_check(self) -> None:
        # A twin pull request merged with a merge commit: the rebuild cannot replay it.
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

    def test_a_rebase_merged_rebuild_fails_the_check(self) -> None:
        # The rebuilt twin rebased onto the old one: every source commit is replayed twice.
        self.assertEqual(self.rebuild(), 0, self.stdout)
        first = self.local(TWIN)
        self.push(self.origin, first, TWIN)
        self.checkout(TWIN)
        self.run_git(["cherry-pick", "--allow-empty", "--keep-redundant-commits", f"{first}~2..{first}"],
                     cwd=self.work)
        self.push(self.origin, self.local(TWIN), TWIN)
        self.assert_broken("a second time")

    def test_a_squashed_adaptation_pull_request_is_an_adaptation(self) -> None:
        # The twin's own pull request may be squashed: the commit is an ordinary adaptation.
        self.assertEqual(self.rebuild(), 0, self.stdout)
        squash = self.adapt({"wiki/cosmyx-ci/squash.md": "squash\n"}, "ci: adapt the build (#2)", marked=False)
        self.push(self.origin, squash, TWIN)
        self.assertEqual(self.check(), 0)
        self.assertEqual(self.outputs()["behind"], "false")


if __name__ == "__main__":
    unittest.main()
