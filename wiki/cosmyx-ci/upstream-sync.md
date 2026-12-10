# Cosmyx upstream sync

Workflow `.github/workflows/upstream-sync.yml` ("Cosmyx upstream sync"), at
23:00 and 11:00 UTC and on demand (`dry_run`, `force`). Script:
`scripts/cosmyx/ci/sync.py` with `sync_lib/`. Decisions: 0245 (regenerated
branches), 0254 (sync targets, tag-pinned DEV, report only, no issue), 0247
(guard).

## The targets

`.github/cosmyx/sync-targets.json` lists the branches the sync regenerates:

```json
{
  "schema": 1,
  "targets": [
    {"branch": "Upstream", "upstream_ref": "main", "replay": ["ci/cosmyx"], "previous": "Upstream-previous"},
    {"branch": "DEV", "upstream_ref": "v2.5.3", "replay": ["ci/cosmyx-2.5.3"], "previous": "DEV-previous"}
  ],
  "decisions": ["0243", "..."]
}
```

- `branch`: the branch regenerated and force-pushed.
- `upstream_ref`: a branch (`main`) or a tag (`v2.5.3`) of upstream. A name
  that is both is refused; an annotated tag is read as its commit.
- `replay`: the branches replayed on it, in order. `ci/cosmyx` targets upstream
  `main`; `ci/cosmyx-2.5.3` is its twin, adjusted to the build scripts of the
  tag.
- `previous`: the branch that keeps the target's old tip, for rollback.
- `decisions`: the `wiki/decisions` files a replayed commit may touch. Each
  replayed branch carries its own copy of the file; the numbers listed by the
  copies at the replayed tips are allowed.

Every other key is refused (exit 2); `rebase_prs` is gone. DEV is the default
branch and runs the cron, so DEV's copy of the file is the one read.

## What a target is

```text
upstream reference (main tip, or the commit of the pinned tag)
`-- rename commit      .github moved to .github_from_upstream, computed from the tree
    `-- replayed commits of each branch of the target's replay, in order
```

The rename commit records the inputs:

```text
Cosmyx-Generated: rename
Cosmyx-Upstream: <upstream sha>
Cosmyx-Replay: ci/cosmyx=<sha>
```

Each replayed commit keeps author, author date, committer date and message,
gets the bot as committer and the trailer `Cosmyx-Replayed-From: <sha>`. The
same inputs always give the same sha.

A target moves only when its upstream reference or a replayed branch moved.
`Upstream` therefore follows upstream `main`; `DEV`, pinned to a tag, only
moves when `ci/cosmyx-2.5.3` moves or when a pull request changes the tag in
the targets file (with the twin CI branch adjusted to it).

## Twin CI branches

A target pinned to a tag replays a twin of `ci/cosmyx`, named after the tag
(`ci/cosmyx-2.5.3` for `v2.5.3`): the name of the branch another target
replays, followed by the tag without its `v`. That name is how the tools find
a twin's source. The twin is shaped like `ci/cosmyx`, on the tag instead of
upstream `main`:

```text
upstream tag commit
`-- rename commit      computed by sync_lib/regenerate.py, Cosmyx-Replay: none
    `-- the CI commits of ci/cosmyx, replayed by the sync's own code
        |               (each carries Cosmyx-Replayed-From: <ci/cosmyx sha>)
        `-- adaptation commits to the tag's build scripts
                        (each carries Cosmyx-Twin-Adaptation: <twin branch>)
