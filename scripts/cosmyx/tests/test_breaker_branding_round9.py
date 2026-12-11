"""Breaker tests, round 9, of the branding engine: the colour scope walk.

Each test reproduces a hole found while attacking the round-8 fix (the scope
walk pruning `.git`, the residue scan reading scope files without the row
check) and fails until the engine is fixed.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from branding_fixture import TreeCase, guards, svg, write


def can_symlink() -> bool:
    with tempfile.TemporaryDirectory() as folder:
        try:
            os.symlink(folder, Path(folder) / "probe")
        except (OSError, NotImplementedError):
            return False
        return True


@unittest.skipUnless(can_symlink(), "symlinks unavailable on this host")
class ScopeThroughSymlinkTest(TreeCase):
    """`tree_files` promises never to walk through a symlinked folder, and the
    wiki that no scope walk enters a `.git` folder. But `scope_files` starts
    the walk at the literal folders of the scope, and `os.walk` follows that
    starting folder when it is a symlink; a scope with no glob at all is read
    when `is_file()` follows the link. The residue scan then reads, through
    `root.joinpath`, which no longer goes through any tree check, files of
    the `.git` folder or files outside the repository: a committed symlink
    `meta -> .git` and a scope `meta/*` read `.git/config`, and G5 after
    apply reports (and fails on) teal found outside the tree."""

    use_git = True

    def test_a_scope_through_a_symlink_to_git_reads_no_git_file(self) -> None:
        (self.root / "meta").symlink_to(self.root / ".git", target_is_directory=True)
        for scope in ("meta/*", "meta/config"):
            with self.subTest(scope=scope):
                self.assertEqual(guards.scope_files(self.root, [scope]), [])

    def test_a_scope_through_a_symlink_leaving_the_tree_reads_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as outside:
            write(Path(outside), "teal.svg", svg("#009688"))
            (self.root / "ext").symlink_to(outside, target_is_directory=True)
            (self.root / "linked.svg").symlink_to(Path(outside, "teal.svg"))
            for scope in ("ext/*.svg", "ext/teal.svg", "linked.svg", "*.svg"):
                with self.subTest(scope=scope):
                    found = guards.scope_files(self.root, [scope])
                    self.assertNotIn("ext/teal.svg", found)
                    self.assertNotIn("linked.svg", found)


if __name__ == "__main__":
    unittest.main()
