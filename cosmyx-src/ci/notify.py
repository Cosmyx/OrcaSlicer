"""Tell the Cosmyx n8n webhook how a CI run of the fork ended.

Usage:

    notify.py send --problem <problem> [--outcome success|failure|cancelled]
                   [--items-json <json> | --items-file <path>]
                   [--summary <text> | --summary-file <path>]
                   [--context-json <json>] [--no-lookup] [--dry-run]
    notify.py run --done <problem> --failed <problem> [--release] [...]
    notify.py upstream-release [--upstream-repo OrcaSlicer/OrcaSlicer] [--prefix UPSTREAM/] [...]

`run` reports another, completed run: the `toJSON(github.event.workflow_run)`
of a `workflow_run` event, read from the COSMYX_RUN_JSON environment variable.
It sends `--done` when that run succeeded, else `--failed` with its failed
jobs; with `--release`, the draft release whose assets that run uploaded is
described. Watching from a workflow of our own keeps Orca's workflow files
untouched, so they merge from upstream with no conflict, and no list of Orca
job names can go stale when upstream renames its jobs. `upstream-release` sends
`upstream-release-available` while the latest stable release of the upstream
repository is newer than every frozen `UPSTREAM/<version>` branch of the fork
(the base of the current DEV_V<n>); it sends nothing otherwise, and n8n
deduplicates the repeats on the target and the release tag.

The webhook URL and its credentials come from the environment only
(`COSMYX_WEBHOOK_URL`, `COSMYX_WEB_CREDENTIALS`), never from the command line,
so they cannot show in a process list or a log. A notification never fails
the job: a missing secret or a webhook error is reported in the run summary
and the script still exits 0. Only a usage error exits 2.

The payload is schema `cosmyx-ci-notify/2`, which the n8n receiver reads:
every key is always present and an unknown value is null, never guessed. What
the workflow does not pass is looked up on GitHub with the job token
(notify_github.py); a lookup that fails leaves the value null and adds a note
to the run summary. The payload carries identifiers, links and the tail of
failed job logs as GitHub serves them (secrets already masked by GitHub, and
masked again here), never file contents, and stays under MAX_PAYLOAD_BYTES.
Items and summaries that can grow may come as files (`--items-file`,
`--summary-file`): Linux caps each environment variable and argument at
128 KiB.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

import notify_github as gh_lookup  # noqa: E402

EXIT_OK = 0
EXIT_USAGE = 2

SCHEMA = "cosmyx-ci-notify/2"
# The problem names the n8n receiver knows, limited to the ones the fork's
# workflows send: Build all (build-*), Publish to draft release (release-*) and
# the upstream mirror (sync-*, upstream-release-available).
PROBLEMS = (
    "sync-replay-failed",
    "sync-safety-refused",
    "build-failed",
    "release-failed",
    "build-done",
    "release-done",
    "upstream-release-available",
)
# Problems that report a run that ended without failure.
DONE_PROBLEMS = ("build-done", "release-done", "upstream-release-available")
# Problems of a build or release run: their payload lists the run's artifacts.
BUILD_PROBLEMS = ("build-failed", "release-failed", "build-done", "release-done")
OUTCOMES = ("success", "failure", "cancelled")
ITEM_KINDS = ("job", "release")
ITEM_KEYS = ("kind", "id", "url", "details")

# Context keys, in payload order. Every key is always present; unknown is null.
# The schema keeps keys the fork no longer fills (dev_sha, twin_sha...): they stay null.
CONTEXT_KEYS = (
    "workflow", "event", "rerun", "actor", "triggering_actor", "run_number", "run_attempt",
    "started_at", "duration_seconds", "branch", "parent_branch", "target", "upstream_ref",
    "mode", "os", "dry_run", "version", "profile_version",
    "upstream_sha", "dev_sha", "previous_dev_sha", "dev_changed", "rebased_prs", "guard_other_changed",
    "ci_ref", "twin_sha", "previous_twin_sha",
)
# Context keys a workflow may pass with --context-json (scalars only).
CONTEXT_INPUT_KEYS = tuple(key for key in CONTEXT_KEYS[CONTEXT_KEYS.index("parent_branch"):]
                           if key not in ("rebased_prs", "guard_other_changed"))
CONTEXT_BOOL_KEYS = ("dry_run", "dev_changed")
# Details per item kind, in payload order.
DETAIL_KEYS = {
    "job": ("job_name", "job_url", "failed_step", "log_tail"),
    "release": ("name", "published_at"),
}
# Details a producer may pass in an item; the others are looked up.
DETAIL_INPUT_KEYS = {"job": (), "release": ("name", "published_at")}

# Bounds that keep the payload small whatever the caller passes.
MAX_ITEMS = 100
MAX_SUMMARY = 300
MAX_FIELD = 500
MAX_LOG_LOOKUPS = 10
MAX_ARTIFACTS = 50
MAX_RELEASE_ASSETS = 20
# The release notes keep their lines (Markdown), unlike every other field.
MAX_CHANGELOG = 6000
MAX_PAYLOAD_BYTES = 64 * 1024
# Bound of one run summary note: notes may quote exception or job text.
MAX_NOTE = 300
SHORT_LOG_LINES = 10
TIMEOUT_SECONDS = 15
# Last resort of fit_payload: every string of the payload cut to this length.
MIN_STRING = 64

# Log tail window: the lines before the last error mark of the job log.
LOG_TAIL_LINES = 30
LOG_LINE_CHARS = 300
LOG_TAIL_CHARS = 6000

WEBHOOK_ENV = "COSMYX_WEBHOOK_URL"
CREDENTIALS_ENV = "COSMYX_WEB_CREDENTIALS"
HEADER_NAME = "token"
RUN_ENV = "COSMYX_RUN_JSON"


class UsageError(ValueError):
    """Bad arguments from the caller: exit 2."""


# ---------------------------------------------------------------------------
# Masking and run summary
# ---------------------------------------------------------------------------

# Environment variables whose values are secrets and must never be printed.
SECRET_ENV_NAMES = (WEBHOOK_ENV, CREDENTIALS_ENV, "UPSTREAM_SYNC_TOKEN", "GH_TOKEN", "GITHUB_TOKEN")
# Shorter values are not masked: they would hide ordinary words in the logs.
_MIN_SECRET_LENGTH = 4
_URL_CREDENTIALS_RE = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/@\s]+@")
_TOKEN_RE = re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")
_AUTH_HEADER_RE = re.compile(r"(?i)\b(authorization|token)(\s*[:=]\s*)(bearer\s+|basic\s+|token\s+)?\S+")
REDACTED = "***"


def _secret_values(environ: Mapping[str, str]) -> list[str]:
    values: list[str] = []
    for name in SECRET_ENV_NAMES:
        raw = environ.get(name) or ""
        # A secret pasted with line breaks is masked whole and line by line,
        # since a log line may carry only one part of it.
        for candidate in [raw, *raw.splitlines()]:
            candidate = candidate.strip()
            if len(candidate) >= _MIN_SECRET_LENGTH and candidate not in values:
                values.append(candidate)
    # Longest first, so a value that contains another one is masked whole.
    return sorted(values, key=len, reverse=True)


def redact(text: str, environ: Mapping[str, str] | None = None) -> str:
    """Mask credentials: secret env values, tokens, URL user info, auth headers."""
    if not text:
        return text
    for value in _secret_values(os.environ if environ is None else environ):
        text = text.replace(value, REDACTED)
    text = _URL_CREDENTIALS_RE.sub(r"\1" + REDACTED + "@", text)
    text = _TOKEN_RE.sub(REDACTED, text)
    return _AUTH_HEADER_RE.sub(lambda m: m.group(1) + m.group(2) + REDACTED, text)


def write_summary(markdown: str) -> None:
    """Append markdown to the job summary; print it when not in GitHub Actions."""
    text = redact(markdown).rstrip("\n") + "\n"
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with open(target, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    else:
        sys.stdout.write(text)
        sys.stdout.flush()


def annotate(level: str, message: str) -> None:
    """Print a workflow command annotation (::notice, ::warning or ::error)."""
    escaped = redact(message).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    print(f"::{level}::{escaped}", flush=True)


def _clean_text(text: str) -> str:
    """`text` with every lone surrogate replaced, so UTF-8 can always encode it."""
    return text.encode("utf-8", "surrogatepass").decode("utf-8", "replace")


def _one_line(text: Any, limit: int, environ: Mapping[str, str] | None = None) -> str:
    """`text` masked, on one line, cut to `limit` characters.

    Secrets are masked before the cut, so a bound never leaves a fragment of a
    secret unmasked.
    """
    flat = " ".join(redact(_clean_text(str(text)), environ).split())
    if len(flat) > limit:
        flat = flat[: limit - 1].rstrip() + "\u2026"
    return flat


def summary_text(text: Any, environ: Mapping[str, str] | None = None) -> str:
    """Text that did not originate here (exception text, looked-up values, caller input),
    made safe for the run summary: masked, on one line and cut to MAX_NOTE."""
    return _one_line(text, MAX_NOTE, environ)


def _text_or_none(value: Any, limit: int = MAX_FIELD, environ: Mapping[str, str] | None = None) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    return _one_line(value, limit, environ) or None


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


_TIMESTAMP_RE = re.compile(r"^\ufeff?\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z ?")
_ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_ERROR_MARK = "##[error]"


def log_tail(text: str, environ: Mapping[str, str] | None = None) -> str | None:
    """The last lines before the job's last error mark, without timestamps or colours.

    Secrets are masked before any line is cut, so a bound never leaves a
    fragment of a secret unmasked.
    """
    text = redact(_clean_text(text), environ)
    lines = [_CONTROL_RE.sub("", _ANSI_RE.sub("", _TIMESTAMP_RE.sub("", line))).rstrip()
             for line in text.splitlines()]
    end = max((index + 1 for index, line in enumerate(lines) if _ERROR_MARK in line), default=len(lines))
    window = [line[:LOG_LINE_CHARS] for line in lines[:end] if line.strip()][-LOG_TAIL_LINES:]
    tail = "\n".join(window)
    if len(tail) > LOG_TAIL_CHARS:
        tail = tail[-LOG_TAIL_CHARS:].split("\n", 1)[-1]
    return tail or None


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------


def parse_items(items_json: str, environ: Mapping[str, str] | None = None) -> tuple[list[dict[str, Any]], int]:
    """Validated items and the number dropped beyond MAX_ITEMS."""
    try:
        raw = json.loads(items_json or "[]")
    except json.JSONDecodeError as error:
        raise UsageError(f"--items-json is not valid JSON: {error.msg}") from None
    if not isinstance(raw, list):
        raise UsageError("--items-json must be a JSON array")
    items: list[dict[str, Any]] = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise UsageError(f"item {index} must be an object")
        unknown = sorted(set(entry) - set(ITEM_KEYS))
        if unknown:
            raise UsageError(f"item {index} has unknown keys: {', '.join(unknown)}")
        kind = entry.get("kind")
        if kind not in ITEM_KINDS:
            raise UsageError(f"item {index} kind must be one of {', '.join(ITEM_KINDS)}")
        if "id" not in entry or not isinstance(entry["id"], (str, int)) or isinstance(entry["id"], bool):
            raise UsageError(f"item {index} needs an id (string or number)")
        item: dict[str, Any] = {"kind": kind, "id": _one_line(entry["id"], MAX_FIELD, environ)}
        if "url" in entry:
            if not isinstance(entry["url"], str):
                raise UsageError(f"item {index} url must be a string")
            item["url"] = _one_line(entry["url"], MAX_FIELD, environ)
        if "details" in entry:
            details = entry["details"]
            if not isinstance(details, dict):
                raise UsageError(f"item {index} details must be an object")
            # An unknown key is refused, so nothing unplanned (such as file contents) reaches the payload.
            unknown = sorted(set(details) - set(DETAIL_INPUT_KEYS[kind]))
            if unknown:
                raise UsageError(f"item {index} details has unknown keys: {', '.join(unknown)}")
            if not all(v is None or isinstance(v, str) for v in details.values()):
                raise UsageError(f"item {index} details must be strings or null")
            item["details"] = {k: _text_or_none(v, environ=environ) for k, v in details.items()}
        items.append(item)
    return items[:MAX_ITEMS], max(0, len(items) - MAX_ITEMS)


def parse_context(context_json: str, environ: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Validated workflow context; an empty string counts as unknown."""
    try:
        raw = json.loads(context_json or "{}")
    except json.JSONDecodeError as error:
        raise UsageError(f"--context-json is not valid JSON: {error.msg}") from None
    if not isinstance(raw, dict):
        raise UsageError("--context-json must be a JSON object")
    unknown = sorted(set(raw) - set(CONTEXT_INPUT_KEYS))
    if unknown:
        raise UsageError(f"--context-json has unknown keys: {', '.join(unknown)}")
    context: dict[str, Any] = {}
    for key, value in raw.items():
        if key in CONTEXT_BOOL_KEYS:
            if isinstance(value, str) and value.strip().lower() in ("true", "false", ""):
                value = {"true": True, "false": False}.get(value.strip().lower())
            if not (value is None or isinstance(value, bool)):
                raise UsageError(f"--context-json {key} must be true, false or null")
            context[key] = value
        elif value is None or isinstance(value, (str, int)) and not isinstance(value, bool):
            context[key] = _text_or_none(value, environ=environ)
        else:
            raise UsageError(f"--context-json {key} must be a string or null")
    return context


