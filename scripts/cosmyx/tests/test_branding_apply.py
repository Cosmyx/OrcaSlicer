"""Tests of the branding pipeline: apply, revert, idempotence, the clean
git tree after apply + hide, the report, the stage plugins, the CLI, a
refused or failed apply that leaves the tree as it found it, the state file,
and a real-tree apply on a scratch copy of this repository's branded files."""

from __future__ import annotations

import importlib.util
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock
from pathlib import Path

from branding_fixture import (
    DEV,
    RELEASE,
    REPO_ROOT,
    TreeCase,
    apply_module,
    branding,
    cli,
    copy_real_tree,
    git,
    lf_snapshot,
    manifest,
    read,
    render,
    snapshot,
    svg,
    to_crlf,
    to_lf,
    without_brand_env,
    write,
)

COSMYX_DIR = Path(__file__).resolve().parents[1]

spec = importlib.util.spec_from_file_location("worktree_clean", COSMYX_DIR / "worktree_clean.py")
worktree_clean = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worktree_clean)

COLOURS = {
    "schema": 1,
    "palette": {"brand": "#8000FF"},
    "mappings": [],
    "scopes": ["src/slic3r/*.cpp"],
    "literals": [
        {"file": "src/slic3r/GUI/Widget.cpp", "old": "wxColour(0, 150, 136)", "new": "wxColour(128, 0, 255)", "count": 1, "reason": "brand"},
        {"file": "src/slic3r/GUI/Widget.cpp", "old": '"#009688"', "new": '"#8000FF"', "count": 1, "reason": "brand"},
    ],
    "allow_residue": [],
}
NAME_PATCH = {"file": "version.inc", "old": 'SLIC3R_APP_NAME "OrcaSlicer"', "new": 'SLIC3R_APP_NAME "CosmoSlice"', "count": 1, "reason": "name"}


class BrandedTreeCase(TreeCase):
    def setUp(self) -> None:
        super().setUp()
        self.add_image("resources/images/apple.svg", svg("#8000FF"))
        self.add_image("resources/images/OrcaSlicer_32px.png", b"\x89PNG cosmyx")
        self.add_image("resources/images/OrcaSlicer_new.svg", svg("#8000FF", 8))
        write(self.root, "resources/images/zebra.svg", svg("#26a69a", css=True).replace("\n", "\r\n"))
        self.add_image("resources/images/zebra.svg", svg("#A472F5", css=True))
        self.write_json(branding.COLOURS_FILE, COLOURS)
        self.write_json(f"{branding.PRODUCT_NAME_DIR}/patches.json", {"schema": 1, "rows": [NAME_PATCH]})
        self.original = snapshot(self.root)


