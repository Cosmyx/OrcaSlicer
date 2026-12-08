# 0241. The cloud session has its own keychain entry

## Status

Accepted.

## Context

`OrcaCloudServiceAgent` stores the cloud refresh token with `wxSecretStore`
(macOS keychain, Windows Credential Manager, libsecret on Linux) under the
service name `OrcaSlicer/Auth`, a literal in
`src/slic3r/Utils/OrcaCloudServiceAgent.cpp`. The product-name branding
renames what users read and leaves this machine-read name alone, so
CosmoSlice and an installed OrcaSlicer share one entry:

- each app overwrites the other's session;
- on macOS an entry belongs to the app that created it, so CosmoSlice
  reading an entry made by OrcaSlicer, or by a CosmoSlice build signed by
  another team, makes macOS ask the user for permission.

## Decision

- One row in `cosmyx-src/branding/product-name/patches.json` rewrites the
  literal to `CosmoSlice/Auth` at build time. No upstream file is edited in
  the repository.
- The user name inside the entry (`orca_refresh_token`) stays: it only has to
  be unique within the service.
- `RealTreeTest.test_keychain_entry_has_its_own_name` in
  `scripts/cosmyx/tests/test_branding_product_name.py` applies the committed
  tables and checks the result.

## Consequences

- A user already signed in through an earlier build signs in once more; the
  old `OrcaSlicer/Auth` entry is no longer read and is left as it is.
- When upstream changes that line, the row stops matching and the branding
  apply reports it like any other stale row.
- Removing it: delete the row and the test.
