"""Pins how Orca's workflows pick and treat the fork's self-hosted macOS runner.

The macOS jobs of "Build all" run on the runner named by the repository variable
COSMYX_MACOS_RUNNER, except for pull requests from other forks, which get no secrets
and must never reach that machine. Steps that need sudo or change the machine
(pf rules, brew, deleting Xcodes) never run there.
"""
import unittest
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
SAME_REPO = ("(github.event_name != 'pull_request' || "
             "github.event.pull_request.head.repo.full_name == github.repository)")
MACOS_OS = ("${{ vars.COSMYX_MACOS_RUNNER && " + SAME_REPO
            + " && vars.COSMYX_MACOS_RUNNER || vars.SELF_HOSTED && 'orca-macos-arm64' || 'macos-15' }}")
NOT_SELF_HOSTED = "runner.environment != 'self-hosted'"


def load(name):
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def step(workflow, job, name):
    for s in workflow["jobs"][job]["steps"]:
        if s.get("name") == name:
            return s
    raise AssertionError(f"no step {name!r} in job {job!r}")


class MacosRunnerTest(unittest.TestCase):
    def test_macos_jobs_prefer_the_cosmyx_runner_except_for_fork_prs(self):
        jobs = load("build_all.yml")["jobs"]
        for job in ("build_macos_arch", "build_macos_universal", "unit_tests_macos_arm64"):
            with self.subTest(job=job):
                self.assertEqual(jobs[job]["with"]["os"], MACOS_OS)

    def test_no_macos_job_is_left_on_the_old_expression(self):
        text = (WORKFLOWS / "build_all.yml").read_text(encoding="utf-8")
        self.assertNotIn("os: ${{ vars.SELF_HOSTED && 'orca-macos-arm64' || 'macos-15' }}", text)

    def test_pf_step_never_runs_on_a_self_hosted_runner(self):
        s = step(load("build_orca.yml"), "build_orca", "Force stapler onto TCP")
        self.assertIn("sudo pfctl", s["run"])
        self.assertTrue(s["if"].endswith("&& " + NOT_SELF_HOSTED), s["if"])

    def test_free_disk_space_never_runs_on_a_self_hosted_runner(self):
        s = step(load("build_orca.yml"), "build_orca", "Free disk space")
        self.assertIn("sudo", s["run"])
        self.assertTrue(s["if"].endswith("&& " + NOT_SELF_HOSTED), s["if"])

    def test_brew_install_is_skipped_on_a_self_hosted_runner(self):
        guard = '[ "${{ runner.environment }}" != self-hosted ]'
        for name, job, title in (("build_orca.yml", "build_orca", "Install tools mac"),
                                 ("build_deps.yml", "build_deps", "Build on Mac ${{ inputs.arch }}")):
            with self.subTest(workflow=name):
                run = step(load(name), job, title)["run"]
                brew_guard = run.split("brew install")[0]
                self.assertIn(guard, brew_guard)

    def test_signing_keychains_are_saved_and_restored_on_a_self_hosted_runner(self):
        steps = load("build_orca.yml")["jobs"]["build_orca"]["steps"]
        names = [s.get("name") for s in steps]
        sign = names.index("Sign app and notary")
        save = steps[sign - 1]
        # The restore step comes after the DMG steps (kept clear of the Cosmyx steps placed
        # right after signing); no step between signing and restore may touch the keychains.
        restore_at = names.index("Delete intermediate per-arch artifacts") - 1
        restore = steps[restore_at]
        for s in steps[sign + 1:restore_at]:
            with self.subTest(between=s.get("name")):
                self.assertNotIn("security ", s.get("run", ""))
        sign_if = steps[sign]["if"]
        self.assertEqual(save.get("name"), "Save the user keychains")
        self.assertEqual(restore.get("name"), "Restore the user keychains")
        self.assertEqual(save["if"], sign_if + " && runner.environment == 'self-hosted'")
        self.assertEqual(restore["if"],
                         "always() && " + sign_if + " && runner.environment == 'self-hosted'")
        for s in (save, restore):
            with self.subTest(step=s["name"]):
                self.assertIn("security default-keychain", s["run"])
                self.assertIn("security list-keychain -d user", s["run"])
        self.assertIn("security delete-keychain", restore["run"])
        self.assertNotIn("set -e", restore["run"])

    def test_signing_keychain_uses_the_p12_password(self):
        # Orca's script unlocks the temporary keychain with P12_PASSWORD in
        # set-key-partition-list, so the keychain must be created with that same value.
        s = step(load("build_orca.yml"), "build_orca", "Sign app and notary")
        self.assertIn("-k $P12_PASSWORD $KEYCHAIN_PATH", s["run"])
        self.assertEqual(s["env"]["KEYCHAIN_PASSWORD"], "${{ secrets.P12_PASSWORD }}")


if __name__ == "__main__":
    unittest.main()
