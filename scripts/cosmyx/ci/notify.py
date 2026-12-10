"""Tell the Cosmyx n8n webhook that a CI run needs a human.

Usage:

    notify.py send --problem <problem> [--items-json <json> | --items-file <path>]
                   [--summary <text> | --summary-file <path>]
                   [--outcome success|failure|cancelled] [--context-json <json>]
                   [--release-json <json>] [--no-lookup] [--dry-run]

The webhook URL and its credentials come from the environment only
(`COSMYX_WEBHOOK_URL`, `COSMYX_WEB_CREDENTIALS`), never from the command line,
so they cannot show in a process list or a log. A notification never fails
the job: a missing secret or a webhook error is reported in the run summary
and the script still exits 0. Only a usage error exits 2.

Every run outcome is sent, success included (`sync-done`, `build-done`,
`release-done`, `upstream-release-available`, `twin-behind`, `integration-report`);
the receiver filters. Schema `cosmyx-ci-notify/2` keeps every field of
version 1 and adds `outcome`, the run `context`, per-item `details`, the
build's `artifacts` and draft `release`, and `truncated`. What the workflow does not pass is looked up
on GitHub with the job token (notify_github.py); a lookup that fails leaves the
value null and adds a note to the run summary. The payload carries
identifiers, links and the tail of failed job logs as GitHub serves them
(secrets already masked by GitHub, and masked again here), never file
contents, and stays under MAX_PAYLOAD_BYTES.

Producers hand over their items and summary as files (`write_outputs`), never
as an environment variable or a command-line argument: Linux caps each of
those at 128 KiB, and a report that lists many pull requests or files would
otherwise stop the notification before it starts.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

import notify_github as gh_lookup  # noqa: E402
from common import EXIT_OK, EXIT_USAGE, annotate, redact, run_main, set_output, write_summary  # noqa: E402
from utf8_stdio import use_utf8_stdio  # noqa: E402

SCHEMA = "cosmyx-ci-notify/2"
PROBLEMS = (
    "sync-replay-failed",
    "sync-safety-refused",
    "guard-upstream-changed",
    "prs-in-conflict",
    "build-failed",
    "release-failed",
    "sync-done",
    "build-done",
    "release-done",
    "upstream-release-available",
    "twin-behind",
    "twin-conflict",
    "integration-report",
)
# Problems that report a run that ended without failure (a newer upstream
# release or a twin CI branch behind its source is news, not a failure: the
# pinned target never moves on its own; an integration report lists conflicts
# but never fails, decision 0255).
DONE_PROBLEMS = ("sync-done", "build-done", "release-done", "upstream-release-available", "twin-behind",
                 "integration-report")
# Problems of the build workflow: their payload lists the run's artifacts.
BUILD_PROBLEMS = ("build-failed", "release-failed", "build-done", "release-done")
OUTCOMES = ("success", "failure", "cancelled")
ITEM_KINDS = ("pr", "file", "job", "commit", "release")
ITEM_KEYS = ("kind", "id", "url", "details")

# Context keys, in payload order. Every key is always present; unknown is null.
CONTEXT_KEYS = (
    "workflow", "event", "rerun", "actor", "triggering_actor", "run_number", "run_attempt",
    "started_at", "duration_seconds", "branch", "parent_branch", "target", "upstream_ref",
    "mode", "os", "dry_run", "version", "profile_version",
    "upstream_sha", "dev_sha", "previous_dev_sha", "dev_changed", "rebased_prs", "guard_other_changed",
    "ci_ref", "twin_sha", "previous_twin_sha",
)
# Context keys a workflow may pass with --context-json.
CONTEXT_INPUT_KEYS = CONTEXT_KEYS[CONTEXT_KEYS.index("parent_branch"):]
CONTEXT_BOOL_KEYS = ("dry_run", "dev_changed")
CONTEXT_LIST_KEYS = {"rebased_prs": int, "guard_other_changed": str}
# Details per item kind, in payload order; commit items carry none.
DETAIL_KEYS = {
    "pr": ("title", "head", "author", "parent_pr", "conflict_files", "rebase_command", "mergeable",
           "conflicts_with", "attribution", "reason"),
    "file": ("upstream_commits", "lines_changed", "change", "renamed_to", "copies", "compare_url"),
    "job": ("job_name", "job_url", "failed_step", "log_tail"),
    "release": ("name", "published_at"),
}
# Details a producer may pass in an item; the others are looked up.
DETAIL_INPUT_KEYS = {
    "pr": ("head", "parent_pr", "conflict_files", "rebase_command", "mergeable", "conflicts_with",
           "attribution", "reason"),
    "file": ("upstream_commits", "lines_changed", "change", "renamed_to", "copies", "compare_url"),
    "job": (),
    "release": ("name", "published_at"),
}
COMMIT_KEYS = ("sha", "title", "author", "url")

# Bounds that keep the payload small whatever the caller passes.
MAX_ITEMS = 100
MAX_SUMMARY = 300
MAX_FIELD = 500
MAX_LIST = 20
MAX_PR_LOOKUPS = 20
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

WEBHOOK_ENV = "COSMYX_WEBHOOK_URL"
CREDENTIALS_ENV = "COSMYX_WEB_CREDENTIALS"
HEADER_NAME = "token"


class UsageError(ValueError):
    """Bad arguments from the caller: exit 2."""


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
    """Text that did not originate in this module, made safe for the run summary or an annotation.

    Every such piece (exception text, looked-up values, caller input) goes
    through here: masked, flattened to one line and cut to MAX_NOTE, so it can
    never add a summary line, flood the summary or leak a secret.
    """
    return _one_line(text, MAX_NOTE, environ)


def _text_or_none(value: Any, limit: int = MAX_FIELD, environ: Mapping[str, str] | None = None) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    text = _one_line(value, limit, environ)
    return text or None


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------


def _parse_details(kind: str, raw: Any, index: int,
                   environ: Mapping[str, str] | None = None) -> tuple[dict[str, Any], bool]:
    """Validated producer details of one item, and whether a list was capped."""
    if not isinstance(raw, dict):
        raise UsageError(f"item {index} details must be an object")
    allowed = DETAIL_INPUT_KEYS.get(kind, ())
    unknown = sorted(set(raw) - set(allowed))
    if unknown:
        raise UsageError(f"item {index} details has unknown keys: {', '.join(unknown)}")
    details: dict[str, Any] = {}
    capped = False
    for key, value in raw.items():
        if value is None:
            details[key] = None
        elif key in ("head", "name", "published_at", "rebase_command", "change", "renamed_to", "compare_url",
                     "attribution", "reason"):
            if not isinstance(value, str):
                raise UsageError(f"item {index} details.{key} must be a string")
            details[key] = _text_or_none(value, environ=environ)
        elif key in ("parent_pr", "lines_changed"):
            if _int_or_none(value) is None or isinstance(value, str):
                raise UsageError(f"item {index} details.{key} must be a number or null")
            details[key] = value
        elif key == "mergeable":
            if not isinstance(value, bool):
                raise UsageError(f"item {index} details.mergeable must be true, false or null")
            details[key] = value
        elif key == "conflicts_with":
            if not isinstance(value, list) or not all(_int_or_none(v) is not None and not isinstance(v, str)
                                                      for v in value):
                raise UsageError(f"item {index} details.conflicts_with must be a list of numbers")
            capped = capped or len(value) > MAX_LIST
            details[key] = value[:MAX_LIST]
        elif key in ("conflict_files", "copies"):
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise UsageError(f"item {index} details.{key} must be a list of strings")
            capped = capped or len(value) > MAX_LIST
            details[key] = [_one_line(v, MAX_FIELD, environ) for v in value[:MAX_LIST]]
        elif key == "upstream_commits":
            if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
                raise UsageError(f"item {index} details.upstream_commits must be a list of objects")
            commits = []
            for commit in value[:MAX_LIST]:
                extra = sorted(set(commit) - set(COMMIT_KEYS))
                if extra:
                    raise UsageError(f"item {index} upstream commit has unknown keys: {', '.join(extra)}")
                commits.append({k: _text_or_none(commit.get(k), environ=environ) for k in COMMIT_KEYS})
            capped = capped or len(value) > MAX_LIST
            details[key] = commits
    return details, capped


def parse_items(items_json: str, environ: Mapping[str, str] | None = None) -> tuple[list[dict[str, Any]], int]:
    """Validated items and the number dropped beyond MAX_ITEMS (lists cut count as one)."""
    try:
        raw = json.loads(items_json or "[]")
    except json.JSONDecodeError as error:
        raise UsageError(f"--items-json is not valid JSON: {error.msg}") from None
    if not isinstance(raw, list):
        raise UsageError("--items-json must be a JSON array")
    items: list[dict[str, Any]] = []
    capped = 0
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
            if kind == "commit":
                raise UsageError(f"item {index}: commit items carry no details")
            item["details"], was_capped = _parse_details(kind, entry["details"], index, environ)
            capped += int(was_capped)
        items.append(item)
    dropped = max(0, len(items) - MAX_ITEMS)
    return items[:MAX_ITEMS], dropped + capped


def parse_context(context_json: str, environ: Mapping[str, str] | None = None) -> tuple[dict[str, Any], bool]:
    """Validated workflow context and whether a list was capped; an empty string counts as unknown."""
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
    capped = False
    for key, value in raw.items():
        if key in CONTEXT_BOOL_KEYS:
            if isinstance(value, bool) or value is None:
                context[key] = value
            elif isinstance(value, str) and value.strip().lower() in ("true", "false", ""):
                context[key] = {"true": True, "false": False}.get(value.strip().lower())
            else:
                raise UsageError(f"--context-json {key} must be true, false or null")
        elif key in CONTEXT_LIST_KEYS:
            wanted = CONTEXT_LIST_KEYS[key]
            if value is None:
                context[key] = None
            elif isinstance(value, list) and all(isinstance(v, wanted) and not isinstance(v, bool) for v in value):
                capped = capped or len(value) > MAX_LIST
                context[key] = [v if wanted is int else _one_line(v, MAX_FIELD, environ) for v in value[:MAX_LIST]]
            else:
                raise UsageError(f"--context-json {key} must be a list of {wanted.__name__}")
        elif value is None or isinstance(value, (str, int)) and not isinstance(value, bool):
            context[key] = _text_or_none(value, environ=environ)
        else:
            raise UsageError(f"--context-json {key} must be a string or null")
    return context, capped


def parse_release(release_json: str,
                  environ: Mapping[str, str] | None = None) -> tuple[dict[str, Any] | None, bool]:
    """Validated draft release {url, assets: [{name, url}], changelog} (None when empty) and whether it was cut.

    `changelog` (the release notes, optional) keeps its lines; it is masked
    and cut to MAX_CHANGELOG characters.
    """
    try:
        raw = json.loads(release_json or "null")
    except json.JSONDecodeError as error:
        raise UsageError(f"--release-json is not valid JSON: {error.msg}") from None
    if raw is None or raw == {}:
        return None, False
    if not isinstance(raw, dict) or set(raw) - {"url", "assets", "changelog"}:
        raise UsageError("--release-json must be an object with url, assets and changelog")
    assets = raw.get("assets") or []
    if not isinstance(assets, list) or not all(isinstance(a, dict) and set(a) <= {"name", "url"} for a in assets):
        raise UsageError("--release-json assets must be a list of {name, url}")
    if raw.get("url") is not None and not isinstance(raw.get("url"), str):
        raise UsageError("--release-json url must be a string")
    changelog = raw.get("changelog")
    if changelog is not None and not isinstance(changelog, str):
        raise UsageError("--release-json changelog must be a string")
    changelog_cut = False
    if changelog is not None:
        changelog = redact(_clean_text(changelog).replace("\r\n", "\n"), environ).strip("\n")
        changelog_cut = len(changelog) > MAX_CHANGELOG
        if changelog_cut:
            changelog = changelog[: MAX_CHANGELOG - 1].rstrip() + "\u2026"
    release = {
        "url": _text_or_none(raw.get("url"), environ=environ),
        "assets": [{"name": _text_or_none(a.get("name"), environ=environ),
                    "url": _text_or_none(a.get("url"), environ=environ)}
                   for a in assets[:MAX_RELEASE_ASSETS]],
        "changelog": changelog or None,
    }
    return release, len(assets) > MAX_RELEASE_ASSETS or changelog_cut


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
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def base_context(environ: Mapping[str, str], inputs: Mapping[str, Any] | None = None,
                 run: Mapping[str, Any] | None = None, now: datetime | None = None) -> dict[str, Any]:
    """Context from the run environment, the workflow inputs and the run lookup."""
    run = run or {}
    inputs = inputs or {}
    attempt = _int_or_none(environ.get("GITHUB_RUN_ATTEMPT")) or _int_or_none(run.get("run_attempt"))
    started = _iso_utc(run.get("started_at"))
    duration = None
    if started is not None and now is not None:
        seconds = int((now.astimezone(timezone.utc) - started).total_seconds())
        duration = seconds if seconds >= 0 else None
    context: dict[str, Any] = dict.fromkeys(CONTEXT_KEYS)
    context.update({
        "workflow": _text_or_none(environ.get("GITHUB_WORKFLOW"), environ=environ),
        "event": _text_or_none(environ.get("GITHUB_EVENT_NAME") or run.get("event"), environ=environ),
        "rerun": None if attempt is None else attempt > 1,
        "actor": _text_or_none(environ.get("GITHUB_ACTOR") or run.get("actor"), environ=environ),
        "triggering_actor": _text_or_none(environ.get("GITHUB_TRIGGERING_ACTOR") or run.get("triggering_actor"),
                                          environ=environ),
        "run_number": _int_or_none(environ.get("GITHUB_RUN_NUMBER")) or _int_or_none(run.get("run_number")),
        "run_attempt": attempt,
        "started_at": started.strftime("%Y-%m-%dT%H:%M:%SZ") if started else None,
        "duration_seconds": duration,
        "branch": _text_or_none(environ.get("GITHUB_HEAD_REF") or environ.get("GITHUB_REF_NAME"), environ=environ),
        # A pull request run knows its base; any other run is looked up or passed in.
        "parent_branch": _text_or_none(environ.get("GITHUB_BASE_REF"), environ=environ),
    })
    for key, value in inputs.items():
        if value is not None:
            context[key] = value
    return context


def _item_details(item: Mapping[str, Any]) -> dict[str, Any] | None:
    keys = DETAIL_KEYS.get(item["kind"])
    if keys is None:
        return None
    given = item.get("details") or {}
    return {key: given.get(key) for key in keys}


def build_payload(
    problem: str,
    items: Sequence[Mapping[str, Any]],
    summary: str,
    environ: Mapping[str, str],
    context: Mapping[str, Any] | None = None,
    truncated: bool = False,
    outcome: str | None = None,
    artifacts: Sequence[Mapping[str, Any]] | None = None,
    release: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if problem not in PROBLEMS:
        raise UsageError(f"--problem must be one of {', '.join(PROBLEMS)}")
    outcome = outcome or default_outcome(problem)
    if outcome not in OUTCOMES:
        raise UsageError(f"--outcome must be one of {', '.join(OUTCOMES)}")
    out_items = []
    for item in items:
        entry = {key: item[key] for key in ("kind", "id", "url") if key in item}
        details = _item_details(item)
        if details is not None:
            entry["details"] = details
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


def default_outcome(problem: str) -> str:
    return "success" if problem in DONE_PROBLEMS else "failure"


def _redact_tree(value: Any, environ: Mapping[str, str]) -> Any:
    if isinstance(value, str):
        return redact(value, environ)
    if isinstance(value, list):
        return [_redact_tree(v, environ) for v in value]
    if isinstance(value, dict):
        return {k: _redact_tree(v, environ) for k, v in value.items()}
    return value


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


# Last resort of fit_payload: every string of the payload cut to this length.
MIN_STRING = 64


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
    release assets from the end, the release changelog, items from the end, then every string of the
    payload to MIN_STRING characters. Every list is bounded before this
    (MAX_ITEMS, MAX_LIST, MAX_ARTIFACTS, MAX_RELEASE_ASSETS), so the last step
    always fits a limit of 64 KiB.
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
        if "details" in item:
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


def _job_key(item_id: str) -> str:
    # build_plan.py writes "<job>: <result>".
    return item_id.rsplit(":", 1)[0] if ":" in item_id else item_id


class Enriched:
    """What the lookups add: the context, the run's artifacts (build problems only) and cuts."""

    def __init__(self, context: dict[str, Any]) -> None:
        self.context = context
        self.artifacts: list[dict[str, Any]] | None = None
        self.cut = False