```

- Same paths and collision rule as `ci/cosmyx`: only `.github/`,
  `scripts/cosmyx/ci/`, `wiki/cosmyx-ci/` and the listed decisions.
- Its own `upstream-github.json`, pinned to the tag: `reviewed_commit` is the
  tag's commit, `upstream.branch` the tag name, and the blobs are the tag's.
  The guard of the pinned target therefore stays green until the pin moves.
- Its copies of upstream files follow the tag, not `main`. The differences
  of a twin and what it does about each are listed on the twin itself, in
  `wiki/cosmyx-ci/twin-<version>.md`.
- Every commit on a twin after its rename commit is either replayed from
  `ci/cosmyx` or an adaptation that ends with the trailer
  `Cosmyx-Twin-Adaptation: <twin branch>`. The trailer is how a rebuild finds
  the adaptations again; a commit with neither is refused.

A CI change lands on `ci/cosmyx` first. The twin then follows by a rebuild,
never by hand-picked commits:

```sh
just -f scripts/cosmyx/ci/justfile twin-rebuild ci/cosmyx-2.5.3
```

`twin-rebuild` (`twin.py rebuild`) works on the local branches: it reads the
tag from `.github/cosmyx/sync-targets.json`, needs the tag in the local
repository (`git fetch <upstream> tag v2.5.3`), computes the rename commit,
replays every CI commit of `ci/cosmyx` with the sync's own replay code,
re-applies the twin's adaptations on top by a three-way merge, checks that
the sync can build the target from the result, and moves the local twin branch
(a worktree holding it must be clean; it is moved with `git reset --keep`).
The old tip stays in the reflog. It never pushes. Rebuilding an up-to-date
twin gives the same commits.

A rebuild replays the new CI commits under the adaptations, so the rebuilt
twin is never a fast-forward of the old one, and every GitHub merge method
breaks it: a merge commit or a squash commit is refused by the next rebuild,
and a rebase-merge applies the adaptations twice. The rebuilt twin is
therefore reviewed in a pull request that is used for review only, and a
human lands the reviewed tip with a lease on the old tip, then closes the pull
request without merging it:

```sh
git push --force-with-lease=ci/cosmyx-2.5.3:<old tip> origin <rebuilt tip>:ci/cosmyx-2.5.3
```

The rebuild prints this command with both tips filled in. `--into BRANCH`
writes elsewhere, `--dry-run` changes no branch, `--source-ref`, `--twin-ref`
and `--upstream` take other commits.

When an adaptation no longer applies, the rebuild stops (exit 1): the commits
rebuilt so far are on the local branch `twin-rebuild/<twin>`, the twin is
unchanged, and the message names the files and the `git cherry-pick` commands
that finish the job. Keep the trailer when resolving.

To add an adaptation, commit it on the twin with the trailer in its message.
To move the pin to a newer tag, create the new twin from the new tag's rename
commit, rebuild it, adapt it, and change the targets file in the same pull
request.

The sync notices a twin that lags: on every run, the `twin` step of a target
that replays a twin lists the CI commits of its source the twin has not
replayed (by their `Cosmyx-Replayed-From` trailers) and sends `twin-behind`
(outcome `success`, one `commit` item each, the rebuild command in the
summary). n8n deduplicates. A twin the step cannot compare (missing on the
fork, a merge commit or a commit with neither trailer on it, a fetch error)
fails the step: the target's `outcome` notification then sends `twin-behind`
with outcome `failure` and the reason in its summary. The step never holds the
other steps back.

## The workflow

Job `targets` ("Read the sync targets") lists the targets; job `sync` runs once
per target (matrix, `Sync <target>`, `fail-fast: false`), with these steps in
order:

| Step id | Does | Outputs |
|---|---|---|
| `detect` | compares the rename commit's trailers with the upstream reference and the replayed branch tips | `changed`, `target`, `upstream_sha`, `upstream_ref`, `upstream_kind` (`branch` or `tag`), `dev_sha` (current tip), `replay` (`{branch: sha}`), `ci_branch` and `ci_sha` (the last replayed branch) |
| `regenerate` | when `changed`: builds the target in a scratch repository, checks it, pushes it atomically: the target with a lease, its previous branch = old tip | `dev_sha`, `previous_sha`, `old_sha`, `pushed`, `upstream_ref` and `upstream_sha` (the reference and commit built on), `ci_branch` and `ci_sha` (the last replayed branch built), `config` (with `--built-config PATH`: the targets file built with, written to PATH) |
| `branches` | every run, unless the regeneration failed: tests the open pull requests to the target (see below); never pushes | `clean`, `conflicts` |
| `releases` | for a target pinned to a release tag: reports a newer stable upstream release (`--dry-run` changes nothing; `--upstream-ref` gives the reference built on in this run) | `new_release` |
| `twin` | for a target that replays a twin CI branch: lists the CI commits of its source the twin has not replayed (see above); fails when the twin cannot be compared | `behind`, `notify_items`, `notify_summary` |
| `guard` | compares the target's upstream `.github` with the state file of `ci_branch` ([guard](guard.md)); never holds the target back | `copied_changed`, `other_changed` |
| `outcome` | runs always, dry runs included, and picks the target's notification | |

A broken targets file fails the `targets` job, which then notifies
`sync-replay-failed` itself, since no target job runs.

## The rename commit

A commit counts as a rename commit only when it carries the
`Cosmyx-Generated: rename` trailer **and**:

- it has one parent, an upstream commit: no `Cosmyx-*` trailer, and a tree
  with neither `.github_from_upstream` nor a sync configuration
  (`.github/cosmyx/sync-targets.json`, or the former
  `.github/cosmyx/dev-replay.json`);
- its tree is exactly the computed rename of that parent (every path moved
  from `.github/` to `.github_from_upstream/`, nothing else);
- it is not a replayed commit (no `Cosmyx-Replayed-From`).

Any other commit carrying the trailer (a commit that documents it, say) is
replayed like any other commit. `detect` reads the same rule on the target's
first parents.

## What a replayed branch may contain

The range of a branch runs from its merge base with the upstream commit, cut
after its newest valid rename commit (after an upstream force-push the merge
base drops below it, and the abandoned upstream commits, merges included, are
cut off). In what is left:

- no merge commit;
- only paths under `.github/`, `scripts/cosmyx/ci/`, `wiki/cosmyx-ci/`, or
  the files `wiki/decisions/NNNN-<slug>.md` whose number `decisions` lists in
  the `.github/cosmyx/sync-targets.json` of a replayed branch tip;
- no path upstream has, compared without case;
- commits that apply in order on what the replay wrote before.

Anything else stops the target before any push: it stays as it was and the
notification `sync-replay-failed` says why. A computed tip without
`.github/workflows/upstream-sync.yml` or `.github/cosmyx/sync-targets.json` is
refused with exit 3 (`sync-safety-refused`): both targets carry the full CI.
The running targets file (DEV's) may be older than the one the replayed
branches carry. When the built tip's targets file names another replay or
another `upstream_ref` for the target, the target is built again from it, so
the pushed tip always sits on the reference its own file names. A file that
still changes after three builds stops the target (`sync-replay-failed`).
Once the push succeeded, the outputs that name what was pushed are written
at once; a later failure (the built targets file, the summary) is reported
as `sync-replay-failed` with a summary that names the pushed tip.

When the regeneration ran, it is the single source of truth for the rest of
the run: every later step reads its outputs (upstream reference and commit,
CI branch and commit, the targets file built with) and falls back to
`detect`'s only when the regeneration was skipped. The pull request test, the
release check, the guard and every notification therefore follow the
reference the target was actually built on, not the older one of the running
targets file.

## How the pull requests are tested

The sync never rewrites a pull request branch (decision 0254). On every run
whose regeneration did not fail, the `branches` step lists every open pull
request whose base is the target or the branch of another listed pull request,
from this repository and not a replayed branch of any target. It does nothing until the target's
previous branch exists. Each one is rebased in a scratch repository, and the
result is thrown away:

- **Old base**: read from the branch itself: the newest commit of a computed
  target it contains that is not on the current tip (a valid rename commit, or
  a replayed commit on top of one). The test is
  `git rebase --rebase-merges --onto <target> <old base>`.
- **Stacks**: the parent of a pull request is the open pull request whose old
  head is the nearest ancestor of its old head, read from git. Parents are
  tested first; a child is tested with `--onto <parent new tip> <parent old
  tip>`. When the parent conflicts, the child is reported as
  `blocked by #<parent>`. A parent whose rebase is empty (its change is already
  upstream) counts as absent: its children go onto the target, or onto the
  nearest ancestor that still has commits of its own.
