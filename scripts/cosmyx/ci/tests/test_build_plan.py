"""Tests for scripts/cosmyx/ci/build_plan.py (decision 0248)."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import build_plan  # noqa: E402
from common import CosmyxCIError  # noqa: E402


def run_cli(argv: list[str], env: dict[str, str] | None = None) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    environ = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
    environ.update(env or {})
    with mock.patch.dict(os.environ, environ, clear=True), redirect_stdout(out), redirect_stderr(err):
        code = build_plan.main(argv)
    return code, out.getvalue(), err.getvalue()


def outputs(text: str) -> dict[str, str]:
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


class TreeCase(unittest.TestCase):
    """A scratch repository root with only the files a test puts there."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="cosmyx-build-plan-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "version.inc").write_text('set(SoftFever_VERSION "2.5.2")\n', encoding="utf-8")

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        return path


class PlanTest(unittest.TestCase):
    def legs(self, os_input: str, mode: str = "dev", runner: str = "") -> list[dict[str, str]]:
        return json.loads(build_plan.build_plan(os_input, mode, runner)["matrix"])["include"]

    def test_all_builds_six_legs_on_three_os(self) -> None:
        legs = self.legs("all")
        self.assertEqual([leg["family"] for leg in legs], ["linux"] * 2 + ["windows"] * 2 + ["macos"] * 2)
        self.assertEqual(
            [(leg["os"], leg["arch"]) for leg in legs],
            [
                ("ubuntu-24.04", ""),
                ("ubuntu-24.04-arm", "aarch64"),
                ("windows-latest", "x64"),
                ("windows-11-vs2026-arm", "arm64"),
                ("macos-15", "arm64"),
                ("macos-15", "x86_64"),
            ],
        )

    def test_single_os_dev(self) -> None:
        for os_input in ("linux", "windows", "macos"):
            with self.subTest(os_input):
                plan = build_plan.build_plan(os_input, "dev")
                legs = json.loads(plan["matrix"])["include"]
                self.assertEqual({leg["family"] for leg in legs}, {os_input})
                self.assertEqual(json.loads(plan["oses"]), [os_input])
                self.assertEqual(plan["has_macos"], "true" if os_input == "macos" else "false")

    def test_leg_names_are_unique(self) -> None:
        names = [leg["name"] for leg in self.legs("all")]
        self.assertEqual(len(names), len(set(names)))

    def test_artifact_count_is_seven_for_all(self) -> None:
        self.assertEqual(build_plan.build_plan("all", "dev")["artifact_count"], "7")
        self.assertEqual(build_plan.build_plan("all", "release")["artifact_count"], "7")
        self.assertEqual(build_plan.build_plan("macos", "dev")["artifact_count"], "1")
        self.assertEqual(build_plan.build_plan("windows", "dev")["artifact_count"], "4")
        self.assertEqual(build_plan.build_plan("linux", "dev")["artifact_count"], "2")

    def test_release_refuses_a_single_os(self) -> None:
        for os_input in ("linux", "windows", "macos"):
            with self.subTest(os_input), self.assertRaises(CosmyxCIError) as caught:
                build_plan.build_plan(os_input, "release")
            self.assertEqual(caught.exception.exit_code, 1)
            self.assertIn("os=all", str(caught.exception))

    def test_signing_and_retention_by_mode(self) -> None:
        dev = build_plan.build_plan("all", "dev")
        release = build_plan.build_plan("all", "release")
        self.assertEqual((dev["sign_windows"], dev["retention_days"]), ("false", "7"))
        self.assertEqual((release["sign_windows"], release["retention_days"]), ("true", "0"))

    def test_macos_runner_variable(self) -> None:
        self.assertEqual(build_plan.build_plan("macos", "dev", "")["macos_runner"], "macos-15")
        self.assertEqual(build_plan.build_plan("macos", "dev", "   ")["macos_runner"], "macos-15")
        plan = build_plan.build_plan("macos", "dev", "cosmyx-mac")
        self.assertEqual(plan["macos_runner"], "cosmyx-mac")
        self.assertEqual({leg["os"] for leg in json.loads(plan["matrix"])["include"]}, {"cosmyx-mac"})
        self.assertEqual(
            json.loads(plan["checks_runners"]),
            {"linux": "ubuntu-24.04", "windows": "windows-latest", "macos": "cosmyx-mac"},
        )
        self.assertEqual({leg["os"] for leg in json.loads(plan["macos_matrix"])["include"]}, {"cosmyx-mac"})

    def test_per_os_outputs(self) -> None:
        # One job chain per OS: has_<os> selects it, <os>_matrix is never empty.
        for os_input in ("all", "linux", "windows", "macos"):
            plan = build_plan.build_plan(os_input, "dev")
            for family in ("linux", "windows", "macos"):
                with self.subTest((os_input, family)):
                    selected = os_input in ("all", family)
                    self.assertEqual(plan[f"has_{family}"], "true" if selected else "false")
                    legs = json.loads(plan[f"{family}_matrix"])["include"]
                    self.assertEqual(len(legs), 2)
                    self.assertEqual({leg["family"] for leg in legs}, {family})
        everything = build_plan.build_plan("all", "dev")
        joined = [leg for family in ("linux", "windows", "macos")
                  for leg in json.loads(everything[f"{family}_matrix"])["include"]]
        self.assertEqual(joined, json.loads(everything["matrix"])["include"])

    def test_bad_inputs_are_usage_errors(self) -> None:
        for os_input, mode in (("solaris", "dev"), ("all", "nightly"), ("ALL", "dev"), ("", "dev")):
            with self.subTest((os_input, mode)), self.assertRaises(CosmyxCIError) as caught:
                build_plan.build_plan(os_input, mode)
            self.assertEqual(caught.exception.exit_code, 2)

    def test_cli_writes_github_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "out"
            code, _, _ = run_cli(["plan", "--os", "all", "--mode", "dev", "--github-output", str(target)])
            self.assertEqual(code, 0)
            values = outputs(target.read_text(encoding="utf-8"))
        self.assertEqual(values["has_macos"], "true")
        self.assertEqual(len(json.loads(values["matrix"])["include"]), 6)

    def test_cli_release_single_os_exits_one(self) -> None:
        code, out, _ = run_cli(["plan", "--os", "linux", "--mode", "release"])
        self.assertEqual(code, 1)
        self.assertIn("::error::", out)

    def test_cli_unknown_argument_exits_two(self) -> None:
        code, _, _ = run_cli(["plan", "--os", "all", "--mode", "dev", "--bogus"])
        self.assertEqual(code, 2)


