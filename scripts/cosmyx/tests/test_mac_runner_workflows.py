"""Tests of the self-hosted macOS runner hooks in the workflows (decision 0231).

- Every macOS job of build_all.yml and cosmyx-dev-build.yml picks its runner
  with the COSMYX_MACOS_RUNNER expression, and no macOS runner label is left
  outside it.
- The expression is evaluated on sample contexts: the variable unset keeps
  today's runners, and a pull request from a fork never gets the self-hosted
  label.
- The steps that would need sudo or write to Homebrew are skipped on a
  self-hosted machine, and the signing action keeps its keychain temporary.

The workflows are read as text (no YAML library in the standard library), so
these tests run the same on macOS, Linux and Windows.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
WORKFLOWS = REPO / ".github" / "workflows"
SIGN_ACTION = REPO / ".github" / "actions" / "cosmyx-sign-macos" / "action.yml"

FORK_GUARD = "(github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository)"
HOOK = f"vars.COSMYX_MACOS_RUNNER && {FORK_GUARD} && vars.COSMYX_MACOS_RUNNER || "
BUILD_ALL_OS = "${{ " + HOOK + "vars.SELF_HOSTED && 'orca-macos-arm64' || 'macos-15' }} # Cosmyx"
DEV_BUILD_OS = "${{ " + HOOK + "'macos-15' }}"

# Every job that runs on macOS, by workflow.
MACOS_JOBS = {
    "build_all.yml": {"build_macos_arch", "build_macos_universal", "unit_tests_macos_arm64"},
    "cosmyx-dev-build.yml": {"build_macos_arch", "macos_dmg", "unit_tests_macos_arm64"},
}
EXPECTED_OS = {"build_all.yml": BUILD_ALL_OS, "cosmyx-dev-build.yml": DEV_BUILD_OS}
MACOS_LABEL = re.compile(r"macos-\d|macos-latest|orca-macos|COSMYX_MACOS_RUNNER")


def read(path: Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def jobs(text: str) -> dict[str, str]:
    """Split the jobs: section into {job id: job body} on two-space keys."""
    section = text.split("\njobs:\n", 1)[1]
    parts = re.split(r"^  ([A-Za-z0-9_-]+):[ \t]*\n", section, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2]))


def runner_lines(body: str) -> list[str]:
    """The values of the job's runs-on: and with: os: keys."""
    return re.findall(r"^    runs-on: (.*)$|^      os: (.*)$", body, flags=re.MULTILINE)


def runner_values(body: str) -> list[str]:
    return [a or b for a, b in runner_lines(body)]


def evaluate(expression: str, context: dict[str, object]) -> object:
    """Evaluate a GitHub Actions ${{ }} expression made of context lookups,
    quoted strings, ==, !=, &&, || and parentheses. && and || return an
    operand, as Python's and/or do; missing contexts are null."""
    inner = expression.split("${{", 1)[1].rsplit("}}", 1)[0]
    if re.search(r"[^\w\s.'()&|!=-]", inner):
        raise ValueError(f"unsupported expression: {inner}")
    python = re.sub(r"[A-Za-z_][\w-]*(?:\.[A-Za-z_][\w-]*)+", lambda m: f"ctx({m.group(0)!r})", inner)
    python = python.replace("&&", " and ").replace("||", " or ")
    return eval(python, {"__builtins__": {}}, {"ctx": lambda name: context.get(name)})  # noqa: S307


def context(event: str = "push", variable: str = "", head_repo: str | None = "Cosmyx/OrcaSlicer", self_hosted: str = "") -> dict[str, object]:
    return {
        "vars.COSMYX_MACOS_RUNNER": variable,
        "vars.SELF_HOSTED": self_hosted,
        "github.event_name": event,
        "github.repository": "Cosmyx/OrcaSlicer",
        "github.event.pull_request.head.repo.full_name": head_repo if event == "pull_request" else None,
    }


