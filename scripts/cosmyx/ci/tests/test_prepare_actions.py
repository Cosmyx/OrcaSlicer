"""Tests of the build-time actions that call feature-owned scripts (decision
0252, contract: run as programs, never imported; absent means skipped in dev
and refused in release): .github/actions/prepare (prepare.py) and
.github/actions/package-names (its bash step, run here with fake scripts)."""

from __future__ import annotations

import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = CI_DIR.parents[2]
PREPARE_DIR = REPO_ROOT / ".github" / "actions" / "prepare"
NAMES_ACTION = REPO_ROOT / ".github" / "actions" / "package-names" / "action.yml"


def load_prepare():
    spec = importlib.util.spec_from_file_location("cosmyx_prepare_action", PREPARE_DIR / "prepare.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prepare = load_prepare()

# A feature script stand-in: appends its name and arguments to LOG, and the
# COSMYX_BRAND_MODE it sees to SEEN (when set); `mode` prints FAKE_BRAND_MODE.
# Exits with FAKE_EXIT_<STEM>_<FIRST ARGUMENT>, else FAKE_EXIT_<STEM>, else 0.
FAKE = textwrap.dedent("""\
    import os, sys
    from pathlib import Path
    name = Path(sys.argv[0]).name
    with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
        log.write(name + " " + " ".join(sys.argv[1:]) + "\\n")
    if os.environ.get("FAKE_SEEN"):
        with open(os.environ["FAKE_SEEN"], "a", encoding="utf-8") as seen:
            seen.write(name + " " + os.environ.get("COSMYX_BRAND_MODE", "-") + "\\n")
    if sys.argv[1:] == ["mode"]:
        print(os.environ.get("FAKE_BRAND_MODE", "tolerant"))
    key = "FAKE_EXIT_" + Path(sys.argv[0]).stem.upper()
    first = key + "_" + sys.argv[1].upper() if sys.argv[1:] else key
    sys.exit(int(os.environ.get(first, os.environ.get(key, "0"))))
""")

EVERY_EDIT = ["cli.py mode", "languages.py install", "i18n_graft.py ", "cli.py apply --ci", "languages.py drop",
              "worktree_clean.py hide"]


class PrepareTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "work tree Δ"
        self.root.mkdir()
        self.log = Path(tmp.name) / "log.txt"
        self.seen = Path(tmp.name) / "seen.txt"
        self.summary = Path(tmp.name) / "summary.md"
        self.github_env = Path(tmp.name) / "github_env.txt"
        env = {k: v for k, v in os.environ.items() if not k.startswith("FAKE_") and k != "COSMYX_BRAND_MODE"}
        env.update(FAKE_LOG=str(self.log), FAKE_SEEN=str(self.seen), GITHUB_STEP_SUMMARY=str(self.summary),
                   GITHUB_ENV=str(self.github_env))
        env.pop("GITHUB_ACTIONS", None)
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def script(self, relative: str) -> None:
        path = self.root / Path(*relative.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(FAKE, encoding="utf-8")

    def all_scripts(self) -> None:
        for _title, relative, _args in prepare.EDITS:
            self.script(relative)

    def run_prepare(self, mode: str = "dev") -> tuple[int, str]:
        def quiet(args, **kwargs):
            # The inner test runs print their own report: kept out of this suite's output.
            kwargs.setdefault("stdout", subprocess.PIPE)
            kwargs.setdefault("stderr", subprocess.PIPE)
            return subprocess.run(args, **kwargs)

        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = prepare.main(["--mode", mode, "--root", str(self.root)], run=quiet)
        return code, stdout.getvalue()

    def logged(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def seen_modes(self) -> list[str]:
        return self.seen.read_text(encoding="utf-8").splitlines() if self.seen.exists() else []

    def exported(self) -> list[str]:
        return self.github_env.read_text(encoding="utf-8").splitlines() if self.github_env.exists() else []

    def test_runs_every_edit_in_order_hide_last(self) -> None:
        self.all_scripts()
        code, _ = self.run_prepare()
        self.assertEqual(code, 0)
        self.assertEqual(self.logged(), EVERY_EDIT)
        self.assertEqual([title for title, _script, _args in prepare.EDITS][-1],
                         "Hide the build-time edits from git diff")
        self.assertIn("### Prepare: Cosmyx build-time edits", self.summary.read_text(encoding="utf-8"))

    def test_languages_install_before_the_graft_and_drop_after_the_branding(self) -> None:
        order = [(relative, args) for _title, relative, args in prepare.EDITS]
        self.assertEqual(order, [
            ("scripts/cosmyx/languages.py", ("install",)),
            ("scripts/cosmyx/i18n_graft.py", ()),
            ("scripts/cosmyx/branding/cli.py", ("apply", "--ci")),
            ("scripts/cosmyx/languages.py", ("drop",)),
            ("scripts/cosmyx/worktree_clean.py", ("hide",)),
        ])
        self.assertIn("test_languages.py", prepare.TEST_PATTERNS)

    def test_dev_without_languages_skips_both_steps_with_one_notice(self) -> None:
        self.all_scripts()
        (self.root / "scripts" / "cosmyx" / "languages.py").unlink()
        code, out = self.run_prepare("dev")
        self.assertEqual(code, 0)
        self.assertEqual(self.logged(), ["cli.py mode", "i18n_graft.py ", "cli.py apply --ci", "worktree_clean.py hide"])
        self.assertEqual(out.count("::notice::Skipped: scripts/cosmyx/languages.py is not on this branch"), 1)

    def test_release_without_languages_fails_before_any_edit(self) -> None:
        # The same rule as a release without the branding engine: the first missing
        # script, in the order of the edits, stops the build and is named.
        self.all_scripts()
        (self.root / "scripts" / "cosmyx" / "languages.py").unlink()
        code, out = self.run_prepare("release")
        self.assertEqual(code, 1)
        self.assertIn("::error::scripts/cosmyx/languages.py is not on this branch", out)
        self.assertEqual(self.logged(), [])

    def test_a_failing_language_step_fails(self) -> None:
        self.all_scripts()
        os.environ["FAKE_EXIT_LANGUAGES_INSTALL"] = "4"
        code, out = self.run_prepare()
        self.assertEqual(code, 1)
        self.assertIn("Install the Cosmyx languages failed", out)
        self.assertNotIn("i18n_graft.py ", self.logged())

    def test_dev_brand_mode_comes_from_the_engine_and_reaches_every_step(self) -> None:
        self.all_scripts()
        os.environ["FAKE_BRAND_MODE"] = "tolerant"
        code, out = self.run_prepare("dev")
        self.assertEqual(code, 0)
        self.assertIn("Cosmyx branding mode: tolerant", out)
        self.assertEqual(self.exported(), ["COSMYX_BRAND_MODE=tolerant"])
        # `mode` itself runs before the export; every edit after it sees the mode.
        self.assertEqual(self.seen_modes()[0], "cli.py -")
        self.assertTrue(all(line.endswith(" tolerant") for line in self.seen_modes()[1:]), self.seen_modes())
        self.assertIn("Branding mode: tolerant", self.summary.read_text(encoding="utf-8"))

    def test_brand_mode_is_set_before_the_tests(self) -> None:
        self.all_scripts()
        tests = self.root / "scripts" / "cosmyx" / "tests"
        tests.mkdir(parents=True)
        (tests / "test_branding_mode.py").write_text(textwrap.dedent("""\
            import os, unittest
            class T(unittest.TestCase):
                def test_mode(self):
                    self.assertEqual(os.environ.get("COSMYX_BRAND_MODE"), "strict")
        """), encoding="utf-8")
        os.environ["FAKE_BRAND_MODE"] = "strict"
        self.assertEqual(self.run_prepare("dev")[0], 0)
        os.environ.pop("COSMYX_BRAND_MODE")
        os.environ["FAKE_BRAND_MODE"] = "tolerant"
        code, out = self.run_prepare("dev")
        self.assertEqual(code, 1)
        self.assertIn("test_branding_*.py failed", out)

    def test_release_brand_mode_is_always_strict(self) -> None:
        self.all_scripts()
        os.environ["FAKE_BRAND_MODE"] = "tolerant"
        os.environ["COSMYX_BRAND_MODE"] = "tolerant"
        code, _ = self.run_prepare("release")
        self.assertEqual(code, 0)
        self.assertNotIn("cli.py mode", self.logged())
        self.assertEqual(self.exported(), ["COSMYX_BRAND_MODE=strict"])
        self.assertTrue(all(line.endswith(" strict") for line in self.seen_modes()), self.seen_modes())

    def test_dev_without_branding_leaves_the_mode_unset(self) -> None:
        self.script("scripts/cosmyx/worktree_clean.py")
        code, _ = self.run_prepare("dev")
        self.assertEqual(code, 0)
        self.assertEqual(self.exported(), [])
        self.assertNotIn("COSMYX_BRAND_MODE", os.environ)
        self.assertEqual(self.seen_modes(), ["worktree_clean.py -"])

    def test_a_bad_brand_mode_fails_before_anything(self) -> None:
        self.all_scripts()
        for value, code_env in (("lenient", None), ("strict", "5")):
            with self.subTest(value=value, exit=code_env):
                self.log.unlink(missing_ok=True)
                os.environ["FAKE_BRAND_MODE"] = value
                if code_env:
                    os.environ["FAKE_EXIT_CLI_MODE"] = code_env
                code, out = self.run_prepare("dev")
                self.assertEqual(code, 1)
                self.assertIn("the branding mode cannot be chosen", out)
                self.assertEqual(self.logged(), ["cli.py mode"])
                self.assertEqual(self.exported(), [])

    def test_a_hung_brand_mode_times_out_with_an_error(self) -> None:
        self.all_scripts()
        (self.root / "scripts" / "cosmyx" / "branding" / "cli.py").write_text(
            "import time\ntime.sleep(60)\n", encoding="utf-8")
        with mock.patch.object(prepare, "MODE_TIMEOUT_SECONDS", 1):
            code, out = self.run_prepare("dev")
        self.assertEqual(code, 1)
        self.assertIn("::error::scripts/cosmyx/branding/cli.py mode did not finish within 1 seconds", out)
        self.assertEqual(self.exported(), [])
        self.assertEqual(self.logged(), [])

    def test_dev_skips_an_absent_script(self) -> None:
        self.script("scripts/cosmyx/worktree_clean.py")
        code, out = self.run_prepare("dev")
        self.assertEqual(code, 0)
        self.assertEqual(self.logged(), ["worktree_clean.py hide"])
        self.assertIn("::notice::Skipped: scripts/cosmyx/branding/cli.py is not on this branch", out)
        self.assertIn("::notice::Skipped: scripts/cosmyx/languages.py is not on this branch", out)
        self.assertIn("Skipped: scripts/cosmyx/i18n_graft.py is not on this branch",
                      self.summary.read_text(encoding="utf-8"))

    def test_dev_with_nothing_at_all_passes(self) -> None:
        code, _ = self.run_prepare("dev")
        self.assertEqual(code, 0)
        self.assertEqual(self.logged(), [])

    def test_release_refuses_an_absent_script(self) -> None:
        self.script("scripts/cosmyx/languages.py")
        self.script("scripts/cosmyx/i18n_graft.py")
        self.script("scripts/cosmyx/worktree_clean.py")
        code, out = self.run_prepare("release")
        self.assertEqual(code, 1)
        self.assertIn("::error::scripts/cosmyx/branding/cli.py is not on this branch", out)
        self.assertNotIn("worktree_clean.py hide", self.logged())

    def test_a_failing_edit_fails(self) -> None:
        self.all_scripts()
        os.environ["FAKE_EXIT_CLI_APPLY"] = "3"
        code, out = self.run_prepare()
        self.assertEqual(code, 1)
        self.assertIn("Apply the Cosmyx branding failed", out)
        self.assertNotIn("worktree_clean.py hide", self.logged())

    def test_tests_run_first_and_stop_the_edits(self) -> None:
        self.all_scripts()
        tests = self.root / "scripts" / "cosmyx" / "tests"
        tests.mkdir(parents=True)
        (tests / "test_branding_fake.py").write_text(textwrap.dedent("""\
            import os, unittest
            class T(unittest.TestCase):
                def test_profile(self):
                    self.assertEqual(os.environ.get("COSMYX_TEST_PROFILE"), "prepare")
                    self.assertEqual(os.environ.get("FAKE_TEST_OK"), "1")
        """), encoding="utf-8")
        os.environ["FAKE_TEST_OK"] = "1"
        self.assertEqual(self.run_prepare()[0], 0)
        self.assertEqual(self.logged(), EVERY_EDIT)
        self.log.unlink()
        os.environ["FAKE_TEST_OK"] = "0"
        code, out = self.run_prepare()
        self.assertEqual(code, 1)
        self.assertIn("test_branding_*.py failed", out)
        # Only the mode was read: no edit ran.
        self.assertEqual(self.logged(), ["cli.py mode"])

    def test_scripts_are_run_never_imported(self) -> None:
        self.all_scripts()
        self.run_prepare()
        self.assertFalse([name for name in sys.modules if name in ("i18n_graft", "worktree_clean", "cli", "languages")
                          and str(self.root) in str(getattr(sys.modules[name], "__file__", ""))])

    def test_unknown_mode_is_a_usage_error(self) -> None:
        with self.assertRaises(SystemExit) as raised, mock.patch("sys.stderr", io.StringIO()):
            prepare.main(["--mode", "nightly", "--root", str(self.root)])
        self.assertEqual(raised.exception.code, 2)


class PrepareActionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = (PREPARE_DIR / "action.yml").read_text(encoding="utf-8")

    def test_mode_input_and_the_script(self) -> None:
        self.assertRegex(self.text, r"\n  mode:\n(?:    .+\n)*?    default: dev\n")
        self.assertIn("MODE: ${{ inputs.mode }}", self.text)
        self.assertIn('"$COSMYX_PYTHON" .github/actions/prepare/prepare.py --mode "$MODE"', self.text)

    def test_exports_the_interpreter(self) -> None:
        self.assertIn('echo "COSMYX_PYTHON=$PYTHON_PATH" >> "$GITHUB_ENV"', self.text)

    def test_no_feature_script_is_called_directly(self) -> None:
        for script in ("languages.py", "i18n_graft.py", "branding/cli.py", "worktree_clean.py"):
            self.assertNotIn(script, self.text)


def bash() -> str | None:
    return shutil.which("bash")


def names_step() -> str:
    """The run script of the "Rename the packages" step, dedented."""
    text = NAMES_ACTION.read_text(encoding="utf-8")
    block = text.split("      id: names\n", 1)[1].split("      run: |\n", 1)[1]
    lines = []
    for line in block.splitlines():
        if line.strip() and not line.startswith("        "):
            break
        lines.append(line[8:])
    return "\n".join(lines) + "\n"


@unittest.skipUnless(bash(), "bash is needed to run the action's step")
class PackageNamesStepTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.log = self.root / "log.txt"
        self.summary = self.root / "summary.md"
        (self.root / "step.sh").write_bytes(names_step().encode("utf-8"))

    def run_step(self, stage: str, mode: str = "dev") -> subprocess.CompletedProcess:
        env = {**os.environ, "STAGE": stage, "MODE": mode, "FAKE_LOG": str(self.log),
               "GITHUB_STEP_SUMMARY": str(self.summary), "COSMYX_PYTHON": sys.executable}
        return subprocess.run([bash(), "step.sh"], cwd=self.root, env=env, capture_output=True, text=True, encoding="utf-8",
                              check=False)

    def with_script(self) -> None:
        script = self.root / "scripts" / "cosmyx" / "package_names.py"
        script.parent.mkdir(parents=True)
        script.write_text(FAKE, encoding="utf-8")

    def test_absent_script_is_skipped_in_dev(self) -> None:
        done = self.run_step("linux")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("::notice::Skipped: scripts/cosmyx/package_names.py is not on this branch", done.stdout)
        self.assertIn("Skipped:", self.summary.read_text(encoding="utf-8"))

    def test_absent_script_fails_in_release(self) -> None:
        done = self.run_step("windows", "release")
        self.assertEqual(done.returncode, 1)
        self.assertIn("::error::scripts/cosmyx/package_names.py is not on this branch", done.stdout)

    def test_mac_app_names_the_dmg_too(self) -> None:
        self.with_script()
        done = self.run_step("mac-app")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.log.read_text(encoding="utf-8").splitlines(),
                         ["package_names.py mac-app", "package_names.py mac-upload"])

    def test_other_stages_run_once(self) -> None:
        self.with_script()
        for stage in ("windows", "linux"):
            self.log.unlink(missing_ok=True)
            done = self.run_step(stage)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertEqual(self.log.read_text(encoding="utf-8").splitlines(), [f"package_names.py {stage}"])

    def test_a_failing_script_fails(self) -> None:
        self.with_script()
        env_exit = {"FAKE_EXIT_PACKAGE_NAMES": "1"}
        with mock.patch.dict(os.environ, env_exit):
            done = self.run_step("linux")
        self.assertNotEqual(done.returncode, 0)

    def test_dropped_stages_are_refused(self) -> None:
        self.with_script()
        for stage in ("mac-upload", "flatpak", "msix", "linux; rm -rf ."):
            with self.subTest(stage=stage):
                done = self.run_step(stage)
                self.assertEqual(done.returncode, 2)
                self.assertFalse(self.log.exists())


class PackageNamesActionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = NAMES_ACTION.read_text(encoding="utf-8")

    def test_outputs(self) -> None:
        for package in ("dmg", "portable", "installer", "appimage"):
            for field in ("name", "path"):
                with self.subTest(output=f"{package}_{field}"):
                    self.assertIn(f"  {package}_{field}:\n", self.text)
                    self.assertIn(f"value: ${{{{ steps.names.outputs.{package}_{field} }}}}", self.text)

    def test_never_uploads_nor_deletes(self) -> None:
        self.assertNotIn("upload-artifact", self.text)
        self.assertNotIn("delete-artifact", self.text)
        self.assertNotIn("msix", self.text.lower())
        self.assertNotIn("flatpak", self.text.lower())

    def test_inputs_reach_the_shell_through_env_only(self) -> None:
        uses = [line.strip() for line in self.text.splitlines() if "${{ inputs." in line]
        self.assertEqual(uses, ["COSMYX_PKG_ARCH: ${{ inputs.stage == 'windows' && env.ARCH_SUFFIX || env.arch_suffix }}",
                                "STAGE: ${{ inputs.stage }}", "MODE: ${{ inputs.mode }}"])


if __name__ == "__main__":
    unittest.main()
