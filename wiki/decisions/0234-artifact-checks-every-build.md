# 0234. Artifact checks after every build, Windows unsigned by design

## Status

Accepted. Revises the modes of 0144 and extends the trigger of 0140.

## Context

The user decided on 2026-12-02 that signature verification is a test like any
other: every build of this repository is checked, not only DEV and
`release/*`. The development builds (`cosmyx-dev-build.yml`, decision 0218)
were not checked at all, and pull requests and MIXED were only reported.

Azure Artifact Signing counts every signature against a monthly quota (5000),
so Windows is signed only on "Build all" runs that are not pull requests and
not MIXED (decision 0232). macOS has no such quota and signs every build
(decision 0233).

## Decision

- `cosmyx-artifact-checks.yml` runs on `workflow_run` of "Build all" and of
  "Cosmyx dev build". The dev build's artifacts match the existing families
  (same reusable build for Windows and Linux, `<product>_Mac_<arch>_<ver>` for
  its macOS DMGs), so discovery needs no new pattern; a test pins it.
- The Windows mode is computed from the build run's workflow name, event and
  branch: `enforce` or `not-configured` for a "Build all" run that is not a
  pull request and not MIXED, on any branch; `unsigned-by-design` for a dev
  build, a pull request or MIXED; `report` only for the upstream repository.
- In `unsigned-by-design` every Windows signature record is a skip with
  `by_design`, reason "Windows unsigned by design (dev build / pull request /
  MIXED, decision 0232)", repeated at the top of the summary and as a notice.
  It is never a pass (an unsigned file must not look verified) and never a
  failure in strict mode (it is intended). Every other Windows check (missing
  facts, payload, names, required set) keeps its rules.

## Consequences

- A dev build gets the `cosmyx/artifact-checks` status on its commit; a
  missing or broken macOS signature fails it.
- If the quota grows, signing more Windows runs means widening 0232 and the
  predicate in `signing_policy.py` together.
- Removing it: drop "Cosmyx dev build" from the trigger and the
  `unsigned-by-design` mode (those runs fall back to `report`).
