"""Command line of the Cosmyx branding engine.

    python scripts/cosmyx/branding/cli.py <command> [options]

Commands:

- `check`: run the guards on the tree (pre-guards, or post-guards when the
  tree is branded), writing nothing, and list every finding.
- `apply [--ci]`: brand the tree (see apply.py). `--ci` prints GitHub
  annotations and writes the step summary.
- `revert`: restore every file the last apply wrote, byte for byte.
- `sync`: add a `{"dest"}` row for every new OrcaSlicer image, then write
  the review tables.
- `render [--check]`: write the review tables, or check they are up to date.
- `mode`: print the branding mode the engine asks for, always `tolerant`
  (decision 0263). The CI reads the last line and exports it as
  `COSMYX_BRAND_MODE`, or `strict` on a release-mode build.

The build kind (development or release, `ref_kind`) comes from
`COSMYX_BRAND_MODE=strict`, else the GitHub variables or `COSMYX_BRAND_REF`.

Exit codes: 0 done, 1 guard failure, 2 usage or table error.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    # Run as a script: make the package importable from scripts/cosmyx.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from branding import ENGINE_MODE, BrandingError, errors, manifest, render  # noqa: E402
from branding import apply as apply_module  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]


def refuse_when_branded(root: Path) -> None:
    if apply_module.State(root).active:
        raise BrandingError("the tree is branded; run `just brand-revert` first")


def cmd_check(root: Path, out) -> int:
    findings = apply_module.check(root)
    for finding in findings:
        out(str(finding))
    failed = errors(findings)
    warnings = sum(1 for finding in findings if finding.level == "warning")
    out(f"Branding check: {len(failed)} error(s), {warnings} warning(s).")
    return 1 if failed else 0


def cmd_sync(root: Path, out) -> int:
    refuse_when_branded(root)
    stats = manifest.sync(root)
    render.write(root, manifest.load(root))
    counts = ", ".join(f"{group} {stats[group]}" for group in manifest.GROUPS)
    out(f"Synced: {stats['added']} added, {stats['dropped']} dropped; rows {counts}.")
    return 0


def cmd_render(root: Path, check: bool, out) -> int:
    current = manifest.load(root)
    if check:
        stale = render.stale(root, current)
        for path in stale:
            out(f"out of date: {path} (just brand-table)")
        return 1 if stale else 0
    for path in render.write(root, current):
        out(f"wrote {path}")
    return 0


def main(argv: list[str] | None = None, out=print) -> int:
    parser = argparse.ArgumentParser(description="Apply, check and maintain the Cosmyx branding.")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="repository root (default: this checkout)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="run the guards, writing nothing")
    applier = sub.add_parser("apply", help="brand the tree")
    applier.add_argument("--ci", action="store_true", help="GitHub annotations and step summary")
    sub.add_parser("revert", help="undo the last apply exactly")
    sub.add_parser("sync", help="add rows for new OrcaSlicer images, then the review tables")
    renderer = sub.add_parser("render", help="write or check the review tables")
    renderer.add_argument("--check", action="store_true")
    sub.add_parser("mode", help="print the branding mode for the CI (always tolerant)")
    args = parser.parse_args(argv)
    if args.command == "mode":
        out(ENGINE_MODE)
        return 0
    root = args.root.resolve()

    try:
        if args.command == "check":
            return cmd_check(root, out)
        if args.command == "apply":
            return apply_module.apply(root, ci=args.ci, out=out)
        if args.command == "revert":
            restored = apply_module.revert(root)
            out(f"Reverted {len(restored)} file(s).")
            return 0
        if args.command == "sync":
            return cmd_sync(root, out)
        return cmd_render(root, args.check, out)
    except (BrandingError, OSError) as error:
        out(f"error: {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
