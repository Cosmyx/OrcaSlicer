"""Breaker tests, round 2, of the branding engine fixes (G7 reading the
index, the build level resolved before any write, the blank ref override).

Each test reproduces a hole found while attacking those fixes; it fails until
the engine is fixed.
"""

from __future__ import annotations

import os
import unittest

from branding_fixture import DEV, TreeCase, apply_module, branding, git, snapshot, svg, write


class G7QuotedPathTest(TreeCase):
    """G7 parses `git grep -c` output, which quotes a path holding a non-ASCII
    character, a double quote or a tab (core.quotePath, on by default):
    `"src/slic3r/GUI/Cosmyx/caf\\303\\251.cpp":1`. The quoted text is matched
    against the Cosmyx paths and the allow-list, so a Cosmyx file with such a
    name is refused as an upstream file, and a finding names a path that does
    not exist (a broken CI annotation)."""

    use_git = True

    def test_a_cosmyx_file_with_a_non_ascii_name_is_exempt(self) -> None:
        write(self.root, "src/slic3r/GUI/Cosmyx/café.cpp", "// CosmoSlice\n")
        self.commit("cosmyx file")
        self.assertEqual(self.findings(guard="G7"), [])

    def test_a_cosmyx_file_with_a_quote_in_its_name_is_exempt(self) -> None:
        if os.name == "nt":
            self.skipTest("a double quote is not allowed in a Windows file name")
        write(self.root, 'src/slic3r/GUI/Cosmyx/say "hi".md', "CosmoSlice\n")
        self.commit("cosmyx file")
        self.assertEqual(self.findings(guard="G7"), [])

    def test_an_upstream_finding_names_the_real_path(self) -> None:
        write(self.root, "resources/données.txt", "CosmoSlice\n")
        self.commit("upstream file")
        self.assertEqual([f.path for f in self.findings(guard="G7")], ["resources/données.txt"])


class G7StillReadsCommittedContentTest(TreeCase):
    """Regression checks of the `--cached` fix: a committed violation is still
    refused even when the working tree hides it (skip-worktree, as the CI
    hide step leaves it) or rewrites it."""

    use_git = True

    def test_committed_name_hidden_by_skip_worktree_is_still_refused(self) -> None:
        write(self.root, "README.md", "CosmoSlice\n")
        self.commit("name")
        write(self.root, "README.md", "OrcaSlicer\n")
        git(self.root, "update-index", "--skip-worktree", "README.md")
        self.assertEqual([f.path for f in self.findings(guard="G7")], ["README.md"])


class RefusedApplyKeepsTheBrandedTreeTest(TreeCase):
    """0263's fix resolves the mode before the restore so that a refused apply
    does not rewrite a branded tree, and the apply contract says "Nothing is
    written when a pre-guard fails". A malformed table (G6, an error on every
    build) is just as knowable before the restore, yet apply() still reverts
    the last apply first and only then refuses: the command is refused and
    the branded tree is gone."""

    def test_a_table_error_does_not_revert_a_branded_tree(self) -> None:
        self.add_image("resources/images/apple.svg", svg("#8000FF"))
        self.assertEqual(self.apply(env=DEV)[0], 0)
        branded = snapshot(self.root)
        # A malformed colours table: a G6 error on every build.
        write(self.root, branding.COLOURS_FILE, "{ not json")
        branded[branding.COLOURS_FILE] = (self.root / branding.COLOURS_FILE).read_bytes()
        code, lines = self.apply(env=DEV)
        self.assertEqual(code, 1, lines)
        self.assertIn("refused", lines[-1])
        self.assertTrue(apply_module.State(self.root).active, "a refused apply reverted the branded tree")
        self.assertEqual(snapshot(self.root), branded)


if __name__ == "__main__":
    unittest.main()
