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

- A regeneration that pushed its target and then failed (writing the built
  targets file or the summary) now reports a failure that names the pushed
  tip, instead of a failed run that looks like the target never moved. Pull
  request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions:
  0254.
- The run that moves a target to a new upstream reference now follows what
  the regeneration built in every later step: the notifications pair the new
  tag with its own commit, the guard compares with the upstream `.github` the
  target was built on (no false `guard-upstream-changed`), the release check
  no longer reports the new tag as a newer release, and the pull requests are
  tested with the targets file the target was built with. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0254.
- Fix three holes of the sync targets: a dry run no longer fails the release
  check on `--dry-run`; a pull request that moves DEV's `upstream_ref` gets DEV
  rebuilt on the new tag in the same run (the notification names it); and the
  pull requests are tested on every run, so the Cosmyx comment of a pull
  request rebased by hand, already on the target or left alone is updated
  instead of still claiming a conflict. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0254.
- **Breaking:** the sync regenerates the targets of
  `.github/cosmyx/sync-targets.json`, which replaces
  `.github/cosmyx/dev-replay.json` (and its `rebase_prs`): `Upstream` follows
  upstream `main` with `ci/cosmyx` replayed (previous tip on
  `Upstream-previous`), and `DEV` is pinned to the upstream tag `v2.5.3` with
  the twin CI branch `ci/cosmyx-2.5.3` replayed (previous tip on
  `DEV-previous`), so DEV only moves through a reviewed change of its CI branch
  or of the pinned tag. One matrix job per target, each with its own
  notification naming the target. **Migration:** today's DEV becomes
  `Upstream`; push `ci/cosmyx-2.5.3`, then regenerate DEV once by hand with
  this code. Pull request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140).
  Decisions: 0254.
- **Breaking:** the sync never rewrites a pull request any more: it tests each
  open pull request to a target against it and reports the ones that would
  conflict, with the exact rebase command, in one comment updated in place and
  in the `prs-in-conflict` notification. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0254.
- Report a stable upstream release newer than the tag DEV is pinned to with
  the new notification `upstream-release-available`, on every run while it
  exists (n8n deduplicates); DEV never moves to it on its own. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0254.
- **Removed:** the GitHub issues of the sync (regeneration failed, pull
  requests in rebase conflict) and the `issues: write` permission: the
  notification and the run summary are the report. Close the open
  `Cosmyx upstream sync: ...` issues by hand. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0254.
- List the CI decisions DEV may replay in `.github/cosmyx/dev-replay.json`
  (`decisions`, now 0243 to 0253) instead of a fixed range in the sync code,
  read at each replayed branch tip, so a new CI decision only adds its number
  there; the CI tests fail when a decision the CI cites is not listed. This
  unblocks the sync that refused decision 0253. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0245.

<!-- cosmyx-ci-slot: T1 -->
- Add the Cosmyx upstream sync (`upstream-sync.yml`, 23:00 and 11:00 UTC):
  DEV is regenerated as upstream + rename commit + the replay list and
  force-pushed with a lease, the old tip kept as `DEV-previous`; the open pull
  requests to DEV are rebased onto it while `rebase_prs` is true (each from
  the DEV it contains, stacked ones after their parent, with deterministic
  shas), conflicts reported on
  the pull request, in one issue and to n8n; any failed or cancelled job is
  notified. **Removed:** the
  `mirror`, `mixed` and `workflow-policy` jobs, so `MIXED` and `Orca-Upstream`
  are no longer updated. Pull request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0245, 0246.
- Add `twin-rebuild`, which rebuilds a twin CI branch such as
  `ci/cosmyx-2.5.3` locally: its tag's rename commit, every CI commit of
  `ci/cosmyx` replayed with the sync's own code, then the twin's adaptation
  commits, found by their `Cosmyx-Twin-Adaptation` trailer and re-applied; it
  stops on a conflict with the steps to finish and never pushes. The sync now
  sends `twin-behind` on every run while the twin lags its source, with the
  missing commits. **Migration:** mark each adaptation commit of a twin with
  `Cosmyx-Twin-Adaptation: <twin branch>` before its first rebuild. A rebuilt
  twin is reviewed in a pull request that is closed, never merged, and lands
  with `git push --force-with-lease`; a twin the sync cannot compare (a merge
  or a hand-made commit on it, a fetch error) is notified as a failed
  `twin-behind`. Pull request: not opened yet. Decisions: 0254.

### guard