def enrich(problem: str, items: list[dict[str, Any]], inputs: Mapping[str, Any], environ: Mapping[str, str],
           api: gh_lookup.GitHubApi | None, now: datetime, notes: list[str]) -> Enriched:
    """Context and artifacts for the payload; item details are filled in place. Never raises a lookup error."""
    def lookup(what: str, call: Callable[[], Any]) -> Any:
        try:
            return call()
        except gh_lookup.LookupFailed as error:
            notes.append(f"Lookup failed ({what}): {error}; left null.")
            return None
        except Exception as error:  # noqa: BLE001 - a lookup never loses the notification
            notes.append(f"Lookup error ({what}): {type(error).__name__}: {error}; left null.")
            return None

    run_id = environ.get("GITHUB_RUN_ID", "")
    if api is None or not api.usable or not run_id:
        if api is not None and not api.usable:
            notes.append("Lookups skipped: no GH_TOKEN or GITHUB_REPOSITORY; looked-up values are null.")
        return Enriched(base_context(environ, inputs, None, now))

    run = lookup("run", lambda: gh_lookup.run_info(api, run_id)) or {}
    context = base_context(environ, inputs, run, now)
    result = Enriched(context)
    if problem in BUILD_PROBLEMS:
        server = environ.get("GITHUB_SERVER_URL") or "https://github.com"
        found = lookup("artifacts", lambda: gh_lookup.run_artifacts(api, run_id, server, MAX_ARTIFACTS))
        if found is not None:
            result.artifacts = [{k: (_text_or_none(v, environ=environ) if isinstance(v, str) else v)
                                 for k, v in a.items()} for a in found[0]]
            result.cut = found[1]
    if context["parent_branch"] is None and context["branch"]:
        context["parent_branch"] = _text_or_none(
            lookup("pull request base", lambda: gh_lookup.pull_base_of(api, context["branch"])), environ=environ)

    job_items = [item for item in items if item["kind"] == "job"]
    if job_items:
        jobs = lookup("failed jobs", lambda: gh_lookup.failed_jobs(
            api, run_id, environ.get("GITHUB_RUN_ATTEMPT", "")))
        if jobs is not None:
            keys = [_job_key(item["id"]) for item in job_items]
            matched = gh_lookup.match_jobs(keys, jobs)
            logs_left = MAX_LOG_LOOKUPS
            for item, key in zip(job_items, keys):
                found = matched.get(key) or []
                if not found:
                    continue
                job = found[0]
                details = item.setdefault("details", {})
                details["job_name"] = _text_or_none(job.get("name"), environ=environ)
                # Wrong-typed REST values are null, like every looked-up field.
                url = job.get("html_url")
                details["job_url"] = _text_or_none(url, environ=environ) if isinstance(url, str) else None
                details["failed_step"] = _text_or_none(gh_lookup.failed_step(job), environ=environ)
                job_id = job.get("id")
                if logs_left > 0 and isinstance(job_id, int) and not isinstance(job_id, bool):
                    logs_left -= 1
                    log = lookup(f"log of {details['job_name']}", lambda: api.get_log(job_id))
                    if log is not None:
                        details["log_tail"] = gh_lookup.log_tail(log, environ)
                        if getattr(log, "cut", False):
                            notes.append(f"Log of {details['job_name']}: only its last "
                                         f"{gh_lookup.LOG_FETCH_BYTES} bytes were read.")

    for item in [item for item in items if item["kind"] == "pr"][:MAX_PR_LOOKUPS]:
        info = lookup(f"pull request {item['id']}", lambda: gh_lookup.pull_info(api, item["id"]))
        if info:
            details = item.setdefault("details", {})
            details["title"] = _text_or_none(info.get("title"), MAX_SUMMARY, environ)
            details["author"] = _text_or_none(info.get("author"), environ=environ)
            if not details.get("head"):
                details["head"] = _text_or_none(info.get("head"), environ=environ)
    return result


