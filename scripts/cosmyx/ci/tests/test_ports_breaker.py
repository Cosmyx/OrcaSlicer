"""Breaker round on the T5 ports: holes found in the artifact checks and the
Windows signing backend. Each test states the behaviour the contract expects."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from artifact_checks import cli, inventory, signing_policy as sp  # noqa: E402

CI_DIR = Path(__file__).resolve().parents[1]
ALL_SECRETS = {name: True for name in sp.SIGNING_SECRETS + sp.MAC_SIGNING_SECRETS}


class DuplicateRequiredPackageTests(unittest.TestCase):
    """The required set is exactly the seven packages: one package per slot.
    Two packages in the same slot (for example the upstream-named and the
    CosmoSlice-named x64 portable, both uploaded by one run) mean the run ships
    two candidates for one package, which the check must not pass silently."""

    def test_two_packages_in_one_slot_fail(self) -> None:
        expectations = inventory.load_expectations()
        names = [
            "OrcaSlicer_Windows_V2.5.3_x64_portable",
            "CosmoSlice_Windows_V2.5.3_x64_portable",
            "CosmoSlice_Windows_V2.5.3_x64",
            "CosmoSlice_Windows_V2.5.3_arm64_portable",
            "CosmoSlice_Windows_V2.5.3_arm64",
        ]
        found = [inventory.classify(name, expectations) for name in names]
        self.assertTrue(all(found))
        records = inventory.required_for_os("windows", found, expectations)
        self.assertTrue(any(r.status == "fail" for r in records),
                        "two x64 portable packages in one run passed the required set: "
                        + "; ".join(f"{r.artifact}={r.status}" for r in records))


class LocalCheckOfCosmyxBuildTests(unittest.TestCase):
    """A "Cosmyx build" run carries no mode, so its signing rules come from
    --build-mode (decision 0252). Without it, `cli.py local` falls back to the
    "Build all" rules, under which a "Cosmyx build" never signs Windows: a
    release run with unsigned Windows packages is then reported as unsigned by
    design and passes. Expected: refuse to guess (usage error) or apply the
    release rules, never unsigned-by-design for a release run."""

    def test_release_run_without_build_mode_is_not_unsigned_by_design(self) -> None:
        run = {
            "name": sp.COSMYX_BUILD,
            "repository": {"full_name": "Cosmyx/OrcaSlicer"},
            "head_repository": {"full_name": "Cosmyx/OrcaSlicer"},
            "event": "workflow_dispatch",
            "head_branch": "release/2.5.3",
            "conclusion": "success",
            "head_sha": "0" * 40,
        }
        try:
            outputs, _ = cli.resolve(run, [], {}, ALL_SECRETS, False, inventory.load_expectations(), "")
        except (ValueError, SystemExit):
            return
        self.assertNotEqual(outputs["mode"], sp.UNSIGNED_BY_DESIGN,
                            "a Cosmyx build release run checked without --build-mode skips every Windows "
                            "signature as unsigned by design")


class RefreshedTokenMaskTests(unittest.TestCase):
    """Secrets are masked before use (contract 1.13: no token in a log). The
    sign step masks the first Artifact Signing token with ::add-mask::, but
    sign_windows_azure.ps1 renews it from the Azure CLI during the long
    background installer build and never masks the new token."""

    def test_refreshed_token_is_masked(self) -> None:
        text = (CI_DIR / "sign_windows_azure.ps1").read_text(encoding="utf-8")
        body = re.search(r"function Update-Token \{(.*?)\n\}", text, re.S)
        self.assertIsNotNone(body, "Update-Token not found")
        self.assertIn("::add-mask::", body.group(1),
                      "Update-Token stores a fresh access token without ::add-mask::")


if __name__ == "__main__":
    unittest.main()
