"""Tests of guard G7, which refuses CosmoSlice and the palette colours in
committed upstream-owned files: how it reads the index, the paths and counts
it reports, the git configuration and environment it ignores, the checkouts
it cannot check, and the files an earlier build step edits."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from branding_fixture import DEV, RELEASE, TREE, TreeCase, apply_module, branding, git, guards, write

COLOURS = {
    "schema": 1,
    "palette": {"brand": "#8000FF"},
    "mappings": [],
    "scopes": [],
    "allow_residue": [],
}

PO = "localization/i18n/fr/OrcaSlicer_fr.po"
ORCA_PO = 'msgid "OrcaSlicer"\nmsgstr "OrcaSlicer"\n'
# A catalogue as an earlier step of the step list may leave it, once a Cosmyx
# string names the product.
COSMYX_PO = ORCA_PO + '\nmsgid "About CosmoSlice"\nmsgstr "A propos de CosmoSlice"\n'


class G7QuotedPathTest(TreeCase):
    """`git grep` quotes a path holding a non-ASCII character, a double quote
    or a tab (core.quotePath, on by default). G7 reads the real path, so a
    Cosmyx file with such a name stays exempt and an upstream finding names a
    path that exists (a usable CI annotation)."""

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
    """G7 reads the index, not the working tree: a committed violation is
    refused even when the working tree hides it (skip-worktree) or rewrites
    it."""

    use_git = True

    def test_committed_name_hidden_by_skip_worktree_is_still_refused(self) -> None:
        write(self.root, "README.md", "CosmoSlice\n")
        self.commit("name")
        write(self.root, "README.md", "OrcaSlicer\n")
        git(self.root, "update-index", "--skip-worktree", "README.md")
        self.assertEqual([f.path for f in self.findings(guard="G7")], ["README.md"])


class G7CountsOccurrencesTest(TreeCase):
    """An `allow_residue` row permits an exact count of a
    colour in a file, for G5 and for G7 alike. G7 counts every occurrence,
    not matching lines: a file listing the palette colour twice on one line
    needs a row with count 2, and the finding gives the number of
    occurrences."""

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


class G7HandEditMarkerTest(TreeCase):
    """A deliberate hand edit of an upstream file (a workflow step that names
    the CosmoSlice packages) carries a `# Cosmyx` or `// Cosmyx` comment on its
    line. G7 does not count such a line; every other line still counts. The
    marker must be a comment: one inside a string literal, an unclosed quote
    before it, or glued to other text (a URL) does not mark the line."""

    use_git = True

    def g7(self, path: str, text: str) -> list:
        write(self.root, path, text)
        self.commit("hand edit")
        return [(f.path, f.message) for f in self.findings(guard="G7")]

    def test_a_marked_yaml_line_is_not_counted(self) -> None:
        text = (
            "env:\n"
            "  # Cosmyx: the bundle is named CosmoSlice on the fork\n"
            "  PKG: ${{ github.repository == 'OrcaSlicer/OrcaSlicer' && 'OrcaSlicer' || 'CosmoSlice' }} # Cosmyx\n"
        )
        self.assertEqual(self.g7(".github/workflows/build_all.yml", text), [])

    def test_a_marked_cpp_line_is_not_counted(self) -> None:
        self.assertEqual(self.g7("src/slic3r/GUI/Widget.cpp", 'auto name = "CosmoSlice"; // Cosmyx\n'), [])

    def test_the_marker_may_be_followed_by_text(self) -> None:
        self.assertEqual(self.g7("scripts/build.sh", "echo CosmoSlice  #Cosmyx: package name\n"), [])

    def test_an_unmarked_line_still_counts(self) -> None:
        text = "# Cosmyx: package name CosmoSlice\nname: CosmoSlice\n"
        found = self.g7(".github/workflows/build_orca.yml", text)
        self.assertEqual(found, [(".github/workflows/build_orca.yml", "tracked upstream file contains CosmoSlice 1 time(s)")])

    def test_a_marker_in_a_string_literal_does_not_mark_the_line(self) -> None:
        found = self.g7("src/slic3r/GUI/Widget.cpp", 'auto name = "CosmoSlice # Cosmyx";\n')
        self.assertEqual([path for path, _ in found], ["src/slic3r/GUI/Widget.cpp"])

    def test_a_marker_after_an_unclosed_quote_does_not_mark_the_line(self) -> None:
        found = self.g7("scripts/build.sh", "echo \"CosmoSlice // Cosmyx\n")
        self.assertEqual([path for path, _ in found], ["scripts/build.sh"])

    def test_a_marker_glued_to_other_text_does_not_mark_the_line(self) -> None:
        found = self.g7("README.md", "CosmoSlice at https://Cosmyx.example\n")
        self.assertEqual([path for path, _ in found], ["README.md"])

    def test_a_longer_word_is_not_the_marker(self) -> None:
        found = self.g7("README.md", "CosmoSlice # Cosmyxish\n")
        self.assertEqual([path for path, _ in found], ["README.md"])

    def test_a_marked_palette_colour_is_not_counted(self) -> None:
        self.write_json(branding.COLOURS_FILE, COLOURS)
        self.assertEqual(self.g7("src/slic3r/GUI/Brand.cpp", 'auto colour = "#8000FF"; // Cosmyx\n'), [])

    def test_an_allow_row_counts_only_the_unmarked_occurrences(self) -> None:
        permit = {"file": "src/slic3r/GUI/Picker.cpp", "match": "#8000FF", "count": 1, "reason": "upstream picker"}
        self.write_json(branding.COLOURS_FILE, dict(COLOURS, allow_residue=[permit]))
        text = 'auto a = "#8000FF";\nauto b = "#8000FF"; // Cosmyx\n'
        self.assertEqual(self.g7("src/slic3r/GUI/Picker.cpp", text), [])


class G7UserColourConfigTest(TreeCase):
    """With `color.grep=always` in the user's git config, git wraps each path
    in ANSI escapes. G7 turns colour off, so a Cosmyx file stays exempt and an
    upstream finding names the plain path."""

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


class G7UserGrepFullNameTest(TreeCase):
    """With `grep.fullName=true` in the user's git config, `git grep` prints
    paths from the top of the repository. A root below the top is checked
    as itself: its upstream file is found and counted
    under its path relative to the root."""

    use_git = True

    def test_a_root_below_the_top_still_finds_the_name(self) -> None:
        write(self.root, "sub/README.md", "CosmoSlice\n")
        self.commit("sub tree")
        git(self.root, "config", "grep.fullName", "true")
        ctx = apply_module.Context(self.root / "sub", DEV, {})
        found = [(f.path, f.message) for f in guards.g7_upstream_stays_orca(ctx, "pre")]
        self.assertEqual(found, [("README.md", "tracked upstream file contains CosmoSlice 1 time(s)")])


class G7GitEnvironmentTest(TreeCase):
    """Git hooks and CI wrappers may export GIT_DIR or GIT_INDEX_FILE. G7
    ignores them and searches the root's own repository and index, so the
    committed name is found."""

    use_git = True

    def setUp(self) -> None:
        super().setUp()
        write(self.root, "README.md", "CosmoSlice\n")
        self.commit("name")
        self._other = tempfile.TemporaryDirectory()
        self.other = Path(self._other.name)
        git(self.other, "init", "-q")
        self.addCleanup(self._other.cleanup)

    def g7_paths(self, **env) -> list:
        with mock.patch.dict(os.environ, env):
            return [finding.path for finding in self.findings(guard="G7")]

    def test_an_exported_git_dir_does_not_hide_the_name(self) -> None:
        self.assertEqual(self.g7_paths(GIT_DIR=str(self.other / ".git")), ["README.md"])

    def test_an_exported_index_file_does_not_hide_the_name(self) -> None:
        self.assertEqual(self.g7_paths(GIT_INDEX_FILE=str(self.other / "empty-index")), ["README.md"])


class G7UntrackedTreeInsideAnotherRepositoryTest(unittest.TestCase):
    """G7 skips with a warning outside a git checkout. A tree
    that is not a checkout of its own but sits, untracked or ignored, inside
    another repository (a source archive unpacked into a CI workspace, a build
    folder) gets a finding too, never silence."""

    def test_g7_is_not_silent(self) -> None:
        with tempfile.TemporaryDirectory() as outer_name:
            outer = Path(outer_name)
            git(outer, "init", "-q")
            write(outer, ".gitignore", "/build/\n")
            root = outer / "build" / "orca"
            for relative, content in TREE.items():
                write(root, relative, content)
            write(root, "README.md", "CosmoSlice\n")
            ctx = apply_module.Context(root, DEV, {})
            self.assertNotEqual(guards.g7_upstream_stays_orca(ctx, "pre"), [])


class G7GitFailureOnReleaseTest(TreeCase):
    """A release must not ship unchecked. Inside a checkout
    whose git fails (here a broken repository config; in CI a workspace git
    refuses as owned by another user), G7 is an error on a release build."""

    use_git = True

    def test_a_release_build_is_refused(self) -> None:
        write(self.root, "README.md", "CosmoSlice\n")
        self.commit("name")
        config = self.root / ".git" / "config"
        config.write_text(config.read_text(encoding="utf-8") + "[broken\n", encoding="utf-8")
        found = self.findings(env=RELEASE, guard="G7")
        self.assertTrue(found)
        self.assertEqual({finding.level for finding in found}, {"error"})


class G7NameCaseTest(TreeCase):
    """G7 matches the name in any case, like the palette colours: the name in
    lower or upper case (a URL host, a data folder, a constant such as
    `cosmoslice.example` or `COSMOSLICE_DIR`) committed in an upstream file is
    refused."""

    use_git = True

    def test_the_lower_case_name_is_refused(self) -> None:
        write(self.root, "src/slic3r/GUI/Widget.cpp", 'auto url = "https://cosmoslice.example";\n')
        self.commit("lower case name")
        self.assertEqual([f.path for f in self.findings(guard="G7")], ["src/slic3r/GUI/Widget.cpp"])


class EarlierStepEditsTest(TreeCase):
    """ci.py runs the steps of cosmyx_steps.py in order on one checkout, and
    the build commits the result only once every step has run. A step listed before the branding (the Cosmyx catalogues, the
    rename) may already have written CosmoSlice into a tracked upstream file;
    G7 reads the index, so that build-time edit is not refused."""

    use_git = True

    def setUp(self) -> None:
        super().setUp()
        write(self.root, PO, ORCA_PO)
        self.commit("orca catalogue")
        write(self.root, PO, COSMYX_PO)

    def test_g7_ignores_an_edit_of_an_earlier_step(self) -> None:
        self.assertEqual([str(f) for f in self.findings(guard="G7")], [])

    def test_apply_after_an_earlier_step_is_not_refused(self) -> None:
        code, lines = self.apply(ci=True)
        self.assertEqual(code, 0, "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
