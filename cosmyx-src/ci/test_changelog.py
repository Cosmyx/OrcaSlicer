"""Tests for changelog.py, on throwaway git repositories built per test."""
import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import changelog  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"

VERSION_INC = 'set(SoftFever_VERSION "2.5.3")\n'
STANDARD = ("Each version lists what breaks, what is new and what is fixed. A breaking change always says what you "
            "have to do.\nEach version names the CosmoSlice release it ships in.\n")


def feature_file(feature, pr, blocks, name=None, maintainers=False):
    """A feature changelog; blocks is a list of (version, date, target or None, {group: [bullet, ...]})."""
    out = [f"# {name or feature.title()} changelog", "",
           f"Feature `{feature}`, pull request [#{pr}](https://github.com/Cosmyx/OrcaSlicer/pull/{pr}).", ""]
    if maintainers:
        out += [changelog.MAINTAINERS_ONLY, ""]
    out += [STANDARD]
    for version, date, target, groups in blocks:
        head = "v" + version.replace(".", "-")
        out += [f"## {version} - {date} {{#{head}}}", ""]
        if target:
            out += [f"For CosmoSlice {target}.", ""]
        for group, bullets in groups.items():
            out += [f"### {group} {{#{head}-{group.lower()}}}", ""]
            out += [line for bullet in bullets for line in changelog.wrap(bullet)]
            out += [""]
    return "\n".join(out).rstrip("\n") + "\n"


