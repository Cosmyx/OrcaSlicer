"""Static tests of the Cosmyx build workflows (contract 1.10, decision 0248).

They read .github/workflows/{build,build-deps,build-app}.yml and the
apt-install-deps action as YAML. PyYAML is not in the standard library: when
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

try:
    import yaml
except ImportError:  # pragma: no cover - depends on the interpreter
    yaml = None

WORKFLOWS = ROOT / ".github" / "workflows"
UPSTREAM = ROOT / ".github_from_upstream"
BUILD = WORKFLOWS / "build.yml"
DEPS = WORKFLOWS / "build-deps.yml"
APP = WORKFLOWS / "build-app.yml"
APT = ROOT / ".github" / "actions" / "apt-install-deps" / "action.yml"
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
        for path in (BUILD, DEPS, APP, APT):
            with self.subTest(path.name):
                raw = path.read_bytes()
                self.assertNotIn(b"\r", raw)
                self.assertTrue(raw.endswith(b"\n"))
                self.assertIsInstance(load(path), dict)

    def test_apt_action_is_the_upstream_copy(self) -> None:
        upstream = UPSTREAM / "actions" / "apt-install-deps" / "action.yml"
        if not upstream.is_file():
            self.skipTest("no .github_from_upstream in this tree")
        self.assertEqual(APT.read_bytes(), upstream.read_bytes())

    def test_no_event_trigger_but_dispatch_and_call(self) -> None:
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
        self.check(BUILD, ["build_all.yml", "build_check_cache.yml", "publish_release.yml"])

    def test_no_marker_breaks_a_shell_line_continuation(self) -> None:
        for path in (BUILD, DEPS, APP):
            self.assertNotIn("\\ " + MARK, path.read_text(encoding="utf-8"), path.name)


class BuildTest(unittest.TestCase):
    JOBS = {"tests", "plan", "deps", "app", "app-macos-universal", "checks", "publish", "notify"}

    def setUp(self) -> None:
        self.wf = load(BUILD)
        self.jobs = self.wf["jobs"]

    def test_name_and_inputs(self) -> None:
        self.assertEqual(self.wf["name"], "Cosmyx build")
        inputs = self.wf["on"]["workflow_dispatch"]["inputs"]
        self.assertEqual(set(inputs), {"os", "mode", "dry_run"})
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
        self.assertIn("plan", needs(self.jobs["deps"]))
        self.assertIn("deps", needs(self.jobs["app"]))
        self.assertIn("app", needs(self.jobs["app-macos-universal"]))
        self.assertTrue({"app", "app-macos-universal"} <= needs(self.jobs["checks"]))
        self.assertIn("checks", needs(self.jobs["publish"]))
        self.assertEqual(needs(self.jobs["notify"]), self.JOBS - {"notify"})
        self.assertEqual(self.jobs["notify"]["if"], "failure()")

    def test_tests_job(self) -> None:
        job = self.jobs["tests"]
        self.assertEqual(job["strategy"]["matrix"]["os"], ["ubuntu-latest", "windows-latest"])
        runs = " ".join(step.get("run", "") for step in job["steps"])
        self.assertIn("$JUST test", runs)
        self.assertIn("build_plan.py feature-tests", runs)
        self.assertIn("$JUST profiles-check", runs)
        pester = find(self.wf, "tests", "Run the Cosmyx CI script tests")["env"]["COSMYX_REQUIRE_PESTER"]
        self.assertIn("Windows", pester)

    def test_plan_outputs(self) -> None:
        outputs = set(self.jobs["plan"]["outputs"])
        for name in ("matrix", "ref", "version", "profile_version", "sign_windows", "retention_days", "tag"):
            self.assertIn(name, outputs)
        self.assertEqual(self.jobs["plan"]["runs-on"], "ubuntu-latest")

    def test_release_plan_pushes_only_outside_dry_run(self) -> None:
        step = find(self.wf, "plan", "Plan the release")
        self.assertEqual(step["if"], "inputs.mode == 'release'")
        self.assertEqual(step["env"]["PUSH"], "${{ !inputs.dry_run && '--push' || '' }}")
        self.assertIn("release-plan", step["run"])

    def test_publish_is_release_only_and_dry_run_creates_no_draft(self) -> None:
        self.assertEqual(self.jobs["publish"]["if"], "inputs.mode == 'release'")
        step = find(self.wf, "publish", "Create the draft release")
        self.assertIn("release-publish", step["run"])
        self.assertEqual(step["env"]["DRY_RUN"], "${{ inputs.dry_run && '--dry-run' || '' }}")

    def test_app_jobs_call_build_app_with_the_contract_inputs(self) -> None:
        for job_id, combine in (("app", False), ("app-macos-universal", True)):
            job = self.jobs[job_id]
            with self.subTest(job_id):
                self.assertEqual(job["uses"], "./.github/workflows/build-app.yml")
                self.assertEqual(job["secrets"], "inherit")
                self.assertEqual(set(job["with"]), set(load(APP)["on"]["workflow_call"]["inputs"]))
                self.assertIs(job["with"]["macos-combine-only"], combine)
                self.assertEqual(job["with"]["ref"], "${{ needs.plan.outputs.ref }}")
                self.assertEqual(job["permissions"].get("id-token"), "write")
        self.assertEqual(self.jobs["app"]["with"]["sign-windows"], "${{ needs.plan.outputs.sign_windows == 'true' }}")
        self.assertIs(self.jobs["app-macos-universal"]["with"]["sign-windows"], False)
        self.assertEqual(self.jobs["app-macos-universal"]["with"]["os"], "${{ vars.COSMYX_MACOS_RUNNER || 'macos-15' }}")

    def test_deps_job(self) -> None:
        job = self.jobs["deps"]
        self.assertEqual(job["uses"], "./.github/workflows/build-deps.yml")
        self.assertEqual(set(job["with"]), {"os", "arch", "force-build"})

    def test_run_blocks_take_no_expression(self) -> None:
        # Values reach the shell through env, never pasted into the script.
        for job_id, job in self.jobs.items():
            for step in job.get("steps", []):
                with self.subTest((job_id, step.get("name"))):
                    self.assertNotIn("${{", step.get("run", ""))

    def test_only_intermediate_uploads(self) -> None:
        for job_id, job in self.jobs.items():
            for step in job.get("steps", []):
                if str(step.get("uses", "")).startswith("actions/upload-artifact"):
                    with self.subTest(job_id):
                        self.assertEqual(step["with"]["name"], "cosmyx-release-notes")
                        self.assertEqual(step["with"]["retention-days"], 1)
        deleted = find(self.wf, "publish", "Delete the intermediate artifacts")["with"]["name"]
        self.assertEqual(deleted, "cosmyx-release-notes")

    def test_notify(self) -> None:
        step = find(self.wf, "notify", "Notify")
        self.assertEqual(step["uses"], "./.github/actions/notify")
        self.assertEqual(set(step["env"]), {"COSMYX_WEBHOOK_URL", "COSMYX_WEB_CREDENTIALS"})
        self.assertEqual(set(step["with"]), {"problem", "items", "summary"})

    def test_checks_call_the_recipes(self) -> None:
        runs = " ".join(step.get("run", "") for step in steps(self.wf, "checks"))
        self.assertIn("$JUST artifact-checks --os", runs)
        self.assertIn("$JUST smoke --os", runs)


class DepsTest(unittest.TestCase):
    def test_inputs(self) -> None:
        inputs = load(DEPS)["on"]["workflow_call"]["inputs"]
        self.assertEqual(set(inputs), {"os", "arch", "force-build"})

    def test_cache_key_matches_build_app(self) -> None:
        deps = find(load(DEPS), "check_cache", "set outputs")
        app = find(load(APP), "build_orca", "Name the deps cache")
        for key in ("cache-os", "dep-folder-name", "output-cmd"):
            self.assertEqual(deps["env"][key], app["env"][key], key)
        def first_line(run: str) -> str:
            line = run.split("\n")[0]
            return line[: -len(MARK)].rstrip() if line.endswith(MARK) else line

        self.assertEqual(first_line(deps["run"]), first_line(app["run"]))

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
        self.before("Cosmyx sign Windows binaries", "Start installer Win")
        self.before("Finish installer Win", "Cosmyx verify Windows signatures")
        # macOS: package names, sign, then upload.
        self.before("Create DMG without notary", "Cosmyx package names mac-app")
        self.before("Cosmyx package names mac-app", "Cosmyx sign and notarize macOS")
        self.before("Cosmyx sign and notarize macOS", "Upload artifacts mac")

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
        self.assertEqual(intermediate, ["Upload macOS app bundle ${{ inputs.arch }}"])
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
            if "app bundle" in step["name"]:
                continue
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
