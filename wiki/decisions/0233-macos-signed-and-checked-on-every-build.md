# 0233. macOS signed and checked on every build

## Status

Accepted. Widens the gate of 0150 and the macOS mode of 0156.

## Context

On 2026-12-02 the user decided that signature verification is a test like any
other and must be enforced on every build, not only DEV and `release/*`.
Apple notarisation has no per-month quota (unlike Azure Artifact Signing,
decision 0232), so macOS can sign everything. Until now MIXED and pull
requests were left ad-hoc, and the per-arch DMGs were only reported.

## Decision

- The `# Cosmyx` hook of `build_orca.yml` signs on every ref and event of this
  repository, MIXED included: on the combine leg (universal) and on the
  per-arch leg of a pull request whose head is this repository, with `arch`
  set to the leg's arch and `apps-dir` to `build/<arch>/OrcaSlicer`. These are
  the existing hook lines; no new upstream step.
- The development build's per-arch DMG job signs on MIXED too; it still skips
  a fork pull request and the upstream repository, and fails instead of
  skipping when the tree has no signing action.
- The artifact checks give macOS the mode `enforce` (or `not-configured`
  without the secrets) for every build of this repository, "Build all" and
  the dev build, and `report` only for a fork pull request or the upstream
  repository, with the reason as an explicit by-design skip. Every DMG
  family, per-arch included, is Developer ID enforced.

## Consequences

- One more notarisation round per pull request and per MIXED build (minutes
  of runner time).
- On a tree without the product-name hook, upstream's "Upload DMG <arch>"
  uploads the per-arch DMG before the signing step, so that upload stays
  ad-hoc; the artifact checks fail it. The DEV integration has the hook,
  which uploads after signing.
- Fork pull requests cannot be signed; they are reported, never enforced.
- Removing it: restore the combine-only gate without MIXED and the
  `developer_id` flag on the universal and validator families only.
