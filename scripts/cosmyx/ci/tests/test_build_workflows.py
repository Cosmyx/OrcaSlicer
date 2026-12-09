"""Static tests of the Cosmyx build workflows (contract 1.10, decisions 0248 and 0251).

They read .github/workflows/{build,build-deps,build-app,release,checks}.yml and
the apt-install-deps and tests actions as YAML. PyYAML is not in the standard library: when
it is missing these tests skip with that reason, unless COSMYX_REQUIRE_YAML=1
(set by the Linux tests job of build.yml, which installs it), where a missing
PyYAML is a failure.
"""

from __future__ import annotations

import json
import os
import re
import sys
import unittest
from pathlib import Path

CI_DIR = Path(__file__).resolve().parents[1]
ROOT = CI_DIR.parents[2]
sys.path.insert(0, str(CI_DIR))

import build_plan  # noqa: E402
from release_lib import dispatch  # noqa: E402

try:
    import yaml
except ImportError:  # pragma: no cover - depends on the interpreter
    yaml = None

WORKFLOWS = ROOT / ".github" / "workflows"
UPSTREAM = ROOT / ".github_from_upstream"
BUILD = WORKFLOWS / "build.yml"
DEPS = WORKFLOWS / "build-deps.yml"
APP = WORKFLOWS / "build-app.yml"
RELEASE = WORKFLOWS / "release.yml"
CHECKS = WORKFLOWS / "checks.yml"
APT = ROOT / ".github" / "actions" / "apt-install-deps" / "action.yml"
TESTS_ACTION = ROOT / ".github" / "actions" / "tests" / "action.yml"
MARK = "# Cosmyx"

# Composite actions other tasks write (contract 1.2); the build may call them
# before they land on this branch.
PEER_ACTIONS = {"prepare", "package-names", "sign-macos", "sign-windows", "notify"}
FORBIDDEN_UPLOAD = re.compile(r"pdb|msix|validator|flatpak|generate_system_cache|fingerprint|test", re.I)


def require_yaml() -> None:
    if yaml is None:
        if os.environ.get("COSMYX_REQUIRE_YAML", "").strip() == "1":
            raise AssertionError("PyYAML is required (COSMYX_REQUIRE_YAML=1) but is not installed")
        raise unittest.SkipTest("PyYAML is not installed; the Linux tests job runs these with it")


def load(path: Path) -> dict:
    require_yaml()
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    # YAML 1.1 reads the key `on` as the boolean true.
    if True in data:
        data["on"] = data.pop(True)
    return data


def steps(workflow: dict, job: str) -> list[dict]:
    return workflow["jobs"][job]["steps"]


def step_names(workflow: dict, job: str) -> list[str]:
    return [step.get("name", step.get("uses", "")) for step in steps(workflow, job)]


def find(workflow: dict, job: str, name: str) -> dict:
    for step in steps(workflow, job):
        if step.get("name") == name:
            return step
    raise AssertionError(f"step {name!r} not in job {job}")


def needs(job: dict) -> set[str]:
    value = job.get("needs", [])
    return {value} if isinstance(value, str) else set(value)


class FilesTest(unittest.TestCase):
    def test_files_parse_and_are_lf(self) -> None:
        for path in (BUILD, DEPS, APP, APT, RELEASE, CHECKS, TESTS_ACTION):
            with self.subTest(path.as_posix()):
                raw = path.read_bytes()
                self.assertNotIn(b"\r", raw)
                self.assertTrue(raw.endswith(b"\n"))
                self.assertIsInstance(load(path), dict)

    def test_apt_action_is_the_upstream_copy(self) -> None:
        upstream = UPSTREAM / "actions" / "apt-install-deps" / "action.yml"
        if not upstream.is_file():
            self.skipTest("no .github_from_upstream in this tree")
        # Upstream's files keep upstream's attributes and may be CRLF in a
        # Windows checkout; git stores them LF, like the copy.
        self.assertEqual(APT.read_bytes(), upstream.read_bytes().replace(b"\r\n", b"\n"))

    def test_no_event_trigger_but_dispatch_and_call(self) -> None:
        # build.yml is dispatched only, release.yml included (decision 0251):
        # called, it would run in the caller's context.
        self.assertEqual(set(load(BUILD)["on"]), {"workflow_dispatch"})
        self.assertEqual(set(load(DEPS)["on"]), {"workflow_call"})
        self.assertEqual(set(load(APP)["on"]), {"workflow_call"})
        for path in (BUILD, DEPS, APP):
            text = path.read_text(encoding="utf-8")
            for event in ("workflow_run", "pull_request:", "push:", "schedule:"):
                with self.subTest((path.name, event)):
                    self.assertNotRegex(text, rf"(?m)^\s+{event}|^{event}")

    def test_only_existing_or_peer_local_actions_and_workflows(self) -> None:
        for path in (BUILD, DEPS, APP):
            for match in re.finditer(r"uses:\s*\./\.github/([^\s#]+)", path.read_text(encoding="utf-8")):
                target = match.group(1)
                with self.subTest((path.name, target)):
                    if target.startswith("actions/"):
                        name = target.split("/")[1]
                        self.assertTrue(
                            (ROOT / ".github" / target).exists() or name in PEER_ACTIONS,
                            f"{target} is neither on this branch nor a Cosmyx action of contract 1.2",
                        )
                    else:
                        self.assertIn(target, ("workflows/build-deps.yml", "workflows/build-app.yml"))

    def test_no_upstream_workflow_or_action_is_called(self) -> None:
        for path in (BUILD, DEPS, APP):
            text = path.read_text(encoding="utf-8")
            for name in ("build_orca.yml", "build_deps.yml", "build_check_cache.yml", "unit_tests.yml",
                         "build_flatpak.yml", "publish_release.yml", "deploy-nightly", "mcp_sweep.yml",
                         ".github_from_upstream"):
                with self.subTest((path.name, name)):
                    self.assertNotRegex(text, rf"uses:.*{re.escape(name)}")


class MarkersTest(unittest.TestCase):
    """Every line the upstream sources do not have ends with the Cosmyx marker."""

    def check(self, copy: Path, sources: list[str]) -> None:
        paths = [UPSTREAM / "workflows" / name for name in sources]
        if not all(path.is_file() for path in paths):
            self.skipTest("no .github_from_upstream in this tree")
        upstream = set()
        for path in paths:
            upstream.update(path.read_text(encoding="utf-8").split("\n"))
        for number, line in enumerate(copy.read_text(encoding="utf-8").split("\n"), 1):
            if line.strip() and line not in upstream:
                with self.subTest(f"{copy.name}:{number}"):
                    self.assertTrue(line.endswith(MARK), f"{copy.name}:{number} lacks the marker: {line.strip()}")

    def test_build_app(self) -> None:
        self.check(APP, ["build_orca.yml", "unit_tests.yml"])

    def test_build_deps(self) -> None:
        self.check(DEPS, ["build_deps.yml", "build_check_cache.yml"])

    def test_build(self) -> None:
        self.check(BUILD, ["build_all.yml", "build_check_cache.yml", "publish_release.yml", "unit_tests.yml"])

    def test_no_marker_breaks_a_shell_line_continuation(self) -> None:
        for path in (BUILD, DEPS, APP):
            self.assertNotIn("\\ " + MARK, path.read_text(encoding="utf-8"), path.name)


