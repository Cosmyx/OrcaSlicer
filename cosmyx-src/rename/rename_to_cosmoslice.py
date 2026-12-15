"""Rename OrcaSlicer to CosmoSlice in this checkout (build step, decision 0267).

    python cosmyx-src/rename/rename_to_cosmoslice.py [--root DIR]

Run by ci.py from the repository root, on a fresh checkout, before the build;
the build commits the result locally. The tables are in cosmyx-src/rename/,
the logic in the package cosmyx-src/rename/, the page is wiki/cosmyx/rename.md.
Standard library only.
"""

import sys

# The build commits the whole tree after the steps: leave no bytecode in it.
sys.dont_write_bytecode = True

import argparse  # noqa: E402
from pathlib import Path  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rename import RenameError, run  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Rename OrcaSlicer to CosmoSlice in a checkout.")
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root (default: this checkout)")
    args = parser.parse_args(argv)
    try:
        return run(args.root.resolve())
    except (RenameError, OSError) as error:
        print(f"rename: error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
