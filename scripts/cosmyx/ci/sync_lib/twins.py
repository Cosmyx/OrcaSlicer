"""Twin CI branches: one CI per upstream base (decision 0254).

`ci/cosmyx` is the CI of the target that follows upstream `main`. A target
pinned to a release tag replays a twin of it, named in the targets file by
the target's `twin_of` key (`ci/cosmyx-dev`, twin of `ci/cosmyx`, for DEV);
the name never carries the tag, so moving the target to a new tag keeps the
branch. A twin is, in order:

1. the upstream reference's commit and its rename commit (the sync's own,
   with no replay recorded);
2. every CI commit of its source branch (the commits after the source's
   rename commit), replayed with the sync's own replay code, so each carries
   `Cosmyx-Replayed-From: <source sha>`;
3. the twin's adaptation commits, which adjust the CI to the upstream
   reference's build scripts: every other commit, made with ordinary commits
   on the twin (through its pull request). The trailer
   `Cosmyx-Twin-Adaptation: <twin>` may document one; when present it must
   name this twin.

A merge commit is refused, and so are replayed commits that repeat a source
commit or are out of the source's order (a rebuilt twin rebased onto the old
one): the rebuild could not tell them apart. This module finds a twin's
source, lists the CI commits a twin has not replayed yet, and rebuilds a
twin; it never pushes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Set, Tuple

from common import EXIT_FAILED, CosmyxCIError
from sync_lib import regenerate as regen
from sync_lib import targets as targets_lib
from sync_lib import trailers
from sync_lib.gitops import WorkRepo, list_tree

ADAPTATION = "Cosmyx-Twin-Adaptation"

# (sha, parents, message), oldest first.
Record = Tuple[str, List[str], str]


def _failed(message: str) -> CosmyxCIError:
    return CosmyxCIError(message, exit_code=EXIT_FAILED)


def is_full_sha(name: str) -> bool:
    return len(name) == 40 and all(ch in "0123456789abcdef" for ch in name)


def source_of(config: targets_lib.SyncConfig, twin: str) -> Optional[Tuple[str, targets_lib.Target]]:
    """(source branch, twin's target) when a target replays `twin` last and names its source in `twin_of`."""
    for target in config.targets:
        if target.twin_of is not None and target.twin == twin:
            return target.twin_of, target
    return None


def is_rename_record(message: str) -> bool:
    """A rename commit of the sync (a replayed commit that copied the trailer does not count)."""
    return trailers.is_rename(message) and not trailers.values(message, trailers.REPLAYED_FROM)


def since_rename(repo: WorkRepo, ref: str, label: str) -> Optional[List[Record]]:
    """First-parent commits after the newest rename commit of `ref`, oldest first.

    None when the history held in `repo` has no rename commit (a shallow fetch
    may need to go deeper). A merge in the range is refused: twins replay
    linear history only.
    """
    records = regen.log_records(repo, ["--first-parent", ref])
    for index, (sha, parents, message) in enumerate(records):
        if is_rename_record(message):
            commits = records[:index]
            merges = [c for c, p, _ in commits if len(p) > 1]
            if merges:
                raise _failed(f"{label} has merge commits ({', '.join(m[:12] for m in merges)}); a twin replays "
                              "linear history only.")
            return list(reversed(commits))
    return None


def replayed_sources(commits: Sequence[Record]) -> Set[str]:
    return {value for _, _, message in commits for value in trailers.values(message, trailers.REPLAYED_FROM)}


def adaptations(commits: Sequence[Record], twin: str) -> List[Record]:
    """The twin's adaptation commits, oldest first: every commit that is not a replayed CI commit.

    The optional trailer `Cosmyx-Twin-Adaptation` must name this twin when present.
    """
    found: List[Record] = []
    for record in commits:
        sha, _, message = record
        if trailers.values(message, trailers.REPLAYED_FROM):
            continue
        marks = trailers.values(message, ADAPTATION)
        if marks and twin not in marks:
            raise _failed(f"{sha[:12]} on {twin} is marked {ADAPTATION}: {', '.join(marks)}, not {twin}. "
                          f"Fix its trailer before rebuilding.")
        found.append(record)
    return found


def check_replayed(twin_commits: Sequence[Record], source_commits: Sequence[Record], twin: str) -> None:
    """Refuse a twin whose replayed commits repeat a source commit or are out of the source's order.

    Both happen when a rebuilt twin is rebased onto the old one (a rebase-merged
    pull request): the next rebuild would apply the CI twice. Replayed commits
    whose source commit is gone (the source was rewritten) are left out of the
    order check; the rebuild replays the source again anyway.
    """
    seen: Set[str] = set()
    order = {sha: index for index, (sha, _, _) in enumerate(source_commits)}
    last = -1
    for sha, _, message in twin_commits:
        for value in trailers.values(message, trailers.REPLAYED_FROM):
            if value in seen:
                raise _failed(f"{sha[:12]} on {twin} replays {value[:12]} a second time; the twin was rebased "
                              "onto an older copy of itself. Rebuild it (twin-rebuild) from its last good tip.")
            seen.add(value)
            position = order.get(value)
            if position is None:
                continue
            if position < last:
                raise _failed(f"{sha[:12]} on {twin} replays {value[:12]} out of its source's order. Rebuild "
                              "it (twin-rebuild) from its last good tip.")
            last = position


def missing(source_commits: Sequence[Record], twin_commits: Sequence[Record]) -> List[Record]:
    """The source's CI commits the twin has not replayed, oldest first."""
    done = replayed_sources(twin_commits)
    return [record for record in source_commits if record[0] not in done]


@dataclass
class Rebuilt:
    tip: str
    rename: str
    replayed: int
    adapted: List[Tuple[str, str]]  # (old sha, new sha)


@dataclass
class Conflict:
    partial: str  # tip rebuilt so far, before the adaptation that does not apply
    commit: str
    subject: str
    files: List[str]
    remaining: List[str]  # adaptations still to apply after `commit`, oldest first


def _reapply(repo: WorkRepo, tip: str, commit: str) -> Tuple[Optional[str], List[str]]:
    """(new commit, []) for `commit` re-applied on `tip` by a three-way merge, or (None, conflicted files)."""
    # The scratch repository is bare: read the tip's .gitattributes (merge=union, decision 0261).
    done = repo.git(["-c", f"attr.tree={tip}", "merge-tree", "--write-tree", "--name-only", "--no-messages",
                     f"--merge-base={commit}^", tip, commit], check=False)
    lines = [line for line in done.stdout.splitlines() if line]
    if done.returncode == 1:
        return None, sorted(set(lines[1:]))
    if done.returncode != 0:
        raise _failed(f"git merge-tree failed on {commit[:12]}: {done.stderr.strip()}")
    # Same author, committer and dates: rebuilding an unchanged twin gives the same commits.
    out = repo.git(["log", "-1", "--date=raw", "--format=%an%x00%ae%x00%ad%x00%cn%x00%ce%x00%cd%x00%B",
                    commit]).stdout
    an, ae, ad, cn, ce, cd, message = out.split("\0", 6)
    env = {"GIT_AUTHOR_NAME": an, "GIT_AUTHOR_EMAIL": ae, "GIT_AUTHOR_DATE": f"@{ad}",
           "GIT_COMMITTER_NAME": cn, "GIT_COMMITTER_EMAIL": ce, "GIT_COMMITTER_DATE": f"@{cd}"}
    # %B plus log's own line end: keep the message's single final newline, as git commit writes it.
    message = message.rstrip("\n") + "\n"
    return repo.out(["commit-tree", lines[0], "-p", tip, "-F", "-"], input_text=message, env=env), []


def rebuild(repo: WorkRepo, upstream: str, source: Tuple[str, str], twin: Tuple[str, str],
            decisions_tips: Sequence[Tuple[str, str]] = ()) -> "Rebuilt | Conflict":
    """Twin = upstream -> rename -> source CI commits replayed -> twin adaptations re-applied unchanged.

    `source` and `twin` are (branch, tip). The result only lives in `repo`.
    """
    source_branch, source_tip = source
    twin_branch, twin_tip = twin
    source_commits = since_rename(repo, source_tip, source_branch)
    if source_commits is None:
        raise _failed(f"{source_branch} has no rename commit from the sync; it is not a CI branch.")
    twin_commits = since_rename(repo, twin_tip, twin_branch)
    if twin_commits is None:
        raise _failed(f"{twin_branch} has no rename commit from the sync; it is not a twin CI branch.")
    check_replayed(twin_commits, source_commits, twin_branch)
    adapted = adaptations(twin_commits, twin_branch)

    rename = regen.make_rename_commit(repo, upstream, [])
    replayer = regen.Replayer(repo, regen.UpstreamPaths(list_tree(repo, rename)),
                              regen.allowed_decisions(repo, [*decisions_tips, (source_branch, source_tip)]))
    tip = rename
    for sha, _, _ in source_commits:
        tip = replayer.apply(tip, source_branch, sha)
    done: List[Tuple[str, str]] = []
    for index, (sha, _, message) in enumerate(adapted):
        new, files = _reapply(repo, tip, sha)
        if new is None:
            return Conflict(tip, sha, message.split("\n", 1)[0], files, [c for c, _, _ in adapted[index + 1:]])
        done.append((sha, new))
        tip = new
    return Rebuilt(tip, rename, len(source_commits), done)
