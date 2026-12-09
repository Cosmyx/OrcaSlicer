"""Tests for scripts/cosmyx/ci/profiles.py (decisions 0249 and 0250)."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import profiles  # noqa: E402

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "profiles" / "valid"
INDEX_REL = Path("resources", "profiles", "Cosmyx.json")


def done(stdout: str = "", returncode: int = 0, stderr: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


class FakeGh:
    """Answers the two gh api calls of latest_recorded_version()."""

    def __init__(self, release: dict | None = None, contents: str | None = None, error: str | None = None):
        self.release = release
        self.contents = contents
        self.error = error
        self.calls: list[list[str]] = []

    def __call__(self, args):
        self.calls.append(list(args))
        if self.error:
            return done(returncode=1, stderr=self.error)
        if args[1].endswith("/releases/latest"):
            if self.release is None:
                return done(returncode=1, stderr="gh: Not Found (HTTP 404)")
            return done(json.dumps(self.release))
        if "/contents/" in args[1]:
            if self.contents is None:
                return done(returncode=1, stderr="gh: Not Found (HTTP 404)")
            return done(self.contents)
        raise AssertionError(f"unexpected gh call {args}")


class TreeCase(unittest.TestCase):
    """A copy of the valid fixture tree that each test may change."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "repo"
        shutil.copytree(FIXTURE, self.root)
        self.profiles = self.root / "resources" / "profiles"
        self.vendor = self.profiles / "Cosmyx"
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        for name in ("GITHUB_STEP_SUMMARY", "GITHUB_OUTPUT", "GITHUB_RUN_NUMBER", "GITHUB_REPOSITORY"):
            os.environ.pop(name, None)

    def tearDown(self) -> None:
        self.env.stop()
        self.tmp.cleanup()

    def index(self) -> dict:
        return json.loads((self.root / INDEX_REL).read_text(encoding="utf-8"))

    def write_index(self, data: dict) -> None:
        (self.root / INDEX_REL).write_text(json.dumps(data, indent="\t") + "\n", encoding="utf-8")

    def write_preset(self, sub_path: str, data: dict, section: str | None = None) -> None:
        path = self.vendor / sub_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent="\t") + "\n", encoding="utf-8")
        if section:
            index = self.index()
            index[section].append({"name": data["name"], "sub_path": sub_path})
            self.write_index(index)

    def set_inherits(self, sub_path: str, parent: str | None) -> None:
        path = self.vendor / sub_path
        data = json.loads(path.read_text(encoding="utf-8"))
        if parent is None:
            data.pop("inherits", None)
        else:
            data["inherits"] = parent
        path.write_text(json.dumps(data, indent="\t") + "\n", encoding="utf-8")

    def inheritance_errors(self) -> list[str]:
        tree = profiles.load_tree(self.root)
        return tree.errors + profiles.check_inheritance(tree)

    def run_cli(self, *args: str, run=None) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = profiles.main([args[0], "--root", str(self.root), *args[1:]], run=run)
        return code, out.getvalue(), err.getvalue()


