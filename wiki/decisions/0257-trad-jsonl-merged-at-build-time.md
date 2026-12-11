# 0257. Cosmyx translations are per-language JSON Lines merged into Orca's catalogues at build time

## Status

Accepted. Replaces the translation graft (`i18n_graft.py`, `localization/cosmyx/`)
of the old Cosmyx base.

## Context

Cosmyx adds its own UI strings and sometimes retranslates Orca's. Many feature
branches add translations at the same time, and every one of them must merge
into the others and into DEV without conflicts. Orca's catalogues
(`localization/i18n/<lang>/OrcaSlicer_<lang>.po`) are upstream files: editing
them in the repository would conflict with every upstream update. Options
considered:

- A, a copied `.po` per language with `merge=union`: union folds the lines common
  to both sides at a hunk's edge, so two appends that both end with `msgstr ""`
  lose a translation.
- B, a custom git merge driver: GitHub ignores it, and it is code to maintain.
- C, one fragment file per feature: rejected by the user.
- D, one JSON object per line in a per-language file, merged by union, and
  written into Orca's catalogues only at build time.

## Decision

Option D.

- `cosmyx-src/trad/<lang>.jsonl`, `<lang>` being Orca's folder code exactly
  (`pt_BR`, `zh_CN`); a code Orca lacks matches `[a-z]{2,3}(_[A-Z]{2})?` as a
  whole (no trailing newline), and a code that differs from Orca's only by case
  is refused. The extension is `.jsonl` in lower case: `fr.JSONL` is refused on
  every OS, because a `*.jsonl` glob would read it on Windows and skip it on
  Linux and macOS.
- An Orca language is one whose `localization/i18n/<lang>/OrcaSlicer_<lang>.po`
  exists and whose header does not carry the field `X-Cosmyx-Trad: new language`.
  `build` writes that field into the header it builds for a language Orca lacks,
  so an in-place build (`just trad-build`) is not taken for an Orca language on
  the next run. A marker in the file was chosen over asking git which catalogues
  are tracked: it needs no git, works on an exported tree, and is the same on
  every OS.
- UTF-8 without BOM, LF, final newline, no blank line. Each line is one JSON
  object in the canonical form
  `json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))`,
  the same as `jq -cS`.
- An entry has `msgid`, optional `msgctxt`, then `msgstr`, or `msgid_plural`
  with `msgstr[0]` to `msgstr[N-1]` (N is the language's `nplurals`); every
  string is non-empty and holds no control character other than tab, LF and CR
  (gettext cuts a string at NUL; the other C0 controls and DEL are never meant
  for a UI string and are invisible in review), refused with `file:line`. Optional `comment` (each line becomes `# …`, for
  `AI Translated` and `Needs human review: …`) and `flags` (a sorted subset of
  `c-format`, `no-c-format`, `boost-format`, so `msgfmt -c` checks the
  placeholders; `fuzzy` is refused, and so is `c-format` with `no-c-format`).
  Other keys are refused.
- A language Orca lacks needs one header line
  `{"header":{"Language":"xx","Plural-Forms":"…"}}`, `Plural-Forms` reading
  `nplurals=N; plural=EXPR;` on one line with N at least 1; it is refused for a
  language Orca has.
- `cosmyx-src/trad/.gitattributes` sets `merge=union` on `*.jsonl`. A line
  stands alone, so union can only fold strictly identical lines; it also
  applies to two branches that both create a new language file. Branches
  append at the end and never sort or rewrite others' lines.
- Identical lines, including identical header lines, are folded. Two lines
  with the same `msgctxt` and `msgid` but different content are an error
  naming both line numbers: that is how two branches' disagreement surfaces
  after a clean union merge.
- `scripts/cosmyx/trad.py` (Python standard library) owns the format. It is
  feature-owned and lives on the base, so the translations work can evolve it
  without rebuilding the CI twin.
  - `check [--root R]` validates every file without gettext.
  - `build --out DIR [--root R]` runs `check`, then for each language with at
    least one entry writes a temporary PO file: Orca's header block copied
    byte for byte (the text up to the first blank line, refused unless it is
    the `msgid ""` entry), or a header built from the header line, followed by
    the entries. Orca's catalogue is read with CRLF turned into LF, since a
    Windows checkout of the upstream `text=auto` files may have CRLF. It runs
    `msgcat --use-first --no-wrap` with that file first and Orca's catalogue
    second, then `msgfmt -c --check-header`, and writes
    `DIR/<lang>/OrcaSlicer_<lang>.po`. It always writes `DIR/trad.json`
    (`{"languages": [...]}`, empty when there is nothing to build). A failing
    language is named, nothing is written for it, and the exit code is 1.
  - The gettext tools come from `COSMYX_GETTEXT_BIN`, then `PATH`; a missing
    tool fails with its name and an install hint, never silently.
  - Exit codes: 0 ok, 1 failed, 2 usage.
- Cosmyx wins silently: a Cosmyx entry replaces Orca's translation of the same
  msgid, translated or fuzzy, with no notice. The overriding entry keeps the
  format flags of Orca's entry (the union of both sides' flags), so `msgfmt -c`
  still checks its placeholders against Orca's `c-format` or `boost-format`,
  whether Orca's entry is translated, fuzzy or untranslated (upstream merges
  new msgids untranslated, so that is the usual state of a string Cosmyx
  translates first). gettext does this, not a PO parser:
  `msgmerge --no-fuzzy-matching` puts the Cosmyx translations under every Orca
  msgid with Orca's flags (Cosmyx-only entries become obsolete),
  `msgattrib --translated --no-obsolete --clear-fuzzy` keeps only those
  overrides (clearing the fuzzy mark msgmerge sets on a translation that breaks
  the flags, so that `msgfmt -c` reports it rather than hiding it), and
  `msgcat --more-than=1` with the Cosmyx file adds the Cosmyx entry's own
  flags. `msgcat --more-than=1` is not used on Orca's catalogue itself: it
  skips untranslated and fuzzy entries. That file goes first in the
  `msgcat --use-first` merge, with its header block replaced by Orca's, byte
  for byte (`--clear-fuzzy` also clears a fuzzy mark on the header), so the
  built header is Orca's whether or not Cosmyx overrides a string. The build therefore needs `msgcat`, `msgmerge`,
  `msgattrib` and `msgfmt`.
- Languages Cosmyx does not translate are left as they are.
- Recipes: `just trad-check`, and `just trad-build`, which writes into
  `localization/i18n` in place (undo with `git checkout -- localization/i18n`).

## Consequences

- No hand-written PO parser: gettext does the merge and the checks. The build
  needs GNU gettext where `build` runs; `check` needs nothing.
- A Cosmyx line that equals an Orca msgid overrides Orca without warning. The
  translations work may add a report of overrides later.
- GitHub ignores union for pull request mergeability, so a pull request may
  show a conflict on these files that a git merge resolves cleanly.
- The files are append-only. Union cannot carry a deletion: when one branch
  deletes a line and another appends next to it, union keeps both sides and the
  deleted line comes back, on merge and on rebase alike. A translation is
  withdrawn by appending its corrected line in a branch that also deletes the
  old one, and the merged result must be checked; `check` refuses the case
  where both lines of a key survive with different content.
- `msgcat --use-first` drops the comments of Orca's entry when Cosmyx wins,
  which only affects the generated file.
- Removing it means deleting `cosmyx-src/trad/`, `scripts/cosmyx/trad.py`, its
  tests and fixtures, the two `trad-*` recipes, and the CI step that calls it.
