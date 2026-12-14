"""Breaker tests, round 4, of the branding engine fixes (G7 reading the index
through `ls-files -s` and one `cat-file --batch`, counting occurrences, every
git call built by `branding.git_command`, paths relative to the root).

Each test reproduces a hole found while attacking those fixes; it fails until
the engine is fixed.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from branding_fixture import DEV, RELEASE, TREE, TreeCase, apply_module, git, guards, write


class G7UserGrepFullNameTest(TreeCase):
    """`git_command` turns colour off but leaves the rest of the user's grep
    config in force. With `grep.fullName=true` (a documented git setting),
    `git grep` prints paths from the top of the repository even when run in a
    subdirectory, while `ls-files` keeps them relative to the root. A root
    below the top (decision 0122: "checked as itself") then gets grep paths
    that index_texts cannot find: the upstream file is read as empty, counted
    0 times, and G7 passes it silently."""

    use_git = True

    def test_a_root_below_the_top_still_finds_the_name(self) -> None:
        write(self.root, "sub/README.md", "CosmoSlice\n")
        self.commit("sub tree")
        git(self.root, "config", "grep.fullName", "true")
        ctx = apply_module.Context(self.root / "sub", DEV, {})
        found = [(f.path, f.message) for f in guards.g7_upstream_stays_orca(ctx, "pre")]
        self.assertEqual(found, [("README.md", "tracked upstream file contains CosmoSlice 1 time(s)")])


class G7GitEnvironmentTest(TreeCase):
    """`git -C root` does not override GIT_DIR or GIT_INDEX_FILE: git hooks
    export them (pre-commit sets GIT_INDEX_FILE, every hook may set GIT_DIR),
    and so can a CI wrapper. Run from such an environment, G7 searches another
    repository or another index, finds nothing, and passes a tree whose
    committed upstream file holds the name, with no finding at all."""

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
    """Decision 0122 and wiki/cosmyx/branding.md: G7 "skips with a warning
    outside a git checkout". A tree that is not a checkout of its own but sits,
    untracked or ignored, inside another repository (a source archive unpacked
    into a CI workspace, a build folder) makes `git -C root grep --cached`
    succeed on the outer index with no match: G7 reports nothing at all, not
    even the skip warning, so the build looks checked."""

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
    """Decision 0122: when G7 cannot check, "a release must not ship
    unchecked". The guard only skips with a warning "outside a git checkout".
    Inside a checkout whose git fails (here a broken repository config; in CI
    a container workspace git refuses as owned by another user), G7 still
    returns a warning on a release build, so the release ships with G7 never
    run."""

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
    """wiki/cosmyx/branding.md: G7 refuses a CosmoSlice "name" committed in an
    upstream-owned file. It greps the exact spelling only, so the name in
    lower or upper case (a URL host, a data folder, a constant such as
    `cosmoslice.example` or `COSMOSLICE_DIR`) committed in an upstream file
    passes unseen, while a palette colour is matched in any case."""

    use_git = True

    def test_the_lower_case_name_is_refused(self) -> None:
        write(self.root, "src/slic3r/GUI/Widget.cpp", 'auto url = "https://cosmoslice.example";\n')
        self.commit("lower case name")
        self.assertEqual([f.path for f in self.findings(guard="G7")], ["src/slic3r/GUI/Widget.cpp"])


if __name__ == "__main__":
    unittest.main()
