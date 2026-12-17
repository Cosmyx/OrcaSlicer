"""Tests of the update check step (cosmyx-src/update-check/point_update_check.py).

A run on a copy of the real AppConfig.cpp (the one line changed, idempotence,
line endings kept), the refusals, and the step list entry.
"""

from __future__ import annotations

import contextlib
import io
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import point_update_check as step  # noqa: E402

STEP_LINE = 'run("cosmyx-src/update-check/point_update_check.py")'


def main(*args: str) -> int:
    """The step's exit code, its output kept out of the test log."""
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return step.main(list(args))


class UpdateCheckStepTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.file = self.root / step.FILE
        self.file.parent.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def copy_real(self) -> bytes:
        shutil.copy2(REPO / step.FILE, self.file)
        return self.file.read_bytes()

    def test_real_file_has_the_original_line_once(self):
        lines = (REPO / step.FILE).read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines.count(step.ORIGINAL), 1)

    def test_rewrites_only_the_url_line(self):
        before = self.copy_real()
        self.assertEqual(main("--root", str(self.root)), 0)
        after = self.file.read_bytes()
        self.assertEqual(after, before.replace(step.ORIGINAL.encode(), step.COSMYX.encode()))
        self.assertIn(b'"https://api.github.com/repos/Cosmyx/OrcaSlicer/releases/latest";', after)
        self.assertNotIn(b"check-version.orcaslicer.com/latest", after)
        # The profile update URL on the next line is not the update check's.
        self.assertIn(b"check-version.orcaslicer.com/profile", after)

    def test_second_run_changes_nothing(self):
        self.copy_real()
        self.assertEqual(main("--root", str(self.root)), 0)
        once = self.file.read_bytes()
        self.assertEqual(main("--root", str(self.root)), 0)
        self.assertEqual(self.file.read_bytes(), once)

    def test_keeps_crlf_line_endings(self):
        self.file.write_bytes(b"// a\r\n" + step.ORIGINAL.encode() + b"\r\n// b\r\n")
        self.assertEqual(main("--root", str(self.root)), 0)
        self.assertEqual(self.file.read_bytes(), b"// a\r\n" + step.COSMYX.encode() + b"\r\n// b\r\n")

    def test_line_without_final_newline(self):
        self.file.write_bytes(step.ORIGINAL.encode())
        self.assertEqual(main("--root", str(self.root)), 0)
        self.assertEqual(self.file.read_bytes(), step.COSMYX.encode())

    def test_refuses_when_the_line_changed_upstream(self):
        changed = step.ORIGINAL.replace("/latest", "/v2/latest")
        self.file.write_text(changed + "\n", encoding="utf-8")
        self.assertEqual(main("--root", str(self.root)), 1)
        self.assertEqual(self.file.read_text(encoding="utf-8"), changed + "\n")

    def test_refuses_an_indented_or_partial_line(self):
        self.file.write_text("    " + step.ORIGINAL + "\n", encoding="utf-8")
        self.assertEqual(main("--root", str(self.root)), 1)

    def test_refuses_the_line_twice(self):
        self.file.write_text((step.ORIGINAL + "\n") * 2, encoding="utf-8")
        self.assertEqual(main("--root", str(self.root)), 1)

    def test_refuses_original_and_cosmyx_together(self):
        self.file.write_text(step.ORIGINAL + "\n" + step.COSMYX + "\n", encoding="utf-8")
        self.assertEqual(main("--root", str(self.root)), 1)

    def test_refuses_a_missing_file(self):
        self.file.unlink(missing_ok=True)
        self.assertEqual(main("--root", str(self.root)), 1)

    def test_error_names_the_file(self):
        self.file.write_text("// nothing\n", encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.assertEqual(step.main(["--root", str(self.root)]), 1)
        self.assertIn("src/libslic3r/AppConfig.cpp", err.getvalue())


class StepListTest(unittest.TestCase):
    def test_listed_once_in_the_step_list(self):
        text = (REPO / "cosmyx_steps.py").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^run\(.*update-check.*\)$", text, re.M), [STEP_LINE])


if __name__ == "__main__":
    unittest.main()
