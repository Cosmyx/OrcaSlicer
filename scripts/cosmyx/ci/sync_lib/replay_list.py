"""Read and validate `.github/cosmyx/dev-replay.json` (contract 1.5)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Tuple

from common import EXIT_USAGE, CosmyxCIError

REPLAY_PATH = ".github/cosmyx/dev-replay.json"
SCHEMA = 1
TOP_KEYS = ("schema", "rebase_prs", "entries", "decisions")
ENTRY_KEYS = ("branch",)
# Characters git refuses in a branch name, plus the sequences it forbids.
_BAD_REF_CHARS = set(" ~^:?*[\\\x7f")
_BAD_REF_PARTS = ("..", "@{", "//")
_DECISION_NUMBER = re.compile(r"^[0-9]{4}$")


@dataclass(frozen=True)
class ReplayList:
    rebase_prs: bool
    branches: Tuple[str, ...]
    # Numbers of the wiki/decisions files a replayed commit may touch, ascending.
    decisions: Tuple[str, ...] = ()


def _usage(message: str) -> CosmyxCIError:
    return CosmyxCIError(f"{REPLAY_PATH}: {message}", exit_code=EXIT_USAGE)


def valid_branch_name(name: str) -> bool:
    """A conservative subset of `git check-ref-format --branch`."""
    if not name or name.startswith(("-", "/", ".")) or name.endswith(("/", ".", ".lock")):
        return False
    if any(ord(ch) < 32 or ch in _BAD_REF_CHARS for ch in name):
        return False
    if any(part in name for part in _BAD_REF_PARTS) or name == "@":
        return False
    return all(part and not part.startswith(".") and not part.endswith(".lock") for part in name.split("/"))


def parse(text: str) -> ReplayList:
    """Parse the file; any unknown key or malformed value is a usage error (exit 2)."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise _usage(f"not valid JSON ({error.msg}, line {error.lineno})") from None
    if not isinstance(data, dict):
        raise _usage("the top level must be an object")
    unknown = sorted(set(data) - set(TOP_KEYS))
    if unknown:
        raise _usage(f"unknown keys: {', '.join(unknown)}")
    if data.get("schema") != SCHEMA or isinstance(data.get("schema"), bool):
        raise _usage(f"schema must be {SCHEMA}")
    rebase_prs = data.get("rebase_prs", False)
    if not isinstance(rebase_prs, bool):
        raise _usage("rebase_prs must be true or false")
    entries = data.get("entries")
    if not isinstance(entries, list) or not entries:
        raise _usage("entries must be a non-empty array")
    branches: list[str] = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise _usage(f"entry {index} must be an object")
        unknown = sorted(set(entry) - set(ENTRY_KEYS))
        if unknown:
            raise _usage(f"entry {index} has unknown keys: {', '.join(unknown)}")
        branch = entry.get("branch")
        if not isinstance(branch, str) or not valid_branch_name(branch):
            raise _usage(f"entry {index} needs a valid branch name")
        if branch in branches:
            raise _usage(f"branch {branch} is listed twice")
        branches.append(branch)
    decisions = data.get("decisions", [])
    if not isinstance(decisions, list) or not all(
            isinstance(number, str) and _DECISION_NUMBER.match(number) for number in decisions):
        raise _usage('decisions must be an array of 4-digit strings such as "0243"')
    # One canonical form, so two lists that allow the same files read the same.
    if decisions != sorted(set(decisions)):
        raise _usage("decisions must be listed once each, in ascending order")
    return ReplayList(rebase_prs=rebase_prs, branches=tuple(branches), decisions=tuple(decisions))
