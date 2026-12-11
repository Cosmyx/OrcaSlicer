"""The CosmoSlice changelogs of cosmyx-src/changelog/ parse as the release notes read them.

The "Cosmyx release" workflow builds its notes from these two files only
(release_lib/notes.py): a file that drifts from the format silently drops its
entries from the next release. These tests read the files of the branch.

Feature branches append to the same files in parallel and git merges them by
union (decision 0259); the entry-end rule keeps that merge from folding two
entries' last lines into one, and a real git merge checks it end to end.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_sync_support import AUTHOR, CI_DIR

sys.path.insert(0, str(CI_DIR))

import common  # noqa: E402
from release_lib import notes  # noqa: E402

ROOT = common.repo_root()
TWIN_AREA = "CI - DEV twin"
# The areas the entry-end rule leaves out: CI entries end with their decisions.
CI_AREAS = {"CI", TWIN_AREA}
ATTRIBUTES = "cosmyx-src/changelog/.gitattributes"
# The last line of a feature entry: its pull request link, or its branch until the pull request exists.
ENTRY_END = re.compile(r"\[#\d+\]\(|Branch: \S")


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def entry_end_violations(changelog: str, path: str = "CHANGELOG.md") -> list[str]:
    """The feature entries whose last line holds neither a pull request link nor a branch.

    Walks the lines the way notes.parse does, keeping each entry's last line.
    """
    found: list[str] = []
    area = ""
    in_period = False
    last: tuple[int, str] | None = None

    def close() -> None:
        nonlocal last
        if last is not None and area not in CI_AREAS and not ENTRY_END.search(last[1]):
            found.append(f"{path}:{last[0]}: {area or '(no area)'}: entry ends without "
                         f"its pull request link or Branch: {last[1].strip()!r}")
        last = None

    for number, raw in enumerate(notes.visible_lines(changelog), 1):
        line = raw.rstrip()
        if line.startswith("## "):
            close()
            in_period = bool(notes.PERIOD.match(line))
            area = ""
            continue
        if not in_period:
            continue
        heading = notes.AREA.match(line)
        if heading:
            close()
            area = heading.group(1)
        elif line.startswith("- "):
            close()
            last = (number, line)
        elif line.startswith("  ") and last is not None and line.strip():
            last = (number, line)
        else:
            close()
    close()
    return found


class GlobalChangelogTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = read(notes.GLOBAL_PATH)
        self.entries = notes.parse(self.text)

    def test_the_ci_entries_are_read_under_unreleased(self) -> None:
        self.assertTrue(self.entries, "the global changelog holds no entry the release notes read")
        periods = re.findall(r"(?m)^## (.+)$", self.text)
        self.assertEqual(periods[:2], ["Rules", "Unreleased"])
        self.assertTrue(any(entry.area == "CI" for entry in self.entries))

    def test_ci_is_the_first_area_of_unreleased(self) -> None:
        # Feature areas go below it, just above the twin section.
        unreleased = self.text.split("\n## Unreleased\n", 1)[1]
        self.assertEqual(re.findall(r"(?m)^### (.+)$", unreleased)[0], "CI")

    def test_every_feature_entry_ends_with_its_link_or_branch(self) -> None:
        self.assertEqual(entry_end_violations(self.text, notes.GLOBAL_PATH), [])

    def test_every_line_under_a_period_is_read(self) -> None:
        # A line the parser skips (a missing indent, a stray paragraph) loses text from the notes.
        visible = notes.visible_lines(self.text)
        start = visible.index("## Unreleased")
        for number, line in enumerate(visible[start + 1:], start + 2):
            if line.strip() and not line.startswith(("## ", "### ", "- ", "  ")):
                self.fail(f"{notes.GLOBAL_PATH}:{number}: line outside any entry: {line!r}")

    def test_the_twin_section_is_the_last_one(self) -> None:
        headings = re.findall(r"(?m)^##+ .+$", self.text)
        self.assertEqual(headings[-1], f"### {TWIN_AREA}")
        self.assertEqual(headings.count(f"### {TWIN_AREA}"), 1)

    def test_the_notes_render_every_entry(self) -> None:
        rendered = notes.render("2.5.3.1", "v2.5.3", None, self.entries, [])
        self.assertIn("## Changelog\n\n### Breaking changes, removals and migrations\n", rendered)
        self.assertIn("\n### CI\n", rendered)
        for entry in self.entries:
            self.assertIn(entry.text, rendered)


class ProfilesChangelogTest(unittest.TestCase):
    def test_it_starts_with_an_empty_unreleased_period(self) -> None:
        text = read(notes.PROFILES_PATH)
        self.assertEqual(re.findall(r"(?m)^## (.+)$", text), ["Rules", "Unreleased"])
        self.assertEqual(notes.parse(text), [])
        rendered = notes.render("2.5.3.1", "v2.5.3", None, [], notes.parse(text))
        self.assertIn("## Profiles changelog\n\nNo change recorded since the previous release.\n", rendered)

    def test_every_entry_ends_with_its_link_or_branch(self) -> None:
        self.assertEqual(entry_end_violations(read(notes.PROFILES_PATH), notes.PROFILES_PATH), [])


class EntryEndRuleTest(unittest.TestCase):
    TEXT = (
        "# Title\n\n## Rules\n\n- A rule, not an entry.\n\n## Unreleased\n\n"
        "### CI\n\n- A CI entry.\n  Decisions: 0259.\n\n"
        "### Branding\n\n- Linked. Pull request:\n  [#7](https://example.invalid/pull/7).\n\n"
        "- Not opened yet.\n  Branch: feat/cosmyx-branding\n\n"
        "### Trad\n\n- Ends with its decision. Pull request: [#8](https://example.invalid/pull/8).\n"
        "  Decisions: 0259.\n\n"
        "### CI - DEV twin\n\n- A twin entry without a link.\n"
    )

    def test_feature_entries_need_the_link_or_branch_on_their_last_line(self) -> None:
        self.assertEqual(entry_end_violations(self.TEXT),
                         ["CHANGELOG.md:25: Trad: entry ends without its pull request link or Branch: "
                          "'Decisions: 0259.'"])

    def test_an_entry_without_an_area_is_a_feature_entry(self) -> None:
        self.assertEqual(len(entry_end_violations("## Unreleased\n\n- Loose entry.\n")), 1)

    def test_lines_outside_a_period_are_not_entries(self) -> None:
        self.assertEqual(entry_end_violations("## Rules\n\n- Ends with nothing.\n"), [])


BASE_TAIL = (
    "### Branding\n\n"
    "- An earlier branding entry. Pull request:\n  [#1](https://example.invalid/pull/1).\n\n"
)


def entry(text: str, end: str) -> str:
    return f"- {text}\n  {end}\n\n"


@unittest.skipIf(shutil.which("git") is None, "git is not installed")
class UnionMergeTest(unittest.TestCase):
    """Two branches append to the changelogs at once; git merges them with the branch's attributes."""

    def setUp(self) -> None:
        self.repo = Path(tempfile.mkdtemp(prefix="cosmyx-changelog-"))
        self.addCleanup(shutil.rmtree, self.repo, True)
        self.git("init", "-q", "-b", "main")

    def git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, LC_ALL="C", LANGUAGE="C",
                   **AUTHOR)
        done = subprocess.run(["git", "-c", "core.autocrlf=false", *args], cwd=self.repo, env=env,
                              capture_output=True, text=True, encoding="utf-8")
        if check and done.returncode:
            raise AssertionError(f"git {' '.join(args)} failed: {done.stdout}{done.stderr}")
        return done

    def write(self, path: str, text: str) -> None:
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))

    def text(self, path: str) -> str:
        return (self.repo / path).read_bytes().decode("utf-8")

    def commit(self, files: dict[str, str], message: str) -> None:
        for path, text in files.items():
            self.write(path, text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def branch(self, name: str, base: str, path: str, edit) -> None:
        self.git("checkout", "-q", "-b", name, base)
        self.commit({path: edit(self.text(path))}, f"docs: {name}")

    def merge(self, base: dict[str, str], path: str, ours, theirs) -> subprocess.CompletedProcess:
        self.commit(base, "base")
        self.branch("ours", "main", path, ours)
        self.branch("theirs", "main", path, theirs)
        self.git("checkout", "-q", "ours")
        return self.git("merge", "-q", "--no-edit", "theirs", check=False)

    def global_base(self) -> dict[str, str]:
        text = read(notes.GLOBAL_PATH).replace(f"### {TWIN_AREA}\n", BASE_TAIL + f"### {TWIN_AREA}\n", 1)
        return {ATTRIBUTES: read(ATTRIBUTES), notes.GLOBAL_PATH: text}

    @staticmethod
    def insert(text: str, anchor: str, added: str) -> str:
        assert anchor in text, anchor
        return text.replace(anchor, anchor + added, 1)

    @staticmethod
    def above_twin(text: str, added: str) -> str:
        return text.replace(f"### {TWIN_AREA}\n", added + f"### {TWIN_AREA}\n", 1)

    def assert_merged(self, done: subprocess.CompletedProcess, path: str, before: str, added: list[str]) -> None:
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        merged = self.text(path)
        parsed = notes.parse(merged)
        for text in added:
            self.assertEqual([e.text for e in parsed].count(text), 1, f"{text!r} not read intact once:\n{merged}")
        # Every entry of the base is still read, unchanged, and nothing else was added.
        old = notes.parse(before)
        self.assertEqual([e for e in old if e not in parsed], [])
        self.assertEqual(len([e for e in parsed if e not in old]), len(added))
        self.assertEqual(entry_end_violations(merged, path), [])
        if path == notes.GLOBAL_PATH:
            self.assertEqual(re.findall(r"(?m)^##+ .+$", merged)[-1], f"### {TWIN_AREA}")

    def test_two_entries_in_the_same_area(self) -> None:
        base = self.global_base()
        ours = entry("Ours: a new splash screen.", "Branch: feat/cosmyx-splash")
        theirs = entry("Theirs: new icons.", "Branch: feat/cosmyx-icons")
        done = self.merge(base, notes.GLOBAL_PATH,
                          lambda text: self.insert(text, "### Branding\n\n", ours),
                          lambda text: self.insert(text, "### Branding\n\n", theirs))
        self.assert_merged(done, notes.GLOBAL_PATH, base[notes.GLOBAL_PATH],
                           ["Ours: a new splash screen. Branch: feat/cosmyx-splash",
                            "Theirs: new icons. Branch: feat/cosmyx-icons"])
        self.assertEqual({e.area for e in notes.parse(self.text(notes.GLOBAL_PATH))
                          if e.text.startswith(("Ours", "Theirs"))}, {"Branding"})

    def test_two_new_areas(self) -> None:
        base = self.global_base()
        ours = "### Trad\n\n" + entry("Ours: translations.", "[#2](https://example.invalid/pull/2).")
        theirs = "### Product name\n\n" + entry("Theirs: the product name.", "Branch: feat/cosmyx-name")
        done = self.merge(base, notes.GLOBAL_PATH,
                          lambda text: self.above_twin(text, ours),
                          lambda text: self.above_twin(text, theirs))
        self.assert_merged(done, notes.GLOBAL_PATH, base[notes.GLOBAL_PATH],
                           ["Ours: translations. [#2](https://example.invalid/pull/2).",
                            "Theirs: the product name. Branch: feat/cosmyx-name"])
        areas = {e.text.split(":")[0]: e.area for e in notes.parse(self.text(notes.GLOBAL_PATH))}
        self.assertEqual((areas["Ours"], areas["Theirs"]), ("Trad", "Product name"))

    def test_two_new_areas_in_the_profiles_changelog(self) -> None:
        base = {ATTRIBUTES: read(ATTRIBUTES), notes.PROFILES_PATH: read(notes.PROFILES_PATH)}
        ours = "\n### Vendor A\n\n" + entry("Ours: profile 1.2.", "Branch: feat/vendor-a")
        theirs = "\n### Vendor B\n\n" + entry("Theirs: profile 3.4.", "Branch: feat/vendor-b")
        done = self.merge(base, notes.PROFILES_PATH,
                          lambda text: text + ours, lambda text: text + theirs)
        self.assert_merged(done, notes.PROFILES_PATH, base[notes.PROFILES_PATH],
                           ["Ours: profile 1.2. Branch: feat/vendor-a",
                            "Theirs: profile 3.4. Branch: feat/vendor-b"])

    def test_a_shared_last_line_is_folded_and_breaks_the_rule(self) -> None:
        # Why the rule exists: two entries ending with the same line keep it once, and one loses it.
        base = self.global_base()
        same = "Decisions: 0259."
        done = self.merge(base, notes.GLOBAL_PATH,
                          lambda text: self.insert(text, "### Branding\n\n", entry("Ours.", same)),
                          lambda text: self.insert(text, "### Branding\n\n", entry("Theirs.", same)))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        merged = self.text(notes.GLOBAL_PATH)
        texts = [e.text for e in notes.parse(merged)]
        self.assertEqual(sorted(text for text in texts if text.startswith(("Ours", "Theirs"))),
                         sorted(["Ours.", "Theirs. " + same] if "Theirs. " + same in texts
                                else ["Ours. " + same, "Theirs."]))
        self.assertEqual(len(entry_end_violations(merged)), 2)

    def test_without_the_attribute_the_same_merge_conflicts(self) -> None:
        # Control: the union comes from the attributes file, not from git's defaults.
        base = self.global_base()
        base[ATTRIBUTES] = "* text=auto eol=lf\n"
        done = self.merge(base, notes.GLOBAL_PATH,
                          lambda text: self.insert(text, "### Branding\n\n", entry("Ours.", "Branch: a")),
                          lambda text: self.insert(text, "### Branding\n\n", entry("Theirs.", "Branch: b")))
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("CONFLICT", done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