class ProfileVersionTest(TreeCase):
    def run_pv(self, mode: str, fake: str | None = None, number: str = "12") -> tuple[int, str]:
        argv = ["--root", str(self.root), "profile-version", "--mode", mode, "--run-number", number]
        if fake is None:
            code, out, _ = run_cli(argv)
            return code, out
        script = self.write("fake_profiles.py", fake)
        with mock.patch.object(build_plan, "PROFILES_SCRIPT", script):
            code, out, _ = run_cli(argv)
        return code, out

    def test_absent_index_skips_in_dev(self) -> None:
        code, out = self.run_pv("dev")
        self.assertEqual(code, 0)
        self.assertIn("Skipped: resources/profiles/Cosmyx.json is not on this branch", out)
        self.assertEqual(outputs(out)["profile_version"], "")

    def test_absent_index_fails_in_release(self) -> None:
        code, out = self.run_pv("release")
        self.assertEqual(code, 1)
        self.assertIn("resources/profiles/Cosmyx.json", out)

    def test_present_index_uses_compute(self) -> None:
        self.write("resources/profiles/Cosmyx.json", '{"version": "02.01.00.01"}\n')
        fake = "import sys\nassert sys.argv[1:3] == ['compute', '--run-number']\nprint('02.01.00.' + sys.argv[3].zfill(2))\n"
        code, out = self.run_pv("dev", fake, "12")
        self.assertEqual(code, 0)
        self.assertEqual(outputs(out)["profile_version"], "02.01.00.12")

    def test_compute_refusal_fails(self) -> None:
        self.write("resources/profiles/Cosmyx.json", "{}\n")
        code, out = self.run_pv("dev", "import sys\nsys.exit(1)\n")
        self.assertEqual(code, 1)
        self.assertIn("refused", out)

    def test_compute_garbage_fails(self) -> None:
        self.write("resources/profiles/Cosmyx.json", "{}\n")
        for printed in ("2.1.0.1", "02.01.00.123", "+2.01.00.01", "\u0660\u0662.01.00.01", ""):
            with self.subTest(printed):
                code, _ = self.run_pv("dev", f"print({printed!r})\n")
                self.assertEqual(code, 1)


