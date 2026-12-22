# Languages changelog

Feature `languages`, pull request [#148](https://github.com/Cosmyx/OrcaSlicer/pull/148).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: the catalogues of the added languages live in `cosmyx-src/languages/addition/` and the build copies
them into `localization/i18n/`; the build fails if Orca starts shipping one of them. Each feature can bring its
translations in its own `I18N.json`; the build writes them into the catalogues of every language, Orca's and the added
ones, so the catalogues never carry Cosmyx edits in the repository.

## 1.0.0 - 2026-12-15 {#v1-0-0}

For CosmoSlice 2.5.3-8.

### New {#v1-0-0-new}

- CosmoSlice adds nine languages OrcaSlicer does not ship: Danish, Greek, British English, Finnish, Irish, Norwegian
  Bokmal, Belgian Dutch, European Portuguese and Hong Kong Chinese. British English, Belgian Dutch, European
  Portuguese and Hong Kong Chinese start from Orca's English, Dutch, Brazilian Portuguese and Taiwanese Chinese
  catalogues and await human review; the other five are machine translated.
