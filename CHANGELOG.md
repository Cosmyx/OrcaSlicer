# Changelog

Changes made in the Cosmyx fork of OrcaSlicer. Upstream changes are not listed
here; see the upstream release notes.

## Rules

- Every change records one line here, in its own branch, in the same pull
  request. A branch without its line is not finished.
- Newest first: periods are months (`## YYYY-MM`), the current one at the top.
  Open a new period when the first change of a month lands.
- Inside a period, lines are grouped by area, always in this order:
  `repo` (tooling, layout, docs), `libslic3r` (slicing core), `GUI`,
  `i18n` (translations), `CI-release` (workflows, signing, releases).
- Each line says what changed for someone reading the history, not how. It
  ends with the pull request link and the decisions it implements
  (`wiki/decisions/NNNN-slug.md`).
- Breaking changes, removals and migrations start with **Breaking:**,
  **Removed:** or **Migration:** and say what the reader has to do.
- Slot markers (`<!-- cosmyx-slot: Tn -->`) reserve a place for each planned
  task, so parallel branches never edit the same lines. A task inserts its line
  directly under its own marker and never removes or moves a marker.

## 2026-11

### repo

<!-- cosmyx-slot: T0 -->
- Add the Cosmyx foundation: the libslic3r and GUI Cosmyx modules with their
  one-line upstream hooks, the cosmyx_tests suite (built and run by every
  test leg, the flatpak one included, whose test asset keeps the
  `resources/cosmyx` and `resources/info` folders the suite reads, checked
  in whichever workflow file the upstream base keeps that job), this
  changelog, the decision register under `wiki/decisions/`, the justfile and
  the Cosmyx checks workflow. Pull request: https://github.com/Cosmyx/OrcaSlicer/pull/86. Decisions: 0001, 0002, 0003, 0004, 0005.

### libslic3r

<!-- cosmyx-slot: T1 -->

<!-- cosmyx-slot: T2 -->

<!-- cosmyx-slot: T3 -->

<!-- cosmyx-slot: T4 -->

### GUI

<!-- cosmyx-slot: T5 -->

<!-- cosmyx-slot: T6 -->

<!-- cosmyx-slot: T7 -->

<!-- cosmyx-slot: T11b -->

<!-- cosmyx-slot: T11c -->

<!-- cosmyx-slot: T11d -->

<!-- cosmyx-slot: T11e -->

<!-- cosmyx-slot: T11f -->

### i18n

<!-- cosmyx-slot: T8 -->

### CI-release

<!-- cosmyx-slot: T9 -->

<!-- cosmyx-slot: T10 -->

<!-- cosmyx-slot: T11a -->

<!-- cosmyx-slot: T13 -->

<!-- cosmyx-slot: T23 -->
- Add the Cosmyx dev build: integration builds of any base (DEV or an older
  tag) compile only the OSes picked by the `build:linux`, `build:windows`,
  `build:macos-arm64` and `build:macos-x86_64` pull request labels (Linux,
  Windows and macOS arm64 when none is set) or by the manual run's
  checkboxes, run their unit tests, and ship a CosmoSlice DMG per built macOS
  arch, sealed and verified so macOS does not report the app as damaged,
  and signed, notarised and stapled with the Developer ID certificate on
  every run, MIXED included, when the run has the secrets (not for pull
  requests from forks; a tree without the signing action fails). Windows is
  not signed in a dev build. `build_all.yml` stays the release validation build. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/119. Decisions: 0218.
- Check every "Build all" and "Cosmyx dev build" run's artifacts on their own
  OS: Windows signatures
  and installer payload, macOS architectures and arm64 signatures, Linux ELF
  files with a smoke run and a slice, plus the build tag in the names and the
  shipped translations and models. Posts the commit status
  `cosmyx/artifact-checks`; Windows signatures are enforced on release builds
  ("Build all" on a `release/*` branch or a `v*` tag), and shown as an
  explicit "unsigned by design" skip on every other build (see
  `wiki/cosmyx/artifact-checks.md`). macOS signatures are checked on every
  build.
  **Removed:** the `COSMYX_SIGN_ALL_REFS` variable is no longer read. File names and tool output from a build
  cannot forge the summary or break junit.xml, and a damaged package or
  undecodable output is a failed check, not a crashed job. Artifacts named
  `OrcaSlicer_*` or `CosmoSlice_*` (with `orca-slicer.exe` or `CosmoSlice.exe`)
  are both accepted, and a build without the profile validator passes. Pull
  request: pending. Decisions: 0140, 0141, 0142, 0143, 0144, 0145, 0146, 0147, 0148,
  0149, 0234, 0235.

<!-- cosmyx-slot: T15 -->
- Sign every macOS build with the Cosmyx Developer ID certificate, on every
  branch and event (MIXED, same-repository pull requests and the per-arch DMGs
  of `cosmyx-dev-build` included; not pull requests from forks), notarise and staple
  the apps and the DMGs, and verify them before upload; each DMG keeps the
  name of the app it holds (`CosmoSlice_Mac_universal_<ver>.dmg` for
  `CosmoSlice.app`, `CosmoSlice_Mac_arm64_<ver>.dmg` for a development
  build). The artifact checks then
  enforce Developer ID, team, notarisation and stapling on every DMG,
  per-arch included, after every build. Uses
  the repository's existing Apple signing secrets and is off without them;
  the app-specific password never appears on a command line. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/105. Decisions: 0150, 0151, 0152, 0153, 0154, 0155, 0156, 0157, 0158,
  0159, 0233.

<!-- cosmyx-slot: T35 -->
- macOS jobs of "Build all" and "Cosmyx dev build" can run on a self-hosted
  Apple Silicon Mac: set the repository variable `COSMYX_MACOS_RUNNER` to
  `cosmyx-macos-arm64` to use it, delete it to go back to GitHub-hosted
  runners. Pull requests from forks always stay on hosted runners. On the Mac,
  `brew install` and the signing action's pf rule are skipped, and a job hook
  removes the signing keychains and disk images a cancelled job leaves and
  empties the job's workspace, so a sparse checkout cannot break the next job
  on the same Mac. The
  runner is installed by hand, isolated in its own account and volume, as
  `wiki/cosmyx/mac-runner.md` describes. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/135. Decisions: 0231.
