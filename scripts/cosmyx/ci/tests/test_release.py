"""Tests for scripts/cosmyx/ci/release.py plan and release_lib (decision 0251).

Release names, refusals, the global and profiles changelogs from
cosmyx-src/changelog/, the branding gate, the published-release check, the reuse of a
re-dispatch, the push (tag and release branch on the base commit, nothing
committed) and the cut of release/<version> from an integration branch.
The command line runs on a throwaway repository with a local bare remote;
GitHub is a fake, nothing leaves the machine.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import release  # noqa: E402
from release_lib import cut as cut_lib  # noqa: E402
from release_lib import dispatch  # noqa: E402
from release_lib import notes, plan  # noqa: E402

BASE = "b" * 40

HEADER = """# CosmoSlice changelog

## Rules

- Every change records one entry here.
- Slot markers (`<!-- cosmyx-slot: Tn -->`) reserve a place.

"""

OLD = HEADER + """## Unreleased

### repo

<!-- cosmyx-slot: T0 -->
- Add the foundation. Pull request: #86.

### GUI

<!-- cosmyx-slot: T6 -->
- Show the version as `2.5.2-8`
  in the About dialog. Pull request: #93.

### CI-release

<!-- cosmyx-slot: T9 -->
"""

# The next release: the old entries moved to their release period, new ones under Unreleased.
NEW = HEADER + """## Unreleased

### CI-release

<!-- cosmyx-slot: T36 -->
- Add the Cosmyx build workflow
  with DEV and RELEASE modes. Pull request: #140.

### GUI

<!-- cosmyx-slot: T26 -->
- Check for updates on the Cosmyx releases. **Removed:** the
  "stable updates only" box. Pull request: #122.

## 2.5.2.8

### repo

<!-- cosmyx-slot: T0 -->
- Add the foundation. Pull request: #86.

### GUI

<!-- cosmyx-slot: T6 -->
- Show the version as `2.5.2-8`
  in the About dialog. Pull request: #93.

### CI-release

<!-- cosmyx-slot: T9 -->
- Sign Windows release builds. Pull request: #96.
"""

PROFILES_OLD = """# CosmoSlice profiles changelog

## 2.5.2.8

- Add the Cosmyx X0 printer. Pull request: #120.
"""

PROFILES_NEW = """# CosmoSlice profiles changelog

## Unreleased

### Cosmyx

- Add the Cosmyx X1 printer and its PLA presets. Pull request: #150.

## 2.5.2.8

