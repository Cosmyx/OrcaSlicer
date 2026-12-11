"""Breaker tests, round 10, of the branding engine: the tree file check.

Each test reproduces a hole found while attacking the round-9 fix
(`readable_tree_file`, used by the literal scope paths of `scope_files`) and
fails until the engine is fixed.
"""

from __future__ import annotations

import unicodedata
import unittest

from branding_fixture import TreeCase, guards, svg, write


class LiteralScopeSpellingTest(TreeCase):
    """`readable_tree_file` promises a regular file of the tree, and
    `scope_files` returns its argument as the file's tree path. But the check
    opens the path as written: a case-insensitive or normalisation-insensitive
    disk (macOS, Windows) opens `Teal.svg` for `teal.svg`, or an NFC name for
    the NFD entry, while Linux does not. A literal scope with another spelling
    is then read on one OS and not on another, and when a glob scope also
    matches the file, the same file is scanned twice under two names, so G5
    counts its teal twice and no `allow_residue` row (keyed on the real name)
    matches the second one. `spelled_as_on_disk` exists for this and is not
    used here."""

    def test_a_literal_scope_with_another_case_reads_nothing(self) -> None:
        write(self.root, "brand/teal.svg", svg("#009688"))
        for scope in ("brand/Teal.svg", "Brand/teal.svg"):
            with self.subTest(scope=scope):
                self.assertEqual(guards.scope_files(self.root, [scope]), [])

    def test_a_file_matched_by_a_glob_and_a_miscased_literal_is_listed_once(self) -> None:
        write(self.root, "brand/teal.svg", svg("#009688"))
        self.assertEqual(guards.scope_files(self.root, ["brand/*.svg", "brand/TEAL.svg"]), ["brand/teal.svg"])

    def test_a_literal_scope_in_another_unicode_form_reads_nothing(self) -> None:
        name = unicodedata.normalize("NFD", "café.svg")
        write(self.root, f"brand/{name}", svg("#009688"))
        scope = "brand/" + unicodedata.normalize("NFC", name)
        self.assertEqual(guards.scope_files(self.root, [scope]), [])


if __name__ == "__main__":
    unittest.main()
