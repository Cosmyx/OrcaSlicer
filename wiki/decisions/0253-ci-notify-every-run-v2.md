# 0253. CI notifications for every run, with context (schema 2)

## Status

Accepted. Amends decision 0244 (payload and when it is sent), and the "notify
nothing in a dry run" rule of decisions 0246 and 0248. Amended by decision
0254: the context names the sync target, new problems
`upstream-release-available` and `twin-behind`. Amended by decision 0255:
new problem `integration-report`, pull request details `mergeable` and
`conflicts_with`. Amended by decision 0251
(2026-12-10): a successful release run sends `release-done`, and `release`
carries the release notes as `changelog`.

## Context

Schema `cosmyx-ci-notify/1` only said that a run failed and named the failed
jobs. To act, the reader still opened the Actions tab to learn who started the
run, on which branch, which step failed and why, what upstream changed, and
where the packages were. A run that went well sent nothing, so n8n could not
show the state of DEV or hand out the build links, and a silent sync looked the
same as a sync that never ran. Deciding which runs matter is easier in n8n,
where the rules can change without a CI change.

## Decision

- Every run of the upstream sync and of the Cosmyx build sends one
  notification, success and dry runs included. n8n filters; the CI never
  does. The final `notify` job of each workflow runs on `always()` and picks
  the problem from the jobs' results (`sync.py outcome`,
  `build_plan.py outcome`). Two problems are added for runs without failure:
  `sync-done` and `build-done`. A sync run whose only failure is the guard on a
  changed copied file is left to the guard's own `guard-upstream-changed`
  notification.
- The payload becomes `cosmyx-ci-notify/2`, strictly additive: every field of
  version 1 is kept with the same meaning. Added: `outcome` (`success`,
  `failure`, `cancelled`), `context` (who, when, how long, which branch and
  its parent branch, and per workflow the build inputs and versions or the DEV
  and upstream shas), per-item `details` (failed step and log tail of a job;
  title, head, author, stacked parent and conflicted files of a pull request;
  upstream commits and changed line count of a guarded file), `artifacts` (the
  run's unexpired artifacts with browser and API download links, build
  notifications only), `release` (the draft release and its asset links,
  release builds) and `truncated`.
- Values come from what the producers already know (rebase conflicts, guard
  commits, job outputs) or are looked up on GitHub at send time with the job
  token, which needs `actions: read` and `pull-requests: read` on the jobs that
  notify. Draft release links come from the `publish` job, which already has
  `contents: write`, so the notify job never needs write access. An unknown
  value is null, never guessed, and a failed lookup adds a note to the run
  summary without failing the step.
- Bounds: lists are capped (20 entries), a log tail is the 30 lines before the
  job's last error mark, read from the end of the log (its last 512 KiB),
  without timestamps or colours, and the whole payload stays under 64 KiB,
  cut in a fixed order down to its strings. Anything cut sets
  `truncated: true`. The payload is always strict JSON: no NaN, no lone
  surrogate.
- A failed job is matched to its GitHub job through an explicit table of the
  workflows' job display names, checked against the workflows by a test, never
  by guessing from words. Any network or protocol error of a lookup, and any
  answer of the wrong shape, only leaves the affected values null.
- Security is unchanged: secrets reach the script through the environment
  only, the webhook credential travels in the `token` header, redirects are not
  followed with a token, and every string of the payload is masked again,
  before any length bound cuts it. Log
  tails are the only text taken from a run, as GitHub serves them with its own
  secret masking; file contents are never sent.

## Consequences

- n8n can report every sync and build, link the packages (a GitHub login is
  needed and the links expire with the artifact retention, 7 days in dev) and
  show the failed step without opening GitHub.
- More messages reach n8n: twice a day for the sync, once per build. Filtering
  is an n8n change.
- A receiver written for schema 1 keeps working, since no field changed.
- Removing schema 2 means reverting the payload to the version 1 fields and
  the `notify` jobs to `failure() || cancelled()`; the producers' extra
  outputs can stay.
