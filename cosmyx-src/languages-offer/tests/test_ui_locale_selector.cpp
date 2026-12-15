// Checks that the Preferences language selector and the language the UI
// switches to agree (../DECISION.md): the selector always shows the language
// the UI runs in, and the UI never runs in a language the selector does not
// list. The GUI hooks are modelled on the wxWidgets-free rules they call.

#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <string>
#include <string_view>
#include <vector>

#include "languages-offer/UiLocales.hpp"

namespace CX = Slic3r::GUI::Cosmyx;

namespace {

// Every catalogue folder of the table, so that every row is offered.
std::vector<std::string> all_catalogs()
{
    std::vector<std::string> catalogs;
    for (const CX::UiLocale& row : CX::ui_locales())
        catalogs.emplace_back(row.catalog);
    return catalogs;
}

// The catalogue folders wxWidgets finds when only Orca's tracked catalogues
// were compiled: a build run without the languages build step (a plain CMake
// build of a fresh checkout that skipped ci.py).
std::vector<std::string> upstream_catalogs()
{
    std::vector<std::string> catalogs;
    for (const CX::UiLocale& row : CX::ui_locales())
        if (row.source == CX::CatalogSource::Upstream)
            catalogs.emplace_back(row.catalog);
    return catalogs;
}

bool listed(const std::vector<const CX::UiLocale*>& offered, std::string_view code)
{
    return std::any_of(offered.begin(), offered.end(), [code](const CX::UiLocale* row) { return row->code == code; });
}

// The wxLanguageInfo::CanonicalName of a row's wx id. It equals the row's
// catalogue folder: the bare Upstream ids (wxLANGUAGE_GERMAN is "de") and the
// region ids of the region-named folders alike, which test_ui_locales.cpp
// and ../test_languages_wx_catalogue.py pin.
std::string_view canonical_name(const CX::UiLocale& row) { return row.catalog; }

// The "language" app config value once GUI_App::load_language() ran: the
// Cosmyx hook (Cosmyx::ui_language_info, Languages.cpp) writes back the
// canonical name of the resolved row through ui_locale_to_store() when it
// differs from the saved value.
std::string stored_language(const std::string& configured)
{
    const std::string_view store = CX::ui_locale_to_store(configured, canonical_name(CX::resolve_ui_locale(configured)));
    return store.empty() ? configured : std::string(store);
}

// The row PreferencesDialog::create_item_language_combobox() selects for the
// stored "language" app config value, as that upstream code does: the entry
// whose CanonicalName equals the value, else, for a value of five characters
// or more, the first entry whose CanonicalName starts with its first two
// characters; none otherwise (SetSelection(-1), an empty selector).
std::string preferences_selection(const std::string& configured)
{
    const std::string stored = stored_language(configured);
    const std::vector<const CX::UiLocale*> offered = CX::offered_ui_locales(all_catalogs());
    for (const CX::UiLocale* row : offered)
        if (canonical_name(*row) == stored)
            return std::string(row->code);
    if (stored.size() >= 5) {
        const std::string language = stored.substr(0, 2);
        for (const CX::UiLocale* row : offered)
            if (canonical_name(*row).substr(0, 2) == language)
                return std::string(row->code);
    }
    return "<none>";
}

} // namespace

// A "language" value that GUI_App::load_language() resolves to another offered
// row (Orca's plain English "en", which every Orca or Cosmyx user who picked
// English has saved, or a hidden language such as ru_RU) is rewritten to the
// resolved language, so Preferences selects the language the UI is in rather
// than leaving the selector empty.
TEST_CASE("Preferences selects the language the UI resolved to", "[cosmyx][UiLocales]")
{
    for (const char* configured : {"en", "ru_RU", "cs_CZ", "tr_TR", "ca_ES", "hu_HU", "lt_LT", "th_TH", "eu_ES", "ar_SA"}) {
        INFO(configured);
        CHECK(preferences_selection(configured) == std::string(CX::resolve_ui_locale(configured).code));
    }
}

// GUI_App::load_language() switches to the language resolved against the
// catalogues wxWidgets found (Cosmyx::ui_language_info), the same set the
// Preferences selector lists (Cosmyx::select_ui_languages). So when a Cosmyx
// catalogue is not installed, a user whose system or saved language is that
// language gets a listed language (the en_GB fallback), not a UI in the
// untranslated source English under that language's locale with an empty
// selector.
TEST_CASE("The UI never resolves to a language the selector does not list", "[cosmyx][UiLocales]")
{
    const std::vector<const CX::UiLocale*> offered = CX::offered_ui_locales(upstream_catalogs());
    for (const CX::UiLocale& row : CX::ui_locales()) {
        if (row.source != CX::CatalogSource::Cosmyx || row.language() == "en")
            continue;
        INFO(row.code);
        CHECK(listed(offered, CX::resolve_ui_locale(row.code, upstream_catalogs()).code));
    }
}
