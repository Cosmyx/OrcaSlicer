"""Both ways display_tests.py unpacks a bundle, tarfile's "data" filter and
the fallback _extract_checked for a Python without it, give the same result
for every bundle the breaker rounds wrote, plus one per pre-check rule: the
same tree, or the same refusal with nothing unpacked."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import display_tests as dt  # noqa: E402
import test_firstrun_breaker_4 as b4  # noqa: E402
import test_firstrun_breaker_5 as b5  # noqa: E402

EXE = b4.EXE
_file, _symlink, _write = b4._file, b4._symlink, b4._write


def _link(name: str, target: str, kind: bytes) -> tuple[tarfile.TarInfo, None]:
    info = tarfile.TarInfo(name)
    info.type, info.linkname = kind, target
    return info, None


# name: (members, unpacked). Every bundle a breaker round pinned, then one
# bundle per rule of the pre-check.
BUNDLES = {
    "legitimate": (b4.LEGITIMATE, True),
    "chained links": (b4.CHAINED, False),
    "a member through a folder link": (b4.LEGITIMATE + [_file("build/latest/inside")], False),
    "folded case": (b5._bundle(*b5.VARIANTS["case"]), False),
    "folded Unicode normalization": (b5._bundle(*b5.VARIANTS["Unicode normalization"]), False),
    "absolute link": ([_symlink("build", "/outside"), _file("other/t")], False),
    "link to the parent": ([_symlink("build", "../outside"), _file("other/t")], False),
    "link inside": ([_file(EXE), _symlink("build/arm64/latest", "tests")], True),
    "hard link out": ([_file(EXE), _link("build/h", "../x", tarfile.LNKTYPE)], False),
    "nested link out": ([_file(EXE), _symlink("build/arm64/up", "../../..")], False),
    "fifo": ([_file(EXE), _link("build/f", "", tarfile.FIFOTYPE)], False),
    "two names folded by case": ([_file(EXE), _file("build/A"), _file("build/a")], False),
    "a file under a file": ([_file(EXE), _file("build/a"), _file("build/A/b")], False),
    "link with a .. that stays inside": ([_file(EXE), _symlink("build/x", "arm64/../arm64")], False),
    "link with a backslash ..": ([_file(EXE), _symlink("build/x", "..\\..")], False),
    "link through a link": ([_file(EXE), _symlink("build/l", "arm64"), _symlink("build/x", "L/tests")], False),
    "link to a link": ([_file(EXE), _symlink("build/l", "arm64"), _symlink("build/x", "l")], True),
    "empty link": ([_file(EXE), _symlink("build/x", "")], False),
}


def _tree(root: Path) -> list[tuple]:
    """Everything under root, links not followed: kind, link target, bytes, mode."""
    found = []
    for folder, dirs, files in os.walk(root):
        for name in sorted(dirs + files):
            path = Path(folder) / name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink():
                found.append((relative, "link", os.readlink(path)))
            elif path.is_dir():
                found.append((relative, "folder"))
            else:
                found.append((relative, "file", path.read_bytes(), path.stat().st_mode & 0o7777))
    return sorted(found)


@unittest.skipIf(os.name == "nt", "extracting a symbolic link needs a privilege on Windows")
@unittest.skipUnless(hasattr(tarfile, "data_filter"), "this Python has no tarfile extraction filters to compare")
class ParityTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self._summary = os.environ.get("GITHUB_STEP_SUMMARY")
        os.environ["GITHUB_STEP_SUMMARY"] = str(self.root / "summary.md")

    def tearDown(self) -> None:
        if self._summary is None:
            os.environ.pop("GITHUB_STEP_SUMMARY", None)
        else:
            os.environ["GITHUB_STEP_SUMMARY"] = self._summary
        self._tmp.cleanup()

    def unpack(self, bundle: Path, hosted: Path, filtered: bool):
        hosted.mkdir(parents=True)
        saved = tarfile.data_filter
        if not filtered:
            del tarfile.data_filter
        try:
            with redirect_stdout(io.StringIO()):
                dt.run_bundle(bundle, hosted, False, lambda args, **k: subprocess.CompletedProcess(args, 0, "", ""))
            outcome = "unpacked"
        except dt.CosmyxCIError:
            outcome = "refused"
        finally:
            tarfile.data_filter = saved
        return outcome, _tree(hosted)

    def test_both_extraction_paths_give_the_same_tree_or_the_same_refusal(self) -> None:
        for name, (members, unpacked) in BUNDLES.items():
            with self.subTest(name):
                case = self.root / name.replace(" ", "-").replace(".", "dot").replace("\\", "bs")
                bundle = case / "bundle.tar"
                bundle.parent.mkdir()
                _write(bundle, members)
                filtered = self.unpack(bundle, case / "filtered", True)
                checked = self.unpack(bundle, case / "checked", False)
                self.assertEqual(filtered, checked)
                self.assertEqual(filtered[0], "unpacked" if unpacked else "refused")
                if not unpacked:
                    self.assertEqual(filtered[1], [], "a refused bundle was partly unpacked")


if __name__ == "__main__":
    unittest.main()
