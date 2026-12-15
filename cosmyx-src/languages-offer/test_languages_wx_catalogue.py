"""Every UI language loads its own catalogue under wxWidgets 3.3.2 (DECISION.md).

GUI_App::load_language() hands wxTranslations::SetLanguage() the wxLanguage of
the row's `wx id` column of UiLocaleTable.inc (test_languages_glue.py pins
that glue). wxTranslations then keeps
wxUILocale::GetLanguageCanonicalName() of that id and accepts only an
available catalogue folder equal to it or to its part before '_'
(src/common/translation.cpp, SetLanguage and DoGetBestAvailableTranslation).
So each row's wx id must have a canonical name matching its catalogue folder,
or the selector lists a language whose UI stays in English, silently, since
the return value of AddCatalog() is not checked.

wxWidgets 3.3 gives the bare-language ids a bare canonical name
(wxLANGUAGE_DANISH is "da", wxLANGUAGE_PORTUGUESE "pt"; wxWidgets 3.2 used
"da_DK" and so on), so a catalogue folder that carries the region (da_DK,
el_GR, fi_FI, ga_IE, nb_NO, pt_PT...) needs the region id.

The canonical names below are copied from include/wx/private/lang_info.h of
wxWidgets 3.3.2, commit b44c39c100975a0ac0e46f937aa3f3eae5e18631 of
Orca-deps-wxWidgets, the version deps/wxWidgets/wxWidgets.cmake pins. The
wxWidgets code is not built by the script test runner, hence the pinned copy:
a new row, or a wxWidgets update, must refresh it from that file.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
TABLE = HERE / "UiLocaleTable.inc"
WX_CMAKE = REPO_ROOT / "deps" / "wxWidgets" / "wxWidgets.cmake"
PINNED_WX_COMMIT = "b44c39c100975a0ac0e46f937aa3f3eae5e18631"

# wxLanguageInfo::CanonicalName of the wx ids the table uses and of their bare
# or region variants (lang_info.h of the commit above). CHINESE_SIMPLIFIED and
# CHINESE_TRADITIONAL are aliases of CHINESE_CHINA and CHINESE_TAIWAN
# (include/wx/language.h).
WX_3_3_2_CANONICAL_NAME = {
    "CHINESE_CHINA": "zh_CN",
    "CHINESE_HONGKONG": "zh_HK",
    "CHINESE_SIMPLIFIED": "zh_CN",
    "CHINESE_TAIWAN": "zh_TW",
    "CHINESE_TRADITIONAL": "zh_TW",
    "DANISH": "da",
    "DANISH_DENMARK": "da_DK",
    "DUTCH": "nl",
    "DUTCH_BELGIAN": "nl_BE",
    "DUTCH_NETHERLANDS": "nl_NL",
    "ENGLISH": "en",
    "ENGLISH_UK": "en_GB",
    "ENGLISH_US": "en_US",
    "FINNISH": "fi",
    "FINNISH_FINLAND": "fi_FI",
    "FRENCH": "fr",
    "FRENCH_FRANCE": "fr_FR",
    "GERMAN": "de",
    "GERMAN_GERMANY": "de_DE",
    "GREEK": "el",
    "GREEK_GREECE": "el_GR",
    "IRISH": "ga",
    "IRISH_IRELAND": "ga_IE",
    "ITALIAN": "it",
    "ITALIAN_ITALY": "it_IT",
    "JAPANESE": "ja",
    "JAPANESE_JAPAN": "ja_JP",
    "KOREAN": "ko",
    "KOREAN_KOREA": "ko_KR",
    "NORWEGIAN_BOKMAL": "nb",
    "NORWEGIAN_BOKMAL_NORWAY": "nb_NO",
    "POLISH": "pl",
    "POLISH_POLAND": "pl_PL",
    "PORTUGUESE": "pt",
    "PORTUGUESE_PORTUGAL": "pt_PT",
    "SPANISH": "es",
    "SPANISH_SPAIN": "es_ES",
    "SWEDISH": "sv",
    "SWEDISH_SWEDEN": "sv_SE",
    "UKRAINIAN": "uk",
    "UKRAINIAN_UKRAINE": "uk_UA",
    "VIETNAMESE": "vi",
    "VIETNAMESE_VIETNAM": "vi_VN",
}

ROW = re.compile(r'^COSMYX_UI_LOCALE\("([^"]*)",\s*(\w+),\s*"([^"]*)"', re.MULTILINE)


def table_rows() -> list[tuple[str, str, str]]:
    """(code, wx_id, catalog) of every row of the table."""
    rows = ROW.findall(TABLE.read_text(encoding="utf-8"))
    if not rows:
        raise AssertionError(f"no COSMYX_UI_LOCALE row in {TABLE}")
    return rows


def wx_finds_catalog(wx_language: str, catalog: str) -> bool:
    """Whether wxTranslations 3.3.2, set to the canonical name `wx_language`,
    picks the catalogue folder `catalog` (DoGetBestAvailableTranslation)."""
    return catalog in (wx_language, wx_language.split("_", 1)[0])


class PinnedWxWidgetsTests(unittest.TestCase):
    def test_the_canonical_names_come_from_the_wxwidgets_the_build_uses(self) -> None:
        # A wxWidgets update may rename canonical names: refresh the dict
        # above from the new lang_info.h, then this commit.
        self.assertIn(f"GIT_TAG {PINNED_WX_COMMIT}", WX_CMAKE.read_text(encoding="utf-8"),
                      "deps/wxWidgets/wxWidgets.cmake pins another wxWidgets: refresh WX_3_3_2_CANONICAL_NAME")


class WxIdMatchesCatalogueTests(unittest.TestCase):
    def test_every_row_wx_id_canonical_name_matches_its_catalogue_folder(self) -> None:
        rows = ROW.findall(TABLE.read_text(encoding="utf-8"))
        self.assertEqual(len(rows), 22)
        for code, wx_id, catalog in rows:
            with self.subTest(code=code):
                self.assertIn(wx_id, WX_3_3_2_CANONICAL_NAME,
                              f"copy the canonical name of wxLANGUAGE_{wx_id} from wxWidgets 3.3.2 lang_info.h")
                canonical = WX_3_3_2_CANONICAL_NAME[wx_id]
                self.assertIn(catalog, (canonical, canonical.split("_", 1)[0]),
                              f"wxLANGUAGE_{wx_id} is \"{canonical}\": wxTranslations never looks in \"{catalog}\"")


class CatalogueLoadedForListedLanguageTests(unittest.TestCase):
    """The selector lists a language when its catalogue folder is among those
    wxWidgets found; the UI must then load that same folder."""

    def test_every_listed_language_loads_its_own_catalogue(self) -> None:
        # English needs no catalogue: wxWidgets counts the msgid language as
        # available, and ui_locale_available() always lists it.
        missing = []
        for code, wx_id, catalog in table_rows():
            if code.split("_", 1)[0] == "en":
                continue
            self.assertIn(wx_id, WX_3_3_2_CANONICAL_NAME,
                          f"add the wxWidgets 3.3.2 canonical name of wxLANGUAGE_{wx_id}")
            wx_language = WX_3_3_2_CANONICAL_NAME[wx_id]
            if not wx_finds_catalog(wx_language, catalog):
                missing.append(f"{code}: wxLANGUAGE_{wx_id} is \"{wx_language}\", catalogue folder \"{catalog}\"")
        self.assertEqual(missing, [],
                         "these languages are listed in Preferences but wxTranslations never loads their "
                         "catalogue, so the UI stays in English:\n" + "\n".join(missing))


if __name__ == "__main__":
    unittest.main()
