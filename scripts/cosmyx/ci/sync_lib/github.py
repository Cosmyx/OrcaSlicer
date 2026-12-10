"""GitHub calls of the sync: open pull requests, their conflict comment, upstream releases.

The sync opens no issue (decision 0254): the notification is its only report
besides the run summary and the conflict comment on a pull request.

Every call goes through `gh api` (token from GH_TOKEN). Bodies are passed as
files (`-F body=@path`) so their size never meets a command-line limit. The
runner is injectable so the tests never reach GitHub.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

import common

CONFLICT_MARKER = "<!-- cosmyx-ci:rebase-conflict -->"
# GitHub refuses comment bodies longer than this.
MAX_BODY = 65536

Runner = Callable[[Sequence[str], bool], "object"]


@dataclass(frozen=True)
class Release:
    tag: str
    url: str
    name: Optional[str]
    published_at: Optional[str]
    prerelease: bool
    draft: bool


@dataclass(frozen=True)
class PullRequest:
    number: int
    url: str
    branch: str
    sha: str
    head_repo: Optional[str]
    # Branch the pull request targets; None when unknown (taken as the rebase base).
    base: Optional[str] = None
    # Title as GitHub serves it (untrusted text); None when unknown.
    title: Optional[str] = None


def run_url(environ: Optional[Dict[str, str]] = None) -> str:
    env = os.environ if environ is None else environ
    server = env.get("GITHUB_SERVER_URL", "https://github.com")
    repo, run_id = env.get("GITHUB_REPOSITORY"), env.get("GITHUB_RUN_ID")
    return f"{server}/{repo}/actions/runs/{run_id}" if repo and run_id else "(local run)"


def truncate(body: str, link: str) -> str:
    if len(body) <= MAX_BODY:
        return body
    tail = f"\n\n... truncated; the full list is in the run summary: {link}\n"
    return body[: MAX_BODY - len(tail)] + tail


class GitHub:
    def __init__(self, repo: str, runner: Optional[Runner] = None) -> None:
        self.repo = repo
        self._run = runner or (lambda args, check: common.gh(list(args), check=check))

    # -- plumbing -----------------------------------------------------------

    def api(self, args: Sequence[str], check: bool = True) -> str:
        return getattr(self._run(["api", *args], check), "stdout", "") or ""

    def _with_body(self, args: Sequence[str], body: str) -> str:
        handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", suffix=".md", delete=False)
        try:
            with handle:
                handle.write(truncate(body, run_url()))
            return self.api([*args, "-F", f"body=@{handle.name}"])
        finally:
            Path(handle.name).unlink(missing_ok=True)

    def _lines(self, args: Sequence[str]) -> List[dict]:
        return [json.loads(line) for line in self.api(args).splitlines() if line.strip()]

    # -- pull requests ------------------------------------------------------

    def open_pulls(self, base: Optional[str] = None) -> List[PullRequest]:
        """Open pull requests targeting `base`, or every open pull request when `base` is None."""
        jq = ('.[] | {number, url: .html_url, branch: .head.ref, sha: .head.sha, '
              'head_repo: .head.repo.full_name, base: .base.ref, title} | @json')
        query = ["-f", "state=open"] + (["-f", f"base={base}"] if base else [])
        rows = self._lines(["--paginate", "-X", "GET", f"repos/{self.repo}/pulls", *query,
                            "-f", "per_page=100", "--jq", jq])
        return [PullRequest(int(r["number"]), r["url"], r["branch"], r["sha"], r.get("head_repo"), r.get("base"),
                            r["title"] if isinstance(r.get("title"), str) else None)
                for r in rows]

    def _marked_comments(self, number: int, marker: str) -> List[dict]:
        jq = f'.[] | select(.body | contains({json.dumps(marker)})) | {{id}} | @json'
        return self._lines(["--paginate", "-X", "GET", f"repos/{self.repo}/issues/{number}/comments",
                            "-f", "per_page=100", "--jq", jq])

    def upsert_marked_comment(self, number: int, marker: str, body: str, create: bool = True) -> bool:
        """One comment per marker on a PR: updated in place, never repeated.

        With `create` false, only an existing comment is updated. True when a
        comment was written.
        """
        found = self._marked_comments(number, marker)
        text = f"{marker}\n{body}"
        if found:
            self._with_body(["-X", "PATCH", f"repos/{self.repo}/issues/comments/{found[0]['id']}"], text)
        elif create:
            self._with_body(["-X", "POST", f"repos/{self.repo}/issues/{number}/comments"], text)
        else:
            return False
        return True

    # -- upstream releases --------------------------------------------------

    def releases(self, repo: str) -> List[Release]:
        """The newest releases of `repo` (first page, newest first), drafts and prereleases included."""
        jq = ('.[] | {tag: .tag_name, url: .html_url, name, published_at, prerelease, draft} | @json')
        rows = self._lines(["-X", "GET", f"repos/{repo}/releases", "-f", "per_page=100", "--jq", jq])
        found = []
        for row in rows:
            if not isinstance(row.get("tag"), str) or not isinstance(row.get("url"), str):
                continue
            name, published = row.get("name"), row.get("published_at")
            found.append(Release(row["tag"], row["url"], name if isinstance(name, str) else None,
                                 published if isinstance(published, str) else None,
                                 row.get("prerelease") is not False, row.get("draft") is not False))
        return found
