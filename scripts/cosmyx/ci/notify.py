"""Tell the Cosmyx n8n webhook that a CI run needs a human.

Usage:

    notify.py send --problem <problem> [--items-json <json>] [--summary <text>] [--dry-run]

The webhook URL and its credentials come from the environment only
(`COSMYX_WEBHOOK_URL`, `COSMYX_WEB_CREDENTIALS`), never from the command line,
so they cannot show in a process list or a log. A notification never fails
the job: a missing secret or a webhook error is reported in the run summary
and the script still exits 0. Only a usage error exits 2.

The payload carries identifiers and links only, never file contents.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Mapping, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import EXIT_OK, EXIT_USAGE, annotate, redact, run_main, write_summary  # noqa: E402
from utf8_stdio import use_utf8_stdio  # noqa: E402

SCHEMA = "cosmyx-ci-notify/1"
PROBLEMS = (
    "sync-replay-failed",
    "sync-safety-refused",
    "guard-upstream-changed",
    "prs-in-conflict",
    "build-failed",
    "release-failed",
)
ITEM_KINDS = ("pr", "file", "job", "commit")
ITEM_KEYS = ("kind", "id", "url")

# Bounds that keep the payload small whatever the caller passes.
MAX_ITEMS = 100
MAX_SUMMARY = 300
MAX_FIELD = 500
TIMEOUT_SECONDS = 15

WEBHOOK_ENV = "COSMYX_WEBHOOK_URL"
CREDENTIALS_ENV = "COSMYX_WEB_CREDENTIALS"
HEADER_NAME = "token"


class UsageError(ValueError):
    """Bad arguments from the caller: exit 2."""


def _one_line(text: str, limit: int) -> str:
    flat = " ".join(str(text).split())
    if len(flat) > limit:
        flat = flat[: limit - 1].rstrip() + "\u2026"
    return flat


def parse_items(items_json: str) -> tuple[list[dict[str, str]], int]:
    """Validated items and the number dropped beyond MAX_ITEMS."""
    try:
        raw = json.loads(items_json or "[]")
    except json.JSONDecodeError as error:
        raise UsageError(f"--items-json is not valid JSON: {error.msg}") from None
    if not isinstance(raw, list):
        raise UsageError("--items-json must be a JSON array")
    items: list[dict[str, str]] = []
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
        item = {"kind": kind, "id": _one_line(str(entry["id"]), MAX_FIELD)}
        if "url" in entry:
            if not isinstance(entry["url"], str):
                raise UsageError(f"item {index} url must be a string")
            item["url"] = _one_line(entry["url"], MAX_FIELD)
        items.append(item)
    dropped = max(0, len(items) - MAX_ITEMS)
    return items[:MAX_ITEMS], dropped


def run_url(environ: Mapping[str, str]) -> str:
    repository = environ.get("GITHUB_REPOSITORY", "")
    run_id = environ.get("GITHUB_RUN_ID", "")
    if not repository or not run_id:
        return ""
    server = (environ.get("GITHUB_SERVER_URL") or "https://github.com").rstrip("/")
    return f"{server}/{repository}/actions/runs/{run_id}"


def build_payload(
    problem: str,
    items: Sequence[Mapping[str, str]],
    summary: str,
    environ: Mapping[str, str],
) -> dict[str, Any]:
    if problem not in PROBLEMS:
        raise UsageError(f"--problem must be one of {', '.join(PROBLEMS)}")
    return {
        "schema": SCHEMA,
        "repository": environ.get("GITHUB_REPOSITORY", ""),
        "workflow": environ.get("GITHUB_WORKFLOW", ""),
        "problem": problem,
        "summary": _one_line(summary, MAX_SUMMARY),
        "run_url": run_url(environ),
        # A pull request run has the PR head in GITHUB_HEAD_REF; every other run in GITHUB_REF_NAME.
        "branch": environ.get("GITHUB_HEAD_REF") or environ.get("GITHUB_REF_NAME", ""),
        "sha": environ.get("GITHUB_SHA", ""),
        "items": [dict(item) for item in items],
    }


def encode_payload(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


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


def send(problem: str, items_json: str, summary: str, dry_run: bool,
         environ: Mapping[str, str] | None = None) -> int:
    env = os.environ if environ is None else environ
    items, dropped = parse_items(items_json)
    payload = build_payload(problem, items, summary, env)
    body = encode_payload(payload)
    heading = f"### Notify: {problem}"
    note = f"\n{dropped} more items were left out of the notification." if dropped else ""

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
        message = redact(f"Notification failed: {_describe_failure(error)}", env)
        annotate("warning", message)
        write_summary(f"{heading}\n{message}. The job result is unchanged.")
        return EXIT_OK
    write_summary(f"{heading}\nNotification sent (HTTP {status}).{note}")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="notify.py", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    send_parser = sub.add_parser("send", help="send one problem notification")
    send_parser.add_argument("--problem", required=True, choices=PROBLEMS)
    send_parser.add_argument("--items-json", default="[]", help="JSON array of {kind, id, url}")
    send_parser.add_argument("--summary", default="", help="one line shown in the notification")
    send_parser.add_argument("--dry-run", action="store_true", help="print the payload, send nothing")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    def body() -> int:
        try:
            return send(args.problem, args.items_json, args.summary, args.dry_run)
        except UsageError as error:
            annotate("error", f"notify: {error}")
            return EXIT_USAGE

    return run_main(body)


if __name__ == "__main__":
    use_utf8_stdio()
    sys.exit(main())
