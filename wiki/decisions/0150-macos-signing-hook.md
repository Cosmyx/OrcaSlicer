# 0150. macOS signing: one action called from one upstream hook

## Status

Accepted. The gate is widened by 0233 (MIXED and same-repository pull
requests signed too).

## Context

Upstream signs and notarises macOS builds in "Sign app and notary", a step
gated on `github.repository == 'OrcaSlicer/OrcaSlicer'` and `main` or
`release/*`. On our repository the build runs "Create DMG without notary"
instead, so DEV and `release/*` DMGs ship ad-hoc signed and Gatekeeper blocks
them. Editing upstream's step would conflict with every upstream change to it;
the region around it changed five times in 2026.

## Decision

- A composite action, `.github/actions/cosmyx-sign-macos`, does the whole
  job; its logic lives in `scripts/cosmyx/macos_signing/` (standard-library
  Python with an injectable runner).
- `build_orca.yml` gets a single `# Cosmyx` step, "Cosmyx sign and notarize
  macOS", between the end of "Create DMG without notary" and the comment of
  "Delete intermediate per-arch artifacts" (14 tagged lines and one blank
  line). Upstream's steps stay as they are and keep skipping on our
  repository.
- Every build of ours is signed and notarised, development builds included
  (user decision of 2026-12-01: a build used once is still worth signing).
  The step runs on the combine leg only (`inputs.macos-combine-only`) when
  `runner.os == 'macOS'`, not on the upstream repository, not on a pull
  request (the combine leg never runs on one) and not on MIXED, on any
  branch: no branch list and no opt-in variable. It has a 90-minute timeout
  (two notarisation rounds).
- A development build (`cosmyx-dev-build.yml`, a pull request into a
  `cosmyx-ci/**` branch or a manual run, often arm64 only) has no combine
  leg: its per-arch DMG job calls the same action with `apps-dir` (the staged
  app) and `arch`, which sign that app and rebuild its
  `<app>_Mac_<arch>_<ver>.dmg`. That call lives in the Cosmyx workflow, so
  no second upstream hook is needed. It is skipped on the upstream
  repository, on MIXED and for a pull request from a fork
  (`github.event.pull_request.head.repo.full_name == github.repository`),
  since a fork's run gets no secrets.
- Without the signing secrets the action ends with a notice and leaves the
  ad-hoc DMG; only a partial set of secrets fails the step (decision 0151).
- The signed DMGs replace the unsigned ones under the same names, so the
  upstream upload steps need no change, and the per-arch bundles are deleted
  only after signing succeeded.

## Consequences

- An upstream change around "Create DMG without notary" can move the hook; the
  wiring test (`test_macos_signing_wiring.py`) pins its neighbours.
- Every development build now spends one more notarisation round per arch
  (minutes of runner time); that is the accepted price of a DMG Gatekeeper
  opens.
- Removing it: delete the step, the development build's call, the action and
  `scripts/cosmyx/macos_signing/`.
