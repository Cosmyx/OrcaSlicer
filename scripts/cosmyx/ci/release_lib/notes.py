"""Release notes from the Cosmyx changelogs (decision 0251).

Two files, one format: `cosmyx-src/changelog/CHANGELOG.md` (global) and
`cosmyx-src/changelog/CHANGELOG_PROFILES.md` (printer profiles). Each gives
one section of the notes; there is no other source (no git-log fallback).
A file missing on the release commit makes its section say exactly
"<path> is missing", and the release goes on.

The format both files share (documented at the top of each file and in
wiki/cosmyx-ci/release.md):

    # Title, then free text (rules): ignored

    ## Unreleased                 a release period: the entries of the next release
    ### Area                      optional grouping inside a period
    - One entry, what changed for a reader. Pull request: #N.
      Continuation lines start with two spaces.

    ## 2.5.2.8                    the period of a published release; newest first

Periods are `## Unreleased` or `## <version>` (`2.5.2.8`, `v2.5.2.8` or
`2.5.2-8`); any other `## ` heading (such as `## Rules`) and everything under
it is ignored, as are HTML comments (single or multi-line, slot markers and
commented-out templates), fenced code blocks (``` or ~~~) and any other line.

The notes list the entries of the file on the release commit absent from the
same file at the previous published release's tag: an entry is compared as a
whole (area and joined text), so an entry moved from `Unreleased` to its
version period is not new, while a rewritten entry comes back. Without a
previous release (or without the file there), every entry is listed. Entries
carrying **Breaking:**, **Removed:** or **Migration:** are listed first, in
their own group, and not repeated below.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

GLOBAL_PATH = "cosmyx-src/changelog/CHANGELOG.md"
PROFILES_PATH = "cosmyx-src/changelog/CHANGELOG_PROFILES.md"
PERIOD = re.compile(r"## (?:Unreleased|[vV]?[0-9]+\.[0-9]+\.[0-9]+[.-][0-9]+)\s*$")
AREA = re.compile(r"### (.+?)\s*$")
FLAGS = ("**Breaking:**", "**Removed:**", "**Migration:**")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
COMMENT_OPEN = "<!--"
COMMENT_CLOSE = "-->"


@dataclass(frozen=True)
class Entry:
    area: str  # "" when the period has no area heading above the entry
    text: str  # one line, continuation lines joined

    @property
    def flagged(self) -> bool:
        return any(flag in self.text for flag in FLAGS)


def visible_lines(changelog: str) -> list[str]:
    """The lines of the file with HTML comments and fenced code blocks blanked out.

    A comment may open and close on one line or span several; an unclosed one
    runs to the end of the file, as in HTML. A fence closes on a line opening
    with the same character, at least as long. A line that held only hidden
    text becomes blank, so it still ends the entry above it.
    """
    lines: list[str] = []
    fence = ""
    in_comment = False
    for line in changelog.replace("\r\n", "\n").split("\n"):
        if fence:
            marker = FENCE.match(line)
            if marker and marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence) \
                    and not line[marker.end():].strip():
                fence = ""
            lines.append("")
            continue
        if not in_comment:
            marker = FENCE.match(line)
            if marker:
                fence = marker.group(1)
                lines.append("")
                continue
        kept = []
        rest = line
        while rest:
            if in_comment:
                end = rest.find(COMMENT_CLOSE)
                if end < 0:
                    rest = ""
                else:
                    in_comment = False
                    rest = rest[end + len(COMMENT_CLOSE):]
            else:
                start = rest.find(COMMENT_OPEN)
                if start < 0:
                    kept.append(rest)
                    rest = ""
                else:
                    kept.append(rest[:start])
                    in_comment = True
                    rest = rest[start + len(COMMENT_OPEN):]
        lines.append("".join(kept))
    return lines


def parse(changelog: str) -> list[Entry]:
    """Every entry under a release period, in file order."""
    entries: list[Entry] = []
    area = ""
    in_period = False
    current: list[str] | None = None

    def close() -> None:
        nonlocal current
        if current is not None:
            entries.append(Entry(area, " ".join(current)))
        current = None

    for raw in visible_lines(changelog):
        line = raw.rstrip()
        if line.startswith("## "):
            close()
            in_period = bool(PERIOD.match(line))
            area = ""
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
            # A blank line, a hidden comment or code block, or any other text ends the entry.
            close()
    close()
    return entries


def new_entries(current: str, previous: str | None) -> list[Entry]:
    entries = parse(current)
    if previous is None:
        return entries
    seen = {(entry.area, entry.text) for entry in parse(previous)}
    return [entry for entry in entries if (entry.area, entry.text) not in seen]


def _section(entries: list[Entry]) -> list[str]:
    lines: list[str] = []
    flagged = [entry for entry in entries if entry.flagged]
    if flagged:
        lines += ["### Breaking changes, removals and migrations", ""]
        lines += [f"- {e.area}: {e.text}" if e.area else f"- {e.text}" for e in flagged]
        lines.append("")
    areas: list[str] = []
    for entry in entries:
        if not entry.flagged and entry.area not in areas:
            areas.append(entry.area)
    # Entries without an area come first, without a heading.
    for area in sorted(areas, key=bool):
        if area:
            lines += [f"### {area}", ""]
        lines += [f"- {e.text}" for e in entries if e.area == area and not e.flagged]
        lines.append("")
    if not entries:
        lines += ["No change recorded since the previous release.", ""]
    return lines


def render(display: str, upstream: str, previous_tag: str | None,
           global_entries: list[Entry] | None, profile_entries: list[Entry] | None) -> str:
    """The release notes; None entries mean that file is missing on the release commit."""
    lines = [f"# CosmoSlice {display}", ""]
    since = f"Changes since {previous_tag}." if previous_tag else "First Cosmyx release: every change of the fork."
    lines += [f"Based on OrcaSlicer {upstream}. {since}", ""]
    for title, path, entries in (("Changelog", GLOBAL_PATH, global_entries),
                                 ("Profiles changelog", PROFILES_PATH, profile_entries)):
        lines += [f"## {title}", ""]
        lines += [f"{path} is missing", ""] if entries is None else _section(entries)
    return "\n".join(lines).rstrip("\n") + "\n"