class ApplyRevertTest(BrandedTreeCase):
    # A git checkout, as in CI: outside one G7 cannot check and refuses a
    # release build (decision 0122).
    use_git = True

    def test_apply_writes_every_stage(self) -> None:
        code, lines = self.apply()
        self.assertEqual(code, 0, lines)
        self.assertEqual(read(self.root, "resources/images/apple.svg"), svg("#8000FF").encode())
        self.assertEqual(read(self.root, "resources/images/OrcaSlicer_32px.png"), b"\x89PNG cosmyx")
        # The overlay never creates a file: a target the tree lacks is skipped.
        self.assertFalse((self.root / "resources/images/OrcaSlicer_new.svg").exists())
        self.assertIn(b"wxColour(128, 0, 255)", read(self.root, "src/slic3r/GUI/Widget.cpp"))
        self.assertIn(b'"CosmoSlice"', read(self.root, "version.inc"))
        self.assertIn(b'SLIC3R_APP_KEY "OrcaSlicer"', read(self.root, "version.inc"))

    def test_revert_is_exact(self) -> None:
        self.assertEqual(self.apply()[0], 0)
        restored = apply_module.revert(self.root)
        self.assertIn("resources/images/apple.svg", restored)
        self.assertNotIn("resources/images/OrcaSlicer_new.svg", restored)
        self.assertEqual(snapshot(self.root), self.original)
        self.assertEqual(apply_module.revert(self.root), [])

    def test_revert_tolerates_the_backup_of_a_restored_file(self) -> None:
        """An older interrupted revert may have deleted a backup before the
        state dropped its file: the next revert takes it as restored."""
        self.assertEqual(self.apply()[0], 0)
        state = apply_module.State(self.root)
        write(self.root, "version.inc", self.original["version.inc"])
        state.backup_path("version.inc").unlink()
        with redirect_stderr(io.StringIO()) as err:
            restored = apply_module.revert(self.root)
        self.assertIn("version.inc", restored)
        self.assertIn("version.inc", err.getvalue())
        self.assertEqual(snapshot(self.root), self.original)
        self.assertFalse(apply_module.State(self.root).active)

    def test_apply_is_idempotent(self) -> None:
        self.apply()
        once = snapshot(self.root)
        self.assertEqual(self.apply()[0], 0)
        self.assertEqual(snapshot(self.root), once)
        apply_module.revert(self.root)
        self.assertEqual(snapshot(self.root), self.original)

    def test_refused_apply_writes_nothing(self) -> None:
        wrong = dict(COLOURS["literals"][0], count=2)
        self.write_json(branding.COLOURS_FILE, dict(COLOURS, literals=[wrong, COLOURS["literals"][1]]))
        before = snapshot(self.root)
        code, lines = self.apply(env=RELEASE)
        self.assertEqual(code, 1)
        self.assertEqual(snapshot(self.root), before)
        self.assertFalse(apply_module.State(self.root).active)
        self.assertTrue(any("G5" in line for line in lines))
        self.assertIn("refused", lines[-1])

    def test_skipped_target_is_listed_and_never_fails(self) -> None:
        # Development and release alike: the Cosmyx tables may be newer than
        # the OrcaSlicer base being built.
        for env in ({}, RELEASE):
            with self.subTest(env=env):
                code, lines = self.apply(env=env)
                self.assertEqual(code, 0, lines)
                self.assertTrue(any(line.startswith("info: G3 resources/images/OrcaSlicer_new.svg:") for line in lines), lines)
                report = json.loads(read(self.root, branding.REPORT_FILE))
                self.assertEqual(report["stages"]["overlay"]["skipped"], ["resources/images/OrcaSlicer_new.svg"])
                self.assertEqual(report["skipped_rows"], ["resources/images/OrcaSlicer_new.svg"])
                self.assertIn({"guard": "G3", "level": "info", "path": "resources/images/OrcaSlicer_new.svg", "message": "dest not in this tree; Cosmyx image skipped"}, report["findings"])
                self.assertIn("1 skipped", lines[-1])
                apply_module.revert(self.root)

    def test_new_orca_image_is_a_development_warning(self) -> None:
        write(self.root, "resources/images/nut.svg", svg("#00897B"))
        code, lines = self.apply()
        self.assertEqual(code, 0, lines)
        report = json.loads(read(self.root, branding.REPORT_FILE))
        self.assertEqual(report["new_orca_images"], ["resources/images/nut.svg"])
        self.assertIn("warning", {f["level"] for f in report["findings"] if f["guard"] == "G4"})
        self.assertEqual(read(self.root, "resources/images/nut.svg"), svg("#00897B").encode())
        self.assertIn("1 new OrcaSlicer image(s)", lines[-1])

    def test_release_refuses_a_new_orca_image_and_lists_it(self) -> None:
        before = snapshot(self.root)
        write(self.root, "resources/images/nut.svg", svg("#00897B"))
        code, lines = self.apply(env=RELEASE)
        self.assertEqual(code, 1, lines)
        self.assertEqual(snapshot(self.root), dict(before, **{"resources/images/nut.svg": svg("#00897B").encode()}))
        report = json.loads(read(self.root, branding.REPORT_FILE))
        self.assertEqual(report["result"], "refused")
        self.assertEqual(report["skipped_rows"], ["resources/images/OrcaSlicer_new.svg"])
        self.assertEqual(report["new_orca_images"], ["resources/images/nut.svg"])
        self.assertEqual([(f["guard"], f["level"], f["path"]) for f in report["findings"] if f["level"] == "error"], [("G4", "error", "resources/images/nut.svg")])
        self.assertIn("1 new OrcaSlicer image(s)", lines[-1])

    def test_release_with_only_kept_orca_rows_applies(self) -> None:
        # Rows without src (OrcaSlicer images kept on purpose) and rows whose
        # dest exists: nothing a release refuses, the release applies.
        self.set_row("resources/images/OrcaSlicer_new.svg")
        write(self.root, "resources/images/nut.svg", svg("#00897B"))
        self.sync()
        code, lines = self.apply(env=RELEASE)
        self.assertEqual(code, 0, lines)
        report = json.loads(read(self.root, branding.REPORT_FILE))
        self.assertEqual((report["kind"], report["result"]), ("release", "applied"))
        self.assertEqual((report["skipped_rows"], report["new_orca_images"]), ([], []))
        self.assertEqual(read(self.root, "resources/images/nut.svg"), svg("#00897B").encode())

    def test_post_guard_failure_reverts(self) -> None:
        # Teal left after apply refuses a release (a warning on development).
        self.write_json(branding.COLOURS_FILE, dict(COLOURS, literals=COLOURS["literals"][:1]))
        before = snapshot(self.root)
        code, lines = self.apply(env=RELEASE)
        self.assertEqual(code, 1)
        self.assertTrue(any("G5" in line and "#009688" in line for line in lines), lines)
        self.assertEqual(snapshot(self.root), before)
        report = json.loads(read(self.root, branding.REPORT_FILE))
        self.assertEqual(report["result"], "failed")

    def test_stage_error_reverts(self) -> None:
        class Broken:
            @staticmethod
            def apply(ctx, backup):
                backup("README.md")
                write(ctx.root, "README.md", "half done\n")
                raise branding.BrandingError("boom")

            @staticmethod
            def guards(ctx, phase):
                return []

        code, lines = self.apply(plugins={"product_name": [Broken]})
        self.assertEqual(code, 1)
        self.assertTrue(any("boom" in line for line in lines))
        self.assertEqual(snapshot(self.root), self.original)

    def test_plugins_run_after_the_table_rows(self) -> None:
        seen = []

        class Colours:
            @staticmethod
            def apply(ctx, backup):
                seen.append(read(ctx.root, "src/slic3r/GUI/Widget.cpp"))
                return {"rewritten": 0}

            @staticmethod
            def guards(ctx, phase):
                return []

        self.assertEqual(self.apply(plugins={"colours": [Colours]})[0], 0)
        self.assertIn(b"wxColour(128, 0, 255)", seen[0])
        report = json.loads(read(self.root, branding.REPORT_FILE))
        self.assertEqual(report["stages"]["colours"]["plugin"], {"rewritten": 0})

    def test_report_is_deterministic(self) -> None:
        self.apply()
        first = read(self.root, branding.REPORT_FILE)
        self.apply()
        self.assertEqual(read(self.root, branding.REPORT_FILE), first)
        report = json.loads(first)
        self.assertEqual(report["result"], "applied")
        self.assertEqual(report["counts"]["icons-a-m"], {"rows": 1, "replaced": 1, "skipped": 0, "kept": 0})
        self.assertEqual(report["counts"]["logos"], {"rows": 4, "replaced": 1, "skipped": 1, "kept": 2})

    def test_ci_annotations_and_step_summary(self) -> None:
        summary = self.root / "summary.md"
        lines = []
        env = {"GITHUB_STEP_SUMMARY": str(summary), "GITHUB_REF": "refs/heads/DEV"}
        write(self.root, "resources/images/nut.svg", svg("#00897B"))
        self.assertEqual(apply_module.apply(self.root, ci=True, env=env, out=lines.append, plugins={}), 0)
        self.assertIn("::warning file=resources/images/nut.svg::G4 resources/images/nut.svg new OrcaSlicer image without a row; kept as is (just brand-sync)", lines)
        self.assertIn("info: G3 resources/images/OrcaSlicer_new.svg: dest not in this tree; Cosmyx image skipped", lines)
        text = summary.read_text(encoding="utf-8")
        self.assertIn("### Cosmyx branding: applied (development build)", text)
        self.assertIn("| Group | Rows | Replaced | Kept | Skipped |", text)
        self.assertIn("| icons-a-m | 1 | 1 | 0 | 0 |", text)
        self.assertIn("| logos | 4 | 1 | 2 | 1 |", text)
        self.assertIn("#### New OrcaSlicer images (no row in the branding tables)\n\n- `resources/images/nut.svg`\n", text)
        self.assertIn("- info G3 `resources/images/OrcaSlicer_new.svg` dest not in this tree; Cosmyx image skipped", text)

    def test_check_uses_post_guards_on_a_branded_tree(self) -> None:
        self.apply()
        self.assertFalse(branding.errors(apply_module.check(self.root, {}, {})))
        write(self.root, "src/slic3r/GUI/Extra.cpp", 'auto t = "#009688";\n')
        self.assertTrue(any(f.guard == "G5" and f.level == "warning" for f in apply_module.check(self.root, {}, {})))
        self.assertTrue(any(f.guard == "G5" and f.level == "error" for f in apply_module.check(self.root, RELEASE, {})))


