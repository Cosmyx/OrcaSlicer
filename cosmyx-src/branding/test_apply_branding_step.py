"""Tests of the branding build step (cosmyx-src/branding/apply_branding.py):
its line in cosmyx_steps.py, the engine arguments it
chooses, and a run through ci.py on a scratch copy of the files the
committed tables read, as the build runs it on a fresh checkout."""

from __future__ import annotations

import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from branding_fixture import REPO_ROOT, apply_module, branding, copy_real_tree, manifest, snapshot, without_brand_env, write

sys.path.insert(0, str(REPO_ROOT))
import ci  # noqa: E402

STEP = "cosmyx-src/branding/apply_branding.py"


def load_step():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import apply_branding

    return apply_branding


def branding_only_step_list(text: str) -> str:
    """The branding lines of a step list, without the other features' steps.

    cosmyx_steps.py is merged by union, so on an integration branch it also
    lists the steps of other features, whose scripts and inputs the scratch
    tree below does not hold: running them there fails before the branding
    step is reached. The line is taken from the real list, so the tests keep
    running the line the build runs. Copying the whole list again would only
    work on a branch where branding is the sole step."""
    lines = [line for line in text.splitlines() if ci.parse_steps(line) == [STEP]]
    if not lines:
        raise AssertionError(f"no branding step ({STEP}) in cosmyx_steps.py")
    return "\n".join(lines) + "\n"


class StepLineTest(unittest.TestCase):
    def test_the_step_list_runs_the_branding_once(self) -> None:
        steps = ci.parse_steps((REPO_ROOT / "cosmyx_steps.py").read_text(encoding="utf-8"))
        self.assertEqual(steps.count(STEP), 1)


class BrandingOnlyStepListTest(unittest.TestCase):
    def test_other_features_steps_are_left_out(self) -> None:
        text = (
            "# header\n"
            'run("cosmyx-src/languages/apply_languages.py")\n'
            f'run("{STEP}")\n'
            'run("cosmyx-src/rename/rename_to_cosmoslice.py")\n'
        )
        self.assertEqual(ci.parse_steps(branding_only_step_list(text)), [STEP])

    def test_a_missing_branding_line_fails_clearly(self) -> None:
        with self.assertRaisesRegex(AssertionError, "no branding step"):
            branding_only_step_list('run("cosmyx-src/languages/apply_languages.py")\n')


class ArgumentsTest(unittest.TestCase):
    def test_ci_output_only_in_github_actions(self) -> None:
        step = load_step()
        self.assertEqual(step.arguments({"GITHUB_ACTIONS": "true"}), ["apply", "--ci"])
        for env in ({}, {"GITHUB_ACTIONS": "false"}, {"GITHUB_ACTIONS": ""}):
            with self.subTest(env=env):
                self.assertEqual(step.arguments(env), ["apply"])


class StepRunTest(unittest.TestCase):
    """The step on a scratch copy: the committed tables and their images,
    the files they replace, ci.py, a step list holding only the branding
    line, and the step itself (the engine lives in cosmyx-src/branding/,
    which copy_real_tree copies)."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        copy_real_tree(self.root)
        shutil.copyfile(REPO_ROOT / "ci.py", self.root / "ci.py")
        steps = (REPO_ROOT / "cosmyx_steps.py").read_text(encoding="utf-8")
        (self.root / "cosmyx_steps.py").write_text(branding_only_step_list(steps), encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_ci(self) -> subprocess.CompletedProcess:
        # A fresh process, as the build runs it, without the build-kind variables.
        with without_brand_env():
            return subprocess.run(
                [sys.executable, "ci.py"], cwd=self.root, capture_output=True, text=True, check=False
            )

    def test_every_image_row_is_applied(self) -> None:
        result = self.run_ci()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Branding applied (development build)", result.stdout)
        rows = [row for _, row in manifest.load(self.root).rows() if "src" in row]
        self.assertTrue(rows)
        for row in rows:
            with self.subTest(dest=row["dest"]):
                self.assertEqual(
                    (self.root / row["dest"]).read_bytes(), manifest.src_path(self.root, row["src"]).read_bytes()
                )

    def test_two_fresh_runs_give_the_same_tree(self) -> None:
        self.assertEqual(self.run_ci().returncode, 0)
        first = snapshot(self.root)
        apply_module.revert(self.root)
        self.assertEqual(self.run_ci().returncode, 0)
        self.assertEqual(snapshot(self.root), first)

    def test_a_table_error_fails_the_build_and_is_printed(self) -> None:
        write(self.root, f"{branding.MANIFEST_DIR}/logos.json", "{ not json")
        result = self.run_ci()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("logos.json", result.stdout)
        self.assertIn(f"ci.py: {STEP} failed", result.stderr)

    def test_main_prints_the_findings(self) -> None:
        lines = []
        with without_brand_env(), redirect_stdout(io.StringIO()):
            code = load_step().main(self.root, env={}, out=lines.append)
        self.assertEqual(code, 0, lines)
        self.assertTrue(lines[-1].startswith("Branding applied"), lines)


if __name__ == "__main__":
    unittest.main()
