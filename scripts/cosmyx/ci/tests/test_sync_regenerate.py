"""Tests for sync.py detect and regenerate, on throwaway local repositories."""

from __future__ import annotations

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

from test_sync_support import CI_DIR, CONFIG, SYNC_WORKFLOW, SyncCase, targets_json

sys.path.insert(0, str(CI_DIR))

import sync  # noqa: E402
from sync_lib import regenerate as regen  # noqa: E402
from sync_lib import trailers  # noqa: E402
from sync_lib.gitops import WorkRepo  # noqa: E402


class RegenerateCase(SyncCase):
    def setUp(self) -> None:
        super().setUp()
        self.up1 = self.make_upstream()
        self.ci1 = self.make_ci(self.up1)

    def sync(self, *args: str) -> int:
        common_args = ["--origin", str(self.origin), "--upstream", str(self.upstream)]
        if args[0] in ("detect", "regenerate"):
            if "--config" not in args:
                common_args += ["--config", str(self.config_file())]
            if "--target" not in args:
                common_args += ["--target", "DEV"]
        with redirect_stdout(io.StringIO()) as out:
            code = sync.main([args[0], *common_args, *args[1:]])
        self.stdout = out.getvalue()
        return code

    def dev_chain(self, dev: str):
        """[(sha, message)] of DEV first-parent, newest first, down to the upstream commit."""
        out = self.run_git(["log", "--first-parent", "--format=%H%x00%B%x1e", dev], cwd=self.origin)
        return [tuple(r.strip("\n").split("\0", 1)) for r in out.split("\x1e") if r.strip()]


class DetectTest(RegenerateCase):
    def test_missing_dev_is_changed(self) -> None:
        self.assertEqual(self.sync("detect"), 0)
        out = self.outputs()
        self.assertEqual(out["changed"], "true")
        self.assertEqual(out["upstream_sha"], self.up1)
        self.assertEqual((out["upstream_ref"], out["upstream_kind"], out["target"]), ("main", "branch", "DEV"))
        self.assertEqual((out["ci_branch"], out["ci_sha"]), ("ci/cosmyx", self.ci1))
        self.assertEqual(out["dev_sha"], "")
        self.assertEqual(json.loads(out["replay"]), {"ci/cosmyx": self.ci1})

    def test_unchanged_inputs_are_a_no_op(self) -> None:
        self.assertEqual(self.sync("regenerate"), 0)
        self.assertEqual(self.sync("detect"), 0)
        self.assertEqual(self.outputs()["changed"], "false")
        self.assertEqual(self.outputs()["dev_sha"], self.tip(self.origin, "DEV"))
        self.assertIn("Nothing moved", self.summary())

    def test_force_reports_changed(self) -> None:
        self.sync("regenerate")
        self.sync("detect", "--force")
        self.assertEqual(self.outputs()["changed"], "true")

    def test_upstream_moved(self) -> None:
        self.sync("regenerate")
        up2 = self.upstream_commit({"src/c.txt": "c\n"})
        self.sync("detect")
        self.assertEqual(self.outputs()["changed"], "true")
        self.assertEqual(self.outputs()["upstream_sha"], up2)

    def test_ci_moved(self) -> None:
        self.sync("regenerate")
        ci2 = self.ci_commit({"scripts/cosmyx/ci/tool.py": "print('v2')\n"})
        self.sync("detect")
        self.assertEqual(self.outputs()["changed"], "true")
        self.assertEqual(json.loads(self.outputs()["replay"]), {"ci/cosmyx": ci2})

    def test_dev_without_rename_commit_is_changed(self) -> None:
        self.push(self.origin, self.up1, "DEV")
        self.sync("detect")
        self.assertEqual(self.outputs()["changed"], "true")

    def test_missing_replayed_branch_fails(self) -> None:
        replay = self.tmp / "other.json"
        replay.write_text(targets_json(("ci/cosmyx", "ci/absent")), encoding="utf-8")
        self.assertEqual(self.sync("detect", "--config", str(replay)), 1)
        self.assertIn("ci/absent", self.stdout)

    def test_unknown_key_in_sync_targets_is_usage_error(self) -> None:
        replay = self.tmp / "bad.json"
        replay.write_text(targets_json().replace('"schema": 1', '"schema": 1, "extra": 1'), encoding="utf-8")
        self.assertEqual(self.sync("detect", "--config", str(replay)), 2)

    def test_unknown_target_is_usage_error(self) -> None:
        self.assertEqual(self.sync("detect", "--target", "Nope"), 2)
        self.assertIn("no target Nope", self.stdout)

    def test_missing_upstream_ref_fails(self) -> None:
        self.assertEqual(self.sync("detect", "--config", str(self.config_file(upstream_ref="v9.9.9"))), 1)
        self.assertIn("no branch or tag v9.9.9", self.stdout)


