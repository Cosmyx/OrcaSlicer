# 0237. Missing branding rows keep the OrcaSlicer file, even on a release

## Status

Accepted. Supersedes the `missing` part of 0121.

## Context

Decision 0121 made release builds fail on every row that is not
`validated`, `missing` rows included. The user does not plan to replace every
image: the 2.5.2 bundle ships its 17 validated logos and leaves the other 543
rows on the OrcaSlicer files. Under 0121 that bundle could never be released.

## Decision

- A `missing` row means "keep the OrcaSlicer file on purpose". The status
  policy reports it as a warning on every build, release builds included
  ("N row(s) missing; the OrcaSlicer file is kept").
- A `to-validate` row is unchanged: a warning on development builds, an error
  on release builds (`release/*` branches and tags), because a release must
  not ship a replacement the user has not approved.
- Drift (G3, G4) keeps the `to-validate` level of decision 0122.

## Consequences

- A release can ship with any number of `missing` rows; only replacements
  that are in the overlay but not approved block it.
- The warnings still list the `missing` rows per group, so the remaining
  OrcaSlicer images stay visible.
- Removing it: give `missing` the `to-validate` level again in
  `status_policy` (`scripts/cosmyx/branding/guards.py`); every release then
  needs every row replaced and validated.
