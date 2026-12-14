"""Tests of the path rules of the branding tables: every path a table names is
portable to every OS, never reaches `.git` or a file Git reads from the
checkout, is never read or written through a symlink, and must be spelled
as it is on disk, so the same tables brand the same files on Windows, macOS
and Linux."""

from __future__ import annotations

import os
import tempfile
import unicodedata
import unittest
from pathlib import Path

from branding_fixture import DEV, RELEASE, TreeCase, branding, git, guards, manifest, read, svg, textpatch, write


def can_symlink() -> bool:
    with tempfile.TemporaryDirectory() as folder:
        try:
            os.symlink(folder, Path(folder) / "probe")
        except (OSError, NotImplementedError):
            return False
        return True


def case_insensitive(folder: Path) -> bool:
    probe = folder / "CaseProbe.tmp"
    probe.write_bytes(b"")
    try:
        return (folder / "caseprobe.tmp").exists()
    finally:
        probe.unlink()


class PortableNamesTest(TreeCase):
    """G6 refuses a table path no Windows checkout can hold (`:`, `*`, `?`,
    `"`, `<`, `>`, `|`, control characters, reserved device names, a trailing
    dot or space), on every OS: such a `src` would validate on macOS and Linux
    and then break the Windows build, or (`a.svg:x`) write an NTFS alternate
    stream instead of the file."""

    def assert_refused(self, src: str) -> None:
        write(self.root, f"{branding.BRAND_DIR}/{src}", svg("#8000FF"))
        self.set_row("resources/images/apple.svg", src)
        problems = manifest.validate(self.root)
        self.assertTrue(any(src in problem for problem in problems), (src, problems))

    def test_a_colon_in_src(self) -> None:
        self.assert_refused("overlay/apple:x.svg")

    def test_a_reserved_device_name_in_src(self) -> None:
        self.assert_refused("overlay/con/apple.svg")

    def test_a_newline_in_src(self) -> None:
        self.assert_refused("overlay/apple\n.svg")

    def test_a_trailing_dot_in_a_folder_of_src(self) -> None:
        self.assert_refused("overlay/dir./apple.svg")


class ReservedWindowsNamesTest(unittest.TestCase):
    """`check_relative` refuses every device name Windows reserves, beyond
    CON, PRN, AUX, NUL, COM1-9 and LPT1-9: COM and LPT with the superscript
    digits 1, 2 and 3 (listed in Microsoft's naming rules), the console
    devices `CONIN$` and `CONOUT$`, and a reserved name followed by spaces
    before its extension (`CON .txt` opens the console). Git for Windows
    refuses to check such a path out."""

    def assert_refused(self, path: str) -> None:
        with self.assertRaises(branding.BrandingError, msg=path):
            branding.check_relative(path)

    def test_com_with_a_superscript_digit(self) -> None:
        self.assert_refused("overlay/COM¹.svg")

    def test_lpt_with_a_superscript_digit(self) -> None:
        self.assert_refused("overlay/lpt³/apple.svg")

    def test_console_device_names(self) -> None:
        self.assert_refused("overlay/CONIN$.svg")
        self.assert_refused("overlay/conout$")

    def test_a_reserved_name_followed_by_spaces_before_the_extension(self) -> None:
        self.assert_refused("overlay/CON .svg")


class GitFolderPathTest(TreeCase):
    """`check_relative` refuses the `.git` folder in any case and its Windows
    8.3 short name `git~1`, the component Git refuses on every OS
    (core.protectNTFS), so no text row can rewrite the repository's own
    configuration."""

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


