# 0245. DEV regenerated from upstream and a replay list

## Status

Accepted. Amended by decision 0254: the regenerated branches and their
upstream references are listed in `.github/cosmyx/sync-targets.json`
(`Upstream` from `main`, `DEV` from a release tag), and no issue is opened.

## Context

`DEV` used to be a branch upstream was merged into, with a `MIXED` branch
rebuilt every two hours as an early warning. Merges piled up, the history was
hard to read, and every upstream change to `.github` arrived on the fork as
live workflows. Decision 0243 moves upstream's `.github` aside with a computed
rename commit and keeps the Cosmyx CI on its own branch, `ci/cosmyx`, whose
commits only add paths upstream does not have.

## Decision

- `DEV` is rebuilt from scratch by the Cosmyx upstream sync at 23:00 and
  11:00 UTC (and on demand): upstream `main`, then the rename commit, then the
  commits of each branch of `.github/cosmyx/dev-replay.json`, in order.
- The rename commit records what `DEV` was built from
  (`Cosmyx-Upstream`, one `Cosmyx-Replay: <branch>=<sha>` per entry). `detect`
  compares those trailers with the current tips: nothing moved, nothing done.
- The replay is computed with plumbing in a scratch repository, never with a
  merge: each replayed commit's changes are written into the tree through a
  private index. Its author, author date, committer date and message are kept,
  the committer becomes the bot, and `Cosmyx-Replayed-From: <sha>` is added. The
  rename commit takes the upstream commit's date. So the same inputs always
  give the same `DEV` sha, and a forced run with nothing new pushes nothing.
- A branch's replay range is `merge-base(branch, upstream)..branch`, starting
  after its newest rename commit, so an upstream force-push or a branch cut
  from an older `DEV` still replays only the branch's own commits.
- The replay is refused (exit 1, `DEV` untouched, issue opened) when the range
  holds a merge commit, when a commit touches a path outside `.github/`,
  `scripts/cosmyx/ci/`, `wiki/cosmyx-ci/` and `wiki/decisions/0243`-`0252`,
  when it touches a path upstream has (compared without case, so a case-only
  difference cannot collide on macOS or Windows), or when it does not apply in
  order.
- Safety: a `DEV` without `.github/workflows/upstream-sync.yml` or
  `.github/cosmyx/dev-replay.json` is never pushed (exit 3), since the next
  sync could not run. When the built `DEV` lists other branches than the list
  used, it is built once more from its own list.
- The push is atomic: `DEV` with `--force-with-lease` on the tip read at the
  start, and `DEV-previous` set to that old tip. A push to `DEV` made during
  the run wins; the sync fails and is run again.
- The push token (`UPSTREAM_SYNC_TOKEN`) reaches git as an HTTP header in the
  environment, scoped to the fork's URL: never on a command line, never sent
  to upstream.

## Consequences

- `DEV` always reads as upstream plus a few commits; there is no merge commit
  to review and no `MIXED` or `Orca-Upstream` branch.
- `DEV` history is rewritten on each sync where something moved; the open pull
  requests follow through decision 0246.
- Adding a branch to the replay means adding it to `dev-replay.json` on
  `ci/cosmyx`; a branch that breaks the path rules stops the sync and is
  reported, `DEV` stays as it was.
- Going back to a merged `DEV` means removing `upstream-sync.yml` and
  `scripts/cosmyx/ci/sync.py` with `sync_lib/`, then merging upstream by hand.
