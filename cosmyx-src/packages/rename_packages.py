"""Name every package CosmoSlice in this checkout (build step).

    python cosmyx-src/packages/rename_packages.py [--root DIR]
    python cosmyx-src/packages/rename_packages.py --check [--github-env FILE]

Run by ci.py after the rename step (cosmyx-src/rename/), on a fresh checkout,
before the build. It applies the patch rows of packages.json with the rename
step's machinery, so that the build scripts and CMake write CosmoSlice-named
files: CosmoSlice.exe, the installer, CosmoSlice.app, the AppImage. A row that
is neither found nor already applied fails the step: a package name the build
relies on would be left half renamed.

Then, and alone with --check, it runs the guards: the names each build script
hands to the next must agree (the AppImage launcher and the file made from it,
the AppImage file and its move, the Windows executable everywhere it is named,
the macOS bundle in every copy), and the names that stay OrcaSlicer must stay.
--github-env FILE appends PKG=<package name> to FILE (the workflow's
GITHUB_ENV), so the workflow uploads, signs and packs the names the build
wrote. Standard library only.

It is a feature of its own, not rename rows, because it changes what the
workflows must look for. GitHub reads the workflows before the checkout, so
no step can rename what they name: their package names are hand edits marked
`# Cosmyx` that use ${{ env.PKG }}, written right after the steps. PKG comes
from the tree, not from the repository, so the workflow always looks for the
files the build wrote. Orca's nightly asset names keep the upstream prefix
(those steps run only in Orca's repository); the Flatpak job, which runs no
step, sets PKG from the repository. Before the unsigned DMG, the workflow
seals the app ad hoc and verifies it: macOS reports an unsealed bundle as
damaged.

What stays OrcaSlicer (KEPT and the guards): the app key and everything named
after it, CPACK_PACKAGE_NAME, the Linux binary orca-slicer, OrcaSlicer.dll,
the portable folder, build/<arch>/OrcaSlicer, the profile validator and
build_win.bat, whose printed summary an upstream test asserts. Existing
installs, tools and scripts keep finding them.
"""

from __future__ import annotations

import sys

# The build commits the whole tree after the steps: leave no bytecode in it.
sys.dont_write_bytecode = True

import argparse  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
from pathlib import Path  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rename import RenameError, apply_patches, tables  # noqa: E402
from rename.files import read  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TABLE = "cosmyx-src/packages/packages.json"
UPSTREAM_KEY = "OrcaSlicer"

# Names that stay OrcaSlicer, so that installs, tools and scripts keep working:
# (file, exact text).
KEPT = [
    ("version.inc", 'set(SLIC3R_APP_KEY "OrcaSlicer")'),
    ("src/CMakeLists.txt", 'set_target_properties(OrcaSlicer PROPERTIES OUTPUT_NAME "orca-slicer")'),
    ("src/dev-utils/platform/osx/Info.plist.in", "<key>CFBundleExecutable</key>\n  <string>@SLIC3R_APP_KEY@</string>"),
    ("src/dev-utils/platform/osx/Info.plist.in", "<string>com.orcaslicer.OrcaSlicer</string>"),
    ("CMakeLists.txt", 'set (CPACK_PACKAGE_NAME "OrcaSlicer")'),
    ("CMakeLists.txt", 'set (CPACK_PACKAGE_INSTALL_REGISTRY_KEY "OrcaSlicer")'),
    ("scripts/flatpak/com.orcaslicer.OrcaSlicer.yml", "app-id: com.orcaslicer.OrcaSlicer"),
    ("scripts/msix/AppxManifest.xml", '<Application Id="OrcaSlicer"'),
]


def load_rows(root: Path) -> list[dict]:
    path = root / TABLE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RenameError(f"{TABLE}: {error}") from error
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("rows"), list):
        raise RenameError(f'{TABLE}: expected {{"schema": 1, "rows": [...]}}')
    return tables.patch_rows(data["rows"])


def apply(root: Path) -> tuple[int, list[str]]:
    """Apply the rows; (rows applied, problems). A row already applied is
    skipped, so a second run changes nothing."""
    report: list[str] = []
    applied = apply_patches(root, load_rows(root), report)
    return applied, report


def _text(root: Path, relative: str, problems: list[str]) -> str:
    path = root / relative
    if not path.is_file():
        problems.append(f"{relative}: missing")
        return ""
    return read(path)[0]


def _one(pattern: str, text: str, where: str, problems: list[str]) -> str | None:
    found = set(re.findall(pattern, text))
    if len(found) != 1:
        problems.append(f"{where}: expected one name, found {sorted(found) or 'none'}")
        return None
    return found.pop()


