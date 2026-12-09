"""Tests for scripts/cosmyx/ci/release.py plan and release_lib (decision 0251).

Ported from the RELEASE mode of #136 (scripts/cosmyx/tests/test_release.py):
release names, refusals, notes from the CHANGELOG, the branding gate; plus
the published-release check, the tag reuse of a re-dispatch and the push.
The command line runs on a throwaway repository with a local bare remote;
GitHub is a fake, nothing leaves the machine.
"""

from __future__ import annotations

import datetime as dt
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
from release_lib import notes, plan  # noqa: E402

DAY = dt.date(2026, 12, 2)
BASE = "b" * 40

HEADER = """# Changelog

## Rules

- Every change records one line here.
- Slot markers (`<!-- cosmyx-slot: Tn -->`) reserve a place.

"""

OLD = HEADER + """## 2026-11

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

NEW = HEADER + """## 2026-12

### CI-release

<!-- cosmyx-slot: T36 -->
- Add the Cosmyx build workflow
  with DEV and RELEASE modes. Pull request: #140.

## 2026-11

### repo

<!-- cosmyx-slot: T0 -->
- Add the foundation. Pull request: #86.

### GUI

<!-- cosmyx-slot: T6 -->
- Show the version as `2.5.2-8`
  in the About dialog. Pull request: #93.

<!-- cosmyx-slot: T26 -->
- Check for updates on the Cosmyx releases. **Removed:** the
  "stable updates only" box. Pull request: #122.

### CI-release

<!-- cosmyx-slot: T9 -->
- Sign Windows release builds. Pull request: #96.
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


def no_parent(tag: str, commit: str):  # pragma: no cover - must not be called
    raise AssertionError("no tag: nothing to look up")


class NameTests(unittest.TestCase):
    def test_release_version_tag_and_branch(self) -> None:
        version = plan.release_version("2.5.2-8")
        self.assertEqual(version, "2.5.2.8")
        self.assertEqual(plan.tag_name(version), "v2.5.2.8")
        self.assertEqual(plan.branch_name(version, DAY), "release/2.5.2.8_20261202")
        self.assertEqual(plan.release_version("2.10.0-12"), "2.10.0.12")

    def test_a_development_or_suffixed_base_is_refused(self) -> None:
        for display in ("2.6.0-dev-8", "2.6.0-beta-8", "2.6.0-rc.1-8", "2.5.2", "02.5.2-8", "2.5.2-08", "",
                        "2.5.2-\u0668"):
            with self.subTest(display=display), self.assertRaises(plan.ReleaseError):
                plan.release_version(display)

    def test_tag_display_version(self) -> None:
        self.assertEqual(plan.tag_display_version("v2.5.2.8"), "2.5.2-8")
        for tag in ("2.5.2.8", "v2.5.2", "v2.5.2.08", "v2.5.2.8-rc"):
            with self.subTest(tag=tag), self.assertRaises(plan.ReleaseError):
                plan.tag_display_version(tag)

    def test_the_base_must_be_a_branch_and_not_a_release_branch(self) -> None:
        self.assertEqual(plan.base_branch("refs/heads/integration/v2.5.2"), "integration/v2.5.2")
        self.assertEqual(plan.base_branch("refs/heads/DEV"), "DEV")
        for ref in ("refs/tags/v2.5.2.8", "refs/heads/release/2.5.2.8_20261202", "DEV", "refs/pull/1/merge",
                    "refs/heads/"):
            with self.subTest(ref=ref), self.assertRaises(plan.ReleaseError):
                plan.base_branch(ref)

    def test_upstream_version_of_the_notes(self) -> None:
        made = plan.make_plan("2.5.2-8", "refs/heads/DEV", remote(), [], DAY, BASE, no_parent)
        self.assertEqual(made.upstream, "2.5.2")


