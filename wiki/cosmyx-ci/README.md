# Cosmyx CI

The CI of the Cosmyx fork of OrcaSlicer. It lives apart from upstream's files,
so no upstream file is ever edited for it.

## Two `.github` folders

- `.github_from_upstream/` holds upstream's whole `.github/`, moved there by the
  rename commit. GitHub never reads it, so no upstream workflow, action or bot
  runs on the fork. It is never edited and serves as the reference for the
  files we copy.
- `.github/` holds only Cosmyx files: the workflows, the composite actions and
  `.github/cosmyx/` (the sync targets and the reviewed state of upstream's
  `.github`).

Each target of `.github/cosmyx/sync-targets.json` is regenerated, never merged
([upstream-sync.md](upstream-sync.md), decision 0254): `Upstream` from
upstream `main` with `ci/cosmyx` replayed, by the scheduled sync, and `DEV`
from the pinned release tag `v2.5.3` with its twin CI branch `ci/cosmyx-dev`
replayed, only by the manually dispatched Cosmyx DEV workflow
([Cosmyx DEV](upstream-sync.md#cosmyx-dev)). `Upstream` is the default branch:
the scheduled and dispatched workflows are read from it, and feature pull
requests must target `DEV` explicitly. A target is its upstream commit, then the rename
commit, then the commits of its replayed branches, in order. The rename commit
carries the trailers that tell the sync what the target was built from:

```text
Cosmyx-Generated: rename
Cosmyx-Upstream: <upstream sha>
Cosmyx-Replay: ci/cosmyx=<sha>
```

On `ci/cosmyx` itself the rename commit says `Cosmyx-Replay: none`. A CI
change lands on `ci/cosmyx` first; `ci/cosmyx-dev` then follows when Cosmyx
DEV is dispatched: it replays `ci/cosmyx` and re-applies the twin's
adaptations to the build scripts of the tag, ordinary commits on
`ci/cosmyx-dev` ([twin CI branches](upstream-sync.md#twin-ci-branches),
[twin-2.5.3](twin-2.5.3.md)).
The CI opens no GitHub issue: the n8n notification and the run summary are its
report ([notify](notify.md)).

Every pull request to DEV runs "Cosmyx PR checks" on Linux, macOS and
Windows: the same tests as the build's `tests` job, through the shared
`tests` action ([build.md](build.md#pull-request-checks), decision 0256).

Before a release, the manual "Cosmyx integration" workflow puts
`integration/<version>` at the DEV tip and dry-runs the merge of every open
pull request to DEV, alone and in the integration list order
([integration.md](integration.md), decision 0255).

A release is the "Cosmyx release" workflow: it copies the tip of an
integration branch to `release/<version>`, then starts the Cosmyx build on it
in release mode (dispatched, never called), which tags it, makes the draft
release with the global and profiles changelogs and sends the release
notification ([release](release.md)).

## Layout

```text
.github/workflows/        build.yml, build-deps.yml, build-app.yml, checks.yml, release.yml, upstream-sync.yml, dev.yml, integration.yml
.github/actions/          apt-install-deps, prepare, tests, package-names, sign-macos, sign-windows, notify
.github/cosmyx/           sync-targets.json, upstream-github.json
scripts/cosmyx/ci/        the scripts behind the recipes, their tests in tests/
wiki/cosmyx-ci/           this documentation
cosmyx-src/changelog/     CHANGELOG.md (global; the CI under ### CI) and CHANGELOG_PROFILES.md
wiki/decisions/NNNN-*.md  the decisions of the CI, listed in sync-targets.json
```

`ci/cosmyx` may only touch those paths. It never adds the root `CHANGELOG.md`,
the root `justfile`, `wiki/decisions/README.md`, `scripts/cosmyx/*.py` or
`scripts/cosmyx/tests/**`: open feature pull requests add those, and the
replay must never collide with them (decision 0243).

## Files

- `sync-targets.json`: `schema` (1), `targets`, the branches the sync
  regenerates, each `{ "branch", "upstream_ref", "replay": [...], "previous" }`
  (see [upstream-sync.md](upstream-sync.md)), and `decisions`, the numbers of
  the CI decisions as 4-digit strings, once each, ascending (for example
  `"0243"`): a replayed commit may touch `wiki/decisions/NNNN-<slug>.md` only
  for a listed number. A new CI decision adds its number here in the same
  branch; the sync reads the list at each replayed branch tip, and the CI
  tests fail when a decision the CI cites is missing from it. It replaces
  `dev-replay.json`.
- `upstream-github.json`: the upstream commit and `.github` tree last reviewed,
  and for each upstream file we copy, its blob and the Cosmyx files that copy
  it. Written as canonical JSON: keys sorted at every level, 2-space indent,
  LF, trailing newline (`json.dumps(data, indent=2, sort_keys=True) + "\n"`).

## Recipes

Everything the workflows run is a recipe of `scripts/cosmyx/ci/justfile`, run
from anywhere as `just -f scripts/cosmyx/ci/justfile <recipe> [args]` (just
1.40 or later). Recipes run from the repository root and pass their arguments
through unchanged. `just -f scripts/cosmyx/ci/justfile --list` shows them all.

| Recipe | Runs |
|---|---|
| `test` | `run_tests.py`: unittest `tests/test_*.py`, then Pester `tests/*.Tests.ps1` |
| `notify` | `notify.py send` (see [notify.md](notify.md)) |
| `sync-targets`, `sync-detect`, `sync-regenerate`, `sync-branches`, `sync-releases`, `sync-twin`, `sync-outcome` | `sync.py targets`, `detect`, `regenerate`, `branches`, `releases`, `twin`, `outcome` |
| `integration-check` | `integration.py check`: integration branch at the DEV tip and a dry run of every open pull request merge (see [integration.md](integration.md)) |
| `twin-rebuild` | `twin.py rebuild`: rebuilds a twin CI branch locally, never pushed (see [upstream-sync.md](upstream-sync.md#twin-ci-branches)) |
| `dev-inputs`, `dev-land`, `dev-outcome` | `dev.py inputs`, `land`, `outcome`: the steps of Cosmyx DEV (see [upstream-sync.md](upstream-sync.md#cosmyx-dev)) |
| `guard`, `ack` | `guard.py check`, `guard.py ack` |
| `build-plan` | `build_plan.py` (plan, versions, feature tests, decision register, failed jobs; see [build.md](build.md)) |
| `profiles-check`, `profiles-compute`, `profiles-stamp` | `profiles.py check`, `profiles.py compute`, `profiles.py stamp` |
| `release-publisher`, `release-cut`, `release-dispatch`, `release-plan`, `release-publish` | `release.py publisher`, `release.py cut`, `release.py dispatch`, `release.py plan`, `release.py publish` |
| `artifact-checks`, `artifact-checks-local`, `smoke` | `artifact_checks/cli.py check`, `local` (a finished run, by hand; see [artifact-checks.md](artifact-checks.md)), `smoke` |
| `sign-macos` | `macos_signing/cli.py` |

`COSMYX_PYTHON` overrides the Python used (`python` on Windows, `python3`
elsewhere). `COSMYX_REQUIRE_PESTER=1` makes a missing PowerShell or Pester a
test failure instead of a skip.

## Script conventions

- Python 3.9 or later, standard library only, paths through `pathlib`, files
  read and written as UTF-8 with LF.
- Exit codes: `0` success (including nothing to do and documented skips), `1`
  the check failed or the operation was refused, `2` usage error, `3` safety
  refusal of the sync. Expected failures print an `::error` with the fix, never
  a traceback.
- `common.py` holds the shared helpers (`write_summary`, `set_output`,
  `annotate`, `git`, `gh`, `redact`, `bot_identity`, `repo_root`,
  `CosmyxCIError`, `run_main`). It does not grow: each script keeps its own
  helpers.
- Scripts that feature pull requests own (`scripts/cosmyx/branding/cli.py`,
  `trad.py`, `worktree_clean.py`, `cosmyx_version.py`,
  `package_names.py`, `run_script_tests.py`, `decisions.py`) are called by
  subprocess only, after a presence check.
- No secret, token, credential URL or file content ever reaches a log or a run
  summary: `redact()` masks them.

## Changes

The CI records its changes in the `### CI` area of the global CosmoSlice
changelog, [cosmyx-src/changelog/CHANGELOG.md](../../cosmyx-src/changelog/CHANGELOG.md),
whose rules are at its top. The twin CI branch `ci/cosmyx-dev` writes its own
entries in the `### CI - DEV twin` section at the end of that file, which
`ci/cosmyx` never edits. The release notes read this file and
`CHANGELOG_PROFILES.md` next to it ([release](release.md#changelog-files)).