class VersionTests(unittest.TestCase):
    def test_parse_reads_the_four_two_digit_parts(self) -> None:
        version = profiles.parse_version("02.01.03.04")
        self.assertEqual((version.major, version.minor, version.cc, version.dd), (2, 1, 3, 4))
        self.assertEqual(version.key, (2, 1, 304))
        self.assertEqual(str(version), "02.01.03.04")

    def test_malformed_versions_are_refused(self) -> None:
        for text in ("2.1.0.1", "02.01.00.123", "02.01.00", "+2.01.00.01", "02.01.00.0\u0661",
                     "\uff10\uff12.01.00.01", "02.01.00.01 ", " 02.01.00.01", "02-01-00-01", "", None, 2.1,
                     "02.01.00.01\n", "02.01.00.01.00"):
            with self.subTest(text=text), self.assertRaises(profiles.ProfileError):
                profiles.parse_version(text)

    def test_the_three_comparisons_of_the_plan_match_orca(self) -> None:
        # Verified against deps_src/semver (plan section 2).
        pairs = (("02.00.00.03", "02.01.00.01"), ("02.01.00.99", "02.01.01.00"), ("02.01.99.99", "02.02.00.00"))
        for older, newer in pairs:
            with self.subTest(older=older):
                self.assertLess(profiles.parse_version(older).key, profiles.parse_version(newer).key)

    def test_compute_splits_the_run_number(self) -> None:
        base = profiles.parse_version("02.01.00.00")
        cases = {1: "02.01.00.01", 99: "02.01.00.99", 100: "02.01.01.00", 101: "02.01.01.01",
                 1234: "02.01.12.34", 9999: "02.01.99.99"}
        for number, expected in cases.items():
            with self.subTest(number=number):
                self.assertEqual(str(profiles.compute_version(base, number)), expected)

    def test_each_run_is_newer_than_the_previous_one_across_99_to_100(self) -> None:
        base = profiles.parse_version("02.01.00.00")
        keys = [profiles.compute_version(base, n).key for n in range(1, 10000)]
        self.assertEqual(keys, sorted(set(keys)))

    def test_the_file_cc_dd_is_ignored(self) -> None:
        base = profiles.parse_version("02.01.42.42")
        self.assertEqual(str(profiles.compute_version(base, 7)), "02.01.00.07")

    def test_run_numbers_outside_the_range_are_refused(self) -> None:
        base = profiles.parse_version("02.01.00.00")
        for number in (0, -1, 10000, 123456):
            with self.subTest(number=number), self.assertRaisesRegex(profiles.ProfileError, "raise BB"):
                profiles.compute_version(base, number)

    def test_require_newer(self) -> None:
        latest = profiles.parse_version("02.00.00.03")
        profiles.require_newer(profiles.parse_version("02.01.00.01"), latest, "release v2.5.2.8")
        profiles.require_newer(profiles.parse_version("02.00.00.01"), None, "no release")
        for same_or_older in ("02.00.00.03", "02.00.00.02", "01.99.99.99"):
            with self.subTest(candidate=same_or_older), self.assertRaisesRegex(
                    profiles.ProfileError, "not greater than 02.00.00.03, recorded with release v2.5.2.8"):
                profiles.require_newer(profiles.parse_version(same_or_older), latest, "release v2.5.2.8")


