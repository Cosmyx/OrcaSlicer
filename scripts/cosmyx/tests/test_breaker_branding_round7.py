"""Breaker tests, round 7, of the branding engine: the path portability check
and the apply-time report of the text rows.

Each test reproduces a hole found while attacking the round-6 fixes and fails
until the engine is fixed.
"""

from __future__ import annotations

import json
import unittest

from branding_fixture import DEV, TreeCase, branding, guards, read


class GitFolderPathTest(TreeCase):
    """`check_relative` refuses the device names Git for Windows refuses, but
    not the other component Git refuses on every OS (core.protectNTFS,
    `is_ntfs_dotgit`): the `.git` folder, in any case, and its Windows 8.3
    short name `git~1`. A text row naming `.git/config` passes every guard
    and the apply stage rewrites the repository's own configuration; on
    Windows `git~1/config` reaches the same file."""

    use_git = True

    def test_a_git_folder_part_is_refused(self) -> None:
        for path in (".git/config", ".GIT/config", "git~1/config", "GIT~1/hooks/pre-commit"):
            with self.subTest(path=path), self.assertRaises(branding.BrandingError):
                branding.check_relative(path)

    def test_a_text_row_never_rewrites_the_git_folder(self) -> None:
        before = read(self.root, ".git/config")
        self.write_json(
            branding.COLOURS_FILE,
            {"schema": 1, "literals": [{"file": ".git/config", "old": "bare = false", "new": "bare = true", "count": 1}]},
        )
        self.commit("tables")
        code, _ = self.apply(DEV)
        self.assertEqual(read(self.root, ".git/config"), before, code)
        self.assertNotEqual(code, 0)


class DistinctRowsSameMessageTest(TreeCase):
    """Rows are known by their position, yet the apply report merges stage
    findings by value (`dict.fromkeys(ctx.stage_findings)`) after dropping
    every superseded pre-guard finding. Two different rows of one table whose
    finding reads the same (the message names `old` and the reason, not
    `new`) are listed twice by `check` but once by `apply`: one row is dropped
    without a finding, against "no row is ever dropped without a finding" and
    "two equal rows are judged each on its own". Before the round-6 fix the
    apply report listed both."""

    use_git = True

    def test_each_stale_row_keeps_its_own_finding(self) -> None:
        row = {"file": "missing/absent.cpp", "old": "wxColour(0, 150, 136)", "count": 1}
        self.write_json(
            branding.COLOURS_FILE,
            {"schema": 1, "literals": [{**row, "new": "wxColour(1, 2, 3)"}, {**row, "new": "wxColour(4, 5, 6)"}]},
        )
        self.commit("tables")
        checked = [finding for finding in guards.run(self.ctx(), "pre") if finding.guard == "G5"]
        self.assertEqual(len(checked), 2, checked)
        code, _ = self.apply(DEV)
        self.assertEqual(code, 0)
        report = json.loads(read(self.root, branding.REPORT_FILE))
        applied = [finding for finding in report["findings"] if finding["guard"] == "G5"]
        self.assertEqual(len(applied), len(checked), applied)


if __name__ == "__main__":
    unittest.main()
