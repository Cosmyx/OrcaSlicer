# 0238. Branding rows: dest/src images, counted text rows, release level

## Status

Accepted. Supersedes 0121 and 0237, the image parts and tolerant mode of
0122, and the image parts of 0123. Amended by 0263, which 0268 withdraws: `COSMYX_BRAND_MODE` no
longer exists, and the ref alone sets the release level.

## Context

The branding engine had grown a review process around a simple job: row
statuses, a user-only validation command, recorded hashes of the OrcaSlicer
and Cosmyx files, drift levels, a status policy, and a strict or tolerant mode
for text rows chosen from the ref. The user, who owns the brand, judged that
process useless and set the rules (2026-12-04):

- an image table names, for each OrcaSlicer image, the Cosmyx image that
  replaces it, with both a `src` and a `dest`, so the right file is targeted
  and the right renaming applied when the Cosmyx image is not named as
  `dest` expects;
- a row whose target the tree lacks is expected (the Cosmyx tables can be
  newer than the OrcaSlicer base being built) and never fails;
- a new OrcaSlicer brand image, or a text found with another count, refuses a
  release and is only a warning elsewhere; every build states every finding
  in its report;
- the tables are converted to the new format rather than read in both.

## Decision

- Image rows (`cosmyx-src/branding/manifest/<group>.json`, schema 2, rows
  sorted by `dest`): `{"dest", "src"}` copies the bytes of
  `cosmyx-src/branding/<src>` over the repository file `dest`; `{"dest"}`
  records an OrcaSlicer image kept on purpose, never a finding. `src` may have
  any name (the renaming) but the extension of `dest`: bytes are copied,
  never converted. `usage` (free text, shown in the review tables) is the
  only other field.
- Table errors, on every build (G6): a table that cannot be read, another
  schema, an unknown field, an unclean, duplicate, case-only duplicate or
  misplaced `dest`, unsorted rows, and a `src` that is missing, a symlink (git
  checks it out as a text file on Windows) or of another extension. Every
  path a table names must be portable to macOS, Linux and Windows
  (`check_relative`): none of `< > : " | ? *` or a control character, no
  Windows device name (`CON`, `PRN`, `AUX`, `NUL`, `COM1`-`COM9`,
  `LPT1`-`LPT9`, any case, any extension), no part ending with a dot or a
  space. Such a name validates on macOS and Linux but breaks the Windows
  checkout, so it is refused on every OS.
- A row with `src` whose `dest` the tree lacks is skipped (G3, info, every
  build). The engine never creates a file. The tree has `dest` when it holds
  a regular file under that exact spelling (compared with the folder's
  entries), so a case-only spelling is skipped on every OS alike. A `dest`
  that is a symlink, or under a symlinked folder, is a table error (G6): the
  overlay never writes through a link.
- An OrcaSlicer brand image without a row (teal SVGs under
  `resources/images` and `resources/web`, files matching the logo name
  patterns) is a new OrcaSlicer image (G4) at release level.
- A Cosmyx file no row points at is unused and is not a finding.
- Text rows (colour literals in `colours.json`, product-name patches in
  `product-name/patches.json`) share one format, `{"file", "old", "new",
  "count"}` plus an optional `"reason"`, any other key being a table error.
  `textpatch.triage` sorts them: found exactly `count` times, applied; found
  0 times or file absent, a stale row, skipped (info, every build); found
  another number of times, not applied, at release level. `textpatch.findings`
  turns a triage into findings; `textpatch.apply` writes the applied rows.
  The rows are triaged again right before they are applied, on the files as
  the earlier stages left them, so no row is dropped without a finding. A
  row found as expected on the unbranded tree but not after an earlier stage
  wrote its file (the overlay replaced it, another row changed its text) is
  a conflict within the tables, not a newer table on an older base: it is
  at release level whether its text is now absent or of another count. A
  release-level error found then refuses the build and puts back the tree as
  apply found it.
  Teal left in the colour scopes after apply (G5 post) is at release level
  too, since a row not applied on a development build leaves its teal.
- Release level is one public helper, `branding.release_level(kind)`: `error`
  on a release build (`release/*` branches and tags, `ref_kind`), `warning`
  otherwise. An error before apply refuses the build with nothing written.
- Every finding, info included, is listed in the report JSON
  (`build/cosmyx/branding-report.json`: `findings`, `skipped_rows`,
  `new_orca_images`), the log and the step summary of every build kind.
- No strict or tolerant mode: a stale row is info on every build, so the
  integration builds onto older upstream tags need no mode of their own.
- `brand-sync` adds `{"dest"}` for every new OrcaSlicer image, drops a row
  without `src` whose `dest` is gone, keeps every other row as written, and
  never writes a `src`.
- Tables in the older formats (image rows with `path`, statuses and hashes;
  text rows with `find`/`replace`) are converted once, outside the engine,
  and committed converted; the engine reads only the format above.

## Consequences

- A Cosmyx image reaches every build as soon as its row points at it;
  reviewing it is done on the pull request that adds it.
- An upstream change under a replaced image goes unnoticed: the Cosmyx image
  keeps replacing whatever `dest` holds.
- A new upstream brand image or a text row whose count changed never blocks a
  development build but blocks a release until the table is updated; the
  report of every build shows it until then.
- A branch that still ships tables in an older format fails G6 until its
  tables are converted.
- Removing it: give `release_level`'s callers a fixed level to let releases
  ship these findings; restoring statuses, hashes or the mode means restoring
  them from the history of `scripts/cosmyx/branding/` before this decision.
