"""Breaker tests, round 5, of the branding engine as the CI runs it end to
end: the GitHub annotations of `apply --ci`, the overlay's image writes, the
text rows of chained stages, the state file read by `revert` and `apply`.

Each test reproduces a hole found while attacking the engine; it fails until
the engine is fixed.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from branding_fixture import DEV, TreeCase, apply_module, branding, cli, manifest, read, svg, without_brand_env, write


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


class WarningPlugin:
    """A colours plugin whose pre guard returns one warning with `path` and
    `message`, and whose stage writes nothing."""

    def __init__(self, path: str, message: str):
        self.path, self.message = path, message

    def apply(self, ctx, backup) -> dict:
        return {}

    def guards(self, ctx, phase: str) -> list:
        if phase != "pre":
            return []
        return [branding.Finding("G5", "warning", self.path, self.message)]


class CiAnnotationEscapingTest(TreeCase):
    """`apply --ci` prints `::warning file=<path>::<message>` with the path
    and the message as they are. GitHub's workflow commands need the data
    escaped (`%` as %25, CR as %0D, LF as %0A) and a property value also `:`
    as %3A and `,` as %2C. Unescaped, a multi-line message (git's own errors
    are: the "dubious ownership" refusal G7 reports spans several lines) is
    cut at its first line, and each later line is read by the runner as a
    log line or, when it starts with `::`, as a workflow command of its own.
    A path holding a comma or `::` is split into wrong properties."""

    def ci_lines(self, path: str, message: str) -> list:
        self.write_json(branding.COLOURS_FILE, {"schema": 1})
        lines = []
        plugins = {"colours": [WarningPlugin(path, message)], "product_name": []}
        apply_module.apply(self.root, ci=True, env=DEV, out=lines.append, plugins=plugins)
        return lines

    def test_a_multi_line_message_stays_one_annotation(self) -> None:
        lines = self.ci_lines("src/a.cpp", "first line\n::error::injected")
        self.assertNotIn("::error::injected", lines)
        self.assertTrue(any(line.startswith("::warning") and "first line%0A::error::injected" in line for line in lines), lines)

    def test_a_percent_in_the_message_is_escaped(self) -> None:
        lines = self.ci_lines("src/a.cpp", "100%0A done")
        self.assertTrue(any(line.startswith("::warning") and "100%250A done" in line for line in lines), lines)

    def test_a_comma_or_colons_in_the_path_are_escaped(self) -> None:
        lines = self.ci_lines("src/a,b::c.cpp", "message")
        self.assertTrue(any(line.startswith("::warning file=src/a%2Cb%3A%3Ac.cpp::") for line in lines), lines)


class OverlayDestSafetyTest(TreeCase):
    """textpatch writes through `tree_path`, which refuses a symlink that
    leaves the tree and a case-only spelling; the overlay writes `dest`
    through `repo_path` and checks neither."""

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
        """A row for `resources/images/Grey.svg` (no row names the real
        `grey.svg`, so G6's case check between rows does not see it): on
        macOS and Windows the overlay opens `grey.svg` and brands it, on
        Linux the dest does not exist and is skipped. The same tables brand
        the file on two OSes and not on the third."""
        if not case_insensitive(self.root):
            self.skipTest("needs a case-insensitive disk to show the write")
        before = read(self.root, "resources/images/grey.svg")
        self.add_image("resources/images/Grey.svg", svg("#8000FF"))
        self.apply()
        self.assertEqual(read(self.root, "resources/images/grey.svg"), before)


class PortableNamesTest(TreeCase):
    """`check_relative` refuses absolute paths, backslashes and `..`, but
    accepts names no Windows checkout can hold (`:`, `*`, `?`, `"`, `<`,
    `>`, `|`, control characters, reserved device names, a trailing dot or
    space). A `src` named so validates on macOS and Linux, then the Windows
    build cannot check the table's image out, or (`a.svg:x`) writes an NTFS
    alternate stream instead of the file. G6 must refuse such a row on
    every OS."""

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


class ChainedStageRowTest(TreeCase):
    """The pre-guards triage the text rows on the unbranded tree, but a row
    is applied after the earlier stages wrote their files. When the overlay
    has replaced the file a colour literal names, the row no longer finds
    its text: `textpatch.apply` drops it silently. The build reports
    `applied` with no finding at all, and the row the tables ask for is not
    in the shipped tree."""

    use_git = True

    def test_a_row_the_overlay_made_stale_is_reported(self) -> None:
        self.add_image("resources/images/apple.svg", svg("#8000FF"))
        self.write_json(
            branding.COLOURS_FILE,
            {
                "schema": 1,
                "literals": [
                    {"file": "resources/images/apple.svg", "old": "#009688", "new": "#8000FF", "count": 1, "reason": "x"}
                ],
            },
        )
        self.commit("tables")
        code, _ = self.apply()
        report = json.loads(read(self.root, branding.REPORT_FILE))
        named = [f for f in report["findings"] if f["path"] == "resources/images/apple.svg" and f["level"] != "info"]
        self.assertTrue(code != 0 or named, report["findings"])


class MalformedStateTest(TreeCase):
    """A state file that is valid JSON but not the engine's shape (a list, a
    `files` that is not an object, an entry that is not an object) crashes
    `revert` and `apply` with an AttributeError traceback. The command line
    catches only BrandingError and OSError, so the exit code is Python's 1,
    which the CLI documents as a guard failure, instead of 2 with a message
    naming the state file."""

    def run_cli(self, *args: str) -> int:
        lines = []
        with without_brand_env():
            code = cli.main(["--root", str(self.root), *args], out=lines.append)
        return code

    def write_state(self, data) -> None:
        write(self.root, f"{branding.STATE_DIR}/state.json", json.dumps(data))

    def test_a_list_state_is_a_usage_error_on_revert(self) -> None:
        self.write_state([])
        self.assertEqual(self.run_cli("revert"), 2)

    def test_a_list_of_files_is_a_usage_error_on_apply(self) -> None:
        self.write_state({"schema": 1, "files": []})
        self.assertEqual(self.run_cli("apply"), 2)

    def test_an_entry_that_is_not_an_object_is_a_usage_error(self) -> None:
        self.write_state({"schema": 1, "files": {"README.md": True}})
        self.assertEqual(self.run_cli("revert"), 2)


if __name__ == "__main__":
    unittest.main()
