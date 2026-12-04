"""Checks of scripts/cosmyx/release (decision 0236): release names, refusals,
notes from the CHANGELOG, the branding gate and the command line."""

from __future__ import annotations

import datetime as dt
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from release import cli, notes, plan  # noqa: E402

DAY = dt.date(2026, 12, 2)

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


class NameTests(unittest.TestCase):
    def test_release_version_tag_and_branch(self) -> None:
        version = plan.release_version("2.5.2-8")
        self.assertEqual(version, "2.5.2.8")
        self.assertEqual(plan.tag_name(version), "v2.5.2.8")
        self.assertEqual(plan.branch_name(version, DAY), "release/2.5.2.8_20261202")
        self.assertEqual(plan.release_version("2.10.0-12"), "2.10.0.12")

    def test_a_development_or_suffixed_base_is_refused(self) -> None:
        for display in ("2.6.0-dev-8", "2.6.0-beta-8", "2.6.0-rc.1-8", "2.5.2", "02.5.2-8", "2.5.2-08", ""):
            with self.subTest(display=display), self.assertRaises(plan.ReleaseError):
                plan.release_version(display)

    def test_the_tag_matches_the_publish_convention(self) -> None:
        tag = plan.tag_name("2.5.2.8")
        self.assertEqual(plan.release_publish.tag_display_version(tag), "2.5.2-8")

    def test_the_base_must_be_a_branch_and_not_a_release_branch(self) -> None:
        self.assertEqual(plan.base_branch("refs/heads/integration/v2.5.2"), "integration/v2.5.2")
        self.assertEqual(plan.base_branch("refs/heads/DEV"), "DEV")
        for ref in ("refs/tags/v2.5.2.8", "refs/heads/release/2.5.2.8_20261202", "DEV", "refs/pull/1/merge"):
            with self.subTest(ref=ref), self.assertRaises(plan.ReleaseError):
                plan.base_branch(ref)


class RefusalTests(unittest.TestCase):
    def test_an_existing_tag_is_refused(self) -> None:
        with self.assertRaisesRegex(plan.ReleaseError, "v2.5.2.8 already exists"):
            plan.check_unused("2.5.2.8", ["v2.5.2.8"], [])

    def test_an_existing_release_branch_of_the_version_is_refused(self) -> None:
        with self.assertRaisesRegex(plan.ReleaseError, "release/2.5.2.8_20261130"):
            plan.check_unused("2.5.2.8", [], ["DEV", "release/2.5.2.8_20261130"])

    def test_other_versions_do_not_block(self) -> None:
        plan.check_unused("2.5.2.8", ["v2.5.2.7", "v2.5.2.80"], ["release/2.5.2.80_20261130", "release/2.5.2.7_x"])

    def test_make_plan(self) -> None:
        tags = ["v3.0", "v4.0", "v2.5.2.7", "v2.5.1.9", "v2.5.2.10"]
        made = plan.make_plan("2.5.2-8", "refs/heads/integration/v2.5.2", tags, ["DEV"], DAY)
        self.assertEqual((made.version, made.tag, made.branch, made.base_branch, made.previous_tag),
                         ("2.5.2.8", "v2.5.2.8", "release/2.5.2.8_20261202", "integration/v2.5.2", "v2.5.2.7"))
        self.assertEqual(made.notes_path, "cosmyx-src/release-notes/v2.5.2.8.md")

    def test_previous_release_ignores_old_and_newer_tags(self) -> None:
        self.assertIsNone(plan.previous_release(["v3.0", "v4.0", "v2.5.2.8", "2.5.2.7"], "2.5.2.8"))
        self.assertEqual(plan.previous_release(["v2.5.2.10", "v2.5.2.9", "v2.4.9.20"], "2.5.2.11"), "v2.5.2.10")

    def test_parse_ls_remote(self) -> None:
        output = ("a\trefs/heads/DEV\nb\trefs/heads/release/2.5.2.8_20261202\nc\trefs/tags/v2.5.2.7\n"
                  "d\trefs/tags/v2.5.2.7^{}\ne\trefs/pull/3/head\n")
        self.assertEqual(plan.parse_ls_remote(output),
                         (["v2.5.2.7"], ["DEV", "release/2.5.2.8_20261202"]))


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
        text = notes.render("2.5.2-8", "2.5.2", notes.new_entries(NEW, OLD), "v2.5.2.7", intro="First signed build.")
        lines = text.splitlines()
        self.assertEqual(lines[0], "# CosmoSlice 2.5.2-8")
        self.assertEqual(lines[2], "First signed build.")
        self.assertIn("Based on OrcaSlicer 2.5.2. Changes since v2.5.2.7.", text)
        breaking = text.index("## Breaking changes, removals and migrations")
        self.assertLess(breaking, text.index("## Build and release"))
        self.assertIn("- Application: Check for updates on the Cosmyx releases. **Removed:**", text)
        self.assertNotIn("## Application", text)  # its only new entry is listed in the breaking section
        self.assertEqual(text.count("Check for updates on the Cosmyx releases"), 1)
        self.assertNotIn("cosmyx-slot", text)
        self.assertNotIn("Every change records one line", text)
        self.assertTrue(text.endswith("\n") and not text.endswith("\n\n"))

    def test_render_without_intro_or_entries(self) -> None:
        text = notes.render("2.5.2-8", "2.5.2", [], None)
        self.assertEqual(text.splitlines()[2], "Based on OrcaSlicer 2.5.2. First Cosmyx release: every change of the fork.")
        self.assertIn("No change recorded", text)

    def test_crlf_changelog_parses_like_lf(self) -> None:
        self.assertEqual(notes.parse(NEW.replace("\n", "\r\n")), notes.parse(NEW))

    def test_unknown_area_keeps_its_name(self) -> None:
        text = notes.render("2.5.2-8", "2.5.2", [notes.Entry("tools", "A thing.")], None)
        self.assertIn("## tools\n\n- A thing.", text)


class BrandingGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_a_base_without_the_engine_passes_with_a_notice(self) -> None:
        ok, lines = plan.branding_gate(self.root, "release/2.5.2.8_20261202", self.fail_run, {})
        self.assertTrue(ok)
        self.assertIn("No branding engine", lines[0])

    def fail_run(self, args, env):  # pragma: no cover - must not be called
        raise AssertionError("no branding engine: nothing to run")

    def engine(self) -> None:
        path = self.root / plan.BRANDING_CLI
        path.parent.mkdir(parents=True)
        path.write_text("", encoding="utf-8")

    def test_the_check_runs_on_the_release_ref_without_a_mode(self) -> None:
        self.engine()
        seen = {}

        def run(args, env):
            seen.update(args=args, env=env)
            return subprocess.CompletedProcess(args, 0, "Branding check: 0 error(s), 0 warning(s).\n", "")

        ok, lines = plan.branding_gate(self.root, "release/2.5.2.8_20261202", run, {"PATH": "x"})
        self.assertTrue(ok)
        # The engine has no mode (decision 0238): an unknown option would make
        # every check fail and refuse every release.
        self.assertEqual(seen["args"][-3:], ["--root", str(self.root), "check"])
        self.assertNotIn("--mode", seen["args"])
        self.assertEqual(seen["env"]["COSMYX_BRAND_REF"], "refs/heads/release/2.5.2.8_20261202")
        self.assertEqual(seen["env"]["PATH"], "x")
        self.assertEqual(lines, ["Branding check: 0 error(s), 0 warning(s)."])

    def test_a_branding_finding_refuses_the_release(self) -> None:
        self.engine()

        def run(args, env):
            return subprocess.CompletedProcess(args, 1, "G4 error logos: resources/images/new_logo.svg: new OrcaSlicer"
                                               " image without a row\nBranding check: 1 error(s), 0 warning(s).\n", "")

        ok, lines = plan.branding_gate(self.root, "release/2.5.2.8_20261202", run, {})
        self.assertFalse(ok)
        self.assertIn("new OrcaSlicer image without a row", lines[0])
        self.assertEqual(lines[-1], "Branding check: 1 error(s), 0 warning(s).")

    def test_a_clean_check_with_warnings_passes(self) -> None:
        # The gate follows the check's exit code: warnings alone never refuse.
        self.engine()

        def run(args, env):
            return subprocess.CompletedProcess(args, 0, "Branding check: 0 error(s), 2 warning(s).\n", "")

        ok, _ = plan.branding_gate(self.root, "release/2.5.2.8_20261202", run, {})
        self.assertTrue(ok)


