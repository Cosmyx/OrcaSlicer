"""Scratch repositories, remotes and pushes used by the sync.

The push token never appears on a command line: it reaches git through
`GIT_CONFIG_*` environment entries as an HTTP header scoped to the fork's URL,
so it is never sent to upstream and never shows in a process list.
"""

from __future__ import annotations

import base64
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from common import CosmyxCIError, annotate, git, redact

UPSTREAM_URL = "https://github.com/OrcaSlicer/OrcaSlicer.git"
# owner/name of UPSTREAM_URL, for the GitHub API (its releases).
UPSTREAM_REPO = "OrcaSlicer/OrcaSlicer"
TOKEN_ENV = "UPSTREAM_SYNC_TOKEN"
FALLBACK_TOKEN_ENV = "GITHUB_TOKEN"
_FULL_SHA = re.compile(r"^[0-9a-f]{40}$")


@dataclass(frozen=True)
class Remote:
    """A repository to fetch from or push to, with the git env that authenticates it."""

    url: str
    env: Dict[str, str] = field(default_factory=dict)


def auth_env(url: str, token: str) -> Dict[str, str]:
    """git config entries (as env) sending `token` to `url` only."""
    basic = base64.b64encode(f"x-access-token:{token}".encode("utf-8")).decode("ascii")
    return {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": f"http.{url}.extraheader",
        "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
    }


def origin_remote(origin: Optional[str], environ: Optional[Dict[str, str]] = None) -> Remote:
    """--origin as given (a path or URL, no auth), else this repository on GitHub with the sync token."""
    if origin:
        return Remote(origin)
    env = os.environ if environ is None else environ
    repo = env.get("GITHUB_REPOSITORY")
    if not repo:
        raise CosmyxCIError("--origin is required outside GitHub Actions", exit_code=2)
    url = f"https://github.com/{repo}.git"
    token = env.get(TOKEN_ENV)
    if not token:
        annotate("warning", f"{TOKEN_ENV} is not set; using {FALLBACK_TOKEN_ENV}, which cannot push "
                            "commits that change .github/workflows.", title="Upstream sync token")
        token = env.get(FALLBACK_TOKEN_ENV)
    return Remote(url, auth_env(url, token) if token else {})


class WorkRepo:
    """A scratch repository (bare unless a working tree is asked for)."""

    def __init__(self, path: Path, cleanup: Callable[[], None]) -> None:
        self.path = path
        self._cleanup = cleanup

    @classmethod
    def create(cls, work_dir: Optional[Path] = None, bare: bool = True) -> "WorkRepo":
        if work_dir is not None:
            work_dir.mkdir(parents=True, exist_ok=True)
            path = work_dir
            cleanup: Callable[[], None] = lambda: None
        else:
            path = Path(tempfile.mkdtemp(prefix="cosmyx-sync-"))
            cleanup = lambda: shutil.rmtree(path, ignore_errors=True)
        marker = path / ("HEAD" if bare else ".git")
        if not marker.exists():
            git(["init", "-q", *(["--bare"] if bare else []), str(path)])
        # The sync must never reuse a recorded conflict resolution, rewrite line
        # endings or start background maintenance in the scratch repository.
        for key, value in (("rerere.enabled", "false"), ("gc.auto", "0"),
                           ("maintenance.auto", "false"), ("core.autocrlf", "false")):
            git(["config", key, value], cwd=path)
        return cls(path, cleanup)

    def close(self) -> None:
        self._cleanup()

    def __enter__(self) -> "WorkRepo":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- plumbing -----------------------------------------------------------

    def git(self, args: Sequence[str], check: bool = True, input_text: Optional[str] = None,
            env: Optional[Dict[str, str]] = None):
        return git(args, cwd=self.path, check=check, input_text=input_text, env=env)

    def out(self, args: Sequence[str], **kwargs) -> str:
        return self.git(args, **kwargs).stdout.strip()

    def rev(self, ref: str) -> Optional[str]:
        completed = self.git(["rev-parse", "-q", "--verify", f"{ref}^{{commit}}"], check=False)
        return completed.stdout.strip() if completed.returncode == 0 else None

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        return self.git(["merge-base", "--is-ancestor", ancestor, descendant], check=False).returncode == 0

    # -- remotes ------------------------------------------------------------

    def remote_heads(self, remote: Remote, branches: Sequence[str]) -> Dict[str, Optional[str]]:
        """Tip of each branch on the remote (None when absent), in one ls-remote."""
        refs = [f"refs/heads/{b}" for b in branches]
        out = self.out(["ls-remote", "--heads", remote.url, *refs], env=remote.env)
        found: Dict[str, str] = {}
        # ls-remote matches patterns by their tail: keep exact names only.
        for line in out.splitlines():
            sha, _, ref = line.partition("\t")
            found[ref.strip()] = sha.strip()
        return {b: found.get(f"refs/heads/{b}") for b in branches}

    def upstream_ref(self, remote: Remote, name: str) -> Tuple[str, str, str]:
        """(full ref, kind "branch", "tag" or "commit", commit sha) of a branch or tag of the remote.

        A name that is both a branch and a tag is refused: the sync must never
        guess which one the configuration means. An annotated tag is peeled to
        its commit, the commit the rename commit records. A full lowercase sha
        names that commit as it is (its own "ref", fetched by sha).
        """
        if _FULL_SHA.match(name):
            return name, "commit", name
        branch, tag = f"refs/heads/{name}", f"refs/tags/{name}"
        out = self.out(["ls-remote", remote.url, branch, tag, f"{tag}^{{}}"], env=remote.env)
        found: Dict[str, str] = {}
        for line in out.splitlines():
            sha, _, ref = line.partition("\t")
            found[ref.strip()] = sha.strip()
        if branch in found and tag in found:
            raise CosmyxCIError(f"upstream has both a branch and a tag named {name}; the sync cannot tell which "
                                "one the configuration means.")
        if branch in found:
            return branch, "branch", found[branch]
        if tag in found:
            return tag, "tag", found.get(f"{tag}^{{}}", found[tag])
        raise CosmyxCIError(f"upstream has no branch or tag {name}")

    def fetch(self, remote: Remote, refspecs: Sequence[str], depth: Optional[int] = None) -> None:
        args = ["fetch", "-q", "--no-tags", "--no-write-fetch-head"]
        if depth:
            args.append(f"--depth={depth}")
        self.git([*args, remote.url, *refspecs], env=remote.env)

    def fetch_branches(self, remote: Remote, branches: Dict[str, str]) -> None:
        """Fetch {branch: local ref}; a missing branch is an error naming it."""
        if branches:
            self.fetch(remote, [f"+refs/heads/{b}:{ref}" for b, ref in branches.items()])

    def push(self, remote: Remote, refspecs: Sequence[str], leases: Sequence[Tuple[str, str]] = ()) -> Tuple[bool, str]:
        """Atomic push. Returns (ok, message); a rejected lease is (False, reason)."""
        args = ["push", "--porcelain", "--atomic", "--no-verify"]
        args += [f"--force-with-lease={ref}:{expect}" for ref, expect in leases]
        completed = self.git([*args, remote.url, *refspecs], check=False, env=remote.env)
        text = redact(f"{completed.stdout}\n{completed.stderr}".strip())
        return completed.returncode == 0, text


def list_tree(repo: WorkRepo, tree: str) -> List[str]:
    """Every file path of a tree (recursive), as git stores them."""
    out = repo.git(["ls-tree", "-r", "-z", "--name-only", "--full-tree", tree]).stdout
    return [p for p in out.split("\0") if p]
