# 0264. The offered UI languages

## Status

Accepted. Builds on the languages feature (`cosmyx-src/languages/`), which
copies the catalogues of the languages Orca lacks into `localization/i18n/`.

## Context

The product offers exactly 22 UI languages: da_DK, de_DE, el_GR, en_GB, es_ES,
fi_FI, fr_FR, ga_IE, it_IT, ja_JP, ko_KR, nb_NO, nl_BE, nl_NL, pl_PL, pt_PT,
sv_SE, uk_UA, vi_VN, zh_CN, zh_HK, zh_TW.

Orca ships catalogues for ca, cs, de, en, es, eu, fr, hu, it, ja, ko, lt, nl,
pl, pt_BR, ru, sv, th, tr, uk, vi, zh_CN and zh_TW. Of the 22, Orca has 13; the
nine others (da_DK el_GR en_GB fi_FI ga_IE nb_NO nl_BE pt_PT zh_HK) come from
`cosmyx-src/languages/addition/`, and nine Orca languages are not offered (ca
cs eu hu lt pt_BR ru th tr).

The Preferences selector (`PreferencesDialog::create_item_language_combobox`)
crosses a hard-coded list of wxLanguage values with the catalogues wxWidgets
finds, so the nine added languages never show, and `GUI_App::load_language`
switches to whatever Orca resolved. Upstream edits both functions, so neither
may be edited beyond one-line hooks.

## Decision

- One table, `UiLocaleTable.inc`, lists the 22 languages, one row per line:
  code, wxLanguage id, catalogue folder, source (`Upstream` or `Cosmyx`), seed,
  name in that language, right-to-left flag, script and, for a Cosmyx row, its
  Plural-Forms. The C++ code expands it with the `COSMYX_UI_LOCALE` macro (a
  wrong wx id fails the build); the Python tests parse it.
- A row's wx id is the one whose wxWidgets canonical name is its catalogue
  folder, or has that folder as its part before `_`: `load_language()` hands
  that id to `wxTranslations::SetLanguage()`, and wxTranslations looks only in
  those two folders. In wxWidgets 3.3 the bare ids are bare
  (`wxLANGUAGE_DANISH` is `da`), so the region-named added folders use region
  ids: da_DK `DANISH_DENMARK`, el_GR `GREEK_GREECE`, fi_FI `FINNISH_FINLAND`,
  ga_IE `IRISH_IRELAND`, nb_NO `NORWEGIAN_BOKMAL_NORWAY`, pt_PT
  `PORTUGUESE_PORTUGAL`, en_GB `ENGLISH_UK`, nl_BE `DUTCH_BELGIAN`, zh_HK
  `CHINESE_HONGKONG`. The 13 Orca rows keep their bare ids (`GERMAN` is `de`
  and finds `de`). `test_languages_wx_catalogue.py` checks every row against
  the canonical names of the pinned wxWidgets 3.3.2, and fails when
  `deps/wxWidgets/wxWidgets.cmake` pins another commit. The saved `language`
  value is the canonical name, so a bare `da` saved by an earlier build is
  rewritten once to `da_DK`.
- Hidden, not deleted: the catalogues of the Orca languages Cosmyx does not
  offer stay in the tree and are still compiled; the selector never lists
  them.
- Hooks, one line each, tagged `// Cosmyx` or `# Cosmyx`:
  - `src/slic3r/GUI/Preferences.cpp`: the include after `I18N.hpp`;
    `Cosmyx::select_ui_languages()` after the list is sorted replaces it with
    the offered languages whose catalogue wxWidgets found (English always), in
    code order; `Cosmyx::ui_language_name()` labels each one in its own
    language.
  - `src/slic3r/GUI/GUI_App.cpp`: the include after `GUI_Init.hpp`; in
    `load_language()`, `Cosmyx::ui_language_info()`, after Orca's fallback
    chain (which still refuses right-to-left languages), switches to the
    offered language matching Orca's choice: its exact code, else its
    language part (the row whose catalogue is named after the bare language,
    else the first), else en_GB. en_US gives en_GB, pt_BR gives pt_PT, ru_RU
    gives en_GB. A script subtag is never read as a region: for Chinese it
    picks the variant (`zh_Hant` and `zh_Hant_TW` give zh_TW, `zh_Hant_HK` and
    `zh_Hant_MO` zh_HK, `zh_Hans` zh_CN), for any other language it is
    dropped. A match whose catalogue wxWidgets did not find (a build that
    skipped the languages step) gives en_GB too, so the UI never shows a
    language the selector does not list. Both read the catalogues through a
    `wxFileTranslationsLoader`, never `wxTranslations::Get()`: the call runs
    before `load_language()` creates its first `wxLocale`, while the global
    `wxTranslations` is still null. When the saved `language` value differs
    from the canonical name of the language the UI switched to, that name is
    saved and logged, because the selector looks the saved value up among the
    listed languages and would otherwise show nothing.
  - `src/slic3r/CMakeLists.txt`: `languages.cmake`, right after
    `libslic3r_gui` is created, adds `Languages.cpp` and `UiLocales.cpp` to it
    and `cosmyx-src` to its include path.
  - `tests/CMakeLists.txt`: adds `tests/` of this folder, the
    `cosmyx_languages_offer_tests` Catch2 executable, which builds the
    wxWidgets-free rules alone.
- The code lives in this folder, not under `src/`: a source list edit in
  upstream's `src/slic3r/CMakeLists.txt` would conflict, so a CMake hook is
  needed either way, and with it the whole feature (code, tests, decision,
  changelog) is one folder to review or remove.
- The decisions live in wxWidgets-free code (`UiLocales`: `match_ui_locale`,
  `resolve_ui_locale`, `ui_locale_available`, `ui_locale_to_store`,
  `ui_locale_native_name`, `offered_ui_locales`), tested by Catch2.
- `GUI_App::current_language_code_safe()` needs no hook: it already maps by
  language part, so zh_HK reports zh_CN, pt_PT pt_BR, nl_BE nl_NL, and da, el,
  fi, ga, nb and en_GB en_US to the web services.
- Arabic (ar_SA) and Hindi (hi_IN) are not offered. No bundled ImGui font
  holds Arabic or Devanagari (`imgui_fonts_cover()` records it), and ImGui has
  neither shaping nor bidi.

## Consequences

- Adding a language is a table row, its catalogue, and its canonical name in
  the pinned wxWidgets dictionary of the test.
- If Orca drops a folder an `Upstream` row uses, or ships one a `Cosmyx` row
  uses, `test_languages_table.py` fails until the row changes.
- Removing it means deleting this folder and the seven hook lines that name
  it; the selector then lists Orca's languages again and the nine added
  catalogues are shipped but never offered.
