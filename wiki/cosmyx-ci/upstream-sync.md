# Cosmyx upstream sync

Workflow `.github/workflows/upstream-sync.yml` ("Cosmyx upstream sync"), at
23:00 and 11:00 UTC and on demand (`dry_run`, `force`). Script:
`scripts/cosmyx/ci/sync.py` with `sync_lib/`. Decisions: 0245 (regenerated
DEV), 0246 (rebase of the open pull requests), 0247 (guard).

## What DEV is

```text
upstream main tip
`-- rename commit      .github moved to .github_from_upstream, computed from the tree
    `-- replayed commits of each branch of .github/cosmyx/dev-replay.json, in order
```

The rename commit records the inputs:

```text
Cosmyx-Generated: rename
Cosmyx-Upstream: <upstream sha>
Cosmyx-Replay: ci/cosmyx=<sha>
```

Each replayed commit keeps author, author date, committer date and message,
gets the bot as committer and the trailer `Cosmyx-Replayed-From: <sha>`. The
same inputs always give the same DEV sha.

## Jobs

| Job | Does | Outputs |
|---|---|---|
| `detect` | compares the rename commit's trailers with the upstream tip and the replayed branch tips | `changed`, `upstream_sha`, `upstream_branch`, `dev_sha` (current tip), `replay` (`{branch: sha}`) |
| `regenerate` | builds DEV in a scratch repository, checks it, pushes it atomically: DEV with a lease, `DEV-previous` = old tip | `dev_sha`, `previous_sha`, `old_sha`, `pushed` |
| `branches` | rebases the open pull requests to DEV, stacks included (see below), only while `rebase_prs` is true | `rebased`, `conflicts` |
| `guard` | compares upstream's `.github` with the reviewed state ([guard](guard.md)); never holds DEV back | `copied_changed`, `other_changed` |
| `notify` | runs after every run (`always()`), dry runs included, and sends one notification chosen by `sync-outcome` | |

## The rename commit

A commit counts as a rename commit only when it carries the
`Cosmyx-Generated: rename` trailer **and**:

- it has one parent, an upstream commit: no `Cosmyx-*` trailer, and a tree
  with neither `.github_from_upstream` nor `.github/cosmyx/dev-replay.json`;
- its tree is exactly the computed rename of that parent (every path moved
  from `.github/` to `.github_from_upstream/`, nothing else);
- it is not a replayed commit (no `Cosmyx-Replayed-From`).

Any other commit carrying the trailer (a commit that documents it, say) is
replayed like any other commit. This refines contract 1.5, which skipped every
commit carrying the trailer. `detect` reads the same rule on DEV's first
parents.

## What a replayed branch may contain

The range of a branch runs from its merge base with upstream, cut after its
newest valid rename commit (after an upstream force-push the merge base drops
below it, and the abandoned upstream commits, merges included, are cut off).
In what is left:

- no merge commit;
- only paths under `.github/`, `scripts/cosmyx/ci/`, `wiki/cosmyx-ci/`, or
  the files `wiki/decisions/NNNN-<slug>.md` whose number `decisions` lists in
  the `.github/cosmyx/dev-replay.json` of a replayed branch tip;
- no path upstream has, compared without case;
- commits that apply in order on what the replay wrote before.

Anything else stops the run before any push: DEV stays as it was, the issue
`Cosmyx upstream sync: DEV regeneration failed` says why, and n8n gets
`sync-replay-failed`. A DEV without `.github/workflows/upstream-sync.yml` or
`.github/cosmyx/dev-replay.json` is refused with exit 3
(`sync-safety-refused`). The issue is closed by the next good run.

## How the pull requests are rebased

The job lists every open pull request whose base is DEV or the branch of
another listed pull request, from this repository and not replayed on DEV.
It does nothing until `DEV-previous` exists (only one regenerated DEV so far).

