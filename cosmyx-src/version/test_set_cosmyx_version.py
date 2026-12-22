"""Tests of the version step (cosmyx-src/version/set_cosmyx_version.py).

A run on copies of the real files (the lines changed, idempotence, line
endings kept), how the version is composed, the refusals, and the step list
entry.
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

import set_cosmyx_version as step  # noqa: E402

STEP_LINE = 'run("cosmyx-src/version/set_cosmyx_version.py")'
FILES = (step.PATCH_FILE, step.VERSION_INC, step.HEADER, step.BUNDLE)


def main(*args: str) -> int:
    """The step's exit code, its output kept out of the test log."""
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return step.main(list(args))


def real_base() -> str:
    for line in (REPO / step.VERSION_INC).read_text(encoding="utf-8").splitlines():
        match = step.VERSION_LINE.match(line)
        if match:
            return match.group(1)
    raise AssertionError("no SoftFever_VERSION line in version.inc")


class ComposeTest(unittest.TestCase):
    def test_patch_after_the_three_numbers(self):
        self.assertEqual(step.compose("2.5.3", 8), "2.5.3-8")
        self.assertEqual(step.compose("2.6.0", 10), "2.6.0-10")

    def test_suffix_becomes_build_metadata(self):
        self.assertEqual(step.compose("2.5.3-dev", 8), "2.5.3-8+dev")
        self.assertEqual(step.compose("2.6.0-beta2", 9), "2.6.0-9+beta2")
        self.assertEqual(step.compose("2.6.0-beta2+abc", 9), "2.6.0-9+beta2.abc")

    def test_the_result_is_semver(self):
        # The expression semver.org gives, without its group names.
        semver = re.compile(
            r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
            r"(-(0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(\.(0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*)?"
            r"(\+[0-9a-zA-Z-]+(\.[0-9a-zA-Z-]+)*)?")
        for base in ("2.5.3", "2.5.3-dev", "2.6.0-beta2+abc", real_base()):
            with self.subTest(base=base):
                self.assertTrue(semver.fullmatch(step.compose(base, 8)))

    def test_refuses_what_is_not_three_numbers(self):
        for base in ("2.5", "2.5.3.1", "v2.5.3", "", "2.5.x"):
            with self.subTest(base=base), self.assertRaises(step.StepError):
                step.compose(base, 8)


class VersionStepTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        for name in FILES:
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO / name, self.root / name)

    def tearDown(self):
        self._tmp.cleanup()

    def read(self, name: Path) -> str:
        return (self.root / name).read_text(encoding="utf-8")

    def set_patch(self, text: str):
        (self.root / step.PATCH_FILE).write_text(text, encoding="utf-8")

    def test_real_files_have_each_original_line_once(self):
        inc = (REPO / step.VERSION_INC).read_text(encoding="utf-8").splitlines()
        self.assertEqual(sum(1 for line in inc if step.VERSION_LINE.match(line)), 1)
        header = (REPO / step.HEADER).read_text(encoding="utf-8").splitlines()
        self.assertEqual(header.count(step.HEADER_ORIGINAL), 1)
        bundle = (REPO / step.BUNDLE).read_text(encoding="utf-8").splitlines()
        self.assertEqual(bundle.count(step.BUNDLE_ORIGINAL), 1)

    def test_real_patch_is_a_number_below_100(self):
        self.assertRegex((REPO / step.PATCH_FILE).read_text(encoding="utf-8").strip(), r"^\d{1,2}$")

    def test_writes_the_version_like_the_tag(self):
        base = real_base()
        self.set_patch("8\n")
        self.assertEqual(main("--root", str(self.root)), 0)
        version = step.compose(base, 8)
        inc = self.read(step.VERSION_INC)
        # The workflows read this line, first match, up to the closing quote.
        found = re.findall(r'^set\(SoftFever_VERSION "([^"]*)"', inc, re.M)
        self.assertEqual(found, [version])
        self.assertEqual(re.findall(r'^set\(COSMYX_ORCA_VERSION "([^"]*)"', inc, re.M), [base])
        self.assertTrue(version.startswith(base.split("-")[0] + "-8"))
        # MSIX and CMake still read the first three numbers.
        self.assertRegex(inc, r'set\(SoftFever_VERSION "' + re.escape(base.split("-")[0]))
        header = self.read(step.HEADER)
        self.assertIn('#define SoftFever_VERSION "@COSMYX_ORCA_VERSION@"', header)
        self.assertIn('#define COSMYX_VERSION "@SoftFever_VERSION@"', header)
        self.assertNotIn(step.HEADER_ORIGINAL + "\n", header)
        bundle = self.read(step.BUNDLE)
        self.assertIn("set(MACOSX_BUNDLE_SHORT_VERSION_STRING ${COSMYX_ORCA_VERSION})", bundle)
        self.assertNotIn("set(MACOSX_BUNDLE_SHORT_VERSION_STRING ${SoftFever_VERSION})", bundle)

    def test_changes_nothing_else(self):
        before = {name: (self.root / name).read_bytes().splitlines() for name in FILES[1:]}
        self.assertEqual(main("--root", str(self.root)), 0)
        for name in FILES[1:]:
            after = (self.root / name).read_bytes().splitlines()
            removed = [line for line in before[name] if line not in after]
            added = [line for line in after if line not in before[name]]
            with self.subTest(file=name.as_posix()):
                self.assertEqual(len(removed), 1)
                self.assertTrue(all(b"# Cosmyx" in line or b"// Cosmyx" in line for line in added))

    def test_second_run_changes_nothing(self):
        self.assertEqual(main("--root", str(self.root)), 0)
        once = {name: (self.root / name).read_bytes() for name in FILES}
        self.assertEqual(step.apply(self.root), [])
        self.assertEqual({name: (self.root / name).read_bytes() for name in FILES}, once)

    def test_keeps_crlf_line_endings(self):
        for name in FILES[1:]:
            path = self.root / name
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.assertEqual(main("--root", str(self.root)), 0)
        for name in FILES[1:]:
            data = (self.root / name).read_bytes()
            with self.subTest(file=name.as_posix()):
                self.assertNotIn(b"\n", data.replace(b"\r\n", b""))

    def test_refuses_a_bad_patch(self):
        for text in ("", "100", "-1", "8.1", "x", "1 2"):
            with self.subTest(patch=text):
                self.set_patch(text)
                self.assertEqual(main("--root", str(self.root)), 1)

    def test_refuses_a_missing_patch_file(self):
        (self.root / step.PATCH_FILE).unlink()
        self.assertEqual(main("--root", str(self.root)), 1)

    def test_refuses_a_missing_anchor_and_writes_nothing(self):
        before = (self.root / step.VERSION_INC).read_bytes()
        header = self.root / step.HEADER
        header.write_text(self.read(step.HEADER).replace(step.HEADER_ORIGINAL, "#define OTHER 1"), encoding="utf-8")
        self.assertEqual(main("--root", str(self.root)), 1)
        self.assertEqual((self.root / step.VERSION_INC).read_bytes(), before)

    def test_refuses_a_duplicated_anchor(self):
        bundle = self.root / step.BUNDLE
        bundle.write_text(self.read(step.BUNDLE) + step.BUNDLE_ORIGINAL + "\n", encoding="utf-8")
        self.assertEqual(main("--root", str(self.root)), 1)

    def test_refuses_two_version_lines(self):
        inc = self.root / step.VERSION_INC
        inc.write_text(self.read(step.VERSION_INC) + 'set(SoftFever_VERSION "9.9.9")\n', encoding="utf-8")
        self.assertEqual(main("--root", str(self.root)), 1)

    def test_refuses_an_unreadable_base(self):
        inc = self.root / step.VERSION_INC
        inc.write_text(re.sub(r'set\(SoftFever_VERSION "[^"]*"\)', 'set(SoftFever_VERSION "2.5")',
                              self.read(step.VERSION_INC)), encoding="utf-8")
        self.assertEqual(main("--root", str(self.root)), 1)


class StepListTest(unittest.TestCase):
    def test_listed_once_in_the_step_list(self):
        lines = (REPO / "cosmyx_steps.py").read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines.count(STEP_LINE), 1)


if __name__ == "__main__":
    unittest.main()
