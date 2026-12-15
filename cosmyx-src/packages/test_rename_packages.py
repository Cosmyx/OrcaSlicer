"""Tests of the package names step (cosmyx-src/packages/rename_packages.py).

The table, a run on a copy of the real files after the rename step's patch
rows (key lines, kept names, idempotence, PKG for the workflow), the guards,
the step list and the workflow wiring.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "cosmyx-src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import rename_packages as packages  # noqa: E402
from rename import apply_patches, tables  # noqa: E402

TABLE = REPO / packages.TABLE
WORKFLOW = REPO / ".github/workflows/build_orca.yml"


def rows(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["rows"]


def inputs() -> set[str]:
    files = {row["file"] for row in rows(TABLE)} | {relative for relative, _ in packages.KEPT}
    files |= {"src/dev-utils/platform/unix/build_linux_image.sh.in", packages.TABLE}
    return files


def copy_tree(root: Path, with_rename: bool = True) -> None:
    """The files the two steps read, from this checkout; then the rename
    step's patch rows, as ci.py runs them first."""
    for relative in sorted(inputs()):
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / relative, root / relative)
    if with_rename:
        rename_rows = [row for row in rows(REPO / "cosmyx-src/rename/patches.json") if (root / row["file"]).is_file()]
        apply_patches(root, rename_rows, [])


def main(*args: str) -> int:
    """The step's exit code, its output kept out of the test log."""
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return packages.main(list(args))


def text(root: Path, relative: str) -> str:
    return (root / relative).read_bytes().decode("utf-8")


def edit(root: Path, relative: str, old: str, new: str) -> None:
    body = text(root, relative)
    assert old in body, (relative, old)
    (root / relative).write_bytes(body.replace(old, new).encode("utf-8"))


class TableTest(unittest.TestCase):
    def test_rows_are_valid_patch_rows(self) -> None:
        loaded = packages.load_rows(REPO)
        self.assertEqual(len(loaded), len(rows(TABLE)))
        for row in loaded:
            with self.subTest(old=row["old"][:40]):
                self.assertTrue((REPO / row["file"]).is_file(), row["file"])
                self.assertNotIn(row["old"], row["new"])

    def test_malformed_table_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / packages.TABLE).parent.mkdir(parents=True)
            (root / packages.TABLE).write_text('{"schema": 2, "rows": []}', encoding="utf-8")
            self.assertEqual(main("--root", tmp), 1)


class UpstreamTreeTest(unittest.TestCase):
    """Without the steps, the guards pass and the packages are OrcaSlicer."""

    def test_untouched_tree_is_consistent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            copy_tree(Path(tmp), with_rename=False)
            self.assertEqual(packages.check(Path(tmp)), ("OrcaSlicer", []))

    def test_rename_alone_keeps_the_packages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            copy_tree(Path(tmp))
            self.assertEqual(packages.check(Path(tmp)), ("OrcaSlicer", []))

    def test_step_fails_without_the_rename_step_first(self) -> None:
        # The shortcut row reads the label the rename step wrote.
        with tempfile.TemporaryDirectory() as tmp:
            copy_tree(Path(tmp), with_rename=False)
            self.assertEqual(main("--root", tmp), 1)


class RealTreeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name)
        copy_tree(cls.root)
        cls.env = cls.root / "github_env"
        cls.code = main("--root", str(cls.root), "--github-env", str(cls.env))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def t(self, relative: str) -> str:
        return text(self.root, relative)

    def test_runs_and_names_cosmoslice(self) -> None:
        self.assertEqual(self.code, 0)
        self.assertEqual(packages.check(self.root), ("CosmoSlice", []))
        self.assertEqual(self.env.read_bytes(), b"PKG=CosmoSlice\n")

    def test_windows_names(self) -> None:
        self.assertIn('OUTPUT_NAME "CosmoSlice"\n        WIN32_EXECUTABLE', self.t("src/CMakeLists.txt"))
        cmake = self.t("CMakeLists.txt")
        self.assertIn('CPACK_PACKAGE_FILE_NAME "CosmoSlice_Windows_Installer_V${SoftFever_VERSION}"', cmake)
        self.assertIn('CPACK_PACKAGE_EXECUTABLES "CosmoSlice;CosmoSlice"', cmake)
        self.assertIn('CPACK_CREATE_DESKTOP_LINKS "CosmoSlice"', cmake)
        self.assertIn('"OriginalFilename", "CosmoSlice.exe"', self.t("src/dev-utils/platform/msw/OrcaSlicer.rc.in"))
        manifest = self.t("scripts/msix/AppxManifest.xml")
        self.assertIn('Executable="CosmoSlice.exe"', manifest)
        self.assertIn('Alias="cosmoslice.exe"', manifest)
        self.assertNotIn("orca-slicer.exe", self.t("src/slic3r/Utils/Process.cpp"))

    def test_macos_and_linux_names(self) -> None:
        mac = self.t("build_release_macos.sh")
        self.assertNotIn("./OrcaSlicer.app", mac)
        self.assertIn('cp -pR "../src$BUILD_DIR_CONFIG_SUBDIR/OrcaSlicer.app" ./CosmoSlice.app', mac)
        self.assertIn('UNIVERSAL_APP="$PROJECT_BUILD_DIR/OrcaSlicer/CosmoSlice.app"', mac)
        appimage = self.t("src/dev-utils/platform/unix/build_appimage.sh.in")
        self.assertIn('APP_IMAGE="CosmoSlice_Linux_V@SoftFever_VERSION@.AppImage"', appimage)
        self.assertIn("\nName=CosmoSlice\n", appimage)

    def test_kept_names(self) -> None:
        for relative, kept in packages.KEPT:
            with self.subTest(kept=kept):
                self.assertIn(kept, self.t(relative))
        self.assertIn('CPACK_PACKAGE_INSTALL_REGISTRY_KEY "OrcaSlicer"', self.t("CMakeLists.txt"))

    def test_second_run_changes_nothing(self) -> None:
        before = {relative: self.t(relative) for relative in inputs()}
        self.assertEqual(packages.apply(self.root), (0, []))
        self.assertEqual({relative: self.t(relative) for relative in inputs()}, before)