- **Determinism**: every test rebase runs with the bot as committer and
  `--committer-date-is-author-date`, so the same commits rebased onto the same
  tip always get the same shas, and a child shares its parent's rebased
  commits.
- **Manual rebase**: a branch that merges the target into itself (GitHub's
  "Update branch") or holds two different rename commits is never tested; it
  is reported with the command to rebase it by hand.

A pull request that would conflict gets one comment (marker
`<!-- cosmyx-ci:rebase-conflict -->`), updated in place on every run so it
never piles up, with the files in conflict and the exact command:
`git rebase --rebase-merges --onto origin/<target> <old base> <branch>`, or
onto the parent branch for a stacked one, after the parent is rebased and
pushed. Only a conflict creates the comment, and it is never stale: the
`branches` step runs on every run, also when the target did not move, and
every other pull request that already has the comment gets it updated to its
state: rebases cleanly, up to date with the target (already on it, or nothing
of its own left), or not tested and why. The step summary and the
`prs-in-conflict` notification carry the same command per pull request
(`rebase_command`); the notification repeats on every run while the conflict
lasts, and n8n deduplicates. A dry run comments nothing.

## A newer upstream release

A target pinned to a release tag (`vX.Y.Z`) never moves on its own. The
`releases` step lists the upstream releases; when a stable one (neither draft
nor prerelease, plain `vX.Y.Z` tag) is newer than the pinned tag, the run sends
`upstream-release-available` (outcome `success`) with the release as an item:
tag, link, name and publish date. Nothing is recorded in the repository: the
notification repeats on every run while the newer release exists, and n8n
deduplicates on the target and the tag. A target that follows a branch is not
checked. A failure to list the releases is a warning; the next run checks
again.

