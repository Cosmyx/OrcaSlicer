"""Tests for integration.py and integration.yml: the integration branch and the in-memory merge test (decision 0255)."""

from __future__ import annotations

import io
import json
import os
import re
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Dict, List, Optional
from unittest import mock

from test_sync_support import CI_DIR, SyncCase

sys.path.insert(0, str(CI_DIR))

import common  # noqa: E402
import integration  # noqa: E402
import notify  # noqa: E402
from sync_lib.github import PullRequest  # noqa: E402
from sync_lib.gitops import Remote, WorkRepo  # noqa: E402

try:
    import yaml
except ImportError:  # pragma: no cover - the Linux tests job installs it
    yaml = None

REPO = "Owner/Repo"
WORKFLOW = common.repo_root() / ".github" / "workflows" / "integration.yml"
BRANCH = "integration/2.5.3-1"


class IntegrationCase(SyncCase):
    def setUp(self) -> None:
        super().setUp()
        self.commit({"src/a.txt": "a1\n", "src/b.txt": "b1\n", "src/c.txt": "c1\n"}, "Initial DEV")
        self.dev = self.commit({"src/d.txt": "d1\n"}, "DEV second")
        self.push(self.origin, self.dev, "DEV")
        self.pulls: List[PullRequest] = []
        self.fake = mock.Mock()
        self.fake.open_pulls.side_effect = lambda base: [p for p in self.pulls if p.base == base]
        self.order: Optional[Path] = None

    def pr(self, number: int, branch: str, files: Dict[str, Optional[str]], on: Optional[str] = None,
           title: Optional[str] = None) -> str:
        self.checkout(on or self.dev, new_branch=branch)
        sha = self.commit(files, f"feat: pull request {number}")
        self.push(self.origin, sha, branch)
        self.run_git(["push", "-q", "-f", str(self.origin), f"{sha}:refs/pull/{number}/head"], cwd=self.work)
        self.pulls.append(PullRequest(number, f"https://example.invalid/pull/{number}", branch, sha, REPO, "DEV",
                                      title or f"Pull request {number}"))
        return sha

    def order_file(self, rows: List[dict]) -> Path:
        self.order = self.tmp / "branches.json"
        self.order.write_text(json.dumps({"branches": rows}), encoding="utf-8")
        return self.order

    def refs(self) -> Dict[str, str]:
        out = self.run_git(["for-each-ref", "--format=%(refname) %(objectname)"], cwd=self.origin)
        return dict(line.split(" ", 1) for line in out.splitlines())

    def check(self, *extra: str, version: str = "2.5.3-1") -> int:
        args = ["check", "--version", version, "--origin", str(self.origin), "--repo", REPO, *extra]
        if self.order is not None and "--order-file" not in extra:
            args += ["--order-file", str(self.order)]
        with mock.patch.object(integration, "make_github", return_value=self.fake), \
                redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            code = integration.main(args)
        self.stdout = out.getvalue()
        return code

    def items(self) -> Dict[int, dict]:
        return {int(i["id"]): i["details"] for i in self.notify_items()}


