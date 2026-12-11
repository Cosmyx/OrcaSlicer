"""Every decision the CI cites is a file of wiki/decisions on the same branch.

A citation of a decision that lives only on another branch dangles once that
branch is gone, and the reason behind the rule goes with it. The CI restates
such rules in its own decisions instead of pointing elsewhere: the ones
`.github/cosmyx/sync-targets.json` lists under "decisions", the only decision
files a replayed commit may touch.

The changelogs of cosmyx-src/changelog/ are shared with the feature branches
(decision 0259): only their CI areas and their Rules text are the CI's, so the
entries of a feature area, which cite that feature's own decisions, are left
out of both checks.
"""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import common  # noqa: E402
from release_lib import notes  # noqa: E402

ROOT = common.repo_root()
DECISIONS = ROOT / "wiki" / "decisions"
REPLAY = ROOT / ".github" / "cosmyx" / "sync-targets.json"
CHANGELOGS = ROOT / "cosmyx-src" / "changelog"
CI_AREAS = ("CI", "CI - DEV twin")
THIS_FILE = Path(__file__).resolve()
TESTS_DIR = THIS_FILE.parent

NUMBER = r"\d{4}(?:`?-`?\d{4})?"
SEPARATOR = r"(?:,\s+and\s+|,\s+|\s+and\s+|\s+to\s+)"
# "decision 0252", "decisions 0249 and 0250", "Decisions: 0245, 0246", "decisions 0243-0252".
WORD = re.compile(rf"[Dd]ecisions?:?\s+((?:{NUMBER})(?:{SEPARATOR}{NUMBER})*)")
# A bare number in parentheses, as in a message: "(0141)", "(expected, 0146)".
BARE = re.compile(r"\((?:[^()\n]*?,\s*)?(0\d{3})\)")
# A path to a decision file: "wiki/decisions/0248-ci-single-build-entry-point.md".
PATH = re.compile(r"wiki/decisions/(\d{4})\b")


def cited_numbers(text: str, with_paths: bool = True) -> set[int]:
    """Every decision number the text cites; a range cites every number in it."""
    numbers: set[int] = set()
    for match in WORD.finditer(text):
        for item in re.split(SEPARATOR, match.group(1)):
            bounds = [int(part) for part in re.split(r"`?-`?", item)]
            numbers.update(range(bounds[0], bounds[-1] + 1))
    numbers.update(int(found) for found in BARE.findall(text))
    if with_paths:
        numbers.update(int(found) for found in PATH.findall(text))
    return numbers


def ci_text(path: Path, text: str) -> str:
    """The part of a scanned file the CI owns: a changelog of cosmyx-src/changelog/
    without the lines of its feature areas (any `### ` area of a release period
    but the CI ones); any other file whole."""
    if path.resolve().parent != CHANGELOGS.resolve():
        return text
    kept: list[str] = []
    in_period = False
    feature = False
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith("## "):
            in_period = bool(notes.PERIOD.match(line.rstrip()))
            feature = False
        elif in_period:
            heading = notes.AREA.match(line.rstrip())
            if heading:
                feature = heading.group(1) not in CI_AREAS
        if not feature:
            kept.append(line)
    return "\n".join(kept)


def ci_citations(path: Path, text: str) -> set[int]:
    """The decisions the CI's part of a scanned file cites; test fixtures write
    decision paths that do not exist on purpose, so their paths do not count."""
    return cited_numbers(ci_text(path, text), TESTS_DIR not in path.resolve().parents)


def listed_decisions() -> set[int]:
    """The CI decisions: the numbers sync-targets.json lets the sync replay."""
    return {int(number) for number in json.loads(REPLAY.read_text(encoding="utf-8")).get("decisions", [])}


def scanned_files() -> list[Path]:
    roots = [ROOT / ".github", CI_DIR, ROOT / "wiki" / "cosmyx-ci", ROOT / "cosmyx-src" / "changelog"]
    files = [path for root in roots for path in root.rglob("*") if path.is_file()]
    listed = listed_decisions()
    files += [path for path in DECISIONS.glob("[0-9][0-9][0-9][0-9]-*.md") if int(path.name[:4]) in listed]
    return sorted(path for path in files if path.resolve() != THIS_FILE and "__pycache__" not in path.parts)


def existing_numbers() -> set[int]:
    return {int(path.name[:4]) for path in DECISIONS.glob("[0-9][0-9][0-9][0-9]-*.md")}


class CitedNumbersTest(unittest.TestCase):
    def test_forms(self) -> None:
        self.assertEqual(cited_numbers("(decision 0252)"), {252})
        self.assertEqual(cited_numbers("decisions 0249 and 0250"), {249, 250})
        self.assertEqual(cited_numbers("Decisions: 0245, 0246."), {245, 246})
        self.assertEqual(cited_numbers("Decisions 0150-0152, 0252"), {150, 151, 152, 252})
        self.assertEqual(cited_numbers("`wiki/decisions/0243`-`0252`"), {243})
        self.assertEqual(cited_numbers("decisions\n0140, 0145"), {140, 145})
        self.assertEqual(cited_numbers('"never executed (0141)"'), {141})
        self.assertEqual(cited_numbers("see wiki/decisions/0099.md"), {99})
        self.assertEqual(cited_numbers("stamp +0100, sha 0123abcd"), set())