OSES = ("linux", "windows", "macos")
# Steps gated on the upstream repository never run on the fork.
UPSTREAM_ONLY = "github.repository == 'OrcaSlicer/OrcaSlicer'"


class BuildTest(unittest.TestCase):
    JOBS = {"tests", "plan", "app-macos-universal", "display-tests-macos", "publish", "notify"} | {
        f"{kind}-{os_name}" for kind in ("deps", "app", "checks") for os_name in OSES
    }

    def setUp(self) -> None:
        self.wf = load(BUILD)
        self.jobs = self.wf["jobs"]

    def test_name_and_inputs(self) -> None:
        self.assertEqual(self.wf["name"], "Cosmyx build")
        inputs = self.wf["on"]["workflow_dispatch"]["inputs"]
        self.assertEqual(set(inputs), {"os", "mode", "dry_run", "release_version", "release_run"})
        for name in ("release_version", "release_run"):
            self.assertEqual((inputs[name]["type"], inputs[name]["default"]), ("string", ""))
        self.assertEqual(inputs["os"]["type"], "choice")
        self.assertEqual(inputs["os"]["options"], ["all", "macos", "windows", "linux"])
        self.assertEqual(inputs["os"]["default"], "all")
        self.assertEqual(inputs["mode"]["options"], ["dev", "release"])
        self.assertEqual(inputs["mode"]["default"], "dev")
        self.assertEqual(inputs["dry_run"]["type"], "boolean")
        self.assertIs(inputs["dry_run"]["default"], False)

    def test_concurrency(self) -> None:
        self.assertEqual(self.wf["concurrency"]["group"], "cosmyx-build-${{ github.ref }}")
        self.assertIs(self.wf["concurrency"]["cancel-in-progress"], False)

    def test_job_ids_and_graph(self) -> None:
        self.assertEqual(set(self.jobs), self.JOBS)
        self.assertEqual(needs(self.jobs["tests"]), set())
        self.assertEqual(needs(self.jobs["plan"]), {"tests"})
        self.assertEqual(needs(self.jobs["publish"]), {"plan"} | {f"checks-{os_name}" for os_name in OSES})
        self.assertEqual(needs(self.jobs["notify"]), self.JOBS - {"notify"})
        # Every run notifies, success included (decision 0253); n8n filters.
        self.assertEqual(self.jobs["notify"]["if"], "always()")

    def test_each_os_chain_needs_only_its_own_os(self) -> None:
        # One OS's failed or skipped leg must never skip another OS's jobs:
        # every job after plan needs plan and jobs of its own OS only, and the
        # implicit success() of its condition then only sees its own chain.
        chain = {
            "linux": [("deps-linux", {"plan"}), ("app-linux", {"plan", "deps-linux"}),
                      ("checks-linux", {"plan", "app-linux"})],
            "windows": [("deps-windows", {"plan"}), ("app-windows", {"plan", "deps-windows"}),
                        ("checks-windows", {"plan", "app-windows"})],
            "macos": [("deps-macos", {"plan"}), ("app-macos", {"plan", "deps-macos"}),
                      ("app-macos-universal", {"plan", "app-macos"}),
                      ("display-tests-macos", {"plan", "app-macos"}),
                      ("checks-macos", {"plan", "app-macos-universal", "display-tests-macos"})],
        }
        for os_name, jobs in chain.items():
            for job_id, expected in jobs:
                job = self.jobs[job_id]
                with self.subTest(job_id):
                    self.assertEqual(needs(job), expected)
                    self.assertTrue(job["if"].startswith(f"needs.plan.outputs.has_{os_name} == 'true'"))
                    if job_id != "checks-macos":
                        self.assertEqual(job["if"], f"needs.plan.outputs.has_{os_name} == 'true'")
                    if "strategy" in job:
                        self.assertIs(job["strategy"]["fail-fast"], False)
                        self.assertEqual(
                            job["strategy"]["matrix"], f"${{{{ fromJSON(needs.plan.outputs.{os_name}_matrix) }}}}"
                        )

    def test_a_failed_os_skips_only_its_own_chain(self) -> None:
        # Walk the graph as GitHub does (implicit success(): a job runs only
        # when every job it needs succeeded), failing one OS's job each time.
        def results(failed: str) -> dict[str, str]:
            done: dict[str, str] = {"tests": "success", "plan": "success"}
            pending = [job for job in self.jobs if job not in done and job != "notify"]
            while pending:
                for job_id in list(pending):
                    deps = needs(self.jobs[job_id])
                    if not deps <= set(done):
                        continue
                    pending.remove(job_id)
                    # checks-macos lets a skipped display-tests-macos through (its if).
                    allowed = {"success", "skipped"} if job_id == "checks-macos" else {"success"}
                    blocked = any(done[dep] not in (allowed if dep == "display-tests-macos" else {"success"})
                                  for dep in deps)
                    if blocked:
                        done[job_id] = "skipped"
                    else:
                        done[job_id] = "failure" if job_id == failed else "success"
            return done

        # The hosted job runs whenever the macOS build succeeded (it passes on
        # its own when nothing was kept off), and the chain goes on.
        done = results("")
        self.assertEqual(done["display-tests-macos"], "success")
        self.assertEqual(done["checks-macos"], "success")
        self.assertEqual(done["publish"], "success")
        checks_if = self.jobs["checks-macos"]["if"]
        for part in ("!cancelled()", "needs.app-macos-universal.result == 'success'",
                     "needs.display-tests-macos.result == 'success'", "needs.display-tests-macos.result == 'skipped'"):
            self.assertIn(part, checks_if)
        self.assertNotIn("always()", checks_if)
        for failed, os_name in (("deps-linux", "linux"), ("app-windows", "windows"), ("app-macos", "macos"),
                                ("app-macos-universal", "macos"), ("display-tests-macos", "macos")):
            with self.subTest(failed):
                done = results(failed)
                for job_id, result in done.items():
                    own = job_id.endswith(os_name) or (os_name == "macos" and job_id == "app-macos-universal")
                    if failed == "display-tests-macos" and job_id == "app-macos-universal":
                        own = False  # it does not wait for the display tests
                    if job_id in ("tests", "plan") or not own:
                        if job_id != "publish":
                            self.assertEqual(result, "success", job_id)
                self.assertEqual(done["publish"], "skipped")
        # The failed OS is what notify reports.
        items = build_plan.failed_items({"app-windows": {"result": "failure"}, "app-linux": {"result": "success"},
                                         "checks-macos": {"result": "success"}, "checks-windows": {"result": "skipped"}})
        self.assertEqual([item["id"] for item in items], ["app-windows: failure"])

    def test_tests_job(self) -> None:
        # The list of tests lives in the shared tests action (TestsActionTest), the same
        # one the PR checks call: this job only gives it the run's mode and number.
        job = self.jobs["tests"]
        self.assertEqual(job["strategy"]["matrix"]["os"], ["ubuntu-latest", "windows-latest"])
        self.assertEqual(job["timeout-minutes"], 45)
        self.assertEqual(step_names(self.wf, "tests"), ["actions/checkout@v7", "Run the Cosmyx tests"])
        tests = find(self.wf, "tests", "Run the Cosmyx tests")
        self.assertEqual(tests["uses"], "./.github/actions/tests")
        self.assertEqual(tests["with"], {"mode": "${{ inputs.mode }}", "run-number": "${{ github.run_number }}"})

    def test_plan_outputs(self) -> None:
        outputs = set(self.jobs["plan"]["outputs"])
        for name in ("matrix", "ref", "version", "profile_version", "sign_windows", "retention_days", "tag",
                     "macos_runner", "checks_runners", *(f"{os_name}_matrix" for os_name in OSES),
                     *(f"has_{os_name}" for os_name in OSES)):
            self.assertIn(name, outputs)
        self.assertEqual(self.jobs["plan"]["runs-on"], "ubuntu-latest")

    def test_release_plan_pushes_only_outside_dry_run(self) -> None:
        step = find(self.wf, "plan", "Plan the release")
        self.assertEqual(step["if"], "inputs.mode == 'release'")
        self.assertEqual(step["env"]["PUSH"], "${{ !inputs.dry_run && '--push' || '' }}")
        self.assertIn("release-plan", step["run"])
        # Dispatched by release.yml, the plan builds its own branch and checks the version.
        self.assertEqual(step["env"]["BUILD_REF"], "${{ github.ref }}")
        self.assertEqual(step["env"]["EXPECT_VERSION"], "${{ inputs.release_version }}")
        self.assertIn('--ref "$BUILD_REF"', step["run"])
        self.assertIn('--expect-version="$EXPECT_VERSION"', step["run"])
        self.assertEqual(self.jobs["plan"]["outputs"]["changelog"], "${{ steps.release.outputs.changelog }}")

    def test_every_checkout_takes_the_commit_of_this_run(self) -> None:
        # Dispatched on a branch, the default checkout is the branch tip when
        # the job starts, which may have moved since github.sha: every checkout
        # of build.yml and of the workflows it calls names its commit.
        allowed = {
            BUILD: {"${{ github.sha }}", "${{ needs.plan.outputs.ref }}"},
            DEPS: {"${{ inputs.ref }}"},
            APP: {"${{ inputs.ref }}"},
        }
        for path, refs in allowed.items():
            for job_id, job in load(path)["jobs"].items():
                for step in job.get("steps", []) or []:
                    if str(step.get("uses", "")).startswith("actions/checkout@"):
                        with self.subTest(workflow=path.name, job=job_id, step=step.get("name")):
                            self.assertIn((step.get("with") or {}).get("ref"), refs)
        for job_id in ("tests", "plan"):
            with self.subTest(job_id):
                self.assertEqual(self.jobs[job_id]["steps"][0]["with"]["ref"], "${{ github.sha }}")
        self.assertEqual(self.jobs["plan"]["outputs"]["ref"],
                         "${{ steps.release.outputs.ref || steps.head.outputs.sha }}")
        for job_id in ("deps-linux", "deps-windows", "deps-macos"):
            with self.subTest(job_id):
                self.assertEqual(self.jobs[job_id]["with"]["ref"], "${{ needs.plan.outputs.ref }}")

    def test_release_publisher_gate_comes_first(self) -> None:
        # Only RELEASE_PUBLISHER may release (decision 0251): the check runs in
        # every release run, dry runs included, never in dev, before any other
        # release step; every job but the tests waits for the plan job.
        names = step_names(self.wf, "plan")
        gate = find(self.wf, "plan", "Restrict to the release publishers")
        self.assertEqual(gate["if"], "inputs.mode == 'release'")
        # Both actors (a re-run by a non-publisher is refused); the bot of a
        # release.yml dispatch passes only through its release_run.
        self.assertEqual(gate["env"], {
            "GH_TOKEN": "${{ github.token }}", "ACTOR": "${{ github.triggering_actor }}",
            "FIRST_ACTOR": "${{ github.actor }}", "PUBLISHERS": "${{ vars.RELEASE_PUBLISHER }}",
            "RELEASE_RUN": "${{ inputs.release_run }}"})
        self.assertIn("$JUST release-publisher", gate["run"])
        self.assertIn('--actor="$ACTOR" --actor="$FIRST_ACTOR"', gate["run"])
        self.assertIn('--release-run="$RELEASE_RUN"', gate["run"])
        self.assertEqual(self.jobs["plan"]["permissions"].get("actions"), "read")
        self.assertIn('--publishers="$PUBLISHERS"', gate["run"])
        index = names.index("Restrict to the release publishers")
        for step in steps(self.wf, "plan")[:index]:
            self.assertNotIn("release", str(step.get("if", "")) + step.get("run", ""))
        self.assertLess(index, names.index("Plan the release"))
        self.assertEqual(self.jobs["plan"]["needs"], "tests")
        self.assertNotIn("needs", self.jobs["tests"])

        def upstream_of(job_id: str) -> set[str]:
            found: set[str] = set()
            for parent in needs(self.jobs[job_id]):
                found |= {parent} | upstream_of(parent)
            return found

        for job_id in self.jobs:
            if job_id not in ("tests", "plan"):
                with self.subTest(job_id):
                    self.assertIn("plan", upstream_of(job_id))

    def test_publish_is_release_only_and_dry_run_creates_no_draft(self) -> None:
        self.assertEqual(self.jobs["publish"]["if"], "inputs.mode == 'release'")
        step = find(self.wf, "publish", "Create the draft release")
        self.assertIn("release-publish", step["run"])
        self.assertEqual(step["env"]["DRY_RUN"], "${{ inputs.dry_run && '--dry-run' || '' }}")

    def test_app_jobs_call_build_app_with_the_contract_inputs(self) -> None:
        legs = [(f"app-{os_name}", False) for os_name in OSES]
        for job_id, combine in (*legs, ("app-macos-universal", True)):
            job = self.jobs[job_id]
            with self.subTest(job_id):
                self.assertEqual(job["uses"], "./.github/workflows/build-app.yml")
                self.assertEqual(job["secrets"], "inherit")
                self.assertEqual(set(job["with"]), set(load(APP)["on"]["workflow_call"]["inputs"]))
                self.assertIs(job["with"]["macos-combine-only"], combine)
                self.assertEqual(job["with"]["ref"], "${{ needs.plan.outputs.ref }}")
                self.assertEqual(job["permissions"].get("id-token"), "write")
        for os_name in OSES:
            with self.subTest(os_name):
                self.assertEqual(self.jobs[f"app-{os_name}"]["with"]["os"], "${{ matrix.os }}")
                self.assertEqual(
                    self.jobs[f"app-{os_name}"]["with"]["sign-windows"], "${{ needs.plan.outputs.sign_windows == 'true' }}"
                )
        self.assertIs(self.jobs["app-macos-universal"]["with"]["sign-windows"], False)
        self.assertEqual(self.jobs["app-macos-universal"]["with"]["os"], "${{ needs.plan.outputs.macos_runner }}")

    def test_deps_jobs(self) -> None:
        for os_name in OSES:
            job = self.jobs[f"deps-{os_name}"]
            with self.subTest(os_name):
                self.assertEqual(job["uses"], "./.github/workflows/build-deps.yml")
                self.assertEqual(set(job["with"]), {"os", "arch", "ref", "force-build"})
                self.assertEqual(job["with"]["ref"], "${{ needs.plan.outputs.ref }}")

    def test_run_blocks_take_no_expression(self) -> None:
        # Values reach the shell through env, never pasted into the script:
        # an expression is substituted before the shell parses it, so a branch
        # name or input holding quotes or $(...) would run as code. Steps gated
        # on the upstream repository never run on the fork.
        for path in (BUILD, DEPS, APP):
            for job_id, job in load(path)["jobs"].items():
                for step in job.get("steps", []):
                    if UPSTREAM_ONLY in str(step.get("if", "")):
                        continue
                    with self.subTest((path.name, job_id, step.get("name"))):
                        self.assertNotIn("${{", step.get("run", ""))

    def test_only_intermediate_uploads(self) -> None:
        names = []
        for job_id, job in self.jobs.items():
            for step in job.get("steps", []):
                if str(step.get("uses", "")).startswith("actions/upload-artifact"):
                    names.append(step["with"]["name"])
                    with self.subTest(job_id):
                        self.assertIn(step["with"]["name"], ("cosmyx-release-notes", "cosmyx-trad"))
                        # cosmyx-trad follows the packages (asserted below); the notes live one day.
                        if step["with"]["name"] == "cosmyx-release-notes":
                            self.assertEqual(step["with"]["retention-days"], 1)
        self.assertEqual(sorted(names), ["cosmyx-release-notes", "cosmyx-trad"])
        deleted = find(self.wf, "publish", "Delete the intermediate artifacts")["with"]["name"]
        self.assertEqual(deleted, "cosmyx-release-notes")

    def test_plan_builds_the_translations_once_and_uploads_them(self) -> None:
        # Decision 0258: one gettext on Linux, before any release step pushes a tag.
        names = step_names(self.wf, "plan")
        install = find(self.wf, "plan", "Install gettext")
        self.assertIn("apt-get install -y -qq gettext", install["run"])
        build = find(self.wf, "plan", "Build the Cosmyx translations")
        self.assertEqual(build["run"].split(" # Cosmyx")[0].strip(),
                         '$JUST build-plan trad --mode "$BUILD_MODE" --out "$RUNNER_TEMP/cosmyx-trad"')
        self.assertNotIn("if", build)
        upload = find(self.wf, "plan", "Hand the translations to the build legs")
        self.assertEqual(upload["uses"], "actions/upload-artifact@v7")
        self.assertEqual(upload["with"], {"name": "cosmyx-trad", "path": "${{ runner.temp }}/cosmyx-trad",
                                          "retention-days": "${{ fromJSON(steps.plan.outputs.retention_days) }}",
                                          "overwrite": True, "if-no-files-found": "error"})
        # Kept as long as the packages: re-running a failed leg days later still finds it.
        self.assertLess(step_names(self.wf, "plan").index("Plan the legs"),
                        step_names(self.wf, "plan").index("Hand the translations to the build legs"))
        order = [names.index(name) for name in ("Restrict to the release publishers", "Install gettext",
                                                "Build the Cosmyx translations",
                                                "Hand the translations to the build legs", "Plan the release")]
        self.assertEqual(order, sorted(order))

    def test_every_build_leg_waits_for_the_plan(self) -> None:
        # The legs download cosmyx-trad: each app job runs after the plan job.
        for job_id in ("app-linux", "app-windows", "app-macos", "app-macos-universal"):
            with self.subTest(job_id):
                self.assertIn("plan", needs(self.jobs[job_id]))

    def test_notify(self) -> None:
        step = find(self.wf, "notify", "Notify")
        self.assertEqual(step["uses"], "./.github/actions/notify")
        self.assertEqual(step["if"], "always()")
        self.assertEqual(set(step["env"]), {"COSMYX_WEBHOOK_URL", "COSMYX_WEB_CREDENTIALS"})
        self.assertEqual(set(step["with"]), {"problem", "outcome", "items", "summary", "context", "release"})
        for name in ("outcome", "items", "summary", "context", "release"):
            self.assertIn(f"steps.outcome.outputs.{name}", step["with"][name])
        decide = find(self.wf, "notify", "Decide what to report")
        self.assertEqual(decide["id"], "outcome")
        self.assertEqual(decide["env"]["NEEDS_JSON"], "${{ toJSON(needs) }}")
        self.assertIn("$JUST build-plan outcome --mode", decide["run"])
        # Lookups of the run, its jobs, logs and artifacts, and the branch's pull request.
        self.assertEqual(self.jobs["notify"]["permissions"],
                         {"contents": "read", "actions": "read", "pull-requests": "read"})
        # The draft release links reach the notify job through the publish job outputs.
        outputs = self.jobs["publish"]["outputs"]
        self.assertEqual(outputs["release_url"], "${{ steps.publish.outputs.release_url }}")
        self.assertEqual(outputs["release_assets"], "${{ steps.publish.outputs.release_assets }}")
        self.assertEqual(find(self.wf, "publish", "Create the draft release")["id"], "publish")

    def test_display_tests_macos_runs_the_kept_off_tests_on_a_hosted_mac(self) -> None:
        job = self.jobs["display-tests-macos"]
        self.assertEqual(job["name"], "Display tests macos")
        # A GitHub-hosted arm64 label, never the planned (possibly self-hosted) runner.
        self.assertEqual(job["runs-on"], "macos-15")
        self.assertEqual(job["permissions"], {"contents": "read", "actions": "write"})
        checkout = job["steps"][0]
        self.assertEqual(checkout["with"]["ref"], "${{ needs.plan.outputs.ref }}")
        self.assertEqual(checkout["with"]["sparse-checkout"].split(), ["scripts", "tests", "resources"])
        # Found by its exact artifact name, as a pattern with no wildcard: an
        # absent artifact downloads nothing and the run step says so.
        download = find(self.wf, "display-tests-macos", "Download the display tests")
        self.assertEqual(download["with"]["pattern"], "cosmyx-display-tests-macos-arm64")
        self.assertNotIn("name", download["with"])
        self.assertIs(download["with"]["merge-multiple"], True)
        self.assertEqual(download["with"]["path"], "display-tests")
        self.assertNotIn("continue-on-error", download)
        run = find(self.wf, "display-tests-macos", "Run the display tests")
        self.assertEqual(run["run"].split(" # Cosmyx")[0],
                         "$JUST display-tests-run --bundle display-tests/cosmyx-display-tests.tar --link-build-root"
                         " --if-present")
        self.assertNotIn("continue-on-error", run)
        delete = find(self.wf, "display-tests-macos", "Delete the intermediate artifact")
        self.assertEqual(delete["with"]["name"], "cosmyx-display-tests-macos-arm64")
        self.assertNotIn("if", delete)  # only once the tests passed: a rerun still finds it
        self.assertEqual(step_names(self.wf, "display-tests-macos")[-1], "Delete the intermediate artifact")
        # The artifact comes from build-app.yml; no job output carries the
        # decision (matrix legs overwrite each other's outputs).
        app = load(APP)
        self.assertNotIn("outputs", app["on"]["workflow_call"])
        self.assertNotIn("outputs", app["jobs"]["build_orca"])
        self.assertNotIn("outputs.display-tests", BUILD.read_text(encoding="utf-8"))
        self.assertEqual(self.jobs["display-tests-macos"]["if"], "needs.plan.outputs.has_macos == 'true'")
        upload = find(app, "build_orca", "Upload display tests mac")
        self.assertEqual(upload["with"]["name"], download["with"]["pattern"])
        self.assertEqual(upload["if"], "steps.display_tests.outputs.skipped == 'true'")
        # A failed upload fails the arm64 leg, so app-macos fails and the
        # hosted job never mistakes a lost bundle for "nothing kept off".
        self.assertEqual(upload["with"]["if-no-files-found"], "error")
        self.assertNotIn("continue-on-error", upload)
        self.assertNotIn("continue-on-error", app["jobs"]["build_orca"])
        prepare = find(app, "build_orca", "Keep display tests off a Mac without a screen")
        self.assertNotIn("continue-on-error", prepare)
        self.assertEqual(needs(self.jobs["display-tests-macos"]), {"plan", "app-macos"})
        self.assertIn("display-tests-macos", needs(self.jobs["notify"]))

    def test_checks_call_the_recipes(self) -> None:
        for os_name in OSES:
            job = self.jobs[f"checks-{os_name}"]
            with self.subTest(os_name):
                self.assertEqual(job["env"]["OS_NAME"], os_name)
                self.assertEqual(job["runs-on"], f"${{{{ fromJSON(needs.plan.outputs.checks_runners).{os_name} }}}}")
                runs = " ".join(step.get("run", "") for step in job["steps"])
                self.assertIn("$JUST artifact-checks --os", runs)
                self.assertIn("$JUST smoke --os", runs)
                self.assertNotIn("matrix.", json.dumps(job))

    def test_workflow_calls_recipes_not_scripts(self) -> None:
        for job_id, job in self.jobs.items():
            for step in job.get("steps", []):
                with self.subTest((job_id, step.get("name"))):
                    self.assertNotRegex(step.get("run", ""), r"\bpython3?\s+[\w./-]+\.py\b")


