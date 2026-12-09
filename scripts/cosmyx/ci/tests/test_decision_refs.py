"""Every decision the CI cites is a file of wiki/decisions on the same branch.

A citation of a decision that lives only on another branch dangles once that
branch is gone, and the reason behind the rule goes with it. The CI restates
such rules in its own decisions instead of pointing elsewhere: the ones
`.github/cosmyx/sync-targets.json` lists under "decisions", the only decision
files a replayed commit may touch.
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

ROOT = common.repo_root()
DECISIONS = ROOT / "wiki" / "decisions"
REPLAY = ROOT / ".github" / "cosmyx" / "sync-targets.json"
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


def listed_decisions() -> set[int]:
    """The CI decisions: the numbers sync-targets.json lets the sync replay."""
    return {int(number) for number in json.loads(REPLAY.read_text(encoding="utf-8")).get("decisions", [])}


def scanned_files() -> list[Path]:
    roots = [ROOT / ".github", CI_DIR, ROOT / "wiki" / "cosmyx-ci"]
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
            # Test fixtures write decision paths that do not exist on purpose.
            with_paths = TESTS_DIR not in path.resolve().parents
            for number in sorted(cited_numbers(text, with_paths) - existing):
                dangling.append(f"{path.relative_to(ROOT).as_posix()}: {number:04d}")
        self.assertEqual(dangling, [], "decisions cited but absent from wiki/decisions")

    def test_every_ci_decision_is_listed_for_the_replay(self) -> None:
        """A CI decision missing from sync-targets.json fails here, not in the live sync.

        The CI decisions are the ones the CI files cite (its changelog cites
        every decision a change implements); the other files of wiki/decisions
        belong to feature branches built on DEV and are not checked.
        """
        listed = listed_decisions()
        self.assertTrue(listed, "sync-targets.json lists no decision")
        unlisted: list[str] = []
        for path in scanned_files():
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            with_paths = TESTS_DIR not in path.resolve().parents
            for number in sorted(cited_numbers(text, with_paths) - listed):
                unlisted.append(f"{path.relative_to(ROOT).as_posix()}: {number:04d}")
        self.assertEqual(unlisted, [], 'decisions cited by the CI but missing from "decisions" in sync-targets.json')

    def test_every_listed_decision_is_on_the_branch(self) -> None:
        self.assertEqual(sorted(listed_decisions() - existing_numbers()), [],
                         'sync-targets.json lists under "decisions" a number with no wiki/decisions file')


if __name__ == "__main__":
    unittest.main()
