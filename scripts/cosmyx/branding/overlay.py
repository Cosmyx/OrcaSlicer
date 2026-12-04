"""The vendored branding files: `cosmyx-src/branding/overlay/<path>`.

An overlay file with a manifest row replaces the file of the tree at the same
repository-relative path. When the tree has no such file the row is skipped:
the overlay never creates a file. The overlay lives outside `resources/`
because CMake installs that folder whole.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from . import BrandingError, repo_path
from . import OVERLAY_DIR
from .manifest import Manifest, overlay_files, overlay_path


def symlink_in(root: Path, path: str) -> bool:
    """True when the overlay file of `path`, or a folder between it and the
    overlay root, is a symlink. Git checks a symlink out as a plain text file
    holding its target on Windows, so its content would differ by OS."""
    current = repo_path(root, OVERLAY_DIR)
    for part in path.split("/"):
        current = current / part
        if current.is_symlink():
            return True
    return False


def targets(root: Path, manifest: Manifest) -> list[str]:
    """Rows that have an overlay file, sorted by path."""
    present = set(overlay_files(root))
    return sorted(row["path"] for _, row in manifest.rows() if row["path"] in present)


def plan(root: Path, manifest: Manifest) -> tuple[list[str], list[str]]:
    """(paths to replace, paths skipped because the tree lacks the target)."""
    replace, skipped = [], []
    for path in targets(root, manifest):
        (replace if repo_path(root, path).is_file() else skipped).append(path)
    return replace, skipped


def apply(root: Path, manifest: Manifest, before_write=None) -> dict:
    """Copy every overlay file over its target when the tree has it.
    Returns {"written": [...], "skipped": [...]}."""
    paths, skipped = plan(root, manifest)
    written = []
    for path in paths:
        if symlink_in(root, path):
            raise BrandingError(f"{path}: the overlay file is a symlink; commit the file itself")
        if before_write is not None:
            before_write(path)
        shutil.copyfile(overlay_path(root, path), repo_path(root, path))
        written.append(path)
    return {"written": written, "skipped": skipped}
