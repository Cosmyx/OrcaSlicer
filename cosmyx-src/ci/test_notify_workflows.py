"""Pins how the fork's workflows send the n8n notifications.

"Build all" and "Publish to draft release" are watched from cosmyx-notify.yml
through workflow_run, so Orca's files carry no notify hook at all; the upstream
mirror notifies from its own job. Every notification is gated to the Cosmyx
repository and same-repository runs, reads the secrets through env only, runs
whatever the outcome and never fails the run.
"""
import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
ACTION = ROOT / ".github" / "actions" / "cosmyx-notify" / "action.yml"
SECRETS = {"COSMYX_WEBHOOK_URL": "${{ secrets.COSMYX_WEBHOOK_URL }}",
           "COSMYX_WEB_CREDENTIALS": "${{ secrets.COSMYX_WEB_CREDENTIALS }}"}
SAME_REPO = "github.event.workflow_run.head_repository.full_name == github.repository"


def load(path):
    # PyYAML reads the `on:` key as True.
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["on"] = data.pop(True, data.get("on"))
    return data


def notify_steps(job):
    return [s for s in job["steps"] if s.get("uses") == "./.github/actions/cosmyx-notify"]


class WatchedWorkflowsTest(unittest.TestCase):
    def setUp(self):
        self.workflow = load(WORKFLOWS / "cosmyx-notify.yml")

    def test_it_watches_the_completed_runs_of_the_orca_workflows_by_their_names(self):
        trigger = self.workflow["on"]["workflow_run"]
        self.assertEqual(trigger["types"], ["completed"])
        names = {load(WORKFLOWS / f)["name"] for f in ("build_all.yml", "publish_release.yml")}
        self.assertEqual(set(trigger["workflows"]), names)
        self.assertEqual(self.workflow["permissions"], {})

    def test_each_job_maps_its_workflow_to_its_problems(self):
        expected = {"build": ("Build all", "build-done", "build-failed", None),
                    "release": ("Publish to draft release", "release-done", "release-failed", "true")}
        for job_id, (name, done, failed, release) in expected.items():
            with self.subTest(job=job_id):
                job = self.workflow["jobs"][job_id]
                self.assertIn(f"github.event.workflow_run.name == '{name}'", job["if"])
                (step,) = notify_steps(job)
                self.assertEqual(step["with"]["command"], "run")
                self.assertEqual((step["with"]["done"], step["with"]["failed"], step["with"].get("release")),
                                 (done, failed, release))
                self.assertEqual(step["with"]["run"], "${{ toJSON(github.event.workflow_run) }}")

    def test_jobs_are_gated_to_the_fork_and_same_repo_runs_and_never_fail(self):
        for job_id, job in self.workflow["jobs"].items():
            with self.subTest(job=job_id):
                self.assertIn("github.repository == 'Cosmyx/OrcaSlicer'", job["if"])
                self.assertIn(SAME_REPO, job["if"])
                self.assertIs(job["continue-on-error"], True)
                self.assertEqual(job["runs-on"], "ubuntu-latest")

    def test_permissions_are_read_only_except_draft_release_listing(self):
        jobs = self.workflow["jobs"]
        self.assertEqual(jobs["build"]["permissions"],
                         {"actions": "read", "contents": "read", "pull-requests": "read"})
        self.assertEqual(jobs["release"]["permissions"],
                         {"actions": "read", "contents": "write", "pull-requests": "read"})

    def test_the_watched_run_code_is_never_checked_out(self):
        for job_id, job in self.workflow["jobs"].items():
            for step in job["steps"]:
                if str(step.get("uses", "")).startswith("actions/checkout"):
                    with self.subTest(job=job_id):
                        self.assertNotIn("ref", step.get("with", {}))
                        self.assertNotIn("repository", step.get("with", {}))