class DisplayVersionTest(TreeCase):
    def test_absent_script_reads_version_inc_in_dev(self) -> None:
        code, out, _ = run_cli(["--root", str(self.root), "display-version", "--mode", "dev"])
        self.assertEqual(code, 0)
        self.assertEqual(outputs(out)["version"], "2.5.2")
        self.assertIn("Skipped: scripts/cosmyx/cosmyx_version.py", out)

    def test_absent_script_fails_in_release(self) -> None:
        code, _, _ = run_cli(["--root", str(self.root), "display-version", "--mode", "release"])
        self.assertEqual(code, 1)

    def test_present_script_is_called(self) -> None:
        self.write("scripts/cosmyx/cosmyx_version.py", "import sys\nassert sys.argv[1] == 'version'\nprint('2.5.2-8')\n")
        code, out, _ = run_cli(["--root", str(self.root), "display-version", "--mode", "release"])
        self.assertEqual(code, 0)
        self.assertEqual(outputs(out)["version"], "2.5.2-8")


class FeatureTestsTest(TreeCase):
    def test_absent_runner_skips_in_dev_and_fails_in_release(self) -> None:
        code, out, _ = run_cli(["--root", str(self.root), "feature-tests", "--mode", "dev"])
        self.assertEqual(code, 0)
        self.assertIn("Skipped: scripts/cosmyx/run_script_tests.py is not on this branch", out)
        code, _, _ = run_cli(["--root", str(self.root), "feature-tests", "--mode", "release"])
        self.assertEqual(code, 1)

    def test_present_runner_result_is_followed(self) -> None:
        self.write("scripts/cosmyx/run_script_tests.py", "import sys\nsys.exit(0)\n")
        self.assertEqual(run_cli(["--root", str(self.root), "feature-tests", "--mode", "dev"])[0], 0)
        self.write("scripts/cosmyx/run_script_tests.py", "import sys\nsys.exit(3)\n")
        code, out, _ = run_cli(["--root", str(self.root), "feature-tests", "--mode", "dev"])
        self.assertEqual(code, 1)
        self.assertIn("exit 3", out)


class BrandModeTest(TreeCase):
    """`brand-mode`: the tests job exports the mode prepare would (decision 0256)."""

    ENGINE = "scripts/cosmyx/branding/cli.py"

    def brand_mode(self, mode: str) -> tuple[int, str, list[str]]:
        github_env = self.root / "github_env.txt"
        env = {key: value for key, value in os.environ.items() if key != "COSMYX_BRAND_MODE"}
        with mock.patch.dict(os.environ, env, clear=True):
            code, out, _ = run_cli(["--root", str(self.root), "brand-mode", "--mode", mode],
                                   {"GITHUB_ENV": str(github_env)})
        exported = github_env.read_text(encoding="utf-8").splitlines() if github_env.exists() else []
        return code, out, exported

    def test_release_is_always_strict(self) -> None:
        self.write(self.ENGINE, "print('tolerant')\n")
        self.assertEqual(self.brand_mode("release")[::2], (0, ["COSMYX_BRAND_MODE=strict"]))
        # Without the engine too: the mode comes from the build mode alone.
        (self.root / self.ENGINE).unlink()
        (self.root / "github_env.txt").unlink()
        self.assertEqual(self.brand_mode("release")[::2], (0, ["COSMYX_BRAND_MODE=strict"]))

    def test_dev_takes_the_engine_choice(self) -> None:
        self.write(self.ENGINE, "import sys\nassert sys.argv[1:] == ['mode']\nprint('tolerant')\n")
        self.assertEqual(self.brand_mode("dev")[::2], (0, ["COSMYX_BRAND_MODE=tolerant"]))

    def test_dev_without_engine_exports_nothing(self) -> None:
        self.assertEqual(self.brand_mode("dev")[::2], (0, []))

    def test_a_bad_engine_answer_fails(self) -> None:
        self.write(self.ENGINE, "print('lenient')\n")
        code, out, exported = self.brand_mode("dev")
        self.assertEqual(code, 1)
        self.assertIn("The branding mode cannot be chosen", out)
        self.assertEqual(exported, [])

    def test_unknown_mode_is_refused(self) -> None:
        self.assertEqual(self.brand_mode("nightly")[0], 2)