class GitControlFilePathTest(TreeCase):
    """`check_relative` refuses the files Git reads from the checkout to decide
    how it treats the tree, the ones Git protects next to `.git`:
    `.gitattributes`, `.gitmodules` and `.gitignore`, in any folder and any
    case, and their Windows 8.3 short names (`gitatt~1`..`~4`, or the hashed
    `gi7d29~N`, `gi7eba~N`, `gi250a~N`). A table row therefore never changes
    how Git converts, diffs, ignores or fetches the tree."""

    use_git = True

    def test_a_git_control_file_part_is_refused(self) -> None:
        for path in (
            ".gitattributes",
            "src/.GitAttributes",
            ".gitmodules",
            "deps/.GITMODULES",
            ".gitignore",
            "resources/.gitignore",
            "gitatt~1",
            "GI7D29~9",
            "gitmod~4",
            "gi7eba~1",
            "gitign~1",
            "GI250A~2",
        ):
            with self.subTest(path=path), self.assertRaises(branding.BrandingError):
                branding.check_relative(path)

    def test_a_text_row_never_rewrites_gitattributes(self) -> None:
        write(self.root, ".gitattributes", "*.txt text eol=lf\n")
        write(self.root, "a.txt", "x\n")
        self.commit("attributes")
        self.write_json(
            branding.COLOURS_FILE,
            {"schema": 1, "literals": [{"file": ".gitattributes", "old": "eol=lf", "new": "eol=crlf", "count": 1}]},
        )
        self.commit("tables")
        code, _ = self.apply(DEV)
        self.assertEqual(read(self.root, ".gitattributes"), b"*.txt text eol=lf\n", code)
        self.assertEqual(git(self.root, "check-attr", "eol", "a.txt").stdout, b"a.txt: eol: lf\n")
        self.assertNotEqual(code, 0)

    def test_a_text_row_never_rewrites_gitmodules(self) -> None:
        modules = '[submodule "deps"]\n\tpath = deps\n\turl = https://example.invalid/deps.git\n'
        write(self.root, ".gitmodules", modules)
        self.commit("modules")
        self.write_json(
            branding.COLOURS_FILE,
            {
                "schema": 1,
                "literals": [
                    {"file": ".gitmodules", "old": "example.invalid", "new": "other.invalid", "count": 1},
                ],
            },
        )
        self.commit("tables")
        code, _ = self.apply(DEV)
        self.assertEqual(read(self.root, ".gitmodules"), modules.encode("utf-8"), code)
        self.assertNotEqual(code, 0)


