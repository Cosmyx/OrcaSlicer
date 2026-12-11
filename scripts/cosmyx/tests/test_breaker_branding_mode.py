"""Breaker tests of the branding mode bridge (decision 0263).

Each test reproduces a hole found while attacking `cli.py mode`,
COSMYX_BRAND_MODE and `ref_kind`; it fails until the engine (or its tests)
is fixed.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

from branding_fixture import DEV, TreeCase, apply_module, branding, svg

TESTS_DIR = Path(__file__).resolve().parent


def load_sibling(name: str):
    """Import a sibling test module under a private name, so the runner's own copy is untouched."""
    spec = importlib.util.spec_from_file_location(f"breaker_mode_{name}", TESTS_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(TESTS_DIR))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(TESTS_DIR))
    return module


class BrandingTestsReadTheirOwnEnvironmentTest(unittest.TestCase):
    """0263: "The branding tests read their own environments, so a CI run that
    exports COSMYX_BRAND_MODE does not change their outcome." CliTest and
    RealTreeTest call the engine with env=None, so they read the process
    environment: with COSMYX_BRAND_MODE set to a value the engine refuses,
    they fail; with `strict` they silently run at release level."""

    def run_case(self, module_name: str, test_id: str, mode: str) -> unittest.TestResult:
        module = load_sibling(module_name)
        suite = unittest.defaultTestLoader.loadTestsFromName(test_id, module)
        result = unittest.TestResult()
        with mock.patch.dict(os.environ, {"COSMYX_BRAND_MODE": mode}):
            suite.run(result)
        return result

    def test_cli_test_does_not_depend_on_the_process_mode(self) -> None:
        result = self.run_case("test_branding_apply", "CliTest.test_commands", "loose")
        self.assertTrue(result.wasSuccessful(), result.errors + result.failures)

    def test_real_tree_test_does_not_depend_on_the_process_mode(self) -> None:
        result = self.run_case("test_branding_apply", "RealTreeTest.test_committed_tables_apply_and_revert", "loose")
        self.assertTrue(result.wasSuccessful(), result.errors + result.failures)


class BadModeLeavesTheTreeAloneTest(TreeCase):
    """apply() restores a branded tree before it builds its Context, so a
    refused COSMYX_BRAND_MODE value still reverts the last apply: the command
    is refused (exit 2) yet it has rewritten the tree, while `check` with the
    same value writes nothing."""

    def test_refused_mode_does_not_revert_a_branded_tree(self) -> None:
        self.add_image("resources/images/apple.svg", svg("#8000FF"))
        self.assertEqual(self.apply(env=DEV)[0], 0)
        target = self.root / "resources/images/apple.svg"
        branded = target.read_bytes()
        self.assertTrue(apply_module.State(self.root).active)
        with self.assertRaises(branding.BrandingError):
            apply_module.apply(self.root, env={"COSMYX_BRAND_MODE": "loose"}, out=lambda line: None, plugins={})
        self.assertTrue(apply_module.State(self.root).active, "a refused mode reverted the branded tree")
        self.assertEqual(target.read_bytes(), branded)


class BlankRefOverrideTest(unittest.TestCase):
    """0263 ignores the spaces around COSMYX_BRAND_MODE, but COSMYX_BRAND_REF
    is taken as set when it holds only spaces: it then hides GITHUB_REF, and a
    tag or release/* build silently drops to the development level, the
    downgrade 0263 exists to prevent."""

    def test_a_blank_ref_override_does_not_hide_a_release_ref(self) -> None:
        for blank in (" ", "\n", "\r\n", "\t"):
            for ref in ("refs/tags/v1", "refs/heads/release/2.6"):
                with self.subTest(override=blank, ref=ref):
                    self.assertEqual(branding.ref_kind({"COSMYX_BRAND_REF": blank, "GITHUB_REF": ref}), "release")


if __name__ == "__main__":
    unittest.main()
