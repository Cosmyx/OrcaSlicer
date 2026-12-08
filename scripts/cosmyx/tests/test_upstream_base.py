"""Tests of upstream_base.off_dev, the test helper telling an older upstream base from DEV."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from upstream_base import local_ref, off_dev, on_release_ref  # noqa: E402


class OffDevTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)

    def repo_on(self, branch: str) -> None:
        self.git("init", "-q", "-b", branch)
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", "init")

    def test_dev_and_feature_branches_are_not_off_dev(self) -> None:
        self.assertFalse(off_dev(self.root, {}))
        self.assertFalse(off_dev(self.root, {"GITHUB_BASE_REF": "cosmyx-ci/DEV"}))
        self.assertFalse(off_dev(self.root, {"GITHUB_BASE_REF": "DEV", "GITHUB_REF": "refs/heads/feat/x"}))

    def test_an_integration_build_is_off_dev(self) -> None:
        self.assertTrue(off_dev(self.root, {"GITHUB_BASE_REF": "cosmyx-ci/v2.3.1"}))
        self.assertTrue(off_dev(self.root, {"GITHUB_REF": "refs/heads/integration/v2.3.1"}))

    def test_a_release_ref_is_never_off_dev(self) -> None:
        env = {"GITHUB_REF": "refs/heads/release/2.5.2.8_20261204", "GITHUB_BASE_REF": "cosmyx-ci/v2.3.1"}
        self.assertFalse(off_dev(self.root, env))
        self.assertFalse(off_dev(self.root, {"COSMYX_BRAND_REF": "refs/tags/v1", "GITHUB_BASE_REF": "cosmyx-ci/v2.3.1"}))

    def test_a_local_integration_checkout_is_off_dev(self) -> None:
        self.repo_on("integration/v2.5.1")
        self.assertEqual(local_ref(self.root), "refs/heads/integration/v2.5.1")
        self.assertTrue(off_dev(self.root, {}))

    def test_a_local_dev_checkout_or_a_subfolder_is_not(self) -> None:
        self.repo_on("DEV")
        self.assertFalse(off_dev(self.root, {}))
        nested = self.root / "sub folder"
        nested.mkdir()
        self.assertEqual(local_ref(nested), "")

    def test_no_git_is_not_off_dev(self) -> None:
        self.assertEqual(local_ref(self.root / "missing"), "")

    def test_a_release_ref_from_ci(self) -> None:
        self.assertTrue(on_release_ref(self.root, {"GITHUB_REF": "refs/heads/release/2.5.2.8_20261206"}))
        self.assertTrue(on_release_ref(self.root, {"COSMYX_BRAND_REF": "refs/tags/v2.5.2.8"}))
        self.assertFalse(on_release_ref(self.root, {"GITHUB_REF": "refs/heads/feat/x"}))
        self.assertFalse(on_release_ref(self.root, {}))

    def test_a_local_release_checkout_is_a_release_ref(self) -> None:
        # A local run of a release checkout must judge the tree as its CI run does.
        self.repo_on("release/2.5.2.8_20261206")
        self.assertTrue(on_release_ref(self.root, {}))

    def test_a_local_feature_checkout_is_not_a_release_ref(self) -> None:
        self.repo_on("feat/cosmyx-x")
        self.assertFalse(on_release_ref(self.root, {}))


if __name__ == "__main__":
    unittest.main()
