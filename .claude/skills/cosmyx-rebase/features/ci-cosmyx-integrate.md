# ci/cosmyx-integrate (PR #115)

## Purpose

Every Cosmyx feature lives on its own pull request branch, stacked on the foundation and sometimes on another feature.
This branch automates the two jobs that come back on every release: rebuilding an integration (a base plus every
branch, merged in a fixed order) and checking how the branches replay onto a new upstream tag. It adds two recipes,
`just cosmo-integrate [BASE]` and `just cosmo-rebase-check TAG`, a standard-library Python tool
(`scripts/cosmyx/integrate/`) that resolves the recurring conflict kinds inside the merge or cherry-pick commit and
stops on anything else, and the branch list `branches.json` (order, parents, bundles). It is itself part of the
integration (bundle 8). Decisions 0215 (recipes, conflict kinds, replay, guards, build pull request) and 0226
(bundles 8 and 9); the branding table rule follows decision 0238 (schema 2 `{dest, src?, usage?}` rows, owned by
`ci/cosmyx-branding-engine`). Changelog slot T20 (`### repo`).

## Parent and dependencies

- Parent: `chore/cosmyx-foundation` (PR #86). Range (`git log --no-merges origin/ci/cosmyx-integrate --not origin/DEV
  origin/chore/cosmyx-foundation`, tip `295b5cd6e4`), oldest first: `0c87d76424` (recipes), `059ea0b34c` (PR link),
  `ed6833944e` (lease test), `ccefc45a0e` (draft build PR into `cosmyx-ci/<BASE>`), `23378f93ce` (one integration
  branch per base), `a69518036c` (replay onto a non-DEV base), `4c869195e1` (reuse hand-resolved replays),
  `b494715f4e` (keep the integration branch in its worktree), `cbc69237fd` (`--os`, dev-build row), `4f255bcbf1`
  (Windows temp path in tests), `b506007ac7` (whole-copy guard, drift table), `b136660eee`, `fff497a131`, `ebe02125ef`
  (list rows), `8e253082d9` (`--bundle N`), `785d616ea2` (several parents, revised bundle split), `773cd22ed0`,
  `850f39d19e` (languages second parent), `91814874cf`, `6eae3ff6cd`, `d3c6fc82fd`, `b6bf277c3b`, `331c8c7329`,
  `8a2fbe5081` (list rows), `295b5cd6e4` (schema 2 branding tables merged row by row).
- Uses the foundation's root `justfile` (`python`, `repo` variables), `scripts/cosmyx/run_script_tests.py` and
  `.github/workflows/cosmyx-checks.yml` (runs the tests on three OSes).
- At run time, calls the integrated tree's own branding engine (`scripts/cosmyx/branding/cli.py sync` and `render`,
  from `ci/cosmyx-branding-engine`) when a branding table conflicts.
- `--build` relies on `ci/cosmyx-dev-build` (PR #119, decision 0218): its "Cosmyx dev build" workflow runs on pull
  requests into `cosmyx-ci/**` and reads the `build:*` labels. That workflow must be in the integrated tree.
- `ci/cosmyx-mac-retry` watches the runs the build pull request starts.
- `gh` (for `--build` only) and `git` with `merge-tree --write-tree` (rerere training).

## Changes

| File | Kind | What the change does |
|---|---|---|
| `scripts/cosmyx/just/integrate.just` | recipes (Cosmyx-owned) | `cosmo-integrate BASE="origin/DEV" *ARGS` runs `cli.py integrate {{BASE}} --repo {{repo}} {{ARGS}}`; `cosmo-rebase-check TAG *ARGS` runs `cli.py rebase-check {{TAG}} {{ARGS}}`. |
| `scripts/cosmyx/integrate/cli.py` | Cosmyx-owned | Both commands, branch-list loading and checks, conflict dispatch, replay, rerere training, whole-copy guard, drift table, push and build pull request. Exit codes: 0 done; 1 unknown conflict or strict drift (integrate), conflicts or skipped rows found (rebase-check); 2 usage or setup error (`SetupError`, printed as `error: ...`). |
| `scripts/cosmyx/integrate/resolve.py` | Cosmyx-owned | Pure text resolvers: `CHANGELOG.md` slot union, slot-list union, `union_manifest` for branding image tables, `src_rows`. |
| `scripts/cosmyx/integrate/branches.json` | data | Branch list and order (see below). |
| `scripts/cosmyx/integrate/__init__.py` | Cosmyx-owned | Package marker. |
| `scripts/cosmyx/tests/test_integrate_cli.py` | test | `Sandbox` (throwaway repos, local bare `origin`, fake branding hook), `IntegrateTests`, `ReplayIntegrateTests`, `RebaseCheckTests`, `GuardTests`, `BranchListTests`. |
| `scripts/cosmyx/tests/test_integrate_resolve.py` | test | `KindTests`, `ChangelogTests`, `SlotListTests`, `SiblingGuiSlotTests`, `MiscTests`, `BrandingUnionTests`. |
| `justfile` | foundation file (hook) | One line `import? 'scripts/cosmyx/just/integrate.just'`, in alphabetical place. |
| `scripts/cosmyx/tests/test_foundation.py`, `wiki/decisions/0003-changelog-slots.md` | foundation files | `T20` added to `repo` (`["T0", "T20"]`). |
| `wiki/decisions/0215-integration-recipes.md`, `wiki/decisions/0226-cosmyx-bundles.md` | docs | Decisions. |
| `CHANGELOG.md` | data | Three entries under `<!-- cosmyx-slot: T20 -->` (branding row merge, `--bundle`, the recipes). |

No upstream file is edited.

### The recipes

Both read `branches.json` from the tree they run in (`DATA_FILE` is next to `cli.py`), not from the integrated tree.

`just cosmo-integrate [BASE] [ARGS]` (default BASE `origin/DEV`):

- Fetches `origin` (`--prune`) unless `--no-fetch`. Loads and checks the list, applies `--bundle N`, drops `--skip
  BRANCH` rows (repeatable), and skips with a warning any row not on the remote yet.
- Integration branch and worktree per base: `origin/DEV` gives `ci/cosmyx-integration` in `.worktrees/integration`;
  any other base gives `integration/<BASE>` in `.worktrees/integration-<BASE>` (`/` replaced by `-`), always under
  the main checkout. `--branch`, `--worktree` override. The worktree is created, or reused only when clean (no
  changes, no merge or cherry-pick in progress); a worktree that already holds the branch elsewhere is used instead
  (with an explicit `--worktree` elsewhere, the run stops naming the holder).
- rerere is on for the run (`rerere.enabled=true`, `rerere.autoupdate=false`, `merge.conflictStyle=merge`). Unless
  `--no-train`, it first teaches rerere the conflicting merges of the current remote integration branch of that base
  (like git's contrib `rerere-train`); `--train REF` picks another ref.
- DEV base: merges `origin/<branch>` with `--no-ff` in list order.
- Any other base (replay mode, for example `v2.5.2`): each branch's own commits (those not reachable from any of its
  parents; the foundation's own commits are those after its merge base with DEV; a DEV-parented row uses the
  foundation as parent) are cherry-picked with `-x` onto BASE, stacked children onto their replayed parent, as the
  local branch `rebase/<BASE>/<branch>` (moved in its worktree only when that worktree is clean). A row with
  `parents` is replayed onto its first replayed parent with the other replayed parents merged in (`Merge replayed
  parent <name>`). Then the `rebase/` branches are merged with `--no-ff` in list order. The `rebase/` branches are
  never pushed.
- Unknown conflict during a replay: first settled by an earlier replay of the same original commit, found by its
  `(cherry picked from commit <sha>)` line in the worktree's HEAD, then the local `rebase/<BASE>/*` branches, then
  `origin/integration/<BASE>`. Otherwise the run stops with the cherry-pick left in progress in the integration
  worktree: resolve there (any file the commit needs on this base), `git add`, `git -c core.editor=true cherry-pick
  --continue` (keeps the `-x` line), and run again; that commit is reused now and, once pushed, in every later run.
- Unknown conflict during a merge: the merge is aborted, the report names the branch, files and hunk summary, exit 1.
- Replay mode guards: a rerere or earlier-replay resolution that equals the replayed commit's whole file while the
  base file differs from the commit's parent file is an unknown conflict (the stop suggests `git rerere forget
  <path>`; a bad earlier replay is dropped and the cherry-pick left in progress); `--allow-whole-copy PATH`
  (repeatable) accepts one. After the replay, upstream paths of BASE outside Cosmyx-owned paths (any `cosmyx` folder
  or `cosmyx-` name, `wiki/`, `.claude/`, `cosmyx-src/`, `CHANGELOG.md`) changed by more than `--drift-threshold N`
  lines (default 40, binary always) print a `DRIFT WARNING` table (`Path | Added | Deleted`); `DRIFT_ALLOWED` is
  `.github/workflows/build_orca.yml` and `justfile`. `--strict-drift` makes a non-empty table exit 1, nothing pushed.
  The DEV integration is not drift-checked.
- Output: `Branch | Tip | Result` table. Results: `clean`, `auto-resolved: <kinds>`, `already in`, `replayed N
  (auto-resolved: ...); merge clean`, `SKIPPED (parent X not replayed)`, `CONFLICT (merge aborted)`. Kinds: `rerere`,
  `union:CHANGELOG.md`, `union:test_foundation.py`, `union:0003-changelog-slots.md`, `brand-sync`, `earlier
  resolution`. Then `<branch> = <tip> (remote <old tip>)`, and `Not pushed (use --push).` without `--push`.
- `--push`: one `--atomic` push of the integration branch and `cosmyx-ci/<BASE>` (BASE's commit: `cosmyx-ci/DEV`,
  `cosmyx-ci/v2.5.2`), each `--force-with-lease` on the remote tip seen at the start.
- `--build` (needs `--push`): reuses the open pull request from the integration branch into `cosmyx-ci/<BASE>`, or
  creates a draft one after the push titled `ci: integration build on <BASE> (never merge)`; open pull requests from
  the same branch into another `cosmyx-ci/` base are closed first; other branches' pull requests are never touched.
  Prints the pull request URL and `gh run list --workflow cosmyx-dev-build.yml --branch <branch>`. `--repo` defaults
  to `COSMYX_REPO` (the recipe passes the justfile's `repo`, `Cosmyx/OrcaSlicer`).
- `--os LIST` (needs `--build`; comma list of `linux`, `windows`, `macos-arm64`, `macos-x86_64`, validated before any
  work): sets the pull request's `build:*` labels to exactly that list, creating missing labels; on a reused pull
  request before the push, on a new one at creation. Without `--os` the labels are left as they are (none on a new
  pull request: Linux, Windows, macOS arm64).
- Other flags: `--data PATH` (another branch list), `--repo-root PATH` (any checkout; default the current directory).

`just cosmo-rebase-check TAG [ARGS]`: dry run. Fetches `refs/tags/TAG` from upstream
(`https://github.com/OrcaSlicer/OrcaSlicer.git`, `--upstream-url`) into `refs/tags/upstream/TAG` when missing,
replays every non-`integration_only` row the same way in a temporary detached worktree outside the repository (always
removed), with the same auto-resolutions; an unknown conflict is overridden with the branch's side and the branches
stacked on it are marked `(on an approximated parent)`. Table `Branch | Replayed | Result | Conflicting files`. Exit 1
when any row is `CONFLICT` or `SKIPPED`. Takes `--bundle`, `--skip`, `--no-fetch`, `--train REF`, `--data`,
`--repo-root`. No branch is created, moved or pushed.

### Known conflict kinds (resolve.py, `resolve_conflicts` in cli.py)

Only both-sides-added hunks are accepted; a modify/delete or add conflict (missing stage 2 or 3) is unknown.

- `CHANGELOG.md`: union of the slot blocks, ours first, then blocks only theirs has; for a marker on both sides, theirs'
  extra entries go above (newest first). A side removing a base line, or both sides changing text before the markers,
  is unknown.
- `SLOTS_BY_AREA` in `scripts/cosmyx/tests/test_foundation.py` and the list in decision 0003: union of the slots, in
  the marker order of the resolved `CHANGELOG.md` (resolved first). A side removing a slot is unknown.
- Branding (`295b5cd6e4`, replaces the old row-status logic; no row status exists anymore):
  - Image tables `cosmyx-src/branding/manifest/*.json` (schema 2, rows `{dest, src?, usage?}`): union of both sides'
    rows keyed by `dest`, written sorted by `dest`; a row with `src` wins over one without (a Cosmyx replacement on
    either side is never lost); same `src` keeps ours and adds a `usage` only theirs has. Unknown: two different `src`
    for one `dest`, a side not in schema 2 (schema 1 predates decision 0238: merge the branding engine into that
    branch first), different `group`, invalid JSON, a row without `dest`, a `dest` listed twice.
  - Review tables `wiki/cosmyx/branding-assets/*.md`: take ours.
  - Then the integrated tree's own engine runs `sync` and `render`; missing engine (`branding engine missing in the
    tree`) or a failing command is unknown. The result is refused if any `src` row of either side is lost or changed.
    Both branding folders are then staged with `add -A`.
  - Branding tables are resolved only after every other conflicted file resolved; otherwise they are reported as
    unknown too.
- A conflicted file already without markers after rerere: staged as `rerere` (replay mode: subject to the whole-copy
  guard).

### branches.json

Top-level fields: `description`, `remote` (`origin`), `base` (`DEV`), `foundation` (`chore/cosmyx-foundation`),
`branches`. Row fields: `name`, `pr`, exactly one of `parent` (a name, `DEV` meaning the foundation) or `parents` (a
non-empty list, merge order), `bundle` (positive integer, required), optional `integration_only` (true only for
`docs/cosmyx-rebase-skill`: merged by `cosmo-integrate`, left out of `cosmo-rebase-check`).

Checks (`check_branches`, rerun on the `--bundle` subset): the first row is the foundation; no name twice; no parent
twice; `DEV` is never combined with other parents; every parent is `DEV` or an earlier row; no parent is in a later
bundle than its child (every parent counts). `--bundle N` keeps rows with `bundle <= N`, in list order.

Multi-parent rows: `ci/cosmyx-mac-runner` (#135, bundle 8: `chore/cosmyx-foundation`, `ci/cosmyx-dev-build`,
`ci/cosmyx-macos-signing`) and `feat/cosmyx-languages` (#123, bundle 9: `feat/cosmyx-translations-fill`,
`feat/cosmyx-update-check`, `feat/cosmyx-cloud-in-development`).

Bundle 8 is 32 rows (pinned by `test_shipped_bundle_8_is_the_bundle_7_parity_and_the_tooling`):
`chore/cosmyx-foundation`, `ci/cosmyx-upstream-sync`, `feat/cht-nozzle`, `feat/ironing-temperature`,
`fix/toolchange-fan-order`, `feat/cosmyx-version`, `feat/cosmyx-stealth-mode`, `feat/cosmyx-cloud-in-development`,
`feat/cosmyx-translations`, `feat/cosmyx-translations-fill`, `feat/cosmyx-windows-signing`,
`feat/cosmyx-update-check`, `feat/cosmyx-profiles`, `feat/cosmyx-machine-hook`, `feat/cosmyx-models-cosmyx-only`,
`feat/cosmyx-connection-gif`, `ci/cosmyx-branding-engine`, `feat/cosmyx-logos`, `feat/cosmyx-product-name`,
`feat/cosmyx-install-paths`, `ci/cosmyx-artifact-checks`, `ci/cosmyx-macos-signing`, `ci/cosmyx-exec-smoke`,
`ci/cosmyx-flatpak-off`, `ci/cosmyx-integrate`, `ci/cosmyx-mac-retry`, `ci/cosmyx-dev-build`, `ci/cosmyx-cache-trim`,
`docs/cosmyx-changelogs`, `docs/cosmyx-rebase-skill`, `ci/cosmyx-mac-runner`, `ci/cosmyx-release`. Every other row is
bundle 9 (`--bundle 9` keeps the whole list).

### Where to run (rebuilding `integration/v2.5.2`)

`DEV` does not carry `scripts/cosmyx/just/integrate.just` (the branch is not merged), so `just` in the main checkout
has no `cosmo-*` recipe. Run from a checkout of `ci/cosmyx-integrate` at `origin/ci/cosmyx-integrate`, i.e.
`.worktrees/cosmyx-integrate`: its `justfile` imports the recipe file and its `branches.json` is the list used. The
integration worktree is still created under the main checkout (`.worktrees/integration-v2.5.2`, branch
`integration/v2.5.2`) whatever the current directory. Do not run from the integration worktree itself: the run
resets it. Pass the base as `v2.5.2` (the tag): `refs/tags/upstream/v2.5.2` would name the branch
`integration/upstream/v2.5.2`.

```
cd .worktrees/cosmyx-integrate
just cosmo-rebase-check v2.5.2 --bundle 8
just cosmo-integrate v2.5.2 --bundle 8
just cosmo-integrate v2.5.2 --bundle 8 --push --build --os linux,windows,macos-arm64
```

## Rebase risk zones

- The integrated tree's branding engine changes its CLI (`sync`, `render`) or the table schema or folders
  (`BRAND_PREFIXES`, `BRAND_SCHEMA = 2`): `resolve_branding` and `union_manifest` must follow decision 0238 and the
  engine branch.
- The changelog marker format or the `SLOTS_BY_AREA` / decision 0003 line format changes (`MARKER_RE`, `PY_LINE`,
  `MD_LINE`).
- The dev-build workflow file name (`cosmyx-dev-build.yml`), the `cosmyx-ci/` prefix or the `build:*` labels change
  in `ci/cosmyx-dev-build`.
- Upstream changes `build_orca.yml` more: the Cosmyx hooks there are in `DRIFT_ALLOWED`; any other upstream file
  past the threshold shows in the drift table.
- A new or renamed pull request branch: one row in `branches.json` after its parents with its `bundle`; the
  shipped-list tests (`BranchListTests`) pin the order and the bundle-8 set.
- On the integration, the T20 slot conflicts with sibling `repo` slots: resolved by union.

## Intent to preserve

- Only the known conflict kinds are auto-resolved; anything else stops with a report, nothing pushed.
- Integration, `rebase/`, `cosmyx-ci/*` branches and build pull requests are throwaway; build pull requests are never
  merged.
- DEV and release integrations coexist (one branch, worktree, `cosmyx-ci/` base and build pull request per base).
- A replay never drags DEV commits into a release base; a hand resolution is made once and reused by sha (`-x` line),
  never by subject.
- No resolution may silently copy a source file whole; no Cosmyx branding replacement (`src` row) may be lost.
- Standard library only, OS neutral (paths through `pathlib`, `LC_ALL=C` for git output).
- The branch list is data in `branches.json`, kept in the same order as the rebase skill's `branches.md`.

## Verification

- `python3 scripts/cosmyx/run_script_tests.py` (or `just test-scripts`): `test_integrate_cli.py`,
  `test_integrate_resolve.py`, `test_foundation.py` slot checks; `just decisions`.
- Branding rule: `IntegrateTests.test_manifest_tables_union_the_rows_then_regenerate`,
  `test_manifest_row_with_a_src_wins_over_one_without`, `test_manifest_conflict_with_two_srcs_for_one_dest_stops`,
  `test_manifest_conflict_with_an_old_schema_side_stops`, `test_manifest_src_row_dropped_by_the_engine_stops`;
  `BrandingUnionTests`.
- `just cosmo-rebase-check v2.5.2 --bundle 8` exits 0 or names the conflicting files; `just cosmo-integrate v2.5.2
  --bundle 8` ends with every row `replayed N ...; merge ...` and no drift row outside `DRIFT_ALLOWED`.
- With `--push --build --os ...`: the draft pull request into `cosmyx-ci/v2.5.2` carries exactly those `build:*`
  labels and its "Cosmyx dev build" run builds those OSes.

## Known pitfalls

- A whole-file rerere postimage (taking "theirs" once) put DEV's entire `PluginManager.cpp` (+575/-79) into the
  `v2.5.2` tree and every later run reused it, so the build failed (`b506007ac7`). If the guard stops, run `git rerere
  forget <path>` in the integration worktree and resolve by hand; `--allow-whole-copy` only when the copy is intended.
- A replay running detached left the integration branch checked out nowhere after a stop, so the next run created a
  duplicate worktree (`b494715f4e`): the replay now runs on the integration branch itself.
- On a release base a commit may edit a file the base lacks (`build_flatpak.yml` on `v2.5.2`, whose jobs still live in
  `build_all.yml`) or need edits in non-conflicting files, which rerere cannot record (`4c869195e1`): resolve in the
  stopped cherry-pick, commit with `cherry-pick --continue`, rerun, then push so later runs find it. A branch commit
  rewritten since gets no stale resolution (match by original sha).
- Windows tests: `tempfile` gives the 8.3 short path while `git worktree list` prints the long one; the sandbox root
  is resolved once (`4f255bcbf1`). macOS links `/var` to `/private/var`, same fix.
- The lease test must push the competing tip from a second clone; pushing by URL from the same repository moves the
  remote-tracking ref on some git versions (`ed6833944e`).
- A worktree that is not clean (changes, merge or cherry-pick in progress) is refused with exit 2: finish or abort
  the stopped cherry-pick first.
- A branch on schema 1 branding tables stops the merge: merge `ci/cosmyx-branding-engine` into it first.
- Never close the build pull request while its run is going (`cancel_closed_pr_builds.yml` cancels it). A rerun with
  an unchanged head and unchanged labels starts no run: use `gh run rerun`.
- Merging `origin/<branch>` onto `v2.5.2` (pre-`a69518036c` behaviour) drags in 310 DEV commits and 76 conflicting
  files: always let a non-DEV base replay.

## Shared files with other branches

- `CHANGELOG.md` (T20), `scripts/cosmyx/tests/test_foundation.py`, decision 0003, root `justfile` (import line).
- `branches.json` mirrors the rebase skill's `branches.md` (`docs/cosmyx-rebase-skill`); every new branch adds a row
  here.
