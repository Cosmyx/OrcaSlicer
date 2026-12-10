"""Compute a target = upstream commit -> rename commit -> replayed commits (decisions 0245, 0254).

Everything happens with plumbing in a scratch repository: no working tree, no
merge, so the result depends only on the inputs. Given the same upstream
commit and the same branch tips, the computed branch has the same sha: the rename
commit takes the upstream commit's date, and every replayed commit keeps its
author, author date and committer date (only the committer becomes the bot).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Collection, Dict, List, Optional, Sequence, Set, Tuple

from common import EXIT_FAILED, EXIT_SAFETY, BOT_EMAIL, BOT_NAME, CosmyxCIError
from sync_lib import targets as targets_lib
from sync_lib import trailers
from sync_lib.gitops import WorkRepo, list_tree

UPSTREAM_GITHUB = ".github"
RENAMED_GITHUB = ".github_from_upstream"
SYNC_WORKFLOW = ".github/workflows/upstream-sync.yml"
DEV_WORKFLOW = ".github/workflows/dev.yml"
BUILD_WORKFLOW = ".github/workflows/build.yml"
# Every target must keep them: Upstream is the default branch, so the
# schedule and the dispatched workflows (sync, Cosmyx DEV, build) are read
# from it, with its targets file; DEV carries the same CI through its twin,
# for the builds run on DEV.
REQUIRED_PATHS = (SYNC_WORKFLOW, DEV_WORKFLOW, BUILD_WORKFLOW, targets_lib.CONFIG_PATH)

# Paths a replayed commit may touch (contract 1.1; cosmyx-src/changelog/ holds
# the CosmoSlice changelogs the CI seeds and records its own entries in), plus
# the decision files whose numbers the sync targets file names under "decisions".
ALLOWED_PREFIXES = (".github/", "scripts/cosmyx/ci/", "wiki/cosmyx-ci/", "cosmyx-src/changelog/")
_DECISION_RE = re.compile(r"^wiki/decisions/([0-9]{4})-[^/]+\.md$")

ZERO_SHA = "0" * 40


@dataclass(frozen=True)
class Change:
    old_mode: str
    new_mode: str
    old_sha: str
    new_sha: str
    status: str
    path: str


@dataclass
class Result:
    dev_sha: str
    rename_sha: str
    upstream_sha: str
    replay: List[Tuple[str, str]]
    replayed: Dict[str, int]
    config: targets_lib.SyncConfig


def is_allowed(path: str, decisions: Collection[str] = ()) -> bool:
    if path.startswith(ALLOWED_PREFIXES):
        return True
    match = _DECISION_RE.match(path)
    return bool(match) and match.group(1) in decisions


def _failed(message: str) -> CosmyxCIError:
    return CosmyxCIError(message, exit_code=EXIT_FAILED)


# ---------------------------------------------------------------------------
# Rename commit
# ---------------------------------------------------------------------------


def rename_tree(repo: WorkRepo, upstream: str) -> str:
    """Upstream's tree with its top-level `.github` renamed `.github_from_upstream`."""
    out = repo.git(["ls-tree", "-z", f"{upstream}^{{tree}}"]).stdout
    entries = [e for e in out.split("\0") if e]
    renamed: List[str] = []
    for entry in entries:
        meta, _, name = entry.partition("\t")
        if name == RENAMED_GITHUB:
            raise _failed(f"Upstream {upstream[:12]} already has {RENAMED_GITHUB}/; the rename cannot be "
                          "computed. Pick another folder name in sync_lib/regenerate.py and in decision 0245.")
        renamed.append(f"{meta}\t{RENAMED_GITHUB if name == UPSTREAM_GITHUB else name}")
    # mktree sorts its input, so the renamed entry lands in git's order.
    return repo.out(["mktree", "-z"], input_text="".join(e + "\0" for e in renamed))


def _commit_dates(repo: WorkRepo, commit: str) -> Tuple[str, str, str, str, str]:
    """(author name, author email, author date, committer date, message) of a commit."""
    out = repo.git(["log", "-1", "--date=raw", "--format=%an%x00%ae%x00%ad%x00%cd%x00%B", commit]).stdout
    name, email, adate, cdate, message = out.split("\0", 4)
    return name, email, adate, cdate, message


def make_rename_commit(repo: WorkRepo, upstream: str, replay: Sequence[Tuple[str, str]]) -> str:
    _, _, _, cdate, _ = _commit_dates(repo, upstream)
    env = {
        "GIT_AUTHOR_NAME": BOT_NAME, "GIT_AUTHOR_EMAIL": BOT_EMAIL, "GIT_AUTHOR_DATE": f"@{cdate}",
        "GIT_COMMITTER_NAME": BOT_NAME, "GIT_COMMITTER_EMAIL": BOT_EMAIL, "GIT_COMMITTER_DATE": f"@{cdate}",
    }
    tree = rename_tree(repo, upstream)
    return repo.out(["commit-tree", tree, "-p", upstream, "-F", "-"],
                    input_text=trailers.rename_message(upstream, replay), env=env)


