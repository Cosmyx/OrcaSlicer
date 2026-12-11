# 0263. The branding engine answers the CI's mode and honours a strict build

## Status

Accepted. Amends 0238: besides the ref, `COSMYX_BRAND_MODE=strict` makes a
build release level.

## Context

The Cosmyx CI chooses a branding mode before it builds (decision 0256): it
runs `scripts/cosmyx/branding/cli.py mode`, requires the last line it prints
to be `strict` or `tolerant` with exit 0, and exports
`COSMYX_BRAND_MODE`, always `strict` in release mode. It then runs
`cli.py apply --ci`. That contract belongs to the CI and is already in use.

The engine dropped its modes (decision 0238): it has no `mode` command, and
it takes the release level from the ref alone (`ref_kind`: `release/*`
branches and tags). Two things broke against the CI:

- without a `mode` command, the CI cannot choose a mode and stops every
  build of a branch that carries the engine;
- the CI may run a release-mode build dispatched from a ref that is not a
  release branch or a tag. The engine then applied the development level and
  let a release ship a new OrcaSlicer brand image or a text row found with
  another count, which 0238 says a release must refuse.

## Decision

- `cli.py mode` prints `tolerant` and exits 0. It reads nothing and writes
  nothing. The engine needs no mode for stale rows (info on every build,
  0238), so it never asks for `strict` on its own; a release still gets the
  release level from the rules below.
- `ref_kind` reads `COSMYX_BRAND_MODE` first (surrounding spaces ignored):
  - `strict`: the build is a release build, whatever the ref;
  - `tolerant`, empty or unset: the ref rule of 0238 decides, unchanged
    (`COSMYX_BRAND_REF`, else development for a pull request, else
    `GITHUB_REF`);
  - any other value: a `BrandingError` naming the value, so the command line
    stops with exit 2 rather than guess the level of a release. `apply`
    resolves the level before it writes anything, so a refused value leaves
    a branded tree as it is.
- `COSMYX_BRAND_REF` follows the same rule: surrounding spaces are ignored,
  and a blank value counts as unset, so it never hides `GITHUB_REF`.
- Locally, `COSMYX_BRAND_MODE=strict just brand-check` checks as a release.

## Consequences

- A release-mode CI build is always at release level, from any ref; a
  development-mode build keeps the ref rule, so a build of a `release/*`
  branch or a tag stays at release level even when told `tolerant`.
- A typo in `COSMYX_BRAND_MODE` stops the build instead of silently
  downgrading a release.
- The branding tests read their own environments, so a CI run that exports
  `COSMYX_BRAND_MODE`, `COSMYX_BRAND_REF` or the GitHub variables does not
  change their outcome.
- Removing it: drop the `mode` command and the `COSMYX_BRAND_MODE` branch of
  `ref_kind` (`scripts/cosmyx/branding/__init__.py`) and their tests; the CI
  then cannot choose a mode for a branch that carries the engine.
