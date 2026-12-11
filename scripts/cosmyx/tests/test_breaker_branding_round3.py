"""Breaker tests, round 3, of the branding engine fixes (G7 reading
`git grep -z` output, G6 and G7 run before the restore, the branded bytes
written back when a later pre-guard refuses).

Each test reproduces a hole found while attacking those fixes; it fails until
the engine is fixed.
"""

from __future__ import annotations

import contextlib
import io
import unittest

from branding_fixture import RELEASE, TreeCase, apply_module, branding, git, svg, write

import worktree_clean  # noqa: E402 - scripts/cosmyx is on sys.path through branding_fixture

COLOURS = {
    "schema": 1,
    "palette": {"brand": "#8000FF"},
    "mappings": [],
    "scopes": [],
    "allow_residue": [],
}


class G7CountsOccurrencesTest(TreeCase):
    """Decision 0122: an `allow_residue` row permits "an exact count of a
    colour in a file", for G5 and for G7 alike, and G5 counts every
    occurrence. G7 runs `git grep -c`, which counts matching lines: an
    upstream colour picker listing the palette colour twice on one line needs
    a row with count 1 for G7 and count 2 for the documented meaning (and for
    G5), so the documented row is refused, and the finding says "1 time(s)"
    of a file that holds it twice."""

    use_git = True

    def test_an_allow_row_with_the_occurrence_count_permits_the_file(self) -> None:
        permit = {"file": "src/slic3r/GUI/Picker.cpp", "match": "#8000FF", "count": 2, "reason": "upstream picker"}
        self.write_json(branding.COLOURS_FILE, dict(COLOURS, allow_residue=[permit]))
        write(self.root, "src/slic3r/GUI/Picker.cpp", 'const char* picker[] = {"#8000FF", "#8000ff"};\n')
        self.commit("picker")
        self.assertEqual(self.findings(guard="G7"), [])

    def test_the_finding_gives_the_number_of_occurrences(self) -> None:
        write(self.root, "README.md", "CosmoSlice is not OrcaSlicer, CosmoSlice is a fork\n")
        self.commit("name twice on one line")
        [finding] = self.findings(guard="G7")
        self.assertIn("CosmoSlice 2 time(s)", finding.message)


class G7UserColourConfigTest(TreeCase):
    """G7 parses `git grep` output but does not turn colour off. With
    `color.grep=always` (or `color.ui=always`) in the user's git config, git
    wraps each path in ANSI escapes even with `-z`: a Cosmyx file is no longer
    recognised as one and is refused, and an upstream finding names a path
    holding escape codes (a broken CI annotation)."""

    use_git = True

    def setUp(self) -> None:
        super().setUp()
        git(self.root, "config", "color.grep", "always")

    def test_a_cosmyx_file_stays_exempt(self) -> None:
        write(self.root, "src/slic3r/GUI/Cosmyx/Brand.cpp", "// CosmoSlice\n")
        self.commit("cosmyx file")
        self.assertEqual(self.findings(guard="G7"), [])

    def test_an_upstream_finding_names_the_real_path(self) -> None:
        write(self.root, "README.md", "CosmoSlice\n")
        self.commit("name")
        self.assertEqual([f.path for f in self.findings(guard="G7")], ["README.md"])


class RefusedApplyKeepsTheFilesHiddenTest(TreeCase):
    """The CI brands the tree, then `worktree_clean.py hide` sets skip-worktree
    on the edited files so `git diff --quiet HEAD` passes and the build is not
    marked "-dirty". A later apply refused after the restore writes the
    branded bytes back (the tree "as it found it"), but the restore cleared
    the skip-worktree bits and nothing sets them again: the branded files now
    show in `git diff`, the build is marked dirty, and `worktree_clean.py
    show` / `unhide` no longer know them."""

    use_git = True

    def test_a_refused_apply_keeps_the_branded_files_hidden(self) -> None:
        self.add_image("resources/images/apple.svg", svg("#8000FF"))
        self.commit("cosmyx image")
        self.assertEqual(self.apply()[0], 0)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(worktree_clean.hide(self.root), 0)
        hidden = worktree_clean.hidden_files(self.root)
        self.assertIn(b"resources/images/apple.svg", hidden)
        # A new teal OrcaSlicer image without a row: G4, an error on a
        # release build, found only after the restore.
        write(self.root, "resources/images/new_logo.svg", svg("#009688"))
        code, lines = self.apply(env=RELEASE)
        self.assertEqual(code, 1, lines)
        self.assertTrue(apply_module.State(self.root).active)
        self.assertEqual(worktree_clean.hidden_files(self.root), hidden)
        self.assertEqual(git(self.root, "diff", "--quiet", "HEAD").returncode, 0, "a refused apply left the tree dirty")


if __name__ == "__main__":
    unittest.main()
