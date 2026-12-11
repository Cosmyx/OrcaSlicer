"""Tests of the branding mode bridge (decision 0263).

The Cosmyx CI asks the engine for a mode (`cli.py mode`, whose last stdout
line must be `strict` or `tolerant`) and exports COSMYX_BRAND_MODE, `strict`
in release mode. The engine has no mode of its own (decision 0238): `mode`
always answers `tolerant`, and COSMYX_BRAND_MODE only raises the build to the
release level. `strict` makes it a release build whatever the ref; `tolerant`
or unset keeps the ref rule; any other value is refused.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

from branding_fixture import COSMYX_DIR, TreeCase, branding, cli, svg, write

DEV_REF = {"GITHUB_REF": "refs/heads/DEV"}
RELEASE_REF = {"GITHUB_REF": "refs/heads/release/2.6"}
PULL_REQUEST = {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_REF": "refs/pull/3/merge"}
STRICT = {"COSMYX_BRAND_MODE": "strict"}
TOLERANT = {"COSMYX_BRAND_MODE": "tolerant"}
# Variables that set the build kind, dropped from the process environment so
# the command line tests do not depend on the runner's own values.
KIND_VARIABLES = ("COSMYX_BRAND_MODE", "COSMYX_BRAND_REF", "GITHUB_REF", "GITHUB_EVENT_NAME")


def environment(**values: str) -> dict:
    env = {key: value for key, value in os.environ.items() if key not in KIND_VARIABLES}
    env.update(values)
    return env


class ModeKindTest(unittest.TestCase):
    def test_strict_makes_a_release_build_on_any_ref(self) -> None:
        for env in ({}, DEV_REF, PULL_REQUEST, {"COSMYX_BRAND_REF": "refs/heads/DEV"}):
            with self.subTest(env=env):
                self.assertEqual(branding.ref_kind({**env, **STRICT}), "release")

    def test_tolerant_or_unset_keeps_the_ref_rule(self) -> None:
        for mode in ({}, TOLERANT, {"COSMYX_BRAND_MODE": ""}):
            for env, expected in ((DEV_REF, "development"), (PULL_REQUEST, "development"), (RELEASE_REF, "release"),
                                  ({"COSMYX_BRAND_REF": "refs/tags/v1"}, "release")):
                with self.subTest(mode=mode, env=env):
                    self.assertEqual(branding.ref_kind({**env, **mode}), expected)

    def test_surrounding_spaces_are_ignored(self) -> None:
        self.assertEqual(branding.ref_kind({**DEV_REF, "COSMYX_BRAND_MODE": " strict\n"}), "release")

    def test_ref_override_spaces_are_ignored(self) -> None:
        # Same rule as the mode: a padded override is read as its ref, a blank one as unset.
        for override in (" refs/tags/v1", "refs/heads/release/2.6\n", "\trefs/tags/v1 "):
            with self.subTest(override=override):
                self.assertEqual(branding.ref_kind({**DEV_REF, "COSMYX_BRAND_REF": override}), "release")
        self.assertEqual(branding.ref_kind({**RELEASE_REF, "COSMYX_BRAND_REF": "  "}), "release")
        self.assertEqual(branding.ref_kind({**DEV_REF, "COSMYX_BRAND_REF": " refs/heads/DEV "}), "development")

    def test_another_value_is_refused(self) -> None:
        for value in ("Strict", "loose", "release", "dev", "strict,tolerant"):
            with self.subTest(value=value):
                with self.assertRaises(branding.BrandingError) as raised:
                    branding.ref_kind({**DEV_REF, "COSMYX_BRAND_MODE": value})
                self.assertIn("COSMYX_BRAND_MODE", str(raised.exception))
                self.assertIn(repr(value), str(raised.exception))


class ModeGuardLevelTest(TreeCase):
    def test_strict_turns_a_new_orca_image_into_an_error_on_a_dev_ref(self) -> None:
        write(self.root, "resources/images/nut.svg", svg("#00897B"))
        for env, level in ((DEV_REF, "warning"), ({**DEV_REF, **TOLERANT}, "warning"), ({**DEV_REF, **STRICT}, "error"),
                           ({**RELEASE_REF, **TOLERANT}, "error")):
            with self.subTest(env=env):
                self.assertEqual([f.level for f in self.findings(env=env, guard="G4")], [level])

    def test_strict_refuses_apply_on_a_dev_ref(self) -> None:
        write(self.root, "resources/images/nut.svg", svg("#00897B"))
        self.assertEqual(self.apply(env=DEV_REF)[0], 0)
        from branding import apply as apply_module
        apply_module.revert(self.root)
        code, lines = self.apply(env={**DEV_REF, **STRICT})
        self.assertEqual(code, 1, lines)

    def test_a_bad_value_stops_the_command_line(self) -> None:
        lines = []
        with mock.patch.dict(os.environ, environment(COSMYX_BRAND_MODE="loose"), clear=True):
            code = cli.main(["--root", str(self.root), "check"], out=lines.append)
        self.assertEqual(code, 2)
        self.assertTrue(any("COSMYX_BRAND_MODE" in line for line in lines), lines)


class ModeCommandTest(TreeCase):
    def test_mode_prints_tolerant(self) -> None:
        for values in ({}, {"COSMYX_BRAND_MODE": "strict"}, {"GITHUB_REF": "refs/heads/release/2.6"}):
            with self.subTest(env=values):
                lines = []
                with mock.patch.dict(os.environ, environment(**values), clear=True):
                    code = cli.main(["--root", str(self.root), "mode"], out=lines.append)
                self.assertEqual(code, 0)
                self.assertEqual(lines, ["tolerant"])

    def test_mode_writes_nothing(self) -> None:
        before = sorted(path.relative_to(self.root) for path in self.root.rglob("*"))
        with mock.patch.dict(os.environ, environment(), clear=True):
            self.assertEqual(cli.main(["--root", str(self.root), "mode"], out=lambda line: None), 0)
        self.assertEqual(sorted(path.relative_to(self.root) for path in self.root.rglob("*")), before)

    def test_script_prints_tolerant_as_its_last_line(self) -> None:
        # The CI's own call: `python cli.py mode`, last stdout line, exit 0.
        done = subprocess.run(
            [sys.executable, str(COSMYX_DIR / "branding" / "cli.py"), "mode"],
            env=environment(PYTHONDONTWRITEBYTECODE="1"), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", timeout=60, check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([line.strip() for line in done.stdout.splitlines() if line.strip()][-1], "tolerant")

    def test_mode_takes_no_option(self) -> None:
        with redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                cli.main(["--root", str(self.root), "mode", "--strict"])
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
