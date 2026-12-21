"""Write the CosmoSlice version as semver, like the release tag (build step).

    python cosmyx-src/version/set_cosmyx_version.py [--root DIR]

Run by ci.py from the repository root, on a fresh checkout, before the build.
The CosmoSlice version is Orca's version followed by the Cosmyx patch number,
separated by a dash: Orca 2.5.3 with patch 8 is 2.5.3-8, tag v2.5.3-8.
An Orca pre-release suffix becomes build metadata: 2.5.3-dev gives 2.5.3-8+dev.
Orca's version comes from version.inc, the patch from patch.txt next to this
script, the one place it is written. A new Orca base only needs the patch reset.

Why a dash. Semver has three numbers. Orca's parser accepts a fourth but folds it
into the patch (2.5.3.8 is read as 2.5.308), which ranks it above 2.5.4-9. It
reads 2.5.3-8 as is and compares the part after the dash by number, so
2.5.3-10 comes after 2.5.3-9, and 2.5.4-1 after both. In semver 2.5.3-8 comes
before a plain 2.5.3: never tag a CosmoSlice release without its patch number.

Why the app keeps Orca's version in SoftFever_VERSION. The C++ code writes
SoftFever_VERSION into the files other OrcaSlicer builds read back: the 3MF
metadata, the slice info, the preset and project JSON "version", the G-code
placeholders. They compare it with their own version, and 2.5.3-8 ranks before
2.5.3: CosmoSlice would call the files of the OrcaSlicer it is based on newer
than itself. The app therefore builds with SoftFever_VERSION = Orca's
version, and gets the CosmoSlice version as COSMYX_VERSION, which only the
version the user sees and the update check use (src/slic3r/GUI/Cosmyx/
CosmyxVersion.hpp, through one-line hooks marked Cosmyx).

Why the version.inc line itself carries 2.5.3-8. The workflows name every
package after that line (ver and ver_pure: DMG, portable zip, MSIX, AppImage),
and CMake after the SoftFever_VERSION variable (Windows installer, AppImage).
They must agree, and GitHub reads the workflows before any step runs, so the
line is the one place that renames them all. In the built tree only, the step:

- version.inc: sets SoftFever_VERSION to the CosmoSlice version, and adds
  COSMYX_ORCA_VERSION with Orca's. MAJOR/MINOR/PATCH (CPack, MSIX) still read
  the first three numbers.
- src/libslic3r/libslic3r_version.h.in: SoftFever_VERSION takes Orca's version
  back from COSMYX_ORCA_VERSION, and COSMYX_VERSION is the CosmoSlice one.
- src/CMakeLists.txt: the macOS CFBundleShortVersionString stays Orca's
  version, since Apple expects at most three numbers there.

The git tree keeps upstream's lines (upstream edits the version.inc line at
every release), and without this step the app is built as Orca's version.
Each original line must be found exactly once; if the Cosmyx line is there
instead, that file is already done and is left as it is. Anything else fails
the step, so an upstream change to one of these lines is noticed.

Reverting it: drop this folder and its run() line in cosmyx_steps.py, and the
lines marked Cosmyx that include src/slic3r/GUI/Cosmyx/CosmyxVersion.hpp or
call GUI_App::format_display_version().
Standard library only.
"""

from __future__ import annotations

import sys

# The build commits the whole tree after the steps: leave no bytecode in it.
sys.dont_write_bytecode = True

import argparse  # noqa: E402
import re  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PATCH_FILE = Path("cosmyx-src") / "version" / "patch.txt"

VERSION_INC = Path("version.inc")
VERSION_LINE = re.compile(r'^set\(SoftFever_VERSION "([^"]*)"\)$')
ORCA_LINE_START = "set(COSMYX_ORCA_VERSION "

HEADER = Path("src") / "libslic3r" / "libslic3r_version.h.in"
HEADER_ORIGINAL = '#define SoftFever_VERSION "@SoftFever_VERSION@"'
HEADER_COSMYX = [
    '#define SoftFever_VERSION "@COSMYX_ORCA_VERSION@" // Cosmyx: Orca\'s version, read back by OrcaSlicer from 3MF and presets',
    '#define COSMYX_VERSION "@SoftFever_VERSION@" // Cosmyx: CosmoSlice version, shown and used by the update check',
]

BUNDLE = Path("src") / "CMakeLists.txt"
BUNDLE_ORIGINAL = "        set(MACOSX_BUNDLE_SHORT_VERSION_STRING ${SoftFever_VERSION})"
BUNDLE_COSMYX = [
    "        set(MACOSX_BUNDLE_SHORT_VERSION_STRING ${COSMYX_ORCA_VERSION}) # Cosmyx: Apple expects at most three numbers",
]

