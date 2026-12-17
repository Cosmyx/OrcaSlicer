"""Tests of the Cosmyx data folder and installer identity (cosmyx-src/data-folder/).

The CPack overrides of installer.cmake, the legacy-install removal snippet
remove_legacy_install.nsh, and the one-line hooks in Orca's files that move the
user data folder under a Cosmyx folder.

A Cosmyx build keeps its user data in <config folder>/Cosmyx/OrcaSlicer
(%APPDATA%, ~/Library/Application Support, $XDG_CONFIG_HOME), so it lives
side by side with an upstream install without sharing presets, sign-in or
plugins; the folder name stays SLIC3R_APP_KEY, only the Cosmyx parent is
added. A portable data_dir folder and --datadir still override it, as
upstream. wxWidgets' GetUserDataDir() moves for every caller too (on Linux
~/.Cosmyx/OrcaSlicer, used only by the login token fallback file).

The cloud session (the refresh token wxSecretStore keeps in the macOS
keychain, the Windows Credential Manager or libsecret) is saved under the
service CosmoSlice/Auth instead of upstream's OrcaSlicer/Auth, so a Cosmyx
build and an installed OrcaSlicer no longer overwrite each other's sign-in and
macOS no longer asks for keychain access. The old entry is left in place and
no longer read: a user already signed in signs in once more.

Fresh start: nothing is copied from the un-nested OrcaSlicer folder, and the
hook in migrate_flatpak_legacy_datadir() returns before upstream copies the
data of its legacy Flatpak id. check_old_linux_datadir() needs no hook: its
result does not depend on the default path.

The data folder is set by one-line hand edits (GUI_App.cpp init_app_config()
and migrate_flatpak_legacy_datadir(), utils.cpp default_data_dir(), the
upstream test in test_utils.cpp, the installer.cmake include in
CMakeLists.txt, SECRET_STORE_SERVICE in OrcaCloudServiceAgent.cpp), not by a
build step: a build step would hide a conflict with
the next Orca tag behind a "row not found" at build time, where a hand edit
shows it in the merge. The SetAppDisplayName line below the GUI_App.cpp hook
is left untouched because the rename step patches that exact line. These
tests pin every hook line, its place, and that all name the same vendor
folder. The rename step leaves the secret store line alone (it rewrites
only the literals of its table, and OrcaSlicer/Auth is not one).

Still shared with upstream: the file association ProgID, the Linux
single-instance D-Bus names, the macOS bundle id and the Flatpak app id (the
Cosmyx folder keeps the data apart inside its sandbox).
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
PACKAGING = HERE / "installer.cmake"
LEGACY_NSH = HERE / "remove_legacy_install.nsh"
LEGACY_NSH_BLOB = ":cosmyx-src/data-folder/remove_legacy_install.nsh"

UPSTREAM_REGISTRY_KEY = "OrcaSlicer"
UPSTREAM_VENDOR = "SoftFever"


def cmake_unquote(raw: str) -> str:
    """Value of a quoted CMake argument, escapes resolved once (as CMake parses it)."""
    return re.sub(r"\\(.)", r"\1", raw)


def top_level_sets(text: str) -> dict[str, str]:
    """Values of the unconditional and guarded set(VAR "value") calls of a CMake file."""
    values = {}
    for match in re.finditer(r'^\s*set\s*\(\s*(CPACK_[A-Z_]+)\s+"((?:[^"\\]|\\.)*)"\s*\)', text, flags=re.MULTILINE):
        values.setdefault(match.group(1), cmake_unquote(match.group(2)))
    return values


class PackagingValuesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = PACKAGING.read_text(encoding="utf-8")
        self.values = top_level_sets(self.text)

    def test_vendor_is_cosmyx(self) -> None:
        self.assertEqual(self.values["CPACK_PACKAGE_VENDOR"], "Cosmyx")

    def test_install_directory_is_nested_under_cosmyx(self) -> None:
        # Parsed twice: once by CMake here, once more from CPackConfig.cmake.
        once = self.values["CPACK_PACKAGE_INSTALL_DIRECTORY"]
        self.assertEqual(cmake_unquote(once), "Cosmyx\\CosmoSlice")

    def test_registry_key_never_matches_upstream(self) -> None:
        key = self.values["CPACK_PACKAGE_INSTALL_REGISTRY_KEY"]
        self.assertEqual(key, "Cosmyx CosmoSlice")
        self.assertNotEqual(key, UPSTREAM_REGISTRY_KEY)

    def test_display_and_package_names(self) -> None:
        for name in ("CPACK_NSIS_DISPLAY_NAME", "CPACK_NSIS_PACKAGE_NAME"):
            with self.subTest(name=name):
                self.assertEqual(self.values[name], "CosmoSlice")
                # Guarded, so a value set earlier (product-name branding) is kept.
                self.assertRegex(self.text, rf"if \(NOT DEFINED {name}\)\n\s+set\({name} ")

    def test_preinstall_commands_are_appended(self) -> None:
        self.assertIn('string(APPEND CPACK_NSIS_EXTRA_PREINSTALL_COMMANDS "\\n${_cosmyx_legacy_include}")', self.text)
        # The only plain set() of the variable is the branch where it was empty.
        sets = re.findall(r"^\s*set\(CPACK_NSIS_EXTRA_PREINSTALL_COMMANDS\b", self.text, flags=re.MULTILINE)
        self.assertEqual(len(sets), 1)
        self.assertRegex(self.text, r"if \(CPACK_NSIS_EXTRA_PREINSTALL_COMMANDS\)\n\s+string\(APPEND")


@unittest.skipIf(shutil.which("cmake") is None, "cmake is not installed")
class PackagingScriptModeTests(unittest.TestCase):
    """Runs installer.cmake with cmake -P, as a Windows configure would see it."""

    def run_packaging(self, preinstall: str | None) -> dict[str, str]:
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "probe.cmake"
            lines = ["set(WIN32 1)"]
            if preinstall is not None:
                lines.append(f'set(CPACK_NSIS_EXTRA_PREINSTALL_COMMANDS "{preinstall}")')
            lines.append(f'include("{PACKAGING.as_posix()}")')
            for name in ("CPACK_PACKAGE_VENDOR", "CPACK_PACKAGE_INSTALL_REGISTRY_KEY",
                         "CPACK_NSIS_EXTRA_PREINSTALL_COMMANDS"):
                lines.append(f'message("{name}=<${{{name}}}>")')
            script.write_text("\n".join(lines) + "\n", encoding="utf-8")
            result = subprocess.run(["cmake", "-P", str(script)], capture_output=True, text=True, check=True)
        return dict(re.findall(r"^(CPACK_[A-Z_]+)=<(.*?)>$", result.stderr, flags=re.MULTILINE | re.DOTALL))

    def test_signing_include_is_kept_first(self) -> None:
        values = self.run_packaging('!include \\\\\\"sign_windows.nsh\\\\\\"')
        lines = values["CPACK_NSIS_EXTRA_PREINSTALL_COMMANDS"].split("\n")
        self.assertEqual(lines[0], '!include \\"sign_windows.nsh\\"')
        self.assertEqual(len(lines), 2)
        self.assertIn("remove_legacy_install.nsh", lines[1])

    def test_without_signing_only_the_legacy_include(self) -> None:
        values = self.run_packaging(None)
        commands = values["CPACK_NSIS_EXTRA_PREINSTALL_COMMANDS"]
        self.assertTrue(commands.startswith('!include \\"'))
        self.assertTrue(commands.endswith('remove_legacy_install.nsh\\"'))
        self.assertEqual(values["CPACK_PACKAGE_VENDOR"], "Cosmyx")


class LegacyRemovalSnippetTests(unittest.TestCase):
    def setUp(self) -> None:
        # The macro checks read the checkout NSIS includes, which is CRLF on a
        # Windows checkout (core.autocrlf): parse it as LF text. The LF check
        # reads the committed blob, which is what the repository carries.
        self.raw = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "cat-file", "blob", LEGACY_NSH_BLOB],
            capture_output=True, check=True,
        ).stdout
        self.text = LEGACY_NSH.read_bytes().decode("utf-8").replace("\r\n", "\n")
        self.calls = re.findall(r'^!insertmacro CosmyxRemoveLegacyInstall (\S+) "([^"]+)" (\S+)$',
                                self.text, flags=re.MULTILINE)
        body = re.search(r"^!macro CosmyxRemoveLegacyInstall .*?^!macroend$", self.text,
                         flags=re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(body)
        self.macro = [line.strip() for line in body.group(0).splitlines()]

    def test_file_is_lf(self) -> None:
        self.assertNotIn(b"\r", self.raw)

    def test_publisher_matches_the_package_vendor(self) -> None:
        vendor = top_level_sets(PACKAGING.read_text(encoding="utf-8"))["CPACK_PACKAGE_VENDOR"]
        self.assertIn(f'!define COSMYX_LEGACY_PUBLISHER "{vendor}"', self.text)
        self.assertNotEqual(vendor, UPSTREAM_VENDOR)

    def test_never_targets_upstream_or_current_key(self) -> None:
        current = top_level_sets(PACKAGING.read_text(encoding="utf-8"))["CPACK_PACKAGE_INSTALL_REGISTRY_KEY"]
        self.assertTrue(self.calls)
        for hive, key, _ in self.calls:
            with self.subTest(key=key, hive=hive):
                self.assertIn(hive, ("HKLM", "HKCU"))
                self.assertNotEqual(key.lower(), UPSTREAM_REGISTRY_KEY.lower())
                self.assertNotEqual(key, current)
                self.assertTrue(key.startswith("Cosmyx "))

    def test_call_ids_are_unique(self) -> None:
        ids = [call_id for _, _, call_id in self.calls]
        self.assertEqual(len(ids), len(set(ids)))

    def test_publisher_check_guards_the_uninstaller(self) -> None:
        # The first test of the macro reads Publisher and skips unless it is exactly the
        # Cosmyx publisher; nothing runs or is deleted before that.
        read = self.macro.index('ReadRegStr $0 ${HIVE} "${COSMYX_UNINSTALL_ROOT}\\${KEY}" "Publisher"')
        check = self.macro.index('StrCmp $0 "${COSMYX_LEGACY_PUBLISHER}" 0 cosmyx_legacy_skip_${ID}')
        self.assertEqual(check, read + 1)
        destructive = [i for i, line in enumerate(self.macro)
                       if line.split(" ")[0] in ("ExecWait", "Exec", "Delete", "RMDir", "DeleteRegKey", "ExecShell")]
        self.assertTrue(destructive)
        self.assertGreater(min(destructive), check)
        self.assertNotIn("DeleteRegKey", " ".join(self.macro))
        self.assertFalse(any(line.startswith("RMDir /r") for line in self.macro))

    def test_skip_label_is_after_every_destructive_step(self) -> None:
        label = self.macro.index("cosmyx_legacy_skip_${ID}:")
        last = max(i for i, line in enumerate(self.macro) if line.split(" ")[0] in ("ExecWait", "Delete", "RMDir"))
        self.assertGreater(label, last)


GUI_APP = "src/slic3r/GUI/GUI_App.cpp"
VENDOR_HOOK = ('    SetVendorName("Cosmyx"); wxStandardPaths::Get().UseAppInfo(wxStandardPaths::AppInfo_VendorName'
               ' | wxStandardPaths::AppInfo_AppName); // Cosmyx: user data under a Cosmyx folder')
FLATPAK_HOOK = "    return; // Cosmyx: start fresh, never copy upstream's legacy Flatpak data in"
LINUX_HOOK = '    return xdg_config_dir("Cosmyx/" SLIC3R_APP_KEY); // Cosmyx: user data under a Cosmyx folder'
TEST_HOOK = '    CHECK(Slic3r::default_data_dir() == "/tmp/xdg-test/Cosmyx/" SLIC3R_APP_KEY); // Cosmyx'
CLOUD_AGENT = "src/slic3r/Utils/OrcaCloudServiceAgent.cpp"
SECRET_STORE_HOOK = ('constexpr const char* SECRET_STORE_SERVICE = "CosmoSlice/Auth";'
                     ' // Cosmyx: own keychain entry, apart from an installed OrcaSlicer')


def lines_of(relative: str) -> list[str]:
    return (REPO_ROOT / relative).read_bytes().decode("utf-8").replace("\r\n", "\n").split("\n")


class HookTests(unittest.TestCase):
    def test_cmake_hook_is_right_before_include_cpack(self) -> None:
        lines = lines_of("CMakeLists.txt")
        hook = "include(${CMAKE_SOURCE_DIR}/cosmyx-src/data-folder/installer.cmake) # Cosmyx"
        self.assertEqual(lines.count(hook), 1)
        index = lines.index(hook)
        self.assertEqual(lines[index + 1], "include(CPack)")
        # Upstream's values are all set before the hook, so the overrides win.
        for name in ("CPACK_PACKAGE_VENDOR", "CPACK_PACKAGE_INSTALL_DIRECTORY",
                     "CPACK_PACKAGE_INSTALL_REGISTRY_KEY", "CPACK_NSIS_EXTRA_PREINSTALL_COMMANDS"):
            with self.subTest(name=name):
                positions = [i for i, line in enumerate(lines) if re.match(rf"\s*set\s*\({name}\b", line)]
                self.assertTrue(positions)
                self.assertLess(max(positions), index)

    def test_every_hook_is_present_once(self) -> None:
        for relative, hook in ((GUI_APP, VENDOR_HOOK), (GUI_APP, FLATPAK_HOOK),
                               ("src/libslic3r/utils.cpp", LINUX_HOOK),
                               ("tests/libslic3r/test_utils.cpp", TEST_HOOK)):
            with self.subTest(path=relative, hook=hook):
                self.assertEqual(lines_of(relative).count(hook), 1)

    def test_vendor_follows_set_app_name(self) -> None:
        # Before anything asks wxStandardPaths for a folder: the next lines are
        # upstream's comments and then the data folder lookup.
        lines = lines_of(GUI_APP)
        index = lines.index(VENDOR_HOOK)
        self.assertEqual(lines[index - 1], "    SetAppName(SLIC3R_APP_KEY);")
        self.assertLess(index, next(i for i, line in enumerate(lines) if "GetUserDataDir()" in line
                                    and not line.lstrip().startswith("//")))

    def test_flatpak_migration_returns_right_after_the_flatpak_check(self) -> None:
        lines = lines_of(GUI_APP)
        index = lines.index(FLATPAK_HOOK)
        self.assertEqual(lines[index - 1], "        return; // Not running as a Flatpak, nothing to migrate.")
        self.assertEqual(lines[index - 4], "static void migrate_flatpak_legacy_datadir(const boost::filesystem::path &data_dir_path)")
        # Nothing is copied: the copy call sits after the early return.
        copy = next(i for i, line in enumerate(lines) if "copy_directory_recursively(legacy_data_dir" in line)
        self.assertLess(index, copy)

    def test_every_os_uses_the_same_vendor_folder(self) -> None:
        vendor = re.search(r'SetVendorName\("([^"]+)"\)', VENDOR_HOOK).group(1)
        linux = re.search(r'xdg_config_dir\("([^"/]+)/"', LINUX_HOOK).group(1)
        test = re.search(r'"/tmp/xdg-test/([^"/]+)/"', TEST_HOOK).group(1)
        self.assertEqual({vendor, linux, test}, {"Cosmyx"})
        # The publisher of the installer is the same name.
        self.assertEqual(top_level_sets(PACKAGING.read_text(encoding="utf-8"))["CPACK_PACKAGE_VENDOR"], vendor)

    def test_cloud_session_has_its_own_secret_store_entry(self) -> None:
        # One definition only, the Cosmyx one: upstream's "OrcaSlicer/Auth" is gone.
        lines = lines_of(CLOUD_AGENT)
        self.assertEqual(lines.count(SECRET_STORE_HOOK), 1)
        definitions = [line for line in lines if re.match(r"\s*constexpr\s+const\s+char\s*\*\s*SECRET_STORE_SERVICE\b", line)]
        self.assertEqual(definitions, [SECRET_STORE_HOOK])
        self.assertNotIn('"OrcaSlicer/Auth"', "\n".join(lines))
        # The account name is upstream's, only the service moves.
        index = lines.index(SECRET_STORE_HOOK)
        self.assertEqual(lines[index + 1], 'constexpr const char* SECRET_STORE_USER    = "orca_refresh_token";')

    def test_app_key_stays_upstream(self) -> None:
        # The data folder under Cosmyx keeps the upstream name (and OrcaSlicer.conf).
        self.assertIn('set(SLIC3R_APP_KEY "OrcaSlicer")', (REPO_ROOT / "version.inc").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
