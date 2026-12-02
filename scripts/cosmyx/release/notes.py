"""Release notes from CHANGELOG.md (decision 0236).

The notes list the CHANGELOG entries present on the release base and absent
from the CHANGELOG of the previous release tag: an entry is compared as a
whole (its lines joined), so an entry rewritten since the previous release
comes back, which is what a reader of the release wants to see. Without a
previous release, every entry is listed. Slot markers and the Rules section
are dropped; entries carrying **Breaking:**, **Removed:** or **Migration:**
are listed first, in their own section, and not repeated below.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

PERIOD = re.compile(r"## [0-9]{4}-[0-9]{2}\s*$")
AREA = re.compile(r"### (.+?)\s*$")
SLOT = re.compile(r"\s*<!--.*?-->\s*$")
FLAGS = ("**Breaking:**", "**Removed:**", "**Migration:**")
# Reader-facing names of the CHANGELOG areas; an unknown area keeps its name.
AREA_TITLES = {
    "repo": "Tooling and documentation",
    "libslic3r": "Slicing",
    "GUI": "Application",
    "i18n": "Translations",
    "profiles": "Printer profiles",
    "CI-release": "Build and release",
}


@dataclass(frozen=True)
class Entry:
    area: str
    text: str  # one line, continuation lines joined

    @property
    def flagged(self) -> bool:
        return any(flag in self.text for flag in FLAGS)


def parse(changelog: str) -> list[Entry]:
    """Every entry under a `## YYYY-MM` period, in file order."""
    entries: list[Entry] = []
    area: str | None = None
    in_period = False
    current: list[str] | None = None

    def close() -> None:
        nonlocal current
        if current is not None and area is not None:
            entries.append(Entry(area, " ".join(current)))
        current = None

    for raw in changelog.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        if line.startswith("## "):
            close()
            in_period = bool(PERIOD.match(line))
            area = None
            continue
        if not in_period:
            continue
        heading = AREA.match(line)
        if heading:
            close()
            area = heading.group(1)
            continue
        if line.startswith("- "):
            close()
            current = [line[2:].strip()]
        elif line.startswith("  ") and current is not None and line.strip():
            current.append(line.strip())
        else:
            # A blank line, a slot marker or any other text ends the entry.
            close()
    close()
    return entries


def new_entries(current: str, previous: str | None) -> list[Entry]:
    entries = parse(current)
    if previous is None:
        return entries
    seen = {(entry.area, entry.text) for entry in parse(previous)}
    return [entry for entry in entries if (entry.area, entry.text) not in seen]


def render(display: str, upstream: str, entries: list[Entry], previous_tag: str | None, intro: str = "") -> str:
    lines = [f"# CosmoSlice {display}", ""]
    if intro.strip():
        lines += [intro.strip().replace("\r\n", "\n"), ""]
    since = f"Changes since {previous_tag}." if previous_tag else "First Cosmyx release: every change of the fork."
    lines += [f"Based on OrcaSlicer {upstream}. {since}", ""]
    flagged = [entry for entry in entries if entry.flagged]
    if flagged:
        lines += ["## Breaking changes, removals and migrations", ""]
        lines += [f"- {AREA_TITLES.get(e.area, e.area)}: {e.text}" for e in flagged]
        lines.append("")
    areas: list[str] = []
    for entry in entries:
        if not entry.flagged and entry.area not in areas:
            areas.append(entry.area)
    for area in areas:
        lines += [f"## {AREA_TITLES.get(area, area)}", ""]
        lines += [f"- {e.text}" for e in entries if e.area == area and not e.flagged]
        lines.append("")
    if not entries:
        lines += ["No change recorded in the changelog since the previous release.", ""]
    return "\n".join(lines).rstrip("\n") + "\n"