class LatestRecordedVersionTests(unittest.TestCase):
    def test_the_marker_of_the_latest_release_wins(self) -> None:
        fake = FakeGh(release={"tag_name": "v2.5.2.9",
                               "body": "# Notes\n\n<!-- cosmyx-profile-version: 02.01.00.17 -->\n"})
        version, source = profiles.latest_recorded_version("Cosmyx/OrcaSlicer", fake)
        self.assertEqual(str(version), "02.01.00.17")
        self.assertEqual(source, "release v2.5.2.9")
        self.assertEqual(fake.calls, [["api", "repos/Cosmyx/OrcaSlicer/releases/latest"]])

    def test_a_release_without_marker_is_an_error_never_the_file_at_the_tag(self) -> None:
        # Cosmyx.json at the tag holds the unstamped AA.BB.00.00: falling back to it would
        # silently drop the lower bound.
        for body in ("no marker", None, "", "- Quoted: `<!-- cosmyx-profile-version: 02.00.00.09 -->`",
                     "  <!-- cosmyx-profile-version: 02.00.00.09 -->", "<!-- cosmyx-profile-version:02.00.00.09 -->"):
            with self.subTest(body=body):
                fake = FakeGh(release={"tag_name": "v2.5.2.8", "body": body}, contents='{"version": "02.00.00.03"}')
                with self.assertRaisesRegex(profiles.ProfileError, "release v2.5.2.8 has no line"):
                    profiles.latest_recorded_version("o/r", fake)
                self.assertEqual(len(fake.calls), 1)

    def test_the_last_marker_line_wins_and_text_below_it_is_ignored(self) -> None:
        body = ("<!-- cosmyx-profile-version: 99.99.99.99 -->\n- A note.\n\n"
                "<!-- cosmyx-profile-version: 02.01.00.42 -->\r\n\nA footer.\n")
        version, _ = profiles.latest_recorded_version("o/r", FakeGh(release={"tag_name": "v1", "body": body}))
        self.assertEqual(str(version), "02.01.00.42")

    def test_no_release_at_all_gives_no_bound(self) -> None:
        self.assertEqual(profiles.latest_recorded_version("o/r", FakeGh()), (None, "no published release"))

    def test_a_malformed_marker_is_an_error(self) -> None:
        fake = FakeGh(release={"tag_name": "v1", "body": "<!-- cosmyx-profile-version: 2.1.0.1 -->"})
        with self.assertRaisesRegex(profiles.ProfileError, "recorded in release v1"):
            profiles.latest_recorded_version("o/r", fake)

    def test_a_gh_failure_is_an_error_that_says_how_to_work_offline(self) -> None:
        with self.assertRaisesRegex(profiles.ProfileError, "--latest-version"):
            profiles.latest_recorded_version("o/r", FakeGh(error="gh: authentication required"))

    def test_without_repo_gh_resolves_it_from_the_checkout(self) -> None:
        fake = FakeGh()
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GITHUB_REPOSITORY", None)
            profiles.latest_recorded_version(None, fake)
        self.assertEqual(fake.calls[0][1], "repos/{owner}/{repo}/releases/latest")

    def test_resolve_latest_option(self) -> None:
        self.assertEqual(profiles.resolve_latest("none")[0], None)
        self.assertEqual(str(profiles.resolve_latest("02.00.00.03")[0]), "02.00.00.03")
        with self.assertRaises(profiles.ProfileError):
            profiles.resolve_latest("2.0.0.3")


