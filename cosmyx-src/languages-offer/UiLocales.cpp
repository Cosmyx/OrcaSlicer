#include "UiLocales.hpp"

#include <algorithm>
#include <cctype>
#include <cstddef>

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

const std::vector<UiLocale>& ui_locales()
{
    static const std::vector<UiLocale> table{
#define COSMYX_UI_LOCALE(code, wx_id, catalog, source, seed, name, rtl, script, plural_forms) \
    UiLocale{code, #wx_id, catalog, CatalogSource::source, seed, name, rtl, Script::script, plural_forms},
#include "UiLocaleTable.inc"
#undef COSMYX_UI_LOCALE
    };
    return table;
}

namespace {

bool is_script_subtag(std::string_view part)
{
    return part.size() == 4 && std::all_of(part.begin(), part.end(), [](unsigned char c) { return std::isalpha(c) != 0; });
}

// "fr-FR.UTF-8@euro" -> language "fr", region "FR"; "zh_Hant_HK" -> language
// "zh", script "HANT", region "HK".
void split_locale_name(std::string_view name, std::string& language, std::string& script, std::string& region)
{
    const size_t end = name.find_first_of(".@");
    if (end != std::string_view::npos)
        name = name.substr(0, end);
    size_t sep = name.find_first_of("_-");
    language.assign(name.substr(0, sep));
    std::string_view rest = sep == std::string_view::npos ? std::string_view() : name.substr(sep + 1);
    sep = rest.find_first_of("_-");
    if (is_script_subtag(rest.substr(0, sep))) {
        script.assign(rest.substr(0, sep));
        rest = sep == std::string_view::npos ? std::string_view() : rest.substr(sep + 1);
    } else
        script.clear();
    region.assign(rest);
    const auto upper = [](std::string& text) {
        std::transform(text.begin(), text.end(), text.begin(), [](unsigned char c) { return char(std::toupper(c)); });
    };
    std::transform(language.begin(), language.end(), language.begin(), [](unsigned char c) { return char(std::tolower(c)); });
    upper(script);
    upper(region);
}

// The Chinese region a Han script subtag stands for: Traditional is written
// in Taiwan, and in Hong Kong and Macau; Simplified in mainland China.
void apply_han_script(const std::string& script, std::string& region)
{
    if (script == "HANT")
        region = region == "HK" || region == "MO" ? "HK" : "TW";
    else if (script == "HANS")
        region = "CN";
}

} // namespace

const UiLocale* match_ui_locale(std::string_view name)
{
    std::string language, script, region;
    split_locale_name(name, language, script, region);
    if (language.empty())
        return nullptr;
    if (language == "zh")
        apply_han_script(script, region);
    const std::vector<UiLocale>& table = ui_locales();
    const std::string code = region.empty() ? language : language + "_" + region;
    for (const UiLocale& row : table)
        if (row.code == code)
            return &row;
    const UiLocale* first = nullptr;
    for (const UiLocale& row : table) {
        if (row.language() != language)
            continue;
        if (row.catalog == language)
            return &row;
        if (first == nullptr)
            first = &row;
    }
    return first;
}

const UiLocale& fallback_ui_locale()
{
    // British English is the only English offered; its untranslated strings
    // show the source English.
    return *match_ui_locale("en_GB");
}

const UiLocale& resolve_ui_locale(std::string_view name)
{
    const UiLocale* row = match_ui_locale(name);
    return row != nullptr ? *row : fallback_ui_locale();
}

bool ui_locale_available(const UiLocale& row, const std::vector<std::string>& available_catalogs)
{
    return row.language() == "en" ||
           std::find(available_catalogs.begin(), available_catalogs.end(), row.catalog) != available_catalogs.end();
}

const UiLocale& resolve_ui_locale(std::string_view name, const std::vector<std::string>& available_catalogs)
{
    const UiLocale& row = resolve_ui_locale(name);
    return ui_locale_available(row, available_catalogs) ? row : fallback_ui_locale();
}

std::string_view ui_locale_to_store(std::string_view saved, std::string_view resolved)
{
    return saved == resolved ? std::string_view() : resolved;
}

std::string_view ui_locale_native_name(std::string_view name)
{
    const UiLocale* row = match_ui_locale(name);
    return row != nullptr ? row->native_name : std::string_view();
}

std::vector<const UiLocale*> offered_ui_locales(const std::vector<std::string>& available_catalogs)
{
    std::vector<const UiLocale*> out;
    for (const UiLocale& row : ui_locales())
        if (ui_locale_available(row, available_catalogs))
            out.push_back(&row);
    return out;
}

bool imgui_fonts_cover(Script script)
{
    switch (script) {
    case Script::Arabic:
    case Script::Devanagari: return false;
    default: return true;
    }
}

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r
