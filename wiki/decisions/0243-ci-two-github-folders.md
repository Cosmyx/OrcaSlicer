# 0243. CI in its own `.github`, upstream's moved aside

## Status

Accepted. Amended on 2026-12-10 (user decision, no new number): the CI may
also touch `cosmyx-src/changelog/**`, and its changelog moved there, as the
`### CI` area of the global CosmoSlice changelog.

## Context

GitHub runs every workflow found in `.github/workflows/` of a branch. The fork
carries upstream's workflows, so upstream bots, nightly builds and checks ran
on Cosmyx branches, and every Cosmyx change to them was an edit of an upstream
file, a merge conflict waiting to happen. About fifty feature pull requests
are open against `DEV` at the same time, and each one adds the root
`CHANGELOG.md`, the root `justfile`, `wiki/decisions/README.md` and the
foundation scripts, so any of those paths added by the CI would collide with
all of them.

## Decision

- `DEV` is built as: upstream tip, then a computed rename commit that moves
  upstream's whole `.github/` to `.github_from_upstream/`, then the commits of
  the branches listed in `.github/cosmyx/dev-replay.json`. GitHub never reads
  `.github_from_upstream/`, so no upstream workflow, action or bot runs.
- The rename commit carries `Cosmyx-Generated: rename`, `Cosmyx-Upstream:
  <sha>` and one `Cosmyx-Replay: <branch>=<sha>` line per replayed branch
  (`none` on `ci/cosmyx` itself), so a run knows what DEV was built from.
- The CI lives on one branch, `ci/cosmyx`, with a linear history and a fixed
  set of paths: `.github/**` (Cosmyx files only), `scripts/cosmyx/ci/**`,
  `wiki/cosmyx-ci/**`, `cosmyx-src/changelog/**` and decisions 0243 to
  0252. It never adds the root `CHANGELOG.md` or `justfile`,
  `wiki/decisions/README.md`, `scripts/cosmyx/*.py`, `scripts/cosmyx/tests/**`,
  nor any path upstream has. The CI changelog is the `### CI` area of
  `cosmyx-src/changelog/CHANGELOG.md` and its recipes are in
  `scripts/cosmyx/ci/justfile`.
- Upstream workflow logic we need is copied into the Cosmyx workflows;
  `.github/cosmyx/upstream-github.json` records the upstream blob of each
  copied file so a later upstream change is noticed.
- Scripts owned by feature pull requests are called by subprocess after a
  presence check, never imported, so the CI runs on any branch.

## Consequences

- Upstream merges into `DEV` cannot conflict: the rename is computed from the
  tree and every replayed path is one upstream does not have.
- A Cosmyx workflow copied from upstream has to be kept up to date by hand,
  helped by the guard over `upstream-github.json`.
- Removing the Cosmyx CI means dropping `ci/cosmyx` from the replay list and
  the rename commit; upstream's `.github/` then applies again unchanged.
