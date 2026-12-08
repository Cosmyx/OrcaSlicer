# Cosmyx CI changelog

Changes to the Cosmyx CI (`.github/`, `scripts/cosmyx/ci/`, `wiki/cosmyx-ci/`).
Changes to the app, profiles and tooling are in the root `CHANGELOG.md`.

## Rules

- Every CI change records one line here, in its own branch, in the same pull
  request. A branch without its line is not finished.
- Newest first: periods are months (`## YYYY-MM`), the current one at the top.
  Open a new period when the first change of a month lands.
- Inside a period, lines are grouped by area, always in this order: `sync`,
  `guard`, `build`, `profiles`, `release`, `signing`, `checks`, `notify`,
  `repo` (layout, recipes, shared helpers).
- Each line says what changed for someone reading the history, not how. It
  ends with the pull request link and the decisions it implements
  (`wiki/decisions/NNNN-slug.md`).
- Breaking changes, removals and migrations start with **Breaking:**,
  **Removed:** or **Migration:** and say what the reader has to do.
- Slot markers (`<!-- cosmyx-ci-slot: Tn -->`) reserve a place for each planned
  task, so parallel branches never edit the same lines. A task inserts its line
  directly under its own marker and never removes or moves a marker.

## 2026-12

### sync

<!-- cosmyx-ci-slot: T1 -->

### guard

<!-- cosmyx-ci-slot: T2 -->

### build

<!-- cosmyx-ci-slot: T3 -->

### profiles

<!-- cosmyx-ci-slot: T4a -->
- Check the Cosmyx profiles before every build (version form and increase,
  full inheritance chains) and stamp their version from the build's run
  number, so every build ships profiles newer than the last one. Pull
  request: not opened yet. Decisions: 0249, 0250.

### release

<!-- cosmyx-ci-slot: T4b -->
- Make releases from the Cosmyx build itself: version check against the
  published releases, notes, release branch and tag, then a draft release with
  the 7 deliverables and the profile version. **Removed:** the `intro` text of
  the notes. A re-dispatch reuses the tag of a failed run on the same base.
  Pull request: not opened yet. Decisions: 0251.

### signing

<!-- cosmyx-ci-slot: T5a -->

### checks

<!-- cosmyx-ci-slot: T5b -->

### notify

<!-- cosmyx-ci-slot: T0b -->
- Add problem notifications: the `notify` action posts one JSON message to the
  Cosmyx n8n webhook when a sync or a build needs a human, and never fails the
  job. Pull request: not opened yet. Decisions: 0244.

### repo

<!-- cosmyx-ci-slot: T0a -->
- Add the Cosmyx CI scaffold: upstream's `.github/` moved to
  `.github_from_upstream/` so no upstream workflow runs on the fork, a
  Cosmyx-only `.github/` with the replay list and the reviewed upstream state,
  the CI recipes in `scripts/cosmyx/ci/justfile`, the shared script helpers and
  their test runner. Pull request: not opened yet. Decisions: 0243.

<!-- cosmyx-ci-slot: M -->

<!-- cosmyx-ci-slot: B -->