class RegenerateTest(RegenerateCase):
    def test_first_dev_shape_and_trailers(self) -> None:
        self.assertEqual(self.sync("regenerate"), 0)
        dev = self.tip(self.origin, "DEV")
        self.assertIsNone(self.tip(self.origin, "DEV-previous"))
        chain = self.dev_chain("DEV")
        # Newest first: 2 replayed commits (the hand-made rename of ci/cosmyx is skipped), the rename, upstream.
        self.assertEqual(len(chain), 2 + 1 + 2)
        rename_sha, rename_msg = chain[2]
        self.assertEqual(rename_msg, trailers.rename_message(self.up1, [("ci/cosmyx", self.ci1)]).rstrip("\n"))
        self.assertTrue(rename_msg.endswith(
            f"Cosmyx-Generated: rename\nCosmyx-Upstream: {self.up1}\nCosmyx-Replay: ci/cosmyx={self.ci1}"))
        self.assertEqual(self.run_git(["rev-parse", f"{rename_sha}^"], cwd=self.origin), self.up1)
        self.assertTrue(self.exists(self.origin, dev, ".github_from_upstream/workflows/build_all.yml"))
        self.assertFalse(self.exists(self.origin, dev, ".github/workflows/build_all.yml"))
        self.assertTrue(self.exists(self.origin, dev, SYNC_WORKFLOW))
        self.assertTrue(self.exists(self.origin, dev, "wiki/cosmyx-ci/upstream-sync.md"))
        out = self.outputs()
        self.assertEqual(out["dev_sha"], dev)
        self.assertEqual(out["previous_sha"], "")
        self.assertEqual((out["old_sha"], out["pushed"]), ("", "true"))

    def test_replayed_commits_keep_author_dates_and_message(self) -> None:
        self.sync("regenerate")
        originals = self.run_git(["rev-list", "--reverse", f"{self.ci1}~2..{self.ci1}"], cwd=self.origin).split()
        replayed = self.run_git(["rev-list", "--reverse", "DEV~2..DEV"], cwd=self.origin).split()
        fmt = "--format=%an|%ae|%ad|%cd|%s"
        for old, new in zip(originals, replayed):
            o = self.run_git(["log", "-1", fmt, "--date=raw", old], cwd=self.origin)
            n = self.run_git(["log", "-1", fmt, "--date=raw", new], cwd=self.origin)
            self.assertEqual(o, n)
            self.assertEqual(self.run_git(["log", "-1", "--format=%cn", new], cwd=self.origin),
                             "github-actions[bot]")
            msg = self.run_git(["log", "-1", "--format=%B", new], cwd=self.origin)
            self.assertTrue(msg.endswith(f"Cosmyx-Replayed-From: {old}"), msg)
        # The CI part of the tree is the branch's own, byte for byte.
        for path in (CONFIG, SYNC_WORKFLOW, "scripts/cosmyx/ci/tool.py"):
            self.assertEqual(self.show(self.origin, f"DEV:{path}"), self.show(self.origin, f"{self.ci1}:{path}"))

    def test_unchanged_inputs_skip_without_push(self) -> None:
        self.sync("regenerate")
        dev = self.tip(self.origin, "DEV")
        self.assertEqual(self.sync("regenerate"), 0)
        self.assertIn("Skipped:", self.summary())
        self.assertEqual((self.outputs()["old_sha"], self.outputs()["pushed"]), (dev, "false"))
        self.assertEqual(self.tip(self.origin, "DEV"), dev)
        self.assertIsNone(self.tip(self.origin, "DEV-previous"))

    def test_force_is_deterministic(self) -> None:
        self.sync("regenerate")
        dev = self.tip(self.origin, "DEV")
        self.assertEqual(self.sync("regenerate", "--force"), 0)
        self.assertEqual(self.tip(self.origin, "DEV"), dev)
        self.assertIn("unchanged (same commit)", self.summary())
        self.assertEqual(self.outputs()["pushed"], "false")
        self.assertIsNone(self.tip(self.origin, "DEV-previous"))

    def test_upstream_moved_sets_previous(self) -> None:
        self.sync("regenerate")
        old = self.tip(self.origin, "DEV")
        up2 = self.upstream_commit({"src/c.txt": "c\n"})
        self.assertEqual(self.sync("regenerate"), 0)
        self.assertEqual(self.tip(self.origin, "DEV-previous"), old)
        self.assertEqual(self.outputs()["previous_sha"], old)
        self.assertEqual((self.outputs()["old_sha"], self.outputs()["pushed"]), (old, "true"))
        new = self.tip(self.origin, "DEV")
        self.assertTrue(self.run_git(["merge-base", "--is-ancestor", up2, new], cwd=self.origin) == "")
        self.assertIn(f"Cosmyx-Upstream: {up2}", self.dev_chain("DEV")[2][1])

    def test_ci_moved_and_deleting_a_file(self) -> None:
        self.sync("regenerate")
        ci2 = self.ci_commit({"wiki/cosmyx-ci/upstream-sync.md": None})
        self.assertEqual(self.sync("regenerate"), 0)
        dev = self.tip(self.origin, "DEV")
        self.assertFalse(self.exists(self.origin, dev, "wiki/cosmyx-ci/upstream-sync.md"))
        self.assertIn(f"Cosmyx-Replay: ci/cosmyx={ci2}", self.dev_chain("DEV")[3][1])

    def test_upstream_without_github_folder(self) -> None:
        self.upstream_commit({".github/workflows/build_all.yml": None})
        self.assertEqual(self.sync("regenerate"), 0)
        rename = self.dev_chain("DEV")[2][0]
        self.assertEqual(self.run_git(["rev-parse", f"{rename}^{{tree}}"], cwd=self.origin),
                         self.run_git(["rev-parse", f"{rename}^^{{tree}}"], cwd=self.origin))

    def test_upstream_force_push_still_regenerates(self) -> None:
        self.sync("regenerate")
        # Upstream rewrites the commit ci/cosmyx was cut from.
        self.checkout(f"{self.up1}~1", new_branch="main")
        rewritten = self.commit({"src/b.txt": "b-rewritten\n"}, "Upstream second, rewritten")
        self.push(self.upstream, rewritten, "main")
        self.assertEqual(self.sync("regenerate"), 0, self.stdout)
        dev = self.tip(self.origin, "DEV")
        self.assertEqual(self.show(self.origin, f"{dev}:src/b.txt"), "b-rewritten")
        self.assertTrue(self.exists(self.origin, dev, SYNC_WORKFLOW))

    def test_rename_target_already_upstream_fails(self) -> None:
        self.sync("regenerate")
        dev = self.tip(self.origin, "DEV")
        self.upstream_commit({".github_from_upstream/x.txt": "x\n"})
        self.assertEqual(self.sync("regenerate"), 1)
        self.assertIn(".github_from_upstream", self.stdout)
        self.assertEqual(self.tip(self.origin, "DEV"), dev)
        self.assertEqual(self.outputs()["problem"], "sync-replay-failed")

    def test_merge_commit_in_replay_is_refused(self) -> None:
        self.sync("regenerate")
        dev = self.tip(self.origin, "DEV")
        self.checkout(self.ci1, new_branch="side")
        side = self.commit({"scripts/cosmyx/ci/side.py": "x\n"}, "side")
        self.checkout(self.ci1, new_branch="ci/cosmyx")
        self.commit({"scripts/cosmyx/ci/main.py": "y\n"}, "main")
        self.run_git(["merge", "-q", "--no-ff", "-m", "merge side", side], cwd=self.work)
        self.push(self.origin, self.run_git(["rev-parse", "HEAD"], cwd=self.work), "ci/cosmyx")
        self.assertEqual(self.sync("regenerate"), 1)
        self.assertIn("merge commits", self.stdout)
        self.assertEqual(self.tip(self.origin, "DEV"), dev)

    def test_disallowed_path_is_refused(self) -> None:
        self.ci_commit({"src/hack.cpp": "int x;\n"})
        self.assertEqual(self.sync("regenerate"), 1)
        self.assertIn("src/hack.cpp", self.stdout)
        self.assertIsNone(self.tip(self.origin, "DEV"))

    def test_root_changelog_is_refused(self) -> None:
        self.ci_commit({"CHANGELOG.md": "x\n"})
        self.assertEqual(self.sync("regenerate"), 1)

    def test_listed_decision_is_replayed(self) -> None:
        # The list is read from the branch tip, so the commit adding the
        # decision may come before the commit listing its number.
        self.ci_commit({"wiki/decisions/0253-other.md": "x\n"})
        self.ci_commit({CONFIG: targets_json(decisions=("0243", "0253"))})
        self.assertEqual(self.sync("regenerate"), 0)
        self.assertTrue(self.exists(self.origin, self.tip(self.origin, "DEV"), "wiki/decisions/0253-other.md"))

    def test_unlisted_decision_is_refused(self) -> None:
        self.ci_commit({CONFIG: targets_json(decisions=("0243",))})
        self.ci_commit({"wiki/decisions/0253-other.md": "x\n"})
        self.assertEqual(self.sync("regenerate"), 1)
        self.assertIn("wiki/decisions/0253-other.md", self.stdout)
        self.assertIn("0243", self.stdout)
        self.assertIsNone(self.tip(self.origin, "DEV"))

    def test_decision_without_any_list_is_refused(self) -> None:
        self.ci_commit({"wiki/decisions/0243-other.md": "x\n"})
        self.assertEqual(self.sync("regenerate"), 1)
        self.assertIn("wiki/decisions/0243-other.md", self.stdout)

    def test_path_existing_upstream_is_refused_case_insensitively(self) -> None:
        self.upstream_commit({"wiki/Cosmyx-CI/Upstream-Sync.md": "upstream\n"})
        self.assertEqual(self.sync("regenerate"), 1)
        self.assertIn("which upstream has", self.stdout)

    def test_safety_refusal_without_sync_workflow(self) -> None:
        self.sync("regenerate")
        dev = self.tip(self.origin, "DEV")
        self.ci_commit({SYNC_WORKFLOW: None})
        self.assertEqual(self.sync("regenerate"), 3)
        self.assertEqual(self.tip(self.origin, "DEV"), dev)
        self.assertEqual(self.outputs()["problem"], "sync-safety-refused")

    def test_safety_refusal_without_a_dispatched_workflow(self) -> None:
        # Upstream is the default branch: the dispatched workflows are read from it, so every target keeps them.
        self.assertEqual(regen.REQUIRED_PATHS, (SYNC_WORKFLOW, ".github/workflows/dev.yml",
                                                ".github/workflows/build.yml", CONFIG))
        for path in (".github/workflows/dev.yml", ".github/workflows/build.yml"):
            with self.subTest(path=path):
                self.ci_commit({path: None})
                self.assertEqual(self.sync("regenerate", "--dry-run"), 3)
                self.assertIn(path, self.stdout)
                self.ci_commit({path: "name: restored\n"})

    def test_safety_refusal_in_dry_run_too(self) -> None:
        self.ci_commit({SYNC_WORKFLOW: None})
        self.assertEqual(self.sync("regenerate", "--dry-run"), 3)

    def test_dry_run_pushes_nothing_and_keep_local(self) -> None:
        # --keep-local writes into the repository the command runs from: the scratch clone here.
        previous_cwd = os.getcwd()
        os.chdir(self.work)
        self.addCleanup(os.chdir, previous_cwd)
        self.assertEqual(self.sync("regenerate", "--dry-run", "--keep-local", "refs/cosmyx/new-dev"), 0)
        self.assertIsNone(self.tip(self.origin, "DEV"))
        kept = self.run_git(["rev-parse", "refs/cosmyx/new-dev"], cwd=self.work)
        self.assertEqual(kept, self.outputs()["dev_sha"])
        self.assertEqual(self.outputs()["pushed"], "false")
        self.assertIn("dry run", self.summary())

    def test_lease_failure_leaves_dev_alone(self) -> None:
        self.sync("regenerate")
        self.upstream_commit({"src/c.txt": "c\n"})
        intruder = self.ci_commit({"scripts/cosmyx/ci/other.py": "z\n"}, branch="ci/cosmyx")
        real_build = regen.build

        def racing_build(*args, **kwargs):
            result = real_build(*args, **kwargs)
            self.push(self.origin, intruder, "DEV")  # someone pushes DEV meanwhile
            return result

        with mock.patch.object(regen, "build", racing_build):
            self.assertEqual(self.sync("regenerate"), 1)
        self.assertIn("lease", self.stdout)
        self.assertEqual(self.tip(self.origin, "DEV"), intruder)

    def test_replay_list_change_is_followed(self) -> None:
        # ci/extra: its own rename commit on the upstream base, then one commit of its own.
        self.checkout(self.up1, new_branch="ci/extra")
        self.run_git(["mv", ".github", ".github_from_upstream"], cwd=self.work)
        self.commit({}, "rename\n\nCosmyx-Generated: rename\nCosmyx-Upstream: x\nCosmyx-Replay: none")
        self.push(self.origin, self.commit({"scripts/cosmyx/ci/extra/only.py": "e\n"}, "extra only"), "ci/extra")
        # ci/cosmyx now lists it, but the checkout's list (the one given) does not yet.
        self.ci_commit({CONFIG: targets_json(("ci/cosmyx", "ci/extra"))})
        self.assertEqual(self.sync("regenerate"), 0, self.stdout)
        dev = self.tip(self.origin, "DEV")
        self.assertTrue(self.exists(self.origin, dev, "scripts/cosmyx/ci/extra/only.py"))
        rename = self.dev_chain("DEV")[4][1]
        self.assertTrue(rename.endswith("Cosmyx-Replay: ci/extra=" + self.tip(self.origin, "ci/extra")), rename)


