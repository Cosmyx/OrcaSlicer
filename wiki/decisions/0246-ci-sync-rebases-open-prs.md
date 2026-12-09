# 0246. The sync rebases the open pull requests onto DEV

## Status

Superseded by decision 0254: the sync never rewrites a pull request
branch, it only reports the ones that would conflict. Amended by decision
0253 before that: a dry run is notified too.

## Context

Once `DEV` is regenerated (decision 0245), the commits a feature branch was
cut from no longer exist on `DEV`, so its pull request shows the old rename
and CI commits in its diff, and nobody learns about a conflict with upstream
until the branch is rebased by hand. `MIXED` used to give that warning; it is
gone.

## Decision

- After each regeneration, the `branches` job lists the open pull requests
  whose base is `DEV` or the branch of another listed pull request, and
  rebases each one with `--rebase-merges` in a scratch working tree with
  rerere off, so merge commits inside a branch are kept and no recorded
  resolution is ever reused.
- The old base of a branch is read from its own history: the newest DEV commit
  it contains that is not on the current `DEV` (a valid rename commit, or a
  replayed commit on top of one). The rebase is
  `git rebase --rebase-merges --onto DEV <old base>`, so a branch skipped by a
  failed run is rebased by the next one. `DEV-previous` is kept for rollback
  only; the job does nothing until it exists.
- Stacked pull requests are read from git: the parent of a pull request is the
  open pull request whose old head is the nearest ancestor of its old head.
  Parents are rebased first, and a child with
  `--onto <parent new tip> <parent old tip>`. A child whose parent is in
  conflict is left untouched and reported as blocked by its parent.
- A branch that merges a `DEV` into itself (GitHub's "Update branch") or holds
  two different rename commits is never attempted: it is reported as needing a
  manual rebase, with the exact command, and its comment says never to use
  "Update branch" on these pull requests.
- Left alone: branches listed in `dev-replay.json` (they are replayed, not
  rebased), branches of another repository (forks), branches that already
  contain `DEV`, and branches with no commit of their own after the rebase.
- Any stop of the rebase is a conflict, as is a branch based on no regenerated
  `DEV`: the branch is left untouched,
  the pull request gets one comment (updated, never repeated, marker
  `<!-- cosmyx-ci:rebase-conflict -->`) with the files and the command to run,
  one issue `Cosmyx upstream sync: pull requests in rebase conflict` lists
  them all, and the `prs-in-conflict` notification is sent. The issue is closed
  by the next run without conflict. A conflict does not fail the run.
- A clean rebase is pushed with a lease on the tip that was rebased, so a push
  made meanwhile by the author wins; that branch is rebased on the next run.
- The job only acts while `rebase_prs` is `true` in `DEV`'s
  `dev-replay.json`; while it is `false` it writes `Skipped: rebase_prs is
  false` and changes nothing. It starts `false`, so `DEV` can be regenerated
  and validated before the feature branches are migrated.
- `dry_run` rebases locally and reports, but pushes and comments nothing.
  It still notifies, marked `dry_run` (decision 0253).

## Consequences

- Feature pull requests show only their own commits after every sync, and a
  conflict with upstream is known within twelve hours, without a build.
- Branch tips of the open pull requests are rewritten by the bot twice a day
  when upstream moves: authors fetch before pushing, or their push is refused
  and they rebase.
- Turning it off is a one-line change: `rebase_prs` set to `false` on
  `ci/cosmyx`.