class InheritanceTests(TreeCase):
    def test_the_valid_tree_passes(self) -> None:
        self.assertEqual(self.inheritance_errors(), [])
        tree = profiles.load_tree(self.root)
        self.assertEqual({kind: len(names) for kind, names in tree.listed.items()},
                         {"machine": 2, "process": 2, "filament": 3})

    def test_a_missing_parent_gives_file_link_and_chain(self) -> None:
        self.set_inherits("filament/Cosmyx_PLA_base.json", "Generic Nothing @System")
        errors = self.inheritance_errors()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("resources/profiles/Cosmyx/filament/Cosmyx_PLA_base.json: inherits 'Generic Nothing @System'",
                      errors[0])
        self.assertIn("nor in OrcaFilamentLibrary", errors[0])
        self.assertIn("chain: Cosmyx PLA @Cosmyx Nova -> Cosmyx PLA base -> Generic Nothing @System", errors[0])

    def test_a_parent_in_a_file_but_not_listed_is_named(self) -> None:
        self.write_preset("process/fdm_process_hidden.json",
                          {"type": "process", "name": "fdm_process_hidden", "instantiation": "false"})
        self.set_inherits("process/0.20mm_Standard_Cosmyx_Nova.json", "fdm_process_hidden")
        errors = self.inheritance_errors()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("is in resources/profiles/Cosmyx/process/fdm_process_hidden.json but not listed in"
                      " resources/profiles/Cosmyx.json", errors[0])

    def test_a_cycle_is_reported_once(self) -> None:
        self.set_inherits("machine/fdm_machine_cosmyx_common.json", "Cosmyx Nova 0.4 nozzle")
        errors = self.inheritance_errors()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("closes a cycle", errors[0])
        self.assertIn("fdm_machine_cosmyx_common", errors[0])
        self.assertIn("Cosmyx Nova 0.4 nozzle", errors[0])

    def test_a_self_inherit_is_a_cycle(self) -> None:
        self.set_inherits("machine/fdm_machine_cosmyx_common.json", "fdm_machine_cosmyx_common")
        errors = self.inheritance_errors()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("chain: fdm_machine_cosmyx_common -> fdm_machine_cosmyx_common", errors[0])

    def test_a_library_parent_resolves_for_filaments_only(self) -> None:
        self.assertEqual(self.inheritance_errors(), [])  # Cosmyx PLA base inherits the library
        self.set_inherits("process/fdm_process_cosmyx_common.json", "Generic PLA @System")
        errors = self.inheritance_errors()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("inherits 'Generic PLA @System', which is no preset", errors[0])

    def test_without_the_library_a_library_parent_is_missing(self) -> None:
        (self.profiles / "OrcaFilamentLibrary.json").unlink()
        errors = self.inheritance_errors()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("Generic PLA @System", errors[0])

    def test_names_resolve_within_their_own_type(self) -> None:
        # A process named like a filament does not make a filament parent resolve.
        self.write_preset("process/collision.json",
                          {"type": "process", "name": "Shared name", "instantiation": "false"}, "process_list")
        self.set_inherits("filament/Cosmyx_PETG_Cosmyx_Nova.json", "Shared name")
        errors = self.inheritance_errors()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("which is a process preset", errors[0])
        self.assertIn("a filament preset inherits only a filament preset", errors[0])

    def test_a_deep_chain_resolves(self) -> None:
        parent = "fdm_process_cosmyx_common"
        for depth in range(50):
            name = f"deep {depth}"
            self.write_preset(f"process/deep_{depth}.json",
                              {"type": "process", "name": name, "inherits": parent, "instantiation": "false"},
                              "process_list")
            parent = name
        self.assertEqual(self.inheritance_errors(), [])

    def test_a_deep_chain_broken_at_the_root_reports_the_whole_chain(self) -> None:
        parent = "missing root"
        for depth in range(50):
            name = f"deep {depth}"
            self.write_preset(f"process/deep_{depth}.json",
                              {"type": "process", "name": name, "inherits": parent, "instantiation": "false"},
                              "process_list")
            parent = name
        errors = self.inheritance_errors()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("deep_0.json: inherits 'missing root'", errors[0])
        self.assertIn("deep 49 -> deep 48", errors[0])

    def test_a_listed_file_that_does_not_exist(self) -> None:
        (self.vendor / "filament" / "Cosmyx_PETG_Cosmyx_Nova.json").unlink()
        errors = self.inheritance_errors()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("lists 'Cosmyx PETG @Cosmyx Nova' in filament/Cosmyx_PETG_Cosmyx_Nova.json, which does not"
                      " exist", errors[0])

    def test_an_empty_or_non_string_inherits_is_an_error(self) -> None:
        for value in ("", 3, ["a"]):
            with self.subTest(value=value):
                self.set_inherits("filament/Cosmyx_PETG_Cosmyx_Nova.json", value)
                errors = self.inheritance_errors()
                self.assertEqual(len(errors), 1, errors)
                self.assertIn("expected the name of a preset", errors[0])

    def test_the_preset_name_comes_from_the_file(self) -> None:
        index = self.index()
        index["machine_list"][0]["name"] = "Name only in the index"
        self.write_index(index)
        self.assertEqual(self.inheritance_errors(), [])

    def test_file_names_with_spaces_and_unicode(self) -> None:
        self.write_preset("filament/sub folder/Cosmyx PLA \u00c5ngstr\u00f6m @Nova.json",
                          {"type": "filament", "name": "Cosmyx PLA \u00c5ngstr\u00f6m", "inherits": "Cosmyx PLA base",
                           "instantiation": "true"}, "filament_list")
        self.assertEqual(self.inheritance_errors(), [])

    def test_bom_and_crlf_files_are_read(self) -> None:
        path = self.vendor / "filament" / "Cosmyx_PLA_base.json"
        text = path.read_text(encoding="utf-8").replace("\n", "\r\n")
        path.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
        index = (self.root / INDEX_REL)
        index.write_bytes(b"\xef\xbb\xbf" + index.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(self.inheritance_errors(), [])

    def test_invalid_json_is_reported_with_its_file(self) -> None:
        (self.vendor / "process" / "fdm_process_cosmyx_common.json").write_text("{", encoding="utf-8")
        errors = self.inheritance_errors()
        self.assertTrue(any("fdm_process_cosmyx_common.json is not valid JSON" in e for e in errors), errors)


class StampTests(TreeCase):
    def test_only_the_version_bytes_change(self) -> None:
        path = self.root / INDEX_REL
        before = path.read_bytes()
        code, _, err = self.run_cli("stamp", "--version", "02.01.12.34")
        self.assertEqual(code, 0, err)
        self.assertEqual(path.read_bytes(), before.replace(b'"02.01.00.00"', b'"02.01.12.34"'))
        self.assertIn("Cosmyx profile version: 02.01.12.34", err)

    def test_bom_crlf_and_tabs_are_kept(self) -> None:
        path = self.root / INDEX_REL
        original = b"\xef\xbb\xbf" + path.read_bytes().replace(b"\n", b"\r\n")
        path.write_bytes(original)
        code, _, err = self.run_cli("stamp", "--version", "02.01.00.07")
        self.assertEqual(code, 0, err)
        self.assertEqual(path.read_bytes(), original.replace(b"02.01.00.00", b"02.01.00.07"))

    def test_nested_version_keys_are_left_alone(self) -> None:
        text = ('{\n\t"name": "Cosmyx",\n\t"machine_list": [{"version": "02.01.00.00", "x": "\\"version\\""}],\n'
                '\t"version" :  "02.01.00.00"\n}\n')
        stamped = profiles.stamp_text(text, profiles.parse_version("02.01.00.05"))
        self.assertEqual(stamped, text[:text.rindex('"02.01.00.00"')] + '"02.01.00.05"\n}\n')

    def test_a_version_with_another_major_minor_is_refused(self) -> None:
        code, _, _ = self.run_cli("stamp", "--version", "02.02.00.01")
        self.assertEqual(code, 1)
        self.assertIn('"02.01.00.00"', (self.root / INDEX_REL).read_text(encoding="utf-8"))

    def test_a_malformed_version_is_refused(self) -> None:
        for bad in ("2.1.0.1", "02.01.00.123"):
            with self.subTest(bad=bad):
                code, out, _ = self.run_cli("stamp", "--version", bad)
                self.assertEqual(code, 1)
                self.assertIn("::error::", out)

    def test_a_duplicate_top_level_version_is_refused(self) -> None:
        text = '{"version": "02.01.00.00", "version": "02.01.00.00"}'
        with self.assertRaisesRegex(profiles.ProfileError, "exactly one"):
            profiles.stamp_text(text, profiles.parse_version("02.01.00.01"))

    def test_the_summary_goes_to_the_step_summary_in_actions(self) -> None:
        summary = Path(self.tmp.name) / "summary.md"
        with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}):
            code, _, _ = self.run_cli("stamp", "--version", "02.01.00.07")
        self.assertEqual(code, 0)
        self.assertEqual(summary.read_text(encoding="utf-8"), "Cosmyx profile version: 02.01.00.07\n")