class BuiltOutputsTest(RegenerateCase):
    """Regenerate names what the target was built on; the later steps of the run read it first."""

    def move_tag(self) -> str:
        """DEV built on v1.2.3, then the replayed branch moves it to v1.2.4; returns the v1.2.4 commit."""
        self.upstream_tag(self.up1, "v1.2.3")
        up2 = self.upstream_commit({"src/c.txt": "c\n"})
        self.upstream_tag(up2, "v1.2.4")
        self.old = str(self.config_file(upstream_ref="v1.2.3"))
        self.ci_commit({CONFIG: targets_json(upstream_ref="v1.2.3")})
        self.assertEqual(self.sync("regenerate", "--config", self.old), 0, self.stdout)
        self.ci_commit({CONFIG: targets_json(upstream_ref="v1.2.4")}, "ci: move DEV to v1.2.4")
        return up2

    def test_tag_move_outputs_the_new_reference_commit_and_ci_branch(self) -> None:
        up2 = self.move_tag()
        built = self.tmp / "built" / "sync-targets.json"
        self.outputs_file.write_text("", encoding="utf-8")
        self.assertEqual(self.sync("regenerate", "--config", self.old, "--built-config", str(built)), 0, self.stdout)
        out = self.outputs()
        ci = self.tip(self.origin, "ci/cosmyx")
        self.assertEqual((out["upstream_ref"], out["upstream_sha"]), ("v1.2.4", up2))
        self.assertEqual((out["ci_branch"], out["ci_sha"]), ("ci/cosmyx", ci))
        self.assertEqual(out["config"], str(built))
        # The file of the built tip, byte for byte (show() strips the final newline).
        self.assertEqual(built.read_text(encoding="utf-8").rstrip("\n"), self.show(self.origin, f"DEV:{CONFIG}"))
        self.assertEqual(json.loads(built.read_text(encoding="utf-8"))["targets"][0]["upstream_ref"], "v1.2.4")

    def test_skipped_regeneration_outputs_the_running_inputs_and_no_config(self) -> None:
        self.sync("regenerate")
        self.outputs_file.write_text("", encoding="utf-8")
        built = self.tmp / "built.json"
        self.assertEqual(self.sync("regenerate", "--built-config", str(built)), 0, self.stdout)
        out = self.outputs()
        self.assertEqual((out["upstream_ref"], out["upstream_sha"]), ("main", self.up1))
        self.assertEqual((out["ci_branch"], out["ci_sha"]), ("ci/cosmyx", self.tip(self.origin, "ci/cosmyx")))
        self.assertNotIn("config", out)
        self.assertFalse(built.exists())

    def test_no_config_output_without_the_option(self) -> None:
        self.assertEqual(self.sync("regenerate"), 0, self.stdout)
        self.assertNotIn("config", self.outputs())

    def test_failed_regeneration_names_nothing_built(self) -> None:
        # The later steps then fall back to detect's outputs.
        self.ci_commit({"src/hack.cpp": "x\n"})
        self.assertEqual(self.sync("regenerate", "--built-config", str(self.tmp / "b.json")), 1)
        out = self.outputs()
        for key in ("upstream_ref", "upstream_sha", "ci_branch", "ci_sha", "config"):
            self.assertNotIn(key, out)


