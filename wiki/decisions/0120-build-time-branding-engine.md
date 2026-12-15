# 0120. The branding is applied at build time from tables

## Status

Accepted. Amended by 0268: the build runs the engine as a step of
`cosmyx_steps.py`, not in the prepare action, with no hide step and no
prepare test profile, and the recipes live in
`scripts/cosmyx/branding/branding.just`.

## Context

The Cosmyx build must look like CosmoSlice (logos, colours, product name)
while merging upstream OrcaSlicer into `DEV` stays conflict-free. Editing the
upstream images, colours and strings in git would conflict on every upstream
change to them. CMake installs `resources/` whole, so replacement files kept
inside it would ship next to the originals.

## Decision

- The branding lives in tables under `cosmyx-src/branding/`: the image
  manifest (`manifest/<group>.json`), the vendored files
  (`overlay/<repository-relative path>`), and later `colours.json` and
  `product-name/`.
- `scripts/cosmyx/branding/cli.py apply` brands the checked-out tree in a
  fixed order: pre-guards, overlay, colours, product name, post-guards, then
  the report (`build/cosmyx/branding-report.json`, and the step summary in
  CI). Standard library only, Python 3.9 or newer.
- Every file is backed up under `build/cosmyx/branding-state/` before its
  first write. A failed pre-guard writes nothing; a stage or post-guard
  failure restores the backups at once; `revert` restores the exact bytes and
  deletes the files the overlay created. Applying a branded tree reverts it
  first, so apply is idempotent.
- The Cosmyx CI runs `cli.py apply --ci` in its prepare action
  (`.github/actions/prepare/prepare.py`, owned by the CI branch), after the
  translations are copied in and before the hide step
  (`scripts/cosmyx/worktree_clean.py hide`, decision 0262), so a branded
  build is not marked `-dirty`. The same action runs the branding tests
  first, with `COSMYX_TEST_PROFILE=prepare`: only fast, hermetic tests run
  on a build leg, and a test needing Docker, the network or a long build
  carries `skip_in_prepare` (`scripts/cosmyx/tests/branding_fixture.py`) and
  runs in `just test-scripts` and the CI's pull request checks instead.
- The colour and product-name stages apply their table rows with the shared
  counted text patcher, then call an optional plugin module of the package
  (`colours`, `product_name`) exposing `apply(ctx, backup)` and
  `guards(ctx, phase)`.
- Local checkouts keep the Orca branding: `just brand-apply` and
  `just brand-revert` brand and restore a checkout by hand.
- `scripts/cosmyx/just/branding.just` holds the engine recipes and ends with
  one `import?` line per branding sub-task (`branding-logos.just`,
  `branding-colours.just`, `branding-candidates.just`,
  `branding-product-name.just`). A sub-task adds its recipes in its own file
  and never edits `branding.just`, so its branch merges with the others in
  any order without a conflict; a missing file is simply not loaded.

## Consequences

- No upstream file is edited in git for the branding; the only hook is the
  CI's prepare action, which runs the engine when the branch has it.
- The build tree differs from git; `python3 scripts/cosmyx/worktree_clean.py
  show` lists the edited files on a CI checkout.
- Removing it: delete `scripts/cosmyx/branding/`, `cosmyx-src/branding/`,
  `scripts/cosmyx/just/branding*.just`, the branding tests and the wiki
  pages. The CI's prepare action then skips the branding step on a
  development build and refuses a release build, which needs the engine.
