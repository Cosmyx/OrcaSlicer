# Cosmyx release mode

`build.yml` dispatched with `mode: release` (on all three OS) makes a release
of the version already in the code; the release never bumps it. The script is
`scripts/cosmyx/ci/release.py`; decision 0251.

## Who may release

Only the logins listed in the repository variable `RELEASE_PUBLISHER`
(Settings > Secrets and variables > Actions > Variables, comma-separated) may
make a release. The `plan` job checks it first, before anything is pushed,
signed or drafted, in every release run including dry runs, so a dry run is
how to check the setting. An unset or empty variable refuses everyone. Dev
builds are not restricted.

```sh
just -f scripts/cosmyx/ci/justfile release-publisher --actor=<login> --publishers=<RELEASE_PUBLISHER>
```

## Plan (`plan` job)

```sh
just -f scripts/cosmyx/ci/justfile release-plan --ref refs/heads/<branch> [--write] [--push]
```

1. The base is the dispatched branch: never a tag, never a `release/*` branch.
2. The version comes from `scripts/cosmyx/cosmyx_version.py version`
   (`2.5.2-8`); a base with an upstream suffix (`2.6.0-dev-8`) is refused. It
   gives the release version `2.5.2.8`, the tag `v2.5.2.8` and the branch
   `release/2.5.2.8_<YYYYMMDD>` (UTC date of the run).
3. A version already published, or not newer than the newest published
   release, is refused: bump `patch_version` in the code.
4. The branding check runs as the release build will, on the release ref
   (`COSMYX_BRAND_REF=refs/heads/release/...`); any error refuses the release
   before anything is pushed.
5. The notes are the `CHANGELOG.md` entries added since the previous release:
   the newest published GitHub release (not a draft, not a pre-release) whose
   convention tag is below this version. A tag that was never published, such
   as one left by an abandoned run, is never the previous release. Breaking changes,
   removals and migrations first, the rest grouped by area.
6. `--push` (which implies `--write`) commits the notes as
   `cosmyx-src/release-notes/v<version>.md` on the new release branch, tags that
   commit `v<version>` (annotated), and pushes branch and tag in one atomic
   push. Without `--push` it is a dry run: nothing leaves the runner.

`scripts/cosmyx/cosmyx_version.py` or the branding engine
(`scripts/cosmyx/branding/cli.py`) missing from the branch fails the release:
both belong to feature branches, and a release is made from the integration
branch.

Outputs: `display`, `version`, `tag`, `branch`, `base`, `notes`, `previous`,
`ref` (the commit every later job checks out: the tagged notes commit, or the
base in a dry run) and `reused`.

### A failed release run

The tag and the branch are pushed before the build, so a failed build leaves
them. Dispatching again on the same base reuses them when the tag points to
that base or to the notes commit made on it, a commit whose only parent is
the base and whose only change is the tag's notes file (`reused=true`, same `ref`, the
branch of the first run). A tag on any other commit, or a release branch that
does not match the tag, is refused with what to delete by hand. The CI never
deletes a tag. Bumping `patch_version` instead leaves the old tag behind; it
is never published, so the next notes still start from the last published
release.

## Publish (`publish` job)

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
  GitHub. The `dry_run` input of `build.yml` skips this job and the push of the
  plan.
