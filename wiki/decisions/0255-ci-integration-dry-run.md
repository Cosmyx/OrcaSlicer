# 0255. Integration check: an integration branch at the DEV tip and a dry run of every pull request merge

## Status

Accepted. Amends decision 0253 (new problem `integration-report`, pull
request details `mergeable` and `conflicts_with`). Amends decision 0251: its
publisher gate also covers Cosmyx integration, and the release pushes use
`UPSTREAM_SYNC_TOKEN` as the integration branch does.

## Context

Before a Cosmyx release, the open pull requests to DEV are merged into an
integration branch. Which ones merge cleanly, and which conflict with DEV or
with one another, was found out by hand, one merge at a time, and the result
depended on the order chosen that day. The sync only tests rebases onto a
regenerated target (decision 0254) and never says whether the pull requests
fit together.

## Decision

- A manual workflow, "Cosmyx integration" (`.github/workflows/integration.yml`,
  `workflow_dispatch` only), runs `integration.py check` through the recipe
  `integration-check`. Only the logins in the `RELEASE_PUBLISHER` repository
  variable may run it, with the same check as the release gate, as its first
  step that acts.
- Inputs: `version` (empty: the CosmoSlice version of the DEV tip, computed by
  `build-plan display-version --mode dev` on a checkout of DEV, as a dev build
  computes it) and `dry_run` (default `true`).
- The run puts `integration/<version>` at the DEV tip it read, pushed with a
  lease on the tip it read (absent: must still be absent). It refuses to move
  an existing integration branch that holds commits DEV does not have, and
  reports it instead. A dry run pushes nothing. If DEV moved between the
  version and the check, the run stops: version and branch always describe
  the same DEV.
- Every open pull request whose base is DEV is merged with `git merge-tree`,
  in a scratch repository, in memory: first alone onto DEV, then all of them
  one after the other in the order of the integration list
  (`scripts/cosmyx/integrate/branches.json`, read from the DEV tip, else from
  the `ci/cosmyx-integrate` branch; rows match by `pr` number, else by branch
  name), the pull requests it does not list last, by number. A pull request
  that conflicts is skipped and the next ones go on from the last clean state.
  Heads are read from `refs/pull/<n>/head`, so fork pull requests count too.
- A pull request stacked on another (its nearest ancestor among the open pull
  request heads, the sync's own rule) names that parent.
- The report has two lists, "merge directly without conflict" (clean alone and
  in the cumulative order) and "conflicts" (title, branch, conflicting files,
  whether it conflicts alone with DEV or only after earlier pull requests, and
  which ones: those whose own changes touch a conflicting file, else every
  pull request merged before it). It goes to the run summary and to the
  notification `integration-report`, outcome `success`, one `pr` item per pull
  request with `mergeable`, `conflict_files` and `conflicts_with` (`[]` when
  it conflicts with DEV itself). A conflict never fails the run; a refused
  push, a git or a GitHub error does, after the report.

## Consequences

- Nothing is merged and nothing is pushed besides `integration/<version>`; the
  pull requests are never touched.
- The push uses `UPSTREAM_SYNC_TOKEN`, like the sync: DEV's commits change
  `.github/workflows`, which the job token cannot push. For the same reason
  the release branch and tag cut from an integration branch (decision 0251)
  are pushed with it too.
- The publisher gate checks both `github.triggering_actor` and
  `github.actor`, as the release does: a re-run by anyone else is refused.
- Because DEV is regenerated, an integration branch made from an older DEV
  holds commits the new DEV does not have, and is never moved: a new version
  gets a new branch, or the old one is deleted by hand.
- Removing it takes the workflow, `integration.py`, its recipe and tests, the
  `integration` entry of `JOB_NAMES`, the problem and the two pull request
  details of the notification, and this decision.
