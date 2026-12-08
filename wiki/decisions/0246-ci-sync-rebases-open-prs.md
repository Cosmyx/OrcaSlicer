# 0246. The sync rebases the open pull requests onto DEV

## Status

Accepted.

## Context

Once `DEV` is regenerated (decision 0245), the commits a feature branch was
cut from no longer exist on `DEV`, so its pull request shows the old rename
and CI commits in its diff, and nobody learns about a conflict with upstream
until the branch is rebased by hand. `MIXED` used to give that warning; it is
gone.

## Decision

- After each regeneration, the `branches` job lists the open pull requests to
  `DEV` and rebases each one with
  `git rebase --rebase-merges --onto DEV DEV-previous`, in a scratch working
  tree with rerere off, so merge commits inside a branch are kept and no
  recorded resolution is ever reused.
- Left alone: branches listed in `dev-replay.json` (they are replayed, not
  rebased), branches of another repository (forks), branches that already
  contain `DEV`, and branches with no commit of their own after the rebase.
- Any stop of the rebase is a conflict, as is a branch that does not contain
  `DEV-previous` (it missed an earlier rebase): the branch is left untouched,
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
- `dry_run` rebases locally and reports, but pushes, comments and notifies
  nothing.

## Consequences

- Feature pull requests show only their own commits after every sync, and a
  conflict with upstream is known within twelve hours, without a build.
- Branch tips of the open pull requests are rewritten by the bot twice a day
  when upstream moves: authors fetch before pushing, or their push is refused
  and they rebase.
- Turning it off is a one-line change: `rebase_prs` set to `false` on
  `ci/cosmyx`.