GONE_LITERAL = {"file": "src/slic3r/GUI/Gone.cpp", "old": '"#009688"', "new": '"#8000FF"', "count": 1, "reason": "gone file"}
GONE_PATCH = {"file": "version.inc", "old": "SLIC3R_GONE", "new": "COSMYX_GONE", "count": 1}


class TextRowTest(BrandedTreeCase):
    """Colour literals and product-name patches share the text row rules: a
    stale row is info on every build, another count is a warning on a
    development build and an error on a release build."""

    # A git checkout, as in CI: outside one G7 cannot check and refuses a
    # release build (decision 0122).
    use_git = True

    def findings_of(self, level: str) -> list:
        report = json.loads(read(self.root, branding.REPORT_FILE))
        return [(f["guard"], f["path"]) for f in report["findings"] if f["level"] == level]

    def test_stale_rows_are_info_and_never_fail(self) -> None:
        self.write_json(branding.COLOURS_FILE, dict(COLOURS, literals=[*COLOURS["literals"], GONE_LITERAL]))
        self.write_json(f"{branding.PRODUCT_NAME_DIR}/patches.json", {"schema": 1, "rows": [NAME_PATCH, GONE_PATCH]})
        before = snapshot(self.root)
        for env in ({}, RELEASE):
            with self.subTest(env=env):
                code, lines = self.apply(env=env)
                self.assertEqual(code, 0, lines)
                self.assertIn(("G5", "src/slic3r/GUI/Gone.cpp"), self.findings_of("info"))
                self.assertIn(("G8", "version.inc"), self.findings_of("info"))
                self.assertTrue(any(line.startswith("info: G8 version.inc: stale row skipped: text not found") for line in lines), lines)
                # The rows that match are still applied.
                self.assertIn(b"wxColour(128, 0, 255)", read(self.root, "src/slic3r/GUI/Widget.cpp"))
                self.assertIn(b'"CosmoSlice"', read(self.root, "version.inc"))
                self.assertFalse((self.root / "src/slic3r/GUI/Gone.cpp").exists())
                apply_module.revert(self.root)
                self.assertEqual(snapshot(self.root), before)

    def test_another_count_is_a_development_warning(self) -> None:
        wrong = dict(NAME_PATCH, count=2)
        self.write_json(f"{branding.PRODUCT_NAME_DIR}/patches.json", {"schema": 1, "rows": [wrong]})
        code, lines = self.apply()
        self.assertEqual(code, 0, lines)
        self.assertTrue(any(line.startswith("warning: G8 version.inc:") and "found 1 time(s), expected 2; row not applied" in line for line in lines), lines)
        self.assertEqual([item for item in self.findings_of("warning") if item[0] != "G7"], [("G8", "version.inc")])
        # The mismatched row is not applied; the other stages are.
        self.assertNotIn(b"CosmoSlice", read(self.root, "version.inc"))
        self.assertIn(b"wxColour(128, 0, 255)", read(self.root, "src/slic3r/GUI/Widget.cpp"))

    def test_another_count_refuses_a_release_and_is_listed(self) -> None:
        wrong = dict(COLOURS["literals"][0], count=2)
        self.write_json(branding.COLOURS_FILE, dict(COLOURS, literals=[wrong, COLOURS["literals"][1]]))
        before = snapshot(self.root)
        code, lines = self.apply(env=RELEASE)
        self.assertEqual(code, 1, lines)
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(self.findings_of("error"), [("G5", "src/slic3r/GUI/Widget.cpp")])
        self.assertEqual(json.loads(read(self.root, branding.REPORT_FILE))["result"], "refused")

    def test_teal_left_by_a_skipped_row_follows_the_build_kind(self) -> None:
        # A colour row not applied on a development build leaves its teal: a
        # warning after apply there, an error that refuses a release earlier.
        wrong = dict(COLOURS["literals"][1], count=2)
        self.write_json(branding.COLOURS_FILE, dict(COLOURS, literals=[COLOURS["literals"][0], wrong]))
        code, lines = self.apply()
        self.assertEqual(code, 0, lines)
        self.assertIn(("G5", "src/slic3r/GUI/Widget.cpp"), self.findings_of("warning"))
        self.assertTrue(any("teal #009688 left 1 time(s) after apply" in line for line in lines), lines)

    def test_old_keys_are_a_table_error_everywhere(self) -> None:
        legacy = {"file": "src/slic3r/GUI/Widget.cpp", "find": "wxColour(0, 150, 136)", "replace": "x", "count": 1, "reason": "old"}
        self.write_json(branding.COLOURS_FILE, dict(COLOURS, literals=[legacy]))
        for env in ({}, RELEASE):
            with self.subTest(env=env):
                code, lines = self.apply(env=env)
                self.assertEqual(code, 1, lines)
                self.assertTrue(any(line.startswith("error: G5") and "lacks old, new" in line for line in lines), lines)

    def test_a_row_an_earlier_stage_changed_follows_the_build_kind(self) -> None:
        """apple.svg holds the teal once on the unbranded tree, but the
        overlay replaces it before the colour stage: the row is reported at
        release level, never dropped silently. A release is refused and a
        tree branded before is left branded."""
        overlaid = {"file": "resources/images/apple.svg", "old": "#009688", "new": "#8000FF", "count": 1, "reason": "x"}
        self.write_json(branding.COLOURS_FILE, dict(COLOURS, literals=[*COLOURS["literals"], overlaid]))
        self.commit("tables")
        before = snapshot(self.root)
        code, lines = self.apply()
        self.assertEqual(code, 0, lines)
        self.assertTrue(
            any(line.startswith("warning: G5 resources/images/apple.svg:") and "once the earlier stages had written the file" in line for line in lines),
            lines,
        )
        self.assertIn(("G5", "resources/images/apple.svg"), self.findings_of("warning"))
        branded = snapshot(self.root)
        code, lines = self.apply(env=RELEASE)
        self.assertEqual(code, 1, lines)
        self.assertIn(("G5", "resources/images/apple.svg"), self.findings_of("error"))
        self.assertEqual(json.loads(read(self.root, branding.REPORT_FILE))["result"], "refused")
        self.assertEqual(snapshot(self.root), branded)
        apply_module.revert(self.root)
        self.assertEqual(snapshot(self.root), before)

    def test_a_row_another_stage_changed_on_the_same_file(self) -> None:
        # A colour row rewrites the text the product-name row looks for.
        clash = {"file": "version.inc", "old": '"OrcaSlicer")\nset(SLIC3R_APP_KEY', "new": '"Orca")\nset(SLIC3R_APP_KEY', "count": 1}
        self.write_json(branding.COLOURS_FILE, dict(COLOURS, literals=[*COLOURS["literals"], clash]))
        code, lines = self.apply()
        self.assertEqual(code, 0, lines)
        self.assertIn(("G8", "version.inc"), self.findings_of("warning"))
        self.assertNotIn(b"CosmoSlice", read(self.root, "version.inc"))

    def test_a_row_stale_before_any_write_is_listed_once(self) -> None:
        self.write_json(branding.COLOURS_FILE, dict(COLOURS, literals=[*COLOURS["literals"], GONE_LITERAL]))
        code, lines = self.apply()
        self.assertEqual(code, 0, lines)
        self.assertEqual(self.findings_of("info").count(("G5", "src/slic3r/GUI/Gone.cpp")), 1)

    def test_image_of_a_gone_upstream_file(self) -> None:
        # The dest is gone: the row is skipped, and no file is created.
        (self.root / "resources/images/apple.svg").unlink()
        for env in ({}, RELEASE):
            with self.subTest(env=env):
                code, lines = self.apply(env=env)
                self.assertEqual(code, 0, lines)
                self.assertFalse((self.root / "resources/images/apple.svg").exists())
                self.assertTrue(any("G3" in line and "apple.svg" in line and "skipped" in line for line in lines), lines)
                apply_module.revert(self.root)
                self.assertFalse((self.root / "resources/images/apple.svg").exists())