- `ack` on a twin CI branch now works without `--upstream-ref`: it reads the
  fetched tag the state is pinned to when no remote branch has that name, and
  its closing line names the CI branch the state belongs to
  (`ci/cosmyx-2.5.3` for a state pinned to `v2.5.3`) instead of always
  `ci/cosmyx`. Pull request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140).
  Decisions: 0254.

- **Removed:** the guard issue and the `--issue` option of `guard.py check`:
  each file item of `guard-upstream-changed` now carries the kind of change,
  the renamed path, our copies and the upstream comparison link, and the run
  turns green again on the first sync after the ack. The guard runs once per
  sync target, on the state file of the CI branch the target replays. Pull
  request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140).
  Decisions: 0254.
<!-- cosmyx-ci-slot: T2 -->
- Add the upstream `.github` guard: each sync fails only when upstream changes
  a file we copy (now including `scripts/sign_windows.ps1`), lists the other
  `.github` changes, keeps one issue up to date and never holds DEV back; the
  `ack` recipe records a reviewed change on `ci/cosmyx` and the issue closes on
  the next green run; a file upstream deleted stops being tracked only when
  `ack` names it, since a heavily edited rename looks the same. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0247.

### build

<!-- cosmyx-ci-slot: T3 -->
- Add `Cosmyx build`, the one build entry point: tests, plan, then deps,
  app and checks once per OS (a failed OS never stops the others) and, in
  release mode, a draft release in one run, from the `os`, `mode` and
  `dry_run` inputs. It uploads the 7 packages only, kept 7 days in dev,
  signs macOS in every mode and Windows in release mode, and notifies on a
  failed, cancelled or timed-out job. Recipes `build-plan` and
  `profiles-compute` added.
  **Removed:** Flatpak, MSIX, PDB and profile validator uploads.
  Pull request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0248.
- Run the macOS Catch2 tests on a Mac without a screen: the tests upstream
  guards as needing a display are not run there, as upstream skips them on a
  Linux runner without one, and each is named in the job summary; every other
  test still runs. Only the cases that hold the guard, or call the helper
  that does, are kept off, under the exact names ctest registered; a failed
  screen probe runs every test and warns. Recipe `unit-tests-prepare` added.
  Pull request: not opened yet. Decisions: 0248.
- Run the macOS Catch2 tests that need a display on a GitHub-hosted Mac when
  the self-hosted Mac (a LaunchDaemon, with no GUI session) keeps them off:
  the arm64 leg uploads exactly those tests with their executables, and the
  new `display-tests-macos` job runs them and blocks the macOS checks and the
  release when one fails or is missing. The kept-off list also survives a
  reused build folder, names with semicolons, same-named helpers in other
  files, constructors with initializer lists and braces in `#if` branches.
  Recipe `display-tests-run` added. The run refuses a bundle above 2 GiB or
  holding a link or path that leads out of the workspace before it unpacks
  anything: names are compared as a case- and normalization-folding file
  system sees them, two members of one name are refused, and a link target
  is relative, has no `..` and goes through no other link. It never unpacks
  without checks on a Python lacking extraction filters, and
  `--link-build-root` only works on a GitHub-hosted runner and
  never replaces an existing path.
  Pull request: not opened yet. Decisions: 0248.
- Run the hosted macOS display-test job after every successful macOS build
  and let it find the tests the arm64 leg kept off by their artifact name:
  it no longer depends on a job output of the two-leg macOS matrix, which the
  last leg to finish could overwrite and so skip the display tests silently.
  No artifact means nothing was kept off and the job passes with a summary
  line (`display-tests-run --if-present`); a failed upload fails the arm64
  leg. Pull request: not opened yet. Decisions: 0248.
- The build page names the Linux flags the workflow really passes
  (`-trlL`, then `-isrlLP`), and the CI tests fail when the page and the
  workflow disagree or when a flag passed to `build_linux.sh` does not exist
  in the tree's own script. Pull request: not opened yet. Decisions: 0248.

### profiles

<!-- cosmyx-ci-slot: T4a -->
- Check the Cosmyx profiles before every build (version form and increase,
  full inheritance chains) and stamp their version from the build's run
  number, so every build ships profiles newer than the last one. Pull
  request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0249, 0250.

### release

<!-- cosmyx-ci-slot: T4b -->
- Make releases from the Cosmyx build itself: version check against the
  published releases, notes, release branch and tag, then a draft release with
  the 7 deliverables and the profile version. Only the logins in the
  `RELEASE_PUBLISHER` repository variable may release, dry runs included.
  **Removed:** the `intro` text of the notes. A re-dispatch reuses the tag of
  a failed run on the same base.
  Pull request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0251.

### signing

