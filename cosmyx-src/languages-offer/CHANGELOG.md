# Offered UI languages changelog

Feature `languages-offer`, pull request [#154](https://github.com/Cosmyx/OrcaSlicer/pull/154).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: the language table and the fallback rule live in `cosmyx-src/languages-offer/`, joined to Orca by
single hook lines in `src/slic3r/GUI/GUI_App.cpp`, `src/slic3r/GUI/Preferences.cpp`, `src/slic3r/CMakeLists.txt` and
`tests/CMakeLists.txt`, which `test_languages_glue.py` pins.

## 1.0.0 - 2026-12-15 {#v1-0-0}

For CosmoSlice 2.5.3-8.

### New {#v1-0-0-new}

- Preferences offers exactly 22 UI languages, each under its own name. The nine languages Cosmyx adds (Danish, Greek,
  British English, Finnish, Irish, Norwegian Bokmal, Belgian Dutch, European Portuguese, Hong Kong Chinese) now appear
  and load, and the Orca languages Cosmyx does not offer (Catalan, Czech, Basque, Hungarian, Lithuanian, Brazilian
  Portuguese, Russian, Thai, Turkish) are hidden; their catalogues still ship.
- A saved or system language that is not offered switches the interface to the closest offered one. The closest is
  the same code, else the same language, else British English, and that language is saved so Preferences shows it.
  Users who had English, or a hidden language, find British English selected after the update.