class FailureReportTest(RegenerateCase):
    def test_failure_is_reported_through_outputs_only(self) -> None:
        self.ci_commit({"src/hack.cpp": "x\n"})
        with mock.patch.object(sync, "make_github", side_effect=AssertionError("GitHub called")):
            self.assertEqual(self.sync("regenerate"), 1)
        out = self.outputs()
        self.assertEqual(out["problem"], "sync-replay-failed")
        self.assertIn("DEV regeneration failed", out["notify_summary"])
        self.assertIn("src/hack.cpp", out["notify_summary"])

    def test_repo_option_is_gone(self) -> None:
        self.assertEqual(self.sync("regenerate", "--repo", "Owner/Repo"), 2)


class RenameValidityTest(RegenerateCase):
    """Contract 1.5 as amended: the rename trailer counts only on the real rename commit."""

    FORGED = "ci: explain the trailer\n\nCosmyx-Generated: rename"

    def valid(self, commit: str) -> bool:
        repo = WorkRepo(self.origin, lambda: None)
        parents = self.run_git(["rev-list", "--parents", "-n", "1", commit], cwd=self.origin).split()[1:]
        message = self.run_git(["log", "-1", "--format=%B", commit], cwd=self.origin)
        return regen.is_valid_rename(repo, commit, parents, message)

    def test_hand_made_rename_is_valid(self) -> None:
        rename = self.run_git(["rev-parse", f"{self.ci1}~2"], cwd=self.origin)
        self.assertTrue(self.valid(rename))

    def test_trailer_on_a_feature_commit_is_not_valid(self) -> None:
        forged = self.ci_commit({"scripts/cosmyx/ci/doc.py": "d\n"}, self.FORGED)
        self.assertFalse(self.valid(forged))

    def test_rename_with_an_extra_change_is_not_valid(self) -> None:
        self.checkout(self.up1, new_branch="other")
        self.run_git(["mv", ".github", ".github_from_upstream"], cwd=self.work)
        sha = self.commit({"src/extra.txt": "x\n"}, self.FORGED)
        self.push(self.origin, sha, "other")
        self.assertFalse(self.valid(sha))

    def test_empty_trailer_commit_on_a_cosmyx_commit_is_not_valid(self) -> None:
        # Upstream without .github: the rename changes nothing, so an empty
        # commit looks like one; only the parent check tells it is not upstream.
        up2 = self.upstream_commit({".github/workflows/build_all.yml": None})
        self.make_ci(up2, branch="ci/bare")
        self.assertTrue(self.valid(self.run_git(["rev-parse", "ci/bare~2"], cwd=self.origin)))
        forged = self.ci_commit({}, self.FORGED, branch="ci/bare")
        self.assertFalse(self.valid(forged))

    def test_forged_trailer_is_replayed_and_detect_is_not_fooled(self) -> None:
        self.ci_commit({"scripts/cosmyx/ci/doc.py": "d\n"}, self.FORGED)
        self.assertEqual(self.sync("regenerate"), 0, self.stdout)
        dev = self.tip(self.origin, "DEV")
        self.assertTrue(self.exists(self.origin, dev, "scripts/cosmyx/ci/doc.py"))
        self.assertTrue(self.exists(self.origin, dev, "scripts/cosmyx/ci/tool.py"))
        # The replayed forged commit is DEV's tip; detect reads the real rename below it.
        self.assertEqual(self.sync("detect"), 0)
        self.assertEqual(self.outputs()["changed"], "false")

    def test_merge_after_the_rename_is_still_refused(self) -> None:
        self.checkout(self.ci1, new_branch="side")
        side = self.commit({"scripts/cosmyx/ci/side.py": "x\n"}, "side")
        self.checkout(self.ci1, new_branch="ci/cosmyx")
        self.commit({"scripts/cosmyx/ci/main.py": "y\n"}, "main")
        self.run_git(["merge", "-q", "--no-ff", "-m", "merge side", side], cwd=self.work)
        self.push(self.origin, self.run_git(["rev-parse", "HEAD"], cwd=self.work), "ci/cosmyx")
        self.assertEqual(self.sync("regenerate"), 1)
        self.assertIn("merge commits", self.stdout)