class MergeTest(IntegrationCase):
    def test_clean_pr_merges_directly_and_nothing_else_is_pushed(self) -> None:
        self.pr(10, "feat/one", {"src/new.txt": "n\n"}, title="feat: one")
        before = self.refs()
        self.assertEqual(self.check(), 0, self.stdout)
        after = self.refs()
        # The only ref the run wrote is the integration branch, at the DEV tip.
        self.assertEqual({k: v for k, v in after.items() if before.get(k) != v}, {f"refs/heads/{BRANCH}": self.dev})
        self.assertEqual(self.items()[10], {"head": "feat/one", "parent_pr": None, "mergeable": True,
                                            "conflict_files": [], "conflicts_with": []})
        summary = self.summary()
        self.assertIn("#### Merge directly without conflict (1)", summary)
        self.assertIn("- #10 feat: one (`feat/one`)", summary)
        self.assertIn("#### Conflicts (0)", summary)
        self.assertEqual(json.loads(self.outputs()["mergeable"]), [10])

    def test_conflict_alone_with_dev(self) -> None:
        self.pr(11, "feat/clash", {"src/a.txt": "pr\n"})
        self.checkout(self.dev, new_branch="DEV")
        self.dev = self.commit({"src/a.txt": "dev\n"}, "DEV moves a")
        self.push(self.origin, self.dev, "DEV")
        self.assertEqual(self.check(), 0, self.stdout)
        self.assertEqual(self.items()[11], {"head": "feat/clash", "parent_pr": None, "mergeable": False,
                                            "conflict_files": ["src/a.txt"], "conflicts_with": []})
        self.assertIn("conflicts alone with DEV in `src/a.txt`", self.summary())
        self.assertEqual(json.loads(self.outputs()["conflicts"]), [11])

    def test_conflict_only_cumulatively_is_skipped_and_the_next_ones_go_on(self) -> None:
        self.pr(20, "feat/first", {"src/b.txt": "first\n"})
        self.pr(21, "feat/second", {"src/b.txt": "second\n"})
        self.pr(22, "feat/third", {"src/c.txt": "third\n"})
        self.assertEqual(self.check(), 0, self.stdout)
        items = self.items()
        self.assertTrue(items[20]["mergeable"])
        self.assertEqual(items[21], {"head": "feat/second", "parent_pr": None, "mergeable": False,
                                     "conflict_files": ["src/b.txt"], "conflicts_with": [20]})
        self.assertTrue(items[22]["mergeable"])
        self.assertIn("merges alone, conflicts only after #20 in `src/b.txt`", self.summary())

    def test_stacked_pr_names_its_parent(self) -> None:
        parent = self.pr(30, "feat/base", {"src/base.txt": "base\n"})
        self.pr(31, "feat/child", {"src/base.txt": "base\nchild\n"}, on=parent)
        self.assertEqual(self.check(), 0, self.stdout)
        items = self.items()
        self.assertIsNone(items[30]["parent_pr"])
        self.assertEqual(items[31]["parent_pr"], 30)
        self.assertTrue(items[31]["mergeable"])
        self.assertIn("stacked on #30", self.summary())

    def test_stacked_child_of_a_conflicting_parent(self) -> None:
        parent = self.pr(32, "feat/base", {"src/a.txt": "pr\n"})
        self.pr(33, "feat/child", {"src/child.txt": "c\n"}, on=parent)
        self.checkout(self.dev, new_branch="DEV")
        self.dev = self.commit({"src/a.txt": "dev\n"}, "DEV moves a")
        self.push(self.origin, self.dev, "DEV")
        self.assertEqual(self.check(), 0, self.stdout)
        items = self.items()
        self.assertEqual(items[33]["conflict_files"], ["src/a.txt"])
        self.assertEqual((items[33]["mergeable"], items[33]["parent_pr"]), (False, 32))

    def test_listed_prs_first_in_list_order_unlisted_last_by_number(self) -> None:
        self.pr(5, "feat/unlisted", {"src/b.txt": "five\n"})
        self.pr(11, "feat/eleven", {"src/c.txt": "eleven\n"})
        self.pr(12, "feat/twelve", {"src/b.txt": "twelve\n"})
        # Listed by number (12) and by branch name (11, no pr number yet).
        self.order_file([{"name": "feat/twelve", "pr": 12, "parent": "DEV", "bundle": 8},
                         {"name": "feat/eleven", "parent": "DEV", "bundle": 8}])
        self.assertEqual(self.check(), 0, self.stdout)
        items = self.items()
        self.assertEqual(list(items), [12, 11, 5])
        self.assertTrue(items[12]["mergeable"])
        self.assertEqual(items[5]["conflicts_with"], [12])
        self.assertIn("(2 listed)", self.summary())

    def test_order_is_read_from_dev_then_from_the_order_branch(self) -> None:
        self.pr(1, "feat/a", {"src/b.txt": "a\n"})
        self.pr(2, "feat/b", {"src/b.txt": "b\n"})
        self.checkout(self.dev, new_branch="ci/cosmyx-integrate")
        listing = self.commit({integration.ORDER_PATH: json.dumps({"branches": [{"name": "feat/b", "pr": 2}]})},
                              "order")
        self.push(self.origin, listing, "ci/cosmyx-integrate")
        self.assertEqual(self.check(), 0, self.stdout)
        self.assertEqual(self.items()[1]["conflicts_with"], [2])
        self.assertIn(f"ci/cosmyx-integrate:{integration.ORDER_PATH}", self.summary())

    def test_missing_order_falls_back_to_numbers(self) -> None:
        self.pr(2, "feat/b", {"src/b.txt": "b\n"})
        self.pr(1, "feat/a", {"src/b.txt": "a\n"})
        self.assertEqual(self.check("--order-ref", "nope"), 0, self.stdout)
        self.assertEqual(list(self.items()), [1, 2])
        self.assertIn("Merge order: none (", self.summary())

    def test_pull_requests_to_other_bases_are_ignored_and_unfetchable_ones_reported(self) -> None:
        self.pr(40, "feat/x", {"src/x.txt": "x\n"})
        self.pulls.append(PullRequest(41, "u", "feat/other", "0" * 40, REPO, "Upstream", "other base"))
        self.pulls.append(PullRequest(42, "u", "feat/gone", "0" * 40, REPO, "DEV", "gone"))
        self.assertEqual(self.check(), 0, self.stdout)
        # The other base is ignored; the unfetchable one keeps its item, untested (decision 0255).
        self.assertEqual(list(self.items()), [40, 42])
        self.assertIsNone(self.items()[42]["mergeable"])
        self.assertIn("#### Not tested (1)", self.summary())
        self.assertIn("#42 gone (`feat/gone`): its head could not be fetched", self.summary())

    def test_unrelated_history_is_reported_not_raised(self) -> None:
        self.run_git(["checkout", "-q", "--orphan", "lonely"], cwd=self.work)
        self.run_git(["rm", "-rq", "--cached", "."], cwd=self.work)
        sha = self.commit({"other.txt": "o\n"}, "unrelated")
        self.run_git(["push", "-q", "-f", str(self.origin), f"{sha}:refs/pull/50/head"], cwd=self.work)
        self.pulls.append(PullRequest(50, "u", "lonely", sha, REPO, "DEV", "lonely"))
        self.assertEqual(self.check(), 0, self.stdout)
        self.assertFalse(self.items()[50]["mergeable"])
        self.assertIn("git could not merge it", self.summary())


