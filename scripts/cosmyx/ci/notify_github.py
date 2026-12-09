"""GitHub lookups that enrich a Cosmyx notification at send time.

Every lookup goes through the REST API with the job token (`GH_TOKEN`, or
`GITHUB_TOKEN`) over `urllib`, so nothing is spawned and the token never
reaches a command line. The caller treats any `LookupFailed` as an unknown
value (null) plus a note in the run summary: a lookup never fails the
notification.

Permissions the job token needs: `actions: read` (the run, its jobs and their
logs) and `pull-requests: read` (pull request title, author, head and base).
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Mapping

TOKEN_ENVS = ("GH_TOKEN", "GITHUB_TOKEN")
TIMEOUT_SECONDS = 15
MAX_JOB_PAGES = 5
MAX_RESPONSE_BYTES = 8 * 1024 * 1024

# Log tail window: the lines before the last error mark of the job log.
LOG_TAIL_LINES = 30
LOG_LINE_CHARS = 300
LOG_TAIL_CHARS = 6000

FAILED_CONCLUSIONS = ("failure", "cancelled", "timed_out")

_TIMESTAMP_RE = re.compile(r"^\ufeff?\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z ?")
_ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_ERROR_MARK = "##[error]"


class LookupFailed(RuntimeError):
    """A lookup that could not be answered; the value stays null."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # A log download answers with a redirect to a signed storage URL: it is
    # followed by hand, without the token, never by urllib with it.
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401, N802
        return None


Fetch = Callable[[str, Mapping[str, str]], tuple[int, Mapping[str, str], bytes]]


def _urllib_fetch(url: str, headers: Mapping[str, str]) -> tuple[int, Mapping[str, str], bytes]:
    request = urllib.request.Request(url, headers=dict(headers), method="GET")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            return response.status, dict(response.headers), response.read(MAX_RESPONSE_BYTES)
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers or {}), b""


