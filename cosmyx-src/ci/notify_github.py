"""GitHub lookups that enrich a Cosmyx CI notification at send time.

Every lookup goes through the REST API with the job token (`GH_TOKEN`, or
`GITHUB_TOKEN`) over `urllib`, so nothing is spawned and the token never
reaches a command line. The caller treats any `LookupFailed` as an unknown
value (null) plus a note in the run summary: a lookup never fails the
notification.

Permissions the job token needs: `actions: read` (the run, its jobs, logs and
artifacts), `pull-requests: read` (the base of the branch's pull request) and,
to read a draft release, `contents: write` (GitHub lists drafts only to tokens
with push access).
"""

from __future__ import annotations

import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Mapping

TOKEN_ENVS = ("GH_TOKEN", "GITHUB_TOKEN")
TIMEOUT_SECONDS = 15
MAX_PAGES = 5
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

FAILED_CONCLUSIONS = ("failure", "cancelled", "timed_out")
USER_AGENT = "cosmyx-ci-notify"


class LookupFailed(RuntimeError):
    """A lookup that could not be answered; the value stays null."""


class LogText(str):
    """Text of a job log; `cut` is true when only its end was read."""

    cut = False


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: the token header would go to another URL.

    A log download answers with a redirect to a signed storage URL: it is
    followed by hand, without the token.
    """
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401, N802
        return None


Fetch = Callable[[str, Mapping[str, str]], "tuple[int, Mapping[str, str], bytes]"]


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
    opener = urllib.request.build_opener(NoRedirect)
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


class GitHubApi:
    """Minimal read-only REST client; `repository` is the repository of the run."""

    def __init__(self, environ: Mapping[str, str], fetch: Fetch | None = None) -> None:
        self.token = next((environ.get(name, "").strip() for name in TOKEN_ENVS if environ.get(name, "").strip()), "")
        self.base = (environ.get("GITHUB_API_URL") or "https://api.github.com").rstrip("/")
        self.repository = environ.get("GITHUB_REPOSITORY", "")
        self._fetch = fetch or _urllib_fetch

    @property
    def usable(self) -> bool:
        return bool(self.token and self.repository)

    def _get(self, path: str, extra: Mapping[str, str] | None = None) -> tuple[int, Mapping[str, str], bytes]:
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": USER_AGENT,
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

    def get_pages(self, path: str, key: str | None = None) -> list[dict[str, Any]]:
        """Objects of a paged list (100 per page, MAX_PAGES at most); `key` names the list in the answer."""
        found: list[dict[str, Any]] = []
        sep = "&" if "?" in path else "?"
        for page in range(1, MAX_PAGES + 1):
            data = self.get_json(f"{path}{sep}per_page=100&page={page}")
            batch = data.get(key) if key and isinstance(data, dict) else data
            if not isinstance(batch, list):
                raise LookupFailed("unexpected answer")
            found.extend(entry for entry in batch if isinstance(entry, dict))
            if len(batch) < 100:
                break
        return found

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
            status, headers, body = _safe_fetch(self._fetch, location, dict(tail_range, **{"User-Agent": USER_AGENT}))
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


def _object(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise LookupFailed("unexpected answer")
    return data


# ---------------------------------------------------------------------------
# Collectors
# ---------------------------------------------------------------------------


def run_info(api: GitHubApi, run_id: str) -> dict[str, Any]:
    data = _object(api.get_json(f"repos/{api.repository}/actions/runs/{run_id}"))
    return {
        "started_at": _str(data.get("run_started_at")),
        "event": _str(data.get("event")),
        "actor": _field(data.get("actor"), "login"),
        "triggering_actor": _field(data.get("triggering_actor"), "login"),
        "run_number": _int(data.get("run_number")),
        "run_attempt": _int(data.get("run_attempt")),
    }


def failed_jobs(api: GitHubApi, run_id: str, attempt: str) -> list[dict[str, Any]]:
    """Failed, timed out or cancelled jobs of this run attempt, in the order GitHub lists them.

    A job still running (the notifying job itself) has no conclusion yet and is
    never listed.
    """
    path = (f"repos/{api.repository}/actions/runs/{run_id}/attempts/{attempt}/jobs" if attempt
            else f"repos/{api.repository}/actions/runs/{run_id}/jobs")
    return [job for job in api.get_pages(path, "jobs") if job.get("conclusion") in FAILED_CONCLUSIONS]


def failed_step(job: Mapping[str, Any]) -> str | None:
    """Name of the first failed step, else of the first cancelled one."""
    steps = job.get("steps")
    steps = [s for s in steps if isinstance(s, dict)] if isinstance(steps, list) else []
    for wanted in (("failure", "timed_out"), ("cancelled",)):
        for step in steps:
            if step.get("conclusion") in wanted and _str(step.get("name")):
                return step["name"]
    return None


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
    found = [a for a in api.get_pages(f"repos/{api.repository}/actions/runs/{run_id}/artifacts", "artifacts")
             if not a.get("expired")]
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


def _release_shape(data: Mapping[str, Any]) -> dict[str, Any]:
    assets = data.get("assets")
    return {
        "tag": _str(data.get("tag_name")),
        "name": _str(data.get("name")),
        "url": _str(data.get("html_url")),
        "published_at": _str(data.get("published_at")),
        "body": _str(data.get("body")),
        "assets": [{"name": _str(a.get("name")), "url": _str(a.get("browser_download_url"))}
                   for a in (assets if isinstance(assets, list) else []) if isinstance(a, dict)],
    }


def release_uploaded_between(api: GitHubApi, start: str, end: str) -> dict[str, Any] | None:
    """The run repository's release (drafts included) that got an asset between `start` and `end`, or None.

    A workflow_run event does not carry the inputs of the run it reports, so the
    release a publishing run uploaded to is found by its assets' upload times.
    The times are GitHub's own UTC ISO strings, which compare in time order.
    When several releases match, the one with the latest asset wins.
    """
    if not start or not end:
        return None
    best: tuple[str, dict[str, Any]] | None = None
    for release in api.get_pages(f"repos/{api.repository}/releases"):
        assets = release.get("assets") if isinstance(release.get("assets"), list) else []
        times = [_str(a.get("updated_at")) or "" for a in assets if isinstance(a, dict)]
        inside = [t for t in times if start <= t <= end]
        if inside and (best is None or max(inside) > best[0]):
            best = (max(inside), release)
    return _release_shape(best[1]) if best else None


def latest_release(api: GitHubApi, repository: str) -> dict[str, Any]:
    """The latest stable release of `repository` (GitHub skips drafts and pre-releases)."""
    return _release_shape(_object(api.get_json(f"repos/{repository}/releases/latest")))


def branches_with_prefix(api: GitHubApi, prefix: str) -> list[str]:
    """Names of the run repository's branches that start with `prefix`."""
    refs = api.get_pages(f"repos/{api.repository}/git/matching-refs/heads/{urllib.parse.quote(prefix)}")
    names = [_str(ref.get("ref")) or "" for ref in refs]
    return [name[len("refs/heads/"):] for name in names if name.startswith("refs/heads/" + prefix)]


def default_branch(api: GitHubApi) -> str | None:
    return _str(_object(api.get_json(f"repos/{api.repository}")).get("default_branch"))
