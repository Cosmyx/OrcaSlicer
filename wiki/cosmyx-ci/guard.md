# Upstream `.github` guard

Some Cosmyx CI files are copies of upstream files: the build workflows, the
apt action and the Windows signing script. When upstream changes one of them,
our copy may need the same change. The guard says so, without ever holding a
sync target back (decision 0247). It opens no GitHub issue: the notification
and the run summary carry its report (decision 0254).

## Reviewed state

`.github/cosmyx/upstream-github.json` records what we last reviewed:

- `reviewed_commit` and `reviewed_tree`: the upstream commit, and its
  `.github` tree, last reviewed as a whole;
- `files`: for each upstream file we copy (keys are upstream paths), the
  upstream `blob` our copies are up to date with and the Cosmyx `copies`
  concerned, plus an optional `reviewed_commit`: the upstream commit that
  file was last reviewed at, written only for a flagged file a partial `ack`
  left unacknowledged (the state's `reviewed_commit` moved past its change)
  and removed once the file is acked. Without it, the file was reviewed at the
  state's `reviewed_commit`. Renames are detected from that per-file commit,
  so a partial ack of another file never turns a rename into a deletion.

Tracked files: `build_all.yml`, `build_check_cache.yml` and
`publish_release.yml` (copied into `build.yml`), `build_deps.yml`
(`build-deps.yml`), `build_orca.yml` and `unit_tests.yml` (`build-app.yml`),
`actions/apt-install-deps/action.yml`, and `scripts/sign_windows.ps1`, the one
file outside `.github` (copied whole, with the Azure dispatch line, into
`.github/actions/sign-windows/sign_windows.ps1`).

The file is canonical JSON: keys sorted, 2-space indent, LF, trailing newline.
`ack` writes it that way; never reformat it by hand. Keys are spelled as git
names the upstream path (`/` separators, no `./`, `..` or `//`), and each key
appears once. Shas are exactly 40 lowercase hex characters and
`upstream.repository` is `owner/name`; a file that breaks any of these rules is
refused as malformed.

## The check

The `guard` step of the Cosmyx upstream sync runs on every sync, once per
target, whether the target moved or not. It runs on the commit of the CI
branch the target replays last (`ci/cosmyx` for `Upstream`, `ci/cosmyx-dev`
for `DEV`), checked out on its own, against that target's upstream commit
(upstream `main`, or the pinned tag): each CI branch has its own
`upstream-github.json`.

```sh
just -f scripts/cosmyx/ci/justfile guard --upstream-ref <upstream sha> [--report PATH] [--ci-branch BRANCH]
```

`--ci-branch` names the branch the report tells you to fix (default
`ci/cosmyx`).

- A tracked file whose upstream blob changed, or that upstream deleted or
  renamed: **red** (exit 1). The report gives, per file, the upstream diff since
  the recorded blob and our copies concerned. For a renamed file the diff runs
  from the recorded blob to the blob at the new path, so edits made with the
  rename show, and `ack` records that new blob. A rename is git's rename
  detection over the range from the file's reviewed commit to the upstream
  commit, so a rename split over several commits (copy, then delete) counts,
  while a same-content file that already existed at that commit does not.
  Only the tracked file's old content and the files added over the range are
  compared, so unrelated changes elsewhere in upstream (a large profile
  reorganisation, for example) never hide a rename.
- A rename edited past git's 50% similarity threshold is not paired: the
  tracked file shows as **deleted**, and its new path appears under the other
  changes when it is under `.github`. The report says so for every deleted
  file, and `ack` then requires naming the file explicitly (see below), so
  nothing stops being watched by accident.
- Any other change under upstream's `.github` since `reviewed_tree`: listed
  only, the guard stays green.

Outputs: `copied_changed` and `other_changed` (JSON lists of upstream paths),
`notify_items_file`, `notify_summary_file` and `notify_summary` (for the `guard-upstream-changed`
notification). Each file item carries what the report says about it: the kind
of `change` (`changed`, `deleted`, `renamed`), `renamed_to`, our `copies`
concerned, the upstream commits that touched it since its reviewed commit (at
most 21 read), the number of changed lines, and `compare_url`, the upstream
comparison from its reviewed commit. The guard step runs after the
regeneration and the pull request test: a red guard turns the run red and
notifies n8n, while the target is regenerated and the pull requests are tested
as usual.

The full report, with the upstream diff of each file, goes to the run summary
(and to `--report PATH`). A report longer than 65 536 characters is cut and
links to the full upstream comparison.

## Acknowledging a change ("seen, fixed")

On the CI branch the report names (`ci/cosmyx`, or `ci/cosmyx-dev` for DEV),
with upstream fetched:

1. Read the notification and the run summary: the upstream diff of each
   copied file.
2. Port what matters into our copies, or decide nothing needs porting.
3. Record it:

   ```sh
   just -f scripts/cosmyx/ci/justfile ack .github/workflows/build_orca.yml
   just -f scripts/cosmyx/ci/justfile ack            # every flagged file
   ```

   `ack` writes the current upstream blob of each file, and the reviewed
   commit and tree (which also marks the other listed changes as seen). The
   upstream commit is `--upstream-ref`, or by default
   `refs/remotes/<remote>/<branch>` (never a local branch of that name) of the
   local remote whose URL ends with the whole `OrcaSlicer/OrcaSlicer` (a fork
   such as `MyOrcaSlicer/OrcaSlicer` does not count), `<branch>` being the
   state's `upstream.branch`. On a twin CI branch that value is a tag
   (`v2.5.3`): when no remote-tracking branch carries that name and the tag is
   fetched, `refs/tags/<tag>` is used. An upstream commit older
   than the reviewed one is refused (exit 1): fetch upstream first. Files may be
   given with the host's spelling (`.\.github\workflows\build_orca.yml`,
   `./.github/...`). A file upstream renamed moves to its new path, even when
   the rename spans several commits (copy, then delete) or another file was
   acked after the rename. A file upstream deleted leaves the list (our copy
   stays) only when it is named (`ack <file>`): `ack` with no file keeps it
   tracked and flagged, and says so, because a deletion may be a rename git
   could not pair. Track the new path by editing the entry by hand, or name
   the file to stop tracking it. A file that is not tracked is refused (exit 2).
   `ack` ends by naming the CI branch to commit on: the branch replayed last
   by the sync target whose `upstream_ref` is the state's `upstream.branch`
   (`.github/cosmyx/sync-targets.json`), else the current branch.
4. Commit `upstream-github.json` together with the copy change, in one
   `ci(guard)` commit, so the ack and the fix are reviewed together. A file
   acked without a copy change is a recorded "seen, nothing to port".
5. Once the CI branch moves, the next sync (or one started by hand) is green
   again. There is nothing to close: the next notification simply no longer
   reports the file.

## Exit codes

`0` green (also with other changes listed), `1` a copied file changed, the
state file is malformed or unreadable, `ack` was given an upstream commit older
than the reviewed one, `2` usage error
(unknown upstream revision, file not tracked, no upstream remote for `ack`,
`--report` path that cannot be written).