class MergeAttributesTest(IntegrationCase):
    """merge=union in the target's .gitattributes applies in the bare scratch repository (decision 0261)."""

    def setUp(self) -> None:
        super().setUp()
        self.checkout(self.dev, new_branch="DEV")
        self.dev = self.commit({".gitattributes": "*.jsonl merge=union\nCHANGELOG.md merge=union\n",
                                "trad/fr.jsonl": '{"msgid": "a"}\n', "CHANGELOG.md": "# Changelog\n\n### CI\n- one\n"},
                               "DEV merges appended files by union")
        self.push(self.origin, self.dev, "DEV")
        self.one = self.pr(30, "feat/one", {"trad/fr.jsonl": '{"msgid": "a"}\n{"msgid": "b"}\n',
                                            "CHANGELOG.md": "# Changelog\n\n### CI\n- one\n- two\n"})
        self.two = self.pr(31, "feat/two", {"trad/fr.jsonl": '{"msgid": "a"}\n{"msgid": "c"}\n',
                                            "CHANGELOG.md": "# Changelog\n\n### CI\n- one\n- three\n"})

    def test_parallel_appends_merge_directly(self) -> None:
        self.assertEqual(self.check(), 0, self.stdout)
        for number in (30, 31):
            self.assertTrue(self.items()[number]["mergeable"], self.items())
        self.assertIn("#### Merge directly without conflict (2)", self.summary())
        self.assertIn("#### Conflicts (0)", self.summary())

    def test_the_bare_scratch_repository_needs_the_target_tree(self) -> None:
        with WorkRepo.create() as repo:
            repo.git(["fetch", "-q", str(self.origin), "refs/heads/*:refs/heads/*"])
            first = integration.merge(repo, self.dev, self.one)
            self.assertIsNotNone(first.tree)
            state = repo.out(["commit-tree", first.tree, "-p", self.dev, "-p", self.one, "-m", "one"],
                             env=integration.MERGE_ENV)
            stacked = integration.merge(repo, state, self.two)
            self.assertIsNotNone(stacked.tree, stacked)
            self.assertEqual(repo.out(["show", f"{stacked.tree}:trad/fr.jsonl"]).splitlines(),
                             ['{"msgid": "a"}', '{"msgid": "b"}', '{"msgid": "c"}'])
            # Control: the same merge without attr.tree reads no attributes and conflicts.
            bare = repo.git(["merge-tree", "--write-tree", "--name-only", "--no-messages", state,
                             self.two], check=False)
            self.assertEqual(bare.returncode, 1, bare.stdout)
            self.assertEqual(set(bare.stdout.split()[1:]), {"CHANGELOG.md", "trad/fr.jsonl"})


