# Integration check

The "Cosmyx integration" workflow (`.github/workflows/integration.yml`,
decision 0255) prepares an integration branch and tells, before anyone merges
anything, which open pull requests to DEV merge cleanly and which conflict.
It never merges a pull request and pushes nothing but the integration branch.

## Running it

Actions tab, "Cosmyx integration", Run workflow. Only the logins listed in the
`RELEASE_PUBLISHER` repository variable may run it (the release gate,
`release-publisher`, is its first step that acts).

| Input | Default | Meaning |
|---|---|---|
| `version` | empty | the branch is `integration/<version>`; empty: the CosmoSlice version of the DEV tip, computed by `build-plan display-version --mode dev` on a checkout of DEV, as a dev build computes it |
| `dry_run` | `true` | push nothing, not even the integration branch; the merge test and the report are the same |

Locally, against any clone URL or path:

```sh
just -f scripts/cosmyx/ci/justfile integration-check --version 2.5.3-1 --dry-run \
  --origin <url or path> --repo <owner/name>
```

`--order-file <path>` reads the integration list from a file, `--order-ref
<branch>` from another branch, `--base <branch>` tests another base than
DEV, `--dev-sha <sha>` stops when the base is no longer at that commit.

## What a run does

1. Reads the DEV tip, and the version when none is given.
2. Integration branch `integration/<version>`:
   - absent: created at the DEV tip;
   - behind DEV (every commit of it is in DEV): moved to the DEV tip;
   - at the DEV tip: left as it is;
   - holding commits DEV does not have: never moved, reported (a warning in
     the summary and the notification). DEV is regenerated, so a branch made
     from an older DEV is always in this case: use a new version, or delete
     the branch by hand.

   The push is atomic and leased on the tip read at the start (an absent
   branch must still be absent), with `UPSTREAM_SYNC_TOKEN`. A dry run skips
   it. If DEV moved between the version and the check, the run stops.
3. Lists the open pull requests whose base is DEV and fetches each head from
   `refs/pull/<n>/head` (fork pull requests included). One that cannot be
   fetched is listed as not tested.
4. Merges each one alone onto DEV with `git merge-tree`, in memory, in a
   scratch repository.
5. Merges them all cumulatively: in the order of the integration list
   (`scripts/cosmyx/integrate/branches.json`, read from the DEV tip, else from
   `ci/cosmyx-integrate`; a row matches by `pr` number, else by branch
   `name`), then the pull requests it does not list, by number. A pull
   request that conflicts is skipped; the next ones go on from the last clean
   state. Without a readable list, every pull request goes by number and the
   summary says why.
6. Reports, then notifies.

A pull request is stacked on another when the other's head is its nearest
ancestor among the open pull request heads (the sync's rule,
`sync_lib.branches.find_parents`).

## The report

The run summary has:

- the DEV tip, what happened to the integration branch, and where the order
  came from;
- **Merge directly without conflict**: the pull requests clean alone and in
  the cumulative order;
- **Conflicts**: per pull request, its title, branch, conflicting files and
  either "conflicts alone with DEV" or "merges alone, conflicts only after
  #a, #b" (the earlier pull requests whose own changes touch a path git
  names in the conflict, the old path of a renamed file included, else every
  one merged before it), and "stacked on #n" when it is;
- **Not tested**: the pull requests whose head could not be fetched.

The notification is `integration-report` ([notify.md](notify.md)), outcome
`success`, one `pr` item per open pull request to DEV with the details
`head`, `parent_pr`, `mergeable`, `conflict_files` and `conflicts_with` (`[]`
when it conflicts with DEV itself); an untested one has `mergeable: null` and
its `reason`. The title and author are looked up. Every pull request keeps its
item: when the items would take more than half the notification, the conflict
file lists are cut, ending with a `+N more` marker, until they fit. The items
and summary reach the notify action as files (`items-file`, `summary-file`). The context
gives `dry_run`, `version`, `dev_sha`, `target` (the integration branch) and
`parent_branch` (DEV).

A conflict never fails the run. The run fails, after writing its report, when
the push of the integration branch is refused (the branch moved during the
run), and before it on a git or GitHub error, a refused publisher or an
invalid version; the notification then has outcome `failure`.