- Add the Cosmyx X0 printer. Pull request: #120.
"""

# Stand-ins for the feature-owned scripts, run by subprocess as the real ones.
FAKE_VERSION = """import sys
from pathlib import Path
root = Path(sys.argv[sys.argv.index("--root") + 1])
print((root / "display.txt").read_text(encoding="utf-8").strip())
"""
FAKE_BRANDING = """import os, sys
from pathlib import Path
root = Path(sys.argv[sys.argv.index("--root") + 1])
assert sys.argv[-1] == "check" and "--mode" not in sys.argv
code = int((root / "branding_exit.txt").read_text(encoding="utf-8"))
print("ref " + os.environ["COSMYX_BRAND_REF"])
print("Branding check: %d error(s), 0 warning(s)." % code)
sys.exit(code)
"""


def remote(tags=None, branches=None) -> plan.RemoteState:
    return plan.RemoteState(tags or {}, branches or {})


class NameTests(unittest.TestCase):
    def test_release_version_tag_and_branch(self) -> None:
        version = plan.release_version("2.5.2-8")
        self.assertEqual(version, "2.5.2.8")
        self.assertEqual(plan.tag_name(version), "v2.5.2.8")
        self.assertEqual(plan.branch_name(version), "release/2.5.2.8")
        self.assertEqual(plan.release_version("2.10.0-12"), "2.10.0.12")

    def test_a_development_or_suffixed_base_is_refused(self) -> None:
        for display in ("2.6.0-dev-8", "2.6.0-beta-8", "2.6.0-rc.1-8", "2.5.2", "02.5.2-8", "2.5.2-08", "",
                        "2.5.2-\u0668"):
            with self.subTest(display=display), self.assertRaises(plan.ReleaseError):
                plan.release_version(display)

    def test_normalize_version_accepts_the_usual_spellings(self) -> None:
        for text in ("2.5.2.8", "v2.5.2.8", "2.5.2-8", " V2.5.2-8 "):
            with self.subTest(text=text):
                self.assertEqual(plan.normalize_version(text), "2.5.2.8")
        for text in ("", "2.5.2", "2.6.0-dev-8", "x2.5.2.8", "2.5.2.8_20261202", "2.5.2.08"):
            with self.subTest(text=text), self.assertRaises(plan.ReleaseError):
                plan.normalize_version(text)

    def test_tag_display_version(self) -> None:
        self.assertEqual(plan.tag_display_version("v2.5.2.8"), "2.5.2-8")
        for tag in ("2.5.2.8", "v2.5.2", "v2.5.2.08", "v2.5.2.8-rc"):
            with self.subTest(tag=tag), self.assertRaises(plan.ReleaseError):
                plan.tag_display_version(tag)

    def test_the_base_must_be_a_branch(self) -> None:
        self.assertEqual(plan.base_branch("refs/heads/integration/v2.5.2"), "integration/v2.5.2")
        self.assertEqual(plan.base_branch("refs/heads/DEV"), "DEV")
        self.assertEqual(plan.base_branch("refs/heads/release/2.5.2.8"), "release/2.5.2.8")
        for ref in ("refs/tags/v2.5.2.8", "DEV", "refs/pull/1/merge", "refs/heads/"):
            with self.subTest(ref=ref), self.assertRaises(plan.ReleaseError):
                plan.base_branch(ref)

    def test_upstream_version_of_the_notes(self) -> None:
        made = plan.make_plan("2.5.2-8", "refs/heads/DEV", remote(), [], BASE)
        self.assertEqual(made.upstream, "2.5.2")


class RefusalTests(unittest.TestCase):
    def test_make_plan(self) -> None:
        tags = {t: "c" * 40 for t in ("v3.0", "v4.0", "v2.5.2.7", "v2.5.1.9", "v2.5.2.10")}
        # The previous release is the newest published one below the version: v2.5.2.7.
        made = plan.make_plan("2.5.2-8", "refs/heads/integration/v2.5.2", remote(tags, {"DEV": BASE}),
                              ["v3.0", "v2.5.2.7", "v2.5.1.9"], BASE)
        self.assertEqual((made.version, made.tag, made.branch, made.base_branch, made.previous_tag,
                          made.tag_exists, made.branch_exists),
                         ("2.5.2.8", "v2.5.2.8", "release/2.5.2.8", "integration/v2.5.2", "v2.5.2.7", False, False))
        self.assertEqual(made.notes_path, "out/release-notes/v2.5.2.8.md")

    def test_a_published_release_of_the_version_is_refused(self) -> None:
        with self.assertRaisesRegex(plan.ReleaseError, "release v2.5.2.8 is already published"):
            plan.make_plan("2.5.2-8", "refs/heads/DEV", remote(), ["v2.5.2.8"], BASE)

    def test_a_version_older_than_the_newest_published_is_refused(self) -> None:
        with self.assertRaisesRegex(plan.ReleaseError, "not newer than the published release v2.5.2.10"):
            plan.make_plan("2.5.2-8", "refs/heads/DEV", remote(), ["v2.5.2.7", "v2.5.2.10", "v9.0"], BASE)

    def test_older_published_releases_do_not_block(self) -> None:
        made = plan.make_plan("2.5.2-8", "refs/heads/DEV", remote(), ["v2.5.2.7", "v3.0", "nightly"], BASE)
        self.assertEqual(made.tag, "v2.5.2.8")

    def test_the_expected_version_must_be_the_code_version(self) -> None:
        made = plan.make_plan("2.5.2-8", "refs/heads/DEV", remote(), [], BASE, "2.5.2-8")
        self.assertEqual(made.version, "2.5.2.8")
        with self.assertRaisesRegex(plan.ReleaseError, "the release asked for is 2.5.2.9 but the code on DEV says"):
            plan.make_plan("2.5.2-8", "refs/heads/DEV", remote(), [], BASE, "v2.5.2.9")

    def test_the_release_branch_is_a_base_only_for_its_own_version(self) -> None:
        state = remote({}, {"release/2.5.2.8": BASE})
        made = plan.make_plan("2.5.2-8", "refs/heads/release/2.5.2.8", state, [], BASE)
        self.assertEqual((made.base_branch, made.branch, made.branch_exists, made.tag_exists),
                         ("release/2.5.2.8", "release/2.5.2.8", True, False))
        with self.assertRaisesRegex(plan.ReleaseError, "release/2.5.2.7 is a release branch"):
            plan.make_plan("2.5.2-8", "refs/heads/release/2.5.2.7", state, [], BASE)
        with self.assertRaisesRegex(plan.ReleaseError, "is not on the remote"):
            plan.make_plan("2.5.2-8", "refs/heads/release/2.5.2.8", remote(), [], BASE)

    def test_a_release_branch_on_another_commit_is_refused_and_never_deleted(self) -> None:
        with self.assertRaises(plan.ReleaseError) as caught:
            plan.make_plan("2.5.2-8", "refs/heads/DEV", remote({}, {"release/2.5.2.8": "d" * 40}), [], BASE)
        message = str(caught.exception)
        self.assertIn("branch release/2.5.2.8 already exists on commit dddddddddddd", message)
        self.assertIn("the CI never deletes a tag or a branch", message)

    def test_other_versions_do_not_block(self) -> None:
        state = remote({"v2.5.2.80": "c" * 40}, {"release/2.5.2.80": "c" * 40, "release/2.5.2.7": "c" * 40,
                                                 "release/2.5.2.8_20261130": "c" * 40})
        made = plan.make_plan("2.5.2-8", "refs/heads/DEV", state, [], BASE)
        self.assertFalse(made.tag_exists or made.branch_exists)

    def test_a_tag_and_branch_on_the_base_are_reused(self) -> None:
        made = plan.make_plan("2.5.2-8", "refs/heads/DEV", remote({"v2.5.2.8": BASE}, {"release/2.5.2.8": BASE}),
                              [], BASE)
        self.assertTrue(made.tag_exists and made.branch_exists)

    def test_a_tag_on_the_base_without_its_branch_gets_the_branch(self) -> None:
        made = plan.make_plan("2.5.2-8", "refs/heads/DEV", remote({"v2.5.2.8": BASE}), [], BASE)
        self.assertEqual((made.tag_exists, made.branch_exists), (True, False))

    def test_a_tag_on_another_commit_is_refused_and_never_deleted(self) -> None:
        # The release branch is an exact copy of its base: a tag one commit
        # above it (an old notes commit included) is another commit.
        state = remote({"v2.5.2.8": "f" * 40}, {"release/2.5.2.8": BASE})
        with self.assertRaises(plan.ReleaseError) as caught:
            plan.make_plan("2.5.2-8", "refs/heads/DEV", state, [], BASE)
        message = str(caught.exception)
        self.assertIn("tag v2.5.2.8 already exists on commit ffffffffffff", message)
        self.assertIn("delete tag v2.5.2.8 and branch release/2.5.2.8 (whichever exists) by hand", message)
        self.assertIn("the CI never deletes a tag", message)
        self.assertNotIn("or bump patch_version", message)
        self.assertIn("never published", message)

    def test_a_tag_never_published_is_not_the_previous_release(self) -> None:
        tags = {t: "c" * 40 for t in ("v2.5.2.7", "v2.5.2.8")}
        made = plan.make_plan("2.5.2-9", "refs/heads/DEV", remote(tags, {"DEV": BASE}), [], BASE)
        self.assertIsNone(made.previous_tag)

    def test_published_tags_skip_drafts_and_prereleases(self) -> None:
        fake = FakeReleases(["v2.5.2.7"])
        self.assertEqual(release.published_tags("o/r", fake), ["v2.5.2.7"])
        self.assertIn("select((.draft or .prerelease) | not)", fake.calls[0][4])

    def test_previous_release_ignores_old_and_newer_tags(self) -> None:
        self.assertIsNone(plan.previous_release(["v3.0", "v4.0", "v2.5.2.8", "2.5.2.7"], "2.5.2.8"))
        self.assertEqual(plan.previous_release(["v2.5.2.10", "v2.5.2.9", "v2.4.9.20"], "2.5.2.11"), "v2.5.2.10")

    def test_parse_ls_remote_peels_annotated_tags(self) -> None:
        output = ("a\trefs/heads/DEV\nb\trefs/heads/release/2.5.2.8\nc\trefs/tags/v2.5.2.7\n"
                  "d\trefs/tags/v2.5.2.7^{}\ne\trefs/pull/3/head\nf\trefs/tags/light\ngarbage\n")
        state = plan.parse_ls_remote(output)
        self.assertEqual(dict(state.tags), {"v2.5.2.7": "d", "light": "f"})
        self.assertEqual(dict(state.branches), {"DEV": "a", "release/2.5.2.8": "b"})


class CutTests(unittest.TestCase):
    TIP = "a" * 40

    def test_the_newest_integration_branch_by_tip_date(self) -> None:
        dates = {"integration/2.5.2-8": 100, "integration/2.5.3-1": 300, "integration/2.5.2-9": 200}
        self.assertEqual(cut_lib.newest(dates, dates), "integration/2.5.3-1")
        self.assertEqual(cut_lib.newest(["integration/a", "integration/b"], {"integration/a": 5, "integration/b": 5}),
                         "integration/b")
        with self.assertRaisesRegex(plan.ReleaseError, "no integration/\\* branch"):
            cut_lib.newest([], {})

    def test_the_version_comes_from_the_branch_name_unless_given(self) -> None:
        branches = {"integration/2.5.2-8": self.TIP, "integration/next": self.TIP}
        made = cut_lib.make_cut("integration/2.5.2-8", "", branches)
        self.assertEqual((made.version, made.branch, made.sha, made.action),
                         ("2.5.2.8", "release/2.5.2.8", self.TIP, cut_lib.CREATE))
        self.assertEqual(cut_lib.make_cut("integration/next", "v2.5.2.9", branches).branch, "release/2.5.2.9")
        with self.assertRaisesRegex(plan.ReleaseError, "give the version input"):
            cut_lib.make_cut("integration/next", "", branches)

    def test_refusals(self) -> None:
        with self.assertRaisesRegex(plan.ReleaseError, "not an integration branch"):
            cut_lib.make_cut("DEV", "", {"DEV": self.TIP})
        with self.assertRaisesRegex(plan.ReleaseError, "not on the remote"):
            cut_lib.make_cut("integration/2.5.2-8", "", {})

    def test_a_release_branch_on_the_tip_is_kept_on_another_commit_refused(self) -> None:
        branches = {"integration/2.5.2-8": self.TIP, "release/2.5.2.8": self.TIP}
        self.assertEqual(cut_lib.make_cut("integration/2.5.2-8", "", branches).action, cut_lib.KEEP)
        branches["release/2.5.2.8"] = "b" * 40
        with self.assertRaisesRegex(plan.ReleaseError, "exact copy of its integration tip"):
            cut_lib.make_cut("integration/2.5.2-8", "", branches)

    def test_a_tag_on_another_commit_is_refused_naming_both_refs(self) -> None:
        branches = {"integration/2.5.2-8": self.TIP}
        self.assertEqual(cut_lib.make_cut("integration/2.5.2-8", "", branches, {"v2.5.2.8": self.TIP}).action,
                         cut_lib.CREATE)
        self.assertEqual(cut_lib.make_cut("integration/2.5.2-8", "", branches, {"v2.5.2.7": "b" * 40}).action,
                         cut_lib.CREATE)
        with self.assertRaises(plan.ReleaseError) as raised:
            cut_lib.make_cut("integration/2.5.2-8", "", branches, {"v2.5.2.8": "b" * 40})
        message = str(raised.exception)
        for word in ("tag v2.5.2.8", "branch release/2.5.2.8", "nothing was pushed", "by hand"):
            self.assertIn(word, message)
        # A leftover branch: the message names the tag to delete as well.
        branches["release/2.5.2.8"] = "b" * 40
        with self.assertRaisesRegex(plan.ReleaseError, "tag v2.5.2.8 and branch release/2.5.2.8"):
            cut_lib.make_cut("integration/2.5.2-8", "", branches)


class NotesTests(unittest.TestCase):
    def test_parse_drops_rules_and_slot_markers_and_joins_lines(self) -> None:
        entries = notes.parse(OLD)
        self.assertEqual([(e.area, e.text) for e in entries], [
            ("repo", "Add the foundation. Pull request: #86."),
            ("GUI", "Show the version as `2.5.2-8` in the About dialog. Pull request: #93."),
        ])

    def test_html_comments_and_fenced_code_are_ignored(self) -> None:
        text = """## Unreleased