class CliTests(unittest.TestCase):
    """The command line on a throwaway repository with a local bare remote."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.remote = base / "remote.git"
        self.root = base / "work"
        self.git(base, "init", "-q", "--bare", str(self.remote))
        self.git(base, "init", "-q", "-b", "integration/v2.5.2", str(self.root))
        for key, value in (("user.name", "t"), ("user.email", "t@example.invalid"), ("commit.gpgsign", "false"),
                           ("tag.gpgsign", "false")):
            self.git(self.root, "config", key, value)
        (self.root / "version.inc").write_text('set(SoftFever_VERSION "2.5.2")\n', encoding="utf-8")
        header = self.root / "src" / "slic3r" / "GUI" / "Cosmyx" / "logic" / "CosmyxVersion.hpp"
        header.parent.mkdir(parents=True)
        self.header = header
        self.set_patch(8)
        (self.root / "CHANGELOG.md").write_text(OLD, encoding="utf-8", newline="\n")
        self.git(self.root, "add", "-A")
        self.git(self.root, "commit", "-q", "-m", "old")
        self.git(self.root, "tag", "-a", "v2.5.2.8", "-m", "CosmoSlice 2.5.2-8")
        self.git(self.root, "remote", "add", "origin", str(self.remote))
        self.git(self.root, "push", "-q", "origin", "integration/v2.5.2", "v2.5.2.8")
        self.git(self.root, "tag", "-d", "v2.5.2.8")  # the CI checkout has no tags: the CLI fetches the one it needs
        self.set_patch(9)
        (self.root / "CHANGELOG.md").write_text(NEW, encoding="utf-8", newline="\n")
        self.git(self.root, "commit", "-q", "-am", "new")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def set_patch(self, patch: int) -> None:
        self.header.write_text(f"inline constexpr int patch_version = {patch};\n", encoding="utf-8")

    @staticmethod
    def git(cwd: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout

    def run_cli(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["--root", str(self.root), *args])
        return code, out.getvalue()

    def test_dry_run_plans_from_the_checked_out_branch_and_writes_nothing(self) -> None:
        output = Path(self.tmp.name) / "out"
        code, text = self.run_cli("plan", "--date", "20261202", "--github-output", str(output))
        self.assertEqual(code, 0, text)
        self.assertIn("Release 2.5.2-9: tag v2.5.2.9, branch release/2.5.2.9_20261202, from integration/v2.5.2", text)
        self.assertIn("Changes since v2.5.2.8.", text)
        self.assertIn("Add the Cosmyx build workflow with DEV and RELEASE modes.", text)
        self.assertNotIn("Add the foundation.", text)
        self.assertFalse((self.root / "cosmyx-src").exists())
        values = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines())
        self.assertEqual(values["branch"], "release/2.5.2.9_20261202")
        self.assertEqual(values["tag"], "v2.5.2.9")
        self.assertEqual(values["notes"], "cosmyx-src/release-notes/v2.5.2.9.md")

    def test_write_creates_the_notes_file_in_lf(self) -> None:
        code, text = self.run_cli("plan", "--date", "20261202", "--write", "--intro", "Hello.")
        self.assertEqual(code, 0, text)
        data = (self.root / "cosmyx-src" / "release-notes" / "v2.5.2.9.md").read_bytes()
        self.assertNotIn(b"\r\n", data)
        self.assertTrue(data.decode("utf-8").startswith("# CosmoSlice 2.5.2-9\n\nHello.\n"))

    def test_an_existing_tag_is_refused(self) -> None:
        self.set_patch(8)
        summary = Path(self.tmp.name) / "summary"
        code, text = self.run_cli("plan", "--summary", str(summary))
        self.assertEqual(code, 1)
        self.assertIn("::error::tag v2.5.2.8 already exists", text)
        self.assertIn("Release refused", summary.read_text(encoding="utf-8"))

    def test_a_dev_base_is_refused(self) -> None:
        (self.root / "version.inc").write_text('set(SoftFever_VERSION "2.6.0-dev")\n', encoding="utf-8")
        code, text = self.run_cli("plan")
        self.assertEqual(code, 1)
        self.assertIn("not a release version", text)

    def test_branding_without_engine_passes(self) -> None:
        code, text = self.run_cli("branding", "--branch", "release/2.5.2.9_20261202")
        self.assertEqual(code, 0)
        self.assertIn("No branding engine", text)

    def test_branding_failure_lists_the_findings_and_fails(self) -> None:
        refused = subprocess.CompletedProcess([], 1, "G8 error product-name: OrcaSlicer left in 2 file(s)\n", "")
        summary = Path(self.tmp.name) / "summary"
        with mock.patch.object(cli.plan, "branding_gate", return_value=(False, refused.stdout.splitlines())):
            code, text = self.run_cli("branding", "--branch", "release/x", "--summary", str(summary))
        self.assertEqual(code, 1)
        self.assertIn("OrcaSlicer left in 2 file(s)", text)
        self.assertIn("No branch or tag was created", text)
        self.assertIn("just brand-check", text)
        report = summary.read_text(encoding="utf-8")
        self.assertIn("branding check failed", report)
        self.assertIn("OrcaSlicer left in 2 file(s)", report)
        # Decision 0238: no approval step exists any more.
        for removed in ("brand-validate", "i-am-the-user", "validated"):
            self.assertNotIn(removed, text + report)


WORKFLOW = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "cosmyx-build.yml"


class WorkflowTests(unittest.TestCase):
    """The "Cosmyx build" workflow wiring (decision 0236)."""

    def setUp(self) -> None:
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def section(self, start: str, end: str | None = None) -> str:
        body = self.text.split(start, 1)[1]
        return body.split(end, 1)[0] if end else body

    def test_dispatch_only_with_a_mode_choice(self) -> None:
        on = self.section("\non:\n", "\npermissions:")
        self.assertIn("  workflow_dispatch:", on)
        for other in ("push:", "pull_request", "schedule:", "workflow_run:"):
            self.assertNotIn(other, on)
        self.assertRegex(on, r"type: choice\n\s+options:\n\s+- DEV\n\s+- RELEASE\n\s+default: DEV")
        self.assertIn("intro:", on)

    def test_permissions_and_no_cancel(self) -> None:
        self.assertIn("  contents: write", self.text)
        self.assertIn("  actions: write", self.text)
        self.assertIn("cancel-in-progress: false", self.text)

    def test_dev_builds_the_picked_branch(self) -> None:
        dev = self.section("\n  dev:\n", "\n  release:\n")
        self.assertIn("if: inputs.mode == 'DEV'", dev)
        self.assertIn('gh workflow run build_all.yml --repo "$GITHUB_REPOSITORY" --ref "$REF_NAME"', dev)
        self.assertIn("REF_NAME: ${{ github.ref_name }}", dev)
        self.assertIn("Windows unsigned by design", dev)

    def test_release_steps_in_order(self) -> None:
        release = self.section("\n  release:\n")
        self.assertIn("if: inputs.mode == 'RELEASE'", release)
        order = [
            "vars.RELEASE_PUBLISHER",
            "scripts/cosmyx/release/cli.py plan --ref \"$GITHUB_REF\"",
            "scripts/cosmyx/release/cli.py branding --branch",
            'git switch -c "$BRANCH"',
            'git tag -a "$TAG"',
            "git push --atomic origin",
            'gh workflow run build_all.yml --repo "$GITHUB_REPOSITORY" --ref "$BRANCH"',
        ]
        positions = [release.index(item) for item in order]
        self.assertEqual(positions, sorted(positions))

    def test_inputs_reach_the_shell_through_env_only(self) -> None:
        # An input expanded inside run: would be shell injection.
        for line in self.text.splitlines():
            if "${{ inputs." in line:
                self.assertRegex(line.strip(), r"^(if: inputs\.|[A-Z_]+: \$\{\{ inputs\.)")


if __name__ == "__main__":
    unittest.main()