class RefusalTests(unittest.TestCase):
    def test_make_plan(self) -> None:
        tags = {t: "c" * 40 for t in ("v3.0", "v4.0", "v2.5.2.7", "v2.5.1.9", "v2.5.2.10")}
        # The previous release is the newest published one below the version: v2.5.2.7.
        made = plan.make_plan("2.5.2-8", "refs/heads/integration/v2.5.2", remote(tags, {"DEV": BASE}),
                              ["v3.0", "v2.5.2.7", "v2.5.1.9"], DAY, BASE, no_parent)
        self.assertEqual((made.version, made.tag, made.branch, made.base_branch, made.previous_tag,
                          made.reuse_commit),
                         ("2.5.2.8", "v2.5.2.8", "release/2.5.2.8_20261202", "integration/v2.5.2", "v2.5.2.7", None))
        self.assertEqual(made.notes_path, "cosmyx-src/release-notes/v2.5.2.8.md")

    def test_a_published_release_of_the_version_is_refused(self) -> None:
        with self.assertRaisesRegex(plan.ReleaseError, "release v2.5.2.8 is already published"):
            plan.make_plan("2.5.2-8", "refs/heads/DEV", remote(), ["v2.5.2.8"], DAY, BASE, no_parent)

    def test_a_version_older_than_the_newest_published_is_refused(self) -> None:
        with self.assertRaisesRegex(plan.ReleaseError, "not newer than the published release v2.5.2.10"):
            plan.make_plan("2.5.2-8", "refs/heads/DEV", remote(), ["v2.5.2.7", "v2.5.2.10", "v9.0"], DAY, BASE,
                           no_parent)

    def test_older_published_releases_do_not_block(self) -> None:
        made = plan.make_plan("2.5.2-8", "refs/heads/DEV", remote(), ["v2.5.2.7", "v3.0", "nightly"], DAY, BASE,
                              no_parent)
        self.assertEqual(made.tag, "v2.5.2.8")

    def test_a_release_branch_without_tag_is_refused(self) -> None:
        with self.assertRaisesRegex(plan.ReleaseError, "release/2.5.2.8_20261130 exists without tag v2.5.2.8"):
            plan.make_plan("2.5.2-8", "refs/heads/DEV", remote({}, {"release/2.5.2.8_20261130": "d" * 40}), [],
                           DAY, BASE, no_parent)

    def test_other_versions_do_not_block(self) -> None:
        state = remote({"v2.5.2.80": "c" * 40}, {"release/2.5.2.80_20261130": "c" * 40, "release/2.5.2.7_x": BASE})
        made = plan.make_plan("2.5.2-8", "refs/heads/DEV", state, [], DAY, BASE, no_parent)
        self.assertIsNone(made.reuse_commit)

    def test_a_tag_on_the_notes_commit_of_this_base_is_reused(self) -> None:
        notes_commit = "e" * 40
        state = remote({"v2.5.2.8": notes_commit}, {"release/2.5.2.8_20261130": notes_commit})
        seen = []

        def parent(tag, commit):
            seen.append((tag, commit))
            return BASE

        made = plan.make_plan("2.5.2-8", "refs/heads/DEV", state, [], DAY, BASE, parent)
        self.assertEqual(made.reuse_commit, notes_commit)
        self.assertEqual(made.branch, "release/2.5.2.8_20261130")
        self.assertEqual(seen, [("v2.5.2.8", notes_commit)])

    def test_a_tag_on_the_base_itself_is_reused(self) -> None:
        state = remote({"v2.5.2.8": BASE}, {"release/2.5.2.8_20261130": BASE})
        made = plan.make_plan("2.5.2-8", "refs/heads/DEV", state, [], DAY, BASE, no_parent)
        self.assertEqual(made.reuse_commit, BASE)

    def test_a_tag_on_another_commit_is_refused_and_never_deleted(self) -> None:
        state = remote({"v2.5.2.8": "f" * 40}, {"release/2.5.2.8_20261130": "f" * 40})
        with self.assertRaises(plan.ReleaseError) as caught:
            plan.make_plan("2.5.2-8", "refs/heads/DEV", state, [], DAY, BASE, lambda tag, commit: "a" * 40)
        message = str(caught.exception)
        self.assertIn("tag v2.5.2.8 already exists on commit ffffffffffff", message)
        self.assertIn("delete tag v2.5.2.8 and its release branch (release/2.5.2.8_20261130) by hand", message)
        self.assertIn("the CI never deletes a tag", message)

    def test_a_reused_tag_needs_its_branch(self) -> None:
        notes_commit = "e" * 40
        for branches in ({}, {"release/2.5.2.8_20261130": "9" * 40},
                         {"release/2.5.2.8_20261130": notes_commit, "release/2.5.2.8_20261201": "9" * 40}):
            with self.subTest(branches=branches), self.assertRaisesRegex(plan.ReleaseError, "by hand"):
                plan.make_plan("2.5.2-8", "refs/heads/DEV", remote({"v2.5.2.8": notes_commit}, branches), [],
                               DAY, BASE, lambda tag, commit: BASE)

    def test_a_tag_never_published_is_not_the_previous_release(self) -> None:
        tags = {t: "c" * 40 for t in ("v2.5.2.7", "v2.5.2.8")}
        made = plan.make_plan("2.5.2-9", "refs/heads/DEV", remote(tags, {"DEV": BASE}), [], DAY, BASE, no_parent)
        self.assertIsNone(made.previous_tag)

    def test_the_refusal_does_not_advise_leaving_a_tag_as_the_next_base(self) -> None:
        state = remote({"v2.5.2.8": "f" * 40}, {"release/2.5.2.8_20261130": "f" * 40})
        with self.assertRaises(plan.ReleaseError) as caught:
            plan.make_plan("2.5.2-8", "refs/heads/DEV", state, [], DAY, BASE, lambda tag, commit: "a" * 40)
        self.assertNotIn("or bump patch_version", str(caught.exception))
        self.assertIn("never published", str(caught.exception))

    def test_published_tags_skip_drafts_and_prereleases(self) -> None:
        fake = FakeReleases(["v2.5.2.7"])
        self.assertEqual(release.published_tags("o/r", fake), ["v2.5.2.7"])
        self.assertIn("select((.draft or .prerelease) | not)", fake.calls[0][4])

    def test_previous_release_ignores_old_and_newer_tags(self) -> None:
        self.assertIsNone(plan.previous_release(["v3.0", "v4.0", "v2.5.2.8", "2.5.2.7"], "2.5.2.8"))
        self.assertEqual(plan.previous_release(["v2.5.2.10", "v2.5.2.9", "v2.4.9.20"], "2.5.2.11"), "v2.5.2.10")

    def test_parse_ls_remote_peels_annotated_tags(self) -> None:
        output = ("a\trefs/heads/DEV\nb\trefs/heads/release/2.5.2.8_20261202\nc\trefs/tags/v2.5.2.7\n"
                  "d\trefs/tags/v2.5.2.7^{}\ne\trefs/pull/3/head\nf\trefs/tags/light\ngarbage\n")
        state = plan.parse_ls_remote(output)
        self.assertEqual(dict(state.tags), {"v2.5.2.7": "d", "light": "f"})
        self.assertEqual(dict(state.branches), {"DEV": "a", "release/2.5.2.8_20261202": "b"})


