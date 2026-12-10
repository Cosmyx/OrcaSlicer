# 0248. One Cosmyx build entry point

## Status

Accepted. Amended by decision 0253: `notify` runs on every run, a dry run
included. Amended on 2026-12-09 (user decision, no new number): the
GitHub-hosted `display-tests-macos` job runs, on a Mac with a screen, the
Catch2 tests the self-hosted Mac keeps off, and `checks-macos` waits for it.
Amended by decision 0256: the `tests` job runs its tests through the shared
tests action, also used by the pull request checks.

## Context

Cosmyx builds ran through upstream's `Build all` with Cosmyx hooks edited into
`build_orca.yml`, a chain of `workflow_run` workflows (artifact checks, mac
retry, cache trim) and a separate dispatcher for release builds. Every upstream
edit of those files conflicted with the hooks, a run produced 18 artifacts
(2.3 GB), and the feature script tests ran in yet another workflow. With
upstream's `.github` moved to `.github_from_upstream/` (decision 0243), the
build needs its own workflows.

## Decision

- One workflow, `.github/workflows/build.yml` (`Cosmyx build`), dispatched by
  hand with `os` (`all`, `macos`, `windows`, `linux`), `mode` (`dev`,
  `release`) and `dry_run` (release only: no branch or tag push, no draft).
  It has no push, pull request, schedule or `workflow_run` trigger, and the
  file is never renamed, because `run_number` feeds the profile version
  (decision 0250).
- One run, jobs in this order: `tests` (Cosmyx CI script tests with Pester on
  Windows, the feature script tests when `scripts/cosmyx/run_script_tests.py`
  is on the branch, the profile checks), `plan`, then one chain per OS:
  `deps-<os>`, `app-<os>` (and, for macOS, `app-macos-universal` and
  `display-tests-macos`), `checks-<os>` (artifact checks and run-and-slice
  smoke); then `publish`
  (release only) and `notify` (every run, success included, decision
  0253). A job needs only `plan` and the jobs of its own
  OS, and every matrix runs with `fail-fast: false`, so a failed or skipped
  OS never skips another OS's packages or checks. YAML anchors keep the three
  chains identical.
- Workflows call the recipes of `scripts/cosmyx/ci/justfile` (`build-plan`
  among them), never the scripts, and no `run:` script holds a `${{ }}`
  expression: every value, branch names and inputs included, reaches the
  shell through `env:`.
- `plan` turns the inputs into the matrix with `scripts/cosmyx/ci/build_plan.py`.
  A release always builds the three OS; a single OS is refused. It also
  computes the profile version once, the display version and, in release
  mode, the release branch, tag and notes; every later job checks out
  `plan.outputs.ref`.
- `build-deps.yml` is upstream `build_deps.yml` with the cache lookup of
  `build_check_cache.yml` inlined; `build-app.yml` is upstream
  `build_orca.yml` with `unit_tests.yml` inlined: Catch2 runs on the build
  runner right after the compile, before the preset caches and packaging
  (on Linux the compile and the AppImage packaging are two `build_linux.sh`
  calls around Catch2). Copied lines
  stay as upstream wrote them; every Cosmyx line ends with `# Cosmyx`.
- Uploads: exactly 7 packages for `all` (macOS universal DMG; Windows x64 and
  arm64, installer and portable each; Linux x64 and aarch64 AppImage), the
  same in both modes. `retention-days: 7` in dev, the repository default in
  release (`0`). No PDB, MSIX, Flatpak, profile validator,
  `generate_system_cache`, G-code fingerprints or test archives. The
  intermediate files (per-arch macOS bundles, release notes) live one day and
  are deleted by the job that consumes them.
- Signing: macOS is signed and notarized in every mode, and the run fails
  when the Apple secrets are missing; Windows is signed in release mode only,
  after copying `.github/actions/sign-windows/sign_windows.ps1` over the
  workspace `scripts/sign_windows.ps1` (decision 0252).
- The profile version is stamped in every OS job before anything else edits
  the tree: before the branding preparation, which hides the build-time edits
  from git, and before that OS generates its preset cache.
- The self-hosted Mac runs as a LaunchDaemon, with no GUI session, so the
  arm64 leg keeps off the Catch2 tests upstream guards as needing a display
  (`unit-tests-prepare`) and uploads exactly those, with their executables,
  as one artifact. `display-tests-macos` runs on a GitHub-hosted Mac
  (`macos-15`) after every successful macOS build, finds that artifact by its
  exact name (never through a job output, which the legs of the macOS matrix
  overwrite) and runs exactly its tests (`display-tests-run`): no artifact
  passes with a summary line, and a failed upload fails the arm64 leg. It
  links the build runner's workspace path to its own with sudo, only on a
  GitHub-hosted runner, since the tests hold absolute paths. Its failure
  blocks `checks-macos`, so a release never ships with a display test failed
  or not run.
- Feature-owned scripts (`cosmyx_version.py`, `run_script_tests.py`, the
  profile index) are called only when present: absent is a notice in dev and a
  failure in release.

## Consequences

- An upstream change to the copied files is caught by the guard
  (`.github/cosmyx/upstream-github.json`) and ported by hand into the copies;
  the `# Cosmyx` markers keep that diff readable.
- `app-<os>` waits for every `deps-<os>` leg of its OS, since the two are
  separate matrix jobs.
- Removing this means restoring upstream's `Build all` with Cosmyx hooks, the
  way the fork built before.