class BranchTest(IntegrationCase):
    def test_dry_run_pushes_nothing(self) -> None:
        self.pr(10, "feat/one", {"src/new.txt": "n\n"})
        before = self.refs()
        self.assertEqual(self.check("--dry-run"), 0, self.stdout)
        self.assertEqual(self.refs(), before)
        self.assertIn("would be created", self.summary())
        self.assertTrue(json.loads(self.outputs()["notify_context"])["dry_run"])

    def test_existing_branch_behind_dev_is_moved(self) -> None:
        old = self.run_git(["rev-parse", "HEAD~1"], cwd=self.work)
        self.push(self.origin, old, BRANCH)
        self.assertEqual(self.check(), 0, self.stdout)
        self.assertEqual(self.tip(self.origin, BRANCH), self.dev)
        self.assertIn("moved at DEV", self.summary())

    def test_up_to_date_branch_is_left(self) -> None:
        self.push(self.origin, self.dev, BRANCH)
        with mock.patch.object(WorkRepo, "push", side_effect=AssertionError("pushed")):
            self.assertEqual(self.check(), 0, self.stdout)
        self.assertIn("already at DEV", self.summary())

    def test_branch_with_commits_not_in_dev_is_never_moved(self) -> None:
        self.checkout(self.dev, new_branch="integ")
        extra = self.commit({"src/fix.txt": "fix\n"}, "integration fix")
        self.push(self.origin, extra, BRANCH)
        self.pr(10, "feat/one", {"src/new.txt": "n\n"})
        self.assertEqual(self.check(), 0, self.stdout)
        self.assertEqual(self.tip(self.origin, BRANCH), extra)
        self.assertIn("not moved: it holds 1 commit(s) that DEV does not have", self.summary())
        self.assertIn("#### Merge directly without conflict (1)", self.summary())

    def test_push_is_leased_on_the_tip_read(self) -> None:
        self.push(self.origin, self.run_git(["rev-parse", "HEAD~1"], cwd=self.work), BRANCH)
        with WorkRepo.create() as repo:
            state = integration.BranchState(BRANCH, "update", "1" * 40)
            result = integration.push_branch(repo, Remote(str(self.origin)), state, self.dev)
        self.assertFalse(result.pushed)
        self.assertIn("push was refused", result.error)
        self.assertNotEqual(self.tip(self.origin, BRANCH), self.dev)

    def test_create_refuses_a_branch_that_appeared_meanwhile(self) -> None:
        self.push(self.origin, self.dev, BRANCH)
        with WorkRepo.create() as repo:
            state = integration.BranchState(BRANCH, "create", None)
            other = self.run_git(["rev-parse", "HEAD~1"], cwd=self.work)
            result = integration.push_branch(repo, Remote(str(self.origin)), state, other)
        self.assertIsNotNone(result.error)
        self.assertEqual(self.tip(self.origin, BRANCH), self.dev)

    def test_failed_push_fails_the_run_after_the_report(self) -> None:
        refused = integration.BranchState(BRANCH, "create", None, error="the push was refused")
        with mock.patch.object(integration, "push_branch", return_value=refused):
            self.assertEqual(self.check(), 1, self.stdout)
        self.assertIn("not pushed: the push was refused", self.summary())
        self.assertIn("notify_items_file", self.outputs())

    def test_dev_moved_since_the_version(self) -> None:
        self.assertEqual(self.check("--dev-sha", "1" * 40), 1)
        self.assertIsNone(self.tip(self.origin, BRANCH))

    def test_bad_versions_are_usage_errors(self) -> None:
        for version in ("", "  ", "a b", "x..y", "bad~1", "end.lock"):
            with self.subTest(version=version):
                self.assertEqual(self.check(version=version), 2)
        self.assertEqual(self.refs(), {"refs/heads/DEV": self.dev})