# ---------------------------------------------------------------------------
# Delivery
# ---------------------------------------------------------------------------


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # Following a redirect would resend the token header to another URL:
    # a 3xx answer is reported as a failure instead.
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401, N802
        return None


def post(url: str, credentials: str, body: bytes, timeout: float | None = None) -> int:
    """POST the payload; returns the HTTP status, raises on any failure."""
    scheme = urllib.parse.urlsplit(url).scheme.lower()
    if scheme not in ("https", "http"):
        raise ValueError("the webhook URL must start with https://")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", HEADER_NAME: credentials},
    )
    opener = urllib.request.build_opener(_NoRedirect)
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


def make_payload(problem: str, items_json: str, summary: str, context_json: str,
                 environ: Mapping[str, str], api: gh_lookup.GitHubApi | None,
                 now: datetime | None = None, outcome: str = "",
                 release_json: str = "") -> tuple[dict[str, Any], list[str]]:
    """The bounded payload and the notes for the run summary."""
    if problem not in PROBLEMS:
        raise UsageError(f"--problem must be one of {', '.join(PROBLEMS)}")
    outcome = outcome or default_outcome(problem)
    if outcome not in OUTCOMES:
        raise UsageError(f"--outcome must be one of {', '.join(OUTCOMES)}")
    items, cut = parse_items(items_json, environ)
    inputs, context_cut = parse_context(context_json, environ)
    release, release_cut = parse_release(release_json, environ)
    notes: list[str] = []
    if cut:
        notes.append(f"{cut} items or item lists were cut to fit the notification.")
    now = now or datetime.now(timezone.utc)
    try:
        found = enrich(problem, items, inputs, environ, api, now, notes)
    except Exception as error:  # noqa: BLE001 - enrichment never loses the notification
        notes.append(f"Lookups stopped ({type(error).__name__}: {error}); looked-up values are null.")
        found = Enriched(base_context(environ, inputs, None, now))
    # With --no-lookup the caller already knows looked-up values stay null: no note then.
    if problem in BUILD_PROBLEMS and found.artifacts is None and api is not None:
        notes.append("Artifacts unknown: the artifact list was not read (lookups skipped or failed); left null.")
    truncated = bool(cut) or context_cut or release_cut or found.cut
    payload = fit_payload(build_payload(problem, items, summary, environ, found.context, truncated,
                                        outcome, found.artifacts, release))
    if payload["truncated"]:
        notes.append(f"The notification was cut (lists capped, or to {MAX_PAYLOAD_BYTES} bytes).")
    # Each note is masked, flattened and bounded, so external text in it can never add a summary line.
    return payload, [summary_text(note, environ) for note in notes]