class TradTest(TreeCase):
    """`trad`: the plan job builds the translations once for every leg (decision 0258)."""

    SCRIPT = "scripts/cosmyx/trad.py"

    def trad(self, mode: str) -> tuple[int, Path]:
        out = self.root / "out dir"
        # A child process: prepare.py's own output stays out of this suite's.
        env = {key: value for key, value in os.environ.items() if not key.startswith("GITHUB_")}
        code = subprocess.run([sys.executable, str(build_plan.__file__), "--root", str(self.root), "trad",
                               "--mode", mode, "--out", str(out)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=env, check=False).returncode
        return code, out

    def test_runs_check_then_build_into_the_folder(self) -> None:
        # A stand-in of trad.py (contract 2.2): logs its arguments, writes the index on build.
        self.write(self.SCRIPT, "import json, sys\nfrom pathlib import Path\n"
                                "a = sys.argv[1:]\n"
                                "with open(Path(a[a.index('--root') + 1]) / 'calls.txt', 'a') as f:\n"
                                "    f.write(a[0] + '\\n')\n"
                                "if a[0] == 'build':\n"
                                "    out = Path(a[a.index('--out') + 1]); out.mkdir(parents=True)\n"
                                "    (out / 'trad.json').write_text(json.dumps({'languages': []}))\n")
        code, out = self.trad("release")
        self.assertEqual(code, 0)
        self.assertEqual((self.root / "calls.txt").read_text(encoding="utf-8").split(), ["check", "build"])
        self.assertEqual(json.loads((out / "trad.json").read_text(encoding="utf-8")), {"languages": []})

    def test_absent_script_is_an_empty_build_in_dev_and_a_failure_in_release(self) -> None:
        code, out = self.trad("dev")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads((out / "trad.json").read_text(encoding="utf-8")), {"languages": []})
        (out / "trad.json").unlink()
        self.assertEqual(self.trad("release")[0], 1)

    def test_unknown_mode_is_refused(self) -> None:
        self.assertEqual(self.trad("nightly")[0], 2)


class DecisionsTest(TreeCase):
    def test_absent_register_check_is_skipped_in_every_mode(self) -> None:
        code, out, _ = run_cli(["--root", str(self.root), "decisions"])
        self.assertEqual(code, 0)
        self.assertIn("::notice::Skipped: scripts/cosmyx/decisions.py is not on this branch", out)

    def test_present_register_check_result_is_followed(self) -> None:
        self.write("scripts/cosmyx/decisions.py", "import sys\nsys.exit(0)\n")
        self.assertEqual(run_cli(["--root", str(self.root), "decisions"])[0], 0)
        self.write("scripts/cosmyx/decisions.py", "import sys\nsys.exit(2)\n")
        code, out, _ = run_cli(["--root", str(self.root), "decisions"])
        self.assertEqual(code, 1)
        self.assertIn("decisions.py failed (exit 2)", out)