def read_input_file(path: str, inline: str, what: str) -> str:
    """The text of a hand-over file; the inline value, with a warning, when it cannot be read."""
    if not path:
        return inline
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        annotate("warning", summary_text(f"notify: the {what} file could not be read "
                                         f"({type(error).__name__}); the inline {what} is sent instead"))
        return inline


# ---------------------------------------------------------------------------
# Payload
# ---------------------------------------------------------------------------


def run_url(environ: Mapping[str, str]) -> str:
    repository = environ.get("GITHUB_REPOSITORY", "")
    run_id = environ.get("GITHUB_RUN_ID", "")
    if not repository or not run_id:
        return ""
    server = (environ.get("GITHUB_SERVER_URL") or "https://github.com").rstrip("/")
    return f"{server}/{repository}/actions/runs/{run_id}"


def _iso_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    # A valid ISO string can still fall outside datetime's range once moved to UTC
    # (OverflowError): an unusable timestamp is unknown, never a crash.
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc) if parsed.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


def base_context(environ: Mapping[str, str], inputs: Mapping[str, Any] | None = None,
                 run: Mapping[str, Any] | None = None, now: datetime | None = None) -> dict[str, Any]:
    """Context from the run environment, the workflow inputs and the run lookup."""
    run = run or {}
    attempt = _int_or_none(environ.get("GITHUB_RUN_ATTEMPT")) or _int_or_none(run.get("run_attempt"))
    started = _iso_utc(run.get("started_at"))
    # A completed run (workflow_run) ended at its updated_at; a running one is still going now.
    ended = _iso_utc(run.get("updated_at")) or (now.astimezone(timezone.utc) if now is not None else None)
    duration = None
    if started is not None and ended is not None:
        seconds = int((ended - started).total_seconds())
        duration = seconds if seconds >= 0 else None

    def text(value: Any) -> str | None:
        return _text_or_none(value, environ=environ)

    context: dict[str, Any] = dict.fromkeys(CONTEXT_KEYS)
    context.update({
        "workflow": text(environ.get("GITHUB_WORKFLOW")),
        "event": text(environ.get("GITHUB_EVENT_NAME") or run.get("event")),
        "rerun": None if attempt is None else attempt > 1,
        "actor": text(environ.get("GITHUB_ACTOR") or run.get("actor")),
        "triggering_actor": text(environ.get("GITHUB_TRIGGERING_ACTOR") or run.get("triggering_actor")),
        "run_number": _int_or_none(environ.get("GITHUB_RUN_NUMBER")) or _int_or_none(run.get("run_number")),
        "run_attempt": attempt,
        "started_at": started.strftime("%Y-%m-%dT%H:%M:%SZ") if started else None,
        "duration_seconds": duration,
        "branch": text(environ.get("GITHUB_HEAD_REF") or environ.get("GITHUB_REF_NAME")),
        # A pull request run knows its base; any other run is looked up or passed in.
        "parent_branch": text(environ.get("GITHUB_BASE_REF")),
    })
    context.update({key: value for key, value in (inputs or {}).items() if value is not None})
    return context


