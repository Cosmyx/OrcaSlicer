# 0135. What the rename tables miss is reported, never fatal

## Status

Accepted. Carries the decision of the same number from the archived
branding engine, whose guard G8 failed release builds on residue; here the
build only reports it.

## Context

Each Orca release adds texts that name OrcaSlicer and drops others. The
tables are written for one release and run on the next ones too. A build
must not break on every new upstream string, but the gaps must be visible.

## Decision

- The rename prints, after its summary line, every row it skipped and every
  visible text left: stale patch and rename rows (their text is absent),
  patch rows found another number of times than their `count` (not
  applied), translations that keep an inflected name for want of an
  inflection row, template msgids carried by a source or a hint that still
  name the product, and C++ literals that do (log messages and `#include`
  lines left out).
- `allowlist.json` lists the texts that keep the upstream name on purpose,
  each with its reason (a credit, an upstream release or server named in a
  message, a text compared or persisted); they are left out of the report.
- Only a malformed table or an unreadable input stops the step.
- A rename row never targets a text an upstream test under `tests/` asserts:
  that test would fail on every build, and it cannot be changed without a
  conflict. A script test checks it.
- The real-tree test runs the rename on a copy of the checkout and fails when
  a translation needs an inflection row or a template msgid still names the
  product, so a gap is caught where the tables are edited.

## Consequences

- A new upstream text naming OrcaSlicer shows up in the build log of the
  next version and in the real-tree test, and a row fixes it.
- Removing it means dropping the report from `scripts/cosmyx/rename/`;
  missed texts would then go unnoticed.
