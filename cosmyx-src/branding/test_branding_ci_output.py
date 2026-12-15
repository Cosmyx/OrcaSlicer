"""Tests of the GitHub annotations `apply --ci` prints: each finding is one
workflow command, with its data and its path escaped as GitHub requires."""

from __future__ import annotations

import unittest

from branding_fixture import DEV, TreeCase, apply_module, branding


class WarningPlugin:
    """A colours plugin whose pre guard returns one warning with `path` and
    `message`, and whose stage writes nothing."""

    def __init__(self, path: str, message: str):
        self.path, self.message = path, message

    def apply(self, ctx, backup) -> dict:
        return {}

    def guards(self, ctx, phase: str) -> list:
        if phase != "pre":
            return []
        return [branding.Finding("G5", "warning", self.path, self.message)]


class CiAnnotationEscapingTest(TreeCase):
    """`apply --ci` prints `::warning file=<path>::<message>` with the data
    escaped (`%` as %25, CR as %0D, LF as %0A) and the path, a property value,
    also escaping `:` as %3A and `,` as %2C. A multi-line message (git's own
    errors, such as the "dubious ownership" refusal G7 reports, span several
    lines) stays one annotation, and no later line is read as a workflow
    command of its own."""

    def ci_lines(self, path: str, message: str) -> list:
        self.write_json(branding.COLOURS_FILE, {"schema": 1})
        lines = []
        plugins = {"colours": [WarningPlugin(path, message)], "product_name": []}
        apply_module.apply(self.root, ci=True, env=DEV, out=lines.append, plugins=plugins)
        return lines

    def test_a_multi_line_message_stays_one_annotation(self) -> None:
        lines = self.ci_lines("src/a.cpp", "first line\n::error::injected")
        self.assertNotIn("::error::injected", lines)
        self.assertTrue(any(line.startswith("::warning") and "first line%0A::error::injected" in line for line in lines), lines)

    def test_a_percent_in_the_message_is_escaped(self) -> None:
        lines = self.ci_lines("src/a.cpp", "100%0A done")
        self.assertTrue(any(line.startswith("::warning") and "100%250A done" in line for line in lines), lines)

    def test_a_comma_or_colons_in_the_path_are_escaped(self) -> None:
        lines = self.ci_lines("src/a,b::c.cpp", "message")
        self.assertTrue(any(line.startswith("::warning file=src/a%2Cb%3A%3Ac.cpp::") for line in lines), lines)


if __name__ == "__main__":
    unittest.main()
