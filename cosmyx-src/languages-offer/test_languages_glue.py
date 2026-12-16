"""Checks of the wxWidgets glue of the UI language selection.

Languages.cpp and its hooks in GUI_App.cpp and Preferences.cpp use wxWidgets,
which the script test runner does not build, so these tests read the C++
source and pin the facts the language rules rely on:

- Cosmyx::ui_language_info() runs inside GUI_App::load_language() before the
  first wxLocale of the process exists. wxTranslations::Get() returns the
  global instance a wxLocale installs and is null until then (wxWidgets 3.3
  src/common/translation.cpp; the temporary wxLocale of the "no system
  language" branch restores null when destroyed). So available_catalogs()
  lists the catalogues through a wxFileTranslationsLoader, whose lookup
  prefixes are static and already hold the localization folder at that point,
  never through wxTranslations::Get(). Returning an empty list does not help
  either: every language would then resolve to en_GB, and
  ui_locale_to_store() would overwrite the user's saved language with it.
- The wxLanguageInfo the UI loads is wxLocale::GetLanguageInfo() of the row's
  `wx id` column, and load_language() hands its wxLanguage to
  wxTranslations::SetLanguage(). test_languages_wx_catalogue.py builds on this
  to check that each row's wx id finds its catalogue folder.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
LANGUAGES = HERE / "Languages.cpp"
GUI_APP = REPO_ROOT / "src" / "slic3r" / "GUI" / "GUI_App.cpp"
PREFERENCES = REPO_ROOT / "src" / "slic3r" / "GUI" / "Preferences.cpp"
GUI_CMAKE = REPO_ROOT / "src" / "slic3r" / "CMakeLists.txt"
TESTS_CMAKE = REPO_ROOT / "tests" / "CMakeLists.txt"
FEATURE_CMAKE = HERE / "languages.cmake"

INCLUDE_HOOK = '#include "languages-offer/Languages.hpp" // Cosmyx'

# Every line this feature adds to an upstream file, exactly, and the end of
# the upstream line it follows (blank lines aside). Nothing else of these files is edited.
HOOKS = {
    PREFERENCES: [
        ('#include "I18N.hpp"', INCLUDE_HOOK),
        ("return l->Description < r->Description; });",
         "    Slic3r::GUI::Cosmyx::select_ui_languages(language_infos); // Cosmyx"),
        ("        }",
         "        language_name = Slic3r::GUI::Cosmyx::ui_language_name(vlist[i], language_name); // Cosmyx"),
    ],
    GUI_APP: [
        ('#include "GUI_Init.hpp"', INCLUDE_HOOK),
        ("    }", "    language_info = Slic3r::GUI::Cosmyx::ui_language_info(language_info); // Cosmyx"),
    ],
    GUI_CMAKE: [
        ("target_include_directories(libslic3r_gui PRIVATE Utils ${CMAKE_CURRENT_BINARY_DIR})",
         "include(${CMAKE_SOURCE_DIR}/cosmyx-src/languages-offer/languages.cmake) # Cosmyx"),
    ],
    TESTS_CMAKE: [
        ("add_subdirectory(filament_group)",
         "add_subdirectory(${CMAKE_SOURCE_DIR}/cosmyx-src/languages-offer/tests "
         "${CMAKE_CURRENT_BINARY_DIR}/cosmyx_languages_offer) # Cosmyx"),
    ],
}


# The Cosmyx:: functions this feature calls from upstream files, read from the
# hook lines. Matching only these, not every "Cosmyx::", keeps the hooks of
# other Cosmyx features in the same files out of this feature's checks.
FEATURE_CALLS = sorted({f"Cosmyx::{name}(" for hooks in HOOKS.values() for _, hook in hooks
                        for name in re.findall(r"Cosmyx::(\w+)\(", hook)})


def feature_lines(text: str) -> list[str]:
    """The lines of text that name this feature (its folder or one of its calls), sorted."""
    return sorted(line for line in text.splitlines()
                  if "languages-offer" in line or any(call in line for call in FEATURE_CALLS))


def function_body(text: str, signature: str) -> str:
    """The brace-balanced body of the first function whose header matches signature."""
    match = re.search(signature, text)
    if match is None:
        raise AssertionError(f"no function matching {signature!r}")
    start = text.index("{", match.end())
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    raise AssertionError(f"unbalanced body for {signature!r}")


class HookLineTests(unittest.TestCase):
    """The feature reaches upstream files through one-line hooks only."""

    def test_each_hook_line_appears_once_right_after_its_anchor(self) -> None:
        for path, hooks in HOOKS.items():
            lines = path.read_text(encoding="utf-8").splitlines()
            for anchor, hook in hooks:
                with self.subTest(file=path.name, hook=hook):
                    self.assertEqual(lines.count(hook), 1, f"{hook!r} must appear once in {path}")
                    before = [line.strip() for line in lines[:lines.index(hook)] if line.strip()]
                    self.assertTrue(before and before[-1].endswith(anchor.strip()),
                                    f"{hook!r} must follow {anchor!r} in {path}")

    def test_no_other_line_of_the_upstream_files_names_the_feature(self) -> None:
        for path, hooks in HOOKS.items():
            expected = sorted(hook for _, hook in hooks)
            found = feature_lines(path.read_text(encoding="utf-8"))
            with self.subTest(file=path.name):
                self.assertEqual(found, expected)

    def test_other_cosmyx_features_hook_lines_are_not_counted(self) -> None:
        text = GUI_APP.read_text(encoding="utf-8") + "\n    Slic3r::GUI::Cosmyx::other_feature(); // Cosmyx\n"
        self.assertEqual(feature_lines(text), sorted(hook for _, hook in HOOKS[GUI_APP]))

    def test_a_stray_second_call_of_the_feature_is_counted(self) -> None:
        stray = "    Slic3r::GUI::Cosmyx::ui_language_info(other_info);"
        text = GUI_APP.read_text(encoding="utf-8") + "\n" + stray + "\n"
        self.assertIn(stray, feature_lines(text))

    def test_select_ui_languages_runs_on_the_sorted_list_before_vlist_copies_it(self) -> None:
        body = function_body(PREFERENCES.read_text(encoding="utf-8"),
                             r"PreferencesDialog::create_item_language_combobox\(")
        hook = body.index("Cosmyx::select_ui_languages(language_infos)")
        self.assertLess(body.index("std::sort(language_infos.begin()"), hook)
        self.assertLess(hook, body.index("auto vlist = language_infos;"))

    def test_ui_language_name_relabels_before_the_entry_is_appended(self) -> None:
        body = function_body(PREFERENCES.read_text(encoding="utf-8"),
                             r"PreferencesDialog::create_item_language_combobox\(")
        hook = body.index("Cosmyx::ui_language_name(vlist[i], language_name)")
        self.assertLess(body.rindex("language_name = wxString::FromUTF8(", 0, hook), hook)
        self.assertLess(hook, body.index("combobox->Append(language_name);"))

    def test_ui_language_info_runs_after_orca_fallback_chain(self) -> None:
        body = function_body(GUI_APP.read_text(encoding="utf-8"), r"bool GUI_App::load_language\(")
        hook = body.index("Cosmyx::ui_language_info(language_info)")
        self.assertLess(body.index("language_info = wxLocale::GetLanguageInfo(wxLANGUAGE_ENGLISH_US);"), hook)
        self.assertLess(hook, body.index("const wxLanguageInfo *translation_language_info = language_info;"))
        self.assertLess(body.index("wxFileTranslationsLoader::AddCatalogLookupPathPrefix("), hook)

    def test_the_gui_library_compiles_the_feature_sources(self) -> None:
        text = FEATURE_CMAKE.read_text(encoding="utf-8")
        self.assertIn("target_sources(libslic3r_gui PRIVATE", text)
        for name in ("Languages.cpp", "UiLocales.cpp"):
            self.assertIn("${CMAKE_CURRENT_LIST_DIR}/" + name, text)
        self.assertIn("target_include_directories(libslic3r_gui PRIVATE ${CMAKE_SOURCE_DIR}/cosmyx-src)", text)


class InitialLoadLanguageTests(unittest.TestCase):
    """The catalogue list is read without the global wxTranslations, which is
    null when load_language() first asks for it."""

    def test_ui_language_info_runs_before_the_first_wx_locale(self) -> None:
        # The Cosmyx call precedes the creation of the first wxLocale in
        # load_language(): the premise of the next test.
        body = function_body(GUI_APP.read_text(encoding="utf-8"), r"bool GUI_App::load_language\(")
        call = body.index("Cosmyx::ui_language_info(")
        create = body.index("m_wxLocale = Slic3r::make_unique<wxLocale>()")
        self.assertLess(call, create)

    def test_available_catalogs_does_not_dereference_the_null_wx_translations(self) -> None:
        # On the first start wxTranslations::Get() is null when
        # ui_language_info() calls available_catalogs(): dereferencing it
        # would crash the app at every launch.
        body = function_body(LANGUAGES.read_text(encoding="utf-8"), r"available_catalogs\(\)\s*\n")
        self.assertNotIn("wxTranslations::Get()", body,
                         "available_catalogs() reads wxTranslations::Get(), which is null before "
                         "GUI_App::load_language() creates its first wxLocale")


class WxLanguageOfRowTests(unittest.TestCase):
    """The UI loads the catalogue of the wxLanguage of the row's wx id."""

    def test_wx_info_maps_rows_through_the_wx_id_column(self) -> None:
        # The wxLanguageInfo the UI loads is GetLanguageInfo() of the row's wx_id.
        text = LANGUAGES.read_text(encoding="utf-8")
        self.assertRegex(text, r"wxLocale::GetLanguageInfo\(wx_language\(row\)\)")
        self.assertIn("wxLANGUAGE_##wx_id", text)

    def test_load_language_loads_the_catalogue_of_the_info_language(self) -> None:
        # The dictionary language is the info's wxLanguage.
        text = GUI_APP.read_text(encoding="utf-8")
        self.assertIn("wxLanguage language_dict = wxLanguage(translation_language_info->Language);", text)
        self.assertIn("wxTranslations::Get()->SetLanguage(language_dict);", text)


if __name__ == "__main__":
    unittest.main()
