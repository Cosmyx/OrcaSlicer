# 0268. The branding is applied by one step of the step list

## Status

Accepted. Amends 0120, 0122, 0124, 0126 and 0238; withdraws 0263.

## Context

Decision 0267 replaced the archived CI's build-time engine (the prepare
action, the hide step, the mode the CI exported) with `ci.py`, which runs
the scripts listed in `cosmyx_steps.py` in order on a fresh checkout, then
commits the result locally before "Build all" builds. The branding engine
(decisions 0120 to 0123 and 0238) was written for the archived CI: the
prepare action ran `cli.py apply --ci`, `worktree_clean.py hide` set
skip-worktree bits on the branded files, the engine restored those bits on
a refused apply, a `mode` command fed `COSMYX_BRAND_MODE` (decision 0263),
and the branding tests ran on every build leg under a `prepare` profile.
`ci.py` passes no argument to a step, and nothing hides edited files any
more: the build commits them.

## Decision

- **One step.** `cosmyx_steps.py` lists
  `run("scripts/cosmyx/apply_branding.py")`. That small wrapper is the step,
  rather than `branding/cli.py` itself, because `ci.py` runs a script with no
  argument and the engine needs a command: the wrapper runs `apply`, with
  `--ci` (annotations and step summary) when `GITHUB_ACTIONS` is `true`,
  prints every finding, and returns the engine's exit code, so a refused or
  failed apply (1) or a table error (2) fails the build.
- **What the archived CI needed is dropped**: the `mode` command and
  `COSMYX_BRAND_MODE` (decision 0263), the skip-worktree handling of a
  refused apply, and the `prepare` test profile with `skip_in_prepare`. The
  release level is set by the ref alone, as before 0263: `release/*`
  branches and tags are release builds, pull requests and every other ref
  development builds, and `COSMYX_BRAND_REF` overrides the ref for local
  runs.
- **Cosmyx paths for G7.** `.github/` is Orca's own folder with a few hand
  edits (decision 0267), so it is upstream-owned again; the Cosmyx
  workflows match `*cosmyx*`. `ci.py` and `CHANGELOG.md` are Cosmyx paths.
- **The colour and product-name stages stay in the engine, inactive**: no
  `colours.json` and no `product-name/` table is shipped. The product name
  is renamed by its own step; the colours come later.
- **Order.** A step that renames files runs after the branding: a row whose
  `dest` is gone is skipped, and its Orca image is no longer replaced.
- **Recipes.** `scripts/cosmyx/branding/branding.just` holds every
  `brand-*` recipe, the logo derivation included; the root `justfile`
  imports it.
- **V8 logos.** The overlay is the one of the logos branch at its last
  state: the eleven files vendored from CosmoSlice (decision 0124) and the
  seven rasters derived from the SVG master in the pinned resvg image
  (decisions 0125 and 0126), the setup guide logo included.

## Consequences

- The branding runs and is tested like every other step: `python3 ci.py`
  on a fresh checkout brands it, and `python3 -m unittest discover -s
  scripts/cosmyx/tests` runs the engine's tests, the derivation check
  included where Docker can run the pinned image.
- The build's local commit holds the branded files; the engine's state and
  report stay under the ignored `build/` folder.
- Removing this means deleting the step line, `apply_branding.py` and its
  test, and choosing another way to run the engine at build time.