def send(problem: str, items_json: str, summary: str, dry_run: bool,
         environ: Mapping[str, str] | None = None, context_json: str = "{}",
         lookup: bool = True, api: gh_lookup.GitHubApi | None = None,
         now: datetime | None = None, outcome: str = "", release_json: str = "") -> int:
    env = os.environ if environ is None else environ
    if lookup and api is None:
        api = gh_lookup.GitHubApi(env)
    payload, notes = make_payload(problem, items_json, summary, context_json, env,
                                  api if lookup else None, now, outcome, release_json)
    body = encode_payload(payload)
    heading = f"### Notify: {problem}"
    note = "".join(f"\n{line}" for line in notes)

    if dry_run:
        sys.stdout.write(redact(body.decode("utf-8"), env) + "\n")
        write_summary(f"{heading}\nDry run: notification not sent.{note}")
        return EXIT_OK

    url = (env.get(WEBHOOK_ENV) or "").strip()
    if not url:
        annotate("notice", f"Notification skipped: {WEBHOOK_ENV} is not set")
        write_summary(f"{heading}\nNotification skipped: {WEBHOOK_ENV} is not set")
        return EXIT_OK
    # Pasted secrets often end with a line break; one inside the value is invalid in a header.
    credentials = (env.get(CREDENTIALS_ENV) or "").strip()
    if not credentials:
        annotate("notice", f"Notification skipped: {CREDENTIALS_ENV} is not set")
        write_summary(f"{heading}\nNotification skipped: {CREDENTIALS_ENV} is not set")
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
# Hand-over files
# ---------------------------------------------------------------------------


