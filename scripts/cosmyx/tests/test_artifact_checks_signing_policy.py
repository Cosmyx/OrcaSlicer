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
    """Decision 0232: Windows signs every "Build all" run that is not a pull
    request and not MIXED, on any branch; the rest is unsigned by design."""

    def test_truth_table(self) -> None:
        dev = sp.DEV_BUILD
        cases = [
            # repository, workflow, event, branch, secrets, expected
            (OURS, BUILD_ALL, "workflow_dispatch", "DEV", ALL, sp.ENFORCE),
            (OURS, BUILD_ALL, "push", "release/2.6", ALL, sp.ENFORCE),
            (OURS, BUILD_ALL, "schedule", "DEV", ALL, sp.ENFORCE),
            (OURS, BUILD_ALL, "workflow_dispatch", "integration/v2.5.2", ALL, sp.ENFORCE),
            (OURS, BUILD_ALL, "workflow_dispatch", "feature/x", ALL, sp.ENFORCE),
            (OURS, BUILD_ALL, "push", "DEV", NONE, sp.NOT_CONFIGURED),
            (OURS, BUILD_ALL, "push", "feature/x", NONE, sp.NOT_CONFIGURED),
            (OURS, BUILD_ALL, "push", "DEV", {**ALL, "AZURE_CERT_PROFILE_NAME": False}, sp.NOT_CONFIGURED),
            (OURS, BUILD_ALL, "pull_request", "DEV", ALL, sp.UNSIGNED_BY_DESIGN),
            (OURS, BUILD_ALL, "workflow_dispatch", "MIXED", ALL, sp.UNSIGNED_BY_DESIGN),
            (OURS, BUILD_ALL, "schedule", "MIXED", NONE, sp.UNSIGNED_BY_DESIGN),
            (OURS, dev, "workflow_dispatch", "DEV", ALL, sp.UNSIGNED_BY_DESIGN),
            (OURS, dev, "pull_request", "integration/v2.5.2", ALL, sp.UNSIGNED_BY_DESIGN),
            (OURS, "", "push", "DEV", ALL, sp.UNSIGNED_BY_DESIGN),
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
        run = {"repository": {"full_name": OURS}, "event": "push", "head_branch": "DEV", "name": BUILD_ALL}
        self.assertEqual(sp.mode_for_run(run, ALL), sp.ENFORCE)
        self.assertEqual(sp.mode_for_run({**run, "head_branch": "MIXED"}, ALL), sp.UNSIGNED_BY_DESIGN)
        self.assertEqual(sp.mode_for_run({**run, "name": sp.DEV_BUILD}, ALL), sp.UNSIGNED_BY_DESIGN)
        run["head_branch"] = None
        self.assertEqual(sp.mode_for_run(run, ALL), sp.ENFORCE)

    def test_by_design_notice_names_the_decision(self) -> None:
        self.assertIn("0232", sp.BY_DESIGN_NOTICE)
        self.assertIn("unsigned by design", sp.BY_DESIGN_NOTICE)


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
