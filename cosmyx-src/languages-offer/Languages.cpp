#include "Languages.hpp"

#include <string>
#include <string_view>
#include <vector>

#include <boost/log/trivial.hpp>

#include <wx/arrstr.h>
#include <wx/translation.h>

#include "libslic3r/AppConfig.hpp"
#include "libslic3r_version.h"
#include "UiLocales.hpp"
#include "slic3r/GUI/GUI_App.hpp"

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

namespace {

// wxLanguage of each table row. Expanding the table here makes a wrong wx id a
// compile error.
wxLanguage wx_language(const UiLocale& row)
{
    struct Id { std::string_view code; wxLanguage language; };
    static const Id ids[] = {
#define COSMYX_UI_LOCALE(code, wx_id, catalog, source, seed, name, rtl, script, plural_forms) Id{code, wxLANGUAGE_##wx_id},
#include "UiLocaleTable.inc"
#undef COSMYX_UI_LOCALE
    };
    for (const Id& id : ids)
        if (id.code == row.code)
            return id.language;
    return wxLANGUAGE_UNKNOWN;
}

const wxLanguageInfo* wx_info(const UiLocale& row)
{
    const wxLanguageInfo* info = wxLocale::GetLanguageInfo(wx_language(row));
    return info != nullptr ? info : wxLocale::FindLanguageInfo(wxString::FromUTF8(row.code.data(), row.code.size()));
}

std::string canonical_name(const wxLanguageInfo* info)
{
    return info == nullptr ? std::string() : info->CanonicalName.ToStdString();
}

// The catalogue folders wxWidgets finds. The selector and the language the UI
// switches to both read them, so the UI never shows a language the selector
// does not list. A wxFileTranslationsLoader is asked directly rather than
// wxTranslations::Get(): load_language() calls ui_language_info() before it
// creates the first wxLocale, and the global wxTranslations is null until a
// wxLocale installs one. The loader's lookup prefixes are static, and
// load_language() adds the localization folder to them before that call; it is
// also the loader wxTranslations uses by default, so both list the same folders.
std::vector<std::string> available_catalogs()
{
    std::vector<std::string> available;
    const wxArrayString translations = wxFileTranslationsLoader().GetAvailableTranslations(SLIC3R_APP_KEY);
    for (const wxString& name : translations)
        available.emplace_back(name.ToStdString());
    return available;
}

} // namespace

void select_ui_languages(std::vector<const wxLanguageInfo*>& infos)
{
    infos.clear();
    for (const UiLocale* row : offered_ui_locales(available_catalogs()))
        if (const wxLanguageInfo* info = wx_info(*row))
            infos.push_back(info);
}

wxString ui_language_name(const wxLanguageInfo* info, const wxString& fallback)
{
    const std::string_view name = ui_locale_native_name(canonical_name(info));
    return name.empty() ? fallback : wxString::FromUTF8(name.data(), name.size());
}

const wxLanguageInfo* ui_language_info(const wxLanguageInfo* resolved)
{
    const UiLocale& row = resolve_ui_locale(canonical_name(resolved), available_catalogs());
    const wxLanguageInfo* info = wx_info(row);
    if (info == nullptr) {
        BOOST_LOG_TRIVIAL(error) << "Cosmyx: wxWidgets does not know the UI language " << row.code;
        return resolved != nullptr ? resolved : wxLocale::GetLanguageInfo(wxLANGUAGE_ENGLISH_US);
    }
    if (info != resolved)
        BOOST_LOG_TRIVIAL(info) << "Cosmyx: UI language " << row.code << " (offered languages only)";
    // The Preferences selector looks the saved value up among the listed
    // languages: a value the UI resolved to another language ("en", a hidden
    // language, one whose catalogue is missing) would leave it empty, so the
    // resolved code is saved instead.
    if (AppConfig* config = wxGetApp().app_config) {
        const std::string saved = config->get("language");
        const std::string      canonical = canonical_name(info);
        const std::string_view store     = ui_locale_to_store(saved, canonical);
        if (!store.empty()) {
            BOOST_LOG_TRIVIAL(info) << "Cosmyx: saved UI language \"" << saved << "\" replaced by " << store;
            config->set("language", std::string(store));
        }
    }
    return info;
}

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r