# Orca's version: three numbers, then an optional pre-release or build suffix.
BASE = re.compile(r"^(\d+\.\d+\.\d+)([-+][0-9A-Za-z.+-]+)?$")
PATCH = re.compile(r"^\d{1,2}$")


class StepError(Exception):
    pass


def read_patch(root: Path) -> int:
    """The Cosmyx patch number of patch.txt: an integer from 0 to 99."""
    path = root / PATCH_FILE
    if not path.is_file():
        raise StepError(f"{PATCH_FILE.as_posix()}: missing")
    text = path.read_text(encoding="utf-8").strip()
    if not PATCH.match(text):
        raise StepError(f"{PATCH_FILE.as_posix()}: expected an integer from 0 to 99, found {text!r}")
    return int(text)


def compose(base: str, patch: int) -> str:
    """Orca's version, a dash and the patch, the suffix kept as build metadata:
    ("2.5.3", 8) gives "2.5.3-8", ("2.5.3-dev", 8) gives "2.5.3-8+dev"."""
    match = BASE.match(base)
    if not match:
        raise StepError(f"{VERSION_INC.as_posix()}: SoftFever_VERSION {base!r} is not major.minor.patch")
    suffix = (match.group(2) or "")[1:].replace("+", ".")
    return f"{match.group(1)}-{patch}" + (f"+{suffix}" if suffix else "")


def _lines(root: Path, name: Path) -> list[bytes]:
    path = root / name
    if not path.is_file():
        raise StepError(f"{name.as_posix()}: missing")
    return path.read_bytes().splitlines(keepends=True)


def _text(line: bytes) -> str:
    return line.rstrip(b"\r\n").decode("utf-8")


def _ending(line: bytes) -> bytes:
    return line[len(line.rstrip(b"\r\n")):] or b"\n"


def _replace(lines: list[bytes], index: int, new: list[str]) -> bytes:
    ending = _ending(lines[index])
    out = lines[:index] + [text.encode("utf-8") + ending for text in new] + lines[index + 1:]
    return b"".join(out)


def _plan_fixed(root: Path, name: Path, original: str, cosmyx: list[str]):
    """New bytes for a file whose original line is fixed, or None if done."""
    lines = _lines(root, name)
    texts = [_text(line) for line in lines]
    found, done = texts.count(original), texts.count(cosmyx[0])
    if found == 0 and done == 1:
        return None
    if found != 1 or done != 0:
        raise StepError(
            f"{name.as_posix()}: expected the line {original!r} exactly once, "
            f"found it {found} time(s) and the Cosmyx line {done} time(s)"
        )
    return _replace(lines, texts.index(original), cosmyx)


def _plan_version_inc(root: Path, patch: int):
    """New bytes for version.inc, or None if done; and the version it holds."""
    lines = _lines(root, VERSION_INC)
    texts = [_text(line) for line in lines]
    found = [i for i, text in enumerate(texts) if VERSION_LINE.match(text)]
    done = [i for i, text in enumerate(texts) if text.startswith(ORCA_LINE_START)]
    if not found and len(done) == 1:
        return None
    if len(found) != 1 or done:
        raise StepError(
            f"{VERSION_INC.as_posix()}: expected one line set(SoftFever_VERSION \"<version>\"), "
            f"found {len(found)}, and {len(done)} Cosmyx line(s)"
        )
    base = VERSION_LINE.match(texts[found[0]]).group(1)
    version = compose(base, patch)
    new = [
        f'set(SoftFever_VERSION "{version}") # Cosmyx: CosmoSlice version (Orca {base}, patch {patch}), names the packages',
        f'{ORCA_LINE_START}"{base}") # Cosmyx: Orca\'s version, kept by the app (libslic3r_version.h.in)',
    ]
    return _replace(lines, found[0], new), version


def apply(root: Path) -> list[str]:
    """Write the version under root; the files changed, empty if it was
    already applied. Raises StepError when a file does not fit, before any
    file is written."""
    patch = read_patch(root)
    planned = _plan_version_inc(root, patch)
    plans = {
        VERSION_INC: planned[0] if planned else None,
        HEADER: _plan_fixed(root, HEADER, HEADER_ORIGINAL, HEADER_COSMYX),
        BUNDLE: _plan_fixed(root, BUNDLE, BUNDLE_ORIGINAL, BUNDLE_COSMYX),
    }
    changed = []
    for name, data in plans.items():
        if data is not None:
            (root / name).write_bytes(data)
            changed.append(name.as_posix())
    return changed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Write the CosmoSlice version as semver, like the release tag.")
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root (default: this checkout)")
    args = parser.parse_args(argv)
    try:
        changed = apply(args.root.resolve())
    except (StepError, OSError, UnicodeDecodeError) as error:
        print(f"version: error: {error}", file=sys.stderr)
        return 1
    print("version: " + (f"written in {', '.join(changed)}" if changed else "already applied"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