To move DEV, open a pull request that changes its `upstream_ref` in
`.github/cosmyx/sync-targets.json`, together with the twin CI branch adjusted
to the new tag. The sync that follows the merge builds DEV on the new tag in
the same run: the running copy of the file still names the old tag, but the
replayed branch's copy wins (see above).

## Notifications

Every target of every run is notified, success and dry runs included; n8n
filters (decision 0253). The `outcome` step runs `sync-outcome`
(`sync.py outcome`) on `toJSON(steps)`: a failed or cancelled step sends the
problem the first failed step names (the regeneration's `sync-replay-failed`
or `sync-safety-refused`, the twin check's `twin-behind`), else
`sync-replay-failed`, with the target's job
(`Sync <target>`) as item and the result of every step in the summary; a run
without failure sends `sync-done` with what the target became (`dev_changed`,
old and new tip, upstream sha, the guard's other changes). The context names
the `target` and its `upstream_ref`. A guard failure on a changed copied file
is notified by the guard step (`guard-upstream-changed`); pull requests in
conflict by the `branches` step (`prs-in-conflict`); a newer release by the
`releases` step (`upstream-release-available`); a twin behind its source by the
`twin` step (`twin-behind`). Fields: [notify](notify.md).

The CI opens no GitHub issue (decision 0254): the notification and the run
summary are the report.

## When something goes wrong

- **Replay refused**: fix the commit on the replayed branch (rebase it onto its
  upstream base without merges, move the path), then start the sync by hand.
- **Lease refused**: the target was pushed during the run; start the sync again.
- **Pull request in conflict**: the branch is untouched; its comment and the
  notification give the files and the exact command; resolve, then
  `git push --force-with-lease`.
- **Roll back a target**: its previous branch (`DEV-previous`,
  `Upstream-previous`) is the tip before the last regeneration.

## Running it by hand

```sh
just -f scripts/cosmyx/ci/justfile sync-targets
just -f scripts/cosmyx/ci/justfile sync-detect --target DEV --origin <path or URL>
just -f scripts/cosmyx/ci/justfile sync-regenerate --target DEV --origin <path or URL> --dry-run --keep-local refs/cosmyx/new-dev
just -f scripts/cosmyx/ci/justfile sync-branches --target DEV --dry-run --repo <owner/name>
just -f scripts/cosmyx/ci/justfile sync-releases --target DEV
just -f scripts/cosmyx/ci/justfile sync-twin --target DEV --origin <path or URL>
just -f scripts/cosmyx/ci/justfile twin-rebuild ci/cosmyx-2.5.3 --dry-run
```

`--config PATH` reads another targets file. `--keep-local REF` stores the
computed tip in the repository the command runs from. `--work-dir DIR` reuses a
scratch repository, so upstream is fetched once. Without `--origin` the
scripts use `GITHUB_REPOSITORY` and the `UPSTREAM_SYNC_TOKEN` secret, sent as
an HTTP header scoped to the fork, never on a command line.

Exit codes: 0 done or nothing to do, 1 refused or failed, 2 usage error,
3 safety refusal.