class GitHubApi:
    """Minimal read-only REST client for one repository."""

    def __init__(self, environ: Mapping[str, str], fetch: Fetch | None = None) -> None:
        self.token = next((environ.get(name, "").strip() for name in TOKEN_ENVS if environ.get(name, "").strip()), "")
        self.base = (environ.get("GITHUB_API_URL") or "https://api.github.com").rstrip("/")
        self.repository = environ.get("GITHUB_REPOSITORY", "")
        self._fetch = fetch or _urllib_fetch

    @property
    def usable(self) -> bool:
        return bool(self.token and self.repository)

    def _get(self, path: str, accept: str = "application/vnd.github+json") -> tuple[int, Mapping[str, str], bytes]:
        headers = {
            "Accept": accept,
            "Authorization": f"Bearer {self.token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "cosmyx-ci-notify",
        }
        try:
            return self._fetch(f"{self.base}/{path.lstrip('/')}", headers)
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise LookupFailed(f"{type(error).__name__}") from None

    def get_json(self, path: str) -> Any:
        status, _, body = self._get(path)
        if status != 200:
            raise LookupFailed(f"HTTP {status}")
        try:
            return json.loads(body.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            raise LookupFailed("answer is not JSON") from None

    def get_log(self, job_id: int) -> str:
        """Plain-text log of one job; the storage redirect is followed without the token."""
        status, headers, body = self._get(f"repos/{self.repository}/actions/jobs/{job_id}/logs")
        if status in (301, 302, 303, 307, 308):
            location = {k.lower(): v for k, v in headers.items()}.get("location", "")
            if urllib.parse.urlsplit(location).scheme != "https":
                raise LookupFailed("log redirect is not https")
            try:
                status, _, body = self._fetch(location, {"User-Agent": "cosmyx-ci-notify"})
            except (urllib.error.URLError, OSError, ValueError) as error:
                raise LookupFailed(f"{type(error).__name__}") from None
        if status != 200:
            raise LookupFailed(f"HTTP {status}")
        return body.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Collectors
# ---------------------------------------------------------------------------


def run_info(api: GitHubApi, run_id: str) -> dict[str, Any]:
    data = api.get_json(f"repos/{api.repository}/actions/runs/{run_id}")
    if not isinstance(data, dict):
        raise LookupFailed("unexpected answer")
    return {
        "started_at": data.get("run_started_at"),
        "event": data.get("event"),
        "actor": (data.get("actor") or {}).get("login"),
        "triggering_actor": (data.get("triggering_actor") or {}).get("login"),
        "run_number": data.get("run_number"),
        "run_attempt": data.get("run_attempt"),
    }


def failed_jobs(api: GitHubApi, run_id: str, attempt: str) -> list[dict[str, Any]]:
    """Failed or cancelled jobs of this run attempt, in the order GitHub lists them."""
    path = (f"repos/{api.repository}/actions/runs/{run_id}/attempts/{attempt}/jobs" if attempt
            else f"repos/{api.repository}/actions/runs/{run_id}/jobs")
    jobs: list[dict[str, Any]] = []
    for page in range(1, MAX_JOB_PAGES + 1):
        data = api.get_json(f"{path}?per_page=100&page={page}")
        batch = data.get("jobs") if isinstance(data, dict) else None
        if not isinstance(batch, list):
            raise LookupFailed("unexpected answer")
        jobs.extend(job for job in batch if isinstance(job, dict))
        if len(batch) < 100:
            break
    return [job for job in jobs if job.get("conclusion") in FAILED_CONCLUSIONS]


def failed_step(job: Mapping[str, Any]) -> str | None:
    """Name of the first failed step, else of the first cancelled one."""
    steps = [s for s in job.get("steps") or [] if isinstance(s, dict)]
    for wanted in (("failure", "timed_out"), ("cancelled",)):
        for step in steps:
            if step.get("conclusion") in wanted and step.get("name"):
                return str(step["name"])
    return None


def log_tail(text: str) -> str | None:
    """The last lines before the job's last error mark, without timestamps or colours."""
    lines = [_CONTROL_RE.sub("", _ANSI_RE.sub("", _TIMESTAMP_RE.sub("", line))).rstrip()
             for line in text.splitlines()]
    end = max((index + 1 for index, line in enumerate(lines) if _ERROR_MARK in line), default=len(lines))
    window = [line[:LOG_LINE_CHARS] for line in lines[:end] if line.strip()][-LOG_TAIL_LINES:]
    tail = "\n".join(window)
    if len(tail) > LOG_TAIL_CHARS:
        tail = tail[-LOG_TAIL_CHARS:].split("\n", 1)[-1]
    return tail or None


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def match_jobs(keys: list[str], jobs: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Give each failed job to the workflow job key whose words its name holds.

    A key `app-macos` names the jobs `App macOS arm64 / Build OrcaSlicer`; the
    longest matching key wins, so `app-macos-universal` keeps its own job.
    """
    matched: dict[str, list[dict[str, Any]]] = {key: [] for key in keys}
    for job in jobs:
        name_tokens = _tokens(str(job.get("name", "")).split(" / ", 1)[0])
        best, score = None, 0
        for key in keys:
            key_tokens = _tokens(key)
            if key_tokens and key_tokens <= name_tokens and len(key_tokens) > score:
                best, score = key, len(key_tokens)
        if best is not None:
            matched[best].append(job)
    return matched


def pull_info(api: GitHubApi, number: str) -> dict[str, Any]:
    data = api.get_json(f"repos/{api.repository}/pulls/{urllib.parse.quote(number, safe='')}")
    if not isinstance(data, dict):
        raise LookupFailed("unexpected answer")
    return {
        "title": data.get("title"),
        "author": (data.get("user") or {}).get("login"),
        "head": (data.get("head") or {}).get("ref"),
    }


def pull_base_of(api: GitHubApi, branch: str) -> str | None:
    """Base branch of the open pull request whose head is `branch`, or None."""
    owner = api.repository.split("/", 1)[0]
    query = urllib.parse.urlencode({"state": "open", "head": f"{owner}:{branch}", "per_page": "1"})
    data = api.get_json(f"repos/{api.repository}/pulls?{query}")
    if not isinstance(data, list):
        raise LookupFailed("unexpected answer")
    if not data or not isinstance(data[0], dict):
        return None
    return (data[0].get("base") or {}).get("ref")


def run_artifacts(api: GitHubApi, run_id: str, server: str, limit: int) -> tuple[list[dict[str, Any]], bool]:
    """Unexpired artifacts of the run, oldest first, and whether the list was cut at `limit`.

    `url` is the browser download link (a GitHub login is required);
    `api_download_url` is the REST archive link (a token is required).
    """
    found: list[dict[str, Any]] = []
    for page in range(1, MAX_JOB_PAGES + 1):
        data = api.get_json(f"repos/{api.repository}/actions/runs/{run_id}/artifacts?per_page=100&page={page}")
        batch = data.get("artifacts") if isinstance(data, dict) else None
        if not isinstance(batch, list):
            raise LookupFailed("unexpected answer")
        found.extend(a for a in batch if isinstance(a, dict) and not a.get("expired"))
        if len(batch) < 100:
            break
    found.sort(key=lambda a: (str(a.get("created_at") or ""), str(a.get("name") or "")))
    base = f"{server.rstrip('/')}/{api.repository}/actions/runs/{run_id}/artifacts"
    artifacts = [{
        "name": artifact.get("name"),
        "size_bytes": artifact.get("size_in_bytes"),
        "expires_at": artifact.get("expires_at"),
        "url": f"{base}/{artifact['id']}" if isinstance(artifact.get("id"), int) else None,
        "api_download_url": artifact.get("archive_download_url"),
    } for artifact in found[:limit]]
    return artifacts, len(found) > limit
