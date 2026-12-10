"""Breaker tests for integration.py (decision 0255): report bounds, untested pull requests, conflict attribution."""

from __future__ import annotations

import json
import sys
import unittest

from test_integration import REPO, IntegrationCase
from test_sync_support import CI_DIR

sys.path.insert(0, str(CI_DIR))

import integration  # noqa: E402
import notify  # noqa: E402
from sync_lib.github import PullRequest  # noqa: E402


class NotifyBoundTest(unittest.TestCase):
    def test_notify_items_fit_the_notification_whatever_the_conflict_size(self) -> None:
        # After DEV is regenerated on a new upstream release, every pull request
        # still based on the old DEV conflicts in the same many files. The items
        # reach notify.py through an environment variable and a command-line
        # argument (Linux caps each at 128 KiB), and notify.py keeps at most
        # MAX_LIST files per item and a 64 KiB payload anyway: integration.py
        # must bound what it hands over, keeping one item per pull request.
        files = tuple(f"src/libslic3r/GCode/Generated{i:04d}.cpp" for i in range(150))
        results = [integration.PullResult(PullRequest(n, f"https://example.invalid/pull/{n}", f"feat/branch-{n}",
                                                      "s", REPO, "DEV", f"Pull request {n}"),
                                          alone_clean=False, alone_files=files)
                   for n in range(100, 160)]
        items = integration.notify_items(integration.Report(results))
        size = len(json.dumps(items).encode("utf-8"))
        self.assertLessEqual(size, notify.MAX_PAYLOAD_BYTES,
                             f"notify_items is {size} bytes; the notification cannot carry it")
        self.assertEqual([i["id"] for i in items], [str(n) for n in range(100, 160)])


class UntestedPullTest(IntegrationCase):
    def test_unfetchable_pull_request_still_has_its_notification_item(self) -> None:
        # Decision 0255: the integration-report notification carries one pr item
        # per open pull request to DEV. One whose head cannot be fetched is
        # neither mergeable nor in conflict (mergeable: null, which notify.py
        # accepts), but it must not vanish from the notification.
        self.pr(40, "feat/x", {"src/x.txt": "x\n"})
        self.pulls.append(PullRequest(42, "https://example.invalid/pull/42", "feat/gone", "0" * 40, REPO, "DEV",
                                      "gone"))
        self.assertEqual(self.check(), 0, self.stdout)
        items = self.items()
        self.assertIn(42, items, "the untested pull request #42 is missing from the notification items")
        self.assertIsNone(items[42]["mergeable"])


class ConflictAttributionTest(IntegrationCase):
    def test_rename_delete_conflict_names_the_pull_request_that_deleted_the_file(self) -> None:
        # #21 removes src/b.txt, #22 moves it to src/e.txt: the cumulative
        # merge of #22 conflicts (rename/delete) because of #21 only. git
        # reports the conflict at the new path, which #21 never touched, so the
        # report falls back to "every pull request merged before" and blames
        # the unrelated #20 too. Decision 0255: conflicts_with names the pull
        # requests whose own changes cause the conflict.
        body = "".join(f"line {i}\n" for i in range(40))
        self.checkout(self.dev, new_branch="DEV")
        self.dev = self.commit({"src/b.txt": body}, "DEV grows b")
        self.push(self.origin, self.dev, "DEV")
        self.pr(20, "feat/unrelated", {"src/c.txt": "c2\n"})
        self.pr(21, "chore/drop-b", {"src/b.txt": None})
        self.checkout(self.dev, new_branch="feat/move-b")
        self.run_git(["mv", "src/b.txt", "src/e.txt"], cwd=self.work)
        moved = self.commit({"src/e.txt": body + "more\n"}, "feat: move b")
        self.run_git(["push", "-q", "-f", str(self.origin), f"{moved}:refs/pull/22/head"], cwd=self.work)
        self.pulls.append(PullRequest(22, "https://example.invalid/pull/22", "feat/move-b", moved, REPO, "DEV",
                                      "move b"))
        self.assertEqual(self.check(), 0, self.stdout)
        items = self.items()
        self.assertTrue(items[20]["mergeable"] and items[21]["mergeable"])
        self.assertFalse(items[22]["mergeable"])
        self.assertEqual(items[22]["conflicts_with"], [21])


if __name__ == "__main__":
    unittest.main()