class TextPatchPathTest(unittest.TestCase):
    """A text patch writes only to a file of the tree, under its on-disk
    spelling."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root = self.base / "repo"
        self.root.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    @unittest.skipUnless(can_symlink(), "symlinks unavailable on this host")
    def test_symlink_does_not_escape_the_tree(self) -> None:
        """A patched path that is a symlink to a file outside the repository
        leaves that file untouched."""
        outside = self.base / "outside.txt"
        outside.write_text("OrcaSlicer\n")
        (self.root / "link.txt").symlink_to(outside)
        try:
            textpatch.apply(self.root, [textpatch.Patch("link.txt", "OrcaSlicer", "CosmoSlice", 1, "r")])
        except branding.BrandingError:
            pass
        self.assertEqual(outside.read_text(), "OrcaSlicer\n")

    def test_case_only_path_difference_is_refused(self) -> None:
        """Row file `src/file.txt`, tree file `src/File.txt`: the row is
        refused on a case-insensitive disk too, as Linux refuses it, so a row
        must match the tracked spelling on every OS."""
        write(self.root, "src/File.txt", "OrcaSlicer\n")
        if not case_insensitive(self.root / "src"):
            self.skipTest("case-sensitive file system: the row is already refused")
        with self.assertRaises(branding.BrandingError):
            textpatch.apply(self.root, [textpatch.Patch("src/file.txt", "OrcaSlicer", "CosmoSlice", 1, "r")])


class OverlaySymlinkTest(TreeCase):
    @unittest.skipUnless(can_symlink(), "symlinks unavailable on this host")
    def test_symlinked_src_is_an_error_everywhere(self) -> None:
        """A src committed as a symlink is checked out as a text file holding
        the target path on Windows and followed on macOS and Linux, so its
        content differs by OS. G6 refuses it on every build kind and apply
        writes nothing."""
        target = self.root / "elsewhere.svg"
        target.write_text(read(self.root, "resources/images/apple.svg").decode("utf-8").replace("#009688", "#8000FF"))
        link = self.root.joinpath(*f"{branding.OVERLAY_DIR}/resources/images/apple.svg".split("/"))
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)
        self.set_row("resources/images/apple.svg", "overlay/resources/images/apple.svg")
        for env in ({}, RELEASE):
            with self.subTest(env=env):
                found = [f for f in self.findings("pre", env=env) if f.level == "error" and f.guard == "G6"]
                self.assertTrue(any("is a symlink" in f.message for f in found), "no error for a symlinked src")
                before = read(self.root, "resources/images/apple.svg")
                self.assertEqual(self.apply(env=env)[0], 1)
                self.assertEqual(read(self.root, "resources/images/apple.svg"), before)


class OverlayDestSafetyTest(TreeCase):
    """The overlay writes `dest` under the same rules as a text patch: never
    through a symlink leaving the tree, never under a case-only spelling."""

    @unittest.skipUnless(can_symlink(), "symlinks unavailable on this host")
    def test_a_dest_symlink_leaving_the_tree_is_not_written_through(self) -> None:
        outside_dir = tempfile.TemporaryDirectory()
        self.addCleanup(outside_dir.cleanup)
        outside = Path(outside_dir.name) / "victim.svg"
        outside.write_bytes(b"outside\n")
        link = self.root / "resources" / "images" / "linked.svg"
        link.symlink_to(outside)
        self.add_image("resources/images/linked.svg", svg("#8000FF"))
        self.apply()
        self.assertEqual(outside.read_bytes(), b"outside\n")

    def test_a_case_only_dest_spelling_writes_nothing_on_any_os(self) -> None:
        """A row for `resources/images/Grey.svg` when the tree holds
        `grey.svg` (no row names it, so G6's case check between rows does not
        apply): the dest does not exist on Linux and is skipped, and a
        case-insensitive disk skips it too, so the tables brand the same files
        on every OS."""
        if not case_insensitive(self.root):
            self.skipTest("needs a case-insensitive disk to show the write")
        before = read(self.root, "resources/images/grey.svg")
        self.add_image("resources/images/Grey.svg", svg("#8000FF"))
        self.apply()
        self.assertEqual(read(self.root, "resources/images/grey.svg"), before)


class ManifestCaseTest(TreeCase):
    def test_case_only_duplicate_rows_are_invalid(self) -> None:
        """Two rows whose paths differ only by case name one file on macOS
        and Windows: validate rejects them like an exact duplicate."""
        rows = manifest.load(self.root).groups["icons-a-m"]
        apple = next(row for row in rows if row["dest"] == "resources/images/apple.svg")
        rows.append(dict(apple, dest="resources/images/Apple.svg"))
        manifest.save(self.root, manifest.load(self.root).__class__({**manifest.load(self.root).groups, "icons-a-m": rows}))
        problems = manifest.validate(self.root)
        self.assertTrue(any("Apple.svg" in problem for problem in problems), problems)


@unittest.skipUnless(can_symlink(), "symlinks unavailable on this host")
class ScopeThroughSymlinkTest(TreeCase):
    """The colour scope walk never goes through a symlink, even when the
    scope's literal folder or file is one: a committed symlink `meta -> .git`
    with a scope `meta/*` reads no `.git` file, and a scope reaching outside
    the repository through a link reads nothing, so G5 never reports colours
    found outside the tree."""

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


class LiteralScopeSpellingTest(TreeCase):
    """A literal scope path is read only under its on-disk spelling, in case
    and in Unicode normalisation, so the scan reads the same files on every
    OS and a file matched by a glob and a miscased literal is listed once,
    under its real name (the name its `allow_residue` rows use)."""

    def test_a_literal_scope_with_another_case_reads_nothing(self) -> None:
        write(self.root, "brand/teal.svg", svg("#009688"))
        for scope in ("brand/Teal.svg", "Brand/teal.svg"):
            with self.subTest(scope=scope):
                self.assertEqual(guards.scope_files(self.root, [scope]), [])

    def test_a_file_matched_by_a_glob_and_a_miscased_literal_is_listed_once(self) -> None:
        write(self.root, "brand/teal.svg", svg("#009688"))
        self.assertEqual(guards.scope_files(self.root, ["brand/*.svg", "brand/TEAL.svg"]), ["brand/teal.svg"])

    def test_a_literal_scope_in_another_unicode_form_reads_nothing(self) -> None:
        name = unicodedata.normalize("NFD", "café.svg")
        write(self.root, f"brand/{name}", svg("#009688"))
        scope = "brand/" + unicodedata.normalize("NFC", name)
        self.assertEqual(guards.scope_files(self.root, [scope]), [])


if __name__ == "__main__":
    unittest.main()