class TestsActionTest(unittest.TestCase):
    """The shared tests action (decision 0256): build.yml's tests job and checks.yml."""

    def setUp(self) -> None:
        self.action = load(TESTS_ACTION)
        self.steps = self.action["runs"]["steps"]

    def step(self, name: str) -> dict:
        for step in self.steps:
            if step.get("name") == name:
                return step
        raise AssertionError(f"step {name!r} not in the tests action")

    def test_composite_with_mode_and_run_number(self) -> None:
        self.assertEqual(self.action["runs"]["using"], "composite")
        self.assertEqual(self.action["inputs"]["mode"]["default"], "dev")
        self.assertEqual(self.action["inputs"]["run-number"]["default"], "")

    def test_order_of_the_steps(self) -> None:
        self.assertEqual([step.get("name", step.get("uses")) for step in self.steps], [
            "actions/setup-python@v7", "Install just", "Install the Linux test tools", "Install Pester 5",
            "Run the Cosmyx CI script tests", "Choose the Cosmyx branding mode", "Run the feature script tests",
            "Check the decision register",
            "Check the Cosmyx profiles"])
        self.assertEqual(self.steps[0]["with"]["python-version"], "3.12")
        self.assertEqual(self.step("Install just")["uses"], "taiki-e/install-action@v2")
        self.assertEqual(self.step("Install just")["with"]["tool"], "just@1.40.0")

    def test_every_run_step_names_its_shell(self) -> None:
        for step in self.steps:
            if "run" in step:
                with self.subTest(step["name"]):
                    self.assertIn(step["shell"], ("bash", "pwsh"))

    def test_recipes_and_requirements_per_os(self) -> None:
        just = "just -f scripts/cosmyx/ci/justfile"
        ci = self.step("Run the Cosmyx CI script tests")
        self.assertEqual(ci["run"], f"{just} test")
        self.assertEqual(ci["env"]["COSMYX_REQUIRE_PESTER"], "${{ runner.os == 'Windows' && '1' || '0' }}")
        self.assertEqual(ci["env"]["COSMYX_REQUIRE_YAML"], "${{ runner.os == 'Linux' && '1' || '0' }}")
        feature = self.step("Run the feature script tests")
        self.assertEqual(feature["run"], f'{just} build-plan feature-tests --mode "$MODE"')
        self.assertEqual(feature["env"]["MODE"], "${{ inputs.mode }}")
        self.assertEqual(feature["env"]["COSMYX_REQUIRE_PESTER"], "${{ runner.os == 'Windows' && '1' || '0' }}")
        self.assertEqual(feature["env"]["COSMYX_REQUIRE_GETTEXT"], "${{ runner.os == 'Linux' && '1' || '0' }}")
        self.assertEqual(self.step("Check the decision register")["run"], f"{just} build-plan decisions")
        self.assertEqual(self.step("Install the Linux test tools")["if"], "runner.os == 'Linux'")
        self.assertIn("gettext", self.step("Install the Linux test tools")["run"])
        self.assertEqual(self.step("Install Pester 5")["if"], "runner.os == 'Windows'")

    def test_feature_tests_run_in_the_branding_mode_of_the_build(self) -> None:
        # The same choice as the prepare action (strict in release mode), exported to
        # the later steps before the feature tests run (decision 0256).
        step = self.step("Choose the Cosmyx branding mode")
        self.assertEqual(step["run"], 'just -f scripts/cosmyx/ci/justfile build-plan brand-mode --mode "$MODE"')
        self.assertEqual(step["env"], {"MODE": "${{ inputs.mode }}"})
        names = [entry.get("name") for entry in self.steps]
        self.assertLess(names.index("Choose the Cosmyx branding mode"), names.index("Run the feature script tests"))

    def test_profiles_check_takes_the_run_number_only_when_given(self) -> None:
        step = self.step("Check the Cosmyx profiles")
        self.assertEqual(step["if"], "runner.os == 'Linux'")
        self.assertEqual(step["env"], {"GH_TOKEN": "${{ github.token }}", "RUN_NUMBER": "${{ inputs.run-number }}"})
        self.assertIn('profiles-check --run-number "$RUN_NUMBER"', step["run"])
        self.assertIn("unset GITHUB_RUN_NUMBER", step["run"])

    def test_run_blocks_take_no_expression_and_call_no_script(self) -> None:
        for step in self.steps:
            with self.subTest(step.get("name")):
                self.assertNotIn("${{", step.get("run", ""))
                self.assertNotRegex(step.get("run", ""), r"\bpython3?\s+[\w./-]+\.py\b")