def write_outputs(items: Sequence[Mapping[str, Any]], summary: str) -> None:
    """Write the items and the summary to files and set the step outputs that name them.

    Outputs: `notify_items_file`, `notify_summary_file` (what the notify action
    reads) and `notify_summary` (one line other steps may quote). The files go
    to RUNNER_TEMP (the system temporary folder outside GitHub Actions); each
    call writes new ones, so several steps of a job never overwrite each other.
    """
    folder = os.environ.get("RUNNER_TEMP") or None
    paths = {}
    for name, text in (("items", json.dumps(list(items))), ("summary", summary)):
        handle, path = tempfile.mkstemp(prefix=f"cosmyx-notify-{name}-", suffix=".txt", dir=folder)
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        paths[name] = path
    set_output("notify_items_file", paths["items"])
    set_output("notify_summary_file", paths["summary"])
    set_output("notify_summary", summary)


def read_input_file(path: str, inline: str, what: str) -> str:
    """The text of a hand-over file; the inline value, with a warning, when it cannot be read."""
    if not path:
        return inline
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        annotate("warning", summary_text(f"notify: the {what} file could not be read "
                                         f"({type(error).__name__}); the inline {what} is sent instead",
                                         os.environ))
        return inline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="notify.py", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    send_parser = sub.add_parser("send", help="send one problem notification")
    send_parser.add_argument("--problem", required=True, choices=PROBLEMS)
    send_parser.add_argument("--items-json", default="[]", help="JSON array of {kind, id, url, details}")
    send_parser.add_argument("--items-file", default="",
                             help="read the items JSON from this file (wins over --items-json)")
    send_parser.add_argument("--summary", default="", help="one line shown in the notification")
    send_parser.add_argument("--summary-file", default="",
                             help="read the summary from this file (wins over --summary)")
    send_parser.add_argument("--outcome", default="", choices=("",) + OUTCOMES,
                             help="run outcome (default: success for *-done problems, else failure)")
    send_parser.add_argument("--context-json", default="{}",
                             help=f"JSON object with any of: {', '.join(CONTEXT_INPUT_KEYS)}")
    send_parser.add_argument("--release-json", default="", help="draft release: {url, assets: [{name, url}]}")
    send_parser.add_argument("--no-lookup", action="store_true", help="look nothing up on GitHub")
    send_parser.add_argument("--dry-run", action="store_true", help="print the payload, send nothing")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    def body() -> int:
        try:
            items_json = read_input_file(args.items_file, args.items_json, "items")
            summary = read_input_file(args.summary_file, args.summary, "summary")
            return send(args.problem, items_json, summary, args.dry_run,
                        context_json=args.context_json, lookup=not args.no_lookup,
                        outcome=args.outcome, release_json=args.release_json)
        except UsageError as error:
            annotate("error", summary_text(f"notify: {error}", os.environ))
            return EXIT_USAGE

    return run_main(body)


if __name__ == "__main__":
    use_utf8_stdio()
    sys.exit(main())
