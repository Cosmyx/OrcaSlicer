"""Tell whether upstream published a stable release newer than a pinned tag (decision 0254).

A target pinned to a release tag never moves on its own: moving it is a pull
request that changes the tag in the sync targets file, with its twin CI
branch. The sync only reports the newer release, once per release and target.
"""

from __future__ import annotations

import re
from typing import Optional, Sequence, Tuple

from sync_lib.github import Release

# Release tags upstream uses: v2.5.3 (a leading v is optional).
_VERSION = re.compile(r"^v?([0-9]+)\.([0-9]+)\.([0-9]+)$")


def version(tag: str) -> Optional[Tuple[int, int, int]]:
    """(major, minor, patch) of a plain release tag, or None (a branch, an rc tag, anything else)."""
    match = _VERSION.match(tag)
    return (int(match.group(1)), int(match.group(2)), int(match.group(3))) if match else None


def newest_stable(releases: Sequence[Release]) -> Optional[Release]:
    """The highest plain-version release that is neither a draft nor a prerelease."""
    stable = [r for r in releases if not r.draft and not r.prerelease and version(r.tag) is not None]
    return max(stable, key=lambda r: version(r.tag), default=None)  # type: ignore[arg-type,return-value]


def newer_than(pinned: str, releases: Sequence[Release]) -> Optional[Release]:
    """The newest stable release above `pinned`, or None (also when `pinned` is not a release tag)."""
    pinned_version = version(pinned)
    newest = newest_stable(releases)
    if pinned_version is None or newest is None:
        return None
    return newest if version(newest.tag) > pinned_version else None  # type: ignore[operator]
