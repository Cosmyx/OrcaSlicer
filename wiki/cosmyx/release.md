# Cosmyx build and releases

"Cosmyx build" (`.github/workflows/cosmyx-build.yml`, decision 0236) is the
entry point for full builds of the fork. It runs on the branch picked in
"Use workflow from" and has two modes.

| Mode | What it does | Signing |
|------|--------------|---------|
| DEV (default) | Starts "Build all" on the branch. | macOS signed and notarised; Windows unsigned by design (decision 0232). |
| RELEASE | Tags the version in the code, writes the release notes, creates `release/<version>_<YYYYMMDD>`, then starts "Build all" on it. | Windows and macOS signed. |

## Making a release

1. On the branch to release (usually the integration branch), set the
   version in the code: `patch_version` in
   `src/slic3r/GUI/Cosmyx/logic/CosmyxVersion.hpp` on an OrcaSlicer release
   base (`version.inc` without `-dev`). The release never bumps it.
2. Validate the branding rows the release still needs
   (`just release-branding` lists them; `just brand-validate <rows>
   --i-am-the-user` is the user's own step). A release build brands in
   strict mode and fails on any row not validated, so RELEASE refuses to
   start while one is left.
3. Check the plan locally: `just release-plan` prints the version, tag,
   branch and the notes it would write, and checks the remote for an
   existing tag or release branch. It writes nothing.
4. Push the branch, then run "Cosmyx build" with mode RELEASE on it (Actions
   tab, or `just cosmyx-build <branch> RELEASE "<intro text>"`). Only the
   logins in the `RELEASE_PUBLISHER` repository variable may.
5. The run's summary links the release branch, the tag and the "Build all"
   run. When that build and its artifact checks are green, run "Publish to
   draft release" with the build's run id and the tag (`v2.5.2.8`): it
   creates the draft with the release notes and uploads the CosmoSlice
   files. Review the draft on GitHub and publish it; only then does the
   in-app update check offer it.

## What RELEASE refuses

Nothing is created when any of these holds; the reason is in the run summary.

- The actor is not in `RELEASE_PUBLISHER`.
- The base is a tag or a `release/*` branch.
- The version has an upstream suffix (`2.6.0-dev-8`): only a release base
  can be tagged `v<base>.<patch>`.
- The tag `v<version>` or a `release/<version>_*` branch already exists:
  bump `patch_version`.
- A branding row is not validated.

## Release notes

`cosmyx-src/release-notes/v<version>.md`, committed on the release branch:
the optional intro, the OrcaSlicer base, then the `CHANGELOG.md` entries
added since the previous release tag (`v<base>.<patch>`, compared by
version), breaking changes, removals and migrations first, the rest grouped
by area. The first release lists every entry. Keeping the changelog right is
what keeps the notes right: every branch writes its line (see the rules at
the top of `CHANGELOG.md`).

## Signing quota

A release build signs about 190 Windows files (decision 0232). Every other
build is unsigned on Windows, so the 5000 monthly signatures cover about 26
releases.