class DecisionReferencesTest(unittest.TestCase):
    def test_every_cited_decision_is_on_the_branch(self) -> None:
        existing = existing_numbers()
        self.assertTrue(existing, "wiki/decisions holds no decision")
        dangling: list[str] = []
        for path in scanned_files():
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for number in sorted(ci_citations(path, text) - existing):
                dangling.append(f"{path.relative_to(ROOT).as_posix()}: {number:04d}")
        self.assertEqual(dangling, [], "decisions cited but absent from wiki/decisions")

    def test_every_ci_decision_is_listed_for_the_replay(self) -> None:
        """A CI decision missing from sync-targets.json fails here, not in the live sync.

        The CI decisions are the ones the CI files cite (its changelog areas
        cite every decision a change implements); the other files of
        wiki/decisions belong to feature branches built on DEV and are not
        checked, nor are the feature areas of the changelogs that cite them.
        """
        listed = listed_decisions()
        self.assertTrue(listed, "sync-targets.json lists no decision")
        unlisted: list[str] = []
        for path in scanned_files():
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for number in sorted(ci_citations(path, text) - listed):
                unlisted.append(f"{path.relative_to(ROOT).as_posix()}: {number:04d}")
        self.assertEqual(unlisted, [], 'decisions cited by the CI but missing from "decisions" in sync-targets.json')

    def test_every_listed_decision_is_on_the_branch(self) -> None:
        self.assertEqual(sorted(listed_decisions() - existing_numbers()), [],
                         'sync-targets.json lists under "decisions" a number with no wiki/decisions file')


class ChangelogAreasTest(unittest.TestCase):
    """Since decision 0259 feature branches write in the changelogs and cite
    their own decisions there; only the CI areas count as CI citations."""

    PATH = CHANGELOGS / "CHANGELOG.md"
    UNLISTED = 9998

    def changelog(self, area: str) -> str:
        return ("# Changelog\n\n## Rules\n\n- Merged by union (decision 0259).\n\n## Unreleased\n\n"
                "### CI\n\n- A CI change. Decisions: 0251.\n\n"
                f"### {area}\n\n- A change. Decisions: {self.UNLISTED:04d}.\n  Branch: feat/x\n\n"
                "### CI - DEV twin\n\n- A twin change. Decisions: 0252.\n")

    def test_a_feature_area_citation_is_not_a_ci_citation(self) -> None:
        cited = ci_citations(self.PATH, self.changelog("Base"))
        self.assertEqual(cited, {251, 252, 259})
        self.assertEqual(cited - listed_decisions() - existing_numbers(), set())

    def test_a_ci_area_citation_counts(self) -> None:
        for area in CI_AREAS:
            with self.subTest(area=area):
                cited = ci_citations(self.PATH, self.changelog(area))
                self.assertIn(self.UNLISTED, cited)
                self.assertIn(self.UNLISTED, cited - listed_decisions())

    def test_a_feature_area_ends_at_the_next_period(self) -> None:
        text = self.changelog("Base") + "\n## 2.5.2.8\n\n- An old entry. Decisions: 0250.\n"
        self.assertIn(250, ci_citations(self.PATH, text))

    def test_other_files_count_whole(self) -> None:
        self.assertIn(self.UNLISTED, ci_citations(ROOT / ".github" / "x.md", self.changelog("Base")))


def status_links(text: str) -> dict[str, set[int]]:
    """The links of a decision's Status section: the numbers it amends or
    supersedes, and the ones it is amended or superseded by. Only the part of
    each sentence before its colon counts, so an explanation may cite freely."""
    match = re.search(r"^## Status\s*$(.*?)(?=^## )", text, re.M | re.S)
    links: dict[str, set[int]] = {"amends": set(), "amended_by": set(), "supersedes": set(), "superseded_by": set()}
    if match is None:
        return links
    for sentence in re.split(r"(?<=\.)\s+(?=[A-Z])", " ".join(match.group(1).split())):
        head = sentence.split(":", 1)[0]
        for key, prefix in (("amended_by", "Amended by"), ("superseded_by", "Superseded by"),
                            ("amends", "Amends"), ("supersedes", "Supersedes")):
            if head.startswith(prefix):
                links[key] |= cited_numbers(head)
                break
    return links


class StatusSymmetryTest(unittest.TestCase):
    """A decision that amends or supersedes another says so, and the other says
    it back, so either file leads to the rule that now applies."""

    def test_status_links_are_read_before_the_colon(self) -> None:
        text = ("# 0002\n\n## Status\n\nAccepted. Amends decision 0001 (a), decisions 0003 and\n0004. "
                "Amended by decision 0009: see decision 0007. Supersedes decision 0005.\n\n## Context\n")
        self.assertEqual(status_links(text), {"amends": {1, 3, 4}, "amended_by": {9}, "supersedes": {5},
                                              "superseded_by": set()})

    def test_every_ci_decision_link_goes_both_ways(self) -> None:
        listed = listed_decisions()
        links = {int(path.name[:4]): status_links(path.read_text(encoding="utf-8"))
                 for path in DECISIONS.glob("[0-9][0-9][0-9][0-9]-*.md") if int(path.name[:4]) in listed}
        missing: list[str] = []
        for number, own in sorted(links.items()):
            for forward, backward in (("amends", "amended_by"), ("supersedes", "superseded_by")):
                for other in sorted(own[forward]):
                    if other in links and number not in links[other][backward]:
                        missing.append(f"{other:04d} lacks '{backward}' {number:04d}")
                for other in sorted(own[backward]):
                    if other in links and number not in links[other][forward]:
                        missing.append(f"{other:04d} lacks '{forward}' {number:04d}")
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
