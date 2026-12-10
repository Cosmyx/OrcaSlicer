"""Breaker tests for integration.py (decision 0255), round 2: conflict attribution from merge-tree messages."""

from __future__ import annotations

import unittest

from test_integration import IntegrationCase


class AutoMergeAttributionTest(IntegrationCase):
    def test_clean_auto_merge_of_a_shared_file_does_not_blame_the_pull_request(self) -> None:
        # Pull requests often touch a shared file in different places (a
        # changelog, a CMakeLists.txt): git auto-merges it cleanly. #20 edits the
        # top of src/hot.txt, #21 rewrites src/b.txt, #22 edits the bottom of
        # src/hot.txt and rewrites src/b.txt too. #22 merges alone with DEV and
        # conflicts after the earlier ones only in src/b.txt, because of #21.
        # git merge-tree also prints an informational "Auto-merging src/hot.txt"
        # message for the clean file; it is not a conflict. Decision 0255:
        # conflicts_with names the pull requests whose own changes cause the
        # conflict, so #20 must not be named.
        lines = [f"line {i}\n" for i in range(40)]
        self.checkout(self.dev, new_branch="DEV")
        self.dev = self.commit({"src/hot.txt": "".join(lines)}, "DEV grows hot")
        self.push(self.origin, self.dev, "DEV")
        top = lines.copy()
        top[0] = "top from 20\n"
        self.pr(20, "feat/top", {"src/hot.txt": "".join(top)})
        self.pr(21, "feat/b", {"src/b.txt": "b from 21\n"})
        bottom = lines.copy()
        bottom[35] = "bottom from 22\n"
        self.pr(22, "feat/bottom", {"src/hot.txt": "".join(bottom), "src/b.txt": "b from 22\n"})
        self.assertEqual(self.check(), 0, self.stdout)
        items = self.items()
        self.assertTrue(items[20]["mergeable"] and items[21]["mergeable"])
        self.assertFalse(items[22]["mergeable"])
        self.assertEqual(items[22]["conflict_files"], ["src/b.txt"])
        self.assertEqual(items[22]["conflicts_with"], [21],
                         "#20 only touched src/hot.txt, which auto-merged cleanly")


if __name__ == "__main__":
    unittest.main()