class GuardTest(unittest.TestCase):
    """Each guard fails on a renamed tree broken in one place."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        copy_tree(self.root)
        self.assertEqual(main("--root", str(self.root)), 0)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def assertFails(self, needle: str) -> None:
        product, problems = packages.check(self.root)
        self.assertTrue(any(needle in line for line in problems), problems)
        self.assertEqual(main("--root", str(self.root), "--check"), 1)

    def test_appimage_launcher_and_its_file(self) -> None:
        edit(self.root, "src/dev-utils/platform/unix/build_appimage.sh.in", "\nName=CosmoSlice\n", "\nName=Other\n")
        self.assertFails("AppImage launcher is 'Other'")

    def test_appimage_move(self) -> None:
        edit(self.root, "src/dev-utils/platform/unix/build_linux_image.sh.in",
             'package_appimage/"CosmoSlice_Linux_V', 'package_appimage/"@SLIC3R_APP_KEY@_Linux_V')  # fmt: skip
        self.assertFails("build_linux_image.sh.in moves")

    def test_windows_executable_everywhere(self) -> None:
        edit(self.root, "scripts/msix/AppxManifest.xml", 'Executable="CosmoSlice.exe"', 'Executable="orca-slicer.exe"')
        self.assertFails("AppxManifest.xml: names 'orca-slicer.exe'")

    def test_network_library_name_length(self) -> None:
        edit(self.root, "src/slic3r/Utils/BBLNetworkPlugin.cpp", "size() - 15)", "size() - 16)")
        self.assertFails("BBLNetworkPlugin.cpp: name lengths")

    def test_new_instance_executable(self) -> None:
        edit(self.root, "src/slic3r/Utils/Process.cpp",
             "wxFileName(wxStandardPaths::Get().GetExecutablePath()).GetFullName()", '"orca-slicer.exe"')  # fmt: skip
        self.assertFails("Process.cpp starts 'orca-slicer.exe'")

    def test_macos_bundle_has_one_name(self) -> None:
        edit(self.root, "build_release_macos.sh", 'UNIVERSAL_APP="$PROJECT_BUILD_DIR/OrcaSlicer/CosmoSlice.app"',
             'UNIVERSAL_APP="$PROJECT_BUILD_DIR/OrcaSlicer/OrcaSlicer.app"')  # fmt: skip
        self.assertFails("the bundle has several names")

    def test_package_names_agree(self) -> None:
        edit(self.root, "CMakeLists.txt", '"CosmoSlice_Windows_Installer_V', '"OrcaSlicer_Windows_Installer_V')
        self.assertFails("package names disagree")

    def test_kept_names_stay(self) -> None:
        edit(self.root, "src/dev-utils/platform/osx/Info.plist.in", "<string>com.orcaslicer.OrcaSlicer</string>",
             "<string>com.cosmyx.CosmoSlice</string>")  # fmt: skip
        self.assertFails("must keep '<string>com.orcaslicer.OrcaSlicer</string>'")

    def test_stale_row_fails_the_step(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            copy_tree(Path(tmp))
            edit(Path(tmp), "CMakeLists.txt", 'set(CPACK_CREATE_DESKTOP_LINKS "orca-slicer")', "")
            self.assertEqual(main("--root", tmp), 1)


class WiringTest(unittest.TestCase):
    def test_runs_after_the_rename_step(self) -> None:
        sys.path.insert(0, str(REPO))
        import ci

        steps = ci.parse_steps((REPO / "cosmyx_steps.py").read_text(encoding="utf-8"))
        self.assertIn("cosmyx-src/packages/rename_packages.py", steps)
        self.assertLess(steps.index("cosmyx-src/rename/rename_to_cosmoslice.py"),
                        steps.index("cosmyx-src/packages/rename_packages.py"))  # fmt: skip

    def test_workflow_reads_pkg_right_after_the_steps(self) -> None:
        workflow = WORKFLOW.read_text(encoding="utf-8")
        steps = workflow.index("- name: Run the Cosmyx steps")
        name = workflow.index("rename_packages.py --check --github-env")
        self.assertLess(steps, name)
        self.assertNotIn("- name:", workflow[steps + 10 : workflow.rindex("- name:", 0, name)])

    def test_workflow_uploads_the_names_the_build_writes(self) -> None:
        # Only the nightly asset names of Orca's own deploy steps keep the
        # upstream prefix; every file and artifact the build makes follows PKG.
        package = re.compile(r"OrcaSlicer(?:_Mac_|_Windows_|_Linux_|-Linux-|/OrcaSlicer\.app|_dmg)")
        for path in (WORKFLOW, REPO / ".github/workflows/build_all.yml"):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if package.search(line) and "profile_validator" not in line:
                    with self.subTest(file=path.name, line=number):
                        self.assertRegex(line.strip(), r"^asset_name: ", line)

    def test_workflows_parse(self) -> None:
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML is not installed")
        for name in ("build_orca.yml", "build_all.yml", "parity_nightly.yml"):
            with self.subTest(workflow=name):
                self.assertIsInstance(yaml.safe_load((REPO / ".github/workflows" / name).read_text("utf-8")), dict)


if __name__ == "__main__":
    unittest.main()
