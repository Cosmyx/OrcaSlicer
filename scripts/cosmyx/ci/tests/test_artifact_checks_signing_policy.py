"""signing_policy: the signing truth table (decision 0252) and the fork rule."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from artifact_checks import signing_policy as sp  # noqa: E402

ALL = {name: True for name in sp.SIGNING_SECRETS}
NONE = {name: False for name in sp.SIGNING_SECRETS}
OURS = "Cosmyx/OrcaSlicer"
BUILD = sp.COSMYX_BUILD


class ModeTests(unittest.TestCase):
    """Decision 0252: the Windows mode of a build comes from its mode input
    only (`build_modes`); no rule guesses it from the run."""

    def test_run_based_windows_rules_are_gone(self) -> None:
        for name in ("BUILD_ALL", "DEV_BUILD", "would_sign", "mode", "mode_for_run", "is_release_ref"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(sp, name), f"signing_policy.{name} guesses the build mode")

    def test_sign_all_refs_is_retired(self) -> None:
        """Decision 0252: the variable no longer exists for the checks."""
        source = (Path(sp.__file__).parent / "cli.py").read_text(encoding="utf-8")
        self.assertNotIn("COSMYX_SIGN_ALL_REFS", source)
        self.assertNotIn("COSMYX_SIGN_ALL_REFS", Path(sp.__file__).read_text(encoding="utf-8").split('"""', 2)[2])

    def test_secrets_from_env_reads_only_flags(self) -> None:
        env = {f"COSMYX_HAS_{name}": "true" for name in sp.SIGNING_SECRETS}
        self.assertEqual(sp.missing_secrets(sp.secrets_from_env(env)), [])
        env["COSMYX_HAS_AZURE_TENANT_ID"] = "false"
        self.assertEqual(sp.missing_secrets(sp.secrets_from_env(env)), ["AZURE_TENANT_ID"])
        self.assertEqual(sp.missing_secrets(sp.secrets_from_env({})), list(sp.SIGNING_SECRETS))

    def test_by_design_notice_names_the_decision(self) -> None:
        self.assertIn("0252", sp.BY_DESIGN_NOTICE)
        self.assertIn("unsigned by design", sp.BY_DESIGN_NOTICE)
        self.assertIn("not a release build", sp.BY_DESIGN_NOTICE)


MAC_ALL = {name: True for name in sp.MAC_SIGNING_SECRETS}


class MacModeTests(unittest.TestCase):
    """Decision 0252: macOS signs every build of this repository (any workflow,
    event and branch, MIXED included) but a fork pull request."""

    def run_of(self, event: str, branch: str, repository: str = OURS, head: str | None = OURS,
               workflow: str = BUILD) -> dict:
        return {"repository": {"full_name": repository}, "event": event, "head_branch": branch,
                "head_repository": {"full_name": head} if head else None, "name": workflow}

    def test_truth_table(self) -> None:
        dev = "Cosmyx dev build"
        cases = [
            # event, branch, workflow, head repository, secrets, expected
            ("push", "DEV", BUILD, OURS, MAC_ALL, sp.ENFORCE),
            ("push", "release/2.6", BUILD, OURS, {**MAC_ALL, **ALL}, sp.ENFORCE),
            ("workflow_dispatch", "MIXED", BUILD, OURS, MAC_ALL, sp.ENFORCE),
            ("schedule", "MIXED", BUILD, OURS, MAC_ALL, sp.ENFORCE),
            ("push", "feature/x", BUILD, OURS, MAC_ALL, sp.ENFORCE),
            ("pull_request", "DEV", BUILD, OURS, MAC_ALL, sp.ENFORCE),
            ("pull_request", "integration/v2.5.2", dev, OURS, MAC_ALL, sp.ENFORCE),
            ("workflow_dispatch", "ci/cosmyx-integration", dev, OURS, MAC_ALL, sp.ENFORCE),
            ("push", "DEV", BUILD, OURS, {**MAC_ALL, "TEAM_ID": False}, sp.NOT_CONFIGURED),
            ("push", "DEV", BUILD, OURS, ALL, sp.NOT_CONFIGURED),
            ("pull_request", "integration/x", dev, OURS, NONE, sp.NOT_CONFIGURED),
            ("pull_request", "DEV", BUILD, "someone/OrcaSlicer", MAC_ALL, sp.REPORT),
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
        # A release build: the only kind that signs Windows (decision 0252).
        self.assertEqual(sp.build_modes("release", MAC_ALL), (sp.NOT_CONFIGURED, sp.ENFORCE))
        self.assertEqual(sp.build_modes("release", ALL), (sp.ENFORCE, sp.NOT_CONFIGURED))
        self.assertEqual(sp.build_modes("dev", {**ALL, **MAC_ALL}), (sp.UNSIGNED_BY_DESIGN, sp.ENFORCE))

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