class MacosJobsUseTheHook(unittest.TestCase):
    def test_every_macos_job_has_the_hook(self) -> None:
        for name, expected_jobs in MACOS_JOBS.items():
            found = jobs(read(WORKFLOWS / name))
            for job in expected_jobs:
                with self.subTest(workflow=name, job=job):
                    self.assertIn(job, found)
                    self.assertEqual(runner_values(found[job]), [EXPECTED_OS[name]])

    def test_no_macos_runner_outside_the_hook(self) -> None:
        for name, expected_jobs in MACOS_JOBS.items():
            for job, body in jobs(read(WORKFLOWS / name)).items():
                for value in runner_values(body):
                    if MACOS_LABEL.search(value):
                        with self.subTest(workflow=name, job=job):
                            self.assertIn(job, expected_jobs)
                            self.assertEqual(value, EXPECTED_OS[name])


class HookExpression(unittest.TestCase):
    def test_unset_variable_keeps_todays_runners(self) -> None:
        self.assertEqual(evaluate(DEV_BUILD_OS, context()), "macos-15")
        self.assertEqual(evaluate(BUILD_ALL_OS, context()), "macos-15")
        self.assertEqual(evaluate(BUILD_ALL_OS, context(self_hosted="true")), "orca-macos-arm64")
        self.assertEqual(evaluate(BUILD_ALL_OS, context(event="pull_request")), "macos-15")

    def test_variable_routes_own_runs_to_the_runner(self) -> None:
        label = "cosmyx-macos-arm64"
        for event in ("push", "workflow_dispatch", "schedule", "pull_request"):
            for expression in (DEV_BUILD_OS, BUILD_ALL_OS):
                with self.subTest(event=event):
                    self.assertEqual(evaluate(expression, context(event=event, variable=label)), label)

    def test_fork_pull_request_never_gets_the_self_hosted_label(self) -> None:
        for head in ("someone/OrcaSlicer", None):
            for expression in (DEV_BUILD_OS, BUILD_ALL_OS):
                with self.subTest(head=head):
                    picked = evaluate(expression, context(event="pull_request", variable="cosmyx-macos-arm64", head_repo=head))
                    self.assertEqual(picked, "macos-15")

    def test_fork_falls_back_to_upstream_self_hosted_when_set(self) -> None:
        picked = evaluate(BUILD_ALL_OS, context(event="pull_request", variable="x", head_repo="a/b", self_hosted="1"))
        self.assertEqual(picked, "orca-macos-arm64")


class SelfHostedSafeSteps(unittest.TestCase):
    GUARD = '[ "${{ runner.environment }}" != self-hosted ]; then # Cosmyx'

    def test_brew_installs_are_skipped_on_a_self_hosted_runner(self) -> None:
        for name, command in (("build_orca.yml", "brew install libtool"), ("build_deps.yml", "brew install automake")):
            with self.subTest(workflow=name):
                text = read(WORKFLOWS / name)
                before = text.split(command, 1)[0].rstrip().splitlines()[-1]
                self.assertTrue(before.strip().startswith('if [ -z "${{ vars.SELF_HOSTED }}" ] && '), before)
                self.assertTrue(before.endswith(self.GUARD), before)

    def test_signing_never_runs_pf_on_a_self_hosted_runner(self) -> None:
        text = read(SIGN_ACTION)
        step = text.split("- name: Force stapler onto TCP", 1)[1].split("\n    - name:", 1)[0]
        condition = re.search(r"^      if: (.*)$", step, flags=re.MULTILINE).group(1)
        self.assertIn("runner.environment != 'self-hosted'", condition)
        self.assertIn("inputs.self-hosted == ''", condition)

    def test_signing_keychain_is_temporary_and_always_removed(self) -> None:
        text = read(SIGN_ACTION)
        self.assertIn('keychain="$RUNNER_TEMP/cosmyx-signing.keychain-db"', text)
        # An account without a default keychain must not fail the prepare step.
        self.assertIn("{ security default-keychain -d user 2> /dev/null || true; }", text)
        cleanup = text.split("- name: Clean up the keychain and pf", 1)[1]
        self.assertIn("if: always() && steps.settings.outputs.enabled == 'true'", cleanup)
        self.assertIn('security delete-keychain "$keychain"', cleanup)
        self.assertIn("security list-keychains -d user -s", cleanup)
        # The login keychain is never edited or unlocked.
        self.assertNotIn("login.keychain", text)


if __name__ == "__main__":
    unittest.main()