class ChecksWorkflowTest(unittest.TestCase):
    """Cosmyx PR checks (checks.yml, decision 0256)."""

    def setUp(self) -> None:
        self.text = CHECKS.read_text(encoding="utf-8")
        self.wf = load(CHECKS)

    def test_name_and_triggers(self) -> None:
        self.assertEqual(self.wf["name"], "Cosmyx PR checks")
        self.assertEqual(set(self.wf["on"]), {"pull_request", "workflow_dispatch"})
        self.assertEqual(self.wf["on"]["pull_request"], {"branches": ["DEV"]})
        self.assertIsNone(self.wf["on"]["workflow_dispatch"])

    def test_read_only_and_no_secret(self) -> None:
        self.assertEqual(self.wf["permissions"], {"contents": "read"})
        for job in self.wf["jobs"].values():
            self.assertNotIn("permissions", job)
        self.assertNotIn("secrets.", self.text)
        self.assertNotIn("pull_request_target", self.text)

    def test_concurrency_per_pull_request_cancels(self) -> None:
        self.assertEqual(self.wf["concurrency"]["group"],
                         "cosmyx-checks-${{ github.event.pull_request.number || github.ref }}")
        self.assertIs(self.wf["concurrency"]["cancel-in-progress"], True)

    def test_hosted_matrix_of_the_three_os(self) -> None:
        self.assertEqual(set(self.wf["jobs"]), {"checks"})
        job = self.wf["jobs"]["checks"]
        self.assertIs(job["strategy"]["fail-fast"], False)
        self.assertEqual(job["strategy"]["matrix"]["os"], ["ubuntu-latest", "macos-latest", "windows-latest"])
        self.assertEqual(job["runs-on"], "${{ matrix.os }}")

    def test_checkout_then_the_shared_tests_in_dev_mode(self) -> None:
        job_steps = self.wf["jobs"]["checks"]["steps"]
        self.assertEqual([step.get("name", step.get("uses")) for step in job_steps],
                         ["actions/checkout@v7", "Run the Cosmyx tests"])
        # The pull request's merge commit, the default of a pull_request checkout.
        self.assertNotIn("ref", job_steps[0].get("with", {}))
        self.assertEqual(job_steps[1]["uses"], "./.github/actions/tests")
        self.assertEqual(job_steps[1]["with"], {"mode": "dev"})

    def test_same_tests_as_the_build(self) -> None:
        build = find(load(BUILD), "tests", "Run the Cosmyx tests")
        self.assertEqual(build["uses"], self.wf["jobs"]["checks"]["steps"][1]["uses"])

    def test_same_timeout_as_the_build_tests(self) -> None:
        self.assertEqual(self.wf["jobs"]["checks"]["timeout-minutes"], load(BUILD)["jobs"]["tests"]["timeout-minutes"])


