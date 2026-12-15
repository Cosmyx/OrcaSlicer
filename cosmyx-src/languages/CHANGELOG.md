# Languages changelog

What the languages feature brings to the translations, newest first. One
dated entry per change, in plain words.

## 2026-12-15

- CosmoSlice adds nine languages OrcaSlicer does not ship: Danish, Greek,
  British English, Finnish, Irish, Norwegian Bokmal, Belgian Dutch, European
  Portuguese and Hong Kong Chinese. Their catalogues live in
  `cosmyx-src/languages/addition/` and the build copies them into
  `localization/i18n/`; the build fails if Orca starts shipping one of them.
  British English, Belgian Dutch, European Portuguese and Hong Kong Chinese
  start from Orca's English, Dutch, Brazilian Portuguese and Taiwanese
  Chinese catalogues and await human review; the other five are machine
  translated.
- Each feature can bring its translations in its own `I18N.json`; the build
  writes them into the catalogues of every language, Orca's and the added
  ones, so the catalogues never carry Cosmyx edits in the repository.
