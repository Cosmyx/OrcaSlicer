"""Breaker round 2 on the T5 ports: holes left by the round-1 fixes. Each test
states the behaviour the contract expects."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from artifact_checks import cli, inventory, signing_policy as sp  # noqa: E402

RELEASE_NAMES = [
    "CosmoSlice_Windows_V2.5.3_abc1234_x64_portable",
    "CosmoSlice_Windows_V2.5.3_abc1234_x64",
    "CosmoSlice_Windows_V2.5.3_abc1234_arm64_portable",
    "CosmoSlice_Windows_V2.5.3_abc1234_arm64",
    "CosmoSlice_Mac_universal_V2.5.3_abc1234",
    "CosmoSlice_Linux_ubuntu_24_V2.5.3_abc1234",
    "CosmoSlice_Linux_ubuntu_24_aarch64_V2.5.3_abc1234",
]


class ReleaseRulesOfResolveTests(unittest.TestCase):
    """--build-mode release is now required to apply the release rules to a
    build run checked by hand (`cli.py local` / `resolve`). The release rules
    (wiki/cosmyx-ci/artifact-checks.md "Signing modes", signing_policy
    docstring) say a release whose signing secrets are missing fails, never a
    quiet unsigned release; `cli.py check` adds that failure
    (release_unsigned_reason). `resolve` does not: a release run checked
    without the secrets is `not-configured`, which the Windows checks report as
    a warning in non-strict mode, so unsigned release packages pass."""

    def run_object(self) -> dict:
        return {
            "id": 1,
            "name": sp.COSMYX_BUILD,
            "repository": {"full_name": "Cosmyx/OrcaSlicer"},
            "head_repository": {"full_name": "Cosmyx/OrcaSlicer"},
            "event": "workflow_dispatch",
            "head_branch": "release/2.5.3_20261208",
            "conclusion": "success",
            "status": "completed",
            "head_sha": "abc1234" + "0" * 33,
        }

    def test_release_without_secrets_fails_like_check(self) -> None:
        artifacts = [{"name": name, "id": index} for index, name in enumerate(RELEASE_NAMES)]
        outputs, records = cli.resolve(self.run_object(), artifacts, {}, {}, False,
                                       inventory.load_expectations(), "release")
        for os_name in ("windows", "macos"):
            expected = sp.release_unsigned_reason("release", os_name, {})
            self.assertTrue(expected, "precondition: the release rules call this release unsigned")
            failed = [r for r in records if r.os == os_name and r.status == "fail"]
            self.assertTrue(failed,
                            f"resolve --build-mode release with no {os_name} signing secret gives mode "
                            f"{outputs['mode'] if os_name == 'windows' else outputs['mac_mode']!r} and no "
                            f"failure: an unsigned release passes `cli.py local` (expected: {expected})")


if __name__ == "__main__":
    unittest.main()
