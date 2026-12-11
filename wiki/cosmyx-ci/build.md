# Cosmyx build

`Cosmyx build` (`.github/workflows/build.yml`) builds, tests, checks and, in
release mode, publishes CosmoSlice. It is started by hand from the Actions tab
on the branch to build. Decision: `wiki/decisions/0248-ci-single-build-entry-point.md`.

## Inputs

| Input | Values | Effect |
|---|---|---|
| `os` | `all` (default), `macos`, `windows`, `linux` | OS built. A release refuses anything but `all`. |
| `mode` | `dev` (default), `release` | `dev`: packages kept 7 days, Windows unsigned. `release`: release branch and tag on the built commit, Windows signed, draft release. |
| `dry_run` | `false` (default) | Release only: everything except pushing the branch and tag and creating the draft. |
| `release_version` | empty (default) | Release only, set by "Cosmyx release": the version the code must carry. |
| `release_run` | empty (default) | Release only, set by "Cosmyx release": the id of the run that started this build, for the publisher check. |

The "Cosmyx release" workflow ([release](release.md)) dispatches this workflow
through the REST API on `release/<version>`, with `mode: release`, `os: all`,
`release_version` and `release_run`. It is never called (`workflow_call`): a
called workflow runs in the caller's context, so its checkouts would default
to the caller's commit and `run_number`, the profile version counter
(decision 0250), would be the caller's. The `tests`, `plan` and `notify`
jobs check out `github.sha`, the commit the run was dispatched on; every
other job, `build-deps.yml` and `build-app.yml` included, checks out the
plan's `ref`, that same commit. A static test
(`test_every_checkout_takes_the_commit_of_this_run`) refuses a checkout that
names neither.

## Jobs

