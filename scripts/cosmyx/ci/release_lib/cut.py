"""Cut of a release branch from an integration branch (decision 0251).

The "Cosmyx release" workflow releases the tip of an integration branch
(`integration/<version>`): the newest one by tip commit date unless one is
given, and the version of its name unless one is given. The release branch
`release/<version>` is an exact copy of that tip: it is created on that very
commit, kept when it already is there (a re-run), and refused on any other
commit. The CI never moves or deletes a release branch.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from release_lib.plan import ReleaseError, branch_name, normalize_version

INTEGRATION_PREFIX = "integration/"
CREATE = "create"
KEEP = "keep"


@dataclass(frozen=True)
class Cut:
    integration: str  # integration/2.5.2-8
    version: str  # 2.5.2.8
    branch: str  # release/2.5.2.8
    sha: str  # the integration tip, the commit of the release
    action: str  # CREATE or KEEP


def newest(names: Iterable[str], dates: Mapping[str, int]) -> str:
    """The integration branch with the newest tip commit; ties go to the greatest name."""
    dated = sorted((dates[name], name) for name in names if name in dates)
    if not dated:
        raise ReleaseError("no integration/* branch on the remote: run 'Cosmyx integration' first, or give the"
                           " integration input")
    return dated[-1][1]


def version_of(integration: str) -> str:
    """The release version an integration branch name carries: integration/2.5.2-8 -> 2.5.2.8."""
    try:
        return normalize_version(integration[len(INTEGRATION_PREFIX):])
    except ReleaseError:
        raise ReleaseError(f"{integration} does not name a release version (integration/<version>): give the"
                           " version input") from None


def make_cut(integration: str, version: str, branches: Mapping[str, str]) -> Cut:
    if not integration.startswith(INTEGRATION_PREFIX):
        raise ReleaseError(f"{integration!r} is not an integration branch (integration/<version>)")
    sha = branches.get(integration)
    if not sha:
        raise ReleaseError(f"{integration} is not on the remote")
    version = normalize_version(version) if version.strip() else version_of(integration)
    branch = branch_name(version)
    existing = branches.get(branch)
    if existing is None:
        return Cut(integration, version, branch, sha, CREATE)
    if existing == sha:
        return Cut(integration, version, branch, sha, KEEP)
    raise ReleaseError(
        f"{branch} already exists on commit {existing[:12]}, not on the tip of {integration} ({sha[:12]}): a"
        f" release branch is an exact copy of its integration tip. Delete {branch} by hand if it is a leftover,"
        " or release a new version; the CI never moves or deletes a release branch")
