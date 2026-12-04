# ci/cosmyx-cache-trim (PR #132)

## Purpose

"Build all" on `MIXED` saves about 9 GB of `ccache-*` and `flatpak-builder-*` caches on `refs/heads/MIXED`, with new
keys on every run. With the 10 GB repository cache limit, GitHub's LRU eviction removed the deps caches of `DEV` and of
the pull requests before "Build OrcaSlicer" (`fail-on-cache-miss`) could restore them, and the macOS integration builds
failed. This branch adds the "Cosmyx MIXED cache trim" workflow, which deletes the large `MIXED` caches while and after
each "Build all" run on `MIXED`. Decision 0227, changelog slot T32 (`### CI-release`), bundle 8.

## Parent and dependencies

- Parent: `chore/cosmyx-foundation` (PR #86), per `scripts/cosmyx/integrate/branches.json`. Own commits:
  `9488b2257a` (workflow, script, test, decision, slot), `be5badce5e` (changelog PR link). The branch also carries a
  merge of `origin/chore/cosmyx-foundation` (`573d780bf4`), not replayed.
- Relation to `ci/cosmyx-upstream-sync` (MIXED): no code dependency and not a child of it in `branches.json`. It acts on
  what the upstream sync produces: the sync rebuilds `MIXED` (DEV merged with `Orca-Upstream`) and starts
  `build_all.yml` on it (`gh workflow run build_all.yml --ref MIXED`, `.github/workflows/cosmyx-upstream-sync.yml` on
  `DEV`, carried there by PR #128 `ci/cosmyx-upstream-sync-dev`). This workflow reacts to that "Build all" run. Without
  the sync, `MIXED` never builds and the trim never fires.
- `workflow_run` only fires from the copy of the workflow on the default branch (`DEV`): inert on its branch, in its PR
  and in an integration branch.
- Its file name matches `cosmyx-*.yml`, so the upstream sync's workflow policy exempts it (decision 0105); it has no
  `schedule:` trigger anyway.

## Changes

| File | Kind | What the change does |
|---|---|---|
| `.github/workflows/cosmyx-cache-trim.yml` | CI (Cosmyx-owned) | "Cosmyx MIXED cache trim". `workflow_run` on `workflows: ["Build all"]`, `types: [requested, completed]`, `branches: [MIXED]`. Job `trim` gated by `github.repository != 'OrcaSlicer/OrcaSlicer'`, `head_branch == 'MIXED'` and `head_repository.full_name == github.repository`. `permissions: actions: write` only; concurrency `cosmyx-cache-trim-<run id>-<action>`, never cancelled; `timeout-minutes: 345`; sparse checkout of `scripts/cosmyx/ci`; mode `watch` on `requested`, `trim` on `completed`. Variables `COSMYX_CACHE_TRIM_THRESHOLD_MB` (default 256), `COSMYX_CACHE_TRIM_INTERVAL_SECONDS` (default 300); `CACHE_TRIM_WATCH_MINUTES: '330'`. |
| `scripts/cosmyx/ci/cache_trim.py` | Cosmyx-owned | `select` (only `TRIM_REF = "refs/heads/MIXED"`, a constant; keys starting with `ccache-` or `flatpak-builder-`, or size at or over the threshold; keys containing `orcaslicer_deps` never), `list_caches` (paged, 100), `trim` (404 on delete is "gone already"), `watch` (trim every interval until the run completes or the deadline, then one last pass), `positive_int`, `main`. Standard library only. |
| `scripts/cosmyx/tests/test_cache_trim.py` | test | `SelectTests` (real listing shapes, other refs never, deps kept whatever their size, deps key pattern read from `build_check_cache.yml`, inclusive threshold, anchored prefixes, malformed entries), `TrimTests`, `WatchTests`, `WorkflowTests` (trigger, gating, permissions, no third-party action, watch fits the timeout, `build_all.yml` `name:` is "Build all"). |
| `scripts/cosmyx/tests/test_foundation.py`, `wiki/decisions/0003-changelog-slots.md` | foundation files | `T32` appended to `CI-release` (`["T9", "T10", "T11a", "T13", "T32"]` on this branch). |
| `wiki/decisions/0227-mixed-cache-trim.md` | docs | Decision. |
| `CHANGELOG.md` | data | Line under `<!-- cosmyx-slot: T32 -->`, appended after `<!-- cosmyx-slot: T13 -->`. |

No upstream file is edited (`git diff 573d780bf4 origin/ci/cosmyx-cache-trim --stat` touches only the files above).

## Rebase risk zones

No hook to re-place. The workflow depends on upstream only through names and key shapes, all present on `v2.5.2`
(`f92a7c065c`):

- `build_all.yml` `name: Build all` (line 1 on `v2.5.2`) and `workflow_dispatch` (line 64): if upstream renames it,
  update `workflows:`; `WorkflowTests.test_watched_workflow_name_matches_build_all` fails first.
- Deps cache key `...-cache-orcaslicer_deps-build-<hash>` set in `build_check_cache.yml` (line 67 on `v2.5.2`): if
  upstream drops `orcaslicer_deps` from the key, `KEEP_MARKER` no longer protects the deps caches;
  `SelectTests.test_deps_key_pattern_matches_the_upstream_workflow` fails (skips if the file or the key is absent).
- Compiler and flatpak cache prefixes: `ccache-<leg>-<run id>-<attempt>` (`build_orca.yml` line 71 and `build_all.yml`
  line 350 on `v2.5.2`) and `flatpak-builder-<arch>-<hash>` (`build_all.yml` line 321 on `v2.5.2`; on `DEV` the flatpak
  job lives in `build_flatpak.yml`). A new upstream cache prefix under 256 MB is not trimmed.

## Intent to preserve

- Only `refs/heads/MIXED` is ever trimmed; the ref is a constant, never a setting.
- Deps caches are never deleted, since `MIXED` restores them with `fail-on-cache-miss`.
- No upstream workflow edited (rejected in 0227: skipping saves in `build_all.yml`, a trim step in the sync, a schedule).
- Fork only, and only for a `MIXED` of this repository.

## Verification

- `just test-scripts` (`test_cache_trim.py`, slot checks); `just decisions`.
- Only after merge into `DEV`: a `MIXED` "Build all" run (started by the upstream sync) shows two "Cosmyx MIXED cache
  trim" runs (requested, completed) logging `deleted ... MB` lines; `refs/heads/MIXED` keeps only small and deps caches.

## Known pitfalls

- Testing it on the branch or the integration does nothing (`workflow_run` from the default branch only).
- The watcher holds one ubuntu runner for the length of each `MIXED` build; `MIXED` compiles cold every time.
- Slot union: in an integration the `CI-release` list of `test_foundation.py`, decision 0003 and `CHANGELOG.md` conflict
  with sibling slots (T15, T16a, T19, T22, T23, T35); resolve by union.

## Shared files with other branches

- `CHANGELOG.md` (T32), `scripts/cosmyx/tests/test_foundation.py` (`SLOTS_BY_AREA["CI-release"]`), decision 0003.
- Reads (does not edit) `build_all.yml` and `build_check_cache.yml` in its tests.
