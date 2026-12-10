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

import http.client
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Mapping

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_plan import LEGS  # noqa: E402
from common import CosmyxCIError, redact  # noqa: E402
from sync_lib import targets as sync_targets  # noqa: E402

TOKEN_ENVS = ("GH_TOKEN", "GITHUB_TOKEN")
TIMEOUT_SECONDS = 15
MAX_JOB_PAGES = 5
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
# A job log is read from its end: a Range request for the last LOG_FETCH_BYTES,
# or, when the server ignores Range, a stream that keeps only its last bytes
# and gives up past MAX_LOG_STREAM_BYTES.
LOG_FETCH_BYTES = 512 * 1024
MAX_LOG_STREAM_BYTES = 64 * 1024 * 1024
STREAM_CHUNK_BYTES = 1024 * 1024

# Every error a REST exchange can raise, connection and body read included:
# URLError and ssl errors are OSErrors, IncompleteRead is an HTTPException,
# a bad URL or an undecodable answer a ValueError, a too deeply nested answer
# a RecursionError.
NETWORK_ERRORS = (OSError, ValueError, http.client.HTTPException, RecursionError)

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


class LogText(str):
    """Text of a job log; `cut` is true when only its end was read."""

    cut = False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # A log download answers with a redirect to a signed storage URL: it is
    # followed by hand, without the token, never by urllib with it.
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401, N802
        return None


Fetch = Callable[[str, Mapping[str, str]], tuple[int, Mapping[str, str], bytes]]


