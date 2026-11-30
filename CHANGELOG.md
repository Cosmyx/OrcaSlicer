# Changelog

Changes made in the Cosmyx fork of OrcaSlicer. Upstream changes are not listed
here; see the upstream release notes.

## Rules

- Every change records one line here, in its own branch, in the same pull
  request. A branch without its line is not finished.
- Newest first: periods are months (`## YYYY-MM`), the current one at the top.
  Open a new period when the first change of a month lands.
- Inside a period, lines are grouped by area, always in this order:
  `repo` (tooling, layout, docs), `libslic3r` (slicing core), `GUI`,
  `i18n` (translations), `CI-release` (workflows, signing, releases).
- Each line says what changed for someone reading the history, not how. It
  ends with the pull request link and the decisions it implements
  (`wiki/decisions/NNNN-slug.md`).
- Breaking changes, removals and migrations start with **Breaking:**,
  **Removed:** or **Migration:** and say what the reader has to do.
- Slot markers (`<!-- cosmyx-slot: Tn -->`) reserve a place for each planned
  task, so parallel branches never edit the same lines. A task inserts its line
  directly under its own marker and never removes or moves a marker.

## 2026-11

### repo

<!-- cosmyx-slot: T0 -->
- Add the Cosmyx foundation: the libslic3r and GUI Cosmyx modules with their
  one-line upstream hooks, the cosmyx_tests suite, this changelog, the decision
  register under `wiki/decisions/`, the justfile and the Cosmyx checks
  workflow. Pull request: https://github.com/Cosmyx/OrcaSlicer/pull/86. Decisions: 0001, 0002, 0003, 0004.

### libslic3r

<!-- cosmyx-slot: T1 -->

<!-- cosmyx-slot: T2 -->

<!-- cosmyx-slot: T3 -->

<!-- cosmyx-slot: T4 -->

### GUI

<!-- cosmyx-slot: T5 -->

<!-- cosmyx-slot: T6 -->

<!-- cosmyx-slot: T7 -->

<!-- cosmyx-slot: T11b -->

<!-- cosmyx-slot: T11c -->
- **Breaking:** every Orca teal role changes colour. CosmoSlice now follows
  the Cosmyx charter, one colour per role, validated by the user on
  2026-11-30: selection, focus, tabs, toggles, links and OK buttons are blue;
  violet only marks progress, loading, the current step and the brand mark;
  checked boxes and finished flows are green; modified values are the
  attention yellow; errors are the charter red; decorative icon accents and
  hover borders are grey; the dark greys follow the charter ramp. The lavender
  and `#382D43` targets are gone. Colour mappings may now be scoped to files
  and to a line pattern (colours.json schema 2; schema 1 tables are still
  read), the tuple rows are counted after the hand-written rows, and the build
  fails if a dark-map key appears twice. Every mapping is validated, including
  the rows that read a site's role beyond the charter decisions.
  The default filament colour is the dark grey `#242323` instead of the teal,
  any teal left fails the build unless allow-listed, URL fragments and
  numeric character references are never taken for colours, and on an older
  upstream base (tolerant mode, decision 0122) literal rows whose file or text
  that tree lacks are skipped with a warning. Everything is applied at build
  time, with no upstream edit. Recipes
  `just brand-colour-candidates` and `brand-colour-literals`. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/102. Decisions: 0127, 0128,
  0129, 0130, 0230.

<!-- cosmyx-slot: T11d -->
- Propose charter-coloured versions of the teal SVG icons for review: `just
  brand-candidates` recolours them with the validated colour mappings,
  resolved per icon so each takes its role's colour (blue for pictograms
  and for selected, active and hover states, green for checks and success,
  violet for loading, steps, logos and illustrations), into `build/cosmyx/`, `just brand-review`
  shows them before and after on the light and dark backgrounds, and `just
  brand-accept` moves the approved ones into the overlay as rows to
  validate. All 524 teal SVG icons are in the overlay in the charter
  colours. The small pictograms are in the charter blue, which the user
  chose over grey (too faint); they and the other 107 blue, green, violet
  and yellow icons are validated. The 22 logos and illustrations (printer,
  AMS, nozzle and spool pictures, the Orca whale pictures) are in the brand
  violet and validated too; only the filament-colour placeholder, which
  stays grey, waits for review. On an older upstream base (tolerant
  mode, decision 0122) the icons that tree lacks are left out. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/110. Decisions: 0131, 0230.

<!-- cosmyx-slot: T11e -->

<!-- cosmyx-slot: T11f -->

### i18n

<!-- cosmyx-slot: T8 -->
- Translate the Cosmyx strings: per-feature catalogues under
  `localization/cosmyx/` (cht-nozzle, ironing-temperature, models) for every
  OrcaSlicer language, seeded from the previous Cosmyx branch, grafted into
  the OrcaSlicer catalogues by every desktop build, Flatpak included (its
  container workspace is trusted for git), without marking the build "-dirty"
  (the edited files are hidden from git diff).
  Recipes `just i18n-extract`, `i18n-seed`, `i18n-graft`, `i18n-ungraft`,
  `worktree-hidden`. The graft accepts UTF-8 catalogues only, reads strings
  holding Unicode line separators, and never glues an entry to a catalogue
  without a final newline. Pull request: pending. Decisions: 0080, 0081, 0082
  (superseded), 0083, 0084, 0085, 0086, 0087, 0088.

### CI-release

<!-- cosmyx-slot: T9 -->

<!-- cosmyx-slot: T10 -->

<!-- cosmyx-slot: T11a -->
- Apply the Cosmyx branding at build time from tables under
  `cosmyx-src/branding/` (image manifest of 560 rows, all missing for now,
  and the vendored overlay), with guards before and after, an exact revert,
  and a clean git tree. Unvalidated rows warn on development builds and fail
  release builds. Malformed tables, symlinks, case-only path differences and
  failing stages are refused and reverted with a report, and an interrupted
  revert can be resumed. Builds of a tree whose upstream base is not DEV
  (integrations onto older upstream tags) brand in tolerant mode: a row whose
  target file or text that tree lacks is skipped with a warning; DEV and
  release builds stay strict (`just brand-mode`, `brand-apply tolerant`); a
  local `integration/<tag>` checkout and its real-tree tests are tolerant too. Recipes `just brand-check`, `brand-apply`, `brand-revert`,
  `brand-sync`, `brand-refresh`, `brand-validate` (user only), `brand-table`;
  workflow in `wiki/cosmyx/branding.md`. Pull request: pending. Decisions:
  0120, 0121, 0122, 0123.

<!-- cosmyx-slot: T13 -->
