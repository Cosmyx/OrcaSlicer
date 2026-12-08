"""Rebase the open pull requests to DEV onto the regenerated DEV (decision 0246).

Each pull request whose branch lives in this repository and is not replayed on
DEV is rebased with `git rebase --rebase-merges --onto DEV DEV-previous` in a
scratch working tree, rerere off. Any stop of the rebase is a conflict: the
branch is left untouched and reported. A clean result is pushed with a lease on
the tip that was rebased, so a push made meanwhile by someone else wins.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from common import CosmyxCIError
from sync_lib import replay_list
from sync_lib.github import PullRequest
from sync_lib.gitops import Remote, WorkRepo

BASE_REF = "refs/cosmyx/base"
PREVIOUS_REF = "refs/cosmyx/previous"


@dataclass(frozen=True)
class Conflict:
    pull: PullRequest
    reason: str
    files: Tuple[str, ...] = ()


@dataclass
class Outcome:
    skipped_reason: Optional[str] = None
    rebased: List[PullRequest] = field(default_factory=list)
    conflicts: List[Conflict] = field(default_factory=list)
    # (pull request, why it was left alone without being a conflict)
    left: List[Tuple[PullRequest, str]] = field(default_factory=list)


def _pr_ref(pull: PullRequest) -> str:
    return f"refs/cosmyx/pr/{pull.number}"


def fetch_pulls(repo: WorkRepo, origin: Remote, pulls: Sequence[PullRequest]) -> List[PullRequest]:
    """Fetch every PR branch; those deleted meanwhile are dropped."""
    if not pulls:
        return []
    batch = [f"+refs/heads/{p.branch}:{_pr_ref(p)}" for p in pulls]
    if repo.git(["fetch", "-q", "--no-tags", "--no-write-fetch-head", origin.url, *batch],
                check=False, env=origin.env).returncode == 0:
        return list(pulls)
    fetched = []
    for pull, spec in zip(pulls, batch):
        if repo.git(["fetch", "-q", "--no-tags", "--no-write-fetch-head", origin.url, spec],
                    check=False, env=origin.env).returncode == 0:
            fetched.append(pull)
    return fetched


def _rebase(repo: WorkRepo, head: str) -> Tuple[bool, Tuple[str, ...]]:
    """Rebase `head` (detached); (True, ()) when clean, else (False, conflicted files)."""
    repo.git(["checkout", "-q", "-f", "--detach", head])
    completed = repo.git(["-c", "rerere.enabled=false", "rebase", "-q", "--rebase-merges",
                          "--onto", BASE_REF, PREVIOUS_REF], check=False)
    if completed.returncode == 0:
        return True, ()
    files = tuple(sorted(set(repo.out(["diff", "--name-only", "--diff-filter=U"], check=False).split("\n")) - {""}))
    repo.git(["rebase", "--abort"], check=False)
    return False, files


def rebase_pulls(repo: WorkRepo, origin: Remote, pulls: Sequence[PullRequest], repository: str,
                 base: str, previous: str, dry_run: bool) -> Outcome:
    heads = repo.remote_heads(origin, [base, previous])
    if heads[base] is None:
        raise CosmyxCIError(f"{base} does not exist on the repository; run the regeneration first.")
    if heads[previous] is None:
        return Outcome(skipped_reason=f"{previous} does not exist yet, so there is nothing to rebase from")
    repo.fetch_branches(origin, {base: BASE_REF, previous: PREVIOUS_REF})
    completed = repo.git(["show", f"{BASE_REF}:{replay_list.REPLAY_PATH}"], check=False)
    if completed.returncode != 0:
        return Outcome(skipped_reason=f"{base} has no {replay_list.REPLAY_PATH}")
    listed = replay_list.parse(completed.stdout)
    if not listed.rebase_prs:
        return Outcome(skipped_reason=f"rebase_prs is false in {replay_list.REPLAY_PATH}")

    outcome = Outcome()
    candidates: List[PullRequest] = []
    for pull in sorted(pulls, key=lambda p: p.number):
        if (pull.head_repo or "").casefold() != repository.casefold():
            outcome.left.append((pull, "branch is in another repository"))
        elif pull.branch in listed.branches:
            outcome.left.append((pull, "branch is replayed on DEV"))
        else:
            candidates.append(pull)
    fetched = fetch_pulls(repo, origin, candidates)
    for pull in candidates:
        if pull not in fetched:
            outcome.left.append((pull, "branch could not be fetched (deleted meanwhile?)"))
    base_sha = repo.rev(BASE_REF)
    assert base_sha is not None
    for pull in fetched:
        head = repo.rev(_pr_ref(pull))
        assert head is not None
        if repo.is_ancestor(base_sha, head):
            outcome.left.append((pull, f"already on {base}"))
            continue
        if not repo.is_ancestor(PREVIOUS_REF, head):
            outcome.conflicts.append(Conflict(pull, f"not based on {previous}: rebase it by hand onto {base}"))
            continue
        clean, files = _rebase(repo, head)
        if not clean:
            outcome.conflicts.append(Conflict(pull, "rebase stopped", files))
            continue
        new = repo.rev("HEAD")
        assert new is not None
        if new == base_sha:
            outcome.left.append((pull, f"no commit of its own on top of {base}; not pushed"))
            continue
        if not dry_run:
            ok, message = repo.push(origin, [f"{new}:refs/heads/{pull.branch}"],
                                    leases=[(f"refs/heads/{pull.branch}", head)])
            if not ok:
                outcome.left.append((pull, "branch moved during the run; rebased on the next run"))
                continue
        outcome.rebased.append(pull)
    return outcome
