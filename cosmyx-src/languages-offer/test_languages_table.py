"""The table of offered UI languages agrees with the catalogues.

UiLocaleTable.inc names a catalogue folder per row. An Upstream row's folder
is one Orca ships in localization/i18n; a Cosmyx row's folder is one of the
catalogues the languages feature adds (cosmyx-src/languages/addition/
OrcaSlicer_<folder>.po), which its build step copies into
localization/i18n/<folder>. The tests hold before and after
that step has run.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
TABLE = HERE / "UiLocaleTable.inc"
ORCA_I18N = REPO_ROOT / "localization" / "i18n"
ADDITION = REPO_ROOT / "cosmyx-src" / "languages" / "addition"

ROW = re.compile(
    r'^COSMYX_UI_LOCALE\("(?P<code>[^"]*)",\s*(?P<wx_id>\w+),\s*"(?P<catalog>[^"]*)",\s*(?P<source>\w+),'
    r'\s*"(?P<seed>[^"]*)",\s*"(?P<name>[^"]*)",\s*(?P<rtl>\w+),\s*(?P<script>\w+),\s*"(?P<plural>[^"]*)"\)\s*$')

# The Orca languages Cosmyx does not offer: their catalogues stay shipped.
HIDDEN = {"ca", "cs", "eu", "hu", "lt", "pt_BR", "ru", "th", "tr"}


def table_rows() -> list[dict[str, str]]:
    rows = []
    for line in TABLE.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("//"):
            continue
        match = ROW.match(line)
        if match is None:
            raise AssertionError(f"not a table row: {line!r}")
        rows.append(match.groupdict())
    return rows


def folders(root: Path) -> set[str]:
    return {entry.name for entry in root.iterdir() if entry.is_dir()}


def added_languages() -> set[str]:
    """The languages of the flat addition/OrcaSlicer_<lang>.po catalogues."""
    return {po.name[len("OrcaSlicer_"):-len(".po")] for po in ADDITION.glob("OrcaSlicer_*.po")}


def plural_forms_header(po: Path) -> str:
    match = re.search(r'^"Plural-Forms: (.*?)\\n"$', po.read_text(encoding="utf-8"), re.MULTILINE)
    if match is None:
        raise AssertionError(f"no Plural-Forms header in {po}")
    return match.group(1)


class TableTests(unittest.TestCase):
    def test_every_non_comment_line_is_a_row_and_codes_are_sorted(self) -> None:
        codes = [row["code"] for row in table_rows()]
        self.assertEqual(len(codes), 22)
        self.assertEqual(codes, sorted(codes))

    def test_upstream_rows_use_a_catalogue_orca_ships(self) -> None:
        for row in table_rows():
            if row["source"] != "Upstream":
                continue
            with self.subTest(code=row["code"]):
                self.assertTrue((ORCA_I18N / row["catalog"] / f"OrcaSlicer_{row['catalog']}.po").is_file())
                self.assertNotIn(row["catalog"], added_languages())

    def test_cosmyx_rows_are_exactly_the_added_catalogues(self) -> None:
        cosmyx = {row["catalog"] for row in table_rows() if row["source"] == "Cosmyx"}
        self.assertEqual(cosmyx, added_languages())
        for row in table_rows():
            if row["source"] == "Cosmyx":
                with self.subTest(code=row["code"]):
                    self.assertEqual(row["catalog"], row["code"])

    def test_cosmyx_rows_carry_the_plural_forms_of_their_catalogue(self) -> None:
        for row in table_rows():
            if row["source"] != "Cosmyx":
                continue
            with self.subTest(code=row["code"]):
                po = ADDITION / f"OrcaSlicer_{row['catalog']}.po"
                self.assertEqual(row["plural"], plural_forms_header(po))

    def test_seeds_name_an_orca_catalogue(self) -> None:
        for row in table_rows():
            if row["seed"]:
                with self.subTest(code=row["code"]):
                    self.assertTrue((ORCA_I18N / row["seed"]).is_dir())

    def test_only_the_hidden_orca_languages_are_left_out(self) -> None:
        # English is offered as en_GB; Orca's "en" folder holds the source
        # English, which needs no row.
        offered = {row["catalog"] for row in table_rows()}
        orca = folders(ORCA_I18N) - added_languages()
        self.assertEqual(orca - offered - {"en"}, HIDDEN)


if __name__ == "__main__":
    unittest.main()
