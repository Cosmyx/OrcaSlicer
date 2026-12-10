# Cosmyx release

A release ships the tip of an integration branch, as it is, as the version
already in its code; nothing is bumped and nothing is committed. Two entry
points share the same scripts (`scripts/cosmyx/ci/release.py`, decision 0251):

- **`release.yml`, "Cosmyx release"** (the usual way): cuts `release/<version>`
  from an integration branch, then starts the whole Cosmyx build on it.
- **`build.yml` dispatched with `mode: release`**: releases the dispatched
  branch directly (the same plan and publish jobs, without the cut).

## Who may release

Only the logins listed in the repository variable `RELEASE_PUBLISHER`
(Settings > Secrets and variables > Actions > Variables, comma-separated) may
make a release. `release.yml` checks it in its first step, and the `plan` job
of `build.yml` checks it again in release mode, before anything is pushed,
signed or drafted, dry runs included, so a dry run is how to check the
setting. An unset or empty variable refuses everyone. Dev builds are not
restricted.

Both gates check `github.triggering_actor` (who started this attempt) and
`github.actor` (who started the run): "Re-run all jobs" keeps the first actor,
so a re-run by anyone not listed is refused. A build started by "Cosmyx
release" runs as the workflow bot (`github-actions[bot]`), since the dispatch
uses the workflow token; the bot passes `build.yml`'s gate only when its
`release_run` input names the "Cosmyx release" run that started this build.
Anyone who can make the bot dispatch `build.yml` chooses `release_run`, so
the gate checks, in order:

- `release_run` is a run id (digits only), refused before any API call, so it
  cannot reshape the path it is put in;
- `repos/<this repository>/actions/runs/<id>` returns a run with exactly that
  id: a dispatched `.github/workflows/release.yml` run of this repository
  whose actor and triggering actor are both publishers;
- that run is in progress or queued, or ended in success: a run that failed,
  was cancelled, timed out or did not start never dispatched a build;
- that run started before this build run (`$GITHUB_RUN_ID`, read back the
  same way) was created and, when completed, did not end before it. The REST
  run carries neither the inputs nor the outputs of `release.yml`, so the
  build it dispatched cannot be read back from it: the time window ties the
  two, and an old release run cannot vouch for a later build.

```sh
just -f scripts/cosmyx/ci/justfile release-publisher --actor=<login> [--actor=<login>] \
  --publishers=<RELEASE_PUBLISHER> [--release-run <id>]
```

## "Cosmyx release" (`release.yml`)

Dispatch only. Inputs:

| Input | Default | Meaning |
|---|---|---|
| `integration` | the `integration/*` branch whose tip commit is the newest | Branch to release. |
| `version` | from the branch name, `integration/<version>` (`2.5.2-8`, `v2.5.2.8` and `2.5.2.8` all give `2.5.2.8`) | Release version; the code on the branch must carry it. |
| `dry_run` | `false` | Push no branch or tag, create no draft. |

1. `prepare` job: the publisher check, then the cut:

   ```sh
   just -f scripts/cosmyx/ci/justfile release-cut [--integration integration/<version>] [--version V] [--push]
   ```

   `release/<version>` is created on the integration tip with a leased push
   (`--force-with-lease=refs/heads/release/<version>:`, so it is created only
   if nobody created it meanwhile). It is a byte-for-byte copy: the same commit
   as the integration tip. A release branch already on that commit is kept (a
   re-run); one on any other commit refuses the run. The tag `v<version>` on
   any other commit refuses it too, before anything is pushed, naming the tag
   and the branch to delete by hand (the plan would refuse it once the branch
   exists). The CI never moves or deletes a branch or a tag. Outputs:
   `integration`, `version`, `branch`, `sha` and `ref`, the branch the build
   runs on (`release/<version>`, or the integration branch in a dry run where
   the release branch does not exist).
