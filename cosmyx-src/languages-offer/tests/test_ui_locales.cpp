// Checks of the Cosmyx UI language table and its matching rules
// (../DECISION.md). ../test_languages_table.py checks the same table from the
// catalogue side.

#include <catch2/catch_test_macros.hpp>

#include <cstddef>
#include <map>
#include <set>
#include <string>
#include <string_view>
#include <vector>

#include "languages-offer/UiLocales.hpp"

namespace CX = Slic3r::GUI::Cosmyx;

namespace {

std::string code_of(const CX::UiLocale* row) { return row == nullptr ? std::string("<none>") : std::string(row->code); }

std::vector<std::string> codes_of(CX::CatalogSource source)
{
    std::vector<std::string> codes;
    for (const CX::UiLocale& row : CX::ui_locales())
        if (row.source == source)
            codes.emplace_back(row.code);
    return codes;
}

std::string_view nplurals_of(std::string_view plural_forms)
{
    const std::string_view key = "nplurals=";
    const size_t start = plural_forms.find(key);
    if (start == std::string_view::npos)
        return {};
    const size_t end = plural_forms.find(';', start);
    return plural_forms.substr(start + key.size(), end - start - key.size());
}

} // namespace

TEST_CASE("The table lists exactly the offered languages", "[cosmyx][UiLocales]")
{
    const std::vector<std::string> expected{"da_DK", "de_DE", "el_GR", "en_GB", "es_ES", "fi_FI", "fr_FR", "ga_IE",
                                            "it_IT", "ja_JP", "ko_KR", "nb_NO", "nl_BE", "nl_NL", "pl_PL", "pt_PT",
                                            "sv_SE", "uk_UA", "vi_VN", "zh_CN", "zh_HK", "zh_TW"};
    REQUIRE(expected.size() == 22);
    std::vector<std::string> codes;
    std::set<std::string_view> catalogs, names, wx_ids;
    for (const CX::UiLocale& row : CX::ui_locales()) {
        codes.emplace_back(row.code);
        catalogs.insert(row.catalog);
        names.insert(row.native_name);
        wx_ids.insert(row.wx_id);
        INFO(row.code);
        CHECK_FALSE(row.native_name.empty());
        CHECK_FALSE(row.wx_id.empty());
        CHECK_FALSE(row.rtl);
        CHECK(row.plural_forms.empty() == (row.source == CX::CatalogSource::Upstream));
    }
    CHECK(codes == expected);
    CHECK(catalogs.size() == codes.size());
    CHECK(names.size() == codes.size());
    CHECK(wx_ids.size() == codes.size());
}

TEST_CASE("Nine languages come from Cosmyx catalogues, the others from Orca's", "[cosmyx][UiLocales]")
{
    CHECK(codes_of(CX::CatalogSource::Cosmyx) ==
          std::vector<std::string>{"da_DK", "el_GR", "en_GB", "fi_FI", "ga_IE", "nb_NO", "nl_BE", "pt_PT", "zh_HK"});
    CHECK(codes_of(CX::CatalogSource::Upstream) ==
          std::vector<std::string>{"de_DE", "es_ES", "fr_FR", "it_IT", "ja_JP", "ko_KR", "nl_NL", "pl_PL", "sv_SE",
                                   "uk_UA", "vi_VN", "zh_CN", "zh_TW"});

    std::map<std::string, std::string> seeds;
    for (const CX::UiLocale& row : CX::ui_locales()) {
        INFO(row.code);
        if (row.source == CX::CatalogSource::Cosmyx)
            CHECK(row.catalog == row.code);
        if (!row.seed.empty())
            seeds.emplace(row.code, row.seed);
    }
    CHECK(seeds == std::map<std::string, std::string>{{"en_GB", "en"}, {"nl_BE", "nl"}, {"pt_PT", "pt_BR"}, {"zh_HK", "zh_TW"}});
}

// wxTranslations finds a catalogue only in the folder named after the wx
// id's canonical name or its part before '_'. In wxWidgets 3.3 the bare ids
// (wxLANGUAGE_DANISH) are bare ("da"), so a region-named folder needs the
// region id, whose canonical name is the folder itself.
TEST_CASE("A region-named catalogue uses the wx id of that region", "[cosmyx][UiLocales]")
{
    std::map<std::string, std::string> region_ids;
    for (const CX::UiLocale& row : CX::ui_locales())
        if (row.catalog.find('_') != std::string_view::npos)
            region_ids.emplace(row.catalog, row.wx_id);
    CHECK(region_ids == std::map<std::string, std::string>{{"da_DK", "DANISH_DENMARK"},
                                                           {"el_GR", "GREEK_GREECE"},
                                                           {"en_GB", "ENGLISH_UK"},
                                                           {"fi_FI", "FINNISH_FINLAND"},
                                                           {"ga_IE", "IRISH_IRELAND"},
                                                           {"nb_NO", "NORWEGIAN_BOKMAL_NORWAY"},
                                                           {"nl_BE", "DUTCH_BELGIAN"},
                                                           {"pt_PT", "PORTUGUESE_PORTUGAL"},
                                                           {"zh_CN", "CHINESE_SIMPLIFIED"},
                                                           {"zh_HK", "CHINESE_HONGKONG"},
                                                           {"zh_TW", "CHINESE_TRADITIONAL"}});
}