def _read_tail(response: Any, keep: int) -> tuple[int, int, bytes]:
    """Stream the body, keeping its last `keep` bytes: (bytes read, bytes dropped, tail)."""
    tail = b""
    total = 0
    while True:
        chunk = response.read(STREAM_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_LOG_STREAM_BYTES:
            raise LookupFailed(f"log larger than {MAX_LOG_STREAM_BYTES} bytes and its end not served")
        tail = (tail + chunk)[-keep:]
    return total, total - len(tail), tail


def _urllib_fetch(url: str, headers: Mapping[str, str]) -> tuple[int, Mapping[str, str], bytes]:
    """GET `url`. With a `Range: bytes=-N` header the answer is always the last N bytes:
    a server that ignores Range is read to its end, and the cut answer reported as a 206."""
    request = urllib.request.Request(url, headers=dict(headers), method="GET")
    opener = urllib.request.build_opener(_NoRedirect)
    wanted = re.fullmatch(r"bytes=-(\d+)", {k.lower(): v for k, v in headers.items()}.get("range", ""))
    try:
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            out_headers = dict(response.headers)
            if wanted is None:
                return response.status, out_headers, response.read(MAX_RESPONSE_BYTES)
            total, dropped, body = _read_tail(response, int(wanted.group(1)))
            if response.status == 200 and dropped:
                out_headers["Content-Range"] = f"bytes {dropped}-{total - 1}/{total}"
                return 206, out_headers, body
            return response.status, out_headers, body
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

    def _get(self, path: str, accept: str = "application/vnd.github+json",
             extra: Mapping[str, str] | None = None) -> tuple[int, Mapping[str, str], bytes]:
        headers = {
            "Accept": accept,
            "Authorization": f"Bearer {self.token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "cosmyx-ci-notify",
        }
        headers.update(extra or {})
        return _safe_fetch(self._fetch, f"{self.base}/{path.lstrip('/')}", headers)

    def get_json(self, path: str) -> Any:
        status, _, body = self._get(path)
        if status != 200:
            raise LookupFailed(f"HTTP {status}")
        try:
            # NaN and Infinity are not JSON: such an answer is refused, never passed on.
            return json.loads(body.decode("utf-8", errors="replace"), parse_constant=_refuse_constant)
        except (ValueError, RecursionError):
            raise LookupFailed("answer is not JSON") from None

    def get_log(self, job_id: int) -> LogText:
        """The end of one job's plain-text log (its last LOG_FETCH_BYTES at most).

        The storage redirect is followed without the token. `cut` is set on the
        result when the beginning of the log was not read.
        """
        tail_range = {"Range": f"bytes=-{LOG_FETCH_BYTES}"}
        status, headers, body = self._get(f"repos/{self.repository}/actions/jobs/{job_id}/logs", extra=tail_range)
        if status in (301, 302, 303, 307, 308):
            location = {k.lower(): v for k, v in headers.items()}.get("location", "")
            if urllib.parse.urlsplit(location).scheme != "https":
                raise LookupFailed("log redirect is not https")
            status, headers, body = _safe_fetch(self._fetch, location,
                                                dict(tail_range, **{"User-Agent": "cosmyx-ci-notify"}))
        if status not in (200, 206):
            raise LookupFailed(f"HTTP {status}")
        content_range = {k.lower(): v for k, v in headers.items()}.get("content-range", "")
        start = re.match(r"bytes (\d+)-", content_range)
        cut = status == 206 and (start is None or int(start.group(1)) > 0)
        if len(body) > LOG_FETCH_BYTES:
            body, cut = body[-LOG_FETCH_BYTES:], True
        if cut:
            # The first line read is likely a fragment: drop it.
            body = body.split(b"\n", 1)[-1]
        text = LogText(body.decode("utf-8", errors="replace"))
        text.cut = cut
        return text


def _refuse_constant(name: str) -> Any:
    raise ValueError(f"{name} is not JSON")


def _safe_fetch(fetch: Fetch, url: str, headers: Mapping[str, str]) -> tuple[int, Mapping[str, str], bytes]:
    """One fetch whose every network or protocol error is a LookupFailed."""
    try:
        status, headers_out, body = fetch(url, headers)
    except LookupFailed:
        raise
    except NETWORK_ERRORS as error:
        raise LookupFailed(f"{type(error).__name__}") from None
    if not isinstance(status, int) or not isinstance(body, bytes):
        raise LookupFailed("unexpected answer")
    return status, headers_out if isinstance(headers_out, Mapping) else {}, body


# ---------------------------------------------------------------------------
# Answer shapes: a value of the wrong type is unknown (None), never an error
# ---------------------------------------------------------------------------


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _int(value: Any) -> int | None:
    # JSON integers only: bools, floats (NaN and Infinity included) and strings are unknown.
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _field(value: Any, key: str) -> str | None:
    """`value[key]` as a string when `value` is an object, else None (a login, a ref)."""
    return _str(value.get(key)) if isinstance(value, dict) else None


# ---------------------------------------------------------------------------
# Collectors
# ---------------------------------------------------------------------------


def run_info(api: GitHubApi, run_id: str) -> dict[str, Any]:
    data = api.get_json(f"repos/{api.repository}/actions/runs/{run_id}")
    if not isinstance(data, dict):
        raise LookupFailed("unexpected answer")
    return {
        "started_at": _str(data.get("run_started_at")),
        "event": _str(data.get("event")),
        "actor": _field(data.get("actor"), "login"),
        "triggering_actor": _field(data.get("triggering_actor"), "login"),
        "run_number": _int(data.get("run_number")),
        "run_attempt": _int(data.get("run_attempt")),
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
    steps = job.get("steps")
    steps = [s for s in steps if isinstance(s, dict)] if isinstance(steps, list) else []
    for wanted in (("failure", "timed_out"), ("cancelled",)):
        for step in steps:
            if step.get("conclusion") in wanted and _str(step.get("name")):
                return step["name"]
    return None


def log_tail(text: str, environ: Mapping[str, str] | None = None) -> str | None:
    """The last lines before the job's last error mark, without timestamps or colours.

    Secrets are masked before any line is cut, so a bound never leaves a
    fragment of a secret unmasked.
    """
    text = redact(text, environ)
    lines = [_CONTROL_RE.sub("", _ANSI_RE.sub("", _TIMESTAMP_RE.sub("", line))).rstrip()
             for line in text.splitlines()]
    end = max((index + 1 for index, line in enumerate(lines) if _ERROR_MARK in line), default=len(lines))
    window = [line[:LOG_LINE_CHARS] for line in lines[:end] if line.strip()][-LOG_TAIL_LINES:]
    tail = "\n".join(window)
    if len(tail) > LOG_TAIL_CHARS:
        tail = tail[-LOG_TAIL_CHARS:].split("\n", 1)[-1]
    return tail or None


def _leg_names(template: str, family: str) -> tuple[str, ...]:
    return tuple(template.format(leg["name"]) for leg in LEGS[family])


REPO_ROOT = Path(__file__).resolve().parents[3]


def sync_job_names(root: Path = REPO_ROOT) -> tuple[str, ...]:
    """The "Sync <target>" job names, one per target of the tree's sync targets
    file (upstream-sync.yml's matrix); none when the file is absent or invalid,
    so a notification never fails on it."""
    try:
        config = sync_targets.parse((root / sync_targets.CONFIG_PATH).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, CosmyxCIError):
        return ()
    return tuple(f"Sync {target.branch}" for target in config.targets)


# GitHub display name of every workflow job, by job id: the `name:` of the job
# in .github/workflows/upstream-sync.yml, dev.yml, build.yml, integration.yml and release.yml, with each
# matrix expanded (build.yml's matrix legs come from build_plan.LEGS). A job
# of a reusable workflow shows as "<caller name> / <job name>"; the first part
# a table entry knows is matched, so build.yml's jobs are found both when it is
# dispatched ("Plan") and when release.yml calls it ("Release build / Plan"). tests/test_notify_github.py checks this table against the workflows.
JOB_NAMES: dict[str, tuple[str, ...]] = {
    # upstream-sync.yml: one "Sync <target>" job per target of .github/cosmyx/sync-targets.json
    "targets": ("Read the sync targets",),
    "sync": sync_job_names(),
    # dev.yml: the manual rebuild of DEV
    "dev": ("Rebuild DEV",),
    # build.yml
    "tests": ("Tests (ubuntu-latest)", "Tests (windows-latest)"),
    "plan": ("Plan",),
    "deps-linux": _leg_names("Deps {}", "linux"),
    "deps-windows": _leg_names("Deps {}", "windows"),
    "deps-macos": _leg_names("Deps {}", "macos"),
    "app-linux": _leg_names("App {}", "linux"),
    "app-windows": _leg_names("App {}", "windows"),
    "app-macos": _leg_names("App {}", "macos"),
    "app-macos-universal": ("App macOS universal",),
    "display-tests-macos": ("Display tests macos",),
    "checks-linux": ("Checks linux",),
    "checks-windows": ("Checks windows",),
    "checks-macos": ("Checks macos",),
    "publish": ("Publish",),
    # integration.yml
    "integration": ("Integration check",),
    # release.yml
    "prepare": ("Prepare the release branch",),
    "build": ("Release build",),
    # every workflow
    "notify": ("Notify",),
}


def match_jobs(keys: list[str], jobs: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Give each GitHub job to the workflow job id whose display name it has (JOB_NAMES).

    A job whose name is in no table entry of `keys` is left out. A key the
    table does not know matches only the job whose display name it is exactly
    (the sync names its item after its matrix leg, `Sync DEV`, so one target
    never picks up the job of another).
    """
    matched: dict[str, list[dict[str, Any]]] = {key: [] for key in keys}
    owner = {name: key for key in keys for name in JOB_NAMES.get(key, ())}
    for key in keys:
        if key not in JOB_NAMES:
            owner.setdefault(key, key)
    for job in jobs:
        name = _str(job.get("name")) or ""
        key = next((owner[part.strip()] for part in name.split(" / ") if part.strip() in owner), None)
        if key is not None:
            matched[key].append(job)
    return matched


def pull_info(api: GitHubApi, number: str) -> dict[str, Any]:
    data = api.get_json(f"repos/{api.repository}/pulls/{urllib.parse.quote(number, safe='')}")
    if not isinstance(data, dict):
        raise LookupFailed("unexpected answer")
    return {
        "title": _str(data.get("title")),
        "author": _field(data.get("user"), "login"),
        "head": _field(data.get("head"), "ref"),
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
    return _field(data[0].get("base"), "ref")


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
        "name": _str(artifact.get("name")),
        "size_bytes": _int(artifact.get("size_in_bytes")),
        "expires_at": _str(artifact.get("expires_at")),
        "url": f"{base}/{artifact['id']}" if _int(artifact.get("id")) is not None else None,
        "api_download_url": _str(artifact.get("archive_download_url")),
    } for artifact in found[:limit]]
    return artifacts, len(found) > limit