class ReleaseWorkflowTest(unittest.TestCase):
    """release.yml: the "Cosmyx release" job (decision 0251)."""

    def setUp(self) -> None:
        self.wf = load(RELEASE)
        self.jobs = self.wf["jobs"]
        self.text = RELEASE.read_text(encoding="utf-8")

    def test_dispatch_only_with_its_inputs(self) -> None:
        self.assertEqual(self.wf["name"], "Cosmyx release")
        self.assertEqual(set(self.wf["on"]), {"workflow_dispatch"})
        inputs = self.wf["on"]["workflow_dispatch"]["inputs"]
        self.assertEqual(set(inputs), {"integration", "version", "dry_run"})
        self.assertEqual((inputs["integration"]["default"], inputs["version"]["default"]), ("", ""))
        self.assertIs(inputs["dry_run"]["default"], False)
        self.assertEqual(self.wf["permissions"], {"contents": "read"})
        self.assertIs(self.wf["concurrency"]["cancel-in-progress"], False)

    def test_the_publisher_gate_comes_first(self) -> None:
        names = step_names(self.wf, "prepare")
        gate = find(self.wf, "prepare", "Restrict to the release publishers")
        self.assertEqual(names.index("Restrict to the release publishers"), 2)  # after checkout and just
        self.assertNotIn("if", gate)
        self.assertEqual(gate["env"], {"ACTOR": "${{ github.triggering_actor }}", "FIRST_ACTOR": "${{ github.actor }}",
                                       "PUBLISHERS": "${{ vars.RELEASE_PUBLISHER }}"})
        self.assertIn('$JUST release-publisher --actor="$ACTOR" --actor="$FIRST_ACTOR"', gate["run"])
        self.assertNotIn("--release-run", gate["run"])
        self.assertLess(names.index("Restrict to the release publishers"), names.index("Cut the release branch"))

    def test_the_cut_pushes_only_outside_dry_run_and_never_forces_or_deletes(self) -> None:
        step = find(self.wf, "prepare", "Cut the release branch")
        self.assertEqual(step["env"]["PUSH"], "${{ !inputs.dry_run && '--push' || '' }}")
        self.assertIn("$JUST release-cut", step["run"])
        self.assertEqual(self.jobs["prepare"]["permissions"], {"contents": "write", "actions": "write"})
        for word in ("--delete", "push -f", "--force ", "git tag -d", "git branch -D", "gh release delete"):
            with self.subTest(word):
                self.assertNotIn(word, self.text)
        # The lease and the refusal live in release.py (tests/test_release.py).
        source = (CI_DIR / "release.py").read_text(encoding="utf-8")
        self.assertIn('f"--force-with-lease=refs/heads/{made.branch}:"', source)
        self.assertNotIn("--delete", source)
        self.assertNotIn('"-d"', source)

    def test_the_build_is_build_yml_dispatched_in_release_mode_on_the_release_branch(self) -> None:
        # Dispatched, not called: build.yml runs on its own ref with its own
        # run number (decision 0250); this run ends once it is started.
        self.assertEqual(set(self.jobs), {"prepare", "notify"})
        for job in self.jobs.values():
            self.assertNotIn("uses", job)
        names = step_names(self.wf, "prepare")
        self.assertEqual(names[-1], "Start the release build")
        step = find(self.wf, "prepare", "Start the release build")
        self.assertEqual(step["id"], "dispatch")
        self.assertEqual(step["env"], {
            "GH_TOKEN": "${{ github.token }}", "BUILD_REF": "${{ steps.cut.outputs.ref }}",
            "VERSION": "${{ steps.cut.outputs.version }}", "DRY_RUN": "${{ inputs.dry_run && '--dry-run' || '' }}"})
        self.assertIn('$JUST release-dispatch --ref "$BUILD_REF" --version "$VERSION" --release-run "$GITHUB_RUN_ID"',
                      step["run"])
        outputs = self.jobs["prepare"]["outputs"]
        self.assertEqual(outputs["build_run_id"], "${{ steps.dispatch.outputs.build_run_id }}")
        self.assertEqual(outputs["build_run_url"], "${{ steps.dispatch.outputs.build_run_url }}")
        # The inputs release.py dispatches are the ones build.yml declares.
        declared = set(load(BUILD)["on"]["workflow_dispatch"]["inputs"])
        self.assertEqual(set(dispatch.build_inputs("2.5.2.8", False, "1")), declared)
        # No build logic is duplicated here.
        for word in ("build-app.yml", "build-deps.yml", "release-plan", "release-publish ", "artifact-checks"):
            self.assertNotIn(word, self.text)

    def test_its_own_notify_reports_only_a_run_that_never_built(self) -> None:
        job = self.jobs["notify"]
        self.assertEqual(job["if"], "always() && needs.prepare.result != 'success'")
        self.assertEqual(needs(job), {"prepare"})
        step = find(self.wf, "notify", "Notify")
        self.assertEqual(step["uses"], "./.github/actions/notify")
        self.assertIn("'release-failed'", step["with"]["problem"])
        self.assertIn("--mode release", find(self.wf, "notify", "Decide what to report")["run"])

    def test_run_blocks_take_no_expression(self) -> None:
        for job_id, job in self.jobs.items():
            for step in job.get("steps", []):
                with self.subTest((job_id, step.get("name"))):
                    self.assertNotIn("${{", step.get("run", ""))
                    self.assertNotRegex(step.get("run", ""), r"\bpython3?\s+[\w./-]+\.py\b")


