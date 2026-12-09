# 0247. Guard on the upstream files we copy, acknowledged on `ci/cosmyx`

## Status

Accepted. Amended by decision 0254: the guard runs once per sync target and
opens no issue; its notification carries the report.

## Context

The Cosmyx build workflows are copies of upstream's, and the Windows signing
script is a copy of upstream's `scripts/sign_windows.ps1` with one added line.
Upstream changes its `.github` often: over 90 days, in about 2 of 5 twelve-hour
windows, and the files we copy in about 1 of 5. A guard that failed on any
`.github` change would be red most of the time and soon ignored; a guard that
blocked DEV would stop the fork from following upstream for a workflow detail.

## Decision

- `.github/cosmyx/upstream-github.json` on `ci/cosmyx` records, per copied
  upstream file, the blob our copies follow, plus the upstream commit and
  `.github` tree last reviewed. `scripts/sign_windows.ps1` is tracked there too,
  the only file outside `.github`.
- The `guard` job of the upstream sync fails only when a tracked file changed,
  was deleted or renamed upstream. Other `.github` changes are listed in the run
  summary and the issue, never failing.
- A red guard never holds DEV back: it is not a dependency of the regeneration
  or of the pull request rebase. It turns the run red, keeps one issue up to
  date and sends the `guard-upstream-changed` notification.
- Acknowledging is a commit on `ci/cosmyx`: the `ack` recipe writes the new
  upstream blobs and reviewed commit, committed with the copy change. The issue
  closes on the next green run with a link to that commit.
- `ack` moves a renamed file to its new path and drops a deleted one; renames
  are found by blob, then by git's rename detection.

## Consequences

- The reviewed state is versioned and reviewed like code; there is no state
  outside git.
- A copied file not listed in `upstream-github.json` is not guarded: adding a
  copy means adding its entry in the same change.
- Removing the guard means deleting `guard.py`, its tests, the `guard` job and
  `upstream-github.json`.