class ReportTest(unittest.TestCase):
    def test_parse_order_refuses_other_shapes(self) -> None:
        for text in ("{", "[]", '{"branches": {}}', '{"branches": [1]}'):
            with self.subTest(text=text), self.assertRaises(common.CosmyxCIError):
                integration.parse_order(text)

    def test_order_pulls(self) -> None:
        pulls = [PullRequest(n, "u", f"b{n}", "s", REPO, "DEV") for n in (9, 3, 7, 1)]
        ordered, listed = integration.order_pulls(pulls, [{"pr": 7}, {"name": "b9"}, {"pr": True, "name": 5}])
        self.assertEqual([p.number for p in ordered], [7, 9, 1, 3])
        self.assertEqual(listed, {7, 9})

    def test_summary_flattens_titles(self) -> None:
        pull = PullRequest(1, "u", "feat/`x`", "s", REPO, "DEV", "line\n## heading" + "x" * 300)
        line = integration.describe(integration.PullResult(pull))
        self.assertNotIn("\n", line)
        self.assertIn("(`feat/'x'`)", line)
        self.assertLess(len(line), 260)

    def test_notification_accepts_the_items(self) -> None:
        report = integration.Report([integration.PullResult(
            PullRequest(3, "u", "feat/x", "s", REPO, "DEV"), parent=2, stack_clean=False,
            stack_files=("a",), conflicts_with=(1, 2))])
        payload, _ = notify.make_payload("integration-report", json.dumps(integration.notify_items(report)),
                                         "s", json.dumps({"dry_run": True, "version": "1", "target": BRANCH}),
                                         {}, None)
        self.assertEqual(payload["outcome"], "success")
        self.assertEqual(payload["items"][0]["details"]["mergeable"], False)
        self.assertEqual(payload["items"][0]["details"]["conflicts_with"], [1, 2])
        self.assertEqual(payload["items"][0]["details"]["parent_pr"], 2)
        self.assertEqual(payload["context"]["target"], BRANCH)

    def test_approximate_attribution_is_flagged(self) -> None:
        # No earlier pull request could be tied to the conflict: the report
        # lists every one merged before and says it does not know the culprit.
        result = integration.PullResult(PullRequest(3, "u", "feat/x", "s", REPO, "DEV"), stack_clean=False,
                                        stack_files=("a",), conflicts_with=(1, 2), approximate=True)
        self.assertIn("(approximate", integration.describe(result))
        details = integration.notify_items(integration.Report([result]))[0]["details"]
        self.assertEqual(details["attribution"], "approximate")
        self.assertEqual(details["conflicts_with"], [1, 2])
        precise = integration.PullResult(PullRequest(4, "u", "feat/y", "s", REPO, "DEV"), stack_clean=False,
                                         stack_files=("a",), conflicts_with=(1,))
        self.assertNotIn("attribution", integration.notify_items(integration.Report([precise]))[0]["details"])

    def test_notification_refuses_bad_detail_types(self) -> None:
        for details in ({"mergeable": "yes"}, {"conflicts_with": [True]}, {"conflicts_with": ["1"]},
                        {"conflicts_with": 3}):
            with self.subTest(details=details), self.assertRaises(notify.UsageError):
                notify.parse_items(json.dumps([{"kind": "pr", "id": "1", "details": details}]))
        items, _ = notify.parse_items(json.dumps([{"kind": "pr", "id": "1", "details": {"mergeable": None}}]))
        self.assertIsNone(items[0]["details"]["mergeable"])


def _require_yaml() -> None:
    if yaml is None:
        if os.environ.get("COSMYX_REQUIRE_YAML", "").strip() == "1":
            raise AssertionError("PyYAML is required (COSMYX_REQUIRE_YAML=1) but is not installed")
        raise unittest.SkipTest("PyYAML is not installed; the Linux tests job runs these with it")


class WorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.raw = WORKFLOW.read_bytes()
        cls.text = cls.raw.decode("utf-8")

    def setUp(self) -> None:
        _require_yaml()
        self.wf = yaml.safe_load(self.text)
        self.steps = self.wf["jobs"]["integration"]["steps"]
        self.names = [s.get("name") or s.get("uses") for s in self.steps]

    def step(self, name: str) -> dict:
        return next(s for s in self.steps if s.get("name") == name)

    def test_lf_ascii_and_name(self) -> None:
        self.assertNotIn(b"\r", self.raw)
        self.assertTrue(self.raw.isascii())
        self.assertEqual(self.wf["name"], "Cosmyx integration")
        self.assertEqual(self.wf["jobs"]["integration"]["name"], "Integration check")

    def test_dispatch_only_with_its_inputs(self) -> None:
        on = self.wf[True]  # PyYAML reads the key `on` as True
        self.assertEqual(list(on), ["workflow_dispatch"])
        inputs = on["workflow_dispatch"]["inputs"]
        self.assertEqual(set(inputs), {"version", "dry_run"})
        self.assertEqual((inputs["version"]["type"], inputs["version"]["default"]), ("string", ""))
        self.assertEqual((inputs["dry_run"]["type"], inputs["dry_run"]["default"]), ("boolean", True))

    def test_publisher_gate_comes_before_anything_that_acts(self) -> None:
        gate = self.step("Restrict to the release publishers")
        # A re-run keeps github.actor as the first dispatcher: the attempt's
        # triggering_actor is checked too, so a re-run by anyone else is refused.
        self.assertEqual(gate["env"], {"ACTOR": "${{ github.triggering_actor }}", "FIRST_ACTOR": "${{ github.actor }}",
                                       "PUBLISHERS": "${{ vars.RELEASE_PUBLISHER }}"})
        self.assertIn('$JUST release-publisher --actor="$ACTOR" --actor="$FIRST_ACTOR" --publishers="$PUBLISHERS"',
                      gate["run"])
        self.assertNotIn("if", gate)
        first = self.names.index("Restrict to the release publishers")
        self.assertLess(first, self.names.index("Check out DEV"))
        self.assertLess(first, self.names.index("Check the integration"))
        for step in self.steps[:first]:
            self.assertNotIn("secrets.", json.dumps(step))

    def test_only_the_check_step_holds_the_push_token_and_no_step_pushes(self) -> None:
        self.assertNotRegex(self.text, r"git\s+push")
        holders = [s.get("name") for s in self.steps if "UPSTREAM_SYNC_TOKEN" in json.dumps(s)]
        self.assertEqual(holders, ["Check the integration"])
        for step in self.steps:
            if step.get("uses", "").startswith("actions/checkout"):
                self.assertIs(step["with"]["persist-credentials"], False)

    def test_check_runs_the_recipe_with_dry_run_by_default(self) -> None:
        check = self.step("Check the integration")
        self.assertIn("$JUST integration-check --version \"$VERSION\" --dev-sha \"$DEV_SHA\" $args", check["run"])
        self.assertIn('if [ "$DRY_RUN" != "false" ]; then args=--dry-run; fi', check["run"])
        version = self.step("Read the DEV tip and the version")
        self.assertIn("build-plan --root dev-src display-version --mode dev", version["run"])
        self.assertEqual(self.step("Check out DEV")["with"]["ref"], "DEV")

    def test_notify_always_and_never_fails_on_conflicts(self) -> None:
        note = self.step("Notify")
        self.assertEqual(note["if"], "always()")
        self.assertEqual(note["with"]["problem"], "integration-report")
        self.assertIn("integration-report", notify.DONE_PROBLEMS)
        self.assertNotIn("continue-on-error", self.step("Check the integration"))

    def test_permissions_and_concurrency(self) -> None:
        self.assertEqual(self.wf["permissions"], {"contents": "write", "pull-requests": "read", "actions": "read"})
        self.assertEqual(self.wf["concurrency"]["group"], "cosmyx-integration")


class PushScopeTest(unittest.TestCase):
    def test_the_script_pushes_only_the_integration_branch_with_a_lease(self) -> None:
        source = (CI_DIR / "integration.py").read_text(encoding="utf-8")
        pushes = re.findall(r"repo\.push\((.*)\)", source)
        self.assertEqual(pushes, ['origin, [f"{dev}:{ref}"], leases=[(ref, state.old or "")]'])
        self.assertIn('ref = f"refs/heads/{state.name}"', source)
        self.assertNotRegex(source, r'"push"')



