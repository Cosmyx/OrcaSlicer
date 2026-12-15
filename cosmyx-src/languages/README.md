# Languages

The Cosmyx translations, written into Orca's catalogues at build time by
`apply_languages.py`, a step of `cosmyx_steps.py` that `ci.py` runs. Nothing
here is committed in `localization/i18n/`, so merging Orca never conflicts.

- `addition/<lang>/OrcaSlicer_<lang>.po`: the catalogues of the languages
  Cosmyx adds (da_DK, el_GR, en_GB, fi_FI, ga_IE, nb_NO, nl_BE, pt_PT,
  zh_HK). The step copies each one to `localization/i18n/<lang>/`, and fails
  if Orca already ships that folder: Orca has added the language, and the
  two catalogues have to be reconciled by hand.
- `cosmyx-src/<feature>/I18N.json`: the translations a feature adds, for Orca's
  languages and the added ones. The step sets the msgstr of an entry that
  already exists (and clears its fuzzy flag), and appends the others.

## I18N.json

UTF-8 JSON. Keys are catalogue folder names of `localization/i18n/` or
`addition/`; each holds a list of entries:

```json
{
  "fr": [
    {"msgid": "Cosmyx cloud", "msgstr": "Cloud Cosmyx"},
    {"msgctxt": "Navigation", "msgid": "Back", "msgstr": "Retour"},
    {"msgid": "%1% printer", "msgid_plural": "%1% printers",
     "msgstr": ["%1% imprimante", "%1% imprimantes"]}
  ]
}
```

- `msgctxt` is optional; an entry is identified by (msgctxt, msgid).
- A plural entry has `msgid_plural` and exactly as many `msgstr` forms as the
  catalogue's `Plural-Forms` header says (`nplurals`).
- Strings are plain text: a newline is a real newline, not `\n` escaped twice.
- The step fails, writing nothing, on an unknown language folder, a malformed
  entry, a wrong number of plural forms, or one entry translated differently
  by two features.

Tests: `python3 -m unittest discover -s cosmyx-src/languages -p 'test_*.py'`.