- Kept <!-- an inline note --> entry.
  <!-- a hidden continuation -->
<!-- one-line slot marker -->
- Second.
<!--
- Commented out.

- Commented out too.
-->
```markdown
- Example inside a fence.
```
~~~
- Tilde fence.
```
- Still in the tilde fence.
~~~
- Third.
<!-- unclosed comment
- Never an entry.
"""
        self.assertEqual([e.text for e in notes.parse(text)], ["Kept  entry.", "Second.", "Third."])

    def test_a_comment_closing_mid_line_keeps_the_rest(self) -> None:
        text = "## Unreleased\n<!--\nhidden\n--> - not an entry\n- Real.\n"
        self.assertEqual([e.text for e in notes.parse(text)], ["Real."])
        text = "## Unreleased\n<!-- a --><!-- b -->\n- One. <!-- c\n-->\n- Two.\n"
        self.assertEqual([e.text for e in notes.parse(text)], ["One.", "Two."])

    def test_periods_are_unreleased_or_a_version(self) -> None:
        text = ("## Unreleased\n- a\n## v2.5.2.8\n- b\n## 2.5.2-7\n- c\n## 2026-11\n- d\n"
                "## Rules\n- e\n## 2.5.2\n- f\n")
        self.assertEqual([e.text for e in notes.parse(text)], ["a", "b", "c"])
        self.assertEqual(notes.parse(text)[0].area, "")

    def test_only_entries_added_since_the_previous_release(self) -> None:
        texts = [e.text for e in notes.new_entries(NEW, OLD)]
        # Entries moved from Unreleased to their release period are not new.
        self.assertEqual(len(texts), 3)
        self.assertTrue(texts[0].startswith("Add the Cosmyx build workflow with DEV"))
        self.assertNotIn("Add the foundation. Pull request: #86.", texts)

    def test_without_a_previous_release_every_entry_is_listed(self) -> None:
        self.assertEqual(len(notes.new_entries(NEW, None)), 5)

    def test_a_rewritten_entry_comes_back(self) -> None:
        rewritten = OLD.replace("Pull request: #86.", "Pull request: #86, amended.")
        self.assertEqual([e.text for e in notes.new_entries(rewritten, OLD)],
                         ["Add the foundation. Pull request: #86, amended."])

    def render(self, global_entries, profile_entries, previous="v2.5.2.7") -> str:
        return notes.render("2.5.2-8", "2.5.2", previous, global_entries, profile_entries)

    def test_render_puts_breaking_first_and_groups_by_area(self) -> None:
        text = self.render(notes.new_entries(NEW, OLD), [])
        lines = text.splitlines()
        self.assertEqual(lines[0], "# CosmoSlice 2.5.2-8")
        self.assertEqual(lines[2], "Based on OrcaSlicer 2.5.2. Changes since v2.5.2.7.")
        breaking = text.index("### Breaking changes, removals and migrations")
        self.assertLess(text.index("## Changelog\n"), breaking)
        self.assertLess(breaking, text.index("### CI-release"))
        self.assertIn("- GUI: Check for updates on the Cosmyx releases. **Removed:**", text)
        self.assertNotIn("### GUI", text)
        self.assertEqual(text.count("Check for updates on the Cosmyx releases"), 1)
        self.assertNotIn("cosmyx-slot", text)
        self.assertNotIn("Every change records one entry", text)
        self.assertTrue(text.endswith("\n") and not text.endswith("\n\n"))

    def test_render_without_entries(self) -> None:
        text = self.render([], [], previous=None)
        self.assertEqual(text.splitlines()[2],
                         "Based on OrcaSlicer 2.5.2. First Cosmyx release: every change of the fork.")
        self.assertIn("## Changelog\n\nNo change recorded", text)
        self.assertIn("## Profiles changelog\n\nNo change recorded", text)

    def test_the_profiles_section_comes_from_its_own_file(self) -> None:
        text = self.render(notes.new_entries(NEW, OLD), notes.new_entries(PROFILES_NEW, PROFILES_OLD))
        global_part, profiles_part = text.split("## Profiles changelog\n", 1)
        self.assertNotIn("Cosmyx X1", global_part)
        self.assertEqual(profiles_part.strip(),
                         "### Cosmyx\n\n- Add the Cosmyx X1 printer and its PLA presets. Pull request: #150.")

    def test_a_missing_file_says_so_in_its_section_only(self) -> None:
        text = self.render(None, None)
        self.assertEqual(text, "# CosmoSlice 2.5.2-8\n\nBased on OrcaSlicer 2.5.2. Changes since v2.5.2.7.\n\n"
                               "## Changelog\n\ncosmyx-src/changelog/CHANGELOG.md is missing\n\n"
                               "## Profiles changelog\n\ncosmyx-src/changelog/CHANGELOG_PROFILES.md is missing\n")
        text = self.render([], None)
        self.assertIn("## Changelog\n\nNo change recorded", text)
        self.assertIn("CHANGELOG_PROFILES.md is missing", text)
        self.assertNotIn("CHANGELOG.md is missing", text)

    def test_crlf_changelog_parses_like_lf(self) -> None:
        self.assertEqual(notes.parse(NEW.replace("\n", "\r\n")), notes.parse(NEW))

    def test_entries_without_area_come_first_without_heading(self) -> None:
        text = self.render([notes.Entry("tools", "A thing."), notes.Entry("", "Plain.")], [])
        self.assertIn("## Changelog\n\n- Plain.\n\n### tools\n\n- A thing.", text)


class FakeReleases:
    """gh api .../releases answering with a fixed list of published tags."""

    def __init__(self, published=(), fail: str | None = None) -> None:
        self.published = list(published)
        self.fail = fail
        self.calls: list[list[str]] = []

    def __call__(self, args):
        self.calls.append(list(args))
        if self.fail:
            return subprocess.CompletedProcess(args, 1, "", self.fail)
        assert args[:2] == ["api", "--paginate"] and args[2].endswith("/releases"), args
        return subprocess.CompletedProcess(args, 0, "".join(f"{t}\n" for t in self.published), "")


GLOBAL = Path(*notes.GLOBAL_PATH.split("/"))
PROFILES = Path(*notes.PROFILES_PATH.split("/"))


class CliTests(unittest.TestCase):
    """`release.py plan` on a throwaway repository with a local bare remote."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.remote = base / "remote.git"
        self.root = base / "work"
        self.git(base, "init", "-q", "--bare", str(self.remote))
        self.git(base, "init", "-q", "-b", "integration/v2.5.2", str(self.root))
        self.configure(self.root)
        scripts = self.root / "scripts" / "cosmyx"
        (scripts / "branding").mkdir(parents=True)
        (scripts / "cosmyx_version.py").write_text(FAKE_VERSION, encoding="utf-8")
        (scripts / "branding" / "cli.py").write_text(FAKE_BRANDING, encoding="utf-8")
        (self.root / "branding_exit.txt").write_text("0", encoding="utf-8")
        self.set_display("2.5.2-8")
        (self.root / GLOBAL).parent.mkdir(parents=True)
        (self.root / GLOBAL).write_bytes(OLD.encode("utf-8"))
        self.git(self.root, "add", "-A")
        self.git(self.root, "commit", "-q", "-m", "old")
        self.git(self.root, "tag", "-a", "v2.5.2.8", "-m", "CosmoSlice 2.5.2-8")
        self.git(self.root, "remote", "add", "origin", str(self.remote))
        self.git(self.root, "push", "-q", "origin", "integration/v2.5.2", "v2.5.2.8")
        self.git(self.root, "tag", "-d", "v2.5.2.8")  # the CI checkout has no tags: the CLI fetches what it needs
        self.set_display("2.5.2-9")
        (self.root / GLOBAL).write_bytes(NEW.encode("utf-8"))
        # The profiles file is new since v2.5.2.8: every entry of it is listed.
        (self.root / PROFILES).write_bytes(PROFILES_NEW.encode("utf-8"))
        self.git(self.root, "add", "-A")
        self.git(self.root, "commit", "-q", "-m", "new")
        self.git(self.root, "push", "-q", "origin", "integration/v2.5.2")
        self.base_sha = self.git(self.root, "rev-parse", "HEAD").strip()
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        for name in ("GITHUB_STEP_SUMMARY", "GITHUB_OUTPUT", "GITHUB_REPOSITORY"):
            os.environ.pop(name, None)

    def tearDown(self) -> None:
        self.env.stop()
        self.tmp.cleanup()

    def configure(self, repo: Path) -> None:
        for key, value in (("user.name", "t"), ("user.email", "t@example.invalid"), ("commit.gpgsign", "false"),
                           ("tag.gpgsign", "false")):
            self.git(repo, "config", key, value)

    def set_display(self, display: str) -> None:
        (self.root / "display.txt").write_text(display, encoding="utf-8")

    @staticmethod
    def git(cwd: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8").stdout

    def remote_refs(self) -> dict[str, str]:
        out = self.git(self.root, "ls-remote", str(self.remote))
        return {line.split("\t")[1]: line.split("\t")[0] for line in out.splitlines()}

    def run_cli(self, *args: str, root: Path | None = None, published=(),
                ref: str = "refs/heads/integration/v2.5.2") -> tuple[int, str, dict]:
        output = Path(self.tmp.name) / "github_output"
        output.write_text("", encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            code = release.main(["--root", str(root or self.root), "plan", "--ref", ref,
                                 "--github-output", str(output), *args], gh_run=FakeReleases(published))
        values = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines())
        return code, out.getvalue(), values

    def test_dry_run_plans_and_pushes_nothing(self) -> None:
        before = self.remote_refs()
        # v2.5.2.8 is a published release (the notes start there), not only a tag.
        code, text, values = self.run_cli(published=["v2.5.2.8"])
        self.assertEqual(code, 0, text)
        self.assertIn("Release 2.5.2-9: tag v2.5.2.9, branch release/2.5.2.9, from integration/v2.5.2", text)
        self.assertIn("Changes since v2.5.2.8.", text)
        self.assertIn("Add the Cosmyx build workflow with DEV and RELEASE modes.", text)
        self.assertNotIn("Add the foundation.", text)
        self.assertIn("### Cosmyx\n\n- Add the Cosmyx X1 printer", text.split("## Profiles changelog\n", 1)[1])
        self.assertIn("Dry run: no branch or tag pushed", text)
        self.assertFalse((self.root / "out").exists())
        self.assertEqual(self.remote_refs(), before)
        changelog = json.loads(values.pop("changelog"))
        self.assertTrue(changelog.startswith("# CosmoSlice 2.5.2-9\n"))
        self.assertIn("Cosmyx X1", changelog)
        self.assertEqual(values, {
            "display": "2.5.2-9", "version": "2.5.2.9", "tag": "v2.5.2.9", "branch": "release/2.5.2.9",
            "base": "integration/v2.5.2", "notes": "out/release-notes/v2.5.2.9.md", "previous": "v2.5.2.8",
            "ref": self.base_sha, "reused": "false"})

    def test_missing_changelog_files_say_so_and_the_release_goes_on(self) -> None:
        self.git(self.root, "rm", "-q", "-r", "cosmyx-src")
        self.git(self.root, "commit", "-q", "-m", "no changelog")
        code, text, values = self.run_cli("--write", published=["v2.5.2.8"])
        self.assertEqual(code, 0, text)
        written = (self.root / "out" / "release-notes" / "v2.5.2.9.md").read_text(encoding="utf-8")
        self.assertIn("## Changelog\n\ncosmyx-src/changelog/CHANGELOG.md is missing\n", written)
        self.assertIn("## Profiles changelog\n\ncosmyx-src/changelog/CHANGELOG_PROFILES.md is missing\n", written)
        self.assertEqual(json.loads(values["changelog"]), written)

    def test_the_changelog_output_is_bounded_and_one_line(self) -> None:
        long = "x" * (release.MAX_CHANGELOG * 2)
        encoded = release.bounded_changelog(long + "\nsecond line")
        self.assertNotIn("\n", encoded)
        self.assertEqual(len(json.loads(encoded)), release.MAX_CHANGELOG)

    def test_write_creates_the_notes_file_in_lf_and_pushes_nothing(self) -> None:
        before = self.remote_refs()
        code, text, _ = self.run_cli("--write")
        self.assertEqual(code, 0, text)
        data = (self.root / "out" / "release-notes" / "v2.5.2.9.md").read_bytes()
        self.assertNotIn(b"\r\n", data)
        self.assertTrue(data.decode("utf-8").startswith("# CosmoSlice 2.5.2-9\n\nBased on OrcaSlicer 2.5.2."))
        self.assertEqual(self.remote_refs(), before)

    def test_push_puts_branch_and_annotated_tag_on_the_base_itself(self) -> None:
        code, text, values = self.run_cli("--push")
        self.assertEqual(code, 0, text)
        refs = self.remote_refs()
        # The release branch is an exact copy of the base: no commit is added.
        self.assertEqual(refs["refs/heads/release/2.5.2.9"], self.base_sha)
        self.assertEqual(refs["refs/tags/v2.5.2.9^{}"], self.base_sha)
        self.assertNotEqual(refs["refs/tags/v2.5.2.9"], self.base_sha)  # annotated
        self.assertEqual(values["ref"], self.base_sha)
        self.assertEqual(refs["refs/heads/integration/v2.5.2"], self.base_sha)
        self.assertIn("Pushed tag `v2.5.2.9` and branch `release/2.5.2.9`", text)
        message = self.git(self.remote, "for-each-ref", "--format=%(contents)", "refs/tags/v2.5.2.9")
        self.assertNotIn("Co-Authored-By", message)

    def test_push_from_the_release_branch_adds_only_the_tag(self) -> None:
        self.git(self.root, "push", "-q", "origin", f"{self.base_sha}:refs/heads/release/2.5.2.9")
        self.git(self.root, "checkout", "-q", "-b", "release/2.5.2.9")
        code, text, values = self.run_cli("--push", "--expect-version", "2.5.2.9",
                                          ref="refs/heads/release/2.5.2.9")
        self.assertEqual(code, 0, text)
        refs = self.remote_refs()
        self.assertEqual(refs["refs/heads/release/2.5.2.9"], self.base_sha)
        self.assertEqual(refs["refs/tags/v2.5.2.9^{}"], self.base_sha)
        self.assertEqual(values["base"], "release/2.5.2.9")
        self.assertIn("Pushed tag `v2.5.2.9`.", text)

    def test_a_wrong_expected_version_refuses_before_anything_is_pushed(self) -> None:
        before = self.remote_refs()
        code, text, _ = self.run_cli("--push", "--expect-version", "2.5.2.10")
        self.assertEqual(code, 1)
        self.assertIn("the release asked for is 2.5.2.10", text)
        self.assertEqual(self.remote_refs(), before)

    def clone(self) -> Path:
        """A fresh shallow checkout of the base, as a re-dispatched job gets."""
        other = Path(self.tmp.name) / "again"
        self.git(Path(self.tmp.name), "clone", "-q", "--depth", "1", "--no-tags", "-b", "integration/v2.5.2",
                 self.remote.as_uri(), str(other))
        self.configure(other)
        for name in ("display.txt", "branding_exit.txt"):
            (other / name).write_text((self.root / name).read_text(encoding="utf-8"), encoding="utf-8")
        return other

    def test_a_re_dispatch_on_the_same_base_reuses_tag_and_branch(self) -> None:
        code, text, first = self.run_cli("--push")
        self.assertEqual(code, 0, text)
        before = self.remote_refs()
        code, text, again = self.run_cli("--push", root=self.clone())
        self.assertEqual(code, 0, text)
        self.assertEqual(again["ref"], first["ref"])
        self.assertEqual(again["branch"], "release/2.5.2.9")
        self.assertEqual(again["reused"], "true")
        self.assertEqual(self.remote_refs(), before)
        self.assertIn("Reused tag `v2.5.2.9`", text)

    def test_a_re_dispatch_on_a_moved_base_is_refused(self) -> None:
        code, text, _ = self.run_cli("--push")
        self.assertEqual(code, 0, text)
        (self.root / "README").write_text("moved\n", encoding="utf-8")
        self.git(self.root, "add", "README")
        self.git(self.root, "commit", "-q", "-m", "moved")
        before = self.remote_refs()
        code, text, _ = self.run_cli("--push")
        self.assertEqual(code, 1)
        self.assertIn("::error::tag v2.5.2.9 already exists on commit", text)
        self.assertIn("by hand", text)
        self.assertEqual(self.remote_refs(), before)

    def test_a_published_release_refuses_before_anything_is_pushed(self) -> None:
        before = self.remote_refs()
        code, text, _ = self.run_cli("--push", published=["v2.5.2.9"])
        self.assertEqual(code, 1)
        self.assertIn("already published", text)
        self.assertEqual(self.remote_refs(), before)

    def test_a_dev_base_is_refused(self) -> None:
        self.set_display("2.6.0-dev-9")
        code, text, _ = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("not a release version", text)

    def test_missing_feature_scripts_fail_by_name(self) -> None:
        for relative in (release.BRANDING_CLI, release.VERSION_SCRIPT):
            with self.subTest(relative=relative):
                (self.root / relative).unlink()
                code, text, _ = self.run_cli()
                self.assertEqual(code, 1)
                self.assertIn(f"release mode needs {relative.as_posix()}", text)

    def test_a_branding_error_refuses_and_pushes_nothing(self) -> None:
        (self.root / "branding_exit.txt").write_text("1", encoding="utf-8")
        before = self.remote_refs()
        summary = Path(self.tmp.name) / "summary"
        with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}):
            code, text, _ = self.run_cli("--push")
        self.assertEqual(code, 1)
        self.assertIn("branding check fails on the release ref", text)
        self.assertIn("ref refs/heads/release/2.5.2.9", text)
        self.assertIn("No branch or tag was pushed", text)
        self.assertEqual(self.remote_refs(), before)
        self.assertIn("### Release refused", summary.read_text(encoding="utf-8"))

    def test_the_summary_carries_the_notes(self) -> None:
        summary = Path(self.tmp.name) / "summary"
        with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}):
            code, text, _ = self.run_cli(published=["v2.5.2.8"])
        self.assertEqual(code, 0, text)
        written = summary.read_text(encoding="utf-8")
        self.assertIn("#### Release notes", written)
        self.assertIn("## Profiles changelog", written)

    def test_a_github_failure_is_reported(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            code = release.main(["--root", str(self.root), "plan", "--ref", "refs/heads/integration/v2.5.2"],
                                gh_run=FakeReleases(fail="HTTP 401"))
        self.assertEqual(code, 1)
        self.assertIn("cannot list the GitHub releases", out.getvalue())

    def test_detached_head_without_ref_is_refused(self) -> None:
        self.git(self.root, "checkout", "-q", "--detach")
        out = io.StringIO()
        with redirect_stdout(out):
            code = release.main(["--root", str(self.root), "plan"], gh_run=FakeReleases())
        self.assertEqual(code, 1)
        self.assertIn("HEAD is detached", out.getvalue())

    def test_outputs_go_to_github_output_by_default(self) -> None:
        target = Path(self.tmp.name) / "env_output"
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(target)}), redirect_stdout(out):
            code = release.main(["--root", str(self.root), "plan", "--ref", "refs/heads/integration/v2.5.2"],
                                gh_run=FakeReleases())
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn(f"ref={self.base_sha}\n", target.read_text(encoding="utf-8"))


class CutCliTests(unittest.TestCase):
    """`release.py cut` against a local bare remote with integration branches."""

    tearDown = CliTests.tearDown
    configure = CliTests.configure
    set_display = CliTests.set_display
    git = staticmethod(CliTests.git)
    remote_refs = CliTests.remote_refs

    def setUp(self) -> None:
        CliTests.setUp(self)
        # The fixture's branch is not an integration branch of this test: only `base` stays.
        self.git(self.root, "push", "-q", "origin", "HEAD:refs/heads/base", ":refs/heads/integration/v2.5.2")

    def push_integration(self, name: str, when: str) -> str:
        env = {**os.environ, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when}
        subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", name], cwd=self.root, check=True, env=env)
        self.git(self.root, "push", "-q", "origin", f"HEAD:refs/heads/{name}")
        return self.git(self.root, "rev-parse", "HEAD").strip()

    def cut(self, *args: str) -> tuple[int, str, dict]:
        work = Path(self.tmp.name) / "cut"
        if not work.exists():
            self.git(Path(self.tmp.name), "clone", "-q", "--depth", "1", "-b", "base",
                     self.remote.as_uri(), str(work))
        output = Path(self.tmp.name) / "cut_output"
        output.write_text("", encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            code = release.main(["--root", str(work), "cut", "--github-output", str(output), *args])
        values = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines())
        return code, out.getvalue(), values

    def test_defaults_to_the_newest_integration_branch_and_its_version(self) -> None:
        old = self.push_integration("integration/2.5.2-9", "2026-12-01T10:00:00Z")
        new = self.push_integration("integration/2.5.3-1", "2026-12-05T10:00:00Z")
        self.git(self.root, "push", "-q", "origin", f"{old}:refs/heads/integration/2.5.2-9", "--force")
        before = self.remote_refs()
        code, text, values = self.cut()
        self.assertEqual(code, 0, text)
        self.assertEqual(values, {"integration": "integration/2.5.3-1", "version": "2.5.3.1",
                                  "branch": "release/2.5.3.1", "sha": new,
                                  "ref": "refs/heads/integration/2.5.3-1"})
        self.assertEqual(self.remote_refs(), before)  # dry run
        self.assertIn("Dry run", text)

    def test_push_creates_the_release_branch_on_the_exact_tip(self) -> None:
        tip = self.push_integration("integration/2.5.2-9", "2026-12-01T10:00:00Z")
        code, text, values = self.cut("--integration", "integration/2.5.2-9", "--push")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.remote_refs()["refs/heads/release/2.5.2.9"], tip)
        self.assertEqual(values["ref"], "refs/heads/release/2.5.2.9")
        # A re-run keeps it and pushes nothing.
        before = self.remote_refs()
        code, text, values = self.cut("--integration", "refs/heads/integration/2.5.2-9", "--push")
        self.assertEqual(code, 0, text)
        self.assertIn("already on", text)
        self.assertEqual(self.remote_refs(), before)

    def test_a_release_branch_on_another_commit_is_refused_and_kept(self) -> None:
        tip = self.push_integration("integration/2.5.2-9", "2026-12-01T10:00:00Z")
        self.git(self.root, "push", "-q", "origin", f"{self.base_sha}:refs/heads/release/2.5.2.9")
        code, text, _ = self.cut("--integration", "integration/2.5.2-9", "--push")
        self.assertEqual(code, 1)
        self.assertIn("exact copy of its integration tip", text)
        refs = self.remote_refs()
        self.assertEqual(refs["refs/heads/release/2.5.2.9"], self.base_sha)
        self.assertNotEqual(tip, self.base_sha)

    def test_the_version_input_overrides_the_name(self) -> None:
        self.push_integration("integration/next", "2026-12-01T10:00:00Z")
        code, text, values = self.cut("--integration", "integration/next", "--version", "v2.5.2.9")
        self.assertEqual(code, 0, text)
        self.assertEqual(values["branch"], "release/2.5.2.9")
        code, text, _ = self.cut("--integration", "integration/next")
        self.assertEqual(code, 1)
        self.assertIn("give the version input", text)

    def test_no_integration_branch_is_refused(self) -> None:
        code, text, _ = self.cut()
        self.assertEqual(code, 1)
        self.assertIn("no integration/* branch", text)


class PublisherTests(unittest.TestCase):
    """Only the logins in RELEASE_PUBLISHER may start a release (decision 0251)."""

    def run_cli(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        env = {key: value for key, value in os.environ.items() if key != "GITHUB_STEP_SUMMARY"}
        with mock.patch.dict(os.environ, env, clear=True), redirect_stdout(out):
            code = release.main(["publisher", *args])
        return code, out.getvalue()

    def test_listed_actor_passes(self) -> None:
        for listed in ("alice", "bob,alice", " bob , alice ", "bob alice", "alice,,"):
            with self.subTest(listed):
                self.assertEqual(plan.check_publisher("alice", listed), "alice")

    def test_unlisted_actor_is_refused(self) -> None:
        for actor in ("mallory", "Alice", "ali", "alice2", "", "bob,alice"):
            with self.subTest(actor):
                with self.assertRaisesRegex(plan.ReleaseError, "may make a release"):
                    plan.check_publisher(actor, "bob,alice")

    def test_unset_or_empty_variable_refuses_everyone(self) -> None:
        for listed in ("", " ", ",", " , ,"):
            with self.subTest(listed):
                with self.assertRaisesRegex(plan.ReleaseError, "RELEASE_PUBLISHER is not set"):
                    plan.check_publisher("alice", listed)

    def test_publishers_split_on_commas_and_spaces(self) -> None:
        self.assertEqual(plan.publishers(" a, b\tc,,d "), ["a", "b", "c", "d"])
        self.assertEqual(plan.publishers(""), [])

    def test_cli_exit_codes(self) -> None:
        code, out = self.run_cli("--actor=alice", "--publishers=bob,alice")
        self.assertEqual(code, 0, out)
        self.assertIn("@alice may make a release", out)
        code, out = self.run_cli("--actor=mallory", "--publishers=bob,alice")
        self.assertEqual(code, 1)
        self.assertIn("only bob, alice may make a release (you are @mallory)", out)
        code, out = self.run_cli("--actor=alice", "--publishers=")
        self.assertEqual(code, 1)
        self.assertIn("RELEASE_PUBLISHER is not set", out)

    def test_cli_reads_values_starting_with_a_dash(self) -> None:
        code, out = self.run_cli("--actor=alice", "--publishers=-x,alice")
        self.assertEqual(code, 0, out)

    def test_every_actor_must_be_a_publisher(self) -> None:
        # github.triggering_actor and github.actor: a re-run by anyone else is refused.
        code, out = self.run_cli("--actor=alice", "--actor=bob", "--publishers=bob,alice")
        self.assertEqual(code, 0, out)
        for actors in (("alice", "mallory"), ("mallory", "alice")):
            with self.subTest(actors):
                code, out = self.run_cli(*(f"--actor={a}" for a in actors), "--publishers=bob,alice")
                self.assertEqual(code, 1, out)
                self.assertIn("you are @mallory", out)

    RUN = {"id": 7, "path": ".github/workflows/release.yml", "event": "workflow_dispatch",
           "status": "in_progress", "conclusion": None, "created_at": "2026-12-10T09:00:00Z",
           "actor": {"login": "alice"}, "triggering_actor": {"login": "alice"}}
    # The build run the gate runs in ($GITHUB_RUN_ID), read back for the time window.
    BUILD = {"id": 500, "created_at": "2026-12-10T09:01:00Z"}

    def run_bot(self, run: dict | None, *extra: str, fail: bool = False) -> tuple[int, str, list]:
        calls: list = []

        def fake(args):
            calls.append(list(args))
            if fail:
                return subprocess.CompletedProcess(args, 1, "", "HTTP 404")
            answer = self.BUILD if args[-1].endswith("/runs/500") else run
            return subprocess.CompletedProcess(args, 0, json.dumps(answer), "")

        out = io.StringIO()
        env = {key: value for key, value in os.environ.items() if key != "GITHUB_STEP_SUMMARY"}
        env["GITHUB_RUN_ID"] = "500"
        with mock.patch.dict(os.environ, env, clear=True), redirect_stdout(out):
            code = release.main(["publisher", f"--actor={dispatch.WORKFLOW_BOT}", f"--actor={dispatch.WORKFLOW_BOT}",
                                 "--publishers=bob,alice", "--repo=o/r", *extra], gh_run=fake)
        return code, out.getvalue(), calls

    def test_the_workflow_bot_passes_only_for_a_release_run_of_a_publisher(self) -> None:
        code, out, calls = self.run_bot(self.RUN, "--release-run=7")
        self.assertEqual(code, 0, out)
        self.assertEqual(calls, [["api", "repos/o/r/actions/runs/7"], ["api", "repos/o/r/actions/runs/500"]])
        self.assertIn("'Cosmyx release' run 7 of @alice", out)
        # Without a release run, the bot is an actor like any other: refused.
        code, out, calls = self.run_bot(self.RUN)
        self.assertEqual(code, 1, out)
        self.assertEqual(calls, [])
        code, out, _ = self.run_bot(self.RUN, "--release-run=7", fail=True)
        self.assertEqual(code, 1, out)
        self.assertIn("cannot read the release run 7", out)

    def test_a_release_run_that_is_not_a_publishers_release_is_refused(self) -> None:
        cases = {
            "another workflow": {**self.RUN, "path": ".github/workflows/build.yml"},
            "not dispatched": {**self.RUN, "event": "push"},
            "first actor": {**self.RUN, "actor": {"login": "mallory"}},
            "re-run": {**self.RUN, "triggering_actor": {"login": "mallory"}},
            "no actor": {**self.RUN, "actor": None},
        }
        for name, run in cases.items():
            with self.subTest(name):
                with self.assertRaises(plan.ReleaseError):
                    dispatch.check_release_run(run, "bob,alice")
                code, out, _ = self.run_bot(run, "--release-run=7")
                self.assertEqual(code, 1, out)
        self.assertEqual(dispatch.check_release_run({**self.RUN, "path": ".github/workflows/release.yml@refs/heads/x"},
                                                    "alice"), "alice")


class DispatchTests(unittest.TestCase):
    """`release.py dispatch`: build.yml started in release mode on the release branch."""

    def test_the_dispatch_names_the_branch_and_every_input(self) -> None:
        inputs = dispatch.build_inputs("2.5.2.9", True, "42")
        self.assertEqual(inputs, {"os": "all", "mode": "release", "dry_run": "true", "release_version": "2.5.2.9",
                                  "release_run": "42"})
        args = dispatch.dispatch_args("o/r", "refs/heads/release/2.5.2.9", inputs)
        self.assertEqual(args[:4], ["api", "-X", "POST", "repos/o/r/actions/workflows/build.yml/dispatches"])
        self.assertIn("ref=release/2.5.2.9", args)
        self.assertIn("return_run_details=true", args)
        for key, value in inputs.items():
            self.assertIn(f"inputs[{key}]={value}", args)
        with self.assertRaises(plan.ReleaseError):
            dispatch.dispatch_args("o/r", "refs/heads/", inputs)

    def test_the_started_run_or_the_branch_runs_page(self) -> None:
        answer = json.dumps({"workflow_run_id": 99, "run_url": "api", "html_url": "https://g/o/r/actions/runs/99"})
        self.assertEqual(dispatch.started(answer, "https://g", "o/r", "refs/heads/release/1"),
                         dispatch.Started("99", "https://g/o/r/actions/runs/99"))
        runs_page = "https://g/o/r/actions/workflows/build.yml?query=branch%3Arelease/1"
        for answer in ("", "not json", "[]", json.dumps({"workflow_run_id": True, "html_url": "x"})):
            with self.subTest(answer):
                self.assertEqual(dispatch.started(answer, "https://g", "o/r", "refs/heads/release/1"),
                                 dispatch.Started("", runs_page))

    def run_cli(self, answer: subprocess.CompletedProcess, *extra: str) -> tuple[int, str, list, str]:
        calls: list = []

        def fake(args):
            calls.append(list(args))
            return answer

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out"
            output.write_text("", encoding="utf-8")
            out = io.StringIO()
            env = {key: value for key, value in os.environ.items() if key != "GITHUB_STEP_SUMMARY"}
            with mock.patch.dict(os.environ, env, clear=True), redirect_stdout(out):
                code = release.main(["dispatch", "--ref", "refs/heads/release/2.5.2.9", "--version", "2.5.2-9",
                                     "--release-run", "42", "--repo", "o/r", "--github-output", str(output),
                                     *extra], gh_run=fake)
            return code, out.getvalue(), calls, output.read_text(encoding="utf-8")

    def test_cli_records_the_started_run(self) -> None:
        answer = subprocess.CompletedProcess([], 0, json.dumps({"workflow_run_id": 99, "html_url": "https://u/99"}), "")
        code, out, calls, written = self.run_cli(answer, "--dry-run")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(calls), 1)
        self.assertIn("inputs[dry_run]=true", calls[0])
        self.assertIn("inputs[release_version]=2.5.2.9", calls[0])
        self.assertIn("inputs[release_run]=42", calls[0])
        self.assertEqual(written, "build_run_id=99\nbuild_run_url=https://u/99\n")

    def test_cli_fails_when_the_dispatch_fails(self) -> None:
        code, out, _, written = self.run_cli(subprocess.CompletedProcess([], 1, "", "HTTP 403"))
        self.assertEqual(code, 1, out)
        self.assertIn("cannot start build.yml", out)
        self.assertEqual(written, "")

if __name__ == "__main__":
    unittest.main()
