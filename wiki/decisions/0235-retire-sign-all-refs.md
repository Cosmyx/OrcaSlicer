# 0235. Retire COSMYX_SIGN_ALL_REFS

## Status

Accepted.

## Context

The repository variable `COSMYX_SIGN_ALL_REFS` (`true`) widened Windows
signing and the `enforce` mode from DEV and `release/*` to every branch. With
decisions 0232 and 0233, Windows signs release builds only (a "Build all"
run on a `release/*` branch or a `v*` tag), and macOS signs every build: the
variable no longer changes anything.

## Decision

- The variable is no longer read: not by `build_orca.yml`'s Cosmyx hooks, not
  by `cosmyx-artifact-checks.yml`, not by `scripts/cosmyx/artifact_checks/`.
- It is not kept as a no-op for compatibility: a switch that does nothing
  suggests a policy that no longer exists. A test pins its absence from the
  checks.
- The repository variable itself can be deleted from the settings; leaving it
  set is harmless.

## Consequences

- Narrowing signing again (for example back to DEV and `release/*`) means
  changing the predicates of 0232 and 0233, not a variable.