# ---------------------------------------------------------------------------
# Replay
# ---------------------------------------------------------------------------


class UpstreamPaths:
    """Case-insensitive view of the renamed upstream tree, to refuse colliding paths."""

    def __init__(self, files: Sequence[str]) -> None:
        self.files: Set[str] = set()
        self.dirs: Set[str] = set()
        for path in files:
            folded = path.casefold()
            self.files.add(folded)
            for parent in PurePosixPath(folded).parents:
                if str(parent) != ".":
                    self.dirs.add(str(parent))

    def collides(self, path: str) -> bool:
        folded = path.casefold()
        if folded in self.files or folded in self.dirs:
            return True
        return any(str(parent) in self.files for parent in PurePosixPath(folded).parents)


def log_records(repo: WorkRepo, revs: Sequence[str]) -> List[Tuple[str, List[str], str]]:
    """[(sha, parents, message)] of `git log --topo-order <revs>`, newest first."""
    out = repo.git(["log", "--topo-order", "--format=%H%x00%P%x00%B%x1e", *revs]).stdout
    records = []
    for record in out.split("\x1e"):
        record = record.lstrip("\n")
        if not record:
            continue
        sha, parents, message = record.split("\0", 2)
        records.append((sha, parents.split(), message))
    return records


def _has_sync_trailer(message: str) -> bool:
    return any(name.startswith("Cosmyx-") for name, _ in trailers.parse(message))


def is_valid_rename(repo: WorkRepo, commit: str, parents: Sequence[str], message: str) -> bool:
    """True when `commit` is a rename commit, not just a commit carrying its trailer (contract 1.5).

    The trailer counts only on a commit with one parent that is an upstream
    commit and whose tree is exactly the computed rename of that parent. An
    upstream commit is one that carries no `Cosmyx-*` trailer and whose tree has
    neither `.github_from_upstream` nor a sync configuration. A replayed commit (it
    carries `Cosmyx-Replayed-From`) is never the rename commit.
    """
    if not trailers.is_rename(message) or trailers.values(message, trailers.REPLAYED_FROM):
        return False
    if len(parents) != 1:
        return False
    parent = parents[0]
    parent_info = repo.git(["log", "-1", "--format=%B", parent], check=False)
    if parent_info.returncode != 0 or _has_sync_trailer(parent_info.stdout):
        return False
    for path in (targets_lib.CONFIG_PATH, targets_lib.LEGACY_PATH):
        if repo.git(["cat-file", "-e", f"{parent}:{path}"], check=False).returncode == 0:
            return False
    try:
        expected = rename_tree(repo, parent)
    except CosmyxCIError:
        return False
    return expected == repo.out(["rev-parse", f"{commit}^{{tree}}"])


def replay_range(repo: WorkRepo, branch: str, tip: str, upstream: str) -> List[str]:
    """Commits of `branch` to replay, oldest first (contract 1.5).

    Everything up to the newest valid rename commit belongs to upstream or to
    an older DEV (an upstream force-push moves the merge base below it), so the
    range is sliced there first; only the sliced range must be free of merges.
    """
    base = repo.git(["merge-base", tip, upstream], check=False).stdout.strip()
    if not base:
        raise _failed(f"{branch} shares no history with upstream; it cannot be replayed.")
    start = base
    for commit, parents, message in log_records(repo, [f"{base}..{tip}"]):
        if trailers.is_rename(message) and is_valid_rename(repo, commit, parents, message):
            start = commit
            break
    merges = repo.out(["rev-list", "--merges", f"{start}..{tip}"])
    if merges:
        raise _failed(f"{branch} has merge commits ({', '.join(m[:12] for m in merges.split())}); DEV replays "
                      f"linear history only. Rebase {branch} onto its upstream base without merges.")
    return repo.out(["rev-list", "--reverse", "--topo-order", f"{start}..{tip}"]).split()


def _changes(repo: WorkRepo, parent: str, commit: str) -> List[Change]:
    out = repo.git(["diff-tree", "-r", "-z", "--raw", "--no-renames", "--no-commit-id", parent, commit]).stdout
    fields = out.split("\0")
    changes: List[Change] = []
    index = 0
    while index + 1 < len(fields) and fields[index].startswith(":"):
        old_mode, new_mode, old_sha, new_sha, status = fields[index][1:].split(" ")
        changes.append(Change(old_mode, new_mode, old_sha, new_sha, status[0], fields[index + 1]))
        index += 2
    return changes


