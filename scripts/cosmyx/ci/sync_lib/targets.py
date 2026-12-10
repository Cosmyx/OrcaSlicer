"""Read and validate `.github/cosmyx/sync-targets.json` (decision 0254).

The file lists the branches the sync regenerates. Each target is one branch
built as: an upstream reference (a branch such as `main`, a tag such as
`v2.5.3`, or a full commit sha) -> rename commit -> the commits of its
replayed branches, in order. The old tip of the branch is kept on its
`previous` branch.

Two optional keys per target: `mode` is `auto` (default: the scheduled sync
regenerates it) or `manual` (only the "Cosmyx DEV" workflow rebuilds it; the
scheduled sync only reports on it); `twin_of` names the source CI branch of
the target's last replayed branch when that branch is a twin CI branch (its
copy adjusted to the target's upstream reference, sync_lib/twins.py).

`decisions` lists the numbers of the `wiki/decisions` files a replayed commit
may touch. Every replayed branch carries its own copy of the file, and the
sync allows the numbers listed by the copies at the replayed tips, so a branch
adding a CI decision lists its number in the same branch.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Optional, Tuple

from common import EXIT_USAGE, CosmyxCIError

CONFIG_PATH = ".github/cosmyx/sync-targets.json"
# Replay list of the first sync, replaced by CONFIG_PATH. Only read to tell an
# upstream commit (which has neither file) from a commit of the fork.
LEGACY_PATH = ".github/cosmyx/dev-replay.json"
SCHEMA = 1
TOP_KEYS = ("schema", "targets", "decisions")
TARGET_KEYS = ("branch", "upstream_ref", "replay", "previous")
OPTIONAL_TARGET_KEYS = ("mode", "twin_of")
MODES = ("auto", "manual")
# Characters git refuses in a ref name, plus the sequences it forbids.
_BAD_REF_CHARS = set(" ~^:?*[\\\x7f")
_BAD_REF_PARTS = ("..", "@{", "//")
_DECISION_NUMBER = re.compile(r"^[0-9]{4}$")


@dataclass(frozen=True)
class Target:
    branch: str
    upstream_ref: str
    replay: Tuple[str, ...]
    previous: str
    mode: str = "auto"
    # Source CI branch of the twin CI branch replayed last (replay[-1]), or None.
    twin_of: Optional[str] = None

    @property
    def manual(self) -> bool:
        return self.mode == "manual"

    @property
    def twin(self) -> Optional[str]:
        """The twin CI branch this target replays (its last replayed branch), or None."""
        return self.replay[-1] if self.twin_of else None


@dataclass(frozen=True)
class SyncConfig:
    targets: Tuple[Target, ...]
    # Numbers of the wiki/decisions files a replayed commit may touch, ascending.
    decisions: Tuple[str, ...] = ()

    def target(self, branch: str) -> Optional[Target]:
        return next((t for t in self.targets if t.branch == branch), None)

    def require(self, branch: str) -> Target:
        found = self.target(branch)
        if found is None:
            names = ", ".join(t.branch for t in self.targets)
            raise _usage(f"no target {branch} (targets: {names})")
        return found

    @property
    def replayed(self) -> Tuple[str, ...]:
        """Every branch replayed by any target, in order of first appearance."""
        return tuple(dict.fromkeys(b for t in self.targets for b in t.replay))


def _usage(message: str) -> CosmyxCIError:
    return CosmyxCIError(f"{CONFIG_PATH}: {message}", exit_code=EXIT_USAGE)


def valid_branch_name(name: str) -> bool:
    """A conservative subset of `git check-ref-format --branch` (tags follow the same rules)."""
    if not name or name.startswith(("-", "/", ".")) or name.endswith(("/", ".", ".lock")):
        return False
    if any(ord(ch) < 32 or ch in _BAD_REF_CHARS for ch in name):
        return False
    if any(part in name for part in _BAD_REF_PARTS) or name == "@":
        return False
    return all(part and not part.startswith(".") and not part.endswith(".lock") for part in name.split("/"))


def _name(entry: dict, key: str, where: str) -> str:
    value = entry.get(key)
    if not isinstance(value, str) or not valid_branch_name(value):
        raise _usage(f"{where} needs a valid {key}")
    return value


def _target(entry: object, index: int) -> Target:
    where = f"target {index}"
    if not isinstance(entry, dict):
        raise _usage(f"{where} must be an object")
    unknown = sorted(set(entry) - set(TARGET_KEYS) - set(OPTIONAL_TARGET_KEYS))
    if unknown:
        raise _usage(f"{where} has unknown keys: {', '.join(unknown)}")
    missing = [key for key in TARGET_KEYS if key not in entry]
    if missing:
        raise _usage(f"{where} misses: {', '.join(missing)}")
    branch = _name(entry, "branch", where)
    upstream_ref = _name(entry, "upstream_ref", where)
    previous = _name(entry, "previous", where)
    replay = entry["replay"]
    if not isinstance(replay, list) or not replay:
        raise _usage(f"{where} replay must be a non-empty array of branch names")
    for name in replay:
        if not isinstance(name, str) or not valid_branch_name(name):
            raise _usage(f"{where} replay must be a non-empty array of branch names")
    if len(set(replay)) != len(replay):
        raise _usage(f"{where} replays a branch twice")
    mode = entry.get("mode", "auto")
    if mode not in MODES:
        raise _usage(f"{where} mode must be one of: {', '.join(MODES)}")
    twin_of = _name(entry, "twin_of", where) if "twin_of" in entry else None
    if twin_of in replay:
        raise _usage(f"{where} twin_of names a branch the target replays itself")
    return Target(branch, upstream_ref, tuple(replay), previous, mode, twin_of)


def parse(text: str) -> SyncConfig:
    """Parse the file; any unknown key or malformed value is a usage error (exit 2)."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise _usage(f"not valid JSON ({error.msg}, line {error.lineno})") from None
    if not isinstance(data, dict):
        raise _usage("the top level must be an object")
    unknown = sorted(set(data) - set(TOP_KEYS))
    if unknown:
        hint = " (rebase_prs is gone: the sync never rewrites a pull request, decision 0254)" \
            if "rebase_prs" in unknown else ""
        raise _usage(f"unknown keys: {', '.join(unknown)}{hint}")
    if data.get("schema") != SCHEMA or isinstance(data.get("schema"), bool):
        raise _usage(f"schema must be {SCHEMA}")
    entries = data.get("targets")
    if not isinstance(entries, list) or not entries:
        raise _usage("targets must be a non-empty array")
    targets = tuple(_target(entry, index) for index, entry in enumerate(entries))
    written = [t.branch for t in targets] + [t.previous for t in targets]
    if len(set(written)) != len(written):
        raise _usage("every target branch and previous branch must be distinct")
    replayed = {b for t in targets for b in t.replay}
    clash = sorted(replayed & set(written))
    if clash:
        raise _usage(f"a replayed branch cannot be a target or previous branch: {', '.join(clash)}")
    for target in targets:
        if target.twin_of is not None and target.twin_of not in replayed - set(target.replay):
            raise _usage(f"target {target.branch} twin_of {target.twin_of} must be a branch another target "
                         "replays")
    decisions = data.get("decisions", [])
    if not isinstance(decisions, list) or not all(
            isinstance(number, str) and _DECISION_NUMBER.match(number) for number in decisions):
        raise _usage('decisions must be an array of 4-digit strings such as "0243"')
    # One canonical form, so two lists that allow the same files read the same.
    if decisions != sorted(set(decisions)):
        raise _usage("decisions must be listed once each, in ascending order")
    return SyncConfig(targets=targets, decisions=tuple(decisions))
