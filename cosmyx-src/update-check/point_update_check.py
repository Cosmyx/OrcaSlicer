"""Point the app's update check at the Cosmyx releases (build step).

    python cosmyx-src/update-check/point_update_check.py [--root DIR]

Run by ci.py from the repository root, on a fresh checkout, before the build.
It rewrites one line of src/libslic3r/AppConfig.cpp, the URL that
GUI_App::check_new_version_sf() queries at startup and from Help > Check for
Updates, and changes nothing else: the request, the version comparison and the
update dialog stay upstream's.

Why /releases/latest and not /releases: check_new_version_sf() reads a single
GitHub release object as well as an array. /releases/latest answers only the
newest published release that is neither a draft nor a pre-release, so a dev
or pre-release build is never offered, whatever "Check for stable updates
only" says (it defaults to off, and with /releases the code would then offer
the newest pre-release). GitHub answers 404 while the fork has no published
release; the app logs the error and shows nothing.

The original line must be found exactly once; if the new line is already there
(and the original is not), the step is already applied and changes nothing.
Anything else fails the step, so an upstream change to that line is noticed
instead of shipping the upstream URL. No other step touches this line: the
rename step rewrites only the literals of its tables, and neither URL is one.

Reverting it: drop this folder and its run() line in cosmyx_steps.py.
Standard library only.
"""

from __future__ import annotations

import sys

# The build commits the whole tree after the steps: leave no bytecode in it.
sys.dont_write_bytecode = True

import argparse  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FILE = Path("src") / "libslic3r" / "AppConfig.cpp"
ORIGINAL = 'static const std::string VERSION_CHECK_URL = "https://check-version.orcaslicer.com/latest";'
COSMYX = (
    'static const std::string VERSION_CHECK_URL = "https://api.github.com/repos/Cosmyx/OrcaSlicer/releases/latest";'
    " // Cosmyx: update check on the Cosmyx releases"
)


class StepError(Exception):
    pass


def _count(lines: list[bytes], line: str) -> int:
    wanted = line.encode("utf-8")
    return sum(1 for current in lines if current.rstrip(b"\r\n") == wanted)


def apply(root: Path) -> bool:
    """Rewrite the URL line under root; True if it changed, False if it was
    already applied. Raises StepError when the file does not fit."""
    path = root / FILE
    if not path.is_file():
        raise StepError(f"{FILE.as_posix()}: missing")
    data = path.read_bytes()
    lines = data.splitlines(keepends=True)
    original, cosmyx = _count(lines, ORIGINAL), _count(lines, COSMYX)
    if original == 0 and cosmyx == 1:
        return False
    if original != 1 or cosmyx != 0:
        raise StepError(
            f"{FILE.as_posix()}: expected the line {ORIGINAL!r} exactly once, "
            f"found it {original} time(s) and the Cosmyx line {cosmyx} time(s)"
        )
    out = []
    for current in lines:
        if current.rstrip(b"\r\n") == ORIGINAL.encode("utf-8"):
            ending = current[len(current.rstrip(b"\r\n")):]
            current = COSMYX.encode("utf-8") + ending
        out.append(current)
    path.write_bytes(b"".join(out))
    return True


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Point the update check at the Cosmyx releases.")
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root (default: this checkout)")
    args = parser.parse_args(argv)
    try:
        changed = apply(args.root.resolve())
    except (StepError, OSError) as error:
        print(f"update-check: error: {error}", file=sys.stderr)
        return 1
    print("update-check: " + ("URL pointed at the Cosmyx releases" if changed else "already applied"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