class NotesTests(unittest.TestCase):
    def test_parse_drops_rules_and_slot_markers_and_joins_lines(self) -> None:
        entries = notes.parse(OLD)
        self.assertEqual([(e.area, e.text) for e in entries], [
            ("repo", "Add the foundation. Pull request: #86."),
            ("GUI", "Show the version as `2.5.2-8` in the About dialog. Pull request: #93."),
        ])

    def test_only_entries_added_since_the_previous_release(self) -> None:
        texts = [e.text for e in notes.new_entries(NEW, OLD)]
        self.assertEqual(len(texts), 3)
        self.assertTrue(texts[0].startswith("Add the Cosmyx build workflow with DEV"))
        self.assertNotIn("Add the foundation. Pull request: #86.", texts)

    def test_without_a_previous_release_every_entry_is_listed(self) -> None:
        self.assertEqual(len(notes.new_entries(NEW, None)), 5)

    def test_a_rewritten_entry_comes_back(self) -> None:
        rewritten = OLD.replace("Pull request: #86.", "Pull request: #86, amended.")
        self.assertEqual([e.text for e in notes.new_entries(rewritten, OLD)],
                         ["Add the foundation. Pull request: #86, amended."])

    def test_render_puts_breaking_first_and_groups_by_area(self) -> None:
        text = notes.render("2.5.2-8", "2.5.2", notes.new_entries(NEW, OLD), "v2.5.2.7")
        lines = text.splitlines()
        self.assertEqual(lines[0], "# CosmoSlice 2.5.2-8")
        self.assertEqual(lines[2], "Based on OrcaSlicer 2.5.2. Changes since v2.5.2.7.")
        breaking = text.index("## Breaking changes, removals and migrations")
        self.assertLess(breaking, text.index("## Build and release"))
        self.assertIn("- Application: Check for updates on the Cosmyx releases. **Removed:**", text)
        self.assertNotIn("## Application", text)
        self.assertEqual(text.count("Check for updates on the Cosmyx releases"), 1)
        self.assertNotIn("cosmyx-slot", text)
        self.assertNotIn("Every change records one line", text)
        self.assertTrue(text.endswith("\n") and not text.endswith("\n\n"))

    def test_render_without_entries(self) -> None:
        text = notes.render("2.5.2-8", "2.5.2", [], None)
        self.assertEqual(text.splitlines()[2],
                         "Based on OrcaSlicer 2.5.2. First Cosmyx release: every change of the fork.")
        self.assertIn("No change recorded", text)

    def test_crlf_changelog_parses_like_lf(self) -> None:
        self.assertEqual(notes.parse(NEW.replace("\n", "\r\n")), notes.parse(NEW))

    def test_unknown_area_keeps_its_name(self) -> None:
        text = notes.render("2.5.2-8", "2.5.2", [notes.Entry("tools", "A thing.")], None)
        self.assertIn("## tools\n\n- A thing.", text)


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
        (self.root / "CHANGELOG.md").write_bytes(OLD.encode("utf-8"))
        self.git(self.root, "add", "-A")
        self.git(self.root, "commit", "-q", "-m", "old")
        self.git(self.root, "tag", "-a", "v2.5.2.8", "-m", "CosmoSlice 2.5.2-8")
        self.git(self.root, "remote", "add", "origin", str(self.remote))
        self.git(self.root, "push", "-q", "origin", "integration/v2.5.2", "v2.5.2.8")
        self.git(self.root, "tag", "-d", "v2.5.2.8")  # the CI checkout has no tags: the CLI fetches what it needs
        self.set_display("2.5.2-9")
        (self.root / "CHANGELOG.md").write_bytes(NEW.encode("utf-8"))
        self.git(self.root, "commit", "-q", "-am", "new")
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

    def run_cli(self, *args: str, root: Path | None = None, published=()) -> tuple[int, str, dict]:
        output = Path(self.tmp.name) / "github_output"
        output.write_text("", encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            code = release.main(["--root", str(root or self.root), "plan", "--ref", "refs/heads/integration/v2.5.2",
                                 "--github-output", str(output), *args], gh_run=FakeReleases(published))
        values = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines())
        return code, out.getvalue(), values

    def test_dry_run_plans_and_pushes_nothing(self) -> None:
        before = self.remote_refs()
        # v2.5.2.8 is a published release (the notes start there), not only a tag.
        code, text, values = self.run_cli("--date", "20261202", published=["v2.5.2.8"])
        self.assertEqual(code, 0, text)
        self.assertIn("Release 2.5.2-9: tag v2.5.2.9, branch release/2.5.2.9_20261202, from integration/v2.5.2",
                      text)
        self.assertIn("Changes since v2.5.2.8.", text)
        self.assertIn("Add the Cosmyx build workflow with DEV and RELEASE modes.", text)
        self.assertNotIn("Add the foundation.", text)
        self.assertIn("Dry run: no branch or tag pushed", text)
        self.assertFalse((self.root / "cosmyx-src").exists())
        self.assertEqual(self.remote_refs(), before)
        self.assertEqual(values, {
            "display": "2.5.2-9", "version": "2.5.2.9", "tag": "v2.5.2.9", "branch": "release/2.5.2.9_20261202",
            "base": "integration/v2.5.2", "notes": "cosmyx-src/release-notes/v2.5.2.9.md", "previous": "v2.5.2.8",
            "ref": self.base_sha, "reused": "false"})

    def test_write_creates_the_notes_file_in_lf_and_pushes_nothing(self) -> None:
        before = self.remote_refs()
        code, text, _ = self.run_cli("--date", "20261202", "--write")
        self.assertEqual(code, 0, text)
        data = (self.root / "cosmyx-src" / "release-notes" / "v2.5.2.9.md").read_bytes()
        self.assertNotIn(b"\r\n", data)
        self.assertTrue(data.decode("utf-8").startswith("# CosmoSlice 2.5.2-9\n\nBased on OrcaSlicer 2.5.2."))
        self.assertEqual(self.remote_refs(), before)

    def test_push_creates_branch_and_annotated_tag_on_the_notes_commit(self) -> None:
        code, text, values = self.run_cli("--date", "20261202", "--push")
        self.assertEqual(code, 0, text)
        refs = self.remote_refs()
        commit = refs["refs/heads/release/2.5.2.9_20261202"]
        self.assertEqual(refs["refs/tags/v2.5.2.9^{}"], commit)
        self.assertNotEqual(refs["refs/tags/v2.5.2.9"], commit)  # annotated
        self.assertEqual(values["ref"], commit)
        self.assertEqual(self.git(self.remote, "rev-parse", f"{commit}^1").strip(), self.base_sha)
        files = self.git(self.remote, "diff", "--name-only", self.base_sha, commit).split()
        self.assertEqual(files, ["cosmyx-src/release-notes/v2.5.2.9.md"])
        message = self.git(self.remote, "log", "-1", "--format=%B", commit)
        self.assertIn("docs(release): add the release notes of CosmoSlice 2.5.2-9", message)
        self.assertNotIn("Co-Authored-By", message)
        self.assertEqual(refs["refs/heads/integration/v2.5.2"], self.base_sha)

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
        code, text, first = self.run_cli("--date", "20261202", "--push")
        self.assertEqual(code, 0, text)
        before = self.remote_refs()
        other = self.clone()
        code, text, again = self.run_cli("--date", "20261205", "--push", root=other)
        self.assertEqual(code, 0, text)
        self.assertEqual(again["ref"], first["ref"])
        self.assertEqual(again["branch"], "release/2.5.2.9_20261202")
        self.assertEqual(again["reused"], "true")
        self.assertEqual(self.remote_refs(), before)
        self.assertIn("Reused tag `v2.5.2.9`", text)
        written = (other / "cosmyx-src" / "release-notes" / "v2.5.2.9.md").read_text(encoding="utf-8")
        committed = self.git(self.remote, "show", f"{first['ref']}:cosmyx-src/release-notes/v2.5.2.9.md")
        self.assertEqual(written, committed)

    def test_a_re_dispatch_on_a_moved_base_is_refused(self) -> None:
        code, text, _ = self.run_cli("--date", "20261202", "--push")
        self.assertEqual(code, 0, text)
        (self.root / "README").write_text("moved\n", encoding="utf-8")
        self.git(self.root, "switch", "-q", "integration/v2.5.2")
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
            code, text, _ = self.run_cli("--date", "20261202", "--push")
        self.assertEqual(code, 1)
        self.assertIn("branding check fails on the release ref", text)
        self.assertIn("ref refs/heads/release/2.5.2.9_20261202", text)
        self.assertIn("No branch or tag was pushed", text)
        self.assertEqual(self.remote_refs(), before)
        self.assertIn("### Release refused", summary.read_text(encoding="utf-8"))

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

if __name__ == "__main__":
    unittest.main()
