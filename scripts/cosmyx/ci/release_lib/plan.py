"""Names, refusals and tag reuse of a Cosmyx release (decision 0251).

The version is the one already in the code (`scripts/cosmyx/cosmyx_version.py
version`): a display version `2.5.2-8` gives the release version `2.5.2.8`,
the tag `v2.5.2.8` (the convention of the in-app update check) and the branch
`release/2.5.2.8_<YYYYMMDD>` (UTC date of the run). Nothing is bumped.

A failed release run leaves its branch and tag pushed. Dispatching again on the
same base reuses them when the tag points to that base or to the notes commit
made on it; any other tag of that name is refused. The CI never deletes a tag.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from typing import Callable, Iterable, Mapping

# A release base has no upstream suffix: `2.6.0-dev-8` cannot be tagged.
RELEASE_DISPLAY = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-(0|[1-9][0-9]*)", re.ASCII)
NUMBER = r"(?:0|[1-9][0-9]{0,8})"
TAG = re.compile(rf"v({NUMBER})\.({NUMBER})\.({NUMBER})\.({NUMBER})", re.ASCII)
BRANCH_PREFIX = "refs/heads/"
RELEASE_BRANCH_PREFIX = "release/"
# Where the release notes are committed on the release branch (a Cosmyx folder).
NOTES_DIR = "cosmyx-src/release-notes"
PRODUCT = "CosmoSlice"


class ReleaseError(Exception):
    pass


@dataclass(frozen=True)
class RemoteState:
    tags: Mapping[str, str]  # tag name -> commit it points to (peeled)
    branches: Mapping[str, str]  # branch name -> commit


@dataclass(frozen=True)
class Plan:
    display: str  # 2.5.2-8
    version: str  # 2.5.2.8
    tag: str  # v2.5.2.8
    branch: str  # release/2.5.2.8_20261202
    base_branch: str  # the branch the workflow was dispatched on
    previous_tag: str | None  # the release the notes start from
    reuse_commit: str | None  # commit of an existing tag reused on a re-dispatch

    @property
    def notes_path(self) -> str:
        return f"{NOTES_DIR}/{self.tag}.md"

    @property
    def upstream(self) -> str:
        return self.display.rsplit("-", 1)[0]


def release_version(display: str) -> str:
    """2.5.2-8 -> 2.5.2.8; a development or pre-release base is refused."""
    match = RELEASE_DISPLAY.fullmatch(display)
    if not match:
        raise ReleaseError(
            f"version {display!r} is not a release version: a release needs a base without suffix"
            " (for example 2.5.2-8, not 2.6.0-dev-8); release from a branch on an OrcaSlicer release base"
        )
    return ".".join(match.groups())


def tag_display_version(tag: str) -> str:
    """v2.5.2.8 -> 2.5.2-8. Anything else is refused."""
    match = TAG.fullmatch(tag)
    if not match:
        raise ReleaseError(
            f"tag {tag!r} does not follow the Cosmyx release convention v<base>.<patch>, for example v2.5.2.8")
    major, minor, micro, patch = match.groups()
    return f"{major}.{minor}.{micro}-{patch}"


def tag_name(version: str) -> str:
    tag = f"v{version}"
    tag_display_version(tag)
    return tag


def branch_name(version: str, today: dt.date) -> str:
    return f"{RELEASE_BRANCH_PREFIX}{version}_{today:%Y%m%d}"


def base_branch(ref: str) -> str:
    """The branch a release starts from: refs/heads/<name>, never a tag, never a release branch."""
    if not ref.startswith(BRANCH_PREFIX):
        raise ReleaseError(f"a release starts from a branch, {ref!r} is not one: pick a branch in 'Use workflow from'")
    name = ref[len(BRANCH_PREFIX):]
    if not name:
        raise ReleaseError(f"{ref!r} names no branch")
    if name.startswith(RELEASE_BRANCH_PREFIX):
        raise ReleaseError(f"{name} is already a release branch: release from the branch it was cut from")
    return name


def publishers(listed: str) -> list[str]:
    """Logins of the RELEASE_PUBLISHER variable: separated by commas or whitespace, empty items dropped."""
    return [login for login in re.split(r"[,\s]+", listed or "") if login]


def check_publisher(actor: str, listed: str) -> str:
    """Refuse a release by anyone not listed in RELEASE_PUBLISHER (exact login match); return the actor.

    Creating the release branch and tag, spending the signing quota and
    creating the draft are release actions: only the listed accounts may start
    them, whatever their access to the repository. An unset or empty list
    refuses everyone.
    """
    allowed = publishers(listed)
    if not allowed:
        raise ReleaseError("the repository variable RELEASE_PUBLISHER is not set: list the logins allowed to make"
                           " a release (comma-separated) in Settings > Secrets and variables > Actions > Variables")
    if not actor or actor not in allowed:
        raise ReleaseError(f"only {', '.join(allowed)} may make a release (you are @{actor or '?'}):"
                           " ask one of them, or have your login added to RELEASE_PUBLISHER")
    return actor


def version_key(tag: str) -> tuple[int, ...] | None:
    match = TAG.fullmatch(tag)
    return tuple(int(part) for part in match.groups()) if match else None


def previous_release(tags: Iterable[str], version: str) -> str | None:
    """The newest convention tag below `version` (old tags like v3.0 are ignored).

    `tags` are the published releases: a tag left by a failed or abandoned run was
    never shipped, and starting the notes there would drop the entries users never got.
    """
    current = tuple(int(part) for part in version.split("."))
    older = [(key, tag) for tag in tags if (key := version_key(tag)) is not None and key < current]
    return max(older)[1] if older else None


def check_published(version: str, published: Iterable[str]) -> None:
    """Refuse a version already published, or not newer than the newest published one."""
    tag = f"v{version}"
    published = list(published)
    if tag in published:
        raise ReleaseError(f"release {tag} is already published: bump patch_version in the code to release again")
    current = tuple(int(part) for part in version.split("."))
    newer = sorted((key, name) for name in published if (key := version_key(name)) is not None and key >= current)
    if newer:
        raise ReleaseError(
            f"{tag} is not newer than the published release {newer[-1][1]}: bump patch_version in the code")


def parse_ls_remote(output: str) -> RemoteState:
    """Tags (peeled to their commit) and branches from `git ls-remote --tags --heads`."""
    tags: dict[str, str] = {}
    peeled: dict[str, str] = {}
    branches: dict[str, str] = {}
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) != 2:
            continue
        sha, ref = parts[0].strip(), parts[1].strip()
        if ref.startswith("refs/tags/"):
            name = ref[len("refs/tags/"):]
            if name.endswith("^{}"):
                peeled[name[:-3]] = sha
            else:
                tags[name] = sha
        elif ref.startswith(BRANCH_PREFIX):
            branches[ref[len(BRANCH_PREFIX):]] = sha
    tags.update({name: sha for name, sha in peeled.items() if name in tags})
    return RemoteState(tags, branches)


def _manual_cleanup(tag: str, branches: Iterable[str]) -> str:
    names = ", ".join(sorted(branches)) or "none"
    return (f"delete tag {tag} and its release branch ({names}) by hand, then start the release again; the CI"
            " never deletes a tag. Bumping patch_version instead leaves them behind: they are never published,"
            " so the next notes still start from the last published release")


def make_plan(display: str, ref: str, remote: RemoteState, published: Iterable[str], today: dt.date,
              base_sha: str, parent_of: Callable[[str, str], str | None]) -> Plan:
    base = base_branch(ref)
    version = release_version(display)
    tag = tag_name(version)
    check_published(version, published)
    prefix = f"{RELEASE_BRANCH_PREFIX}{version}_"
    taken = {name: sha for name, sha in remote.branches.items() if name.startswith(prefix)}
    published = list(published)
    previous = previous_release(published, version)
    tagged = remote.tags.get(tag)
    if tagged is None:
        if taken:
            raise ReleaseError(
                f"release branch {', '.join(sorted(taken))} exists without tag {tag}: delete it by hand, then start"
                " the release again")
        return Plan(display, version, tag, branch_name(version, today), base, previous, None)
    if tagged != base_sha and parent_of(tag, tagged) != base_sha:
        raise ReleaseError(
            f"tag {tag} already exists on commit {tagged[:12]}, which is neither this base ({base_sha[:12]}) nor"
            f" the notes commit of a release made from it: {_manual_cleanup(tag, taken)}")
    on_tag = sorted(name for name, sha in taken.items() if sha == tagged)
    others = sorted(name for name, sha in taken.items() if sha != tagged)
    if not on_tag or others:
        raise ReleaseError(
            f"tag {tag} is on this base but its release branch does not match (expected one branch {prefix}* on"
            f" {tagged[:12]}): {_manual_cleanup(tag, taken)}")
    return Plan(display, version, tag, on_tag[0], base, previous, tagged)
