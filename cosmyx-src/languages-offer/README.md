# Offered UI languages

CosmoSlice offers exactly 22 UI languages in Preferences, each shown by its
own name, and the UI always runs in one of them. Why and how: `DECISION.md`.

| What | Where |
|---|---|
| The offered languages, one row each | `UiLocaleTable.inc` |
| Matching rules (wxWidgets-free) | `UiLocales.hpp`, `UiLocales.cpp` |
| The selector and `load_language()` side | `Languages.hpp`, `Languages.cpp` |
| Build wiring | `languages.cmake` (GUI library), `tests/CMakeLists.txt` (tests) |
| Catch2 tests | `tests/test_ui_locales.cpp`, `tests/test_ui_locale_selector.cpp` |
| Source and table tests | `test_languages_glue.py`, `test_languages_wx_catalogue.py`, `test_languages_table.py` |

The catalogues themselves come from the languages feature
(`cosmyx-src/languages/`). This feature adds no translatable string, so it
has no `I18N.json`.

Tests:

```sh
python3 -m unittest discover -s cosmyx-src/languages-offer -p 'test_*.py'
ctest --test-dir build/tests -R cosmyx_languages_offer   # in a full build
```
