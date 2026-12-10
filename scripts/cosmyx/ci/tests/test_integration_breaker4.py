"""Breaker tests for integration.py (decision 0255), round 4: directory rename attribution stays precise."""

from __future__ import annotations

import unittest

from test_integration import IntegrationCase


class NearestDirectoryAttributionTest(IntegrationCase):
    def test_unrelated_deletion_in_the_grandparent_folder_is_not_blamed(self) -> None:
        # #20 deletes src/c.txt (a cleanup), #21 moves src/old/ to src/new/,
        # #22 adds src/old/z.txt. After #21, git names src/old/z.txt and
        # src/new/z.txt. src/old/ (the nearest parent of src/old/z.txt) was
        # emptied by #21 alone: that is the precise culprit. Walking up from
        # src/new/z.txt separately reaches src/, where #20 also removed a file,
        # and the union blames #20 too. Decision 0255: conflicts_with names the
        # pull requests whose own changes cause the conflict, so it must be [21].
        body = "".join(f"line {i}\n" for i in range(40))
        self.checkout(self.dev, new_branch="DEV")
        self.dev = self.commit({"src/old/x.txt": body, "src/c.txt": "c\n"}, "DEV grows a folder")
        self.push(self.origin, self.dev, "DEV")
        self.pr(20, "chore/cleanup", {"src/c.txt": None})
        self.pr(21, "refactor/move-folder", {"src/old/x.txt": None, "src/new/x.txt": body})
        self.pr(22, "feat/add-z", {"src/old/z.txt": "z\n"})
        self.assertEqual(self.check(), 0, self.stdout)
        items = self.items()
        self.assertTrue(items[20]["mergeable"] and items[21]["mergeable"])
        self.assertFalse(items[22]["mergeable"])
        self.assertEqual(items[22]["conflicts_with"], [21],
                         "#20 only deleted src/c.txt; the conflict comes from #21's directory rename")
        self.assertNotIn("approximate", self.stdout)


if __name__ == "__main__":
    unittest.main()
