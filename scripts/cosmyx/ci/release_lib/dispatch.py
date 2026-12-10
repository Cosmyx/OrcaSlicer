"""Start of the release build by "Cosmyx release" (decision 0251).

release.yml does not call build.yml: a called workflow runs in the caller's
context, so its checkouts default to the caller's commit and its run number
is the caller's counter, which breaks the profile version of decision 0250.
release.yml dispatches build.yml instead (REST `workflow_dispatch`) on the
release branch, and build.yml runs as any dispatched build: its own ref, its
own run number. A run started with the workflow token has
`github-actions[bot]` as its actor; build.yml's publisher gate then checks
the release.yml run named by the `release_run` input (check_release_run).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Mapping, Sequence

from release_lib.plan import BRANCH_PREFIX, ReleaseError, check_publisher

BUILD_WORKFLOW = "build.yml"
RELEASE_WORKFLOW_PATH = ".github/workflows/release.yml"
# The actor of a run started with the workflow token (GITHUB_TOKEN).
WORKFLOW_BOT = "github-actions[bot]"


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
    It must be a dispatched run of release.yml whose actor and triggering
    actor are both listed in RELEASE_PUBLISHER; returns its triggering actor.
    """
    path = str(run.get("path") or "").split("@", 1)[0]
    if path != RELEASE_WORKFLOW_PATH or run.get("event") != "workflow_dispatch":
        raise ReleaseError(f"run {run.get('id')} is not a dispatched {RELEASE_WORKFLOW_PATH} run: a release build"
                           f" started by {WORKFLOW_BOT} must come from 'Cosmyx release'")
    logins: list[str] = []
    for key in ("actor", "triggering_actor"):
        who = run.get(key)
        logins.append(str(who.get("login") or "") if isinstance(who, dict) else "")
    for login in logins:
        check_publisher(login, listed)
    return logins[-1]


def unique(actors: Sequence[str]) -> list[str]:
    seen: list[str] = []
    for actor in actors:
        if actor not in seen:
            seen.append(actor)
    return seen
