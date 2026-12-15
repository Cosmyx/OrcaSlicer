# 0122. Guards G1-G8 and their severity

## Status

Accepted. Its image parts (G1, G2, G3, G4, drift), its finding levels and
tolerant mode are superseded by 0238, which holds the rules as they stand. Amended by 0268: `.github/` is no longer
a Cosmyx path, and apply no longer sets skip-worktree bits.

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
- G5 reads `scopes` from colours.json as fnmatch globs on repository paths,
  `!` marking an exclusion. The teal family and the ignored colours come from
  its `family` and `ignore`, with the frozen defaults until it exists.
- `allow_residue` rows of colours.json permit an exact count of a colour in a
  file, both for the G5 residue and for the G7 palette check: upstream itself
  contains `#8000FF` (for example a colour picker palette), which needs such a
  row once the palette exists.
- G7 uses `git grep --cached`: it reads the committed (index) content of
  tracked files, not the working tree, so build-time edits (the translation
  catalogues the CI copies into `localization/i18n/` before apply, decision
  0256) are not refused. It runs `git -c core.quotePath=false grep -l -z`,
  so a path with a non-ASCII character, a quote or a tab is read exactly as
  stored and matched against the Cosmyx paths and the allow-list. It then
  reads the matching blobs from the index (`ls-files -s`, one
  `cat-file --batch`) and counts occurrences, not lines: a palette colour by
  the hex rule G5 uses, the name as an exact substring, on LF text, so an
  `allow_residue` count means the same for G5 and G7. The name, like a
  colour, is matched in any case (`git grep -i`, ASCII case folding when
  counting), so `cosmoslice.example` or `COSMOSLICE_DIR` is refused as well;
  an `allow_residue` row for the name counts its occurrences in every case.
  Every git call whose output the engine reads passes `--no-pager
  -c color.ui=never -c color.grep=never -c grep.fullName=false`, so the
  user's colour or grep config never changes a path, and runs without the
  variables that point git at another repository or index (git's own
  `rev-parse --local-env-vars` list, such as `GIT_DIR` or the
  `GIT_INDEX_FILE` a pre-commit hook exports, plus `GIT_NAMESPACE`), so
  `-C root` alone decides what is read. `GIT_CONFIG_PARAMETERS` and
  `GIT_CONFIG_COUNT` are kept: they may carry the `safe.directory` a CI
  needs, and the engine's own `-c` options override them. Paths are
  relative to the root the engine is given (no `--full-name`), so a root
  below the top of its repository is checked as itself. When G7 cannot
  check, its finding is at release level (a warning on a development build,
  an error that refuses a release build), never a silent pass: no `git`
  program, a root outside a git checkout, a root the index tracks nothing
  under (an archive unpacked, untracked or ignored, inside another
  repository), or a failing git call (a broken config, a workspace git
  rejects as owned by another user). A release must not ship
  unchecked. Cosmyx paths (`cosmyx-src/`, `scripts/cosmyx/`, `wiki/`,
  `src/*/Cosmyx/`, `tests/cosmyx/`, `resources/cosmyx/`, `.github/`, which
  holds the Cosmyx CI only (decision 0243), names containing `cosmyx`, and
  the justfile) are exempt.
- G5 and G8 are inactive until their tables exist, and call the guards of the
  colour and product-name plugins when those exist.
- A guard never raises: one that cannot run (a malformed row path, an
  unreadable file, a plugin bug) is an error finding under its own name, so
  apply refuses with its report. A stage that fails with any exception is
  reverted at once and reported, like a BrandingError. `allow_residue` rows
  must have a non-empty `file` and `match`, a positive integer `count` and a
  `reason`; G6 reports the others and they permit nothing.
- An image `src`, or a folder above it, that is a symlink is a G6 error and
  is never copied: git checks a symlink out as a text file on Windows.
- A text patch writes only a file of the tree under its exact spelling: a
  path that resolves outside the repository (a symlink) or that differs from
  the on-disk name only by case is refused on every OS, so macOS and Windows
  refuse what Linux refuses. Manifest rows whose paths differ only by case
  are invalid (G6).
- G6 and G7 read only the tables and the git index, so on an already branded
  tree apply runs them before it reverts the previous apply: their refusal
  writes nothing. The other pre-guards need the unbranded tree and run after
  that revert; when they refuse, apply writes the previous branded bytes back
  (re-recording their backups) and sets again the skip-worktree bits the
  revert cleared on them (the CI hide step sets them so the build is not
  marked dirty), so a refused apply always leaves the tree as it found it.
  Re-applying from the tables instead was rejected: the tables are what was
  just refused.
- Revert saves the state after each restored file, so an interrupted revert
  is completed by running it again; a recorded file whose backup is already
  gone is taken as restored, with a warning.

## Consequences

- Removing a guard: delete its function from `GUARDS` and its tests.
