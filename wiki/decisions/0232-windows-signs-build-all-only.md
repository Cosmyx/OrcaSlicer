# 0232. Windows signs every "Build all" run except pull requests and MIXED

## Status

Accepted. Replaces the DEV and `release/*` branch list of 0093 and 0098 and
the `COSMYX_SIGN_ALL_REFS` switch (retired by 0235).

## Context

On 2026-12-02 the user decided that every build of this repository is signed
and its signatures checked like any other test, and then that Windows dev
builds are not signed: Azure Artifact Signing caps signatures per month
(5000), and one Windows leg signs about 95 files (the unsigned PE files of the
portable app, the profile validator, the 32 NSIS plugins, the uninstaller and
the installer), so about 190 per "Build all" run with x64 and arm64.
Pull requests and the Cosmyx dev build run often; MIXED is rebuilt by a
schedule.

## Decision

- The setup hook of `build_orca.yml` runs when: Windows runner, not the
  upstream repository, the calling workflow is "Build all"
  (`github.workflow`), not a pull request, and the ref is not MIXED. Any
  branch qualifies: DEV, `release/*`, `integration/*`, any dispatched or
  pushed branch.
- Not signed, on purpose: the Cosmyx dev build, pull requests (fork pull
  requests could not sign anyway: no secrets, no OIDC token) and MIXED. The
  artifact checks report them as the explicit by-design skip "Windows unsigned
  by design (dev build / pull request / MIXED, decision 0232)" (0234).
- Without the secrets the action stays off with a notice, as before.

## Consequences

- One Entra federated credential, for workflow "Build all" (0098).
- About 190 signatures per signed run. In the 30 days to 2026-12-02, 31 such
  runs were dispatched, about 5,900 signatures: above the quota. Dispatching
  fewer full builds, or caching the signed NSIS plugins (-64 per run), keeps
  it under; `wiki/cosmyx/windows-signing.md` keeps the count.
- Widening it (dev builds, pull requests) needs a larger quota, a credential
  for that workflow, and the predicate in `signing_policy.py` changed with it.