<!-- cosmyx-ci-slot: T5a -->
- Sign the Cosmyx build by its mode: macOS is signed and notarized in dev and
  release, Windows only in release. The build-time edits (`prepare`), the
  CosmoSlice package names (`package-names`) and both signings
  (`sign-macos`, `sign-windows`) are composite actions of the Cosmyx CI; a dev
  build of a branch without the feature scripts skips them with a notice, a
  release fails. Every Artifact Signing token, renewed ones included, is
  masked in the logs. **Migration:** the Azure federated credential must name the
  "Cosmyx build" workflow, see `wiki/cosmyx-ci/signing.md`. Pull request: not
  opened yet. Decisions: 0252.

### checks

<!-- cosmyx-ci-slot: T5b -->
- Check the packages in the same build run, per built OS: signatures by build
  mode, payload, architectures, names, translations, models and the seven
  required packages, exactly one per slot (`artifact-checks`), then a run of
  the app and a slice (`smoke`). **Removed:** the separate artifact checks
  workflow and its commit status; MSIX, PDB, Flatpak and profile validator
  packages are no longer expected; the "Build all" signing rules.
  **Breaking:** checking a run by hand (`cli.py local` or `resolve`) needs
  `--build-mode dev|release`, never guessed. Pull request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140).
  Decisions: 0252.
- Fix the first run of the checks: the Linux smoke run unpacks the AppImage
  found in its artifact folder (it ran a path relative to the wrong folder),
  and the Windows silent install writes into the folder the check reads (NSIS
  takes an absolute `/D=` only, last and unquoted even with spaces); a missing
  uninstaller now names the installer's exit code. Every AppImage of a Linux
  artifact is checked, and an artifact holding more than one fails and names
  them. Pull request: not opened yet. Decisions: 0252.

### notify

- Add to schema `cosmyx-ci-notify/2` the context keys `target` and
  `upstream_ref`, the problem `upstream-release-available` (outcome
  `success`), the item kind `release` (`name`, `published_at`), the pull
  request detail `rebase_command` and the file details `change`,
  `renamed_to`, `copies` and `compare_url`; `rebased_prs` is now always empty.
  Pull request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140).
  Decisions: 0254.
- Notify every sync and build run, success and dry runs included, with the
  new `sync-done` and `build-done` problems, and move the payload to
  `cosmyx-ci-notify/2`: every version 1 field is kept, and `outcome`, the run
  `context` (actors, timing, branch and parent branch, build inputs and
  versions, DEV and upstream shas), item `details` (failed step and log tail,
  pull request title, author and conflicted files, upstream commits of a
  guarded file), the run's artifact links, the draft release links and a
  `truncated` marker are added, under 64 KiB. The notifying jobs gain
  `actions: read` and `pull-requests: read`. **Migration:** n8n now receives
  every run and must filter on `problem` or `outcome`. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0253.
- Make schema 2 notifications robust: a dropped connection, a TLS error or an
  answer of the wrong shape during a lookup only leaves values null, job logs
  are read from their end, failed jobs are matched to every workflow job by an
  explicit name table, secrets are masked before any length cut, and the
  payload is always strict JSON under 64 KiB. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0253.

<!-- cosmyx-ci-slot: T0b -->
- Add problem notifications: the `notify` action posts one JSON message to the
  Cosmyx n8n webhook when a sync or a build needs a human, and never fails the
  job. Pull request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0244.
- The failed-job details of a sync notification follow the targets of
  `.github/cosmyx/sync-targets.json`: a renamed or added target keeps its
  job's details instead of silently losing them. Pull request: not opened
  yet. Decisions: 0253, 0254.

### repo

<!-- cosmyx-ci-slot: T0a -->
- Add the Cosmyx CI scaffold: upstream's `.github/` moved to
  `.github_from_upstream/` so no upstream workflow runs on the fork, a
  Cosmyx-only `.github/` with the replay list and the reviewed upstream state,
  the CI recipes in `scripts/cosmyx/ci/justfile`, the shared script helpers and
  their test runner. Pull request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0243.
- Make the CI script tests pass on Windows: the Cosmyx folders are pinned to
  LF whatever the checkout's `core.autocrlf`, every text read, write and
  subprocess output is decoded as UTF-8, and every CI script writes UTF-8
  to its output. Pull request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140).
- Decision 0248 records the hosted macOS display-test job, and every CI
  decision that amends or supersedes another is named back in the other's
  status; the CI tests fail when one side is missing. Pull request: not
  opened yet. Decisions: 0244, 0246, 0248, 0253, 0254.

<!-- cosmyx-ci-slot: M -->

<!-- cosmyx-ci-slot: B -->
