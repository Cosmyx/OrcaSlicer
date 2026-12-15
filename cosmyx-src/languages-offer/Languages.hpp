#pragma once

// wxWidgets side of the Cosmyx UI languages: the table lives in
// UiLocaleTable.inc, the matching rules in UiLocales.hpp. Compiled into
// libslic3r_gui by languages.cmake; Preferences.cpp and GUI_App.cpp include
// this header through a one-line hook each.
//
// GUI_App::current_language_code_safe() needs no hook: it already maps by
// language part, so the web services get zh_CN for zh_HK, pt_BR for pt_PT,
// nl_NL for nl_BE and en_US for en_GB, da, el, fi, ga and nb.

#include <vector>

#include <wx/intl.h>
#include <wx/string.h>

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

// Replaces the languages the Preferences selector lists with the offered
// ones whose catalogue wxWidgets found, English always included, in code
// order. Hooked in PreferencesDialog::create_item_language_combobox().
void select_ui_languages(std::vector<const wxLanguageInfo*>& infos);

// The selector label of a language: its name in that language, or `fallback`
// for a language that is not offered.
wxString ui_language_name(const wxLanguageInfo* info, const wxString& fallback);

// The language GUI_App::load_language() switches to: the offered language
// matching `resolved` (what Orca picked from the app config, the system and
// the available translations), exact code first, else its language, else
// British English; a match whose catalogue wxWidgets did not find also gives
// British English. Never nullptr. When the saved "language" app config value
// is not the returned language's code, it is replaced by the canonical name of the
// returned language, so that Preferences selects the language the UI shows.
const wxLanguageInfo* ui_language_info(const wxLanguageInfo* resolved);

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r
