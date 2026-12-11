# 0256. Pull request checks, and the languages and branding mode in prepare

## Status

Accepted. Amends decision 0252: `prepare` also runs the Cosmyx languages
script and exports the branding mode. Amends decision 0248: the `tests` job
of the Cosmyx build runs its tests through a shared composite action.
A build on a runner that keeps its workspace starts from the committed tree:
the skip-worktree bits `prepare` leaves are cleared before every checkout and
again inside `prepare`. The languages and graft parts below (install, graft,
drop, their test patterns) are superseded by decision 0258: `prepare` copies
the catalogues the plan job built, after the restore and before the branding.

## Context

The feature branches used to wire themselves into upstream's workflows: a
`cosmyx-checks.yml` ran their script tests on every pull request, and each
branch added its own steps (languages, branding mode) to a `cosmyx-prepare`
action. Upstream's workflows no longer run on the fork (decision 0243), and
the feature branches no longer carry any `.github` wiring: the Cosmyx CI on
`ci/cosmyx` owns it. Without it, nothing ran on a pull request to DEV, a
build never installed the extra languages nor dropped the ones Cosmyx does
not offer, and the branding engine never got the mode its tables need on a
tree that is not DEV.

## Decision

- Shared tests: `.github/actions/tests` is the one list of tests run before a
  build and on a pull request. It sets up Python 3.12 and just 1.40.0, then
  runs the recipes of `scripts/cosmyx/ci/justfile`: `test` (the CI script
  tests; Pester required on Windows, PyYAML on Linux), `build-plan
  feature-tests --mode <mode>` (`scripts/cosmyx/run_script_tests.py` when the
  branch has it; gettext required on Linux), `build-plan decisions` and, on
  Linux, `profiles-check`. The `tests` job of `build.yml` calls it with the
  run's mode and run number; nothing else in that job lists a test. Before
  the feature tests it runs `build-plan brand-mode --mode <mode>`, which
  exports `COSMYX_BRAND_MODE` exactly as `prepare` does (`prepare.py
  --only-brand-mode`), so the feature tests run in the build's mode: `strict`
  in release mode, never the engine's own default.
- Decision register: `build-plan decisions` runs `scripts/cosmyx/decisions.py`
  when the branch has it. When it is absent, it is skipped with a notice in
  every mode, release included: the register is documentation, not something
  a release ships, so its absence must not stop a release.
- Profile check without a build: the action's `run-number` input is the run
  number the profile version is checked against. Empty (the pull request
  checks), the check runs without one, the runner's `GITHUB_RUN_NUMBER` being
  dropped for that step: a pull request's run number is not a build number,
  and the check then only requires that some build of the file's version can
  still be newer than the latest release.
- Pull request checks: `.github/workflows/checks.yml`, "Cosmyx PR checks",
  runs on `pull_request` to DEV and on `workflow_dispatch`. One job per OS
  (`ubuntu-latest`, `macos-latest`, `windows-latest`), GitHub-hosted only,
  `contents: read`, no secret, so a fork's pull request runs the same checks.
  It checks out the merge commit and calls the shared tests action in dev
  mode. One concurrency group per pull request (the ref for a dispatch),
  `cancel-in-progress: true`: a new push replaces the run of the old one.
  A `pull_request` run reads the workflow from the merge commit, so the
  checks run on DEV's pull requests once DEV's twin CI branch carries them.
- Reused workspace: `worktree_clean.py hide` marks every edited or deleted
  file skip-worktree, and a self-hosted runner (the Mac of
  `COSMYX_MACOS_RUNNER`) keeps its workspace from one run to the next.
  `actions/checkout` leaves skip-worktree files alone in its clean and reset,
  so the next build would start from the earlier run's branded files and
  without the catalogues it dropped, and its checkout stops ("not uptodate")
  when the next commit changes one of them. Two layers undo that. Every job
  that may run on such a runner (`build_orca`, `build_deps`, the artifact
  checks) first runs "Clear the skip-worktree bits of an earlier run": when
  the workspace holds a repository, every skip-worktree bit is cleared (names
  read NUL-separated), so the checkout restores the committed tree; on a fresh
  workspace it does nothing. A cancelled run can leave `.git/index.lock`
  behind, which would stop `git update-index`: the step removes it first,
  as `actions/checkout` does on an existing repository (a runner runs one
  job at a time, so no git process of another job holds it). Any other git
  failure in the step is a warning and leaves the workspace to
  `actions/checkout`; the step never fails the job before the checkout.
  `check_cache` of `build-deps.yml` runs no such step although it may run on
  the self-hosted Mac: its sparse checkout of `deps/` writes no file
  `prepare` edits, `actions/checkout` removes the stale lock itself, and the
  next full checkout of that workspace runs after the step. Then
  `prepare.py`, before anything else, clears
  any bit left and checks those files out of `HEAD`, and fails with an error
  when git does. It does this itself, not through `worktree_clean.py unhide`:
  that script belongs to the feature branches and may be absent.
- Prepare order: the committed tree restored (above), the fast tests (`test_i18n_graft.py`,
  `test_worktree_clean.py`, `test_branding_*.py`, `test_languages.py`), then
  `scripts/cosmyx/languages.py install` (the catalogues of the languages
  OrcaSlicer does not ship go into `localization/i18n`, where the graft finds
  them and the build compiles them), `i18n_graft.py`, `branding/cli.py apply
  --ci`, `languages.py drop` (the catalogues of the languages Cosmyx does not
  offer are deleted from the checkout), and `worktree_clean.py hide`, last so
  it covers every edit.
- Missing scripts in prepare keep the rule of decision 0252: in dev mode a
  missing script is skipped with a notice, once per script (the languages
  script backs two steps); in release mode the first missing script, in the
  order above, fails the step and is named. A release of a tree without
  `languages.py` therefore fails before any edit, the same way as one without
  the branding engine fails before the branding.
- Branding mode: `prepare` chooses it before the tests and exports
  `COSMYX_BRAND_MODE` to the scripts it runs and, through `GITHUB_ENV`, to the
  later steps of the job. Release mode: always `strict`, whatever was set
  before. Dev mode: what `scripts/cosmyx/branding/cli.py mode` prints
  (`strict` or `tolerant`; anything else, or a failure, fails the step before
  any edit). A branch without the branding engine leaves the variable as it
  is.

## Consequences

- The build and the pull request checks cannot drift: a test added to the
  shared action runs in both.
- The pull request checks do not build the app; the build stays a manual
  dispatch (decision 0248).
- macOS runs the CI and feature script tests on a pull request, which the
  build's `tests` job does not (Ubuntu and Windows only).
- Removing it takes `checks.yml`, the tests action (its steps go back into
  the `tests` job of `build.yml`), the `decisions` and `brand-mode`
  subcommands of `build_plan.py`, the languages steps, the test pattern, the
  branding mode and the tree restore of `prepare.py`, the "Clear the
  skip-worktree bits" steps of the build workflows, their tests, and this
  decision.