TEST_CASE("Cosmyx catalogues carry the plural forms of their language", "[cosmyx][UiLocales]")
{
    for (const CX::UiLocale& row : CX::ui_locales()) {
        if (row.source != CX::CatalogSource::Cosmyx)
            continue;
        INFO(row.code);
        if (row.code == "ga_IE")
            CHECK(nplurals_of(row.plural_forms) == "5");
        else if (row.code == "zh_HK")
            CHECK(row.plural_forms == "nplurals=1; plural=0;");
        else
            CHECK(row.plural_forms == "nplurals=2; plural=(n != 1);");
    }
}

TEST_CASE("Locale names match their offered language", "[cosmyx][UiLocales]")
{
    CHECK(code_of(CX::match_ui_locale("fr_FR")) == "fr_FR");
    CHECK(code_of(CX::match_ui_locale("fr-FR")) == "fr_FR");
    CHECK(code_of(CX::match_ui_locale("fr_FR.UTF-8")) == "fr_FR");
    CHECK(code_of(CX::match_ui_locale("FR_fr")) == "fr_FR");
    CHECK(code_of(CX::match_ui_locale("fr")) == "fr_FR");
    CHECK(code_of(CX::match_ui_locale("fr_CA")) == "fr_FR");
    CHECK(code_of(CX::match_ui_locale("de_AT")) == "de_DE");

    SECTION("a bare language picks the variant named after its catalogue")
    {
        CHECK(code_of(CX::match_ui_locale("nl")) == "nl_NL");
        CHECK(code_of(CX::match_ui_locale("nl_BE")) == "nl_BE");
        CHECK(code_of(CX::match_ui_locale("en_US")) == "en_GB");
        CHECK(code_of(CX::match_ui_locale("pt_BR")) == "pt_PT");
        CHECK(code_of(CX::match_ui_locale("zh")) == "zh_CN");
        CHECK(code_of(CX::match_ui_locale("zh_HK")) == "zh_HK");
        CHECK(code_of(CX::match_ui_locale("zh_MO")) == "zh_CN");
        CHECK(code_of(CX::match_ui_locale("nb")) == "nb_NO");
    }

    SECTION("languages that are not offered match nothing")
    {
        for (const char* name : {"ca", "cs", "eu", "hu", "lt", "ru", "ru_RU", "th", "tr", "tr_TR", "no_NO", "ar",
                                 "ar_SA", "ar_EG", "hi", "hi_IN", "", "_", "@latin"})
            CHECK(CX::match_ui_locale(name) == nullptr);
    }

    CHECK(CX::fallback_ui_locale().code == "en_GB");
}

// A locale name carrying an ISO 15924 script subtag ("zh_Hant", "zh-Hant-TW",
// "zh_Hant_HK"), the form wxWidgets 3.3 uses for
// wxLANGUAGE_CHINESE_TRADITIONAL_EXPLICIT and the form macOS and Windows report
// for Traditional Chinese preferences, picks the Chinese variant of its script
// and region, not the first zh row (zh_CN).
TEST_CASE("A Han script subtag picks the matching Chinese variant", "[cosmyx][UiLocales]")
{
    CHECK(code_of(CX::match_ui_locale("zh_Hant")) == "zh_TW");
    CHECK(code_of(CX::match_ui_locale("zh_Hant_TW")) == "zh_TW");
    CHECK(code_of(CX::match_ui_locale("zh-Hant-TW")) == "zh_TW");
    CHECK(code_of(CX::match_ui_locale("zh_Hant_HK")) == "zh_HK");
    CHECK(code_of(CX::match_ui_locale("zh-Hant-HK")) == "zh_HK");
    CHECK(code_of(CX::match_ui_locale("zh_Hans")) == "zh_CN");
    CHECK(code_of(CX::match_ui_locale("zh_Hans_CN")) == "zh_CN");
}

TEST_CASE("A script subtag is not read as a region", "[cosmyx][UiLocales]")
{
    CHECK(code_of(CX::match_ui_locale("zh_Hant_MO")) == "zh_HK");
    CHECK(code_of(CX::match_ui_locale("zh-hant-hk")) == "zh_HK");
    CHECK(code_of(CX::match_ui_locale("zh_Hant_CN")) == "zh_TW");
    CHECK(code_of(CX::match_ui_locale("zh_Hans_HK")) == "zh_CN");
    CHECK(code_of(CX::match_ui_locale("zh_Hant.UTF-8")) == "zh_TW");
    CHECK(code_of(CX::match_ui_locale("de_Latn_AT")) == "de_DE");
    CHECK(code_of(CX::match_ui_locale("pt_Latn_PT")) == "pt_PT");
}

