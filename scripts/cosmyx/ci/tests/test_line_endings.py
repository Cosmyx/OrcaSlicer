"""The Cosmyx files are LF on every OS.

Windows runners check out with core.autocrlf=true, and upstream's root
.gitattributes (`* text=auto`) lets that turn text files to CRLF. A
.gitattributes in each Cosmyx folder pins them to LF without touching an
upstream file; these tests pin that setup and the files on disk.
"""

from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

CI_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = CI_DIR.parents[2]
LF_ROOTS = [REPO_ROOT / ".github", CI_DIR, REPO_ROOT / "wiki" / "cosmyx-ci", REPO_ROOT / "cosmyx-src" / "changelog"]
RULE = "* text=auto eol=lf"


def text_files(root: Path) -> list[Path]:
    files = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts or path.name.startswith(".smbdelete"):
            continue
        if b"\0" in path.read_bytes()[:8000]:  # git's own binary test
            continue
        files.append(path)
    return files


class LineEndingsTest(unittest.TestCase):
    def test_each_cosmyx_root_pins_lf(self) -> None:
        for root in LF_ROOTS:
            with self.subTest(root=root.relative_to(REPO_ROOT).as_posix()):
                lines = (root / ".gitattributes").read_bytes().decode("utf-8").splitlines()
                self.assertIn(RULE, lines)

    def test_git_resolves_lf_for_the_cosmyx_roots(self) -> None:
        git = shutil.which("git")
        if git is None or not (REPO_ROOT / ".git").exists():
            self.skipTest("not a git checkout: the attribute files are checked by the test above")
        probes = [(root / "probe.txt").relative_to(REPO_ROOT).as_posix() for root in LF_ROOTS]
        done = subprocess.run([git, "-C", str(REPO_ROOT), "check-attr", "eol", "--", *probes],
                              capture_output=True, text=True, encoding="utf-8", check=True)
        self.assertEqual(done.stdout.splitlines(), [f"{probe}: eol: lf" for probe in probes])

    def test_text_files_on_disk_are_lf(self) -> None:
        for root in LF_ROOTS:
            for path in text_files(root):
                with self.subTest(path=path.relative_to(REPO_ROOT).as_posix()):
                    self.assertNotIn(b"\r\n", path.read_bytes())


if __name__ == "__main__":
    unittest.main()
