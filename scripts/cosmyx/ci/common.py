"""Helpers shared by every Cosmyx CI script.

This module is frozen once the scaffold lands: later tasks add their own
helpers in their own modules, never here (contract 1.3). Standard library
only; every git and gh call goes through subprocess with an argument list,
so the scripts behave the same on Linux, macOS and Windows.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Callable, Mapping, Sequence

BOT_NAME = "github-actions[bot]"
BOT_EMAIL = "41898283+github-actions[bot]@users.noreply.github.com"

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_SAFETY = 3

ANNOTATION_LEVELS = ("notice", "warning", "error")

# Environment variables whose values are secrets and must never be printed.
SECRET_ENV_NAMES = (
    "COSMYX_WEBHOOK_URL",
    "COSMYX_WEB_CREDENTIALS",
    "UPSTREAM_SYNC_TOKEN",
    "GH_TOKEN",
    "GITHUB_TOKEN",
)

# Shorter values are not masked: they would hide ordinary words in the logs.
_MIN_SECRET_LENGTH = 4

_URL_CREDENTIALS_RE = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/@\s]+@")
_TOKEN_RE = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"
)
_AUTH_HEADER_RE = re.compile(r"(?i)\b(authorization|token)(\s*[:=]\s*)(bearer\s+|basic\s+|token\s+)?\S+")

REDACTED = "***"


class CosmyxCIError(RuntimeError):
    """An expected failure: its message is shown to the user, then exit 1."""

    def __init__(self, message: str, exit_code: int = EXIT_FAILED) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def repo_root() -> Path:
    """Root of the checkout that holds this file (scripts/cosmyx/ci/common.py)."""
    return Path(__file__).resolve().parents[3]


# ---------------------------------------------------------------------------
# Redaction
# ---------------------------------------------------------------------------


def _secret_values(environ: Mapping[str, str]) -> list[str]:
    values: list[str] = []
    for name in SECRET_ENV_NAMES:
        raw = environ.get(name) or ""
        # A secret pasted with line breaks is masked whole and line by line,
        # since a log line may carry only one part of it.
        for candidate in [raw, raw.strip(), *raw.splitlines()]:
            candidate = candidate.strip()
            if len(candidate) >= _MIN_SECRET_LENGTH and candidate not in values:
                values.append(candidate)
    # Longest first, so a value that contains another one is masked whole.
    return sorted(values, key=len, reverse=True)


def redact(text: str, environ: Mapping[str, str] | None = None) -> str:
    """Mask credentials: secret env values, tokens, URL user info, auth headers."""
    if not text:
        return text
    env = os.environ if environ is None else environ
    for value in _secret_values(env):
        text = text.replace(value, REDACTED)
    text = _URL_CREDENTIALS_RE.sub(r"\1" + REDACTED + "@", text)
    text = _TOKEN_RE.sub(REDACTED, text)
    text = _AUTH_HEADER_RE.sub(lambda m: m.group(1) + m.group(2) + REDACTED, text)
    return text


# ---------------------------------------------------------------------------
# GitHub Actions output (plain text elsewhere)
# ---------------------------------------------------------------------------


def _append(env_name: str, text: str) -> bool:
    target = os.environ.get(env_name)
    if not target:
        return False
    with open(target, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return True


def write_summary(markdown: str) -> None:
    """Append markdown to the job summary; print it when not in GitHub Actions."""
    text = redact(markdown).rstrip("\n") + "\n"
    if not _append("GITHUB_STEP_SUMMARY", text):
        sys.stdout.write(text)
        sys.stdout.flush()


def set_output(name: str, value: str) -> None:
    """Set a step output; a multiline value uses a delimiter that cannot clash."""
    if not name or any(ch in name for ch in "=\r\n"):
        raise ValueError(f"invalid output name: {name!r}")
    value = str(value)
    if "\n" in value or "\r" in value:
        delimiter = f"COSMYX_EOF_{uuid.uuid4().hex}"
        while delimiter in value:
            delimiter = f"COSMYX_EOF_{uuid.uuid4().hex}"
        text = f"{name}<<{delimiter}\n{value}\n{delimiter}\n"
    else:
        text = f"{name}={value}\n"
    if not _append("GITHUB_OUTPUT", text):
        sys.stdout.write(text)
        sys.stdout.flush()


def _escape_data(value: str) -> str:
    # Workflow command message escaping, see the GitHub workflow commands docs.
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_property(value: str) -> str:
    return _escape_data(value).replace(":", "%3A").replace(",", "%2C")


def annotate(level: str, message: str, title: str | None = None) -> None:
    """Print a workflow command annotation (::notice, ::warning or ::error)."""
    if level not in ANNOTATION_LEVELS:
        raise ValueError(f"unknown annotation level: {level!r}")
    prop_text = f" title={_escape_property(redact(title))}" if title else ""
    print(f"::{level}{prop_text}::{_escape_data(redact(message))}", flush=True)


# ---------------------------------------------------------------------------
# git and gh
# ---------------------------------------------------------------------------


def bot_identity() -> dict[str, str]:
    """Author and committer identity of the commits the CI makes."""
    return {
        "GIT_AUTHOR_NAME": BOT_NAME,
        "GIT_AUTHOR_EMAIL": BOT_EMAIL,
        "GIT_COMMITTER_NAME": BOT_NAME,
        "GIT_COMMITTER_EMAIL": BOT_EMAIL,
    }


def _git_env(extra: Mapping[str, str] | None) -> dict[str, str]:
    env = dict(os.environ)
    for key, value in bot_identity().items():
        env.setdefault(key, value)
    # Never stop on a credential prompt in CI.
    env.setdefault("GIT_TERMINAL_PROMPT", "0")
    if extra:
        env.update(extra)
    return env


def _run(
    tool: str,
    args: Sequence[str],
    cwd: Path | None,
    check: bool,
    input_text: str | None,
    env: Mapping[str, str] | None,
) -> subprocess.CompletedProcess:
    try:
        completed = subprocess.run(
            [tool, *args],
            cwd=str(cwd) if cwd else None,
            env=env,
            input=input_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError:
        raise CosmyxCIError(f"{tool} is not installed or not on PATH") from None
    if check and completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise CosmyxCIError(f"{tool} {redact(' '.join(args))} failed: {redact(detail)}")
    return completed


def git(
    args: Sequence[str],
    cwd: Path | None = None,
    check: bool = True,
    input_text: str | None = None,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess:
    """Run git with the bot identity as default; `env` entries override it."""
    return _run("git", args, cwd, check, input_text, _git_env(env))


def gh(args: Sequence[str], check: bool = True) -> subprocess.CompletedProcess:
    """Run the GitHub CLI (it reads GH_TOKEN or GITHUB_TOKEN from the env)."""
    env = dict(os.environ)
    env.setdefault("GH_PROMPT_DISABLED", "1")
    env.setdefault("NO_COLOR", "1")
    return _run("gh", args, None, check, None, env)


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------


def run_main(main: Callable[[], int]) -> int:
    """Run a CLI body: an expected failure prints ::error, no traceback."""
    try:
        return int(main() or EXIT_OK)
    except CosmyxCIError as error:
        annotate("error", str(error))
        return error.exit_code
