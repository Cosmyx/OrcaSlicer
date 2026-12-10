"""Breaker tests of the "Cosmyx release" workflow (task T10, decision 0251).

Each test states a behaviour the release must have and that the branch under
attack does not give. The workflow tests read the YAML (PyYAML, like
test_build_workflows.py); the CLI tests run `release.py cut` against a local
bare remote. Nothing leaves the machine.
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))
sys.path.insert(0, str(TESTS_DIR.parent))

import test_build_workflows as wf  # noqa: E402
import test_release  # noqa: E402
from release_lib import notes  # noqa: E402


class CalledBuildTests(unittest.TestCase):
    """build.yml reached through release.yml.

    Called (workflow_call), build.yml would run in the caller's `github`
    context: github.sha the commit release.yml was dispatched from,
    github.run_number release.yml's counter, github.actor the run's first
    actor. release.yml therefore dispatches build.yml instead.
    """

    def setUp(self) -> None:
        self.build = wf.load(wf.BUILD)
        self.deps = wf.load(wf.DEPS)
        self.release = wf.load(wf.RELEASE)

    def test_the_deps_are_built_from_the_release_commit(self) -> None:
        # A release builds every leg from release/<version>. build-deps.yml
        # checks out the default ref, which under release.yml is the commit
        # release.yml was dispatched from: its deps/ (and so the deps cache
        # key) are not the release's. Every checkout of build-deps.yml must
        # take the ref the build runs on, passed by build.yml.
        for job_id, job in self.deps["jobs"].items():
            for step in job.get("steps", []):
                if str(step.get("uses", "")).startswith("actions/checkout@"):
                    with self.subTest(job=job_id, step=step.get("name")):
                        ref = str((step.get("with") or {}).get("ref", ""))
                        self.assertIn("inputs.", ref, "build-deps.yml checks out the caller's github.sha")
        for job_id in ("deps-linux", "deps-windows", "deps-macos"):
            with self.subTest(job=job_id):
                passed = " ".join(str(v) for v in (self.build["jobs"][job_id].get("with") or {}).values())
                self.assertIn("needs.plan.outputs.ref", passed)

    def test_the_profile_version_counts_build_yml_runs(self) -> None:
        # Decision 0250: the profile version comes from the run number of
        # build.yml, which never restarts. Called by release.yml, the plan job
        # would read GITHUB_RUN_NUMBER, release.yml's own counter (starting at
        # 1): the release would ship profiles older than every earlier build.
        # build.yml is never called, so the number it reads is its own.
        self.assertNotIn("workflow_call", self.build["on"])
        for job_id, job in self.release["jobs"].items():
            with self.subTest(job=job_id):
                self.assertNotIn("uses", job, "release.yml calls a workflow, which runs in release.yml's context")
        step = wf.find(self.build, "plan", "Compute the profile version")
        self.assertIn('--run-number "$GITHUB_RUN_NUMBER"', step["run"])

    def test_the_publisher_gate_checks_who_started_this_attempt(self) -> None:
        # github.actor stays the first actor on a re-run ("Re-run all jobs"):
        # anyone with write access could re-run a publisher's release and
        # push the tag, sign and draft. The gate must check the actor of the
        # attempt, github.triggering_actor, in both entry points.
        for name, workflow, job in (("release.yml", self.release, "prepare"), ("build.yml", self.build, "plan")):
            with self.subTest(name):
                gate = wf.find(workflow, job, "Restrict to the release publishers")
                self.assertEqual(gate["env"]["ACTOR"], "${{ github.triggering_actor }}")


class CutRefusesATagElsewhereTests(unittest.TestCase):
    """`release.py cut` with tag v<version> already on another commit."""

    tearDown = test_release.CliTests.tearDown
    configure = test_release.CliTests.configure
    set_display = test_release.CliTests.set_display
    git = staticmethod(test_release.CliTests.git)
    remote_refs = test_release.CliTests.remote_refs
    setUp = test_release.CutCliTests.setUp
    push_integration = test_release.CutCliTests.push_integration
    cut = test_release.CutCliTests.cut

    def test_a_tag_on_another_commit_refuses_before_the_branch_is_pushed(self) -> None:
        # A failed run left release/2.5.2.9 and v2.5.2.9 on an old commit; the
        # cut's refusal said to delete the branch, which was done. The next
        # cut must not push release/2.5.2.9 on the new tip: the plan then
        # refuses the tag, and the CI never deletes the branch it just made.
        self.git(self.root, "tag", "-a", "v2.5.2.9", "-m", "old run", self.base_sha)
        self.git(self.root, "push", "-q", "origin", "refs/tags/v2.5.2.9")
        tip = self.push_integration("integration/2.5.2-9", "2026-12-01T10:00:00Z")
        self.assertNotEqual(tip, self.base_sha)
        code, text, _ = self.cut("--integration", "integration/2.5.2-9", "--push")
        self.assertEqual(code, 1, text)
        self.assertIn("v2.5.2.9", text)
        self.assertNotIn("refs/heads/release/2.5.2.9", self.remote_refs())


class NotesCommentTests(unittest.TestCase):
    def test_lines_inside_a_multi_line_html_comment_are_not_entries(self) -> None:
        # The format ignores HTML comments; a comment spanning lines (a
        # template or a commented-out entry) is ignored as a whole, so its
        # `- ` lines never reach the release notes.
        text = """# Changelog

## Unreleased

<!--
- Example: what changed, for a reader. Pull request: #N.
-->
- Real entry. Pull request: #7.
"""
        self.assertEqual([entry.text for entry in notes.parse(text)], ["Real entry. Pull request: #7."])


if __name__ == "__main__":
    unittest.main()
