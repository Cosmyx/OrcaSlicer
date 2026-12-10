"""Test whether the open pull requests to a target still rebase onto it (decisions 0246, 0254).

The sync never rewrites a pull request branch: it only reports. Each pull
request whose branch lives in this repository and is not a replayed branch is
rebased in a scratch working tree, rerere off, with `--rebase-merges`, and the
result is thrown away:

- its old base is read from its own history: the newest commit of a computed
  branch it contains (a valid rename commit or a replayed commit on top of
  one). The previous branch of the target is kept for rollback only;
- a pull request stacked on another one (the open pull request whose old head
  is its nearest ancestor) is tested after it, `--onto <parent new tip>
  <parent old tip>`, and is reported as blocked when its parent conflicts.
  A parent whose rebase is empty (its change is already upstream) counts as
  absent: its children go onto the parent's new base;
- a history that merges the target into the branch (GitHub's "Update branch")
  or holds two different rename commits is never attempted: it needs a manual
  rebase.

Rebases are deterministic: the committer is the bot and the committer date is
the author date, so the same commits rebased onto the same tip always get the
same shas, and a child shares its parent's rebased commits.

Any stop of the rebase is a conflict, reported with the exact command that
rebases the branch by hand.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Collection, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

from common import BOT_EMAIL, BOT_NAME, CosmyxCIError
from sync_lib import regenerate, trailers
from sync_lib.github import PullRequest
from sync_lib.gitops import Remote, WorkRepo

BASE_REF = "refs/cosmyx/base"

# Fixed committer, whatever the runner's environment: part of the determinism rule.
REBASE_ENV = {"GIT_COMMITTER_NAME": BOT_NAME, "GIT_COMMITTER_EMAIL": BOT_EMAIL}


@dataclass(frozen=True)
class Conflict:
    pull: PullRequest
    reason: str
    files: Tuple[str, ...] = ()
    # Exact command that rebases the branch by hand, when one can be given.
    command: Optional[str] = None
    # True when the sync never attempts the rebase (rule: manual rebase needed).
    manual: bool = False
    # Pull request this one is stacked on, when it has one.
    parent: Optional[int] = None


@dataclass
class Outcome:
    skipped_reason: Optional[str] = None
    # Pull requests that rebase onto the target without conflict (nothing is pushed).
    clean: List[PullRequest] = field(default_factory=list)
    conflicts: List[Conflict] = field(default_factory=list)
    # (pull request, why it was left alone without being a conflict)
    left: List[Tuple[PullRequest, str]] = field(default_factory=list)
    # Number -> tip of the local rebase, in the scratch repository only.
    new_tips: Dict[int, str] = field(default_factory=dict)


@dataclass(frozen=True)
class DevBase:
    """What a branch holds of the DEVs it was based on."""

    # Newest DEV commit the branch contains (None: based on no regenerated DEV).
    old_base: Optional[str]
    # Why the branch needs a manual rebase, or None.
    manual: Optional[str]
    # Commits of the branch not on the current DEV.
    commits: FrozenSet[str]


def _pr_ref(pull: PullRequest) -> str:
    return f"refs/cosmyx/pr/{pull.number}"


def manual_command(base: str, old_base: str, branch: str) -> str:
    return f"git rebase --rebase-merges --onto origin/{base} {old_base} {branch}"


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


def dev_base(repo: WorkRepo, head: str) -> DevBase:
    """Read the old base of `head` from its commits that are not on the current DEV."""
    records = list(reversed(regenerate.log_records(repo, [head, f"^{BASE_REF}"])))  # parents first
    dev: Set[str] = set()
    renames: List[str] = []
    for sha, parents, message in records:
        if trailers.is_rename(message) and regenerate.is_valid_rename(repo, sha, parents, message):
            dev.add(sha)
            renames.append(sha)
        elif len(parents) == 1 and parents[0] in dev and trailers.values(message, trailers.REPLAYED_FROM):
            dev.add(sha)
    commits = frozenset(sha for sha, _, _ in records)
    # The DEV commit the branch's own work sits on, along its first parents.
    first_parent_base = next((sha for sha in repo.out(["rev-list", "--first-parent", head, f"^{BASE_REF}"]).split()
                              if sha in dev), None)
    has_child = {parents[0] for sha, parents, _ in records if sha in dev and parents}
    tips = [sha for sha, _, _ in records if sha in dev and sha not in has_child]
    manual = None
    merged = [sha for sha, parents, _ in records if sha not in dev and any(p in dev for p in parents[1:])]
    if merged:
        manual = f"it merges a DEV into the branch ({', '.join(m[:12] for m in merged)}), as GitHub's Update branch does"
    elif len(renames) > 1:
        manual = f"it holds {len(renames)} different rename commits ({', '.join(r[:12] for r in renames)})"
    elif len(tips) > 1:
        manual = f"it is based on several DEV commits ({', '.join(t[:12] for t in tips)})"
    old_base = first_parent_base if manual else (tips[0] if tips else None)
    if manual and old_base is None and tips:
        old_base = tips[-1]
    return DevBase(old_base, manual, commits)


def _rebase(repo: WorkRepo, head: str, onto: str, cut: str) -> Tuple[bool, Tuple[str, ...]]:
    """Rebase `head` (detached) as `--onto onto cut`; (True, ()) when clean, else (False, conflicted files)."""
    repo.git(["checkout", "-q", "-f", "--detach", head])
    # --committer-date-is-author-date (git 2.29+, merges included) with a fixed
    # committer makes the result depend on the commits and `onto` only.
    completed = repo.git(["-c", "rerere.enabled=false", "rebase", "-q", "--rebase-merges",
                          "--committer-date-is-author-date", "--onto", onto, cut], check=False, env=REBASE_ENV)
    if completed.returncode == 0:
        return True, ()
    files = tuple(sorted(set(repo.out(["diff", "--name-only", "--diff-filter=U"], check=False).split("\n")) - {""}))
    repo.git(["rebase", "--abort"], check=False)
    return False, files


def eligible(pulls: Sequence[PullRequest], base: str) -> List[PullRequest]:
    """Pull requests whose base is `base` (or unknown), or the head branch of another eligible one."""
    chosen: Dict[int, PullRequest] = {p.number: p for p in pulls if p.base in (None, base)}
    while True:
        heads = {p.branch for p in chosen.values()}
        more = [p for p in pulls if p.number not in chosen and p.base in heads]
        if not more:
            return sorted(chosen.values(), key=lambda p: p.number)
        chosen.update((p.number, p) for p in more)


def find_parents(heads: Dict[int, str], infos: Dict[int, DevBase]) -> Dict[int, Optional[int] | str]:
    """Parent pull request of each one: the open PR whose old head is its nearest ancestor.

    The value is a PR number, None for a stack root, or a reason string when the
    branch sits on several open pull requests that do not form one stack.
    """
    result: Dict[int, Optional[int] | str] = {}
    for number, info in infos.items():
        ancestors = [other for other in infos
                     if other != number and heads[other] != heads[number] and heads[other] in info.commits]
        nearest = [a for a in ancestors if all(b == a or heads[b] in infos[a].commits for b in ancestors)]
        if not ancestors:
            result[number] = None
        elif len(nearest) == 1:
            result[number] = nearest[0]
        else:
            result[number] = ("it is stacked on several pull requests that are not stacked on one another ("
                              + ", ".join(f"#{a}" for a in sorted(ancestors)) + ")")
    return result


def _stack_order(numbers: Sequence[int], parents: Dict[int, Optional[int] | str]) -> List[int]:
    """Parents before children, then by number."""
    def depth(number: int) -> int:
        seen = 0
        parent = parents.get(number)
        while isinstance(parent, int) and seen <= len(numbers):
            seen += 1
            parent = parents.get(parent)
        return seen

    return sorted(numbers, key=lambda n: (depth(n), n))


def test_pulls(repo: WorkRepo, origin: Remote, pulls: Sequence[PullRequest], repository: str,
               base: str, previous: str, replayed: Collection[str],
               base_source: Optional[Tuple[Remote, str]] = None) -> Outcome:
    """Rebase every eligible pull request onto `base` in the scratch tree; push nothing.

    `base_source` (remote, ref) gives the target's tip to test against when it
    is not (yet) the fork's branch: a dry run of a manual rebuild.
    """
    heads = repo.remote_heads(origin, [base, previous])
    if heads[base] is None and base_source is None:
        raise CosmyxCIError(f"{base} does not exist on the repository; run the regeneration first.")
    if heads[previous] is None and (base_source is None or heads[base] is None):
        # Only one computed tip so far: no branch can be on an older one.
        return Outcome(skipped_reason=f"{previous} does not exist yet, so there is nothing to rebase from")
    if base_source is None:
        repo.fetch_branches(origin, {base: BASE_REF})
    else:
        repo.fetch(base_source[0], [f"+{base_source[1]}:{BASE_REF}"])

    outcome = Outcome()
    candidates: List[PullRequest] = []
    for pull in eligible(pulls, base):
        if (pull.head_repo or "").casefold() != repository.casefold():
            outcome.left.append((pull, "branch is in another repository"))
        elif pull.branch in replayed:
            outcome.left.append((pull, "branch is replayed by the sync"))
        else:
            candidates.append(pull)
    fetched = fetch_pulls(repo, origin, candidates)
    for pull in candidates:
        if pull not in fetched:
            outcome.left.append((pull, "branch could not be fetched (deleted meanwhile?)"))
    base_sha = repo.rev(BASE_REF)
    assert base_sha is not None

    by_number: Dict[int, PullRequest] = {}
    old_heads: Dict[int, str] = {}
    infos: Dict[int, DevBase] = {}
    for pull in fetched:
        head = repo.rev(_pr_ref(pull))
        assert head is not None
        if repo.is_ancestor(base_sha, head):
            outcome.left.append((pull, f"already on {base}"))
            continue
        info = dev_base(repo, head)
        if info.old_base == head and not info.manual:
            outcome.left.append((pull, f"no commit of its own on top of {base}; not pushed"))
            continue
        by_number[pull.number], old_heads[pull.number], infos[pull.number] = pull, head, info
    parents = find_parents(old_heads, infos)

    # Number -> local new tip of every branch that rebased cleanly.
    new_tips = outcome.new_tips
    failed: Set[int] = set()
    for number in _stack_order(list(by_number), parents):
        pull, head, info, parent = by_number[number], old_heads[number], infos[number], parents[number]
        stacked_on = parent if isinstance(parent, int) else None
        if info.manual or isinstance(parent, str):
            why = info.manual or parent
            command = manual_command(base, info.old_base, pull.branch) if info.old_base else None
            outcome.conflicts.append(Conflict(pull, f"needs a manual rebase: {why}", command=command, manual=True,
                                              parent=stacked_on))
            failed.add(number)
            continue
        if parent is not None:
            if parent not in new_tips:
                failed.add(number)
                if parent in failed:
                    outcome.conflicts.append(Conflict(pull, f"blocked by #{parent}", parent=stacked_on))
                else:
                    outcome.left.append((pull, f"blocked by #{parent}, which was not rebased in this run"))
                continue
            onto, cut = new_tips[parent], old_heads[parent]
            command = (f"git rebase --rebase-merges --onto origin/{by_number[parent].branch} "
                       f"{cut} {pull.branch}")
        elif info.old_base is None:
            outcome.conflicts.append(Conflict(pull, f"not based on a regenerated {base}: rebase it by hand onto "
                                                    f"{base}"))
            failed.add(number)
            continue
        else:
            onto, cut = base_sha, info.old_base
            command = manual_command(base, cut, pull.branch)
        clean, files = _rebase(repo, head, onto, cut)
        if not clean:
            outcome.conflicts.append(Conflict(pull, "rebase stopped", files, command=command, parent=stacked_on))
            failed.add(number)
            continue
        new = repo.rev("HEAD")
        assert new is not None
        if new == onto:
            # Its change is already upstream: the branch counts as absent and
            # its children go onto `onto` (DEV or the nearest non-empty parent).
            outcome.left.append((pull, f"no commit of its own on top of {base}; not pushed"))
            new_tips[number] = new
            continue
        new_tips[number] = new
        outcome.clean.append(pull)
    outcome.clean.sort(key=lambda p: p.number)
    return outcome
