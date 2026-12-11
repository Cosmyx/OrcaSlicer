# 0259. Cosmyx changelogs: feature areas, merge by union and the entry-end rule

## Status

Accepted. Replaces the root changelog of the old Cosmyx base, with its
per-task slot markers and the decision that set them up (number 0003 on that
base, never carried onto DEV): features now write their entries in the two
changelogs of `cosmyx-src/changelog/`.

## Context

The release notes are built from `cosmyx-src/changelog/CHANGELOG.md` and
`CHANGELOG_PROFILES.md` only (decision 0251, `release_lib/notes.py`). Until
now only the Cosmyx CI wrote there (`### CI`, and `### CI - DEV twin` for the
twin branch `ci/cosmyx-dev`), while feature branches wrote a separate root
`CHANGELOG.md` cut into one slot per task, which had to be merged by hand and
never reached the notes.

Feature branches are many and parallel: they all append to the same section
of the same file, so a plain merge conflicts on every pair. GitHub does not
use `.gitattributes` merge drivers for its mergeability check, so a custom
driver would not help there, and would be code to maintain; our own merges
(integration, twin, rebases) run git, which honours the built-in `union`
driver.

The `union` driver keeps both sides of a conflicting change, ours then
theirs, but folds the lines both sides share at the edge of the change. Two
entries that end with the same line (a bare `Decisions: 0251.`, or the same
pull request) keep that line once: one entry loses its end and the release
notes show it cut. A blank separator folded the same way is harmless, since
the next `- ` line starts a new entry anyway.

## Decision

- Feature branches write their entries in `cosmyx-src/changelog/CHANGELOG.md`
  (printer profiles: `CHANGELOG_PROFILES.md`), in the format the release
  notes read: `## Unreleased`, then `### <Area>` named after the feature's
  module, then `- ` entries with two-space continuation lines and a blank
  line after each entry.
- In `CHANGELOG.md`, `### CI` stays the first area of `## Unreleased` and
  `### CI - DEV twin` the last section of the file, reserved for the twin.
  A new entry goes first under its area; a new area goes just above
  `### CI - DEV twin`. In `CHANGELOG_PROFILES.md` a new area goes at the end
  of `## Unreleased`. A feature branch never edits `### CI` nor
  `### CI - DEV twin`, and never rewrites another entry.
- `cosmyx-src/changelog/.gitattributes` sets `merge=union` on `CHANGELOG*.md`,
  next to the LF rule it already held. The CI owns that file and both
  changelogs' Rules text.
- Entry-end rule: in every area but `### CI` and `### CI - DEV twin`, the last
  line of an entry holds its pull request link (`[#N](...)`), or
  `Branch: <name>` until the pull request exists. Two branches then end their
  entries with different lines, and union keeps every line of both. The CI
  areas are left out: their entries end with their decisions, and the CI is
  one branch (and its twin), which never appends in parallel with itself.
- `scripts/cosmyx/ci/tests/test_changelog_files.py` enforces it on every pull
  request (the CI script tests run there): `### CI` first, twin last, the
  entry-end rule on both files, and real git merges of two branches adding
  entries in the same area and in two new areas, read back intact by
  `notes.parse`.

## Consequences

- Parallel feature branches merge their changelog lines without a conflict
  in git. A pull request on GitHub may still be shown as conflicting there;
  the merge itself is done with git.
- An entry whose last line breaks the rule fails the CI script tests of its
  branch before it can lose text in a merge.
- Union order is not guaranteed: two entries added at once may land in either
  order inside their area. Order inside an area carries no meaning.
- Two branches adding the same new area each write its heading; after the
  merge the area appears twice. The notes group entries by area name, so
  nothing is lost; the duplicate heading may be tidied by hand at a release.
- Removing this means dropping `merge=union`, the rule and its test, and
  accepting a hand-resolved conflict on every parallel changelog line.
