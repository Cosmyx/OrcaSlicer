# ci/cosmyx-release (PR #136)

## Purpose

One entry point for full builds (decision 0236): "Cosmyx build" in DEV mode builds the picked branch (macOS signed,
Windows unsigned by design); in RELEASE mode it tags the version already in the code, writes the release notes from
`CHANGELOG.md`, creates `release/<version>_<YYYYMMDD>` and builds it, the only builds that sign Windows (0232).

## Parent and dependencies

- Parent: `feat/cosmyx-update-check` (#122), merged in (`252b621919`); it brings `feat/cosmyx-version` and the
  foundation. Own commits: `e3bbd9ce15` (workflow, scripts, tests, recipes, publish changes), `1e6655d094`
  (decision, wiki, slot), `a80ae35d70` (PR link).
- Reads the version through `scripts/cosmyx/cosmyx_version.py` (version branch) and the tag convention through
  `release_publish.TAG` (update-check).
- Branding gate (`plan.branding_gate`, `1383ab8e3a`): runs `scripts/cosmyx/branding/cli.py check` (no mode: the
  engine of decision 0238 has none) with `COSMYX_BRAND_REF=refs/heads/<release branch>`, so G4 (new OrcaSlicer image
  without a row) and text count mismatches are errors; any error refuses the release before a branch or tag exists.
  Info findings (skipped image rows, stale text rows) never refuse it. Passes with a notice when the tree has no
  engine. Check it locally with `just release-branding`.
- The signing predicates it relies on are on `feat/cosmyx-windows-signing` (`build_orca.yml` hook: release refs only)
  and `ci/cosmyx-artifact-checks` (`signing_policy.is_release_ref`).

## Changes

| File | Kind | What the change does |
|---|---|---|
| `.github/workflows/cosmyx-build.yml` | CI (Cosmyx-owned) | Jobs `dev` and `release`; `contents: write`, `actions: write`; concurrency per ref, never cancelled. |
| `scripts/cosmyx/release/{__init__,plan,notes,cli}.py` | Cosmyx-owned | Names, refusals, notes, branding gate, CLI (`plan`, `branding`). |
| `scripts/cosmyx/release_publish.py` | update-check file | `NOTES_DIR`; `prepare` dereferences an annotated tag and passes the committed notes to `release create`. |
| `scripts/cosmyx/tests/test_release.py`, `test_release_publish.py` | test | Release logic, CLI on a temp repo, workflow wiring; annotated tag and notes cases. |
| `scripts/cosmyx/just/release.just`, `justfile` | recipes | `release-plan`, `release-branding`, `cosmyx-build`, `cosmyx-build-status`; one `import?` line. |
| `scripts/cosmyx/tests/test_foundation.py`, `wiki/decisions/0003-changelog-slots.md` | foundation files | `T36` added to `CI-release`. |
| `wiki/decisions/0236-cosmyx-build-dev-and-release.md`, `wiki/cosmyx/release.md` | docs | Decision and guide. |
| `CHANGELOG.md` | data | Line under `<!-- cosmyx-slot: T36 -->`. |

No upstream file is edited.

## Rebase risk zones

- Upstream renames `build_all.yml`: both jobs dispatch it by file name.
- Changelog format change (periods, `### area`, `- ` entries with two-space continuation): `notes.parse` follows it.

## Starting the release build

For V8 the integration is pushed without `--build` (`just cosmo-integrate v2.5.2 --bundle 8 --push`) and the release build is started on it right after. The release build is the workflow "Cosmyx build" (`.github/workflows/cosmyx-build.yml`), mode `RELEASE`, started on
the branch to release (for V8: `integration/v2.5.2`, which carries this branch). Its `release` job needs the repository
variable `RELEASE_PUBLISHER` to list the actor. It reads the version from the code (`2.5.2-8` gives tag `v2.5.2.8`),
refuses a development or pre-release base and a version already tagged or branched, runs the branding gate, writes
`cosmyx-src/release-notes/v<version>.md`, pushes `release/<version>_<YYYYMMDD>` and the annotated tag atomically, then
dispatches "Build all" (`build_all.yml`) on the release branch: the only builds that sign Windows (decision 0232).

`workflow_dispatch` only starts a workflow GitHub knows, and GitHub only learns a workflow from the default branch
(`DEV`) or from a run of it on another branch. `cosmyx-build.yml` has no trigger but `workflow_dispatch` and is not on
`DEV`, so it is unknown: checked on 2026-12-04, `gh api repos/Cosmyx/OrcaSlicer/actions/workflows/cosmyx-build.yml`
answers 404 and `gh workflow list` shows only Cosmyx checks, Cosmyx dev build and Cosmyx upstream sync. So
`just cosmyx-build integration/v2.5.2 RELEASE` (`gh workflow run cosmyx-build.yml --ref ...`) and the Actions tab
cannot start it from a feature or integration branch. (`cosmyx-dev-build.yml` could be dispatched off `DEV` only
because its `pull_request` runs had registered it first.)

The real ways, in order of preference; each one is the user's decision, never an agent's:

1. The user merges `cosmyx-build.yml` into `DEV` (PR #136). The run then still uses the file of the ref picked in "Use
   workflow from", so `just cosmyx-build integration/v2.5.2 RELEASE` works.
2. Without that, the same steps by hand from a checkout of the branch to release, as the user asks: `just
   release-plan` (dry run) and `just release-branding`, then `python3 scripts/cosmyx/release/cli.py plan --write`,
   commit the notes on `release/<version>_<YYYYMMDD>`, create the annotated tag `v<version>`, push branch and tag in
   one `git push --atomic`, and `gh workflow run build_all.yml --ref release/<version>_<YYYYMMDD> -R
   Cosmyx/OrcaSlicer` (`build_all.yml` is on `DEV`, so it can be dispatched on any ref). This skips the
   `RELEASE_PUBLISHER` check, which is why only the user may ask for it.

Never add a `push` or `pull_request` trigger to `cosmyx-build.yml` to get it registered: a RELEASE run creates tags.
