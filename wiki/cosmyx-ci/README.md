# Cosmyx CI

The CI of the Cosmyx fork of OrcaSlicer. It lives apart from upstream's files,
so no upstream file is ever edited for it.

## Two `.github` folders

- `.github_from_upstream/` holds upstream's whole `.github/`, moved there by the
  rename commit. GitHub never reads it, so no upstream workflow, action or bot
  runs on the fork. It is never edited and serves as the reference for the
  files we copy.
- `.github/` holds only Cosmyx files: the workflows, the composite actions and
  `.github/cosmyx/` (the replay list and the reviewed state of upstream's
  `.github`).

`DEV` is regenerated, never merged: upstream tip, then the rename commit, then
the commits of every branch listed in `.github/cosmyx/dev-replay.json`, in
order. The rename commit carries the trailers that tell the sync what DEV was
built from:

```text
Cosmyx-Generated: rename
Cosmyx-Upstream: <upstream sha>
Cosmyx-Replay: ci/cosmyx=<sha>
```

On `ci/cosmyx` itself the rename commit says `Cosmyx-Replay: none`.

## Layout

```text
.github/workflows/        build.yml, build-deps.yml, build-app.yml, upstream-sync.yml
.github/actions/          apt-install-deps, prepare, package-names, sign-macos, sign-windows, notify
.github/cosmyx/           dev-replay.json, upstream-github.json
scripts/cosmyx/ci/        the scripts behind the recipes, their tests in tests/
wiki/cosmyx-ci/           this documentation and the CI changelog
wiki/decisions/NNNN-*.md  the decisions of the CI, listed in dev-replay.json
```

`ci/cosmyx` may only touch those paths. It never adds the root `CHANGELOG.md`,
the root `justfile`, `wiki/decisions/README.md`, `scripts/cosmyx/*.py` or
`scripts/cosmyx/tests/**`: open feature pull requests add those, and the
replay must never collide with them (decision 0243).

## Files

- `dev-replay.json`: `schema` (1), `rebase_prs` (whether the sync rebases the
  open pull requests onto the new DEV) and `entries`, the branches replayed on
  DEV in order, each `{ "branch": "<name>" }`, and `decisions`, the numbers
  of the CI decisions as 4-digit strings, once each, ascending (for example
  `"0243"`): a replayed commit may touch `wiki/decisions/NNNN-<slug>.md` only
  for a listed number. A new CI decision adds its number here in the same
  branch; the sync reads the list at each replayed branch tip, and the CI
  tests fail when a decision the CI cites is missing from it.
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
| `sync-detect`, `sync-regenerate`, `sync-branches` | `sync.py detect`, `regenerate`, `branches` |
| `guard`, `ack` | `guard.py check`, `guard.py ack` |
| `build-plan` | `build_plan.py` (plan, versions, feature tests, failed jobs; see [build.md](build.md)) |
| `profiles-check`, `profiles-compute`, `profiles-stamp` | `profiles.py check`, `profiles.py compute`, `profiles.py stamp` |
| `release-publisher`, `release-plan`, `release-publish` | `release.py publisher`, `release.py plan`, `release.py publish` |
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
  `cosmyx_version.py`, `package_names.py`, `run_script_tests.py`) are called by
  subprocess only, after a presence check.
- No secret, token, credential URL or file content ever reaches a log or a run
  summary: `redact()` masks them.

## Changes

See [CHANGELOG.md](CHANGELOG.md).