def check(root: Path) -> tuple[str | None, list[str]]:
    """(package name, problems) of a tree, renamed or not."""
    p: list[str] = []
    t = lambda relative: _text(root, relative, p)  # noqa: E731

    for relative, kept in KEPT:
        if kept not in t(relative):
            p.append(f"{relative}: must keep {kept!r}")

    # AppImage: appimagetool names its output after the launcher's Name=, the
    # script moves that file to APP_IMAGE, and build_linux_image.sh moves
    # APP_IMAGE out of package_appimage by name.
    appimage = t("src/dev-utils/platform/unix/build_appimage.sh.in")
    launcher = _one(r"\nName=(\S+)\n", appimage, "AppImage launcher Name=", p)
    made = _one(r"\nmv (\S+)-\$\(uname -m\)\.AppImage \$\{APP_IMAGE\}\n", appimage, "AppImage mv", p)
    if launcher and made and launcher != made:
        p.append(f"AppImage launcher is {launcher!r} but the script moves {made!r}-<arch>.AppImage")
    app_image = _one(r'\nAPP_IMAGE="([^"]+)"\n', appimage, "APP_IMAGE", p)
    linux_image = t("src/dev-utils/platform/unix/build_linux_image.sh.in")
    moved = re.findall(r'mv package_appimage/"([^"]+\.AppImage)" "([^"]+\.AppImage)"', linux_image)
    if app_image and moved != [(app_image, app_image)]:
        p.append(f"build_linux_image.sh.in moves {moved} but the AppImage is {app_image!r}")

    # Windows executable, named in CMake and found by name at run time.
    exe_name = _one(r'OUTPUT_NAME "([^"]+)"\n\s+WIN32_EXECUTABLE', t("src/CMakeLists.txt"), "Windows OUTPUT_NAME", p)
    if exe_name:
        exe = exe_name + ".exe"
        cmake = t("CMakeLists.txt")
        expect = [
            ("src/dev-utils/platform/msw/OrcaSlicer.rc.in", r'"OriginalFilename", "([^"]+)"', exe),
            ("CMakeLists.txt", r'CPACK_NSIS_INSTALLED_ICON_NAME "([^"]+)"', exe),
            ("CMakeLists.txt", r'CPACK_PACKAGE_EXECUTABLES "([^";]+);', exe_name),
            ("CMakeLists.txt", r'CPACK_CREATE_DESKTOP_LINKS "([^"]+)"', exe_name),
            ("scripts/msix/AppxManifest.xml", r'Executable="([^"]+)"', exe),
            ("scripts/msix/build_msix.ps1", r"Join-Path \$InstallDir '([^'*]+\.exe)'", exe),
            ("src/slic3r/Utils/BBLNetworkPlugin.cpp", r'file_name_string\.find\("([^"]+\.exe)"\)', exe),
        ]
        for relative, pattern, want in expect:
            text = cmake if relative == "CMakeLists.txt" else t(relative)
            got = _one(pattern, text, f"{relative} {pattern}", p)
            if got and got != want:
                p.append(f"{relative}: names {got!r}, the Windows executable is {want!r}")
        plugin = t("src/slic3r/Utils/BBLNetworkPlugin.cpp")
        lengths = set(re.findall(r"file_name_string\.size\(\) - (\d+)\)|replace\(found, (\d+),", plugin))
        if {n for pair in lengths for n in pair if n} != {str(len(exe) + 1)}:
            p.append(f"BBLNetworkPlugin.cpp: name lengths {sorted(lengths)} do not fit {exe!r} (+1)")
        hard = re.findall(r'NewSlicerInstanceType::Slicer\) \? "([^"]+\.exe)"', t("src/slic3r/Utils/Process.cpp"))
        if hard and hard != [exe]:
            p.append(f"Process.cpp starts {hard[0]!r}, the Windows executable is {exe!r}")

    # macOS bundle: every copy the build script makes has one name.
    mac = t("build_release_macos.sh")
    names = set(re.findall(r"\./(\w+)\.app\b", mac)) | set(re.findall(r'/OrcaSlicer/(\w+)\.app"', mac))
    names.discard("OrcaSlicer_profile_validator")
    app = names.pop() if len(names) == 1 else None
    if app is None:
        p.append(f"build_release_macos.sh: the bundle has several names {sorted(names)}")

    # One package name across the OSes.
    installer = _one(r'CPACK_PACKAGE_FILE_NAME "(\w+)_Windows_Installer_V', t("CMakeLists.txt"), "installer", p)
    linux = app_image.split("_Linux_V")[0] if app_image else None
    if linux == "@SLIC3R_APP_KEY@":
        linux = UPSTREAM_KEY
    product = {installer, app, linux}
    if None in product:
        return None, p
    if len(product) != 1:
        p.append(f"package names disagree: installer {installer!r}, macOS {app!r}, AppImage {linux!r}")
        return None, p
    return product.pop(), p


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Name every package CosmoSlice in a checkout.")
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root (default: this checkout)")
    parser.add_argument("--check", action="store_true", help="only run the guards")
    parser.add_argument("--github-env", type=Path, help="append PKG=<package name> to this file")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        if not args.check:
            applied, report = apply(root)
            print(f"packages: {applied} patch rows applied")
            if report:
                for line in report:
                    print(f"packages: error: {line}", file=sys.stderr)
                return 1
        product, problems = check(root)
    except (RenameError, OSError) as error:
        print(f"packages: error: {error}", file=sys.stderr)
        return 1
    for line in problems:
        print(f"packages: error: {line}", file=sys.stderr)
    if problems or product is None:
        return 1
    print(f"packages: every package is named {product}")
    if args.github_env:
        with open(args.github_env, "a", encoding="utf-8", newline="\n") as env:
            env.write(f"PKG={product}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
