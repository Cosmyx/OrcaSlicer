"""Tests for scripts/cosmyx/ci/justfile: every recipe of contract 1.4 (with the accepted
build-plan, profiles-compute, artifact-checks-local, release-publisher, unit-tests-prepare and
display-tests-run additions), documented."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

CI_DIR = Path(__file__).resolve().parents[1]
JUSTFILE = CI_DIR / "justfile"

# Recipe -> the script and subcommand it must run (contract 1.4).
EXPECTED = {
    "test": "run_tests.py",
    "notify": "notify.py send",
    "sync-targets": "sync.py targets",
    "sync-detect": "sync.py detect",
    "sync-regenerate": "sync.py regenerate",
    "sync-branches": "sync.py branches",
    "sync-releases": "sync.py releases",
    "sync-outcome": "sync.py outcome",
    "sync-twin": "sync.py twin",
    "twin-rebuild": "twin.py rebuild",
    "dev-inputs": "dev.py inputs",
    "dev-land": "dev.py land",
    "dev-outcome": "dev.py outcome",
    "integration-check": "integration.py check",
    "guard": "guard.py check",
    "ack": "guard.py ack",
    "build-plan": "build_plan.py",
    "profiles-check": "profiles.py check",
    "profiles-compute": "profiles.py compute",
    "profiles-stamp": "profiles.py stamp",
    "release-publisher": "release.py publisher",
    "release-cut": "release.py cut",
    "release-dispatch": "release.py dispatch",
    "release-plan": "release.py plan",
    "release-publish": "release.py publish",
    "artifact-checks": "artifact_checks/cli.py check",
    "artifact-checks-local": "artifact_checks/cli.py local",
    "smoke": "artifact_checks/cli.py smoke",
    "unit-tests-prepare": "display_tests.py prepare",
    "display-tests-run": "display_tests.py run",
    "sign-macos": "macos_signing/cli.py",
}

RECIPE_RE = re.compile(r"^([a-z][a-z0-9-]*)(?: [^:]*)?:\s*$")


def parse_recipes(text: str) -> dict[str, tuple[str, list[str]]]:
    """name -> (comment line above it, body lines)."""
    recipes: dict[str, tuple[str, list[str]]] = {}
    lines = text.split("\n")
    for index, line in enumerate(lines):
        match = RECIPE_RE.match(line)
        if not match:
            continue
        comment = lines[index - 1] if index else ""
        body = []
        for following in lines[index + 1:]:
            if not following.startswith("    "):
                break
            body.append(following.strip())
        recipes[match.group(1)] = (comment, body)
    return recipes


class JustfileTextTest(unittest.TestCase):
    def setUp(self) -> None:
        self.raw = JUSTFILE.read_bytes()
        self.text = self.raw.decode("utf-8")
        self.recipes = parse_recipes(self.text)

    def test_lf_only_and_trailing_newline(self) -> None:
        self.assertNotIn(b"\r", self.raw)
        self.assertTrue(self.raw.endswith(b"\n"))

    def test_every_contract_recipe_exists(self) -> None:
        self.assertEqual(set(self.recipes) - {"default"}, set(EXPECTED))

    def test_every_recipe_has_a_comment(self) -> None:
        for name, (comment, _) in self.recipes.items():
            self.assertRegex(comment, r"^# \S", name)

    def test_recipes_forward_arguments_quoted(self) -> None:
        for name, target in EXPECTED.items():
            _, body = self.recipes[name]
            self.assertEqual(body, [f'{{{{python}}}} {{{{ci}}}}/{target} "$@"'], name)
        self.assertIn("set positional-arguments", self.text)

    def test_runs_from_repository_root(self) -> None:
        self.assertIn('set working-directory := "../../.."', self.text)
        self.assertIn('ci := "scripts/cosmyx/ci"', self.text)


@unittest.skipUnless(shutil.which("just"), "just is not installed; the CI jobs install it before running the tests")
class JustCommandTest(unittest.TestCase):
    def just(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["just", "-f", str(JUSTFILE), *args], capture_output=True, text=True,
                              encoding="utf-8", check=False)

    def test_list_shows_every_recipe_with_its_comment(self) -> None:
        result = self.just("--list")
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in EXPECTED:
            self.assertRegex(result.stdout, rf"(?m)^\s+{re.escape(name)}\b.*# \S", name)

    def test_dry_run_resolves_the_script_path(self) -> None:
        result = self.just("--dry-run", "notify", "--problem", "build-failed", "--summary", "two words")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("scripts/cosmyx/ci/notify.py send", result.stderr)

    def test_notify_recipe_keeps_arguments_with_spaces(self) -> None:
        result = self.just("notify", "--problem", "build-failed", "--summary", "two  words 'q' \"d\"", "--dry-run",
                           "--no-lookup")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"summary": "two words \'q\' \\"d\\""', result.stdout)


if __name__ == "__main__":
    unittest.main()
