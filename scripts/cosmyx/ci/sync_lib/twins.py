"""Twin CI branches: one CI per upstream base (decision 0254).

`ci/cosmyx` is the CI of the target that follows upstream `main`. A target
pinned to a release tag replays a twin of it, named after the tag:
`ci/cosmyx-2.5.3` for `v2.5.3`. A twin is, in order:

1. the tag's commit and its rename commit (the sync's own, with no replay
   recorded);
2. every CI commit of its source branch (the commits after the source's
   rename commit), replayed with the sync's own replay code, so each carries
   `Cosmyx-Replayed-From: <source sha>`;
3. the twin's adaptation commits, which adjust the CI to the tag's build
   scripts; each carries the trailer `Cosmyx-Twin-Adaptation: <twin branch>`.

Any other commit on a twin is refused: it could not be told apart from the
CI on a rebuild. This module finds a twin's source, lists the CI commits a
twin has not replayed yet, and rebuilds a twin; it never pushes.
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


def twin_name(source: str, tag: str) -> str:
    """The twin of `source` for an upstream tag: `ci/cosmyx` + `v2.5.3` -> `ci/cosmyx-2.5.3`."""
    return f"{source}-{tag[1:] if tag[:1] in ('v', 'V') else tag}"


def source_of(config: targets_lib.SyncConfig, twin: str) -> Optional[Tuple[str, targets_lib.Target]]:
    """(source branch, twin's target) when `twin` is the twin of a branch another target replays, else None.

    The twin is the last replayed branch of its target; its source is a branch
    another target replays, and the twin's name is the source's followed by the
    target's tag without its `v` (`twin_name`).
    """
    for target in config.targets:
        if not target.replay or target.replay[-1] != twin:
            continue
        for other in config.targets:
            if other is target:
                continue
            for branch in other.replay:
                if branch != twin and twin_name(branch, target.upstream_ref) == twin:
                    return branch, target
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
    """The twin's adaptation commits, oldest first; any commit neither replayed nor marked is refused."""
    found: List[Record] = []
    for record in commits:
        sha, _, message = record
        marks = trailers.values(message, ADAPTATION)
        if marks:
            if twin not in marks:
                raise _failed(f"{sha[:12]} on {twin} is marked {ADAPTATION}: {', '.join(marks)}, not {twin}. "
                              f"Fix its trailer before rebuilding.")
            found.append(record)
        elif not trailers.values(message, trailers.REPLAYED_FROM):
            subject = message.split("\n", 1)[0]
            raise _failed(f"{sha[:12]} on {twin} ({subject}) is neither a replayed CI commit nor marked "
                          f"'{ADAPTATION}: {twin}'. Add the trailer to an adaptation (git commit --amend), or "
                          "move a CI change to the source branch, before rebuilding.")
    return found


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
    done = repo.git(["merge-tree", "--write-tree", "--name-only", "--no-messages",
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
    """Twin = upstream -> rename -> source CI commits replayed -> twin adaptations re-applied.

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