- **Old base**: read from the branch itself, never from `DEV-previous`: the
  newest DEV commit it contains that is not on the current DEV (a valid rename
  commit, or a replayed commit on top of one). The branch is rebased with
  `git rebase --rebase-merges --onto DEV <old base>`. A branch a failed run
  skipped is therefore rebased by the next run, whatever DEV it was on.
  `DEV-previous` is kept for rollback only.
- **Stacks**: the parent of a pull request is the open pull request whose old
  head is the nearest ancestor of its old head, read from git (not from the
  base GitHub shows). Parents are rebased first; a child is rebased with
  `--onto <parent new tip> <parent old tip>`. When the parent is in conflict,
  the child is left untouched and reported as `blocked by #<parent>`. A parent
  whose rebase is empty (its change is already upstream) is left alone and
  counts as absent: its children go onto DEV, or onto the nearest ancestor
  that still has commits of its own.
- **Determinism**: every rebase runs with the bot as committer and
  `--committer-date-is-author-date` (git 2.29 or later, merges included), so
  the same commits rebased onto the same DEV always get the same shas. A child
  rebased on its own (branched before its parent's last commit, or left behind
  by an interrupted run that already pushed the parent) rebuilds its copy of
  the parent's commits with the parent's new shas, and so stays stacked on it.
  A rerun pushes nothing for a branch already on DEV.
- **Manual rebase**: a branch that merges a DEV into itself (GitHub's
  "Update branch") or holds two different rename commits is never attempted.
  Its comment gives the exact command,
  `git rebase --rebase-merges --onto origin/DEV <old base> <branch>`, and says
  never to use "Update branch" on these pull requests.

Conflicts, blocked children and manual rebases are each reported the same way:
one comment on the pull request (updated, not repeated), the issue
`Cosmyx upstream sync: pull requests in rebase conflict`, and n8n gets
`prs-in-conflict`.

## Notifications

Every run is notified, success and dry runs included; n8n filters
(decision 0253). The `notify` job runs `sync-outcome` (`sync.py outcome`) on
`toJSON(needs)`: a failed or cancelled job sends the regeneration's own
problem (`sync-replay-failed` or `sync-safety-refused`) when it has one, else
`sync-replay-failed`, with the failed jobs as items and the result of every
job in the summary; a run without failure sends `sync-done` with what DEV
became (`dev_changed`, old and new DEV sha, upstream sha, rebased pull
requests, the guard's other changes). A guard failure on a changed copied
file is notified by the guard itself (`guard-upstream-changed`); pull requests
in conflict are notified by the `branches` job (`prs-in-conflict`). Fields:
[notify](notify.md).

## When something goes wrong

- **Replay refused**: fix the commit on the replayed branch (rebase it onto its
  upstream base without merges, move the path), then start the sync by hand.
- **Lease refused**: DEV was pushed during the run; start the sync again.
- **Pull request in conflict**: the branch is untouched; its comment lists the
  files and the exact command (`git rebase --rebase-merges --onto origin/DEV
  <old base> <branch>`, or onto the parent branch for a stacked one); resolve,
  then `git push --force-with-lease`.
- **Roll back DEV**: `DEV-previous` is the tip before the last regeneration.

## Running it by hand

```sh
just -f scripts/cosmyx/ci/justfile sync-detect --origin <path or URL>
just -f scripts/cosmyx/ci/justfile sync-regenerate --origin <path or URL> --dry-run --keep-local refs/cosmyx/new-dev
just -f scripts/cosmyx/ci/justfile sync-branches --dry-run --repo <owner/name>
```

`--keep-local REF` stores the computed DEV in the repository the command runs
from. `--work-dir DIR` reuses a scratch repository, so upstream is fetched once.
Without `--origin` the scripts use `GITHUB_REPOSITORY` and the
`UPSTREAM_SYNC_TOKEN` secret, sent as an HTTP header scoped to the fork, never
on a command line.

Exit codes: 0 done or nothing to do, 1 refused or failed, 2 usage error,
3 safety refusal.
