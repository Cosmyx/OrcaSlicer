"""Fifth breaker round on the first real build: the bundle pre-check of
display_tests.py run against a folder that folds names, as the default
case-insensitive and normalization-insensitive APFS of a macOS runner does.
Each test states the expected behaviour it pins."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unicodedata
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import display_tests as dt  # noqa: E402

EXE = "build/arm64/tests/slic3rutils/Release/slic3rutils_tests"
NFC, NFD = unicodedata.normalize("NFC", "é"), unicodedata.normalize("NFD", "é")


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


def _folds(root: Path, first: str, second: str) -> bool:
    """Whether the file system under root takes first and second as one name."""
    with tempfile.TemporaryDirectory(dir=root) as probe:
        (Path(probe) / first).touch()
        return (Path(probe) / second).exists()


# "y" -> "<name>/.." is created first, while "<name>" does not exist; "<other
# spelling>" -> "." comes next. Compared byte for byte, the pre-check sees no
# link on y's path, so y stays in the workspace. On a folding file system both
# spellings are the same entry, so y ends as "./..": the workspace's parent.
VARIANTS = {"case": ("Z", "z"), "Unicode normalization": (NFD, NFC)}


def _bundle(spelled: str, created: str):
    return [_symlink("y", f"{spelled}/.."), _symlink(created, "."), _file(EXE)]


@unittest.skipIf(os.name == "nt", "extracting a symbolic link needs a privilege on Windows")
class FoldedNameTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.bundle = self.root / "bundle.tar"
        self._summary = os.environ.get("GITHUB_STEP_SUMMARY")
        os.environ["GITHUB_STEP_SUMMARY"] = str(self.root / "summary.md")

    def tearDown(self) -> None:
        if self._summary is None:
            os.environ.pop("GITHUB_STEP_SUMMARY", None)
        else:
            os.environ["GITHUB_STEP_SUMMARY"] = self._summary
        self._tmp.cleanup()

    def variants(self):
        folding = {what: names for what, names in VARIANTS.items() if _folds(self.root, *names)}
        if not folding:
            self.skipTest("this file system folds neither case nor Unicode normalization")
        return folding

    def workspace(self, what: str) -> Path:
        hosted = self.root / what.replace(" ", "-") / "hosted"
        hosted.mkdir(parents=True)
        return hosted

    def test_the_pre_check_compares_names_as_the_file_system_does(self) -> None:
        # Expected: the pre-check models the tree the bundle unpacks to, on
        # the runner's own file system, so a link target that reaches out
        # through another spelling of one of the bundle's links is refused
        # before anything is unpacked. Today names are compared byte for byte.
        for what, (spelled, created) in self.variants().items():
            with self.subTest(what):
                members = [member for member, _ in _bundle(spelled, created)]
                with self.assertRaises(dt.CosmyxCIError):
                    dt._check_members(members, self.workspace(what))

    def test_without_extraction_filters_no_link_leads_outside_the_workspace(self) -> None:
        # Expected: on a Python without tarfile's extraction filters, the
        # bundle is refused, and no link it leaves resolves outside the
        # workspace. Today _extract_checked checks y's target before the
        # folded link exists, so the run passes with y leading to the parent
        # (the "data" filter rewrites y's target to "." instead).
        for what, (spelled, created) in self.variants().items():
            with self.subTest(what):
                hosted = self.workspace(what)
                _write(self.bundle, _bundle(spelled, created))
                calls: list[list[str]] = []

                def fake(args, **kwargs):
                    calls.append(list(args))
                    return subprocess.CompletedProcess(args, 0, "", "")
                saved = tarfile.data_filter
                del tarfile.data_filter
                try:
                    with redirect_stdout(io.StringIO()):
                        try:
                            result = dt.run_bundle(self.bundle, hosted, False, fake)
                        except dt.CosmyxCIError as error:
                            result = error
                finally:
                    tarfile.data_filter = saved
                outside = [str(path) for path in hosted.rglob("*") if path.is_symlink()
                           and not dt._inside(os.path.realpath(path), str(hosted))]
                self.assertEqual(outside, [], "a link of the bundle leads outside the workspace")
                self.assertIsInstance(result, dt.CosmyxCIError)
                self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
