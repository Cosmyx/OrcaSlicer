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
| `detect` | compares the rename commit's trailers with the upstream tip and the replayed branch tips | `changed`, `upstream_sha`, `replay` (`{branch: sha}`) |
| `regenerate` | builds DEV in a scratch repository, checks it, pushes it atomically: DEV with a lease, `DEV-previous` = old tip | `dev_sha`, `previous_sha` |
| `branches` | rebases the open pull requests to DEV (`--rebase-merges --onto DEV DEV-previous`), only while `rebase_prs` is true | `rebased`, `conflicts` |
| `guard` | compares upstream's `.github` with the reviewed state ([guard](guard.md)); never holds DEV back | `copied_changed`, `other_changed` |

## What a replayed branch may contain

Only commits, oldest first, from the branch's merge base with upstream (after
its newest rename commit), with:

- no merge commit;
- only paths under `.github/`, `scripts/cosmyx/ci/`, `wiki/cosmyx-ci/` or
  `wiki/decisions/0243`-`0252`;
- no path upstream has, compared without case;
- commits that apply in order on what the replay wrote before.

Anything else stops the run before any push: DEV stays as it was, the issue
`Cosmyx upstream sync: DEV regeneration failed` says why, and n8n gets
`sync-replay-failed`. A DEV without `.github/workflows/upstream-sync.yml` or
`.github/cosmyx/dev-replay.json` is refused with exit 3
(`sync-safety-refused`). The issue is closed by the next good run.

## When something goes wrong

- **Replay refused**: fix the commit on the replayed branch (rebase it onto its
  upstream base without merges, move the path), then start the sync by hand.
- **Lease refused**: DEV was pushed during the run; start the sync again.
- **Pull request in conflict**: the branch is untouched; its comment lists the
  files. On the branch run `git rebase --rebase-merges --onto DEV DEV-previous`,
  resolve, then `git push --force-with-lease`.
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
