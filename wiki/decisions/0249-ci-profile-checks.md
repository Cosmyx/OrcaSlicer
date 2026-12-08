# 0249. CI profile checks before the build

## Status

Accepted.

## Context

A Cosmyx profile that inherits a preset OrcaSlicer does not load (a typo, a
parent file left out of `resources/profiles/Cosmyx.json`, a cycle) is dropped
silently by the app, and the user sees a printer or a filament vanish. A
profile version OrcaSlicer cannot compare, or one not newer than the shipped
one, means existing users never get the new profiles. Both were found by hand
until now, after a full build.

## Decision

- The `tests` job of the Cosmyx build runs `profiles.py check`
  (`just ... profiles-check`) before anything is built; a failure stops the
  run. Nothing else is checked for now.
- Version: `Cosmyx.json` `version` is `AA.BB.CC.DD`, exactly two ASCII digits
  per part, the form OrcaSlicer compares as major, minor and `CC*100 + DD`;
  and the version the run will stamp (decision 0250) is greater than the one
  recorded with the latest published GitHub release.
- Inheritance: every `inherits` of a listed preset resolves, within its own
  type, to a preset present in a file and listed in `Cosmyx.json`, or for a
  filament to an `OrcaFilamentLibrary` filament, up to a root, with no cycle.
  Names come from the preset files, as OrcaSlicer reads them.
- Each error gives the file, the broken link and the chain that reaches it.
- A branch without `Cosmyx.json` skips with a notice.
- The checks run on synthetic fixtures in the script tests
  (`scripts/cosmyx/ci/tests/fixtures/profiles/`), never on the real profiles,
  which live on a feature branch.

## Consequences

- A broken chain or a version that cannot ship fails in seconds, before the
  hour-long build.
- The check needs a GitHub token to read the latest release; offline it runs
  with `--latest-version none`.
- Removing it means deleting the `profiles-check` step of the `tests` job, the
  `check` command of `profiles.py` and its tests.
