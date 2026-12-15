#pragma once

// The UI languages Cosmyx offers (DECISION.md), read from UiLocaleTable.inc.
//
// The Preferences language selector lists exactly these languages, and
// GUI_App::load_language() resolves every requested or detected language to
// one of them, falling back to British English, whose untranslated strings
// show the source English. Orca catalogues of other languages stay in the tree
// but are never offered.
//
// wxWidgets-free, so cosmyx_languages_offer_tests checks it directly;
// Languages.cpp maps the rows to wxLanguageInfo.

#include <string>
#include <string_view>
#include <vector>

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

// Where a language's catalogue lives.
enum class CatalogSource {
    // localization/i18n/<catalogue>, shipped by Orca and never edited.
    Upstream,
    // cosmyx-src/languages/addition/<catalogue>, a language Orca lacks,
    // copied into localization/i18n by the languages build step
    // (cosmyx-src/languages/apply_languages.py) before the build compiles the
    // catalogues.
    Cosmyx,
};

// Writing system of a language, which decides the ImGui glyphs it needs.
enum class Script { Latin, Greek, Cyrillic, Arabic, Devanagari, Han, Japanese, Hangul };

struct UiLocale
{
    std::string_view code;         // "fr_FR", the table key; the "language" app key stores the
                                   // wx canonical name of wx_id instead ("fr" here)
    std::string_view wx_id;        // wxLanguage enum name without wxLANGUAGE_, "FRENCH"
    std::string_view catalog;      // catalogue folder, "fr"
    CatalogSource    source;
    std::string_view seed;         // Orca catalogue a Cosmyx one was copied from, or empty
    std::string_view native_name;  // UTF-8 name of the language in that language
    bool             rtl;          // right-to-left layout
    Script           script;
    std::string_view plural_forms; // Plural-Forms of a Cosmyx catalogue, empty for an Orca one

    // Language part of the code, "fr" for "fr_FR".
    std::string_view language() const { return code.substr(0, code.find('_')); }
};

// Every offered language, in code order.
const std::vector<UiLocale>& ui_locales();

// The row for a locale name as wxWidgets or the app config spell it ("fr_FR",
// "fr-FR", "fr", "fr_CA", "fr_FR.UTF-8", "sr_RS@latin", "sr_Latn_RS"): the
// exact code first, else the primary row of the same language (the one whose
// catalogue is named after the bare language, else the first one in code
// order). nullptr when no offered language matches.
//
// An ISO 15924 script subtag is not a region. For Chinese it picks the
// variant: "zh_Hant" and "zh_Hant_TW" match zh_TW, "zh_Hant_HK" and
// "zh_Hant_MO" match zh_HK, "zh_Hans" with any region matches zh_CN. Any other
// script subtag is dropped and the region kept.
const UiLocale* match_ui_locale(std::string_view name);

// The language used when nothing requested or detected is offered.
const UiLocale& fallback_ui_locale();

// The language the UI switches to for a locale name: the match_ui_locale()
// row, else the fallback. Never fails.
const UiLocale& resolve_ui_locale(std::string_view name);

// Whether the selector can list a row: its catalogue folder is in
// `available_catalogs` (the translations wxWidgets found), or it is English,
// which falls back to the source strings and so is always usable.
bool ui_locale_available(const UiLocale& row, const std::vector<std::string>& available_catalogs);

// The language the UI switches to for a locale name, given the catalogues
// wxWidgets found: the resolve_ui_locale() row when ui_locale_available(),
// else the fallback. Always a row offered_ui_locales(available_catalogs)
// lists, so the UI never shows a language the selector cannot select.
const UiLocale& resolve_ui_locale(std::string_view name, const std::vector<std::string>& available_catalogs);

// The value to write back under the "language" app key once the UI switched
// to the offered language `resolved`: `resolved` when `saved` (the value the
// app config holds) differs from it (a code that is not offered, or an
// offered one whose catalogue is missing), so that the Preferences selector,
// which looks the saved value up among the listed languages, finds the
// language the UI shows; empty when `saved` needs no change.
std::string_view ui_locale_to_store(std::string_view saved, std::string_view resolved);

// The selector label of a locale name: the native name of its exact or
// matching offered row, or empty when no offered language matches.
std::string_view ui_locale_native_name(std::string_view name);

// Rows the selector lists, in code order: those ui_locale_available() accepts.
std::vector<const UiLocale*> offered_ui_locales(const std::vector<std::string>& available_catalogs);

// Whether the fonts OrcaSlicer bundles for ImGui (resources/fonts) hold the
// glyphs of a script. False for Arabic and Devanagari, which is one reason no
// language written in them is offered yet (DECISION.md).
bool imgui_fonts_cover(Script script);

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r