class MirrorTest(unittest.TestCase):
    def setUp(self):
        self.job = load(WORKFLOWS / "cosmyx-upstream-mirror.yml")["jobs"]["mirror"]
        self.steps = {s.get("name"): s for s in self.job["steps"]}

    def test_a_failed_mirror_is_notified_with_the_fitting_problem(self):
        step = self.steps["Notify the failed mirror"]
        self.assertEqual(step["if"], "failure()")
        self.assertEqual(step["with"]["problem"], "${{ steps.mirror.outputs.problem || 'sync-replay-failed' }}")
        run = self.steps["Move UPSTREAM/main to OrcaSlicer main"]["run"]
        self.assertEqual(self.steps["Move UPSTREAM/main to OrcaSlicer main"]["id"], "mirror")
        # Only the refused fast-forward names the safety problem.
        self.assertEqual(run.count('echo "problem=sync-safety-refused" >> "$GITHUB_OUTPUT"'), 1)
        refused = run.split('echo "problem=sync-safety-refused"')[0].rsplit("\n", 1)[0]
        self.assertTrue(refused.rstrip().endswith("-F force=false > /dev/null \\"), refused[-200:])

    def test_the_upstream_release_check_runs_on_every_run(self):
        step = self.steps["Notify a newer upstream release"]
        self.assertEqual((step["if"], step["with"]["command"]), ("always()", "upstream-release"))

    def test_the_script_is_checked_out_whatever_the_mirror_did(self):
        names = list(self.steps)
        checkout = self.steps["Check out the notify script"]
        self.assertEqual(checkout["if"], "always()")
        self.assertLess(names.index("Check out the notify script"), names.index("Notify the failed mirror"))

    def test_the_job_token_can_read_the_run(self):
        permissions = load(WORKFLOWS / "cosmyx-upstream-mirror.yml")["permissions"]
        self.assertEqual(permissions, {"contents": "read", "actions": "read", "pull-requests": "read"})


class SecretsTest(unittest.TestCase):
    def test_every_notify_step_passes_the_secrets_through_env_only(self):
        for name in ("cosmyx-notify.yml", "cosmyx-upstream-mirror.yml"):
            for job_id, job in load(WORKFLOWS / name)["jobs"].items():
                for step in notify_steps(job):
                    with self.subTest(workflow=name, job=job_id, step=step.get("name")):
                        self.assertEqual(step["env"], SECRETS)
                        self.assertNotIn("secrets.", str(step.get("with", {})))

    def test_no_other_workflow_names_the_webhook_secrets(self):
        for path in WORKFLOWS.glob("*.yml"):
            if path.name in ("cosmyx-notify.yml", "cosmyx-upstream-mirror.yml"):
                continue
            with self.subTest(workflow=path.name):
                self.assertNotIn("COSMYX_WEB", path.read_text(encoding="utf-8"))

    def test_orca_workflows_carry_no_notify_hook(self):
        for name in ("build_all.yml", "publish_release.yml"):
            with self.subTest(workflow=name):
                self.assertNotIn("cosmyx-notify", (WORKFLOWS / name).read_text(encoding="utf-8"))


class ActionTest(unittest.TestCase):
    def setUp(self):
        self.action = yaml.safe_load(ACTION.read_text(encoding="utf-8"))
        (self.step,) = self.action["runs"]["steps"]

    def test_inputs_reach_the_script_through_env_only(self):
        run = self.step["run"]
        self.assertNotIn("${{", run)
        for name in self.action["inputs"]:
            with self.subTest(input=name):
                self.assertIn(f"${{{{ inputs.{name} }}}}", self.step["env"].values())
        self.assertEqual(self.step["env"]["GH_TOKEN"], "${{ github.token }}")
        self.assertEqual(self.step["env"]["COSMYX_RUN_JSON"], "${{ inputs.run }}")

    def test_it_never_fails_the_job(self):
        self.assertIs(self.step["continue-on-error"], True)
        self.assertTrue(self.step["run"].rstrip().endswith(
            '|| echo "::warning::Cosmyx notify could not run; the job result is unchanged."'))

    def test_python_is_found_on_every_os(self):
        self.assertIn('py="$(command -v python3 || command -v python)"', self.step["run"])
        self.assertIn('"$GITHUB_WORKSPACE/cosmyx-src/ci/notify.py"', self.step["run"])

    def test_every_command_and_problem_used_exists(self):
        import notify
        commands = set(re.findall(r"^\s*(\w[\w-]*)\) args=", self.step["run"], re.M))
        self.assertEqual(commands, {"send", "run"})
        for name in ("cosmyx-notify.yml", "cosmyx-upstream-mirror.yml"):
            for job in load(WORKFLOWS / name)["jobs"].values():
                for step in notify_steps(job):
                    with_ = step["with"]
                    self.assertIn(with_.get("command", "send"), ("send", "run", "upstream-release"))
                    for key in ("done", "failed"):
                        if key in with_:
                            self.assertIn(with_[key], notify.PROBLEMS)
                    for problem in re.findall(r"'([a-z-]+)'", str(with_.get("problem", ""))):
                        self.assertIn(problem, notify.PROBLEMS)


if __name__ == "__main__":
    unittest.main()
