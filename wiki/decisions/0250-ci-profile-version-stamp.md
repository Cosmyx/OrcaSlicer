# 0250. CI profile version stamped from the run number

## Status

Accepted.

## Context

OrcaSlicer reinstalls a vendor's system profiles on the user's machine only
when the bundled `Cosmyx.json` `version` is greater than the installed one. A
profile change shipped without a bump never reaches existing users, and bumping
by hand in each pull request conflicts between branches. The build also ships
a preset cache per vendor, stamped with the version at generation time.

## Decision

- The file keeps `AA.BB`, raised by hand for big changes. Every build writes
  `CC.DD` from the run number `n` of `build.yml`: `CC = n // 100`,
  `DD = n % 100`. Writing `n` in `DD` alone would be wrong past 99
  (`02.01.00.123` compares as newer than `02.01.01.00`).
- The `plan` job computes the version once (`profiles.py compute`); every OS
  job of `app` stamps that same value (`profiles.py stamp`) before generating
  its own preset cache. Every OS generates its own cache, so the value is
  shared, not the cache.
- The stamp rewrites only the `version` value and keeps every other byte; it
  lives in the build workspace and is never committed.
- Safety net: `compute` refuses a version not greater than the one recorded
  with the latest published release (the marker
  `<!-- cosmyx-profile-version: V -->` the release body ends with, or
  `Cosmyx.json` at that release's tag), and a run number past 9999.
- `build.yml` is never renamed, so its run number never restarts. When it
  replaces "Build all", `BB` is raised once (02.00 to 02.01).
- The run summary carries `Cosmyx profile version: AA.BB.CC.DD`.

## Consequences

- Every build, dev or release, ships profiles newer than every earlier build,
  without commits.
- After 9999 builds of one `AA.BB`, `BB` must be raised by hand; the refusal
  says so.
- Removing it means deleting the `compute` and `stamp` steps and commands;
  the version then has to be bumped by hand again.
