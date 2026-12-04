# 0238. Branding images: replace, skip, report

## Status

Accepted. Supersedes 0121 and 0237, and the image parts of 0122 and 0123.

## Context

The image part of the branding engine had grown a review process around a
simple job: row statuses (`missing`, `to-validate`, `validated`), a user-only
`brand-validate` command, `brand-refresh`, recorded hashes of the upstream and
Cosmyx files (G1, G3), drift that warned on development builds and failed
release builds, and a status policy that could block a release. The user, who
owns the brand, judged that process useless and counter-productive and set the
rule (2026-12-04): the engine has a folder of Cosmyx images and a table of
where each image goes; if the image's target exists in the tree it is
replaced, if it does not it is skipped, and if OrcaSlicer has a new brand
image the table lacks it is highlighted in the build report. Nothing more.

## Decision

- Data: the Cosmyx images in `cosmyx-src/branding/overlay/<target path>` and
  the table `cosmyx-src/branding/manifest/<group>.json`, one row per target
  path. A row needs only `path`; a row without an overlay file records an
  OrcaSlicer image that is known and kept.
- Apply: a row with an overlay file replaces its target when the tree has it,
  and is skipped, and listed in the report (G3, info), when it does not. The
  overlay never creates a file. An overlay file without a row is not applied
  (G2, warning).
- Report: an OrcaSlicer image found by the existing discovery (teal SVGs under
  `resources/images` and `resources/web`, files matching the logo name
  patterns) without a row is listed as a new OrcaSlicer image (G4, warning)
  in the report JSON and under its own heading in the step summary.
- None of this ever fails a build, and development and release builds treat
  images the same way. The only image errors left are a table that cannot be
  read (G6) and a symlinked overlay file (G2), which would differ by OS.
- Removed: the statuses, `brand-validate` and `--i-am-the-user`,
  `brand-refresh`, the status policy, the hash checks G1 and G3, drift levels
  and tolerant handling for images. `brand-sync` adds a `{"path": ...}` row
  for every new OrcaSlicer image and overlay file, drops a row that has
  neither an overlay file nor a target, and keeps every other row as written.
- Older fields (`status`, `upstream_sha256`, `override_sha256`, `size`,
  `usage`, `kind`, `source`, `source_ref`, `format`) are accepted and ignored,
  so branches that still ship tables in the older format keep loading. The
  review tables show, per row, whether a Cosmyx image replaces the OrcaSlicer
  one or it is kept (and `usage` when present). A stale review table is a
  warning.
- Colours (G5), the product name (G8), G7 and the strict or tolerant mode of
  their text rows are unchanged.

## Consequences

- A Cosmyx image reaches every build, release included, as soon as it is
  committed; nothing asks for an approval step. Reviewing an image is done on
  the pull request that adds it.
- An upstream change under a replaced image goes unnoticed by the engine: the
  Cosmyx image keeps replacing whatever the target holds.
- A new upstream brand image never blocks a build; it shows in the report
  until it gets a row.
- Removing it: restore the statuses, the hash fields and their checks, the
  status policy and the `validate` and `refresh` commands from the history of
  `scripts/cosmyx/branding/` (before this decision), and give every row its
  fields back.
