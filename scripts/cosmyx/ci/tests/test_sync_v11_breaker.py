"""Breaker tests for the V1.1 sync targets (decision 0254): holes found in sync.py.

Each test states the expected behaviour it checks; a failing test is a hole.
"""

from __future__ import annotations

import json
import sys
import unittest

import test_sync_branches
import test_sync_regenerate
import test_sync_releases
from test_sync_releases import FakeGitHub, release
from test_sync_support import CI_DIR, CONFIG, targets_json

sys.path.insert(0, str(CI_DIR))

from sync_lib.github import CONFLICT_MARKER  # noqa: E402


class ReleasesDryRunBreakerTest(unittest.TestCase):
    # The setup of test_sync_releases, without inheriting (and running again) its cases.
    setUp = test_sync_releases.ReleasesCommandTest.setUp
    run_cli = test_sync_releases.ReleasesCommandTest.run_cli
    outputs = test_sync_releases.ReleasesCommandTest.outputs

    def test_releases_accepts_the_dry_run_flag_the_workflow_passes(self) -> None:
        """upstream-sync.yml runs `sync-releases --target "$TARGET" --dry-run` on a dry run.

        Expected: the command accepts the flag and still reports the newer
        release. Today it is a usage error (exit 2), so every dry run fails the
        releases step of every target and the outcome sends sync-replay-failed.
        """
        workflow = (CI_DIR.parents[2] / ".github" / "workflows" / "upstream-sync.yml").read_text(encoding="utf-8")
        self.assertIn("sync-releases --target \"$TARGET\" $args", workflow)
        self.assertIn('if [ "$DRY_RUN" = "true" ]; then args=--dry-run; fi\n'
                      '          just -f scripts/cosmyx/ci/justfile sync-releases', workflow)
        code = self.run_cli(FakeGitHub([release("v2.5.4")]), "v2.5.3", "--dry-run")
        self.assertEqual(code, 0, self.stdout)
        self.assertEqual(self.outputs()["new_release"], "true")


class TagChangeBreakerTest(test_sync_regenerate.RegenerateCase):
    def rename_message(self) -> str:
        return next(message for _sha, message in self.dev_chain("DEV") if "Cosmyx-Generated: rename" in message)

    def test_tag_changed_on_the_replayed_branch_is_built_in_the_same_run(self) -> None:
        """Moving DEV = a reviewed change of `upstream_ref` in the targets file on its replayed branch.

        The running copy (DEV's, read by the cron) still names the old tag.
        Expected (wiki upstream-sync.md: "the next sync regenerates DEV from
        it"; compute() already follows a replay list changed by the replayed
        branch): the regenerated DEV sits on the new tag, so its own targets
        file and its base agree. Today DEV is rebuilt on the old tag with the
        CI adjusted to the new one, and only a later run moves it.
        """
        self.upstream_tag(self.up1, "v1.2.3")
        up2 = self.upstream_commit({"src/c.txt": "c\n"})
        self.upstream_tag(up2, "v1.2.4")
        old = str(self.config_file(upstream_ref="v1.2.3"))
        self.ci_commit({CONFIG: targets_json(upstream_ref="v1.2.3")})
        self.assertEqual(self.sync("regenerate", "--config", old), 0, self.stdout)
        self.assertIn(f"Cosmyx-Upstream: {self.up1}", self.rename_message())
        # The pull request that moves DEV: the tag changes on the replayed branch.
        self.ci_commit({CONFIG: targets_json(upstream_ref="v1.2.4")}, "ci: move DEV to v1.2.4")
        self.assertEqual(self.sync("regenerate", "--config", old), 0, self.stdout)
        dev = self.tip(self.origin, "DEV")
        built = json.loads(self.run_git(["show", f"{dev}:{CONFIG}"], cwd=self.origin))
        self.assertEqual(built["targets"][0]["upstream_ref"], "v1.2.4")
        self.assertIn(f"Cosmyx-Upstream: {up2}", self.rename_message(),
                      "DEV was rebuilt on the old tag while its own targets file names the new one")


class StaleCommentBreakerTest(test_sync_branches.BranchesCase):
    def test_conflict_comment_is_updated_once_the_pr_is_on_the_target(self) -> None:
        """One Cosmyx comment per PR, updated when the PR is no longer in conflict (decision 0254).

        The author follows the comment: rebases by hand onto the new DEV and
        pushes. A forced run (DEV unchanged) then sees the PR "already on DEV".
        Expected: its existing conflict comment is updated (never created),
        so it stops claiming a conflict. Today only PRs that rebase cleanly get
        the update; a PR already on the target keeps the stale conflict comment.
        """
        self.pr(11, "feat/conflict", {"src/a.txt": "mine\n"})
        dev = self.move_upstream({"src/a.txt": "theirs\n"})
        self.assertEqual(self.branches(), 0, self.stdout)
        self.assertEqual(json.loads(self.outputs()["conflicts"]), [11])
        # The author rebases by hand, as the comment says, and pushes.
        self.checkout(dev, new_branch="feat/conflict")
        fixed = self.commit({"src/a.txt": "theirs and mine\n"}, "feat: pull request 11")
        self.push(self.origin, fixed, "feat/conflict")
        self.pulls[0] = self.pulls[0].__class__(11, self.pulls[0].url, "feat/conflict", fixed, self.pulls[0].head_repo,
                                                self.pulls[0].base)
        self.regenerate("--force")
        self.assertEqual(self.tip(self.origin, "DEV"), dev)
        self.fake.reset_mock()
        self.assertEqual(self.branches(), 0, self.stdout)
        self.assertIn("already on DEV", self.summary())
        calls = [c for c in self.fake.upsert_marked_comment.call_args_list if c[0][0] == 11]
        self.assertEqual(len(calls), 1, "the stale conflict comment of #11 was left as it was")
        self.assertEqual(calls[0][0][1], CONFLICT_MARKER)
        self.assertIs(calls[0][1].get("create"), False)
        self.assertNotIn("does not rebase", calls[0][0][2])


if __name__ == "__main__":
    unittest.main()