class TargetTest(RegenerateCase):
    """Targets of the sync targets file: a tag target and a second branch target (decision 0254)."""

    def test_tag_target_is_built_on_the_peeled_tag_commit(self) -> None:
        self.upstream_tag(self.up1, "v1.2.3")
        self.upstream_commit({"src/after.txt": "a\n"})
        config = str(self.config_file(upstream_ref="v1.2.3"))
        # The replayed branch carries the same targets file: the built one is followed.
        self.ci_commit({CONFIG: targets_json(upstream_ref="v1.2.3")})
        self.assertEqual(self.sync("detect", "--config", config), 0)
        out = self.outputs()
        self.assertEqual((out["upstream_sha"], out["upstream_kind"], out["upstream_ref"]), (self.up1, "tag", "v1.2.3"))
        self.assertEqual(self.sync("regenerate", "--config", config), 0, self.stdout)
        dev = self.tip(self.origin, "DEV")
        self.assertFalse(self.exists(self.origin, dev, "src/after.txt"))
        rename = next(sha for sha, message in self.dev_chain("DEV") if "Cosmyx-Generated: rename" in message)
        self.assertEqual(self.run_git(["rev-parse", f"{rename}^"], cwd=self.origin), self.up1)

    def test_tag_target_only_moves_with_its_replay_or_its_tag(self) -> None:
        self.upstream_tag(self.up1, "v1.2.3", annotated=False)
        config = str(self.config_file(upstream_ref="v1.2.3"))
        self.ci_commit({CONFIG: targets_json(upstream_ref="v1.2.3")})
        self.assertEqual(self.sync("regenerate", "--config", config), 0, self.stdout)
        # Upstream main moves: the pinned target does not.
        up2 = self.upstream_commit({"src/c.txt": "c\n"})
        self.sync("detect", "--config", config)
        self.assertEqual(self.outputs()["changed"], "false")
        # Its replayed branch moves: it does.
        self.ci_commit({"scripts/cosmyx/ci/tool.py": "print('v2')\n"})
        self.sync("detect", "--config", config)
        self.assertEqual(self.outputs()["changed"], "true")
        self.assertEqual(self.sync("regenerate", "--config", config), 0, self.stdout)
        # The configured tag changes: it does too.
        self.upstream_tag(up2, "v1.2.4")
        newer = str(self.config_file(upstream_ref="v1.2.4"))
        self.sync("detect", "--config", newer)
        self.assertEqual((self.outputs()["changed"], self.outputs()["upstream_sha"]), ("true", up2))

    def test_tag_moved_by_the_replayed_branch_is_reported_as_built(self) -> None:
        self.upstream_tag(self.up1, "v1.2.3")
        up2 = self.upstream_commit({"src/c.txt": "c\n"})
        self.upstream_tag(up2, "v1.2.4")
        old = str(self.config_file(upstream_ref="v1.2.3"))
        self.ci_commit({CONFIG: targets_json(upstream_ref="v1.2.4")}, "ci: move DEV to v1.2.4")
        self.assertEqual(self.sync("regenerate", "--config", old), 0, self.stdout)
        # The step output and the summary name the reference the target was built on, not the running one.
        self.assertEqual(self.outputs()["upstream_ref"], "v1.2.4")
        self.assertIn(f"Upstream `v1.2.4` `{up2[:12]}`", self.summary())
        self.assertIn("building again", self.stdout)

    def test_name_both_branch_and_tag_is_refused(self) -> None:
        self.upstream_tag(self.up1, "main")
        self.assertEqual(self.sync("detect"), 1)
        self.assertIn("both a branch and a tag", self.stdout)

    def test_each_target_writes_its_own_branches(self) -> None:
        upstream_target = {"branch": "Upstream", "upstream_ref": "main", "replay": ["ci/cosmyx"],
                           "previous": "Upstream-previous"}
        path = self.tmp / "two.json"
        path.write_text(targets_json(extra=[upstream_target]), encoding="utf-8")
        self.assertEqual(self.sync("regenerate", "--config", str(path), "--target", "Upstream"), 0, self.stdout)
        self.assertIsNotNone(self.tip(self.origin, "Upstream"))
        self.assertIsNone(self.tip(self.origin, "DEV"))
        self.upstream_commit({"src/c.txt": "c\n"})
        self.assertEqual(self.sync("regenerate", "--config", str(path), "--target", "Upstream"), 0, self.stdout)
        self.assertIsNotNone(self.tip(self.origin, "Upstream-previous"))
        self.assertIsNone(self.tip(self.origin, "DEV-previous"))

    def test_failure_summary_names_the_target(self) -> None:
        upstream_target = {"branch": "Upstream", "upstream_ref": "main", "replay": ["ci/cosmyx"],
                           "previous": "Upstream-previous"}
        path = self.tmp / "two.json"
        path.write_text(targets_json(extra=[upstream_target]), encoding="utf-8")
        self.ci_commit({"src/hack.cpp": "x\n"})
        self.assertEqual(self.sync("regenerate", "--config", str(path), "--target", "Upstream"), 1)
        self.assertTrue(self.outputs()["notify_summary"].startswith("Upstream regeneration failed"))


class TargetsCommandTest(RegenerateCase):
    def test_lists_the_target_names(self) -> None:
        upstream_target = {"branch": "Upstream", "upstream_ref": "main", "replay": ["ci/cosmyx"],
                           "previous": "Upstream-previous"}
        path = self.tmp / "two.json"
        path.write_text(targets_json(extra=[upstream_target]), encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(sync.main(["targets", "--config", str(path)]), 0)
        self.assertEqual(json.loads(self.outputs()["names"]), ["DEV", "Upstream"])
        self.assertIn("| `Upstream` | `main` |", self.summary())

    def test_broken_file_is_usage_error(self) -> None:
        path = self.tmp / "bad.json"
        path.write_text("{", encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(sync.main(["targets", "--config", str(path)]), 2)


if __name__ == "__main__":
    unittest.main()
