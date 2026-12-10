"""Start of the release build by "Cosmyx release" (decision 0251).

release.yml does not call build.yml: a called workflow runs in the caller's
context, so its checkouts default to the caller's commit and its run number
is the caller's counter, which breaks the profile version of decision 0250.
release.yml dispatches build.yml instead (REST `workflow_dispatch`) on the
release branch, and build.yml runs as any dispatched build: its own ref, its
own run number. A run started with the workflow token has
`github-actions[bot]` as its actor; build.yml's publisher gate then checks
the release.yml run named by the `release_run` input (check_run_id,
check_release_run, check_release_window).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Mapping, Sequence

from release_lib.plan import BRANCH_PREFIX, ReleaseError, check_publisher

BUILD_WORKFLOW = "build.yml"
RELEASE_WORKFLOW_PATH = ".github/workflows/release.yml"
# The actor of a run started with the workflow token (GITHUB_TOKEN).
WORKFLOW_BOT = "github-actions[bot]"
# Run states of a release.yml run that may have dispatched a build: still
# running, or ended in success (its dispatch is the last step of its job).
ACTIVE_STATUSES = ("in_progress", "queued")
_RUN_ID = re.compile(r"[0-9]+")


@dataclass(frozen=True)
class Started:
    run_id: str  # empty when GitHub did not return the run
    url: str  # the run page, or the build.yml runs of the branch when unknown


def build_inputs(version: str, dry_run: bool, release_run: str) -> dict[str, str]:
    """The workflow_dispatch inputs of build.yml for a release build."""
    return {"os": "all", "mode": "release", "dry_run": "true" if dry_run else "false",
            "release_version": version, "release_run": release_run}


def dispatch_args(repo: str, ref: str, inputs: Mapping[str, str]) -> list[str]:
    """`gh api` arguments that dispatch build.yml on `ref` and ask for the new run's details."""
    branch = ref[len(BRANCH_PREFIX):] if ref.startswith(BRANCH_PREFIX) else ref
    if not branch:
        raise ReleaseError(f"{ref!r} names no branch to build")
    args = ["api", "-X", "POST", f"repos/{repo or '{owner}/{repo}'}/actions/workflows/{BUILD_WORKFLOW}/dispatches",
            "-f", f"ref={branch}", "-F", "return_run_details=true"]
    for key, value in inputs.items():
        args += ["-f", f"inputs[{key}]={value}"]
    return args


def started(stdout: str, server: str, repo: str, ref: str) -> Started:
    """The dispatched run from the API answer; an answer without it gives the branch's build runs page."""
    try:
        answer = json.loads(stdout or "{}")
    except json.JSONDecodeError:
        answer = {}
    run_id = answer.get("workflow_run_id") if isinstance(answer, dict) else None
    url = answer.get("html_url") if isinstance(answer, dict) else None
    if isinstance(run_id, int) and not isinstance(run_id, bool) and isinstance(url, str) and url:
        return Started(str(run_id), url)
    branch = ref[len(BRANCH_PREFIX):] if ref.startswith(BRANCH_PREFIX) else ref
    return Started("", f"{server}/{repo}/actions/workflows/{BUILD_WORKFLOW}?query=branch%3A{branch}")


def check_release_run(run: Mapping[str, object], listed: str) -> str:
    """Accept a build started by the workflow token only for a "Cosmyx release" run of a publisher.

    `run` is the REST workflow run named by build.yml's `release_run` input.
    It must be a dispatched run of release.yml, still running or ended in
    success, whose actor and triggering actor are both listed in
    RELEASE_PUBLISHER; returns its triggering actor. A run that failed or was
    cancelled never dispatched a build.
    """
    path = str(run.get("path") or "").split("@", 1)[0]
    if path != RELEASE_WORKFLOW_PATH or run.get("event") != "workflow_dispatch":
        raise ReleaseError(f"run {run.get('id')} is not a dispatched {RELEASE_WORKFLOW_PATH} run: a release build"
                           f" started by {WORKFLOW_BOT} must come from 'Cosmyx release'")
    status, conclusion = run.get("status"), run.get("conclusion")
    if status not in ACTIVE_STATUSES and not (status == "completed" and conclusion == "success"):
        raise ReleaseError(f"'Cosmyx release' run {run.get('id')} is {status} ({conclusion}): only a run in progress"
                           " or one that succeeded can have dispatched a release build")
    logins: list[str] = []
    for key in ("actor", "triggering_actor"):
        who = run.get(key)
        logins.append(str(who.get("login") or "") if isinstance(who, dict) else "")
    for login in logins:
        check_publisher(login, listed)
    return logins[-1]


def check_run_id(value: str, what: str) -> int:
    """A workflow run id: digits only, so that it cannot reshape the API path it is put in."""
    if not isinstance(value, str) or not _RUN_ID.fullmatch(value):
        raise ReleaseError(f"{what} {value!r} is not a run id (digits only)")
    return int(value)


def check_read_back(run: Mapping[str, object], run_id: int, repo: str) -> None:
    """The run GitHub returned must be the one asked for, in this repository."""
    if not isinstance(run, Mapping) or run.get("id") != run_id or isinstance(run.get("id"), bool):
        got = run.get("id") if isinstance(run, Mapping) else None
        raise ReleaseError(f"GitHub returned run {got!r} for run {run_id}")
    owner = run.get("repository")
    if repo and isinstance(owner, Mapping) and owner.get("full_name") != repo:
        raise ReleaseError(f"run {run_id} belongs to {owner.get('full_name')!r}, not {repo}")


def _stamp(run: Mapping[str, object], *keys: str) -> datetime:
    for key in keys:
        value = run.get(key)
        if isinstance(value, str) and value:
            try:
                return datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                break
    raise ReleaseError(f"run {run.get('id')} has no valid {' or '.join(keys)}")


def check_release_window(release: Mapping[str, object], build: Mapping[str, object]) -> None:
    """The release run must have been running when this build run was created.

    The REST run carries neither the inputs nor the outputs of release.yml, so
    the build it dispatched cannot be read back from it: the time window is
    the tie. It started before the build was created and, when completed, did
    not end before it; an old release run cannot vouch for a later build.
    """
    created = _stamp(build, "created_at")
    started_at = _stamp(release, "run_started_at", "created_at")
    if started_at > created:
        raise ReleaseError(f"'Cosmyx release' run {release.get('id')} started at {started_at.isoformat()}, after"
                           f" this build run was created ({created.isoformat()}): it did not dispatch it")
    if release.get("status") == "completed":
        ended = _stamp(release, "updated_at")
        if ended < created:
            raise ReleaseError(f"'Cosmyx release' run {release.get('id')} ended at {ended.isoformat()}, before"
                               f" this build run was created ({created.isoformat()}): it did not dispatch it")


def unique(actors: Sequence[str]) -> list[str]:
    seen: list[str] = []
    for actor in actors:
        if actor not in seen:
            seen.append(actor)
    return seen