class DepsTest(unittest.TestCase):
    def test_inputs(self) -> None:
        inputs = load(DEPS)["on"]["workflow_call"]["inputs"]
        self.assertEqual(set(inputs), {"os", "arch", "ref", "force-build"})
        self.assertIs(inputs["ref"]["required"], True)

    def test_cache_key_matches_build_app(self) -> None:
        deps = find(load(DEPS), "check_cache", "set outputs")
        app = find(load(APP), "build_orca", "Name the deps cache")
        for key in ("cache-os", "dep-folder-name", "deps-hash"):
            self.assertEqual(deps["env"][key], app["env"][key], key)
        def first_line(run: str) -> str:
            line = run.split("\n")[0]
            return line[: -len(MARK)].rstrip() if line.endswith(MARK) else line

        self.assertEqual(first_line(deps["run"]), first_line(app["run"]))
        self.assertEqual(deps["shell"], app["shell"])

    def test_build_runs_only_on_miss_or_force(self) -> None:
        job = load(DEPS)["jobs"]["build_deps"]
        self.assertEqual(needs(job), {"check_cache"})
        self.assertIn("inputs.force-build", job["if"])
        self.assertIn("valid-cache != 'true'", job["if"])


class AppTest(unittest.TestCase):
    INPUTS = {"os", "arch", "ref", "mode", "profile-version", "sign-windows", "macos-combine-only", "retention-days"}

    def setUp(self) -> None:
        self.wf = load(APP)
        self.names = step_names(self.wf, "build_orca")

    def before(self, first: str, second: str) -> None:
        self.assertLess(self.names.index(first), self.names.index(second), f"{first} must run before {second}")

    def test_inputs(self) -> None:
        self.assertEqual(set(self.wf["on"]["workflow_call"]["inputs"]), self.INPUTS)

    def test_checkout_uses_the_planned_ref(self) -> None:
        self.assertEqual(find(self.wf, "build_orca", "Checkout")["with"]["ref"], "${{ inputs.ref }}")

    def test_order_of_the_cosmyx_steps(self) -> None:
        stamp = "Stamp the Cosmyx profile version"
        self.before("Checkout", stamp)
        self.before(stamp, "Prepare Cosmyx sources")
        self.before("Install the Cosmyx Windows signing script", "Prepare Cosmyx sources")
        for build in ("Build slicer mac", "Build slicer Win", "Build slicer and tests"):
            self.before("Prepare Cosmyx sources", build)
        # Catch2 right after the compile, before the preset cache and packaging.
        self.before("Build slicer mac", "Run unit tests mac")
        self.before("Run unit tests mac", "Build system preset cache (macOS)")
        self.before("Build slicer Win", "Run unit tests Win")
        self.before("Run unit tests Win", "Build system preset cache (Windows)")
        self.before("Build slicer and tests", "Run unit tests Linux")
        self.before("Run unit tests Linux", "Upload artifacts Ubuntu")
        # Windows signing: setup before the build, sign after it, verify after the installer.
        self.before("Install the Cosmyx Windows signing script", "Cosmyx code signing setup")
        self.before("Cosmyx code signing setup", "Build slicer Win")
        self.before("Build slicer Win", "Cosmyx sign Windows binaries")
        self.before("Cosmyx sign Windows binaries", "Create installer Win")
        self.before("Create installer Win", "Cosmyx verify Windows signatures")
        # macOS: package names, sign, then upload.
        self.before("Create DMG without notary", "Cosmyx package names mac-app")
        self.before("Cosmyx package names mac-app", "Cosmyx sign and notarize macOS")
        self.before("Cosmyx sign and notarize macOS", "Upload artifacts mac")

    def test_every_leg_downloads_the_translations_before_prepare(self) -> None:
        # Decision 0258: the plan job's cosmyx-trad, copied in by prepare.
        download = find(self.wf, "build_orca", "Download the Cosmyx translations")
        self.assertEqual(download["uses"], "actions/download-artifact@v8")
        self.assertEqual(download["with"], {"name": "cosmyx-trad", "path": "${{ runner.temp }}/cosmyx-trad"})
        prepare = find(self.wf, "build_orca", "Prepare Cosmyx sources")
        self.assertEqual(download["if"], prepare["if"])
        self.assertEqual(prepare["with"], {"mode": "${{ inputs.mode }}", "trad-dir": "${{ runner.temp }}/cosmyx-trad"})
        self.before("Checkout", "Download the Cosmyx translations")
        self.before("Download the Cosmyx translations", "Prepare Cosmyx sources")

    def test_mac_unit_tests_keep_display_tests_off_a_headless_mac(self) -> None:
        # The ignore list is written into the folder ctest runs, before it runs,
        # and the bundle uploaded before the tests can fail the job.
        prepare = find(self.wf, "build_orca", "Keep display tests off a Mac without a screen")
        self.assertEqual(prepare["id"], "display_tests")
        self.assertIn("inputs.arch == 'arm64'", prepare["if"])
        self.assertEqual(prepare["run"].split(" # Cosmyx")[0].strip(),
                         "just -f scripts/cosmyx/ci/justfile unit-tests-prepare --test-dir build/arm64/tests "
                         '--sources tests --bundle "$RUNNER_TEMP/cosmyx-display-tests.tar"')
        upload = find(self.wf, "build_orca", "Upload display tests mac")
        self.assertEqual(upload["with"]["path"], "${{ runner.temp }}/cosmyx-display-tests.tar")
        self.assertEqual(upload["with"]["retention-days"], 1)
        self.assertIs(upload["with"]["overwrite"], True)
        self.assertEqual(upload["with"]["if-no-files-found"], "error")
        self.before("Build slicer mac", "Keep display tests off a Mac without a screen")
        self.before("Keep display tests off a Mac without a screen", "Upload display tests mac")
        self.before("Upload display tests mac", "Run unit tests mac")
        run = find(self.wf, "build_orca", "Run unit tests mac")["run"]
        self.assertEqual(run.split(" # Cosmyx")[0].strip(), "scripts/run_unit_tests.sh build/arm64/tests Release")

    def test_twin_order_matches_the_v2_5_3_build(self) -> None:
        # Twin CI branch on v2.5.3: the preset caches go into the AppImage after it is packed (no -P),
        # and the installer is built in the foreground before the portable zip.
        self.before("Run unit tests Linux", "Package Linux AppImage")
        self.before("Package Linux AppImage", "Build system preset cache (Linux)")
        self.before("Build system preset cache (Linux)", "Run external slicer regression tests")
        self.before("Build system preset cache (Linux)", "Upload artifacts Ubuntu")
        self.before("Cosmyx verify Windows signatures", "Pack app")
        self.before("Pack app", "Cosmyx package names windows")
        for gone in ("Start installer Win", "Finish installer Win", "Restore signed NSIS plugins",
                     "Save signed NSIS plugins"):
            with self.subTest(gone):
                self.assertNotIn(gone, self.names)

    def test_installer_hook_reuses_the_cosmyx_signatures(self) -> None:
        env = find(self.wf, "build_orca", "Create installer Win")["env"]
        self.assertEqual(env["ORCA_SIGN_REUSE"], "${{ runner.temp }}/signed-files.json")

    def test_build_linux_flags_exist_in_this_tree(self) -> None:
        # Every flag our workflows and actions pass to build_linux.sh must be one the upstream script
        # of this tree accepts (v2.5.3 has no -P, for example).
        script = ROOT / "build_linux.sh"
        if not script.is_file():
            self.skipTest("no build_linux.sh in this tree")
        match = re.search(r'getopts\s+"([^"]+)"', script.read_text(encoding="utf-8"))
        self.assertIsNotNone(match, "getopts not found in build_linux.sh")
        accepted = set(match.group(1).replace(":", ""))
        sources = [*WORKFLOWS.glob("*.yml"), *(ROOT / ".github" / "actions").glob("*/action.yml")]
        calls = 0
        for path in sources:
            for flags in re.findall(r"\./build_linux\.sh\s+-([A-Za-z0-9]+)", path.read_text(encoding="utf-8")):
                calls += 1
                with self.subTest((path.name, flags)):
                    self.assertLessEqual(set(flags), accepted)
        self.assertGreater(calls, 0)

    def test_build_doc_names_the_linux_flags_the_workflow_runs(self) -> None:
        # wiki/cosmyx-ci/build.md quotes the build_linux.sh calls; a flag change updates both.
        doc = (ROOT / "wiki" / "cosmyx-ci" / "build.md").read_text(encoding="utf-8")
        documented = re.findall(r"`build_linux\.sh\s+(-[A-Za-z0-9]+)`", doc)
        run = re.findall(r"\./build_linux\.sh\s+(-[A-Za-z0-9]+)", APP.read_text(encoding="utf-8"))
        self.assertTrue(documented)
        self.assertEqual(documented, run)

    def test_stamp_uses_the_recipe_and_the_input(self) -> None:
        step = find(self.wf, "build_orca", "Stamp the Cosmyx profile version")
        self.assertIn("profiles-stamp --version", step["run"])
        self.assertEqual(step["env"]["PROFILE_VERSION"], "${{ inputs.profile-version }}")

    def test_signing_matrix(self) -> None:
        # Windows: only when sign-windows (release); macOS: every mode.
        for name in ("Install the Cosmyx Windows signing script", "Cosmyx code signing setup",
                     "Require Windows signing in a release"):
            with self.subTest(name):
                self.assertIn("inputs.sign-windows", find(self.wf, "build_orca", name)["if"])
        for name in ("Cosmyx sign Windows binaries", "Cosmyx verify Windows signatures"):
            with self.subTest(name):
                self.assertEqual(find(self.wf, "build_orca", name)["if"], "steps.cosmyx_sign.outputs.enabled == 'true'")
        mac = find(self.wf, "build_orca", "Cosmyx sign and notarize macOS")
        self.assertEqual(mac["uses"], "./.github/actions/sign-macos")
        self.assertNotIn("mode", mac["if"])
        self.assertIn("macos-combine-only", mac["if"])
        copy = find(self.wf, "build_orca", "Install the Cosmyx Windows signing script")["run"]
        self.assertIn(".github/actions/sign-windows/sign_windows.ps1", copy)
        self.assertIn("scripts/sign_windows.ps1", copy)
        # Plan side: dev leaves Windows unsigned, release signs it.
        self.assertEqual(build_plan.build_plan("all", "dev")["sign_windows"], "false")
        self.assertEqual(build_plan.build_plan("all", "release")["sign_windows"], "true")

    def uploads(self) -> list[dict]:
        return [s for s in steps(self.wf, "build_orca") if str(s.get("uses", "")).startswith("actions/upload-artifact")]

    def test_uploads_are_the_seven_packages_and_one_intermediate(self) -> None:
        packages = {}
        intermediate = []
        for step in self.uploads():
            if step["with"].get("retention-days") == 1:
                intermediate.append(step["name"])
                continue
            packages[step["name"]] = step
            with self.subTest(step["name"]):
                self.assertEqual(step["with"]["retention-days"], "${{ inputs.retention-days }}")
                self.assertEqual(step["with"]["if-no-files-found"], "error")
        self.assertEqual(intermediate, ["Upload display tests mac", "Upload macOS app bundle ${{ inputs.arch }}"])
        self.assertEqual(
            set(packages),
            {"Upload artifacts mac", "Upload artifacts Win zip", "Upload artifacts Win installer", "Upload artifacts Ubuntu"},
        )
        # Per leg of the full matrix: mac universal 1, Windows 2 x 2 arches, Linux 1 x 2 arches.
        legs = json.loads(build_plan.build_plan("all", "dev")["matrix"])["include"]
        per_family = {"macos": 0, "windows": 2, "linux": 1}
        total = sum(per_family[leg["family"]] for leg in legs) + 1  # + the universal DMG
        self.assertEqual(total, 7)

    def test_no_forbidden_upload(self) -> None:
        for step in self.uploads():
            text = f"{step['name']} {step['with'].get('name', '')} {step['with'].get('path', '')}"
            if "app bundle" in step["name"] or step["name"] == "Upload display tests mac":
                continue  # intermediates, deleted by the job that consumes them
            with self.subTest(step["name"]):
                self.assertIsNone(FORBIDDEN_UPLOAD.search(text), text)

    def test_artifact_names_differ_across_arches(self) -> None:
        win = find(self.wf, "build_orca", "Upload artifacts Win installer")["with"]["name"]
        linux = find(self.wf, "build_orca", "Upload artifacts Ubuntu")["with"]["name"]
        self.assertIn("env.ARCH_SUFFIX", win)
        self.assertIn("env.arch_suffix", linux)

    def test_dropped_upstream_steps(self) -> None:
        for gone in ("Pack PDB", "Upload artifacts Win PDB", "Build MSIX Store package Win", "Upload artifacts Win MSIX",
                     "Upload OrcaSlicer_profile_validator Win", "Upload generate_system_cache Ubuntu",
                     "Upload Test Artifact", "Upload Test Artifact Win", "Upload Test Artifact mac",
                     "Deploy Mac release", "Deploy Ubuntu release"):
            with self.subTest(gone):
                self.assertNotIn(gone, self.names)

    def test_feature_actions_get_the_mode(self) -> None:
        # prepare and package-names skip absent feature scripts in dev, fail in release.
        for name in ("Prepare Cosmyx sources", "Cosmyx package names mac-app",
                     "Cosmyx package names windows", "Cosmyx package names linux"):
            with self.subTest(name):
                self.assertEqual(find(self.wf, "build_orca", name)["with"]["mode"], "${{ inputs.mode }}")

    def test_windows_signing_keeps_the_jsign_pins(self) -> None:
        env = self.wf["jobs"]["build_orca"]["env"]
        self.assertIn("JSIGN_VERSION", env)
        self.assertIn("JSIGN_SHA256", env)

    def test_free_disk_space_never_runs_on_a_self_hosted_mac(self) -> None:
        self.assertIn("runner.environment != 'self-hosted'", find(self.wf, "build_orca", "Free disk space")["if"])


if __name__ == "__main__":
    unittest.main()