class StepSummaryMarkdownTest(TreeCase):
    """The step summary is Markdown: a finding's path and message never break
    its layout, and the log lines carry the GitHub escapes."""

    def test_a_multi_line_message_is_a_code_block_and_markup_is_escaped(self) -> None:
        findings = [
            branding.Finding("G5", "warning", "src/a`b.cpp", "first\n- not a bullet\n```"),
            branding.Finding("G5", "info", "src/c.cpp", "<details> & more"),
        ]
        report = {"result": "applied", "kind": "development", "counts": {}, "new_orca_images": ["resources/images/x`y.svg"],
                  "skipped_rows": [], "stages": {}, "findings": [f.as_dict() for f in findings]}
        text = apply_module.step_summary(report)
        self.assertIn("- warning G5 ``src/a`b.cpp``\n\n  ````text\n  first\n  - not a bullet\n  ```\n  ````\n", text)
        self.assertIn("- info G5 `src/c.cpp` &lt;details&gt; &amp; more\n", text)
        self.assertIn("- ``resources/images/x`y.svg``\n", text)

    def test_the_log_escapes_annotations_and_plain_lines(self) -> None:
        self.assertEqual(
            apply_module.annotation(branding.Finding("G6", "error", "a,b/c:d", "50%\r\nnext")),
            "::error file=a%2Cb/c%3Ad::G6 a,b/c:d 50%25%0D%0Anext",
        )
        self.assertEqual(apply_module.annotation(branding.Finding("G7", "warning", "", "x")), "::warning::G7  x")
        self.assertEqual(apply_module.workflow_data("a\n::error::b"), "a%0A::error::b")


