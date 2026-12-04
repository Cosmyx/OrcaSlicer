# 0236. Cosmyx build: DEV and RELEASE modes

## Status

Accepted. Narrows 0232 (Windows signs release builds only).

## Context

On 2026-12-02 the user asked for one Cosmyx build entry point with a DEV and a
RELEASE option: Windows signed only on RELEASE (the Azure Artifact Signing
quota, about 190 signatures per build); a release commits its notes, creates
`release/<version>_<date>` and the tag, then builds on that branch and signs
everything. The base is the branch picked in "Use workflow from", as for
"Build all"; the notes come from `CHANGELOG.md`; the version is the one
already in the code, never bumped by the release.

## Decision

- `.github/workflows/cosmyx-build.yml`, "Cosmyx build", `workflow_dispatch`
  only, inputs `mode` (DEV, RELEASE; default DEV) and `intro` (text placed at
  the top of the notes). Logic in `scripts/cosmyx/release/` (standard
  library, unit tested); recipes in `scripts/cosmyx/just/release.just`.
- DEV dispatches "Build all" on the picked ref. macOS is signed (0233),
  Windows is unsigned by design (0232).
- RELEASE, in order, stopping at the first refusal so that nothing is
  created for a release that cannot build:
  1. The actor must be in `RELEASE_PUBLISHER`, the variable that already
     guards "Publish to draft release" (0221): creating a tag is a release
     action too.
  2. The base must be a branch, not a tag and not a `release/*` branch (a
     release branch is the output, never the input).
  3. The version comes from `cosmyx_version.py`: display `2.5.2-8` gives the
     version `2.5.2.8`, the tag `v2.5.2.8` (the convention of 0221, checked
     with the same code as the publish step) and the branch
     `release/2.5.2.8_<YYYYMMDD>`, UTC date. A base with an upstream suffix
     (`2.6.0-dev-8`, `-beta`) is refused: the tag convention has no room for
     it, and the update check would offer it as a final release.
  4. The tag, or any `release/<version>_*` branch, already on the remote is
     refused: the user bumps `patch_version` in the code to release again.
  5. Release notes: the `CHANGELOG.md` entries of the base absent from the
     `CHANGELOG.md` of the previous release, that is the newest `v*` tag of
     the convention below this version (older tags such as `v3.0` are
     ignored; with none, every entry). Entries are compared whole, so an
     entry rewritten since then comes back. Slot markers and the Rules
     section are dropped; entries flagged **Breaking:**, **Removed:** or
     **Migration:** come first, in their own section; the rest is grouped by
     area. The tag is compared by version, not by ancestry: a release branch
     is never merged back, so the previous tag is not an ancestor of the base.
  6. The branding check runs as the release build will (with
     `COSMYX_BRAND_REF` on the release ref): any branding error (image,
     product name or colour, at the release level of decision 0238) refuses
     the release with the findings; info findings never do. There is no
     approval step: an error is fixed in the branding tables. A base without the branding engine passes with a
     notice (nothing would fail its build).
  7. The notes are committed as `cosmyx-src/release-notes/v<version>.md`
     (a Cosmyx folder: no new top-level folder) on the new release branch;
     the annotated tag `v<version>` is put on that commit; branch and tag go
     in one `git push --atomic`, so neither exists without the other.
  8. "Build all" is dispatched on the release branch. A push made with
     `GITHUB_TOKEN` starts no workflow, so the dispatch is explicit
     (`actions: write`). That run signs Windows (0232) and macOS (0233).
- Publishing is not chained: the build takes hours and must be checked
  first. The next step stays "Publish to draft release" with the run id and
  the tag; its `prepare` now creates the draft with the notes committed at
  the tag, and accepts an annotated tag (it compared the tag ref's object
  with the run commit, which for an annotated tag is the tag object).

## Consequences

- Windows is signed only by RELEASE; testing a signed Windows build means
  making a release (or dispatching "Build all" on a `release/*` branch).
- A release is impossible while the branding check reports a finding on
  the release ref (decision 0238).
- Tag and branch protection rules, if ever added, must let
  `github-actions[bot]` create `v*` tags and `release/*` branches.
- Removing it: delete the workflow, `scripts/cosmyx/release/`, its tests and
  recipes, and restore 0232's earlier predicate if Windows should sign again
  outside releases.
