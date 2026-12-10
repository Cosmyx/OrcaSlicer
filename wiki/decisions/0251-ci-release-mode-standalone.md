# 0251. CI release mode, standalone

## Status

Accepted. Takes over the RELEASE mode of the earlier dispatcher workflow for
the Cosmyx build. Amended by decision 0254 (2026-12-10): the same
`RELEASE_PUBLISHER` check gates the Cosmyx DEV workflow, which rebuilds DEV.
Amended by decision 0255: the gate also covers the Cosmyx integration
workflow, and the release pushes use `UPSTREAM_SYNC_TOKEN` as the integration
branch does.
Amended on 2026-12-10 (user decision, no new number): the
"Cosmyx release" workflow releases an integration branch tip through
`release/<version>`, an exact copy of it, by calling the Cosmyx build; nothing
is committed to a release branch; the notes are a global and a profiles
changelog read from `cosmyx-src/changelog/`; success notifies
`release-done`. Amends decision 0253 (the `release-done` problem and
`release.changelog`).

## Context

The earlier dispatcher's RELEASE mode prepared the release (version check, notes,
branch and tag), then dispatched "Build all", and a separate, hooked copy of
upstream's `publish_release.yml` created the draft. With one Cosmyx build
workflow (decision 0248) the whole release runs in one run, and upstream's
publish workflow is no longer active on the fork.

## Decision

- Only the logins listed in the repository variable `RELEASE_PUBLISHER`
  (comma-separated) may make a release. Its check is the first release step
  of the `plan` job, before any push, signing or draft, and runs in dry runs
  too, so the setting can be checked without releasing. An unset or empty
  variable refuses everyone; dev builds are not restricted. Pushing a tag,
  spending the signing quota and creating a draft are release actions, and
  write access alone must not grant them.
- The usual entry point is the dispatch-only "Cosmyx release" workflow
  (`release.yml`), restricted to `RELEASE_PUBLISHER` from its first step. Its
  inputs are `integration` (default: the `integration/*` branch with the
  newest tip commit), `version` (default: from the branch name,
  `integration/<version>`) and `dry_run`. `release.py cut` creates
  `release/<version>` on the integration tip with a leased push: the release
  branch is a byte-for-byte copy of that commit. One already on that commit is
  kept; one on any other commit refuses the run, and so does the tag
  `v<version>` on any other commit, before anything is pushed. It then
  dispatches `build.yml` through the REST API on that branch (release mode,
  `os: all`, `release_version` and `release_run`, its own run id), records
  the started run in its summary and ends, so the release build is the Cosmyx
  build itself, not a copy of it.
- Note (2026-12-10, fix round): `build.yml` is dispatched, never called. A
  called workflow (`workflow_call`) runs in the caller's context: its
  checkouts defaulted to the commit `release.yml` ran from (the deps were
  built, and their cache keyed, from the wrong tree) and its `run_number` was
  `release.yml`'s, which restarts at 1 and broke the monotonic profile
  version of decision 0250. Dispatched, `build.yml` keeps its single counter
  and every checkout names the run's commit. Both publisher gates check
  `github.triggering_actor` and `github.actor`, so a re-run by a
  non-publisher is refused. The dispatch uses the workflow token, so the
  build's actor is `github-actions[bot]`; `build.yml`'s gate accepts it only
  for the `release_run` it names, a dispatched `release.yml` run whose two
  actors are publishers. Any writer can make the bot dispatch `build.yml`
  with a `release_run` of their choice, so that run must be the one that
  started this build: `release_run` is digits only (checked before any API
  call), the run read back has that id and is in this repository, it is in
  progress, queued or succeeded (never failed or cancelled), and it started
  before this build run was created and did not end before it. The REST run
  exposes no inputs or outputs of `release.yml`, so this time window is the
  tie between the two runs.
- `build.yml` dispatched in release mode stays possible: it releases the
  dispatched branch. The base is a branch, never a tag; a `release/*` branch
  is accepted only as the branch of the version in its code.
- `release.py plan` (the `plan` job, release mode) checks everything before
  it creates anything, so nothing is left behind for a release that cannot
  build:
  - the version comes from `cosmyx_version.py`, never bumped: display
    `2.5.2-8` gives `2.5.2.8`, tag `v2.5.2.8`, branch `release/2.5.2.8`; a
    `release_version` given by the caller must match it. A base with an
    upstream suffix (`-dev-8`, `-beta`) is refused: the tag has no room for
    it and the update check would offer it as a final release. A version already
    published, or not newer than the newest published release, is refused.
  - the branding check runs as the release build will, on the release ref,
    where the engine raises its release-level findings to errors: any error
    refuses the release with the findings, info findings never do. A base
    without the branding engine passes with a notice.
  - the notes hold two changelogs since the previous release (the newest
    published release below this version): the global one from
    `cosmyx-src/changelog/CHANGELOG.md` and the profiles one from
    `cosmyx-src/changelog/CHANGELOG_PROFILES.md`. Both files share one
    format: release periods newest first (`## Unreleased`, then
    `## <version>`), optional `### Area` headings, `- ` entries. An entry is
    new when the same entry (area and text) is not in the file at the
    previous release's tag, so a rewritten entry comes back. Entries flagged
    **Breaking:**, **Removed:** or **Migration:** come first. A missing file
    makes its section say exactly `<path> is missing` and the release goes
    on. There is no git-log fallback: the changelogs are the reader's view,
    written on purpose.
  - nothing is committed: the annotated tag `v<version>` is put on the base
    commit itself, and the tag and (when it does not exist yet) the branch
    `release/<version>` go in one atomic, leased push. A release branch is
    always an exact copy of what was tested on its integration branch.
  - the cut's push and this one use `UPSTREAM_SYNC_TOKEN`, sent through the
    environment only: the release commit changes `.github/workflows`
    compared with the default branch, which the job token cannot push.
- No `intro` input: the notes come from the changelogs only. A `dry_run`
  input pushes nothing and creates no draft.
- A failed run leaves its branch and tag. A re-dispatch on the same commit
  reuses them; a tag or release branch on any other commit is refused with
  what to delete by hand. The CI never deletes or moves a tag or a branch.
- `release.py publish` (the `publish` job) creates the draft on that tag from
  the run's own artifacts: exactly the 7 deliverables (DMG, two installers,
  two zipped portables, two AppImages). The body ends with the profile
  version marker of decision 0250. An existing draft is updated; a published
  release or a pre-release is refused. Publishing the draft stays manual.
- The notes reach the run summary and the notification: a successful release
  run sends `release-done` (outcome `success`), a failed one `release-failed`
  (decision 0253), both with `release.changelog`, the notes bounded to 6000
  characters, and the draft URL when the draft exists. They come from the
  `build.yml` run; `release.yml` notifies by itself only when it started no
  build.
- The feature-owned scripts it calls (`cosmyx_version.py`, the branding
  engine) are run as subprocesses; missing in release mode, they fail the run.

## Consequences

- One dispatch makes the branch, the tag, the signed build and the draft.
- The release branch and tag point to the integration commit that was
  tested; the notes live only in the draft, the run summary and the
  notification.
- A release is only possible from a branch that carries the feature scripts
  (the integration branch).
- The repository variable `RELEASE_PUBLISHER` must list the publishers
  before the first release.
- Removing it means deleting `release.yml`, `release.py`, `release_lib/`, the
  `release_version` and `release_run` inputs and the release steps of
  `build.yml`.