class Repo:
    def __init__(self, root):
        self.root = root
        self.git("init", "-q")
        self.git("config", "user.email", "test@invalid")
        self.git("config", "user.name", "test")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "tag.gpgsign", "false")
        self.write("version.inc", VERSION_INC)
        self.write("cosmyx-src/version/patch.txt", "8\n")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def feature(self, feature, pr, blocks, **kw):
        self.write(f"cosmyx-src/{feature}/CHANGELOG.md", feature_file(feature, pr, blocks, **kw))

    def commit(self, *tags):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "test")
        for tag in tags:
            self.git("tag", tag)

    def run(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = changelog.main(["--root", str(self.root), *args])
            except SystemExit as exit_:
                code = exit_.code
        return code, out.getvalue(), err.getvalue()

    def assemble(self, *args):
        code, out, err = self.run("assemble", *args)
        assert code == 0, err
        return out

    def errors(self, *args):
        code, _, err = self.run("check", *args)
        return code, err


class RepoTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Repo(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    def assert_error(self, fragment, *args):
        code, err = self.repo.errors(*args)
        self.assertEqual(code, 1, err)
        self.assertIn(fragment, err)
        return err


class FirstSentenceTest(unittest.TestCase):
    def test_cuts_at_the_first_sentence_end(self):
        self.assertEqual(changelog.first_sentence("One thing. Two things."), "One thing.")

    def test_abbreviations_and_version_numbers_do_not_cut(self):
        text = "Update to 2.5.3, e.g. the Nova and i.e. its nozzle. Then more."
        self.assertEqual(changelog.first_sentence(text), "Update to 2.5.3, e.g. the Nova and i.e. its nozzle.")

    def test_a_version_at_the_sentence_end_cuts(self):
        self.assertEqual(changelog.first_sentence("Based on 2.5.3. Details follow."), "Based on 2.5.3.")

    def test_code_spans_links_and_lowercase_followers_do_not_cut(self):
        text = "Run `a. B` and [see. This](x.y) then. done. Next one."
        self.assertEqual(changelog.first_sentence(text), "Run `a. B` and [see. This](x.y) then. done.")

    def test_a_single_sentence_is_kept_whole(self):
        self.assertEqual(changelog.first_sentence("No full stop at all"), "No full stop at all")


class WrapTest(unittest.TestCase):
    def test_wraps_at_120_with_a_two_space_indent(self):
        lines = changelog.wrap(" ".join(["word"] * 60))
        self.assertTrue(all(len(line) <= 120 for line in lines))
        self.assertTrue(lines[0].startswith("- word"))
        self.assertTrue(all(line.startswith("  word") for line in lines[1:]))
        self.assertEqual(" ".join(line[2:] for line in lines), " ".join(["word"] * 60))

    def test_a_long_word_stays_whole(self):
        word = "x" * 130
        self.assertEqual(changelog.wrap(f"a {word} b"), ["- a", f"  {word}", "  b"])


class AssembleTest(RepoTest):
    def test_open_version_from_the_blocks_that_target_it_sorted_by_pull_request(self):
        r = self.repo
        r.feature("zeta", 150, [("1.0.0", "2026-12-15", "2.5.3-8",
                                 {"New": ["Zeta first. Zeta details.", "Zeta second."],
                                  "Fixed": ["Zeta fix, e.g. this one. More."]})])
        r.feature("alpha", 160, [("1.0.0", "2026-12-15", "2.5.3-8", {"Breaking": ["Alpha breaks: do this."],
                                                                      "New": ["Alpha new."]})])
        r.feature("profiles", 149, [("02.00.00.08", "2026-12-15", "2.5.3-8", {"Fixed": ["Bundle fix."]}),
                                    ("02.00.00.07", "2026-12-14", None, {"New": ["Old one."]})])
        r.commit()
        out = r.assemble()
        expected = changelog.GLOBAL_PREAMBLE + "\n\n" + "\n".join([
            "## 2.5.3-8 - Unreleased {#v2-5-3-8}",
            "",
            "Based on OrcaSlicer 2.5.3.",
            "",
            "### Breaking {#v2-5-3-8-breaking}",
            "",
            "- Alpha breaks: do this. ([#160](https://github.com/Cosmyx/OrcaSlicer/pull/160), alpha 1.0.0)",
            "",
            "### New {#v2-5-3-8-new}",
            "",
            "- Zeta first. ([#150](https://github.com/Cosmyx/OrcaSlicer/pull/150), zeta 1.0.0)",
            "- Zeta second. ([#150](https://github.com/Cosmyx/OrcaSlicer/pull/150), zeta 1.0.0)",
            "- Alpha new. ([#160](https://github.com/Cosmyx/OrcaSlicer/pull/160), alpha 1.0.0)",
            "",
            "### Fixed {#v2-5-3-8-fixed}",
            "",
            "- Bundle fix. ([#149](https://github.com/Cosmyx/OrcaSlicer/pull/149), profiles 02.00.00.08)",
            "- Zeta fix, e.g. this one. ([#150](https://github.com/Cosmyx/OrcaSlicer/pull/150), zeta 1.0.0)",
        ]) + "\n"
        self.assertEqual(out, expected)

    def test_a_feature_with_no_block_for_the_open_version_is_absent(self):
        r = self.repo
        r.feature("old", 100, [("1.0.0", "2026-01-01", "2.5.2-8", {"New": ["Old thing."]})])
        r.feature("cur", 101, [("1.0.0", "2026-12-15", "2.5.3-8", {"New": ["Current thing."]})])
        r.commit()
        out = r.assemble()
        self.assertNotIn("Old thing", out)
        self.assertNotIn("### Fixed", out)
        self.assertIn("Current thing.", out)

    def test_breaking_bullets_are_copied_whole_new_and_fixed_by_first_sentence(self):
        r = self.repo
        what = " ".join(["Then you do this."] * 8)
        r.feature("cur", 101, [("2.0.0", "2026-12-15", "2.5.3-8",
                                {"Breaking": ["The old menu is gone. " + what],
                                 "New": ["New thing. New details."], "Fixed": ["Fix. Fix details."]})])
        r.commit()
        out = r.assemble()
        lines = out.splitlines()
        start, end = lines.index("### Breaking {#v2-5-3-8-breaking}"), lines.index("### New {#v2-5-3-8-new}")
        breaking = lines[start + 2:end - 1]
        suffix = "([#101](https://github.com/Cosmyx/OrcaSlicer/pull/101), cur 2.0.0)"
        self.assertEqual(" ".join(line.strip() for line in breaking)[2:], f"The old menu is gone. {what} {suffix}")
        self.assertTrue(len(breaking) > 1 and all(len(line) <= 120 for line in breaking))
        self.assertNotIn("New details", out)
        self.assertNotIn("Fix details", out)

    def test_a_maintainers_only_feature_is_left_out(self):
        r = self.repo
        r.feature("ci", 147, [("1.0.0", "2026-12-15", "2.5.3-8", {"Breaking": ["CI breaks."],
                                                                   "New": ["CI thing."]})], maintainers=True)
        r.feature("cur", 101, [("1.0.0", "2026-12-15", "2.5.3-8", {"New": ["Current thing."]})])
        r.commit()
        out = r.assemble()
        self.assertNotIn("CI", out.split(changelog.GLOBAL_PREAMBLE)[1])
        self.assertNotIn("### Breaking", out)
        self.assertIn("Current thing.", out)

    def test_long_lines_are_wrapped(self):
        r = self.repo
        r.feature("cur", 101, [("1.0.0", "2026-12-15", "2.5.3-8", {"New": [" ".join(["word"] * 40) + "."]})])
        r.commit()
        lines = r.assemble().splitlines()
        self.assertTrue(all(len(line) <= 120 for line in lines))
        self.assertTrue(any(line.startswith("  word") for line in lines))

    def test_released_sections_are_copied_verbatim_and_a_dropped_feature_stays(self):
        r = self.repo
        r.feature("temp", 166, [("1.0.0", "2026-12-15", "2.5.3-8", {"New": ["Temporary thing."]})])
        r.feature("cur", 101, [("1.0.0", "2026-12-15", "2.5.3-8", {"New": ["Current thing."]})])
        r.commit()
        released = r.assemble("--release-date", "2026-12-20")
        self.assertIn("## 2.5.3-8 - 2026-12-20 {#v2-5-3-8}", released)
        # The release commit edits its section by hand to prove the copy is verbatim.
        released = released.replace("Temporary thing.", "Temporary thing, as released.")
        r.write("cosmyx-src/CHANGELOG.md", released)
        r.commit("v2.5.3-8", "temp/v1.0.0", "cur/v1.0.0")
        # Next version: temp is dropped, cur gets a new version.
        r.write("cosmyx-src/version/patch.txt", "9\n")
        (r.root / "cosmyx-src" / "temp" / "CHANGELOG.md").unlink()
        text = (r.root / "cosmyx-src" / "cur" / "CHANGELOG.md").read_text(encoding="utf-8")
        head = feature_file("cur", 101, [("1.1.0", "2026-12-21", "2.5.3-9", {"New": ["Next thing."]})])
        block = head[head.index("## 1.1.0"):]
        text = text.replace("## 1.0.0", block + "\n## 1.0.0")
        r.write("cosmyx-src/cur/CHANGELOG.md", text)
        r.commit()
        out = r.assemble()
        self.assertIn("## 2.5.3-9 - Unreleased {#v2-5-3-9}", out)
        self.assertIn("Next thing.", out)
        self.assertIn("Temporary thing, as released.", out)
        self.assertLess(out.index("## 2.5.3-9"), out.index("## 2.5.3-8"))
        r.write("cosmyx-src/CHANGELOG.md", out)
        self.assertEqual(r.errors(), (0, ""))

    def test_an_orca_tag_without_the_file_is_ignored(self):
        r = self.repo
        r.feature("cur", 101, [("1.0.0", "2026-12-15", "2.5.3-8", {"New": ["Current thing."]})])
        r.commit("v2.5.3")
        # A pre-contract global file with the same title is not copied either.
        r.write("cosmyx-src/CHANGELOG.md", "# CosmoSlice changelog\n\n## 2.5.2-8 - 2026-12-06 {#v2-5-2-8}\n\n- Old.\n")
        r.commit("v2.5.2-8")
        (r.root / "cosmyx-src" / "CHANGELOG.md").unlink()
        self.assertEqual(r.assemble().count("\n## "), 1)

    def test_write_creates_the_file_and_assemble_needs_the_patch(self):
        r = self.repo
        r.feature("cur", 101, [("1.0.0", "2026-12-15", "2.5.3-8", {"New": ["Current thing."]})])
        r.commit()
        self.assertEqual(r.run("assemble", "--write")[0], 0)
        self.assertTrue((r.root / "cosmyx-src" / "CHANGELOG.md").read_text(encoding="utf-8").startswith(
            "# CosmoSlice changelog\n"))
        (r.root / "cosmyx-src" / "version" / "patch.txt").unlink()
        code, _, err = r.run("assemble")
        self.assertEqual(code, 2)
        self.assertIn("--app-version", err)
        self.assertEqual(r.run("assemble", "--app-version", "2.5.3-8")[0], 0)

    def test_app_version_of_a_version_inc_line(self):
        (self.repo.root / "cosmyx-src" / "version" / "patch.txt").unlink()
        for text, expected in (("2.5.3-8", ("2.5.3-8", True)), ("2.5.3-8+dev", ("2.5.3-8", True)),
                               ("2.5.3", ("2.5.3", False)), ("2.5.3-dev", ("2.5.3", False)),
                               ("2.5.3-2b", ("2.5.3", False))):
            with self.subTest(text=text):
                self.repo.write("version.inc", f'set(SoftFever_VERSION "{text}")\n')
                self.assertEqual(changelog.app_version(self.repo.root), expected)
        # The build step leaves a comment after the version.
        self.repo.write("version.inc", 'set(SoftFever_VERSION "2.5.3-8") # Cosmyx: CosmoSlice version (Orca 2.5.3)\n')
        self.assertEqual(changelog.app_version(self.repo.root), ("2.5.3-8", True))

    def test_patch_numbers_are_ordered_by_value(self):
        self.assertGreater(changelog.version_key("2.5.3-10"), changelog.version_key("2.5.3-9"))
        self.assertGreater(changelog.version_key("2.5.4-1"), changelog.version_key("2.5.3-10"))

    def test_the_four_number_form_is_refused(self):
        code, _, err = self.repo.run("assemble", "--app-version", "2.5.3.8")
        self.assertEqual(code, 2)
        self.assertIn("is not A.B.C-D", err)

    def test_the_built_version_inc_is_read_as_is(self):
        r = self.repo
        r.write("version.inc", 'set(SoftFever_VERSION "2.5.3-7")\n')
        r.feature("cur", 101, [("1.0.0", "2026-12-15", "2.5.3-7", {"New": ["Current thing."]})])
        r.commit()
        self.assertIn("## 2.5.3-7 - Unreleased", r.assemble())


class CheckTest(RepoTest):
    def good(self):
        self.repo.feature("cur", 101, [("1.0.0", "2026-12-15", "2.5.3-8", {"New": ["Current thing."]})])

    def test_a_valid_tree_passes(self):
        self.good()
        self.repo.commit()
        self.assertEqual(self.repo.errors()[0], 0)

    def test_structure_errors(self):
        r = self.repo
        good = feature_file("cur", 101, [("1.0.0", "2026-12-15", "2.5.3-8", {"New": ["Thing."]})])
        cases = {
            "the first line must be": good.replace("# Cur changelog", "# Cur"),
            "expected the line `Feature": good.replace("Feature `cur`", "Feat `cur`"),
            "but the folder is `cur`": good.replace("Feature `cur`", "Feature `other`"),
            "the pull request link must be": good.replace("pull/101)", "pull/102)"),
            "is not a semver version": good.replace("## 1.0.0", "## 1.0"),
            "is not a date": good.replace("2026-12-15", "2026-13-45"),
            "the anchor of 1.0.0 must be": good.replace("{#v1-0-0}", "{#v1-0}"),
            "the anchor of this group must be": good.replace("{#v1-0-0-new}", "{#v1-0-0-fixed}"),
            "a group heading reads": good.replace("### New", "### Added"),
            "has no Breaking, New or Fixed group": good.replace("### New {#v1-0-0-new}\n\n- Thing.\n", ""),
            "group of 1.0.0 is empty": good.replace("- Thing.\n", ""),
            "a group holds only": good.replace("- Thing.", "- Thing.\nloose text"),
            "a bullet outside": good.replace("For CosmoSlice 2.5.3-8.", "For CosmoSlice 2.5.3-8.\n\n- stray"),
            "is not a CosmoSlice version": good.replace("For CosmoSlice 2.5.3-8.", "For CosmoSlice 2.5.3."),
            "only `## <version>` and `### <group>`": good.replace("## 1.0.0", "#### x\n\n## 1.0.0"),
            "a version heading reads": good.replace("## 1.0.0 - 2026-12-15", "## 1.0.0 2026-12-15"),
            "line longer than 120": good.replace("- Thing.", "- " + "w " * 70),
            "must end with a newline": good.rstrip("\n"),
            "no `## <version>": good[:good.index("## 1.0.0")],
            "needs a `For CosmoSlice": good.replace("For CosmoSlice 2.5.3-8.\n", ""),
        }
        for fragment, text in cases.items():
            with self.subTest(fragment):
                r.write("cosmyx-src/cur/CHANGELOG.md", text)
                self.assert_error(fragment)

    def test_a_maintainers_only_feature_is_still_checked(self):
        r = self.repo
        r.feature("ci", 147, [("1.0.0", "2026-12-15", "2.5.3-9", {"New": ["CI thing."]})], maintainers=True)
        self.assert_error("targets 2.5.3-9, but the app version is 2.5.3-8")
        r.feature("ci", 147, [("1.0.0", "2026-12-15", "2.5.3-8", {"New": ["CI thing."]})], maintainers=True)
        self.assertEqual(r.errors(), (0, ""))
        r.write("cosmyx-src/ci/CHANGELOG.md", feature_file("ci", 147, [
            ("1.0.0", "2026-12-15", "2.5.3-8", {"New": ["CI thing."]})]) + "\n" + changelog.MAINTAINERS_ONLY + "\n")
        self.assert_error("the maintainers-only line belongs in the preamble")

    def test_group_order_and_duplicates(self):
        r = self.repo
        r.feature("cur", 101, [("1.0.0", "2026-12-15", "2.5.3-8", {"Fixed": ["F."], "New": ["N."]})])
        self.assert_error("the New group must come before Fixed")
        text = feature_file("cur", 101, [("1.0.0", "2026-12-15", "2.5.3-8", {"New": ["N."]})])
        r.write("cosmyx-src/cur/CHANGELOG.md", text + "\n### New {#v1-0-0-new}\n\n- Again.\n")
        self.assert_error("a second New group")

    def test_profiles_use_the_bundle_version(self):
        r = self.repo
        r.feature("profiles", 149, [("1.0.0", "2026-12-15", "2.5.3-8", {"New": ["N."]})])
        self.assert_error("is not a bundle version")
        r.feature("profiles", 149, [("02.00.00.08", "2026-12-15", "2.5.3-8", {"New": ["N."]}),
                                    ("02.00.00.07", "2026-12-14", None, {"New": ["Old."]})])
        self.assertEqual(r.errors()[0], 0)

    def test_versions_newest_first(self):
        self.repo.feature("cur", 101, [("1.0.0", "2026-12-15", "2.5.3-8", {"New": ["A."]}),
                                       ("1.1.0", "2026-12-14", "2.5.3-8", {"New": ["B."]})])
        self.assert_error("1.1.0 must be older than 1.0.0 above it")

    def test_targets_never_go_back_up_the_file(self):
        r = self.repo
        r.feature("cur", 101, [("1.1.0", "2026-12-15", "2.5.3-8", {"New": ["A."]}),
                               ("1.0.0", "2026-12-14", "2.5.3-9", {"New": ["B."]})])
        r.commit("cur/v1.0.0")
        self.assert_error("1.0.0 targets 2.5.3-9, newer than the 2.5.3-8 of 1.1.0 above it")

    def test_at_most_one_open_version_the_newest_targeting_the_app_version(self):
        r = self.repo
        r.feature("cur", 101, [("1.1.0", "2026-12-15", "2.5.3-8", {"New": ["A."]}),
                               ("1.0.0", "2026-12-14", "2.5.3-8", {"New": ["B."]})])
        self.assert_error("1.0.0 has no tag cur/v1.0.0: at most one open version")
        r.feature("cur", 101, [("1.1.0", "2026-12-15", "2.5.3-9", {"New": ["A."]})])
        self.assert_error("targets 2.5.3-9, but the app version is 2.5.3-8")
        r.feature("cur", 101, [("1.1.0", "2026-12-15", "2.5.3-9", {"New": ["A."]}),
                               ("1.0.0", "2026-12-14", "2.5.3-8", {"New": ["B."]})])
        r.commit("cur/v1.1.0")
        self.assert_error("the open version 1.0.0 must be the newest one")

    def test_a_feature_branch_without_patch_compares_the_orca_version(self):
        r = self.repo
        (r.root / "cosmyx-src" / "version" / "patch.txt").unlink()
        self.good()
        r.commit()
        self.assertEqual(r.errors()[0], 0)
        r.write("version.inc", 'set(SoftFever_VERSION "2.6.0")\n')
        self.assert_error("but version.inc is OrcaSlicer 2.6.0")

    def test_history_versions_are_exempt_but_stay_below(self):
        r = self.repo
        r.feature("cur", 101, [("2.0.0", "2026-12-15", "2.5.3-8", {"New": ["A."]}),
                               ("1.0.0", "2025-01-01", "2.5.2-8", {"New": ["B."]}),
                               ("0.9.0", "2024-01-01", None, {"New": ["C."]})])
        r.commit()
        self.assertEqual(r.errors()[0], 0)
        r.feature("cur", 101, [("2.0.0", "2026-12-15", "2.5.3-8", {"New": ["A."]}),
                               ("1.0.0", "2025-01-01", None, {"New": ["B."]}),
                               ("0.9.0", "2024-01-01", "2.5.3-8", {"New": ["C."]})])
        self.assert_error("0.9.0 is below the history version 1.0.0")

    def test_a_tagged_version_is_frozen(self):
        r = self.repo
        self.good()
        r.commit("cur/v1.0.0")
        self.assertEqual(r.errors()[0], 0)
        r.feature("cur", 101, [("1.0.0", "2026-12-15", "2.5.3-8", {"New": ["Changed thing."]})])
        self.assert_error("1.0.0 is tagged cur/v1.0.0 and frozen, but it differs")

    def test_a_tag_whose_file_lacks_the_section(self):
        r = self.repo
        r.feature("cur", 101, [("0.1.0", "2026-12-01", "2.5.3-8", {"New": ["Older."]})])
        r.commit("cur/v1.0.0")
        self.good()
        self.assert_error("the tagged file has no such section")

    def test_the_global_file_must_equal_the_assembled_one(self):
        r = self.repo
        self.good()
        r.commit()
        r.run("assemble", "--write")
        self.assertEqual(r.errors()[0], 0)
        path = r.root / "cosmyx-src" / "CHANGELOG.md"
        path.write_text(path.read_text(encoding="utf-8").replace("Current", "Edited"), encoding="utf-8")
        self.assert_error("cosmyx-src/CHANGELOG.md:15: differs from the assembled changelog")

    def test_the_release_date_written_by_the_release_flow_is_kept(self):
        r = self.repo
        self.good()
        r.commit()
        r.run("assemble", "--write", "--release-date", "2026-12-20")
        self.assertEqual(r.errors()[0], 0)
        self.assertIn("## 2.5.3-8 - 2026-12-20", r.assemble())

    def test_a_released_section_edited_later_is_reported(self):
        r = self.repo
        self.good()
        r.commit()
        r.run("assemble", "--write")
        r.commit("v2.5.3-8", "cur/v1.0.0")
        r.write("cosmyx-src/version/patch.txt", "9\n")
        path = r.root / "cosmyx-src" / "CHANGELOG.md"
        path.write_text(path.read_text(encoding="utf-8").replace("Current", "Edited"), encoding="utf-8")
        self.assert_error("the released section 2.5.3-8 differs from tag v2.5.3-8")

    def test_the_global_file_without_patch_cannot_be_compared(self):
        r = self.repo
        self.good()
        r.commit()
        r.run("assemble", "--write")
        (r.root / "cosmyx-src" / "version" / "patch.txt").unlink()
        self.assert_error("cannot assemble")

    def test_usage_errors_exit_2(self):
        self.assertEqual(self.repo.run("check", "--app-version", "2.5")[0], 2)
        self.assertEqual(self.repo.run("nothing")[0], 2)
        (self.repo.root / "version.inc").unlink()
        self.assertEqual(self.repo.run("check")[0], 2)


class TagsTest(RepoTest):
    def test_lists_one_tag_per_feature_targeting_the_version(self):
        r = self.repo
        r.feature("cur", 101, [("1.1.0", "2026-12-15", "2.5.3-9", {"New": ["A."]}),
                               ("1.0.0", "2026-12-14", "2.5.3-8", {"New": ["B."]})])
        r.feature("profiles", 149, [("02.00.00.08", "2026-12-15", "2.5.3-8", {"Fixed": ["F."]})])
        r.feature("later", 170, [("1.0.0", "2026-12-15", "2.5.3-9", {"New": ["L."]})])
        r.feature("ci", 147, [("1.0.0", "2026-12-15", "2.5.3-8", {"New": ["C."]})], maintainers=True)
        code, out, _ = r.run("tags", "--version", "2.5.3-8")
        self.assertEqual((code, out.split()), (0, ["ci/v1.0.0", "cur/v1.0.0", "profiles/v02.00.00.08"]))
        self.assertEqual(r.run("tags", "--version", "2.5")[0], 2)
        self.assertNotEqual(r.run("tags")[0], 0)


class RepositoryChangelogTest(unittest.TestCase):
    def test_this_feature_changelog_is_valid(self):
        log = changelog.parse((ROOT / "cosmyx-src" / "ci" / "CHANGELOG.md").read_text(encoding="utf-8"),
                              "cosmyx-src/ci/CHANGELOG.md", "ci")
        self.assertEqual(log.errors, [])
        self.assertTrue(log.maintainers_only)
        self.assertEqual((log.pr, [b.version for b in log.blocks], log.blocks[0].target), (147, ["1.0.0"], "2.5.3-8"))


def load(path):
    # PyYAML reads the `on:` key as True.
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["on"] = data.pop(True, data.get("on"))
    return data


class ChangelogArtifactsWorkflowTest(unittest.TestCase):
    """Pins the changelog artifacts of "Build all": a two-line job in build_all.yml calling cosmyx-changelogs.yml,
    which never fails the build."""

    def setUp(self):
        self.workflow = load(WORKFLOWS / "cosmyx-changelogs.yml")
        self.steps = self.workflow["jobs"]["changelogs"]["steps"]

    def test_build_all_calls_the_reusable_workflow_with_nothing_else(self):
        job = load(WORKFLOWS / "build_all.yml")["jobs"]["cosmyx_changelogs"]
        self.assertEqual(job, {"uses": "./.github/workflows/cosmyx-changelogs.yml"})
        text = (WORKFLOWS / "build_all.yml").read_text(encoding="utf-8")
        self.assertIn("  cosmyx_changelogs: # Cosmyx", text)

    def test_it_is_reusable_read_only_and_never_fails(self):
        self.assertEqual(self.workflow["on"], {"workflow_call": None})
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        self.assertIs(self.workflow["jobs"]["changelogs"]["continue-on-error"], True)
        for step in self.steps:
            with self.subTest(step=step.get("name", step.get("uses"))):
                self.assertIs(step.get("continue-on-error"), True)

    def test_it_checks_out_the_tags_for_the_released_sections(self):
        checkout = self.steps[0]
        self.assertTrue(checkout["uses"].startswith("actions/checkout@"))
        self.assertEqual((checkout["with"]["fetch-depth"], checkout["with"]["fetch-tags"]), (0, True))

    def test_it_uploads_both_changelogs_only_when_present(self):
        script = self.steps[1]["run"]
        self.assertIn("python3 cosmyx-src/ci/changelog.py assemble >", script)
        self.assertIn("[ -f cosmyx-src/profiles/CHANGELOG.md ]", script)
        self.assertEqual(script.count("::notice::"), 2)
        uploads = {s["with"]["name"]: s for s in self.steps if str(s.get("uses", "")).startswith(
            "actions/upload-artifact@")}
        self.assertEqual(set(uploads), {"cosmoslice-changelog", "cosmyx-profiles-changelog"})
        self.assertEqual(uploads["cosmoslice-changelog"]["if"], "${{ steps.assemble.outputs.assembled == 'true' }}")
        self.assertEqual(uploads["cosmyx-profiles-changelog"]["if"], "${{ steps.assemble.outputs.profiles == 'true' }}")
        self.assertEqual(uploads["cosmyx-profiles-changelog"]["with"]["path"], "cosmyx-src/profiles/CHANGELOG.md")


if __name__ == "__main__":
    unittest.main()
