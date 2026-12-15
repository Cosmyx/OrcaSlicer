"""Copy the Cosmyx images over their OrcaSlicer targets.

A manifest row with a `src` replaces the file of the tree at `dest` with the
bytes of `cosmyx-src/branding/<src>`. When the tree has no `dest` the row is
skipped: the engine never creates a file. "Has" means a regular file under
the exact spelling of `dest` (`dest_in_tree`), so a case-only spelling is
skipped on every OS, as on Linux. A `dest` that is a symlink, or under a
symlinked folder, is a table error (G6, `manifest.validate`) and is never
written through. The Cosmyx images live outside `resources/` because CMake
installs that folder whole.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from . import BrandingError, repo_path, spelled_as_on_disk, symlinked, tree_path
from .manifest import Manifest, src_path, symlink_in


def dest_in_tree(root: Path, dest: str) -> bool:
    """True when the overlay may write `dest`: a regular file of the tree,
    spelled exactly as on disk, reached through no symlink."""
    return spelled_as_on_disk(root, dest) and not symlinked(root, dest) and repo_path(root, dest).is_file()


def plan(root: Path, manifest: Manifest) -> tuple[list[tuple[str, str]], list[str]]:
    """([(dest, src)] to replace, [dest] skipped because the tree lacks it),
    both sorted by dest. Rows without `src` are neither."""
    replace, skipped = [], []
    for _, row in sorted(manifest.rows(), key=lambda item: item[1]["dest"]):
        if "src" not in row:
            continue
        if dest_in_tree(root, row["dest"]):
            replace.append((row["dest"], row["src"]))
        else:
            skipped.append(row["dest"])
    return replace, skipped


def apply(root: Path, manifest: Manifest, before_write=None) -> dict:
    """Copy every row's `src` over its `dest` when the tree has it.
    Returns {"written": [dest...], "skipped": [dest...]}."""
    pairs, skipped = plan(root, manifest)
    written = []
    for dest, src in pairs:
        if symlink_in(root, src):
            raise BrandingError(f"{dest}: src {src} is a symlink; commit the file itself")
        if symlinked(root, dest):
            raise BrandingError(f"{dest}: dest is a symlink or under a symlinked folder; not written through")
        if before_write is not None:
            before_write(dest)
        shutil.copyfile(src_path(root, src), tree_path(root, dest))
        written.append(dest)
    return {"written": written, "skipped": skipped}