class ComputeTests(TreeCase):
    def test_prints_the_version_alone(self) -> None:
        code, out, err = self.run_cli("compute", "--run-number", "123", "--latest-version", "02.00.00.03")
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "02.01.01.23\n")
        self.assertIn("Cosmyx profile version: 02.01.01.23", err)

    def test_refuses_a_version_not_greater_than_the_latest_release(self) -> None:
        fake = FakeGh(release={"tag_name": "v2.5.2.9", "body": "<!-- cosmyx-profile-version: 02.01.01.23 -->"})
        code, out, _ = self.run_cli("compute", "--run-number", "123", run=fake)
        self.assertEqual(code, 1)
        self.assertEqual(out.splitlines()[-1][:9], "::error::")
        self.assertIn("not greater than 02.01.01.23, recorded with release v2.5.2.9", out)

    def test_run_number_limit(self) -> None:
        code, out, _ = self.run_cli("compute", "--run-number", "10000", "--latest-version", "none")
        self.assertEqual(code, 1)
        self.assertIn("outside 1..9999", out)

    def test_without_the_index_it_skips_with_an_empty_stdout(self) -> None:
        (self.root / INDEX_REL).unlink()
        code, out, err = self.run_cli("compute", "--run-number", "5", "--latest-version", "none")
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "::notice::Skipped: resources/profiles/Cosmyx.json is not on this branch")
        self.assertIn("Skipped:", err)


