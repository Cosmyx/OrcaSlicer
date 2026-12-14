"""Breaker tests, round 8, of the branding engine: the `.git` path check.

Each test reproduces a hole found while attacking the round-7 fixes and fails
until the engine is fixed.
"""

from __future__ import annotations

import unittest

from branding_fixture import DEV, TreeCase, branding, git, read, write


class GitControlFilePathTest(TreeCase):
    """`check_relative` now refuses the `.git` folder, but not the files Git
    reads from the checkout itself to decide how it treats the tree, the ones
    Git protects next to `.git` (`is_ntfs_dotgitmodules`,
    `is_ntfs_dotgitattributes`, `is_ntfs_dotgitignore`): `.gitattributes`,
    `.gitmodules` and `.gitignore`, in any folder and any case, and their
    Windows 8.3 short names (`gitatt~1`..`~4`, or the hashed `gi7d29~N`,
    `gi7eba~N`, `gi250a~N`). A colours.json literal row on `.gitattributes`
    turning `eol=lf` into `eol=crlf` passes every guard, apply exits 0, and
    `git check-attr` then reports CRLF for the checkout: a table row changes
    how Git converts, diffs, ignores and fetches the tree."""

    use_git = True

    def test_a_git_control_file_part_is_refused(self) -> None:
        for path in (
            ".gitattributes",
            "src/.GitAttributes",
            ".gitmodules",
            "deps/.GITMODULES",
            ".gitignore",
            "resources/.gitignore",
            "gitatt~1",
            "GI7D29~9",
            "gitmod~4",
            "gi7eba~1",
            "gitign~1",
            "GI250A~2",
        ):
            with self.subTest(path=path), self.assertRaises(branding.BrandingError):
                branding.check_relative(path)

    def test_a_text_row_never_rewrites_gitattributes(self) -> None:
        write(self.root, ".gitattributes", "*.txt text eol=lf\n")
        write(self.root, "a.txt", "x\n")
        self.commit("attributes")
        self.write_json(
            branding.COLOURS_FILE,
            {"schema": 1, "literals": [{"file": ".gitattributes", "old": "eol=lf", "new": "eol=crlf", "count": 1}]},
        )
        self.commit("tables")
        code, _ = self.apply(DEV)
        self.assertEqual(read(self.root, ".gitattributes"), b"*.txt text eol=lf\n", code)
        self.assertEqual(git(self.root, "check-attr", "eol", "a.txt").stdout, b"a.txt: eol: lf\n")
        self.assertNotEqual(code, 0)

    def test_a_text_row_never_rewrites_gitmodules(self) -> None:
        modules = '[submodule "deps"]\n\tpath = deps\n\turl = https://example.invalid/deps.git\n'
        write(self.root, ".gitmodules", modules)
        self.commit("modules")
        self.write_json(
            branding.COLOURS_FILE,
            {
                "schema": 1,
                "literals": [
                    {"file": ".gitmodules", "old": "example.invalid", "new": "other.invalid", "count": 1},
                ],
            },
        )
        self.commit("tables")
        code, _ = self.apply(DEV)
        self.assertEqual(read(self.root, ".gitmodules"), modules.encode("utf-8"), code)
        self.assertNotEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
