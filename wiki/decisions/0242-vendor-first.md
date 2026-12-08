# 0242. The setup guide lists the Cosmyx machines first

## Status

Accepted.

## Context

The printer page of the setup guide (`resources/web/guide/21`, used by the
first-run wizard and by the add or remove printers dialog) lists every
shipped vendor, about seventy of them. Upstream sorts them alphabetically and
then moves Custom to the top, so the Cosmyx machines sit somewhere in the
middle of the list. The user asked for them at the top.

## Decision

- One line in `HandleModelList()` of `resources/web/guide/21/common.js`,
  right after upstream's Custom-first block, moves the models of the
  `Cosmyx` vendor to the front. Both filters keep the order they receive, so
  Custom stays second and the other vendors stay alphabetical.
- The sidebar of vendor names is built from the vendor blocks in page order,
  so it follows without another change.
- `scripts/cosmyx/tests/test_vendor_first.py` pins the hook line and runs
  upstream's ordering plus the hook with node on a sample list.

## Consequences

- When upstream rewrites its ordering block, the hook may need to move; the
  test fails then.
- Removing it: delete the hook line, the test and this decision.
