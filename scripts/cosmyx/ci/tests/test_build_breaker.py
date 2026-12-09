"""Breaker tests for the Cosmyx build workflows and build_plan.py (task T3).

Each test pins one hole found in the build of decision 0248: it fails until
the hole is fixed, and its comment cites the behaviour the contract
(.github/workflows/build*.yml, contract 1.3, 1.4 and 1.10) or the upstream
original expects. PyYAML is needed for the workflow tests; they skip without
it unless COSMYX_REQUIRE_YAML=1, like test_build_workflows.py.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
ROOT = CI_DIR.parents[2]
sys.path.insert(0, str(CI_DIR))

import build_plan  # noqa: E402

try:
    import yaml
except ImportError:  # pragma: no cover - depends on the interpreter
    yaml = None

WORKFLOWS = ROOT / ".github" / "workflows"
BUILD = WORKFLOWS / "build.yml"
DEPS = WORKFLOWS / "build-deps.yml"
APP = WORKFLOWS / "build-app.yml"

# Steps gated on the upstream repository never run on the fork.
UPSTREAM_ONLY = "github.repository == 'OrcaSlicer/OrcaSlicer'"


def load(path: Path) -> dict:
    if yaml is None:
        if os.environ.get("COSMYX_REQUIRE_YAML", "").strip() == "1":
            raise AssertionError("PyYAML is required (COSMYX_REQUIRE_YAML=1) but is not installed")
        raise unittest.SkipTest("PyYAML is not installed; the Linux tests job runs these with it")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if True in data:
        data["on"] = data.pop(True)
    return data


def all_steps(workflow: dict):
    for job_id, job in workflow["jobs"].items():
        for index, step in enumerate(job.get("steps", [])):
            yield job_id, index, step


def step_index(workflow: dict, job: str, name: str) -> int:
    for index, step in enumerate(workflow["jobs"][job]["steps"]):
        if step.get("name") == name:
            return index
    raise AssertionError(f"step {name!r} not in job {job}")


class InjectionTest(unittest.TestCase):
    def test_no_branch_name_is_pasted_into_a_script(self) -> None:
        # T3 breaker angle "workflow expression injection through branch names
        # (github.ref_name only via env)" and contract 1.13. A branch name may
        # hold `$(...)` and `"` (git check-ref-format allows both): pasted into
        # a pwsh double-quoted string, as "Get the version and date on Windows"
        # does with `$ref = "${{ github.ref }}"`, it runs on every Windows leg.
        # Only steps that can run on the fork count.
        pattern = re.compile(r"\$\{\{[^}]*\bgithub\.(ref|ref_name|head_ref|base_ref)\b")
        for path in (BUILD, DEPS, APP):
            for job_id, _, step in all_steps(load(path)):
                if UPSTREAM_ONLY in str(step.get("if", "")):
                    continue
                with self.subTest(file=path.name, job=job_id, step=step.get("name")):
                    self.assertIsNone(pattern.search(str(step.get("run", ""))))


class GraphTest(unittest.TestCase):
    def setUp(self) -> None:
        self.jobs = load(BUILD)["jobs"]

    def test_notify_also_fires_when_a_job_is_cancelled(self) -> None:
        # T3 breaker brief: "notify on any failure incl. cancelled". A job that
        # passes its timeout-minutes (checks: 90, the Catch2 steps: 20 each)
        # ends `cancelled`, not `failure`, and failure() is then false: the run
        # stops without the n8n notification. build_plan.failed_items already
        # reports `cancelled` jobs; the job's condition never lets it run.
        condition = str(self.jobs["notify"].get("if", ""))
        self.assertRegex(condition, r"(?<!!)cancelled\(\)|always\(\)")

    def test_universal_job_runs_on_the_planned_macos_runner(self) -> None:
        # Contract 1.10 / 1.12: every macOS job runs on COSMYX_MACOS_RUNNER or
        # macos-15. The plan job computes that once (outputs.macos_runner,
        # whitespace stripped) for the arch legs and the checks, but
        # app-macos-universal re-reads the raw variable: a value with a stray
        # space puts the arch legs on "macos-15"/"label" and the universal job
        # on a runner label nothing serves. One source for the runner.
        self.assertEqual(
            build_plan.build_plan("macos", "dev", "  ")["macos_runner"], "macos-15"
        )
        runner = self.jobs["app-macos-universal"]["with"]["os"]
        self.assertEqual(runner, "${{ needs.plan.outputs.macos_runner }}")

    def test_workflow_calls_the_build_plan_recipe(self) -> None:
        # Contract 1.4: "Workflows and composite actions call the recipes",
        # and accepted T3 deviation (2) adds `build-plan *args` for exactly
        # this. build.yml still runs `python3 scripts/cosmyx/ci/build_plan.py`
        # in the tests, plan and notify jobs.
        direct = re.compile(r"\bpython3?\s+scripts/cosmyx/ci/")
        for job_id, _, step in all_steps(load(BUILD)):
            with self.subTest(job=job_id, step=step.get("name")):
                self.assertIsNone(direct.search(str(step.get("run", ""))))


class AppTest(unittest.TestCase):
    def setUp(self) -> None:
        self.wf = load(APP)

    def test_feature_actions_receive_the_build_mode(self) -> None:
        # Contract 1.3: a feature-owned script absent from the branch is a
        # notice in dev and a failure in release. The prepare and
        # package-names actions take that from their `mode` input (default
        # dev); build-app.yml never passes it, so a release built from a
        # branch without the branding engine or package_names.py ships
        # OrcaSlicer-named, unbranded packages instead of failing.
        callers = [
            (job_id, step)
            for job_id, _, step in all_steps(self.wf)
            if step.get("uses") in ("./.github/actions/prepare", "./.github/actions/package-names")
        ]
        self.assertTrue(callers)
        for job_id, step in callers:
            with self.subTest(job=job_id, step=step.get("name")):
                mode = str((step.get("with") or {}).get("mode", ""))
                self.assertIn("inputs.mode", mode)

    def test_linux_catch2_runs_before_the_preset_cache_and_packaging(self) -> None:
        # Contract 1.10 order inside `app`: build -> Catch2 -> build_preset_cache
        # -> packaging. On Linux "Build slicer and tests" runs build_linux.sh
        # with -P (caches generated into the checkout's resources/profiles and
        # the AppImage packed) before "Run unit tests Linux", so Catch2 reads a
        # profiles folder full of .opc caches; upstream unit_tests.yml ran the
        # tests on a clean checkout. The build step must not generate the cache.
        build = self.wf["jobs"]["build_orca"]["steps"][step_index(self.wf, "build_orca", "Build slicer and tests")]
        tests_at = step_index(self.wf, "build_orca", "Run unit tests Linux")
        build_at = step_index(self.wf, "build_orca", "Build slicer and tests")
        self.assertLess(build_at, tests_at)
        flags = re.search(r"\./build_linux\.sh\s+-(\w+)", build["run"])
        self.assertIsNotNone(flags)
        self.assertNotIn("P", flags.group(1), "preset caches generated before Catch2 ran")


class BuildPlanExitCodeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="cosmyx-build-breaker-"))
        self.addCleanup(shutil.rmtree, self.root, True)

    def run_cli(self, argv: list[str]) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        environ = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
        code = None
        with mock.patch.dict(os.environ, environ, clear=True), redirect_stdout(out), redirect_stderr(err):
            try:
                code = build_plan.main(argv)
            except Exception as error:  # an escaped exception is a traceback in CI
                return -1, f"{type(error).__name__}: {error}"
        return code, out.getvalue() + err.getvalue()

    def test_missing_version_inc_is_a_clean_failure(self) -> None:
        # Contract 1.3: exit 1 with a message saying what to do, "no traceback
        # for expected failures". display-version reads version.inc when
        # cosmyx_version.py is absent; a version.inc without the version line
        # already exits 1 cleanly, but a missing version.inc escapes as a
        # FileNotFoundError traceback.
        code, text = self.run_cli(["--root", str(self.root), "display-version", "--mode", "dev"])
        self.assertEqual(code, 1, text)
        self.assertIn("version.inc", text)


if __name__ == "__main__":
    unittest.main()
