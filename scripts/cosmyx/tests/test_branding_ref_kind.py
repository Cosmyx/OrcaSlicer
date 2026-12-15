"""Tests of the build kind (`branding.ref_kind`): release/* branches and v*
tags are release builds, everything else, pull requests included, is a
development build. `COSMYX_BRAND_REF` overrides the GitHub variables, and the
`mode` command and COSMYX_BRAND_MODE of the archived CI are gone (decision
0268)."""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr

from branding_fixture import TreeCase, branding, cli, without_brand_env

DEV_REF = {"GITHUB_REF": "refs/heads/DEV_V8"}
RELEASE_REF = {"GITHUB_REF": "refs/heads/release/2.6"}
PULL_REQUEST = {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_REF": "refs/pull/3/merge"}


class RefKindTest(unittest.TestCase):
    def test_the_ref_rule(self) -> None:
        cases = (
            ({}, "development"),
            (DEV_REF, "development"),
            (PULL_REQUEST, "development"),
            ({**PULL_REQUEST, "GITHUB_REF": "refs/heads/release/2.6"}, "development"),
            (RELEASE_REF, "release"),
            ({"GITHUB_REF": "refs/tags/v2.5.3"}, "release"),
            ({"COSMYX_BRAND_REF": "refs/tags/v1"}, "release"),
            ({**RELEASE_REF, "COSMYX_BRAND_REF": "refs/heads/DEV_V8"}, "development"),
        )
        for env, expected in cases:
            with self.subTest(env=env):
                self.assertEqual(branding.ref_kind(env), expected)

    def test_ref_override_spaces_are_ignored(self) -> None:
        # A padded override is read as its ref, a blank one as unset.
        for override in (" refs/tags/v1", "refs/heads/release/2.6\n", "\trefs/tags/v1 "):
            with self.subTest(override=override):
                self.assertEqual(branding.ref_kind({**DEV_REF, "COSMYX_BRAND_REF": override}), "release")
        self.assertEqual(branding.ref_kind({**DEV_REF, "COSMYX_BRAND_REF": " refs/heads/DEV_V8 "}), "development")

    def test_a_blank_ref_override_does_not_hide_a_release_ref(self) -> None:
        for blank in (" ", "\n", "\r\n", "\t", ""):
            for ref in ("refs/tags/v1", "refs/heads/release/2.6"):
                with self.subTest(override=blank, ref=ref):
                    self.assertEqual(branding.ref_kind({"COSMYX_BRAND_REF": blank, "GITHUB_REF": ref}), "release")

    def test_the_archived_mode_variable_is_ignored(self) -> None:
        # COSMYX_BRAND_MODE was the archived CI's bridge (decision 0263); no
        # value of it changes the build kind any more.
        for value in ("strict", "tolerant", "loose"):
            with self.subTest(value=value):
                self.assertEqual(branding.ref_kind({**DEV_REF, "COSMYX_BRAND_MODE": value}), "development")


class ModeCommandIsGoneTest(TreeCase):
    def test_mode_is_an_unknown_command(self) -> None:
        with without_brand_env(), redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                cli.main(["--root", str(self.root), "mode"], out=lambda line: None)
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