TEST_CASE("A saved language that is not offered is replaced by the resolved one", "[cosmyx][UiLocales]")
{
    CHECK(CX::ui_locale_to_store("en", "en_GB") == "en_GB");
    CHECK(CX::ui_locale_to_store("ru_RU", "en_GB") == "en_GB");
    CHECK(CX::ui_locale_to_store("fr_CA", "fr_FR") == "fr_FR");
    CHECK(CX::ui_locale_to_store("", "de_DE") == "de_DE");
    CHECK(CX::ui_locale_to_store("fr_FR", "fr_FR").empty());
    CHECK(CX::ui_locale_to_store("zh_HK", "zh_HK").empty());

    // A bare value saved by an older build, whose Danish id was the bare
    // wxLANGUAGE_DANISH, is rewritten once to the canonical name of the
    // region id, then kept.
    for (const char* bare : {"da", "el", "fi", "ga", "nb"}) {
        INFO(bare);
        const std::string_view canonical = CX::resolve_ui_locale(bare).code;
        CHECK(CX::ui_locale_to_store(bare, canonical) == canonical);
        CHECK(CX::ui_locale_to_store(canonical, CX::resolve_ui_locale(canonical).code).empty());
        CHECK_FALSE(CX::ui_locale_native_name(canonical).empty());
    }
    CHECK(CX::resolve_ui_locale("pt").code == "pt_PT");
}

TEST_CASE("Resolving a locale never fails", "[cosmyx][UiLocales]")
{
    CHECK(CX::resolve_ui_locale("fr_CA").code == "fr_FR");
    CHECK(CX::resolve_ui_locale("pt_BR").code == "pt_PT");
    CHECK(CX::resolve_ui_locale("da_DK").code == "da_DK");
    for (const char* name : {"ru_RU", "ar_SA", "hi_IN", "en", "en_US", "", "_", "@latin", "zz_ZZ"}) {
        INFO(name);
        CHECK(CX::resolve_ui_locale(name).code == "en_GB");
    }
}

TEST_CASE("Resolving against the found catalogues gives a listed language", "[cosmyx][UiLocales]")
{
    const std::vector<std::string> found{"fr", "de", "pt_BR"};
    CHECK(CX::resolve_ui_locale("fr_CA", found).code == "fr_FR");
    CHECK(CX::resolve_ui_locale("de_AT", found).code == "de_DE");
    // pt_BR matches pt_PT, whose catalogue is not among those found.
    CHECK(CX::resolve_ui_locale("pt_BR", found).code == "en_GB");
    CHECK(CX::resolve_ui_locale("da_DK", found).code == "en_GB");
    CHECK(CX::resolve_ui_locale("da_DK", {"da_DK"}).code == "da_DK");
    CHECK(CX::resolve_ui_locale("en_US", {}).code == "en_GB");
    CHECK(CX::resolve_ui_locale("ru_RU", {"ru"}).code == "en_GB");
    // An offered code saved while its catalogue is missing is rewritten.
    CHECK(CX::ui_locale_to_store("da_DK", CX::resolve_ui_locale("da_DK", found).code) == "en_GB");
}

TEST_CASE("Offered languages carry their native name", "[cosmyx][UiLocales]")
{
    CHECK(CX::ui_locale_native_name("fr_FR") == "Français");
    CHECK(CX::ui_locale_native_name("nl_BE") == "Nederlands (België)");
    CHECK(CX::ui_locale_native_name("nl") == "Nederlands (Nederland)");
    CHECK(CX::ui_locale_native_name("en_US") == "English (United Kingdom)");
    CHECK(CX::ui_locale_native_name("zh_HK") == "中文(香港)");
    CHECK(CX::ui_locale_native_name("ru_RU").empty());
    CHECK(CX::ui_locale_native_name("").empty());
}

TEST_CASE("The selector offers the languages whose catalogue exists", "[cosmyx][UiLocales]")
{
    std::vector<std::string> found;
    for (const CX::UiLocale* row : CX::offered_ui_locales({"fr", "da_DK", "ru", "pt_BR"}))
        found.emplace_back(row->code);
    // English falls back to the source strings, so it is always offered.
    CHECK(found == std::vector<std::string>{"da_DK", "en_GB", "fr_FR"});
    CHECK(CX::offered_ui_locales({}).size() == 1);
}

TEST_CASE("Orca languages Cosmyx does not offer stay hidden", "[cosmyx][UiLocales]")
{
    std::vector<std::string> found;
    for (const CX::UiLocale* row : CX::offered_ui_locales({"ca", "cs", "eu", "hu", "lt", "pt_BR", "ru", "th", "tr", "en"}))
        found.emplace_back(row->code);
    CHECK(found == std::vector<std::string>{"en_GB"});
}

TEST_CASE("Bundled ImGui fonts cover every offered script", "[cosmyx][UiLocales]")
{
    for (const CX::UiLocale& row : CX::ui_locales()) {
        INFO(row.code);
        CHECK(CX::imgui_fonts_cover(row.script));
    }
    CHECK_FALSE(CX::imgui_fonts_cover(CX::Script::Arabic));
    CHECK_FALSE(CX::imgui_fonts_cover(CX::Script::Devanagari));
}