def default_outcome(problem: str) -> str:
    return "success" if problem in DONE_PROBLEMS else "failure"


def _check_problem(problem: str, outcome: str) -> str:
    if problem not in PROBLEMS:
        raise UsageError(f"--problem must be one of {', '.join(PROBLEMS)}")
    outcome = outcome or default_outcome(problem)
    if outcome not in OUTCOMES:
        raise UsageError(f"--outcome must be one of {', '.join(OUTCOMES)}")
    return outcome


def _redact_tree(value: Any, environ: Mapping[str, str]) -> Any:
    if isinstance(value, str):
        return redact(value, environ)
    if isinstance(value, list):
        return [_redact_tree(v, environ) for v in value]
    if isinstance(value, dict):
        return {k: _redact_tree(v, environ) for k, v in value.items()}
    return value


def build_payload(problem: str, items: Sequence[Mapping[str, Any]], summary: str, environ: Mapping[str, str],
                  context: Mapping[str, Any] | None = None, truncated: bool = False, outcome: str = "",
                  artifacts: Sequence[Mapping[str, Any]] | None = None,
                  release: Mapping[str, Any] | None = None) -> dict[str, Any]:
    outcome = _check_problem(problem, outcome)
    out_items = []
    for item in items:
        entry = {key: item[key] for key in ("kind", "id", "url") if key in item}
        given = item.get("details") or {}
        entry["details"] = {key: given.get(key) for key in DETAIL_KEYS[item["kind"]]}
        out_items.append(entry)
    payload = {
        "schema": SCHEMA,
        "repository": environ.get("GITHUB_REPOSITORY", ""),
        "workflow": environ.get("GITHUB_WORKFLOW", ""),
        "problem": problem,
        "outcome": outcome,
        "summary": _one_line(summary, MAX_SUMMARY, environ),
        "run_url": run_url(environ),
        # A pull request run has the PR head in GITHUB_HEAD_REF; every other run in GITHUB_REF_NAME.
        "branch": environ.get("GITHUB_HEAD_REF") or environ.get("GITHUB_REF_NAME", ""),
        "sha": environ.get("GITHUB_SHA", ""),
        "context": dict(context) if context is not None else base_context(environ),
        "items": out_items,
        "artifacts": [dict(a) for a in artifacts] if artifacts is not None else None,
        "release": dict(release) if release is not None else None,
        "truncated": bool(truncated),
    }
    return _redact_tree(payload, environ)


