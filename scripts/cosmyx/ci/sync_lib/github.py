"""GitHub calls of the sync: open pull requests, the summary issues, PR comments (contract 1.9).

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

LABEL = "cosmyx-ci"
LABEL_COLOR = "d93f0b"
LABEL_DESCRIPTION = "Opened and closed by the Cosmyx CI"
TITLE_REGENERATE = "Cosmyx upstream sync: DEV regeneration failed"
TITLE_CONFLICTS = "Cosmyx upstream sync: pull requests in rebase conflict"
CONFLICT_MARKER = "<!-- cosmyx-ci:rebase-conflict -->"
# GitHub refuses issue and comment bodies longer than this.
MAX_BODY = 65536

Runner = Callable[[Sequence[str], bool], "object"]


@dataclass(frozen=True)
class PullRequest:
    number: int
    url: str
    branch: str
    sha: str
    head_repo: Optional[str]
    # Branch the pull request targets; None when unknown (taken as the rebase base).
    base: Optional[str] = None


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
              'head_repo: .head.repo.full_name, base: .base.ref} | @json')
        query = ["-f", "state=open"] + (["-f", f"base={base}"] if base else [])
        rows = self._lines(["--paginate", "-X", "GET", f"repos/{self.repo}/pulls", *query,
                            "-f", "per_page=100", "--jq", jq])
        return [PullRequest(int(r["number"]), r["url"], r["branch"], r["sha"], r.get("head_repo"), r.get("base"))
                for r in rows]

    def upsert_marked_comment(self, number: int, marker: str, body: str) -> None:
        """One comment per marker on an issue or PR: updated in place, never repeated."""
        jq = f'.[] | select(.body | contains({json.dumps(marker)})) | {{id}} | @json'
        found = self._lines(["--paginate", "-X", "GET", f"repos/{self.repo}/issues/{number}/comments",
                             "-f", "per_page=100", "--jq", jq])
        text = f"{marker}\n{body}"
        if found:
            self._with_body(["-X", "PATCH", f"repos/{self.repo}/issues/comments/{found[0]['id']}"], text)
        else:
            self._with_body(["-X", "POST", f"repos/{self.repo}/issues/{number}/comments"], text)

    # -- summary issues -----------------------------------------------------

    def find_issue(self, title: str) -> Optional[int]:
        jq = '.[] | select(.pull_request == null) | {number, title} | @json'
        for row in self._lines(["--paginate", "-X", "GET", f"repos/{self.repo}/issues", "-f", "state=open",
                                "-f", f"labels={LABEL}", "-f", "per_page=100", "--jq", jq]):
            if row["title"] == title:
                return int(row["number"])
        return None

    def ensure_label(self) -> None:
        # 422 when the label exists: not an error.
        self.api(["-X", "POST", f"repos/{self.repo}/labels", "-f", f"name={LABEL}",
                  "-f", f"color={LABEL_COLOR}", "-f", f"description={LABEL_DESCRIPTION}"], check=False)

    def report_issue(self, title: str, body: str, comment: str) -> int:
        """Open the issue, or replace its body and add one comment for this run."""
        number = self.find_issue(title)
        if number is None:
            self.ensure_label()
            out = self._with_body(["-X", "POST", f"repos/{self.repo}/issues", "-f", f"title={title}",
                                   "-f", f"labels[]={LABEL}", "--jq", ".number"], body)
            return int(out.strip())
        self._with_body(["-X", "PATCH", f"repos/{self.repo}/issues/{number}"], body)
        self._with_body(["-X", "POST", f"repos/{self.repo}/issues/{number}/comments"], comment)
        return number

    def close_issue(self, title: str, comment: str) -> Optional[int]:
        number = self.find_issue(title)
        if number is not None:
            self._with_body(["-X", "POST", f"repos/{self.repo}/issues/{number}/comments"], comment)
            self.api(["-X", "PATCH", f"repos/{self.repo}/issues/{number}", "-f", "state=closed",
                      "-f", "state_reason=completed"])
        return number