class Replayer:
    """Applies replayed commits on top of the rename commit through a private index."""

    def __init__(self, repo: WorkRepo, upstream_files: UpstreamPaths, decisions: Sequence[str] = ()) -> None:
        self.repo = repo
        self.upstream = upstream_files
        self.decisions = tuple(decisions)
        # Mode and blob of every path the replay wrote so far; anything else is
        # absent (the replayed paths never exist upstream).
        self.state: Dict[str, Tuple[str, str]] = {}

    def check(self, branch: str, commit: str, changes: Sequence[Change]) -> None:
        short = f"{branch} {commit[:12]}"
        for change in changes:
            if not is_allowed(change.path, self.decisions):
                listed = ", ".join(self.decisions) or "none"
                raise _failed(f"{short} touches {change.path}, outside the paths the sync may replay "
                              "(.github/, scripts/cosmyx/ci/, wiki/cosmyx-ci/, and the wiki/decisions files "
                              f"whose numbers {targets_lib.CONFIG_PATH} lists under \"decisions\": {listed}). "
                              "Move the change to an allowed path or out of the replayed branch, or add a CI "
                              "decision's number to that list on the replayed branch.")
            if self.upstream.collides(change.path):
                raise _failed(f"{short} touches {change.path}, which upstream has (paths compared without "
                              "case). A replayed commit may only add paths upstream does not have.")
            before = self.state.get(change.path)
            expected = None if change.old_sha == ZERO_SHA else (change.old_mode, change.old_sha)
            if before != expected:
                raise _failed(f"{short} does not apply: {change.path} differs from what the commit expects. "
                              "Rebase the branch so its commits apply in order.")

    def apply(self, tip: str, branch: str, commit: str) -> str:
        parent = self.repo.out(["rev-parse", f"{commit}^"])
        changes = _changes(self.repo, parent, commit)
        self.check(branch, commit, changes)
        lines = []
        for change in changes:
            if change.new_sha == ZERO_SHA:
                lines.append(f"0 {ZERO_SHA}\t{change.path}\0")
            else:
                lines.append(f"{change.new_mode} {change.new_sha}\t{change.path}\0")
        index_env = {"GIT_INDEX_FILE": str(self.repo.path / "cosmyx-sync.index")}
        self.repo.git(["read-tree", f"{tip}^{{tree}}"], env=index_env)
        if lines:
            self.repo.git(["update-index", "-z", "--index-info"], input_text="".join(lines), env=index_env)
        tree = self.repo.out(["write-tree"], env=index_env)
        for change in changes:
            if change.new_sha == ZERO_SHA:
                self.state.pop(change.path, None)
            else:
                self.state[change.path] = (change.new_mode, change.new_sha)
        name, email, adate, cdate, message = _commit_dates(self.repo, commit)
        env = {
            "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_AUTHOR_DATE": f"@{adate}",
            "GIT_COMMITTER_NAME": BOT_NAME, "GIT_COMMITTER_EMAIL": BOT_EMAIL, "GIT_COMMITTER_DATE": f"@{cdate}",
        }
        new_message = trailers.add(message, trailers.REPLAYED_FROM, commit)
        return self.repo.out(["commit-tree", tree, "-p", tip, "-F", "-"], input_text=new_message, env=env)


# ---------------------------------------------------------------------------
# Whole DEV
# ---------------------------------------------------------------------------


def read_config(repo: WorkRepo, commit: str) -> Optional[targets_lib.SyncConfig]:
    completed = repo.git(["show", f"{commit}:{targets_lib.CONFIG_PATH}"], check=False)
    if completed.returncode != 0:
        return None
    return targets_lib.parse(completed.stdout)


def safety_check(repo: WorkRepo, tip: str) -> targets_lib.SyncConfig:
    """Refuse (exit 3) a computed branch that would stop the next sync."""
    for path in REQUIRED_PATHS:
        if repo.git(["cat-file", "-e", f"{tip}:{path}"], check=False).returncode != 0:
            raise CosmyxCIError(f"Refusing to push {tip[:12]}: it has no {path}, so the next sync or "
                                "dispatch could not run. Restore it on the replayed branch.", exit_code=EXIT_SAFETY)
    config = read_config(repo, tip)
    assert config is not None
    return config


def allowed_decisions(repo: WorkRepo, tips: Sequence[Tuple[str, str]]) -> List[str]:
    """Decision numbers listed by the sync targets file of any replayed tip.

    The tips are read, not the computed branch: a branch adding a CI decision lists its number
    in the same branch, before any DEV carries it.
    """
    numbers: Set[str] = set()
    for _branch, sha in tips:
        config = read_config(repo, sha)
        if config is not None:
            numbers.update(config.decisions)
    return sorted(numbers)


def build(repo: WorkRepo, upstream: str, tips: Sequence[Tuple[str, str]]) -> Result:
    """Build a target from the `upstream` commit and the fetched branch tips [(branch, sha)], in order."""
    rename = make_rename_commit(repo, upstream, tips)
    upstream_files = UpstreamPaths(list_tree(repo, rename))
    replayer = Replayer(repo, upstream_files, allowed_decisions(repo, tips))
    tip = rename
    replayed: Dict[str, int] = {}
    for branch, sha in tips:
        commits = replay_range(repo, branch, sha, upstream)
        for commit in commits:
            tip = replayer.apply(tip, branch, commit)
        replayed[branch] = len(commits)
    config = safety_check(repo, tip)
    return Result(tip, rename, upstream, list(tips), replayed, config)