def _json_safe(value: Any) -> Any:
    """`value` with nothing strict JSON in UTF-8 refuses: lone surrogates are
    replaced, NaN and Infinity become null, any other type becomes its text."""
    if isinstance(value, str):
        return _clean_text(value)
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, Mapping):
        return {_clean_text(str(k)): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return _clean_text(str(value))


def encode_payload(payload: Mapping[str, Any]) -> bytes:
    """The payload as strict JSON in UTF-8; it cannot fail whatever the payload holds."""
    return json.dumps(_json_safe(payload), ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")


def _cut_strings(value: Any, limit: int) -> Any:
    if isinstance(value, str):
        return value if len(value) <= limit else value[: limit - 1] + "\u2026"
    if isinstance(value, list):
        return [_cut_strings(v, limit) for v in value]
    if isinstance(value, dict):
        return {k: _cut_strings(v, limit) for k, v in value.items()}
    return value


def fit_payload(payload: dict[str, Any], limit: int = MAX_PAYLOAD_BYTES) -> dict[str, Any]:
    """The payload cut down to `limit` bytes, `truncated` set when anything was cut.

    Cut in order, stopping as soon as it fits: log tails to their last lines,
    log tails, item details from the last item back, artifacts from the end,
    release assets from the end, the release changelog, items from the end,
    then every string of the payload to MIN_STRING characters. Every list is
    bounded before this, so the last step always fits a limit of 64 KiB.
    """
    if len(encode_payload(payload)) <= limit:
        return payload
    fitted = copy.deepcopy(payload)
    fitted["truncated"] = True

    def fits() -> bool:
        return len(encode_payload(fitted)) <= limit

    def pop_until_fits(values: Any) -> bool:
        while isinstance(values, list) and values and not fits():
            values.pop()
        return fits()

    details = [item["details"] for item in fitted["items"] if isinstance(item.get("details"), dict)]
    for item_details in details:
        if item_details.get("log_tail"):
            item_details["log_tail"] = "\n".join(item_details["log_tail"].split("\n")[-SHORT_LOG_LINES:])
    if fits():
        return fitted
    for item_details in details:
        if "log_tail" in item_details:
            item_details["log_tail"] = None
    if fits():
        return fitted
    for item in reversed(fitted["items"]):
        item["details"] = None
        if fits():
            return fitted
    release = fitted.get("release")
    if (pop_until_fits(fitted.get("artifacts"))
            or pop_until_fits(release.get("assets") if isinstance(release, dict) else None)):
        return fitted
    if isinstance(release, dict) and release.get("changelog"):
        release["changelog"] = None
        if fits():
            return fitted
    if pop_until_fits(fitted["items"]):
        return fitted
    return _cut_strings(fitted, MIN_STRING)


# ---------------------------------------------------------------------------
# Lookups
# ---------------------------------------------------------------------------


class Enriched:
    """What the lookups add: the context, the items, the artifacts, the release and cuts."""

    def __init__(self, context: dict[str, Any], items: list[dict[str, Any]]) -> None:
        self.context = context
        self.items = items
        self.artifacts: list[dict[str, Any]] | None = None
        self.release: dict[str, Any] | None = None
        self.cut = False


def _release_payload(found: Mapping[str, Any], environ: Mapping[str, str]) -> tuple[dict[str, Any], bool]:
    """The payload's release {url, assets: [{name, url}], changelog} and whether it was cut.

    `changelog` (the release notes) keeps its lines; it is masked and cut to
    MAX_CHANGELOG characters.
    """
    changelog = found.get("body")
    cut = False
    if changelog:
        changelog = redact(_clean_text(changelog).replace("\r\n", "\n"), environ).strip("\n")
        cut = len(changelog) > MAX_CHANGELOG
        if cut:
            changelog = changelog[: MAX_CHANGELOG - 1].rstrip() + "\u2026"
    assets = found.get("assets") or []
    release = {
        "url": _text_or_none(found.get("url"), environ=environ),
        "assets": [{"name": _text_or_none(a.get("name"), environ=environ),
                    "url": _text_or_none(a.get("url"), environ=environ)} for a in assets[:MAX_RELEASE_ASSETS]],
        "changelog": changelog or None,
    }
    return release, cut or len(assets) > MAX_RELEASE_ASSETS


def _job_item(job: Mapping[str, Any], api: gh_lookup.GitHubApi, environ: Mapping[str, str],
              read_log: bool, notes: list[str], lookup: Callable[[str, Callable[[], Any]], Any]) -> dict[str, Any]:
    name = _text_or_none(job.get("name"), environ=environ)
    # Wrong-typed REST values are null, like every looked-up field.
    url = job.get("html_url") if isinstance(job.get("html_url"), str) else None
    details = {"job_name": name, "job_url": _text_or_none(url, environ=environ),
               "failed_step": _text_or_none(gh_lookup.failed_step(job), environ=environ)}
    item = {"kind": "job", "id": _one_line(f"{name or 'job'}: {job.get('conclusion')}", MAX_FIELD, environ),
            "details": details}
    if details["job_url"]:
        item["url"] = details["job_url"]
    job_id = job.get("id")
    if read_log and isinstance(job_id, int) and not isinstance(job_id, bool):
        log = lookup(f"log of {name}", lambda: api.get_log(job_id))
        if log is not None:
            details["log_tail"] = log_tail(log, environ)
            if getattr(log, "cut", False):
                notes.append(f"Log of {name}: only its last {gh_lookup.LOG_FETCH_BYTES} bytes were read.")
    return item


def enrich(problem: str, items: list[dict[str, Any]], inputs: Mapping[str, Any], environ: Mapping[str, str],
           api: gh_lookup.GitHubApi | None, now: datetime, notes: list[str],
           run: Mapping[str, Any] | None = None, release: bool = False) -> Enriched:
    """Context, items, artifacts and release for the payload. Never raises a lookup error.

    The job items a caller passes stand for the run's failed jobs: when the run's
    failed jobs are known, one item per failed GitHub job (matrix legs and
    reusable workflow jobs apart, each with its failed step and log tail)
    replaces them. A job still running, such as the notifying one, is never
    among them, so a caller notifying from its own failing job keeps its item.
    """
    def lookup(what: str, call: Callable[[], Any]) -> Any:
        try:
            return call()
        except gh_lookup.LookupFailed as error:
            notes.append(f"Lookup failed ({what}): {error}; left null.")
        except Exception as error:  # noqa: BLE001 - a lookup never loses the notification
            notes.append(f"Lookup error ({what}): {type(error).__name__}: {error}; left null.")
        return None

    run_id = environ.get("GITHUB_RUN_ID", "")
    if api is None or not api.usable or not run_id:
        if api is not None:
            notes.append("Lookups skipped: no GH_TOKEN, GITHUB_REPOSITORY or GITHUB_RUN_ID; "
                         "looked-up values are null.")
        return Enriched(base_context(environ, inputs, run, now), items)

    if run is None:
        run = lookup("run", lambda: gh_lookup.run_info(api, run_id)) or {}
    result = Enriched(base_context(environ, inputs, run, now), items)
    context = result.context
    if problem in BUILD_PROBLEMS:
        server = environ.get("GITHUB_SERVER_URL") or "https://github.com"
        found = lookup("artifacts", lambda: gh_lookup.run_artifacts(api, run_id, server, MAX_ARTIFACTS))
        if found is not None:
            result.artifacts = [{k: (_text_or_none(v, environ=environ) if isinstance(v, str) else v)
                                 for k, v in a.items()} for a in found[0]]
            result.cut = found[1]
    if release:
        found = lookup("release", lambda: gh_lookup.release_uploaded_between(
            api, run.get("started_at") or "", run.get("updated_at") or ""))
        if found is not None:
            result.release, cut = _release_payload(found, environ)
            result.cut = result.cut or cut
            if context["version"] is None and found.get("tag"):
                # A release tag is the version: 2.5.3.8 or v2.5.3.8 both give 2.5.3.8.
                tag = found["tag"]
                context["version"] = _text_or_none(tag[1:] if tag[:1] in "vV" else tag, environ=environ)
        else:
            notes.append("No release got assets from this run; release left null.")
    if context["parent_branch"] is None and context["branch"]:
        context["parent_branch"] = _text_or_none(
            lookup("pull request base", lambda: gh_lookup.pull_base_of(api, context["branch"])), environ=environ)

    if any(item["kind"] == "job" for item in items):
        jobs = lookup("failed jobs", lambda: gh_lookup.failed_jobs(api, run_id, environ.get("GITHUB_RUN_ATTEMPT", "")))
        if jobs:
            job_items = [_job_item(job, api, environ, index < MAX_LOG_LOOKUPS, notes, lookup)
                         for index, job in enumerate(jobs[:MAX_ITEMS])]
            result.items = job_items + [item for item in items if item["kind"] != "job"]
            result.cut = result.cut or len(jobs) > MAX_ITEMS
    result.items = result.items[:MAX_ITEMS]
    return result


# ---------------------------------------------------------------------------
# Delivery
# ---------------------------------------------------------------------------


def post(url: str, credentials: str, body: bytes, timeout: float | None = None) -> int:
    """POST the payload; returns the HTTP status, raises on any failure."""
    if urllib.parse.urlsplit(url).scheme.lower() not in ("https", "http"):
        raise ValueError("the webhook URL must start with https://")
    request = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Content-Type": "application/json", HEADER_NAME: credentials})
    # Following a redirect would resend the token header to another URL:
    # a 3xx answer is reported as a failure instead.
    opener = urllib.request.build_opener(gh_lookup.NoRedirect)
    with opener.open(request, timeout=TIMEOUT_SECONDS if timeout is None else timeout) as response:
        return response.status


def _describe_failure(error: BaseException) -> str:
    if isinstance(error, urllib.error.HTTPError):
        return f"HTTP {error.code}"
    if isinstance(error, urllib.error.URLError):
        reason = error.reason
        name = type(reason).__name__ if isinstance(reason, BaseException) else "URLError"
        return f"{name}: {reason}"
    return f"{type(error).__name__}: {error}"


def make_payload(problem: str, items_json: str, summary: str, context_json: str, environ: Mapping[str, str],
                 api: gh_lookup.GitHubApi | None, now: datetime | None = None, outcome: str = "",
                 run: Mapping[str, Any] | None = None, release: bool = False) -> tuple[dict[str, Any], list[str]]:
    """The bounded payload and the notes for the run summary."""
    outcome = _check_problem(problem, outcome)
    items, cut = parse_items(items_json, environ)
    inputs = parse_context(context_json, environ)
    notes: list[str] = []
    if cut:
        notes.append(f"{cut} items were cut to fit the notification.")
    now = now or datetime.now(timezone.utc)
    try:
        found = enrich(problem, items, inputs, environ, api, now, notes, run, release)
    except Exception as error:  # noqa: BLE001 - enrichment never loses the notification
        notes.append(f"Lookups stopped ({type(error).__name__}: {error}); looked-up values are null.")
        found = Enriched(base_context(environ, inputs, run, now), items)
    payload = fit_payload(build_payload(problem, found.items, summary, environ, found.context,
                                        bool(cut) or found.cut, outcome, found.artifacts, found.release))
    if payload["truncated"]:
        notes.append(f"The notification was cut (lists capped, or to {MAX_PAYLOAD_BYTES} bytes).")
    # Each note is masked, flattened and bounded, so external text in it can never add a summary line.
    return payload, [summary_text(note, environ) for note in notes]


def send(problem: str, items_json: str, summary: str, dry_run: bool, environ: Mapping[str, str] | None = None,
         context_json: str = "{}", lookup: bool = True, api: gh_lookup.GitHubApi | None = None,
         now: datetime | None = None, outcome: str = "", run: Mapping[str, Any] | None = None,
         release: bool = False) -> int:
    env = os.environ if environ is None else environ
    if lookup and api is None:
        api = gh_lookup.GitHubApi(env)
    payload, notes = make_payload(problem, items_json, summary, context_json, env,
                                  api if lookup else None, now, outcome, run, release)
    body = encode_payload(payload)
    heading = f"### Notify: {problem}"
    note = "".join(f"\n{line}" for line in notes)

    if dry_run:
        sys.stdout.write(redact(body.decode("utf-8"), env) + "\n")
        write_summary(f"{heading}\nDry run: notification not sent.{note}")
        return EXIT_OK
    url = (env.get(WEBHOOK_ENV) or "").strip()
    # Pasted secrets often end with a line break; one inside the value is invalid in a header.
    credentials = (env.get(CREDENTIALS_ENV) or "").strip()
    for name, value in ((WEBHOOK_ENV, url), (CREDENTIALS_ENV, credentials)):
        if not value:
            annotate("warning", f"Notification skipped: {name} is not set")
            write_summary(f"{heading}\nNotification skipped: {name} is not set")
            return EXIT_OK
    if "\n" in credentials or "\r" in credentials:
        message = f"Notification failed: {CREDENTIALS_ENV} contains a line break; set it on one line."
        annotate("warning", message)
        write_summary(f"{heading}\n{message}")
        return EXIT_OK
    try:
        status = post(url, credentials, body)
    except Exception as error:  # noqa: BLE001 - a notification never fails the job
        message = f"Notification failed: {summary_text(_describe_failure(error), env)}"
        annotate("warning", message)
        write_summary(f"{heading}\n{message}. The job result is unchanged.{note}")
        return EXIT_OK
    write_summary(f"{heading}\nNotification sent (HTTP {summary_text(status, env)}).{note}")
    return EXIT_OK


# ---------------------------------------------------------------------------
# Producers
# ---------------------------------------------------------------------------


# Conclusions of a completed run, and the outcome each one reports; any other
# conclusion (skipped, neutral, action_required, stale) sends nothing.
RUN_OUTCOMES = {"success": "success", "failure": "failure", "timed_out": "failure",
                "startup_failure": "failure", "cancelled": "cancelled"}


def watched_run(run_json: str, environ: Mapping[str, str]) -> tuple[dict[str, str], dict[str, Any], str | None]:
    """(environment, run info, outcome or None) of the completed run of a workflow_run event.

    The environment is `environ` with the run's GITHUB_* values in place of the
    notifying run's, so the payload, its links and every lookup describe the
    watched run.
    """
    try:
        raw = json.loads(run_json or "null")
    except json.JSONDecodeError as error:
        raise UsageError(f"{RUN_ENV} is not JSON: {error.msg}") from None
    run_id = raw.get("id") if isinstance(raw, dict) else None
    if not isinstance(run_id, int) or isinstance(run_id, bool):
        raise UsageError(f"{RUN_ENV} must be the workflow_run object of the event")

    def text(value: Any) -> str:
        return value if isinstance(value, str) else str(value) if isinstance(value, int) else ""

    def login(key: str) -> str:
        value = raw.get(key)
        return text(value.get("login")) if isinstance(value, dict) else ""

    pulls = raw.get("pull_requests")
    pull = pulls[0] if isinstance(pulls, list) and pulls and isinstance(pulls[0], dict) else {}
    base = pull.get("base") if isinstance(pull.get("base"), dict) else {}
    env = dict(environ)
    env.update({
        "GITHUB_RUN_ID": str(run_id),
        "GITHUB_RUN_ATTEMPT": text(raw.get("run_attempt")),
        "GITHUB_RUN_NUMBER": text(raw.get("run_number")),
        "GITHUB_WORKFLOW": text(raw.get("name")),
        "GITHUB_EVENT_NAME": text(raw.get("event")),
        "GITHUB_REF_NAME": text(raw.get("head_branch")),
        "GITHUB_HEAD_REF": "",
        "GITHUB_BASE_REF": text(base.get("ref")),
        "GITHUB_SHA": text(raw.get("head_sha")),
        "GITHUB_ACTOR": login("actor"),
        "GITHUB_TRIGGERING_ACTOR": login("triggering_actor"),
    })
    info = {"started_at": raw.get("run_started_at"), "updated_at": raw.get("updated_at"),
            "url": raw.get("html_url") if isinstance(raw.get("html_url"), str) else None}
    return env, info, RUN_OUTCOMES.get(raw.get("conclusion"))


def send_run(run_json: str, done: str, failed: str, release: bool, dry_run: bool, environ: Mapping[str, str],
             context_json: str = "{}", lookup: bool = True, api: gh_lookup.GitHubApi | None = None,
             now: datetime | None = None) -> int:
    """Send `done` or `failed` for the completed run described by `run_json`."""
    env, run, outcome = watched_run(run_json, environ)
    workflow = env["GITHUB_WORKFLOW"] or "The run"
    if outcome is None:
        write_summary(f"### Notify: {summary_text(workflow, env)}\nNothing sent: the run neither succeeded "
                      "nor failed.")
        return EXIT_OK
    if outcome == "success":
        return send(done, "[]", f"{workflow} succeeded", dry_run, env, context_json, lookup, api, now,
                    outcome, run, release)
    # The run as one job item: replaced by its failed jobs when they can be looked up.
    item = {"kind": "job", "id": f"{workflow}: {outcome}", **({"url": run["url"]} if run["url"] else {})}
    verb = "failed" if outcome == "failure" else "was cancelled"
    return send(failed, json.dumps([item]), f"{workflow} {verb}", dry_run, env, context_json, lookup, api, now,
                outcome, run, release)


_VERSION_RE = re.compile(r"[vV]?(\d+(?:\.\d+)*)")


def version_of(name: str) -> tuple[int, ...] | None:
    """The version numbers of a tag (v2.5.3) or a frozen branch suffix (2.5.3), else None."""
    match = _VERSION_RE.fullmatch(name or "")
    return tuple(int(part) for part in match.group(1).split(".")) if match else None


def upstream_release(api: gh_lookup.GitHubApi, upstream_repo: str, prefix: str,
                     environ: Mapping[str, str]) -> tuple[str, str, str] | None:
    """(items JSON, summary, context JSON) of a newer upstream release, or None when there is none.

    Raises LookupFailed when the releases or branches cannot be read.
    """
    latest = gh_lookup.latest_release(api, upstream_repo)
    newest = version_of(latest["tag"] or "")
    if newest is None:
        raise gh_lookup.LookupFailed("the latest upstream release has no version tag")
    bases = [(version_of(name[len(prefix):]), name) for name in gh_lookup.branches_with_prefix(api, prefix)]
    bases = [(version, name) for version, name in bases if version is not None]
    if not bases:
        raise gh_lookup.LookupFailed(f"no {prefix}<version> branch on the fork")
    base_version, base = max(bases)
    if newest <= base_version:
        return None
    target = None
    try:
        target = gh_lookup.default_branch(api)
    except gh_lookup.LookupFailed:
        pass
    tag = latest["tag"]
    item = {"kind": "release", "id": tag, "details": {"name": latest["name"], "published_at": latest["published_at"]}}
    if latest["url"]:
        item["url"] = latest["url"]
    summary = f"{upstream_repo} release {tag} is available; {target or 'the fork'} is based on {base}"
    context = {"target": target, "upstream_ref": base}
    return json.dumps([item]), summary, json.dumps(context)


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="notify.py", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--context-json", default="{}",
                       help=f"JSON object with any of: {', '.join(CONTEXT_INPUT_KEYS)}")
        p.add_argument("--no-lookup", action="store_true", help="look nothing up on GitHub")
        p.add_argument("--dry-run", action="store_true", help="print the payload, send nothing")

    p = sub.add_parser("send", help="send one notification")
    p.add_argument("--problem", required=True, choices=PROBLEMS)
    p.add_argument("--outcome", default="", choices=("",) + OUTCOMES,
                   help="run outcome (default: success for *-done problems, else failure)")
    p.add_argument("--items-json", default="[]", help="JSON array of {kind, id, url, details}")
    p.add_argument("--items-file", default="", help="read the items JSON from this file (wins over --items-json)")
    p.add_argument("--summary", default="", help="one line shown in the notification")
    p.add_argument("--summary-file", default="", help="read the summary from this file (wins over --summary)")
    common(p)

    p = sub.add_parser("run", help=f"report the completed run of the {RUN_ENV} environment variable")
    p.add_argument("--done", required=True, choices=DONE_PROBLEMS)
    p.add_argument("--failed", required=True, choices=tuple(x for x in PROBLEMS if x not in DONE_PROBLEMS))
    p.add_argument("--release", action="store_true", help="describe the draft release the run uploaded to")
    common(p)

    p = sub.add_parser("upstream-release", help="send upstream-release-available while upstream is ahead")
    p.add_argument("--upstream-repo", default="OrcaSlicer/OrcaSlicer")
    p.add_argument("--prefix", default="UPSTREAM/", help="prefix of the fork's frozen upstream branches")
    common(p)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    env = os.environ
    try:
        if args.command == "send":
            return send(args.problem, read_input_file(args.items_file, args.items_json, "items"),
                        read_input_file(args.summary_file, args.summary, "summary"), args.dry_run,
                        context_json=args.context_json, lookup=not args.no_lookup, outcome=args.outcome)
        if args.command == "run":
            return send_run(env.get(RUN_ENV, ""), args.done, args.failed, args.release, args.dry_run,
                            env, args.context_json, not args.no_lookup)
        api = gh_lookup.GitHubApi(env)
        if args.no_lookup or not api.usable:
            write_summary("### Notify: upstream-release-available\nNot checked: lookups are off or no token.")
            return EXIT_OK
        try:
            found = upstream_release(api, args.upstream_repo, args.prefix, env)
        except gh_lookup.LookupFailed as error:
            annotate("warning", summary_text(f"Upstream release not checked: {error}"))
            write_summary(f"### Notify: upstream-release-available\n"
                          f"{summary_text(f'Not checked: {error}; checked again next run.')}")
            return EXIT_OK
        if found is None:
            write_summary("### Notify: upstream-release-available\nNo upstream release newer than the fork's base.")
            return EXIT_OK
        items, summary, context = found
        return send("upstream-release-available", items, summary, args.dry_run, context_json=context, api=api)
    except UsageError as error:
        annotate("error", summary_text(f"notify: {error}"))
        return EXIT_USAGE


if __name__ == "__main__":
    # Python writes to a pipe in the locale encoding (cp1252 on a Windows runner): force UTF-8.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