class MalformedStateMessageTest(TreeCase):
    """A state file of the wrong shape stops the command line with exit 2 and
    a message naming the file and the way out."""

    def run_cli(self, *args: str) -> tuple:
        lines = []
        with without_brand_env():
            code = cli.main(["--root", str(self.root), *args], out=lines.append)
        return code, lines

    def test_each_wrong_shape_names_the_state_file(self) -> None:
        shapes = (
            "not json",
            [],
            {"files": {}},
            {"schema": 1, "files": {"README.md": {"created": "no"}}},
            {"schema": 1, "files": {"../outside": {"created": False}}},
        )
        for data in shapes:
            with self.subTest(data=data):
                write(self.root, f"{branding.STATE_DIR}/state.json", data if isinstance(data, str) else json.dumps(data))
                for command in ("revert", "apply", "check"):
                    code, lines = self.run_cli(command)
                    self.assertEqual(code, 2, (command, lines))
                    self.assertIn(f"{branding.STATE_DIR}/state.json is malformed", lines[-1])
                    self.assertIn(f"then delete {branding.STATE_DIR}", lines[-1])

    def test_a_well_formed_state_still_reverts(self) -> None:
        self.apply()
        self.assertEqual(self.run_cli("revert")[0], 0)


class GitCleanTest(BrandedTreeCase):
    use_git = True

    def setUp(self) -> None:
        super().setUp()
        self.commit("tables")

    def test_tree_is_clean_after_apply_and_hide(self) -> None:
        self.assertEqual(self.apply()[0], 0)
        self.assertNotEqual(git(self.root, "diff", "--quiet", "HEAD").returncode, 0)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(worktree_clean.hide(self.root), 0)
        self.assertEqual(git(self.root, "diff", "--quiet", "HEAD").returncode, 0)

    def test_revert_after_hide_restores_and_unhides(self) -> None:
        self.apply()
        with redirect_stdout(io.StringIO()):
            worktree_clean.hide(self.root)
        apply_module.revert(self.root)
        self.assertEqual(snapshot(self.root), self.original)
        self.assertEqual(worktree_clean.hidden_files(self.root), [])
        self.assertEqual(git(self.root, "status", "--porcelain").stdout, b"")

    def test_failing_git_is_reported_with_its_message(self) -> None:
        # A container workspace git does not trust fails every call with exit
        # 128; the warning carries git's text instead of passing silently.
        failed = subprocess.CompletedProcess([], 128, stdout=b"", stderr=b"fatal: detected dubious ownership")
        err = io.StringIO()
        with mock.patch.object(apply_module.subprocess, "run", return_value=failed), redirect_stderr(err):
            apply_module.clear_skip_worktree(self.root, ["README.md"])
        self.assertIn("git ls-files -v failed", err.getvalue())
        self.assertIn("fatal: detected dubious ownership", err.getvalue())

    def test_sync_refuses_a_branded_tree(self) -> None:
        self.apply()
        lines = []
        self.assertEqual(cli.main(["--root", str(self.root), "sync"], out=lines.append), 2)
        self.assertIn("brand-revert", lines[0])


