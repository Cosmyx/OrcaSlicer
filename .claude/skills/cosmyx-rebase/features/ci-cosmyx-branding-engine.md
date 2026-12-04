# ci/cosmyx-branding-engine (PR #99)

## Purpose

The Cosmyx build must look like CosmoSlice (logos, violet colours, product name, forced dark mode) while the git tree stays OrcaSlicer, so that merging upstream into `DEV` never conflicts. Editing hundreds of upstream images, colours and strings in git would conflict on each upstream change, and CMake installs `resources/` whole, so replacement files kept inside it would ship next to the originals.

This branch adds the engine that applies the branding at build time, to the checked-out tree, from tables under `cosmyx-src/branding/`, with guards before and after, an exact revert, and a clean git tree (the edited files are hidden from `git diff`). Nothing upstream-owned is edited in git: the only upstream-facing change is a step inside the Cosmyx composite action `.github/actions/cosmyx-prepare`. The engine ships the image tables (560 rows, none with a `src`) and no Cosmyx image; the content comes from the child branches: logos (#101), product name (#103), and in bundle 9 colours, SVG candidates, raster images.

Rules (decision 0238, set by the user on 2026-12-04, tip `51c894b6ae`):

- Image tables, schema 2: `{"schema": 2, "group": "<group>", "rows": [...]}`, rows sorted by `dest`. A row is `{"dest", "src"}` (the build copies `cosmyx-src/branding/<src>` over `dest`; `src` may have any name but must have the extension of `dest`) or `{"dest"}` (OrcaSlicer image known and kept). `usage` (free text) is the only other field. There are no row statuses, no hashes and no validation step.
- Text rows (colour literals in `colours.json`, product-name patches in `product-name/patches.json`) share one format: `{"file", "old", "new", "count"}` plus an optional `"reason"`. Found exactly `count` times: applied. Found 0 times or file absent (stale row): skipped, info. Found another number of times: not applied, warning on a development build, error on a release build.
- A row with `src` whose `dest` the tree lacks is skipped (G3, info, every build). A brand-looking OrcaSlicer image without a row (G4) is a warning on a development build and an error on a release build. A table that does not parse, an unknown field, another schema, a missing, symlinked or other-extension `src` is a G6 error on every build.
- Release build = `refs/heads/release/*` or a tag (`ref_kind()`, overridable with `COSMYX_BRAND_REF`); everything else is a development build. Both brand the same way; only the level of G4 and text count mismatches changes (`release_level()`).
- The build report (`build/cosmyx/branding-report.json`, and the step summary in CI) lists every finding on every build, info included, plus `skipped_rows` and `new_orca_images`.

There is no strict/tolerant mode any more (no `--mode`, no `COSMYX_BRAND_MODE`, no `brand-mode` recipe; `cosmyx-prepare` exports nothing for it), no `brand-validate`, no `brand-refresh`: stale rows are info everywhere, so a tree on an older upstream tag brands without any table edit.

Decisions: 0120 (build-time engine from tables), 0122 (guards and their level, amended), 0123 (tables discovered from the tree), 0238 (dest/src rows, replace/skip/report, release level; supersedes 0121 and 0237). Changelog slot T11a (area `CI-release`).

## Parent and dependencies

- Parent: `feat/cosmyx-translations` (PR #95). PR #99 targets `DEV`, so it shows the parent's commits until they merge.
- Reuses from the parent: `.github/actions/cosmyx-prepare/action.yml` (the engine step goes after the graft and before `hide`), `scripts/cosmyx/worktree_clean.py hide` (so a branded tree is not `-dirty`), the `COSMYX_PYTHON` env exported by the action, the justfile `python` variable and its `import?` lines, the CHANGELOG slot markers, `wiki/decisions`.
- Children: `feat/cosmyx-logos` (#101) and `feat/cosmyx-product-name` (#103) in bundle 8; `feat/cosmyx-logos-extra` (#130), `feat/cosmyx-colours` (#102), `feat/cosmyx-svg-candidates` (#110), `feat/cosmyx-raster-images` (#114) in bundle 9. Their recipes are loaded by `import?` lines at the end of `branding.just` (`branding-logos.just`, `branding-colours.just`, `branding-candidates.just`, `branding-product-name.just`). A child whose tables are still in schema 1 cannot be integrated with this engine: it must merge `51c894b6ae` (or later) and convert its tables first.
- Upstream files it depends on (all read, none edited in git):
  - Every SVG under `resources/images` and `resources/web` holding a teal colour, found by discovery (`manifest.discover`, used by `just brand-sync` and G4).
  - Branding image patterns in `manifest.py` `LOGO_PATTERNS`: `resources/Icon.icns`, `resources/images/OrcaSlicer*`, `resources/images/splash_logo*`, `resources/images/studio_logo*`, `resources/images/stl.icns`, `resources/images/gcode.icns`, `resources/web/image/logo*`, `scripts/msix/assets/*`.
  - `src/slic3r/GitCommitHash.cmake` (`-dirty` logic), indirectly via the hide step.
  - Git (for guard G7 `git grep`) and Python >= 3.9, standard library only.

## Changes

| File | Kind | What it does |
|---|---|---|
| `.github/actions/cosmyx-prepare/action.yml` | CI (Cosmyx-owned action, edited) | Adds the test line `"$COSMYX_PYTHON" -m unittest discover -s scripts/cosmyx/tests -p 'test_branding_*.py' -t scripts/cosmyx/tests` (with `COSMYX_TEST_PROFILE: prepare`) and the step `Apply Cosmyx branding`: `"$COSMYX_PYTHON" scripts/cosmyx/branding/cli.py apply --ci`, between `Graft the Cosmyx translations` and `Hide the build-time edits from git diff`. No upstream workflow file is edited. |
| `scripts/cosmyx/branding/__init__.py` | Cosmyx-owned | Shared paths (`BRAND_DIR = cosmyx-src/branding`, `MANIFEST_DIR`, `COLOURS_FILE`, `PRODUCT_NAME_DIR`, `TABLES_DIR = wiki/cosmyx/branding-assets`, `STATE_DIR = build/cosmyx/branding-state`, `REPORT_FILE`), groups (`logos`, `icons-a-m`, `icons-n-z`, `web`), `Finding`, canonical JSON (`dump_json`: two-space indent, UTF-8, final LF), the hex colour rule, `ref_kind()`, `release_level()`. |
| `scripts/cosmyx/branding/manifest.py` | Cosmyx-owned | Schema 2 rows (`ROW_KEYS = dest, src, usage`), `load` (refuses another schema), `validate` (G6 table checks), discovery, `sync` (adds `{"dest"}` for every discovered image without a row, drops a `src`-less row whose `dest` is gone, never writes a `src`, never touches a `src` row). |
| `scripts/cosmyx/branding/overlay.py`, `apply.py`, `textpatch.py` | Cosmyx-owned | Copy of every applicable `src` over its `dest`; the apply/revert pipeline (pre-guards, images, colours, product name, post-guards, report) with a backup of every file under `build/cosmyx/branding-state/` before its first write; text rows (`textpatch.triage` / `findings` / `apply`). Matching on LF text, each patched file written back with its own line ending; a path that resolves outside the repo or differs only by case from the on-disk name is refused. |
| `scripts/cosmyx/branding/guards.py` | Cosmyx-owned | G3 skipped rows (info), G4 new OrcaSlicer images (release level), G5 colour rows and teal residue, G6 tables well formed and review tables up to date (stale review table = warning), G7 no CosmoSlice colour or name committed in an upstream-owned file (error), G8 product-name rows and unchanged app key. A guard never raises: one that cannot run is an error finding. |
| `scripts/cosmyx/branding/cli.py`, `render.py` | Cosmyx-owned | Commands `check`, `apply [--ci]`, `revert`, `sync`, `render [--check]`. `sync` and `render` are what `just cosmo-integrate` runs after merging two image tables. |
| `scripts/cosmyx/just/branding.just` | Cosmyx-owned | Recipes `brand-check`, `brand-apply`, `brand-revert`, `brand-sync`, `brand-table`; ends with four `import?` lines, one per sub-task file, so sub-task branches never edit it. |
| `cosmyx-src/branding/manifest/{logos,icons-a-m,icons-n-z,web}.json` | data | The image tables: 36 + 225 + 294 + 5 = 560 rows, all `{"dest", "usage"}` (no `src` on this branch). |
| `wiki/cosmyx/branding-assets/{logos,icons-a-m,icons-n-z,web}.md` | docs (generated) | Review tables (`dest`, `src` or "OrcaSlicer image kept", `usage`) generated by `just brand-table`. |
| `wiki/cosmyx/branding.md` | docs | The branding rules above, workflow, build report, guards, line-ending rule, local use. |
| `scripts/cosmyx/tests/branding_fixture.py`, `test_branding_{apply,guards,manifest,overlay,recipes}.py`, `test_breaker_branding_engine.py` | test | Tables, guards, image copy, pipeline (idempotent apply, exact revert, clean `git diff --quiet HEAD` after apply plus hide, rollback), real-tree apply on a scratch copy (`copy_real_tree`), CRLF and LF copies, breaker cases (symlinks, case-only paths). |
| `CHANGELOG.md`, `wiki/decisions/0120`, `0121`, `0122`, `0123`, `0237`, `0238` | docs | Line under slot T11a; decisions (0121 and 0237 are superseded by 0238 and kept for history). |

Engine behaviour other branches rely on: `apply` is idempotent (applying a branded tree reverts it first); a failed pre-guard writes nothing; a stage or post-guard failure restores the backups at once; `revert` saves state after each file so it can be resumed; `sync` refuses a branded tree.

## Rebase risk zones

- On an upstream tag older than `DEV` (v2.5.2 is older than `DEV` `3838002bc8`), the tables name icons the tag lacks (on v2.5.1 and v2.5.2: `resources/images/menu_add_painted_modifier.svg`, `toolbar_painted_modifier.svg`, `toolbar_painted_modifier_dark.svg`). Rows without `src` on absent files are harmless, and `just brand-sync` drops them; rows with `src` are skipped (G3 info). No table edit is required for a build; running `brand-sync` + `brand-table` in the replay is optional and only changes the tables.
- Churn: `resources/images` and `resources/web` change often upstream, so new teal icons appear after any upstream sync (G4: warning on development builds, error on release builds). Fix in the branch that owns the table: `just brand-sync` to keep the OrcaSlicer image, or a row with `src` to replace it.
- If upstream renames or adds a branding image pattern, `LOGO_PATTERNS` in `manifest.py` must be extended.
- `.github/actions/cosmyx-prepare/action.yml` is Cosmyx-owned, but the workflows calling it are upstream: the `build_orca.yml` hook is documented in the translations sheet; the Flatpak hook lives in `build_flatpak.yml` on `DEV` and v2.5.2 (in the inline `flatpak:` job of `build_all.yml` on v2.5.1).
- G7 greps tracked files for palette colours and "CosmoSlice": an upstream file containing a palette colour (for example `#8000FF` in a colour picker) needs an `allow_residue` row in `colours.json` (bundle 9, colours branch).

## Intent to preserve

- Git never carries the branding: every upstream-owned file stays Orca-branded in git; branding exists only in the build tree (or after a deliberate local `just brand-apply`, undone by `just brand-revert`).
- Replace, skip, report: a row with `src` replaces its `dest` when the tree has it, is skipped (info) otherwise; the engine never creates a file. A brand-looking OrcaSlicer image without a row is reported (release level). A text row found another number of times is reported (release level); a stale text row is info.
- A development build never fails on drift; a release build fails on G4 and on text count mismatches; every build fails on a broken table (G6), a committed brand string (G7) or a changed app key (G8).
- If upstream moved to a different mechanism (a new icon folder), extend discovery (`TEAL_ROOTS`, `LOGO_PATTERNS`) rather than hand-listing rows.
- Line endings never matter: patches and checks run on LF text and keep each file's own ending.
- Keep the step order in the prepare action: graft, branding, `hide` last.

## Verification

From the repository root, after the rebase:

- `just brand-check` (guards on the tree, writes nothing): 0 errors. Expected on a tag older than `DEV`: G3 info lines for skipped rows, possibly G4 warnings. `COSMYX_BRAND_REF=refs/heads/release/x just brand-check` shows what a release build would refuse.
- `python3 scripts/cosmyx/branding/cli.py render --check` (review tables up to date).
- `just brand-apply` then `just brand-revert`, and `git status --short` is empty (exact revert).
- `PYTHONDONTWRITEBYTECODE=1 COSMYX_TEST_PROFILE=prepare python3 -m unittest discover -s scripts/cosmyx/tests -p 'test_branding_*.py' -t scripts/cosmyx/tests` (the line every build leg runs), then `python3 scripts/cosmyx/run_script_tests.py`.
- `just decisions`.

## Known pitfalls

- `2b0c26555e` Windows runners check out CRLF (`core.autocrlf`): matching and counting use LF text; files are written back with their own ending. `ba5ef945d2` the CRLF real-tree test normalises to LF first.
- `a032fcc90f` the prepare action ran every `test_branding_*.py` on each build leg; a test that built the pinned resvg image broke the arm64 Linux leg. `COSMYX_TEST_PROFILE=prepare` plus `skip_in_prepare` in `branding_fixture.py` skip heavy tests there. A new branding test needing Docker, network or a long build must carry `skip_in_prepare`.
- `06adfd16a9` git failures (for example "dubious ownership", exit 128) are reported with git's own message.
- `832dae7e03` (tests `5dceec0a70`) breaker round: writes through symlinks, case-only names, half-applied trees and unresumable reverts are fixed.
- `9d2d565821` one `copy_real_tree` helper for every stage; `cdd2ac9e18` sub-task recipes live in their own `import?` files.
- The engine went through three table formats on this branch: schema 1 with statuses (`c30d26c869`), the reduced `{path}` rows (`bfb6171c1d`), and schema 2 `{dest, src}` (`51c894b6ae`, which converted the committed tables). The intermediate commits are replayed as they are; only the tip format counts. A branch that still carries schema 1 tables conflicts with the tip and is refused by `just cosmo-integrate` ("schema 1, expected 2").
- `sync` refuses a branded tree: `just brand-revert` first.

## Shared files with other branches

- `CHANGELOG.md`: line under slot T11a. Logos use T11b (area `GUI`), colours T11c, the remaining branding sub-tasks T11d-T11g; never move a marker.
- `wiki/decisions/`: this branch owns 0120-0123, 0237 and 0238; logos 0124-0126, colours 0127-0130, dark mode 0139 in another branch.
- `wiki/cosmyx/branding.md`: edited by every branding branch (each in its own section); keep all sections.
- `cosmyx-src/branding/manifest/*.json` and `wiki/cosmyx/branding-assets/*.md`: rows get a `src` on the child branches (logos: `logos.json`; bundle 9: icons and web). Two branches changing one table are merged by `just cosmo-integrate` as a union of rows keyed by `dest` (a row with `src` wins; two different `src` for one `dest` stops the run), then `sync` and `render` (decision 0215). By hand: the same rule, then `just brand-sync` and `just brand-table`.
- `scripts/cosmyx/branding/__init__.py`, `guards.py`, `textpatch.py`: colours and product name plug their stages in; keep the engine's version of shared helpers.
- `.github/actions/cosmyx-prepare/action.yml`: created by translations, edited here; any later prepare step goes above `hide`.
- `scripts/cosmyx/worktree_clean.py` and the justfile `import?` lines: owned by the foundation and translations branches.
