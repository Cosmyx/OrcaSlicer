"""signing_policy: the 0098 truth table and the fork rule."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from artifact_checks import signing_policy as sp  # noqa: E402

ALL = {name: True for name in sp.SIGNING_SECRETS}
NONE = {name: False for name in sp.SIGNING_SECRETS}
OURS = "Cosmyx/OrcaSlicer"
BUILD_ALL = sp.BUILD_ALL


class ModeTests(unittest.TestCase):
    """Decisions 0232 and 0236: Windows signs only a "Build all" run on a
    release/* branch or a v* tag, never a pull request; every other build is
    unsigned by design."""

    def test_truth_table(self) -> None:
        dev = sp.DEV_BUILD
        release = "release/2.5.2.8_20261202"
        cases = [
            # repository, workflow, event, branch, secrets, expected
            (OURS, BUILD_ALL, "workflow_dispatch", release, ALL, sp.ENFORCE),
            (OURS, BUILD_ALL, "push", "release/2.6", ALL, sp.ENFORCE),
            (OURS, BUILD_ALL, "push", "v2.5.2.8", ALL, sp.ENFORCE),
            (OURS, BUILD_ALL, "workflow_dispatch", release, NONE, sp.NOT_CONFIGURED),
            (OURS, BUILD_ALL, "push", "v2.5.2.8", {**ALL, "AZURE_CERT_PROFILE_NAME": False}, sp.NOT_CONFIGURED),
            (OURS, BUILD_ALL, "workflow_dispatch", "DEV", ALL, sp.UNSIGNED_BY_DESIGN),
            (OURS, BUILD_ALL, "schedule", "DEV", ALL, sp.UNSIGNED_BY_DESIGN),
            (OURS, BUILD_ALL, "workflow_dispatch", "integration/v2.5.2", ALL, sp.UNSIGNED_BY_DESIGN),
            (OURS, BUILD_ALL, "workflow_dispatch", "feature/x", ALL, sp.UNSIGNED_BY_DESIGN),
            (OURS, BUILD_ALL, "workflow_dispatch", "feat/release/x", ALL, sp.UNSIGNED_BY_DESIGN),
            (OURS, BUILD_ALL, "workflow_dispatch", "version", ALL, sp.UNSIGNED_BY_DESIGN),
            (OURS, BUILD_ALL, "push", "DEV", NONE, sp.UNSIGNED_BY_DESIGN),
            (OURS, BUILD_ALL, "pull_request", release, ALL, sp.UNSIGNED_BY_DESIGN),
            (OURS, BUILD_ALL, "workflow_dispatch", "MIXED", ALL, sp.UNSIGNED_BY_DESIGN),
            (OURS, BUILD_ALL, "schedule", "MIXED", NONE, sp.UNSIGNED_BY_DESIGN),
            (OURS, dev, "workflow_dispatch", release, ALL, sp.UNSIGNED_BY_DESIGN),
            (OURS, dev, "pull_request", "integration/v2.5.2", ALL, sp.UNSIGNED_BY_DESIGN),
            (OURS, "", "push", release, ALL, sp.UNSIGNED_BY_DESIGN),
            ("OrcaSlicer/OrcaSlicer", BUILD_ALL, "push", "release/2.6", ALL, sp.REPORT),
            ("OrcaSlicer/OrcaSlicer", dev, "pull_request", "MIXED", NONE, sp.REPORT),
        ]
        for repository, workflow, event, branch, secrets, expected in cases:
            with self.subTest(repository=repository, workflow=workflow, event=event, branch=branch):
                self.assertEqual(sp.mode(repository, event, branch, secrets, workflow), expected)

    def test_sign_all_refs_is_retired(self) -> None:
        """Decision 0235: the variable no longer exists for the checks."""
        source = (Path(sp.__file__).parent / "cli.py").read_text(encoding="utf-8")
        self.assertNotIn("COSMYX_SIGN_ALL_REFS", source)
        self.assertNotIn("COSMYX_SIGN_ALL_REFS", Path(sp.__file__).read_text(encoding="utf-8").split('"""', 2)[2])

    def test_secrets_from_env_reads_only_flags(self) -> None:
        env = {f"COSMYX_HAS_{name}": "true" for name in sp.SIGNING_SECRETS}
        self.assertEqual(sp.missing_secrets(sp.secrets_from_env(env)), [])
        env["COSMYX_HAS_AZURE_TENANT_ID"] = "false"
        self.assertEqual(sp.missing_secrets(sp.secrets_from_env(env)), ["AZURE_TENANT_ID"])
        self.assertEqual(sp.missing_secrets(sp.secrets_from_env({})), list(sp.SIGNING_SECRETS))

    def test_mode_for_run(self) -> None:
        run = {"repository": {"full_name": OURS}, "event": "workflow_dispatch",
               "head_branch": "release/2.5.2.8_20261202", "name": BUILD_ALL}
        self.assertEqual(sp.mode_for_run(run, ALL), sp.ENFORCE)
        self.assertEqual(sp.mode_for_run({**run, "head_branch": "DEV"}, ALL), sp.UNSIGNED_BY_DESIGN)
        self.assertEqual(sp.mode_for_run({**run, "head_branch": "MIXED"}, ALL), sp.UNSIGNED_BY_DESIGN)
        self.assertEqual(sp.mode_for_run({**run, "name": sp.DEV_BUILD}, ALL), sp.UNSIGNED_BY_DESIGN)
        run["head_branch"] = None
        self.assertEqual(sp.mode_for_run(run, ALL), sp.UNSIGNED_BY_DESIGN)

    def test_by_design_notice_names_the_decision(self) -> None:
        self.assertIn("0232", sp.BY_DESIGN_NOTICE)
        self.assertIn("unsigned by design", sp.BY_DESIGN_NOTICE)
        self.assertIn("not a release build", sp.BY_DESIGN_NOTICE)


MAC_ALL = {name: True for name in sp.MAC_SIGNING_SECRETS}


class MacModeTests(unittest.TestCase):
    """Decision 0233: macOS signs every build of this repository (any workflow,
    event and branch, MIXED included) but a fork pull request."""

    def run_of(self, event: str, branch: str, repository: str = OURS, head: str | None = OURS,
               workflow: str = BUILD_ALL) -> dict:
        return {"repository": {"full_name": repository}, "event": event, "head_branch": branch,
                "head_repository": {"full_name": head} if head else None, "name": workflow}

    def test_truth_table(self) -> None:
        dev = sp.DEV_BUILD
        cases = [
            # event, branch, workflow, head repository, secrets, expected
            ("push", "DEV", BUILD_ALL, OURS, MAC_ALL, sp.ENFORCE),
            ("push", "release/2.6", BUILD_ALL, OURS, {**MAC_ALL, **ALL}, sp.ENFORCE),
            ("workflow_dispatch", "MIXED", BUILD_ALL, OURS, MAC_ALL, sp.ENFORCE),
            ("schedule", "MIXED", BUILD_ALL, OURS, MAC_ALL, sp.ENFORCE),
            ("push", "feature/x", BUILD_ALL, OURS, MAC_ALL, sp.ENFORCE),
            ("pull_request", "DEV", BUILD_ALL, OURS, MAC_ALL, sp.ENFORCE),
            ("pull_request", "integration/v2.5.2", dev, OURS, MAC_ALL, sp.ENFORCE),
            ("workflow_dispatch", "ci/cosmyx-integration", dev, OURS, MAC_ALL, sp.ENFORCE),
            ("push", "DEV", BUILD_ALL, OURS, {**MAC_ALL, "TEAM_ID": False}, sp.NOT_CONFIGURED),
            ("push", "DEV", BUILD_ALL, OURS, ALL, sp.NOT_CONFIGURED),
            ("pull_request", "integration/x", dev, OURS, NONE, sp.NOT_CONFIGURED),
            ("pull_request", "DEV", BUILD_ALL, "someone/OrcaSlicer", MAC_ALL, sp.REPORT),
            ("pull_request", "DEV", dev, None, MAC_ALL, sp.REPORT),
        ]
        for event, branch, workflow, head, secrets, expected in cases:
            with self.subTest(event=event, branch=branch, workflow=workflow, head=head):
                self.assertEqual(sp.mac_mode_for_run(self.run_of(event, branch, head=head, workflow=workflow), secrets),
                                 expected)
        upstream = self.run_of("push", "DEV", "OrcaSlicer/OrcaSlicer", "OrcaSlicer/OrcaSlicer")
        self.assertEqual(sp.mac_mode_for_run(upstream, MAC_ALL), sp.REPORT)

    def test_report_reasons_are_explicit(self) -> None:
        fork = self.run_of("pull_request", "DEV", head="someone/OrcaSlicer")
        self.assertEqual(sp.mac_report_reason(fork), sp.MAC_REPORT_REASONS["fork"])
        self.assertIn("fork", sp.mac_report_reason(fork))
        upstream = self.run_of("push", "DEV", "OrcaSlicer/OrcaSlicer", "OrcaSlicer/OrcaSlicer")
        self.assertIn("upstream", sp.mac_report_reason(upstream))
        self.assertEqual(sp.mac_report_reason(self.run_of("pull_request", "DEV")), "")
        self.assertEqual(sp.mac_report_reason(self.run_of("workflow_dispatch", "MIXED")), "")

    def test_windows_and_macos_are_independent(self) -> None:
        # A release build: the only kind that signs Windows (decision 0232).
        run = self.run_of("push", "release/2.5.2-8")
        self.assertEqual(sp.mode_for_run(run, MAC_ALL), sp.NOT_CONFIGURED)
        self.assertEqual(sp.mac_mode_for_run(run, ALL), sp.NOT_CONFIGURED)
        dev_build = self.run_of("pull_request", "integration/x", workflow=sp.DEV_BUILD)
        self.assertEqual(sp.mode_for_run(dev_build, {**ALL, **MAC_ALL}), sp.UNSIGNED_BY_DESIGN)
        self.assertEqual(sp.mac_mode_for_run(dev_build, {**ALL, **MAC_ALL}), sp.ENFORCE)

    def test_flags_from_env(self) -> None:
        env = {f"COSMYX_HAS_{name}": "true" for name in sp.MAC_SIGNING_SECRETS}
        secrets = sp.secrets_from_env(env)
        self.assertEqual(sp.missing_secrets(secrets, sp.MAC_SIGNING_SECRETS), [])
        self.assertEqual(sp.missing_secrets(secrets), list(sp.SIGNING_SECRETS))


class ExecTests(unittest.TestCase):
    def test_fork_builds_are_never_run(self) -> None:
        own = {"repository": {"full_name": OURS}, "head_repository": {"full_name": OURS}}
        fork = {"repository": {"full_name": OURS}, "head_repository": {"full_name": "someone/OrcaSlicer"}}
        unknown = {"repository": {"full_name": OURS}, "head_repository": None}
        self.assertTrue(sp.exec_ok(own))
        self.assertFalse(sp.exec_ok(fork))
        self.assertFalse(sp.exec_ok(unknown))


if __name__ == "__main__":
    unittest.main()