2. Still in `prepare`, its last step dispatches `build.yml` through the REST
   API (`workflow_dispatch` on `ref`, `mode: release`, `os: all`, `dry_run`,
   `release_version` and `release_run`, this run's id):

   ```sh
   just -f scripts/cosmyx/ci/justfile release-dispatch --ref release/<version> --version V \
     --release-run <run id> [--dry-run]
   ```

   The dispatched run's id and URL are the job outputs `build_run_id` and
   `build_run_url` and are in the run summary (when GitHub does not return
   the run, the id is empty and the URL lists the branch's build runs). Then
   `release.yml` ends; it does not wait for the build. The build is the same
   as any dispatched one, on its own commit and with its own run number
   (decision 0250): tests, plan (tag), the three OS signed, checks, the draft
   release with the 7 deliverables and the profile version marker, and the
   release notification. No build step is duplicated in `release.yml`.
3. `notify` job: only when `prepare` did not succeed (no build was started,
   so none will notify): `release-failed` with the job.

## Plan (`plan` job of `build.yml`)

```sh
just -f scripts/cosmyx/ci/justfile release-plan --ref refs/heads/<branch> [--expect-version V] [--write] [--push]
```

1. The base is the branch the build runs on: `release/<version>` (dispatched
   by `release.yml`) or the dispatched branch the release is cut from. Never a
   tag; a `release/*` branch of another version is refused.
2. The version comes from `scripts/cosmyx/cosmyx_version.py version`
   (`2.5.2-8`); a base with an upstream suffix (`2.6.0-dev-8`) is refused. It
   gives the release version `2.5.2.8`, the tag `v2.5.2.8` and the branch
   `release/2.5.2.8`. `--expect-version` (the `release_version` input) refuses
   any other version in the code.
3. A version already published, or not newer than the newest published
   release, is refused: bump `patch_version` in the code.
4. The branding check runs as the release build will, on the release ref
   (`COSMYX_BRAND_REF=refs/heads/release/...`); any error refuses the release
   before anything is pushed.
5. The notes hold two changelogs since the previous release (the newest
   published GitHub release, not a draft, not a pre-release, whose convention
   tag is below this version; a tag that was never published is never the
   previous release):
   - **Changelog**: the new entries of `cosmyx-src/changelog/CHANGELOG.md`;
   - **Profiles changelog**: the new entries of
     `cosmyx-src/changelog/CHANGELOG_PROFILES.md`.

   A file missing on the release commit makes its section say exactly
   `<path> is missing`, and the release goes on. There is no other source (no
   git log).
6. `--push` (which implies `--write`) tags the base commit `v<version>`
   (annotated) and pushes the tag, with `release/<version>` on that same
   commit when the branch does not exist yet (leased push, created only if
   absent), in one atomic push. Nothing is committed: the notes file
   (`out/release-notes/v<version>.md`) stays on the runner and reaches the
   `publish` job as an artifact. Without `--push` it is a dry run: nothing
   leaves the runner.

Both pushes (the cut's branch, the plan's tag and branch) use the
`UPSTREAM_SYNC_TOKEN` secret, like the integration branch: the release commit
is a DEV commit whose `.github/workflows` differ from the default branch's,
which the job token cannot push. The token goes through the environment only:
`release.py` replaces the job token the checkout stored for the host with it,
so only the sync token is sent. Without the secret the push falls back to the
job token, with a warning.

`scripts/cosmyx/cosmyx_version.py` or the branding engine
(`scripts/cosmyx/branding/cli.py`) missing from the branch fails the release:
both belong to feature branches, and a release is made from the integration
branch.

Outputs: `display`, `version`, `tag`, `branch`, `base`, `notes`, `previous`,
`ref` (the commit every later job checks out: the base itself), `reused` and
`changelog` (the notes as one JSON string, at most 6000 characters, for the
notification). The run summary shows the notes in full.

### A failed release run

The tag and the branch are pushed before the build, so a failed build leaves
them. Starting again on the same commit reuses them (`reused=true`); a tag or
a release branch on any other commit is refused with what to delete by hand.
The CI never deletes a tag or a branch. Bumping `patch_version` instead
leaves the old tag behind; it is never published, so the next notes still
start from the last published release.

## Changelog files

Both files share one format, documented at the top of each file:

```markdown
# Title, then free text (the rules): ignored

## Unreleased

### Area

- One entry: what changed, for someone reading the release. Pull request: #N.
  Continuation lines start with two spaces.

## 2.5.2.8

- An entry of the published release 2.5.2.8.
```

- Periods are releases, newest first: `## Unreleased` for the next release,
  then one `## <version>` per published release (`2.5.2.8`, `v2.5.2.8` or
  `2.5.2-8`). Any other `## ` heading (such as `## Rules`) and everything
  under it is ignored.
- `### Area` headings are optional; entries without one come first.
- An entry is a `- ` line and its two-space continuation lines. Blank lines
  end an entry. HTML comments, on one line or several (slot markers, a
  commented-out template), and fenced code blocks (```` ``` ```` or `~~~`) are
  ignored as a whole and end the entry above them; a comment never closed
  hides the rest of the file.
- **Breaking:**, **Removed:** or **Migration:** in an entry lists it first, in
  its own group.
- An entry counts as new when the same entry (area and text) is not in the
  file at the previous release's tag: moving entries from `Unreleased` to
  their version period after a release changes nothing, a rewritten entry
  comes back.

## Publish (`publish` job of `build.yml`)

```sh
just -f scripts/cosmyx/ci/justfile release-publish --tag v2.5.2.8 --assets-dir assets \
  --notes <notes file> --profile-version 02.01.00.42 [--dry-run]
```

- The assets folder holds the run's artifacts, one subfolder each. The release
  gets the macOS DMG, the two Windows installers, the two Windows portable
  folders zipped, and the two AppImages: exactly these 7, otherwise nothing is
  published. An empty portable folder counts as missing.
- The body is the notes followed by the marker
  `<!-- cosmyx-profile-version: V -->`, which the profile checks read back.
- The draft is created on the existing tag; an existing draft of that tag gets
  the new body and assets, and every other asset on it is deleted, so it holds
  exactly the 7. A published release or a pre-release of the tag is
  refused. Publishing the draft stays a manual step on GitHub.
- Once the draft is made, it is read back: outputs `release_url` and
  `release_assets` (JSON `[{name, url}]`) reach the run's notification
  ([notify](notify.md)). A draft that cannot be read back is only a warning.
- `--dry-run` checks the inputs and lists the assets, and calls nothing on
  GitHub. The `dry_run` input skips this job's draft and the plan's push.

## Notification

The release notification comes from the `notify` job of the `build.yml` run
(workflow `Cosmyx build`, run URL of the build): `release-done` (outcome
`success`) when every job succeeded, `release-failed` otherwise, with the
draft URL and assets when the draft exists and the notes as
`release.changelog` (see [notify](notify.md)). `release.yml` sends
`release-failed` itself only when it started no build.
