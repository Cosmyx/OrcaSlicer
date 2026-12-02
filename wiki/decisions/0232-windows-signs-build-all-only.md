# 0232. Windows signs release builds only

## Status

Accepted. Replaces the DEV and `release/*` branch list of 0093 and 0098 and
the `COSMYX_SIGN_ALL_REFS` switch (retired by 0235). Revised on 2026-12-02:
the first version signed every "Build all" run except pull requests and MIXED;
the user then asked that Windows be signed only by a release (0236).

## Context

Azure Artifact Signing caps signatures per month (5000), and one Windows leg
signs about 95 files (the unsigned PE files of the portable app, the profile
validator, the 32 NSIS plugins, the uninstaller and the installer), so about
190 per "Build all" run with x64 and arm64. Signing every "Build all" run
would have cost about 5,900 signatures over the 30 days to 2026-12-02. The
user asked on 2026-12-02 for a DEV and a RELEASE mode in the Cosmyx build,
with Windows signed only in RELEASE.

## Decision

- The setup hook of `build_orca.yml` runs when: Windows runner, not the
  upstream repository, the calling workflow is "Build all"
  (`github.workflow`), not a pull request, and the full ref starts with
  `refs/heads/release/` or `refs/tags/v`. Those are the refs "Cosmyx build"
  in RELEASE mode creates and builds (0236).
- Not signed, on purpose: every other build ("Build all" on DEV,
  `integration/*`, MIXED or a feature branch, the Cosmyx dev build, pull
  requests; fork pull requests could not sign anyway: no secrets, no OIDC
  token). The artifact checks report them as the explicit by-design skip
  "Windows unsigned by design (not a release build, decision 0232)" (0234).
- Without the secrets the action stays off with a notice, as before.

## Consequences

- One Entra federated credential, for workflow "Build all" (0098), covers
  every release branch and tag.
- About 190 signatures per release build; the quota allows about 26 a month.
- Testing a signed Windows build means making a release (or dispatching
  "Build all" on a `release/*` branch by hand). Widening it again needs the
  predicate in `build_orca.yml`, its test in
  `scripts/cosmyx/tests/test_windows_signing_wiring.py` and the artifact check
  mode (0234) changed together.
