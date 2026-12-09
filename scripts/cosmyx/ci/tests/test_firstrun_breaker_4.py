"""Fourth breaker round on the first real build: the member checks that
display_tests.py run applies to a display-test bundle before unpacking it.
Each test states the expected behaviour it pins."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import display_tests as dt  # noqa: E402

EXE = "build/arm64/tests/slic3rutils/Release/slic3rutils_tests"


def _file(name: str, payload: bytes = b"#!/bin/sh\nexit 0\n") -> tuple[tarfile.TarInfo, bytes]:
    info = tarfile.TarInfo(name)
    info.size, info.mode = len(payload), 0o755
    return info, payload


def _symlink(name: str, target: str) -> tuple[tarfile.TarInfo, None]:
    info = tarfile.TarInfo(name)
    info.type, info.linkname = tarfile.SYMTYPE, target
    return info, None


def _write(bundle: Path, members) -> None:
    data = {"version": dt.MANIFEST_VERSION, "workspace": "/runner/_work/repo/repo",
            "tests": [{"name": "a dialog", "executable": EXE, "args": ["a dialog"], "working_directory": None}]}
    payload = json.dumps(data).encode("utf-8")
    with tarfile.open(bundle, "w") as tar:
        info = tarfile.TarInfo(dt.MANIFEST)
        info.size, info.mode = len(payload), 0o644
        tar.addfile(info, io.BytesIO(payload))
        for member, content in members:
            tar.addfile(member, io.BytesIO(content) if content is not None else None)


# Each link stays in the workspace on its own, but "x" makes the workspace
# itself reachable as "x/", so "x/y" -> ".." is created as <workspace>/y,
# pointing at the workspace's parent, and "y/escaped" is written there.
CHAINED = [_symlink("x", "."), _symlink("x/y", ".."), _file("y/escaped"), _file(EXE)]


class _BundleCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.hosted = self.root / "parent" / "hosted"
        self.hosted.mkdir(parents=True)
        self.bundle = self.root / "bundle.tar"
        self.calls: list[list[str]] = []
        self._summary = os.environ.get("GITHUB_STEP_SUMMARY")
        os.environ["GITHUB_STEP_SUMMARY"] = str(self.root / "summary.md")

    def tearDown(self) -> None:
        if self._summary is None:
            os.environ.pop("GITHUB_STEP_SUMMARY", None)
        else:
            os.environ["GITHUB_STEP_SUMMARY"] = self._summary
        self._tmp.cleanup()

    def run_bundle(self):
        def fake(args, **kwargs):
            self.calls.append(list(args))
            return subprocess.CompletedProcess(args, 0, "", "")
        with redirect_stdout(io.StringIO()):
            try:
                return dt.run_bundle(self.bundle, self.hosted, False, fake)
            except (dt.CosmyxCIError, tarfile.TarError) as error:
                return error


@unittest.skipIf(os.name == "nt", "extracting a symbolic link needs a privilege on Windows")
class ChainedLinkTests(_BundleCase):
    def setUp(self) -> None:
        super().setUp()
        _write(self.bundle, CHAINED)

    def test_a_link_reached_through_an_earlier_link_is_refused_before_unpacking(self) -> None:
        # Expected: the whole bundle is refused before anything is unpacked
        # when a link leads outside the workspace, links already in the bundle
        # included. Today the check is lexical: "x/y" -> ".." looks like it
        # stays in the workspace, so unpacking starts, "x" is created, and
        # only the "data" filter stops it half-way, leaving a partial tree.
        result = self.run_bundle()
        self.assertIsInstance(result, dt.CosmyxCIError)
        self.assertEqual(self.calls, [])
        self.assertEqual(sorted(os.listdir(self.hosted)), [], "the bundle was partly unpacked before being refused")

    def test_without_extraction_filters_nothing_is_written_outside_the_workspace(self) -> None:
        # Expected: on a Python without tarfile's extraction filters (the
        # fallback branch), the member checks alone keep every file in the
        # workspace. Today the chained links pass the lexical check and the
        # unfiltered extraction writes "y/escaped" into the workspace's parent.
        saved = tarfile.data_filter
        del tarfile.data_filter
        try:
            result = self.run_bundle()
        finally:
            tarfile.data_filter = saved
        self.assertFalse((self.hosted.parent / "escaped").exists(), "a file was written outside the workspace")
        self.assertIsInstance(result, dt.CosmyxCIError)
        self.assertEqual(self.calls, [])


# A bundle as a real build writes it: versioned dylib links, a link to a
# folder nothing in the bundle goes through, a hard link, exec bits.
LEGITIMATE = [_file("build/lib/libfoo.1.2.dylib", b"lib"), _symlink("build/lib/libfoo.1.dylib", "libfoo.1.2.dylib"),
              _symlink("build/lib/libfoo.dylib", "libfoo.1.dylib"), _symlink("build/latest", "lib"),
              _file(EXE)]
_hard = tarfile.TarInfo("build/copy")
_hard.type, _hard.linkname, _hard.mode = tarfile.LNKTYPE, EXE, 0o755
LEGITIMATE.append((_hard, None))


@unittest.skipIf(os.name == "nt", "extracting a symbolic link needs a privilege on Windows")
class LegitimateBundleTests(_BundleCase):
    def setUp(self) -> None:
        super().setUp()
        _write(self.bundle, LEGITIMATE)

    def check_unpacked(self) -> None:
        self.assertEqual(len(self.calls), 1)
        lib = self.hosted / "build" / "lib"
        self.assertEqual((lib / "libfoo.dylib").read_bytes(), b"lib")
        self.assertEqual(os.readlink(lib / "libfoo.dylib"), "libfoo.1.dylib")
        self.assertTrue((self.hosted / "build" / "latest").is_symlink())
        self.assertTrue(os.access(self.hosted / EXE, os.X_OK))
        self.assertEqual((self.hosted / "build" / "copy").read_bytes(), (self.hosted / EXE).read_bytes())

    def test_a_legitimate_bundle_unpacks_with_extraction_filters(self) -> None:
        self.assertNotIsInstance(self.run_bundle(), Exception)
        self.check_unpacked()

    def test_a_legitimate_bundle_unpacks_without_extraction_filters(self) -> None:
        saved = tarfile.data_filter
        del tarfile.data_filter
        try:
            result = self.run_bundle()
        finally:
            tarfile.data_filter = saved
        self.assertNotIsInstance(result, Exception)
        self.check_unpacked()

    def test_a_link_to_a_folder_is_refused_once_a_member_goes_through_it(self) -> None:
        _write(self.bundle, LEGITIMATE + [_file("build/latest/inside")])
        self.assertIsInstance(self.run_bundle(), dt.CosmyxCIError)
        self.assertEqual(sorted(os.listdir(self.hosted)), [])


if __name__ == "__main__":
    unittest.main()