class OutsideGitTest(BrandedTreeCase):
    def test_clear_skip_worktree_is_silent_outside_git(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            apply_module.clear_skip_worktree(self.root, ["README.md"])
        self.assertEqual(err.getvalue(), "")


class CliTest(TreeCase):
    def run_cli(self, *args):
        lines = []
        # The command line reads os.environ: run it without the build-kind variables.
        with without_brand_env():
            return cli.main(["--root", str(self.root), *args], out=lines.append), lines

    def test_commands(self) -> None:
        self.assertEqual(self.run_cli("check")[0], 0)
        self.assertEqual(self.run_cli("render", "--check")[0], 0)
        write(self.root, f"{branding.TABLES_DIR}/web.md", "stale\n")
        self.assertEqual(self.run_cli("render", "--check")[0], 1)
        code, lines = self.run_cli("check")
        self.assertEqual(code, 0, lines)
        self.assertIn(f"warning: G6 {branding.TABLES_DIR}/web.md: review table is out of date (just brand-table)", lines)
        self.assertEqual(self.run_cli("render")[0], 0)
        self.assertEqual(self.run_cli("sync")[0], 0)
        self.assertEqual(self.run_cli("apply")[0], 0)
        self.assertEqual(self.run_cli("revert")[0], 0)

    def test_removed_commands_are_unknown(self) -> None:
        # `mode` came back as the CI's bridge (decision 0263); see test_branding_mode.py.
        for command in (["validate", "logos", "--i-am-the-user"], ["refresh", "logos"], ["check", "--mode", "tolerant"]):
            with self.subTest(command=command[0]), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    self.run_cli(*command)
                self.assertEqual(raised.exception.code, 2)


class RealTreeTest(unittest.TestCase):
    """Apply the committed tables to a scratch copy of the files they name."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        copy_real_tree(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_committed_tables_apply_and_revert(self) -> None:
        before = snapshot(self.root)
        lines = []
        code = apply_module.apply(self.root, env=DEV, out=lines.append)
        self.assertEqual(code, 0, "\n".join(lines))
        self.assertFalse([line for line in lines if line.startswith("error")])
        apply_module.revert(self.root)
        self.assertEqual(snapshot(self.root), before)

    def test_a_vendored_logo_applies_and_reverts(self) -> None:
        target = "resources/images/OrcaSlicer.svg"
        write(self.root, f"{branding.BRAND_DIR}/vendored/logo.svg", svg("#8000FF", 64))
        current = manifest.load(self.root)
        rows = [dict(row, src="vendored/logo.svg") if row["dest"] == target else row for row in current.groups["logos"]]
        manifest.save(self.root, manifest.Manifest(dict(current.groups, logos=rows)))
        render.write(self.root, manifest.load(self.root))
        before = snapshot(self.root)
        self.assertEqual(apply_module.apply(self.root, env=DEV, out=lambda _: None), 0)
        self.assertEqual(read(self.root, target), svg("#8000FF", 64).encode())
        apply_module.revert(self.root)
        self.assertEqual(snapshot(self.root), before)


class CrlfRealTreeTest(unittest.TestCase):
    """A Windows checkout (core.autocrlf) of the real tree brands exactly like
    an LF one, keeps CRLF in every file it patches, and reverts byte for byte."""

    # True when this checkout already holds CRLF (Windows, core.autocrlf).
    checkout_crlf = False

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.lf = Path(self._tmp.name) / "lf"
        self.crlf = Path(self._tmp.name) / "crlf"
        copy_real_tree(self.lf)
        copy_real_tree(self.crlf)
        if self.checkout_crlf:
            to_crlf(self.lf)
            to_crlf(self.crlf)
        # Start from true LF copies whatever this checkout holds, so the CRLF
        # copy below really differs from the LF one.
        to_lf(self.lf)
        to_lf(self.crlf)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_crlf_tree_applies_like_lf(self) -> None:
        converted = to_crlf(self.crlf)
        self.assertTrue(converted)
        before = snapshot(self.crlf)
        for root in (self.lf, self.crlf):
            lines = []
            code = apply_module.apply(root, env=DEV, out=lines.append)
            self.assertEqual(code, 0, f"{root.name}:\n" + "\n".join(lines))
        lf_after, crlf_after = lf_snapshot(self.lf), lf_snapshot(self.crlf)
        self.assertEqual(sorted(crlf_after), sorted(lf_after))
        differ = [relative for relative in lf_after if crlf_after[relative] != lf_after[relative]]
        self.assertEqual(differ, [], "branded content differs between the LF and CRLF trees")
        after = snapshot(self.crlf)
        patched = [relative for relative in converted if after[relative] != before[relative]]
        if (REPO_ROOT / branding.COLOURS_FILE).is_file() or (REPO_ROOT / branding.PRODUCT_NAME_DIR).is_dir():
            # The text stages exist on this branch: they must have patched files.
            self.assertTrue(patched)
        mixed = [relative for relative in converted if after[relative].count(b"\n") != after[relative].count(b"\r\n")]
        self.assertEqual(mixed, [], "mixed line endings after apply")
        apply_module.revert(self.crlf)
        self.assertEqual(snapshot(self.crlf), before)


class CrlfRealTreeFromCrlfCheckoutTest(CrlfRealTreeTest):
    """The same test run from a checkout that is already CRLF, as on the
    Windows runners: the copies must still start as true LF and true CRLF."""

    checkout_crlf = True


class PipelineFailureTest(TreeCase):
    """Whatever stops a stage, the pipeline leaves the tree as it found it and
    can always be reverted."""

    use_git = False

    def setUp(self) -> None:
        super().setUp()
        self.write_json(
            f"{branding.PRODUCT_NAME_DIR}/patches.json",
            {
                "schema": 1,
                "rows": [
                    {"file": "README.md", "old": "OrcaSlicer", "new": "CosmoSlice", "count": 1, "reason": "t"},
                    {
                        "file": "version.inc",
                        "old": 'SLIC3R_APP_NAME "OrcaSlicer"',
                        "new": 'SLIC3R_APP_NAME "CosmoSlice"',
                        "count": 1,
                        "reason": "t",
                    },
                ],
            },
        )
        self.original = snapshot(self.root)

    def test_unexpected_stage_error_reverts(self) -> None:
        """A stage that fails with anything but BrandingError or OSError (a
        plugin bug: KeyError, ValueError, UnicodeError) is a refused apply:
        exit 1, and the files already written are reverted."""

        class Buggy:
            @staticmethod
            def apply(ctx, backup):
                return {}["missing key"]

            @staticmethod
            def guards(ctx, phase):
                return []

        try:
            code, _ = self.apply(plugins={"product_name": [Buggy]})
        except KeyError:
            code = None
        self.assertEqual(code, 1)
        self.assertEqual(snapshot(self.root), self.original)

    def test_interrupted_revert_can_be_resumed(self) -> None:
        """revert restores and deletes the backups one by one: a revert
        interrupted after the first file can be run again and finishes the
        restore."""
        code, lines = self.apply()
        self.assertEqual(code, 0, lines)
        real_copy = shutil.copy2
        calls = []

        def flaky(source, destination, *args, **kwargs):
            calls.append(source)
            if len(calls) == 2:
                raise OSError("disk went away")
            return real_copy(source, destination, *args, **kwargs)

        with mock.patch.object(apply_module.shutil, "copy2", flaky):
            with self.assertRaises(OSError):
                apply_module.revert(self.root)
        apply_module.revert(self.root)
        self.assertEqual(snapshot(self.root), self.original)


class RefusedApplyKeepsTheBrandedTreeTest(TreeCase):
    """Nothing is written when a pre-guard fails: a malformed table (G6, an
    error on every build) refuses the apply before the restore, so the last
    apply's branded tree stays as it is."""

    def test_a_table_error_does_not_revert_a_branded_tree(self) -> None:
        self.add_image("resources/images/apple.svg", svg("#8000FF"))
        self.assertEqual(self.apply(env=DEV)[0], 0)
        branded = snapshot(self.root)
        # A malformed colours table: a G6 error on every build.
        write(self.root, branding.COLOURS_FILE, "{ not json")
        branded[branding.COLOURS_FILE] = (self.root / branding.COLOURS_FILE).read_bytes()
        code, lines = self.apply(env=DEV)
        self.assertEqual(code, 1, lines)
        self.assertIn("refused", lines[-1])
        self.assertTrue(apply_module.State(self.root).active, "a refused apply reverted the branded tree")
        self.assertEqual(snapshot(self.root), branded)


class RefusedApplyKeepsTheFilesHiddenTest(TreeCase):
    """The CI brands the tree, then `worktree_clean.py hide` sets skip-worktree
    on the edited files so the build is not marked "-dirty". An apply refused
    after the restore writes the branded bytes back and keeps them hidden:
    `git diff --quiet HEAD` passes and `worktree_clean.py show` and
    `unhide` know the files."""

    use_git = True

    def test_a_refused_apply_keeps_the_branded_files_hidden(self) -> None:
        self.add_image("resources/images/apple.svg", svg("#8000FF"))
        self.commit("cosmyx image")
        self.assertEqual(self.apply()[0], 0)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(worktree_clean.hide(self.root), 0)
        hidden = worktree_clean.hidden_files(self.root)
        self.assertIn(b"resources/images/apple.svg", hidden)
        # A new teal OrcaSlicer image without a row: G4, an error on a
        # release build, found only after the restore.
        write(self.root, "resources/images/new_logo.svg", svg("#009688"))
        code, lines = self.apply(env=RELEASE)
        self.assertEqual(code, 1, lines)
        self.assertTrue(apply_module.State(self.root).active)
        self.assertEqual(worktree_clean.hidden_files(self.root), hidden)
        self.assertEqual(git(self.root, "diff", "--quiet", "HEAD").returncode, 0, "a refused apply left the tree dirty")


class MalformedStateTest(TreeCase):
    """A state file that is valid JSON but not the engine's shape (a list, a
    `files` that is not an object, an entry that is not an object) is a usage
    error, exit 2, on `revert` and `apply`, never a traceback exiting 1 (the
    exit code of a guard failure)."""

    def run_cli(self, *args: str) -> int:
        lines = []
        with without_brand_env():
            code = cli.main(["--root", str(self.root), *args], out=lines.append)
        return code

    def write_state(self, data) -> None:
        write(self.root, f"{branding.STATE_DIR}/state.json", json.dumps(data))

    def test_a_list_state_is_a_usage_error_on_revert(self) -> None:
        self.write_state([])
        self.assertEqual(self.run_cli("revert"), 2)

    def test_a_list_of_files_is_a_usage_error_on_apply(self) -> None:
        self.write_state({"schema": 1, "files": []})
        self.assertEqual(self.run_cli("apply"), 2)

    def test_an_entry_that_is_not_an_object_is_a_usage_error(self) -> None:
        self.write_state({"schema": 1, "files": {"README.md": True}})
        self.assertEqual(self.run_cli("revert"), 2)


if __name__ == "__main__":
    unittest.main()