class CheckTests(TreeCase):
    def test_a_valid_tree_passes_offline(self) -> None:
        code, out, err = self.run_cli("check", "--latest-version", "none")
        self.assertEqual(code, 0, out + err)
        self.assertIn("Profile checks passed.", err)

    def test_the_run_number_of_actions_is_checked_against_the_latest_release(self) -> None:
        fake = FakeGh(release={"tag_name": "v1", "body": "<!-- cosmyx-profile-version: 02.01.00.40 -->"})
        with mock.patch.dict(os.environ, {"GITHUB_RUN_NUMBER": "40"}):
            code, out, _ = self.run_cli("check", run=fake)
        self.assertEqual(code, 1)
        self.assertIn("02.01.00.40 is not greater than 02.01.00.40", out)
        with mock.patch.dict(os.environ, {"GITHUB_RUN_NUMBER": "41"}):
            code, out, err = self.run_cli("check", run=fake)
        self.assertEqual(code, 0, out)
        self.assertIn("02.01.00.41 for run 41", err)

    def test_without_run_number_some_stamp_must_still_be_newer(self) -> None:
        code, out, _ = self.run_cli("check", "--latest-version", "02.01.99.99")
        self.assertEqual(code, 1)
        self.assertIn("Raise BB", out)
        code, _, _ = self.run_cli("check", "--latest-version", "02.01.99.98")
        self.assertEqual(code, 0)

    def test_a_malformed_file_version_fails(self) -> None:
        index = self.index()
        index["version"] = "2.1.0.0"
        self.write_index(index)
        code, out, _ = self.run_cli("check", "--latest-version", "none")
        self.assertEqual(code, 1)
        self.assertIn("resources/profiles/Cosmyx.json version is '2.1.0.0'", out)

    def test_version_and_inheritance_errors_are_all_listed(self) -> None:
        index = self.index()
        index["version"] = "02.01.00.123"
        self.write_index(index)
        self.set_inherits("filament/Cosmyx_PETG_Cosmyx_Nova.json", "nowhere")
        code, out, err = self.run_cli("check", "--latest-version", "none")
        self.assertEqual(code, 1)
        self.assertEqual(out.count("::error::"), 2, out)
        self.assertIn("2 error(s)", err)

    def test_without_the_index_it_skips(self) -> None:
        (self.root / INDEX_REL).unlink()
        code, out, _ = self.run_cli("check", "--latest-version", "none")
        self.assertEqual(code, 0)
        self.assertIn("::notice::Skipped", out)

    def test_a_bad_github_run_number_fails(self) -> None:
        with mock.patch.dict(os.environ, {"GITHUB_RUN_NUMBER": "\u0664\u0662"}):
            code, out, _ = self.run_cli("check", "--latest-version", "none")
        self.assertEqual(code, 1)
        self.assertIn("not a number", out)


class EntryPointTests(unittest.TestCase):
    def test_runs_as_a_file_and_usage_errors_exit_2(self) -> None:
        script = CI_DIR / "profiles.py"
        result = subprocess.run([sys.executable, str(script), "stamp"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 2)
        result = subprocess.run([sys.executable, str(script), "check", "--root", str(FIXTURE),
                                 "--latest-version", "none"], capture_output=True, text=True, encoding="utf-8",
                                env={**os.environ, "GITHUB_STEP_SUMMARY": "", "GITHUB_RUN_NUMBER": ""})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
