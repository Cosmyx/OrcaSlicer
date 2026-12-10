# 0254. Sync targets: an Upstream branch and a DEV pinned to a release tag, report only

## Status

Accepted. Amends decision 0244 (the CI opens no issue, the notification is
the report), decision 0245 (what is regenerated and from which upstream
reference), decision 0247 (the guard opens no issue) and decision 0253 (the
context names the target, new problems `upstream-release-available` and
`twin-behind`).
Supersedes decision 0246: the sync never rewrites a pull request branch.

## Context

DEV followed upstream `main`: every upstream commit could break the build of
every feature branch at once, twice a day, while the work in progress is based
on a released OrcaSlicer (the base of V8). Rebasing the pull requests
automatically rewrote branches their authors were working on, and the summary
issues duplicated what the notification already carries: the n8n notification
is the one channel people read.

## Decision

- The sync regenerates the branches listed in `.github/cosmyx/sync-targets.json`
  (`schema`, `targets`, `decisions`). A target is `{branch, upstream_ref,
  replay, previous}`: its upstream reference (a branch such as `main` or a tag
  such as `v2.5.3`, resolved on upstream; a name that is both is refused), the
  branches replayed on it, in order, and the branch that keeps its old tip.
  The file replaces `.github/cosmyx/dev-replay.json`; `rebase_prs` is gone.
- Two targets: `Upstream` = upstream `main` + rename + `ci/cosmyx`, previous
  tip on `Upstream-previous`; `DEV` = upstream tag `v2.5.3` + rename + the twin
  CI branch `ci/cosmyx-2.5.3` (the CI adjusted to the build scripts of that
  tag), previous tip on `DEV-previous`. Both carry the full CI, so the safety
  refusal (no `upstream-sync.yml` or no targets file in the computed tip) holds
  for every target. DEV is the default branch and runs the cron: its copy of
  the targets file is the one read.
- A target moves only when its upstream reference or a replayed branch moved.
  A tag never moves, so DEV only moves through a reviewed change: a commit on
  `ci/cosmyx-2.5.3`, or a pull request that changes the pinned tag in the
  targets file together with the twin CI branch adjusted to the new tag.
- DEV never follows a new OrcaSlicer release on its own. On every run where
  upstream has a stable release (neither draft nor prerelease, tag
  `vX.Y.Z`) newer than the pinned tag, the run sends
  `upstream-release-available` (outcome `success`, the release as an item with
  its tag, link, name and publish date). No marker is kept in the repository:
  the notification repeats while the newer release exists, and n8n
  deduplicates on the target and the tag.
- A twin CI branch is named after its source and the tag (`ci/cosmyx` +
  `v2.5.3` = `ci/cosmyx-2.5.3`) and holds, after the tag's rename commit, the
  CI commits of its source replayed by the sync's own code
  (`Cosmyx-Replayed-From`), then its adaptation commits, each marked
  `Cosmyx-Twin-Adaptation: <twin>`; nothing else. It follows its source by a
  local rebuild (`twin-rebuild`: replay, then re-apply the marked adaptations,
  stop on a conflict, never push), never by hand-picked commits. The rebuilt
  twin is not a fast-forward of the old one, so it is reviewed in a pull
  request used for review only: a human lands the reviewed tip with
  `git push --force-with-lease` on the old tip and closes the pull request,
  which is never merged (a merge, squash or rebase-merge would leave a twin
  the next rebuild refuses or adaptations applied twice). On every run, the
  target that replays a twin sends `twin-behind` (outcome `success`, the
  missing commits as items) while the twin has not replayed every CI commit of
  its source; n8n deduplicates. A twin that cannot be compared (a merge or a
  commit with neither trailer on it, a fetch error) fails the twin check, and
  the target's notification sends `twin-behind` with outcome `failure`.
- The `decisions` list stays per replayed branch: each replayed tip's copy of
  the file names the decision files its commits may touch.
- The workflow runs one matrix job per target (`Sync <target>`), steps in
  order: detect, regenerate, pull request test, release check, twin check,
  guard, outcome.
  Each target sends its own notification; the context names the `target` and
  its `upstream_ref`. The guard of a target reads the state file of the CI
  branch it replays last against that target's upstream commit.
- Pull requests are never rewritten. After a regeneration the sync rebases
  each open pull request to the target in a scratch repository (stacks
  included, as decision 0246 described) and throws the result away. A pull
  request that would conflict gets one comment, updated in place on every run
  (marker `<!-- cosmyx-ci:rebase-conflict -->`), with the files and the exact
  command to rebase it by hand; a pull request that rebases cleanly again only
  gets that existing comment updated. The notification `prs-in-conflict`
  carries the same command per pull request.
- The CI opens no GitHub issue: not for a failed regeneration, not for pull
  requests in conflict, not for the guard. The notification, with the run
  summary, is the report; everything an issue carried is in its items (the
  guard's change, copies, upstream commits, diff size and comparison link per
  file; the rebase command per pull request). The workflow needs no
  `issues: write`.

## Consequences

- Feature branches build on a stable base, and moving that base is a reviewed
  pull request, not a cron.
- `ci/cosmyx` and `ci/cosmyx-2.5.3` are two branches to keep in step: a CI
  change lands on both, adjusted where the build scripts of the two bases
  differ.
- Authors rebase their own branches with the command the comment gives; a
  stacked pull request is rebased after its parent.
- Changing the replay rules needs one manual regeneration: the code that runs
  is the one on DEV.
- Going back to one target is a change of the targets file; going back to
  automatic pull request rebases means restoring the push in
  `sync_lib/branches.py` and decision 0246.
