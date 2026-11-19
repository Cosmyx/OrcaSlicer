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
  one-line upstream hooks, the cosmyx_tests suite (built and run by every
  test leg, the flatpak one included, whose test asset keeps the
  `resources/cosmyx` and `resources/info` folders the suite reads, checked
  in whichever workflow file the upstream base keeps that job), this
  changelog, the decision register under `wiki/decisions/`, the justfile and
  the Cosmyx checks workflow. Pull request: https://github.com/Cosmyx/OrcaSlicer/pull/86. Decisions: 0001, 0002, 0003, 0004, 0005.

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
- Ship the CosmoSlice application icon, About dialog logos and splash
  screen in Cosmyx builds: 11 files vendored from CosmoSlice (window,
  taskbar and Linux desktop icons, About banner, splash) and 6 rasters
  derived from the CosmoSlice SVG master by `just brand-derive` in a pinned
  resvg image (multi-size Windows icon, macOS app icon, MSIX tiles). The
  other logos (file-type icons, bed texture, web and dialog logos) keep the
  Orca files for now. Pull request: #101. Decisions: 0124, 0125, 0126.

<!-- cosmyx-slot: T11c -->

<!-- cosmyx-slot: T11d -->

<!-- cosmyx-slot: T11e -->

<!-- cosmyx-slot: T11f -->

### i18n

<!-- cosmyx-slot: T8 -->
- Translate the Cosmyx strings: per-feature catalogues under
  `localization/cosmyx/` (cht-nozzle, ironing-temperature, models) for every
  OrcaSlicer language, seeded from the previous Cosmyx branch, grafted into
  the OrcaSlicer catalogues by every desktop build, Flatpak included (its
  job hooked in whichever workflow file the upstream base keeps it, its
  container workspace trusted for git), without marking the build "-dirty"
  (the edited files are hidden from git diff).
  Recipes `just i18n-extract`, `i18n-seed`, `i18n-graft`, `i18n-ungraft`,
  `worktree-hidden`. The graft accepts UTF-8 catalogues only, reads strings
  holding Unicode line separators, and never glues an entry to a catalogue
  without a final newline. A script test fails when the catalogues are out of
  date with the sources, and `just i18n-coverage` lists the missing
  translations (a gate with `COSMYX_I18N_STRICT=1`). Pull request: pending. Decisions: 0080, 0081, 0082
  (superseded), 0083, 0084, 0085, 0086, 0087, 0088.

### CI-release

<!-- cosmyx-slot: T9 -->

<!-- cosmyx-slot: T10 -->

<!-- cosmyx-slot: T11a -->
- Apply the Cosmyx branding at build time from tables under
  `cosmyx-src/branding/`, with guards before and after, an exact revert, and a
  clean git tree. Image rows are `{"dest", "src"}` (the Cosmyx file `src`,
  any name, copied over `dest`) or `{"dest"}` (OrcaSlicer image kept); a row
  whose `dest` the tree lacks is skipped. Colour and product-name text rows
  share one format, `{"file", "old", "new", "count", "reason"?}`: a stale row
  is skipped. Skipped rows are info on every build; a new OrcaSlicer image
  without a row and a text row found with another count are warnings on
  development builds and refuse a release; every build report lists every
  finding. **Breaking:** the image tables move to schema 2 and text rows lose
  `find`/`replace`; tables in the older formats are refused until converted,
  and the strict/tolerant mode (`just brand-mode`, `--mode`,
  `COSMYX_BRAND_MODE`) is gone. Malformed tables, symlinks, case-only path
  differences and failing stages are refused and reverted with a report, and
  an interrupted revert can be resumed. Recipes `just brand-check`,
  `brand-apply`, `brand-revert`, `brand-sync`, `brand-table`; workflow in
  `wiki/cosmyx/branding.md`. Pull request: #99. Decisions: 0120, 0122, 0123,
  0238 (superseding 0121 and 0237).

<!-- cosmyx-slot: T13 -->
