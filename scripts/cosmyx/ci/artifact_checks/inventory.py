"""What a build run produced: artifact families, the required set and the names.

Artifact names come from the Cosmyx build (build-app.yml); the patterns live in
data/expectations.json so that a renamed artifact is one data change.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import DATA_DIR
from .records import Record

HASH = re.compile(r"[0-9a-f]{7,40}")


def load_expectations(path: Path | None = None) -> dict:
    return json.loads((path or DATA_DIR / "expectations.json").read_text(encoding="utf-8"))


@dataclass
class Artifact:
    name: str
    family: str
    os: str
    kind: str
    arch: str = ""
    msvc: bool = False
    id: int | None = None
    expired: bool = False
    tag: str = ""
    spec: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        return {"name": self.name, "family": self.family, "os": self.os, "kind": self.kind,
                "arch": self.arch, "msvc": self.msvc, "id": self.id, "tag": self.tag}


def classify(name: str, expectations: dict, artifact_id: int | None = None, expired: bool = False) -> Artifact | None:
    """The family of an artifact name (first matching pattern), or None."""
    for spec in expectations["families"]:
        match = re.search(spec["regex"], name)
        if not match:
            continue
        groups = match.groupdict()
        arch = (groups.get("arch") or "").lstrip("_") or spec.get("default_arch", "")
        return Artifact(name, spec["id"], spec["os"], spec["kind"], arch, bool(groups.get("msvc")),
                        artifact_id, expired, groups.get("tag") or "", spec)
    return None


def inventory(artifacts: list[dict], expectations: dict) -> dict[str, list[Artifact]]:
    """Group the run's artifacts (GitHub API objects) by OS. Ignored families
    and unknown names are left out."""
    by_os: dict[str, list[Artifact]] = {"windows": [], "macos": [], "linux": []}
    for item in artifacts:
        found = classify(item["name"], expectations, item.get("id"), bool(item.get("expired")))
        if found and found.kind != "ignored":
            by_os[found.os].append(found)
    for items in by_os.values():
        items.sort(key=lambda artifact: artifact.name)
    return by_os


def required_applies(run: dict, expectations: dict) -> tuple[bool, str]:
    """Whether the required set is enforced for this build run, and why not.
    The Cosmyx build runs on any branch, so only the event and the conclusion
    matter (decision 0248)."""
    rules = expectations["required"]
    if run.get("event") not in rules["events"]:
        return False, f"event {run.get('event')!r} has no required set"
    if run.get("conclusion") != "success":
        return False, f"build concluded {run.get('conclusion')!r}, not success"
    return True, ""


def family_os(expectations: dict, family: str) -> str:
    return next(spec["os"] for spec in expectations["families"] if spec["id"] == family)


def rule_label(rule: dict) -> str:
    return f"{rule['family']}{' ' + rule['arch'] if rule['arch'] else ''}"


def required_for_os(os_name: str, found: list[Artifact], expectations: dict) -> list[Record]:
    """Every required artifact of one OS: a build that built this OS uploads
    all of its architectures (the build's `checks` job runs per built OS)."""
    records = []
    for rule in expectations["required"]["artifacts"]:
        if family_os(expectations, rule["family"]) != os_name:
            continue
        label = rule_label(rule)
        present = [a for a in found
                   if a.family == rule["family"] and a.arch == rule["arch"] and not a.msvc and not a.expired]
        if len(present) > 1:
            # One slot, one package: two candidates (for example an OrcaSlicer_
            # and a CosmoSlice_ portable) mean the run ships an ambiguous set.
            names = ", ".join(a.name for a in present)
            records.append(Record(os_name, label, "", "required", "fail",
                                  f"required artifact {label} has {len(present)} packages: {names}"))
        elif present:
            records.append(Record(os_name, present[0].name, "", "required", "pass"))
        else:
            records.append(Record(os_name, label, "", "required", "fail",
                                  f"required artifact {label} is missing from the build"))
    return records


def required_records(run: dict, found: dict[str, list[Artifact]], expectations: dict) -> list[Record]:
    """The required set of a finished run. An OS the run built nothing for was
    not asked for at dispatch (input `os`) and is skipped; a successful run
    with no artifact at all fails on every OS."""
    applies, why = required_applies(run, expectations)
    built = {os_name for os_name, items in found.items() if items}
    records = []
    for os_name in ("windows", "macos", "linux"):
        rules = [r for r in expectations["required"]["artifacts"] if family_os(expectations, r["family"]) == os_name]
        if not applies or (built and os_name not in built):
            reason = why or f"{os_name} was not built in this run"
            records += [Record(os_name, rule_label(r), "", "required", "skip", reason, {"by_design": True})
                        for r in rules]
            continue
        records += required_for_os(os_name, found.get(os_name, []), expectations)
    return records


def build_tag_hash(name: str, display_version: str, head_sha: str) -> tuple[bool, str]:
    """Whether a name carries <display version>_<hash>, the hash a prefix of head_sha."""
    for match in re.finditer(re.escape(display_version) + r"_([0-9a-f]+)", name):
        commit = match.group(1)
        if HASH.fullmatch(commit) and head_sha.startswith(commit):
            return True, commit
    return False, ""


def names_records(names: list[str], display_version: str | None, head_sha: str, expectations: dict,
                  os_name: str = "any") -> list[Record]:
    """Every artifact with a product prefix (OrcaSlicer_ or CosmoSlice_, both
    accepted while the rename lands) is named after the build tag (T6, decision 0062)."""
    excludes = [re.compile(p) for p in expectations.get("name_check_excludes", [])]
    prefixes = tuple(expectations.get("name_prefixes", ["OrcaSlicer_"]))
    targets = [n for n in sorted(names) if n.startswith(prefixes) and not any(p.search(n) for p in excludes)]
    if display_version is None:
        return [Record(os_name, name, "", "names", "skip", "T6 not merged: the build has no Cosmyx version")
                for name in targets]
    records = []
    for name in targets:
        ok, commit = build_tag_hash(name, display_version, head_sha)
        if ok:
            records.append(Record(os_name, name, "", "names", "pass", details={"hash": commit}))
        else:
            records.append(Record(os_name, name, "", "names", "fail",
                                  f"name does not carry {display_version}_<hash of {head_sha[:12]}>"))
    return records
