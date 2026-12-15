"""Tests of the branding build step (scripts/cosmyx/apply_branding.py,
decision 0268): its line in cosmyx_steps.py, the engine arguments it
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

from branding_fixture import COSMYX_DIR, REPO_ROOT, apply_module, branding, copy_real_tree, manifest, snapshot, without_brand_env, write

sys.path.insert(0, str(REPO_ROOT))
import ci  # noqa: E402

STEP = "scripts/cosmyx/apply_branding.py"


def load_step():
    sys.path.insert(0, str(COSMYX_DIR))
    import apply_branding

    return apply_branding


class StepLineTest(unittest.TestCase):
    def test_the_step_list_runs_the_branding_once(self) -> None:
        steps = ci.parse_steps((REPO_ROOT / "cosmyx_steps.py").read_text(encoding="utf-8"))
        self.assertEqual(steps.count(STEP), 1)


class ArgumentsTest(unittest.TestCase):
    def test_ci_output_only_in_github_actions(self) -> None:
        step = load_step()
        self.assertEqual(step.arguments({"GITHUB_ACTIONS": "true"}), ["apply", "--ci"])
        for env in ({}, {"GITHUB_ACTIONS": "false"}, {"GITHUB_ACTIONS": ""}):
            with self.subTest(env=env):
                self.assertEqual(step.arguments(env), ["apply"])


class StepRunTest(unittest.TestCase):
    """The step on a scratch copy: the committed tables and their images,
    the files they replace, ci.py, the step list and the step itself."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        copy_real_tree(self.root)
        for name in ("ci.py", "cosmyx_steps.py"):
            shutil.copyfile(REPO_ROOT / name, self.root / name)
        shutil.copytree(
            COSMYX_DIR,
            self.root / "scripts" / "cosmyx",
            ignore=shutil.ignore_patterns("tests", "__pycache__", "*.smbdelete*"),
            dirs_exist_ok=True,
        )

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
