# 0122. Guards G1-G8 and their severity

## Status

Accepted. Its image parts (G1, G3, G4 levels, drift and tolerant mode for
images) are superseded by 0238.

## Context

The branding edits hundreds of files the tables describe by hash and by
count. Upstream changes those files on its own schedule, and `MIXED` (DEV
merged with upstream) must keep building to show merge problems.

## Decision

- `scripts/cosmyx/branding/guards.py` runs before (`pre`) and after (`post`)
  apply: G1 overlay hash, G2 no orphan overlay, G3 upstream file and hash,
  G4 every teal SVG and branding image has a row, G5 colour literal counts and
  teal residue, G6 tables valid, canonical and rendered, G7 no palette colour
  or "CosmoSlice" in tracked upstream-owned files, G8 product-name patch
  counts and unchanged `SLIC3R_APP_KEY` lines.
- Drift, an upstream change the tables have not caught up with (G3, G4),
  follows the `to-validate` level of the status policy (decisions 0121 and
  0237): a warning on development builds, an error on release builds. `just brand-sync` or
  `just brand-refresh` catches up. Every other finding is an error on every
  build.
- Tolerant mode. The tables are written for DEV, but the same branches are
  also replayed onto older upstream tags (`integration/<tag>`, built through
  a pull request into `cosmyx-ci/<tag>`), where a row may name a file or a
  text that tag does not have yet. `brand_mode` is `strict` by default and on
  DEV, where a missing target means upstream removed something and must
  fail. It is `tolerant` for a pull request into `cosmyx-ci/<BASE>` with BASE
  other than DEV and for an `integration/*` ref (pushed, or checked out
  locally at the root of the tree), never for a release build;
  `COSMYX_BRAND_MODE` or `--mode` overrides it. In tolerant mode a G5 or G8
  text row whose file, or whose text, the tree lacks entirely is skipped with
  a warning (a text found with another count stays an error), and an
  override of an upstream file that is gone is not written, with a G3
  warning, instead of creating a file the older tree never had. The
  cosmyx-prepare action runs `cli.py mode` once and exports
  `COSMYX_BRAND_MODE`, so its real-tree tests and apply agree. The real-tree
  tests resolve the mode once against the checkout with the same
  `brand_mode`, so `just test-scripts` in an integration worktree agrees with
  `just brand-check` there. Detection
  lives in the engine (tested, no workflow expression) rather than in each
  workflow, because the integration base is already encoded in the ref
  names. Strict mode output and behaviour are unchanged.
- G5 reads `scopes` from colours.json as fnmatch globs on repository paths,
  `!` marking an exclusion. The teal family and the ignored colours come from
  its `family` and `ignore`, with the frozen defaults until it exists.
- `allow_residue` rows of colours.json permit an exact count of a colour in a
  file, both for the G5 residue and for the G7 palette check: upstream itself
  contains `#8000FF` (for example a colour picker palette), which needs such a
  row once the palette exists.
- G7 uses `git grep` on tracked files and skips with a warning outside a git
  checkout. Cosmyx paths (`cosmyx-src/`, `scripts/cosmyx/`, `wiki/`,
  `src/*/Cosmyx/`, `localization/cosmyx/`, names containing `cosmyx`, the
  changelog and the justfile) are exempt.
- G5 and G8 are inactive until their tables exist, and call the guards of the
  colour and product-name plugins when those exist.
- A guard never raises: one that cannot run (a malformed row path, an
  unreadable file, a plugin bug) is an error finding under its own name, so
  apply refuses with its report. A stage that fails with any exception is
  reverted at once and reported, like a BrandingError. `allow_residue` rows
  must have a non-empty `file` and `match`, a positive integer `count` and a
  `reason`; G6 reports the others and they permit nothing.
- An overlay file, or a folder above it, that is a symlink is a G2 error and
  is never copied: git checks a symlink out as a text file on Windows.
- A text patch writes only a file of the tree under its exact spelling: a
  path that resolves outside the repository (a symlink) or that differs from
  the on-disk name only by case is refused on every OS, so macOS and Windows
  refuse what Linux refuses. Manifest rows whose paths differ only by case
  are invalid (G6).
- Revert saves the state after each restored file, so an interrupted revert
  is completed by running it again; a recorded file whose backup is already
  gone is taken as restored, with a warning.

## Consequences

- A new upstream icon never breaks `MIXED` or a pull request, but blocks a
  release until it is synced and validated.
- An integration onto an older upstream tag builds with the DEV tables; the
  skipped rows are listed as warnings in the log and the step summary.
- Removing tolerant mode: delete `brand_mode`, `split_absent`, the
  `applicable`/`overlay_skips` calls and the prepare step that exports the
  mode; older tags then need their own tables.
- Removing a guard: delete its function from `GUARDS` and its tests.