class FailedJobsTest(unittest.TestCase):
    NEEDS = {
        "tests": {"result": "success", "outputs": {}},
        "app": {"result": "failure", "outputs": {}},
        "checks": {"result": "skipped", "outputs": {}},
        "publish": {"result": "cancelled", "outputs": {}},
    }

    def test_items_list_failed_and_cancelled_jobs(self) -> None:
        items = build_plan.failed_items(self.NEEDS, "https://example.invalid/run/1")
        self.assertEqual([item["id"] for item in items], ["app: failure", "publish: cancelled"])
        self.assertTrue(all(item["kind"] == "job" for item in items))

    def test_problem_by_mode(self) -> None:
        for mode, problem in (("dev", "build-failed"), ("release", "release-failed")):
            with self.subTest(mode):
                code, out, _ = run_cli(["outcome", "--mode", mode, "--needs-json", json.dumps(self.NEEDS)])
                self.assertEqual(code, 0)
                values = outputs(out)
                self.assertEqual(values["problem"], problem)
                self.assertEqual(len(json.loads(values["items"])), 2)
                self.assertIn("app", values["summary"])

    def test_needs_from_environment_and_bad_json(self) -> None:
        code, out, _ = run_cli(["outcome", "--mode", "dev"], {"NEEDS_JSON": json.dumps(self.NEEDS)})
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(outputs(out)["items"])), 2)
        self.assertEqual(run_cli(["outcome", "--mode", "dev", "--needs-json", "{"])[0], 2)
        self.assertEqual(run_cli(["outcome", "--mode", "dev", "--needs-json", "[]"])[0], 2)

    def test_branch_names_never_reach_outputs_unescaped(self) -> None:
        needs = {"a\nb=c": {"result": "failure"}}
        code, out, _ = run_cli(["outcome", "--mode", "dev", "--needs-json", json.dumps(needs)])
        self.assertEqual(code, 0)
        self.assertEqual(len(out.strip().splitlines()), 6)

    def test_failure_outcome_and_cancelled_only(self) -> None:
        values = outputs(run_cli(["outcome", "--mode", "dev", "--needs-json", json.dumps(self.NEEDS)])[1])
        self.assertEqual(values["outcome"], "failure")
        cancelled = {"tests": {"result": "success"}, "publish": {"result": "cancelled"}}
        values = outputs(run_cli(["outcome", "--mode", "dev", "--needs-json", json.dumps(cancelled)])[1])
        self.assertEqual((values["problem"], values["outcome"]), ("build-failed", "cancelled"))

    def test_success_is_build_done_or_release_done_with_context(self) -> None:
        needs = {"tests": {"result": "success", "outputs": {}},
                 "plan": {"result": "success", "outputs": {"version": "2.5.2-9", "profile_version": "26.12.41.00"}},
                 "checks-linux": {"result": "skipped", "outputs": {}}}
        for mode, problem in (("dev", "build-done"), ("release", "release-done")):
            with self.subTest(mode):
                code, out, _ = run_cli(["outcome", "--mode", mode, "--os", "linux", "--dry-run", "false",
                                        "--needs-json", json.dumps(needs)])
                self.assertEqual(code, 0)
                values = outputs(out)
                self.assertEqual((values["problem"], values["outcome"]), (problem, "success"))
                self.assertEqual(json.loads(values["items"]), [])
                self.assertEqual(json.loads(values["context"]), {
                    "mode": mode, "os": "linux", "dry_run": False, "version": "2.5.2-9",
                    "profile_version": "26.12.41.00"})
                self.assertIn("2.5.2-9", values["summary"])
                self.assertEqual(values["release"], "")

    def test_unknown_inputs_are_null(self) -> None:
        values = outputs(run_cli(["outcome", "--mode", "dev", "--needs-json", "{}"])[1])
        self.assertEqual(json.loads(values["context"]), {
            "mode": "dev", "os": None, "dry_run": None, "version": None, "profile_version": None})
        self.assertIn("version unknown", values["summary"])

    def test_release_links_come_from_the_publish_job(self) -> None:
        assets = [{"name": "CosmoSlice_Mac_universal_V2.5.2-9.dmg", "url": "https://github.com/r/d/a.dmg"}]
        needs = {"publish": {"result": "success", "outputs": {
            "release_url": "https://github.com/Cosmyx/OrcaSlicer/releases/tag/untagged-1",
            "release_assets": json.dumps(assets)}}}
        values = outputs(run_cli(["outcome", "--mode", "release", "--needs-json", json.dumps(needs)])[1])
        self.assertEqual(json.loads(values["release"]), {
            "url": "https://github.com/Cosmyx/OrcaSlicer/releases/tag/untagged-1", "assets": assets})
        values = outputs(run_cli(["outcome", "--mode", "dev", "--needs-json", json.dumps(needs)])[1])
        self.assertEqual(values["release"], "")
        broken = {"publish": {"result": "success", "outputs": {"release_url": "u", "release_assets": "{"}}}
        values = outputs(run_cli(["outcome", "--mode", "release", "--needs-json", json.dumps(broken)])[1])
        self.assertEqual(json.loads(values["release"]), {"url": "u", "assets": []})

    def test_the_release_notes_of_the_plan_reach_the_notification(self) -> None:
        notes_text = "# CosmoSlice 2.5.2-9\n\n## Changelog\n\n- A change.\n"
        plan = {"result": "success", "outputs": {"version": "2.5.2-9", "changelog": json.dumps(notes_text)}}
        publish = {"result": "success", "outputs": {"release_url": "u", "release_assets": "[]"}}
        values = outputs(run_cli(["outcome", "--mode", "release", "--needs-json",
                                  json.dumps({"plan": plan, "publish": publish})])[1])
        self.assertEqual(values["problem"], "release-done")
        self.assertEqual(json.loads(values["release"]), {"url": "u", "assets": [], "changelog": notes_text})
        # A failed run without a draft still carries the notes.
        failed = {"plan": plan, "publish": {"result": "failure", "outputs": {}}}
        values = outputs(run_cli(["outcome", "--mode", "release", "--needs-json", json.dumps(failed)])[1])
        self.assertEqual(values["problem"], "release-failed")
        self.assertEqual(json.loads(values["release"]), {"url": None, "assets": [], "changelog": notes_text})
        # Unreadable notes are left out, never a crash.
        plan["outputs"]["changelog"] = "{"
        values = outputs(run_cli(["outcome", "--mode", "release", "--needs-json", json.dumps(failed)])[1])
        self.assertEqual(values["release"], "")


if __name__ == "__main__":
    unittest.main()
