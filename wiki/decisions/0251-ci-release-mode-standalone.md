# 0251. CI release mode, standalone

## Status

Accepted. Takes over the RELEASE mode of decision 0236 for the Cosmyx build.

## Context

The RELEASE mode of decision 0236 prepared the release (version check, notes,
branch and tag), then dispatched "Build all", and a separate, hooked copy of
upstream's `publish_release.yml` created the draft. With one Cosmyx build
workflow (decision 0248) the whole release runs in one run, and upstream's
publish workflow is no longer active on the fork.

## Decision

- `release.py plan` (the `plan` job, release mode) keeps the behaviour of
  0236: version from `cosmyx_version.py` (no bump), a suffixed base refused,
  branding checked on the release ref, notes from `CHANGELOG.md` since the
  previous release, branch `release/<version>_<YYYYMMDD>` and annotated tag
  `v<version>` on the notes commit, pushed in one atomic push. New: a version
  already published, or not newer than the newest published release, is
  refused.
- No `intro` input: the notes come from the changelog only. A `dry_run`
  input pushes nothing and creates no draft.
- A failed run leaves its branch and tag. A re-dispatch on the same base
  reuses them when the tag points to that base or to its notes commit; any
  other tag is refused with what to delete by hand. The CI never deletes a
  tag.
- `release.py publish` (the `publish` job) creates the draft on that tag from
  the run's own artifacts: exactly the 7 deliverables (DMG, two installers,
  two zipped portables, two AppImages). The body ends with the profile
  version marker of decision 0250. An existing draft is updated; a published
  release or a pre-release is refused. Publishing the draft stays manual.
- The feature-owned scripts it calls (`cosmyx_version.py`, the branding
  engine) are run as subprocesses; missing in release mode, they fail the run.

## Consequences

- One dispatch makes the branch, the tag, the signed build and the draft.
- A release is only possible from a branch that carries the feature scripts
  (the integration branch).
- Removing it means deleting `release.py`, `release_lib/` and the release
  steps of `build.yml`.
