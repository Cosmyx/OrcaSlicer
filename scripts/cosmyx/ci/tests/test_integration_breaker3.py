"""Breaker tests for integration.py (decision 0255), round 3: every conflict type git emits is attributed."""

from __future__ import annotations

import unittest

from test_integration import IntegrationCase


class DirectoryRenameAttributionTest(IntegrationCase):
    def test_directory_rename_conflict_names_the_pull_request_that_renamed_the_directory(self) -> None:
        # #21 moves the folder src/old/ to src/new/, #22 adds src/old/z.txt.
        # #22 merges alone with DEV; after #21, git reports
        # "CONFLICT (directory rename suggested)" naming src/new/z.txt and
        # src/old/z.txt, paths #21 never touched (it only touched src/old/x.txt
        # and src/new/x.txt). The report then falls back to "every pull request
        # merged before" and blames the unrelated #20 too. Decision 0255:
        # conflicts_with names the pull requests whose own changes cause the
        # conflict, so it must be [21].
        body = "".join(f"line {i}\n" for i in range(40))
        self.checkout(self.dev, new_branch="DEV")
        self.dev = self.commit({"src/old/x.txt": body}, "DEV grows a folder")
        self.push(self.origin, self.dev, "DEV")
        self.pr(20, "feat/unrelated", {"src/c.txt": "c2\n"})
        self.pr(21, "refactor/move-folder", {"src/old/x.txt": None, "src/new/x.txt": body})
        self.pr(22, "feat/add-z", {"src/old/z.txt": "z\n"})
        self.assertEqual(self.check(), 0, self.stdout)
        items = self.items()
        self.assertTrue(items[20]["mergeable"] and items[21]["mergeable"])
        self.assertFalse(items[22]["mergeable"])
        self.assertEqual(items[22]["conflicts_with"], [21],
                         "#20 only touched src/c.txt; the conflict comes from #21's directory rename")


if __name__ == "__main__":
    unittest.main()