| Job | Runs on | Does |
|---|---|---|
| `tests` | Ubuntu, Windows | The shared tests action (see [pull request checks](#pull-request-checks)) in the run's mode, with the run's number for `profiles-check`. Capped at 45 minutes. |
| `plan` | Ubuntu | Matrices and settings (`build-plan plan`), profile version (`build-plan profile-version`, through `profiles.py compute`), display version; the Cosmyx translations, built once with gettext (`build-plan trad`) and uploaded as `cosmyx-trad` for every leg, kept as long as the run's packages so a failed leg can be re-run later (decision 0258); release: `release-publisher` (only `RELEASE_PUBLISHER` may release), then `release-plan`. |
| `deps-<os>` | each leg of the OS | `build-deps.yml`: deps cache lookup, build on a miss. |
| `app-<os>` | each leg of the OS | `build-app.yml`: stamp, prepare, build, Catch2, preset cache, packaging, package names, signing, upload. |
| `app-macos-universal` | planned macOS runner | Combines the two macOS legs, signs and notarizes, uploads the DMG. |
| `display-tests-macos` | `macos-15` (GitHub-hosted, arm64) | After every successful macOS build: `display-tests-run --if-present` runs exactly the display tests the arm64 leg kept off (see below), or passes with a summary line when it kept none off. Its failure blocks `checks-macos`. |
| `checks-<os>` | one runner of the OS | `artifact-checks` and `smoke` on this run's packages. |
| `publish` | Ubuntu | Release only: `release-publish` makes the draft release. |
| `notify` | Ubuntu | Every run (`always()`): `build-done` (dev) or `release-done` (release) with the artifacts and, in release mode, the draft release and its notes; or `build-failed` / `release-failed` with the failed jobs (timeouts included). See [notify](notify.md). |

`<os>` is `linux`, `windows` or `macos`. Each OS is its own chain: a job
needs only `plan` and the jobs of its OS, so a failed Windows leg never skips
the Linux checks or the macOS DMG. `notify` still names the failed jobs. A
release publishes only when the three chains succeed.

Legs: Linux x64 (`ubuntu-24.04`), Linux aarch64 (`ubuntu-24.04-arm`), Windows
x64 (`windows-latest`), Windows arm64 (`windows-11-vs2026-arm`), macOS arm64 and
x86_64 (variable `COSMYX_MACOS_RUNNER`, else `macos-15`; the plan job reads
it once and every macOS job uses its `macos_runner` output).

## Inside a build leg

1. Checkout of `plan.outputs.ref`, after "Clear the skip-worktree bits of an
   earlier run": a runner that keeps its workspace (the self-hosted Mac)
   still carries the skip-worktree bits `prepare` set, which the checkout's
   clean and reset leave alone, so the step clears them first and the
   checkout restores the committed tree. On a fresh workspace it does
   nothing. It removes a stale `.git/index.lock` a cancelled run left, and
   turns any other git failure into a warning, so it never fails the job
   before the checkout. `build_deps` and the artifact checks run the same step before
   their checkout (decision 0256).
2. Profile version stamped into `resources/profiles/Cosmyx.json` (workspace
   only), so every OS generates its preset cache with the same version.
3. Release: the Cosmyx `sign_windows.ps1` copied over the workspace copy.
4. The plan job's `cosmyx-trad` downloaded, then the `prepare` action
   (branding mode, Cosmyx translations copied in, branding; see
   [signing.md](signing.md#prepare-in-order)), then the deps cache restore.
5. Build, then Catch2 (`scripts/run_unit_tests.sh`) on the build runner.
   On macOS, `unit-tests-prepare` runs first: on a Mac without a screen (the
   self-hosted runner runs as a LaunchDaemon, with no GUI session, and AppKit
   stops a test that opens a window with SIGTRAP), it keeps off the tests
   upstream guards with
   `SKIP("This test needs a display ...")`, the ones upstream skips on a Linux
   runner without a display, through `CTestCustom.cmake` in the test folder,
   and names each one in a warning and the job summary. A guard counts for the
   test case whose brace-matched body holds it, or for the cases that call the
   helper (or use the fixture) holding it; a guard it cannot tie to a case
   keeps nothing off and is named in a warning. Each case is listed under the
   name Catch2 registers (`Scenario: ` prefix, one `<name> - <type>` case per
   template type), and only if `ctest --show-only=json-v1` lists that exact
   name. Only a probe that reports 0 screens keeps tests off: with a screen, or
   when the screen probe fails, every test runs (a failed probe is a warning).
   The list is written after ctest lists the tests with this script's own
   previous list set aside, and a name with a semicolon is escaped (`\;`).
   Of a preprocessor conditional, only the first branch's braces count, and a
   helper counts only for the cases of its own translation unit (its file and
   the files that include its header).
   The tests kept off are not lost: `unit-tests-prepare --bundle` packs their
   list (executable, Catch2 arguments and working folder, as ctest registered
   them) with the folders of their executables into one tar, uploaded as
   `cosmyx-display-tests-macos-arm64` (kept 1 day); a failed upload fails the
   arm64 leg. The `display-tests-macos` job runs after every successful macOS
   build and looks for that artifact by its exact name, never through a job
   output (the two legs of the `app-macos` matrix overwrite each other's
   outputs): no artifact means nothing was kept off, and the job passes with
   a summary line. When the artifact is there, the job checks out the same
   commit (`scripts`, `tests`, `resources`) on a GitHub-hosted Mac, which has
   a GUI session, links the build runner's workspace path to its own (the
   tests hold absolute paths to `tests/data` and `resources/profiles`), runs
   each listed test alone by its executable and exact Catch2 arguments, and
   fails when one fails, is skipped or is not found. A table of the results
   goes to the job summary; the artifact is deleted once every test passed.
   The bundle is refused, before anything is unpacked, above 2 GiB or when
   a member or a link target leads out of the workspace. The link is made
   with sudo, only on a GitHub-hosted runner, and never over an existing path.
   On Linux, `build_linux.sh -trlL` compiles the unit tests and the slicer
   (plus `cmake --build` of `OrcaSlicer`, `OrcaSlicer_profile_validator` and
   `generate_system_cache`); `build_linux.sh -isrlLP` packs the AppImage with
   the preset caches after Catch2, recompiling nothing.
6. Preset cache, packaging, `package-names`, signing, upload.

## Pull request checks

"Cosmyx PR checks" (`.github/workflows/checks.yml`, decision 0256) runs on
every pull request to DEV, and by hand (`workflow_dispatch`) on any branch.
One job per OS, `ubuntu-latest`, `macos-latest` and `windows-latest`
(GitHub-hosted, `contents: read`, no secret, so a fork's pull request runs
the same checks). A new push to the pull request cancels the run in progress.
Each job is capped at 45 minutes, as the build's `tests` job, so hung tests
do not hold three runners for GitHub's default of 6 hours.
It builds nothing: each job checks out the merge commit and runs the shared
tests action, `.github/actions/tests`, in dev mode.

The `tests` job of the build calls the same action, so the two run the same
list:

| Step | Recipe | Notes |
|---|---|---|
| CI script tests | `test` | Pester required on Windows, PyYAML on Linux. |
| Branding mode | `build-plan brand-mode --mode <mode>` | Exports `COSMYX_BRAND_MODE` as `prepare` does (`prepare.py --only-brand-mode`): `strict` in release mode, else what the branding engine chooses; nothing without the engine. The feature tests below run in it. |
| Feature script tests | `build-plan feature-tests --mode <mode>` | `scripts/cosmyx/run_script_tests.py` when present: absent is skipped in dev, fails in release. gettext required on Linux. |
| Decision register | `build-plan decisions` | `scripts/cosmyx/decisions.py` when present; absent is skipped with a notice in every mode. |
| Profiles | `profiles-check` | Linux only. The build passes its run number; the pull request checks pass none, so the check only requires that some build of the file's version can still be newer than the latest release. |

A `pull_request` run reads the workflow from the merge commit: the checks run
on DEV's pull requests once DEV's twin CI branch `ci/cosmyx-dev` carries
them.

## Artifacts

Seven for `all`, the same in both modes: macOS universal DMG; Windows x64
installer and portable; Windows arm64 installer and portable; Linux x64 and
aarch64 AppImage. Named by `package-names` when the branch has
`scripts/cosmyx/package_names.py`, else by upstream's names. Kept 7 days in
dev; the repository default in release.

## Signing

| Mode | macOS | Windows |
|---|---|---|
| dev | signed and notarized | unsigned |
| release | signed and notarized | signed (Azure) |

A missing Apple secret fails every build; a missing Azure secret fails a
release.

Windows release signing logs in to Azure with OIDC: the federated credential
of the Entra application must name the workflow `Cosmyx build`, or the login
fails with AADSTS70021.

## Editing the copies

`build-deps.yml` and `build-app.yml` are copies of upstream files kept in
`.github_from_upstream/`. Upstream lines stay as written; every Cosmyx line
ends with `# Cosmyx`, so `diff .github_from_upstream/workflows/build_orca.yml
.github/workflows/build-app.yml` shows only our changes. The static tests in
`scripts/cosmyx/ci/tests/test_build_workflows.py` enforce the markers, the job
graph, the inputs, the seven uploads and the signing matrix.

A `run:` script never holds a `${{ }}` expression: pass the value through the
step's `env:` and read the variable (`$NAME` in bash, `$env:NAME` in pwsh,
`%NAME%` in cmd). The workflows call the justfile recipes, never the scripts.
