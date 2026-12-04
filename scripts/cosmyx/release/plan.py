"""Names and refusals of a Cosmyx release (decision 0236).

The version is the one already in the code (cosmyx_version.py, decisions
0060-0064): a display version `2.5.2-8` gives the release version `2.5.2.8`,
the tag `v2.5.2.8` (the convention of release_publish.py and of the in-app
update check, decision 0221) and the branch `release/2.5.2.8_<YYYYMMDD>`
(UTC date of the run). Nothing is bumped.
"""

from __future__ import annotations

import datetime as dt
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import release_publish  # noqa: E402

# A release base has no upstream suffix: `2.6.0-dev-8` or `2.6.0-beta-8`
# cannot be tagged, the tag convention has no room for it.
RELEASE_DISPLAY = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-(0|[1-9][0-9]*)", re.ASCII)
BRANCH_PREFIX = "refs/heads/"
RELEASE_BRANCH_PREFIX = "release/"
NOTES_DIR = release_publish.NOTES_DIR
BRANDING_CLI = Path("scripts", "cosmyx", "branding", "cli.py")

Runner = Callable[[list[str]], subprocess.CompletedProcess]


class ReleaseError(Exception):
    pass


@dataclass(frozen=True)
class Plan:
    display: str  # 2.5.2-8
    version: str  # 2.5.2.8
    tag: str  # v2.5.2.8
    branch: str  # release/2.5.2.8_20261202
    base_branch: str  # the branch picked in "Use workflow from"
    previous_tag: str | None  # the release the notes start from

    @property
    def notes_path(self) -> str:
        return f"{NOTES_DIR}/{self.tag}.md"


def release_version(display: str) -> str:
    """2.5.2-8 -> 2.5.2.8; a development or pre-release base is refused."""
    match = RELEASE_DISPLAY.fullmatch(display)
    if not match:
        raise ReleaseError(
            f"version {display!r} is not a release version: a release needs a base without suffix"
            " (for example 2.5.2-8, not 2.6.0-dev-8); release from a branch on an OrcaSlicer release base"
        )
    return ".".join(match.groups())


def tag_name(version: str) -> str:
    tag = f"v{version}"
    # Same convention as the publish step: never build a tag it would refuse.
    release_publish.tag_display_version(tag)
    return tag


def branch_name(version: str, today: dt.date) -> str:
    return f"{RELEASE_BRANCH_PREFIX}{version}_{today:%Y%m%d}"


def base_branch(ref: str) -> str:
    """The branch a release starts from: refs/heads/<name>, never a tag, never a release branch."""
    if not ref.startswith(BRANCH_PREFIX):
        raise ReleaseError(f"a release starts from a branch, {ref!r} is not one: pick a branch in 'Use workflow from'")
    name = ref[len(BRANCH_PREFIX):]
    if name.startswith(RELEASE_BRANCH_PREFIX):
        raise ReleaseError(f"{name} is already a release branch: release from the branch it was cut from")
    return name


def version_key(tag: str) -> tuple[int, ...] | None:
    match = release_publish.TAG.fullmatch(tag)
    return tuple(int(part) for part in match.groups()) if match else None


def previous_release(tags: Iterable[str], version: str) -> str | None:
    """The newest convention tag below `version` (old tags like v3.0 are ignored)."""
    current = tuple(int(part) for part in version.split("."))
    older = [(key, tag) for tag in tags if (key := version_key(tag)) is not None and key < current]
    return max(older)[1] if older else None


def check_unused(version: str, tags: Iterable[str], branches: Iterable[str]) -> None:
    tag = f"v{version}"
    if tag in set(tags):
        raise ReleaseError(f"tag {tag} already exists: bump patch_version in the code to release again")
    taken = sorted(b for b in branches if b.startswith(f"{RELEASE_BRANCH_PREFIX}{version}_"))
    if taken:
        raise ReleaseError(f"release branch {', '.join(taken)} already exists for {version}: bump patch_version")


def parse_ls_remote(output: str) -> tuple[list[str], list[str]]:
    """Tag names and branch names from `git ls-remote --tags --heads`."""
    tags, branches = [], []
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) != 2:
            continue
        ref = parts[1].strip()
        if ref.startswith("refs/tags/"):
            name = ref[len("refs/tags/"):]
            if name.endswith("^{}"):
                continue
            tags.append(name)
        elif ref.startswith(BRANCH_PREFIX):
            branches.append(ref[len(BRANCH_PREFIX):])
    return tags, branches


def make_plan(display: str, ref: str, tags: Iterable[str], branches: Iterable[str], today: dt.date) -> Plan:
    tags, branches = list(tags), list(branches)
    base = base_branch(ref)
    version = release_version(display)
    tag = tag_name(version)
    check_unused(version, tags, branches)
    return Plan(display, version, tag, branch_name(version, today), base, previous_release(tags, version))


def branding_gate(root: Path, branch: str, run: Runner, env: Mapping[str, str]) -> tuple[bool, list[str]]:
    """Run the branding check as the release build will (on the release ref).

    On a release ref the engine raises its release-level findings to errors
    (a new OrcaSlicer image without a row, a text row found with another
    count, leftover product name or teal; decision 0238) and the check exits
    non-zero on any error, which refuses the release. Info findings (a
    skipped image row, a stale text row) are listed but never refuse it. The
    engine has no mode: the gate passes no option but the release ref. There
    is no approval step: an error is fixed in the tables. Checking first means
    no tag is created for a release that cannot build.
    A base without the branding engine has nothing to check and passes with
    a notice.
    """
    cli = root / BRANDING_CLI
    if not cli.is_file():
        return True, [f"No branding engine on this base ({BRANDING_CLI.as_posix()}): nothing to check."]
    result = run([sys.executable, str(cli), "--root", str(root), "check"],
                 {**env, "COSMYX_BRAND_REF": f"{BRANCH_PREFIX}{branch}"})
    lines = [line for line in (result.stdout or "").splitlines() if line.strip()]
    lines += [line for line in (result.stderr or "").splitlines() if line.strip()]
    return result.returncode == 0, lines