class BoundAndAttributionTest(IntegrationCase):
    def test_untested_pull_request_item_carries_the_reason(self) -> None:
        self.pulls.append(PullRequest(42, "https://example.invalid/pull/42", "feat/gone", "0" * 40, REPO, "DEV",
                                      "gone"))
        self.assertEqual(self.check(), 0, self.stdout)
        self.assertEqual(self.items()[42], {"head": "feat/gone", "parent_pr": None, "mergeable": None,
                                            "conflict_files": [], "conflicts_with": [],
                                            "reason": "its head could not be fetched"})
        self.assertIn("#### Not tested (1)", self.summary())

    def test_rename_rename_conflict_names_the_pull_request_that_renamed_first(self) -> None:
        # #31 moves src/b.txt to src/f.txt, #32 moves it to src/e.txt: git
        # reports the conflict at both new paths and the old one; only #31
        # touched any of them, the unrelated #30 did not.
        self.pr(30, "feat/unrelated", {"src/c.txt": "c2\n"})
        for number, target in ((31, "src/f.txt"), (32, "src/e.txt")):
            self.checkout(self.dev, new_branch=f"feat/move-{number}")
            self.run_git(["mv", "src/b.txt", target], cwd=self.work)
            sha = self.commit({}, f"feat: move b to {target}")
            self.run_git(["push", "-q", "-f", str(self.origin), f"{sha}:refs/pull/{number}/head"], cwd=self.work)
            self.pulls.append(PullRequest(number, f"https://example.invalid/pull/{number}", f"feat/move-{number}",
                                          sha, REPO, "DEV", f"move {number}"))
        self.assertEqual(self.check(), 0, self.stdout)
        items = self.items()
        self.assertTrue(items[30]["mergeable"] and items[31]["mergeable"])
        self.assertFalse(items[32]["mergeable"])
        self.assertEqual(items[32]["conflicts_with"], [31])


class ItemBoundTest(unittest.TestCase):
    def result(self, number: int, files: int) -> "integration.PullResult":
        return integration.PullResult(PullRequest(number, f"u/{number}", f"b{number}", "s", REPO, "DEV"),
                                      alone_clean=False, alone_files=tuple(f"src/f{i:03d}.cpp" for i in range(files)))

    def test_small_lists_are_kept_whole(self) -> None:
        items = integration.notify_items(integration.Report([self.result(1, notify.MAX_LIST - 1)]))
        self.assertEqual(len(items[0]["details"]["conflict_files"]), notify.MAX_LIST - 1)
        self.assertNotIn("more", " ".join(items[0]["details"]["conflict_files"]))

    def test_long_lists_end_with_a_count_of_the_rest(self) -> None:
        items = integration.notify_items(integration.Report([self.result(1, 50)]))
        files = items[0]["details"]["conflict_files"]
        self.assertEqual(len(files), notify.MAX_LIST)
        self.assertEqual(files[-1], f"+{50 - (notify.MAX_LIST - 1)} more")
        # notify.py keeps it whole: the cut is integration.py's own, nothing is dropped silently.
        parsed, cut = notify.parse_items(json.dumps(items))
        self.assertEqual(cut, 0)
        self.assertEqual(parsed[0]["details"]["conflict_files"], files)

    def test_many_pull_requests_shrink_the_lists_not_the_items(self) -> None:
        report = integration.Report([self.result(n, 300) for n in range(notify.MAX_ITEMS)])
        items = integration.notify_items(report)
        self.assertEqual(len(items), notify.MAX_ITEMS)
        self.assertLessEqual(len(json.dumps(items).encode("utf-8")), integration.ITEMS_BUDGET)
        for item in items:
            self.assertTrue(item["details"]["conflict_files"][-1].endswith(" more"))

    def test_conflict_paths_parse_the_merge_tree_messages(self) -> None:
        messages = ["2", "src/e.txt", "src/b.txt", "CONFLICT (rename/delete)", "b renamed to e, deleted",
                    "1", "src/e.txt", "CONFLICT (modify/delete)", "e modified, deleted", ""]
        self.assertEqual(integration._conflict_paths(messages), {"src/b.txt", "src/e.txt"})
        self.assertEqual(integration._conflict_paths(["not a count"]), set())
        self.assertEqual(integration._conflict_paths([]), set())


if __name__ == "__main__":
    unittest.main()
