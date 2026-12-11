# CosmoSlice changelog

Changes to CosmoSlice that a reader of the release notes should know about:
the app, the Cosmyx tooling and the Cosmyx CI. Printer profile changes go in
`CHANGELOG_PROFILES.md`, next to this file.

## Rules

The "Cosmyx release" workflow reads this file (`release_lib/notes.py`, see
`wiki/cosmyx-ci/release.md`) and puts every entry added since the previous
published release into the release notes. Everything under this `## Rules`
heading is ignored by the release notes.

- Periods are releases, newest first: `## Unreleased` holds the entries of the
  next release, then one `## <version>` per published release (`2.5.2.8`,
  `v2.5.2.8` or `2.5.2-8`). Any other `## ` heading and everything under it is
  ignored.
- Inside a period, `### Area` headings group the entries: `### CI` for the
  Cosmyx CI, and one area per feature, named after its module (`### Branding`,
  for example). `### CI` stays the first area of `## Unreleased`.
- An entry is a `- ` line, plus continuation lines that start with two spaces.
  A blank line ends it. HTML comments and fenced code blocks are ignored.
- Each entry says what changed for someone reading the history, not how, and
  ends with its pull request and the decisions it implements (in a feature
  area, the pull request link comes last, see below).
- Every change records its entry in its own branch, in the same pull request.
  A new entry goes first under its area; a new area goes just above
  `### CI - DEV twin`. A feature branch never edits `### CI` or
  `### CI - DEV twin`, and never rewrites another entry.
- Git merges this file by union (`merge=union` in the `.gitattributes` next to
  it), so parallel branches never conflict here. Union folds the lines both
  sides share at the edge of a change, so in every area but `### CI` and
  `### CI - DEV twin` the last line of an entry holds its pull request link
  (`[#N](https://...)`) or, until the pull request exists, `Branch: <name>`.
  Two branches then never end their entries with the same line, and no entry
  loses its end (decision 0259).
- Breaking changes, removals and migrations carry **Breaking:**, **Removed:**
  or **Migration:** and say what the reader has to do; the notes list them
  first.
- An entry counts as new when the same entry (area and text) was not in this
  file at the previous release: moving entries from `Unreleased` to their
  version period after a release is safe, rewriting one lists it again.
- The `### CI - DEV twin` section at the end of the file belongs to the twin
  CI branch `ci/cosmyx-dev`: its adaptations write their entries there, and
  `ci/cosmyx` never edits it, so rebuilding the twin never conflicts here.

## Unreleased

### CI

- Changelog: feature branches write their entries in the two changelogs of
  `cosmyx-src/changelog/`, under an area named after their module, and git
  merges these files by union, so parallel branches no longer conflict there.
  **Migration:** in a feature area, the last line of an entry must hold its
  pull request link, or `Branch: <name>` until the pull request exists; the
  CI script tests refuse any other ending. The root `CHANGELOG.md` and its
  per-task slots are gone. The decision checks count only the CI areas'
  citations, so a feature area may cite its own decisions. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0259.
- Checks: the artifact check now compares the shipped translations with the
  entries of `cosmyx-src/trad/<lang>.jsonl` instead of the retired
  `localization/cosmyx` catalogues, every plural form and context included;
  a language with entries but no shipped catalogue fails. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0252.
- Integration: the integration check and the twin rebuild read merge
  attributes from the branch they merge onto, so pull requests that only
  append to the changelogs or the translation files are listed as merging
  directly instead of conflicting. They need git 2.46 or later. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0261.
- Build: the Cosmyx translations are built once per run, on Linux, from
  `cosmyx-src/trad/` by the branch's `trad.py`, and every build leg ships the
  same catalogues; a bad translation fails the run before anything is
  compiled. They are kept as long as the run's packages, so a failed build
  leg can still be re-run days later. **Removed:** the languages install and
  drop steps and the translation graft of prepare. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0258.

- Build: a build on the self-hosted Mac starts from the committed tree again:
  the files an earlier build branded, or the catalogues it dropped, no longer
  leak into the next build, and a new commit that changes one of them no
  longer fails the checkout, even when a cancelled build left git's index
  lock behind. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0256.

- Repo: **Migration:** the fork's branches change roles. `Upstream` follows
  upstream `main` with the Cosmyx CI and becomes the default branch; `DEV` is
  pinned to an upstream release tag and moves only when a publisher
  dispatches "Cosmyx DEV". Target feature pull requests at `DEV` explicitly,
  rebase the open ones onto the new `DEV`, and add the Azure federated
  credential for the "Cosmyx build" workflow (`wiki/cosmyx-ci/signing.md`).
  n8n now receives a message for every run and must filter on `problem` or
  `outcome`. Pull request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140).
  Decisions: 0251, 0252, 0253, 0254.

- Repo: **Removed:** the CI no longer opens GitHub issues (close the open
  `Cosmyx upstream sync: ...` issues by hand), no longer rewrites pull
  requests, and no longer updates `MIXED` or `Orca-Upstream`; the separate
  artifact checks workflow, the "Build all" dispatcher and the Flatpak, MSIX,
  PDB and profile validator packages are gone. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140).
  Decisions: 0248, 0252, 0254.

- Repo: The Cosmyx CI lives in its own `.github/` (upstream's is kept aside
  in `.github_from_upstream/`, so no upstream workflow runs on the fork), with
  its scripts and tests in `scripts/cosmyx/ci/` and its documentation in
  `wiki/cosmyx-ci/`. Every manual step is a recipe of
  `scripts/cosmyx/ci/justfile`, the files are LF and the tests pass on
  Windows, macOS and Linux. The release notes are read from
  `cosmyx-src/changelog/CHANGELOG.md` and `CHANGELOG_PROFILES.md`. Pull
  request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140).
  Decisions: 0243.

- Sync: "Cosmyx upstream sync" runs at 11:00 and 23:00 UTC and regenerates
  `Upstream` from upstream `main`, a rename commit and the CI branch
  `ci/cosmyx`, keeping the old tip on `Upstream-previous`. It tests every
  open pull request against its target and reports the ones that would
  conflict, with the command that fixes them, without ever touching them; it
  reports an upstream release newer than DEV's pinned tag and a twin CI branch
  behind `ci/cosmyx`. The targets and the CI decisions they may replay are
  listed in `.github/cosmyx/sync-targets.json`. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140).
  Decisions: 0245, 0254.

- Sync: "Cosmyx DEV" (manual, release publishers only, re-runs included)
  rebuilds `DEV` on its pinned upstream tag: it rebuilds the twin CI branch
  `ci/cosmyx-dev` from `ci/cosmyx` and its adaptations, pushes it, regenerates
  `DEV` with the old tip on `DEV-previous`, runs the guard and reports the
  pull requests in conflict. Inputs `upstream_ref`, `ci_ref` and `dry_run`;
  a run with nothing new succeeds and moves nothing. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140).
  Decisions: 0251, 0254.

- Sync: the twin CI branch `ci/cosmyx-dev` is `ci/cosmyx` replayed on DEV's
  upstream tag plus ordinary adaptation commits for that tag's build scripts.
  `just -f scripts/cosmyx/ci/justfile twin-rebuild ci/cosmyx-dev` rebuilds it
  locally the same way Cosmyx DEV does, gives the same commits for an
  up-to-date twin, never pushes, and stops on a conflicting adaptation with
  the commands that finish the job. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0254.

- Guard: every sync compares the upstream files our CI copies (build
  workflows, apt action, Windows signing script) with the reviewed state in
  `.github/cosmyx/upstream-github.json`. A change to one of them fails the
  guard with the kind of change, our copies and a comparison link, and never
  holds a target back; the `ack` recipe records the review on
  `ci/cosmyx`. Pull request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140).
  Decisions: 0247, 0254.

- Build: "Cosmyx build" is the one build entry point: tests, then deps, app
  and checks for each OS (a failed OS never stops the others), from the `os`,
  `mode` (dev or release) and `dry_run` inputs. It uploads the 7 deliverables
  only (DMG, two Windows installers, two zipped portables, two AppImages),
  kept 7 days in dev. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0248.

- Build: the macOS Catch2 tests that need a display run on a GitHub-hosted
  Mac (`display-tests-macos`), since the self-hosted Mac has no screen; a
  failed or missing display test blocks the macOS checks and the release.
  Pull request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140).
  Decisions: 0248.

- Build: every pull request to DEV runs "Cosmyx PR checks" on Linux, macOS
  and Windows (hosted runners, read-only, no secret, so fork pull requests
  too): the CI script tests, the feature script tests, the decision register
  check and the profile checks (Linux only), the same list the build runs
  before it compiles. The feature tests run in the branding mode of the build
  (strict in release mode). A new push cancels the previous run, and each check stops after
  45 minutes, as the build's tests do. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0256.

- Build: every build installs the Cosmyx languages before the translations
  graft and drops the languages Cosmyx does not offer after the branding, so
  the packages carry exactly the Cosmyx language list. The branding runs
  `strict` in release builds and in the mode the branding engine chooses in
  dev builds. A dev build of a branch without these scripts skips them with a
  notice; a release build fails and names the missing script. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0256.

- Profiles: every build checks the Cosmyx profiles (version form and
  increase, full inheritance chains) and stamps their version from the
  build's run number, so each build ships profiles newer than the last one;
  the release body records the profile version. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0249, 0250.

- Signing: macOS is signed and notarized in every build, Windows in release
  builds only (Azure Artifact Signing); a dev build of a branch without the
  signing scripts skips signing with a notice, a release fails. Every signing
  token is masked in the logs. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0252.

- Checks: each build checks its own packages per OS (signatures for the
  build mode, payload, architectures, names, translations, models and the 7
  required packages, exactly one per slot), then starts the app and slices a
  model. Checking a run by hand needs `--build-mode dev|release`. Pull
  request: [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140).
  Decisions: 0252.

- Release: "Cosmyx integration" (manual, release publishers only) puts
  `integration/<version>` at the DEV tip and dry-runs the merge of every open
  pull request to DEV, alone and in the integration order, then reports which
  ones merge cleanly and which conflict, and with what. Nothing else is merged
  or pushed, and a conflict never fails the run. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0255.

- Release: "Cosmyx release" (release publishers only, re-runs included)
  copies an integration branch tip to `release/<version>`, tags that same
  commit `v<version>` and runs the Cosmyx build in release mode on it: all
  three OS, signed, checked, then a draft release with the 7 deliverables,
  the notes from the global and profiles changelogs, and the profile version.
  Nothing is ever committed to a release branch, and a tag or branch left on
  another commit is refused. Publishing the draft stays manual. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140). Decisions: 0251, 0255.

- Notify: every sync, DEV, integration, build and release run posts one JSON
  message (schema `cosmyx-ci-notify/2`, under 64 KiB) to the Cosmyx n8n
  webhook, success and dry runs included, with its problem, outcome, run
  context, items (pull requests, files, jobs, commits, releases) and artifact
  links; secrets are masked and a notification never fails the job. The
  problems are listed in `wiki/cosmyx-ci/notify.md`. Pull request:
  [#140](https://github.com/Cosmyx/OrcaSlicer/pull/140).
  Decisions: 0244, 0253.

### Base

- Base: the Cosmyx base is rebuilt on Orca v2.5.3. It carries the libslic3r
  and GUI modules with one-line hooks, the extender and include lists that
  each feature extends by one line, the `cosmyx_tests` suite, the script test
  runner, the decision register and the build-time helper that keeps edited
  files out of `git diff`. Translations now live in one JSON Lines file per
  language in `cosmyx-src/trad/`, written into Orca's catalogues at build
  time. **Removed:** the translation graft, the root `CHANGELOG.md` and its
  per-task slots, the feature stubs and the Flatpak and old CI hooks; feature
  branches stacked on the old base must be rebased onto it. Decisions: 0257,
  0260, 0262. Pull request: [#86](https://github.com/Cosmyx/OrcaSlicer/pull/86).

### Branding

- Branding: every Cosmyx build now ships the CosmoSlice images while the git
  tree stays OrcaSlicer. The build copies each Cosmyx image of the tables in
  `cosmyx-src/branding/` over the OrcaSlicer file it replaces, skips a row
  whose file this OrcaSlicer version lacks, and lists in its report every
  OrcaSlicer brand image no table row covers yet; `just brand-apply` and
  `just brand-revert` do the same on a local checkout, byte for byte. A
  release build refuses a new OrcaSlicer brand image or a text row found
  with another count; a development build only warns. A release-mode CI
  build counts as a release whatever ref it is built from
  (`COSMYX_BRAND_MODE=strict`), and a refused mode value stops the build
  before it rewrites anything. The guard against CosmoSlice names in
  OrcaSlicer files reads the committed content only, so the translations the
  build copies in never refuse it, whatever characters a file name holds or
  how the user's git colours its output or which repository a git hook
  points it at, and its allow-list counts every occurrence, as the colour
  check does. It finds the name in any case, and a release build is refused
  whenever it cannot check (no git, a tree git does not track, a failing git
  call), where a development build only warns. A refused apply on a branded tree
  leaves it branded, with the files the build hid from git still hidden. No
  text row is dropped silently: one an earlier step of the build changed is
  reported, and refuses a release. The tables refuse file names a Windows
  checkout cannot hold, an image is never written through a symlink or into
  a file spelled in another case, the CI annotations and step summary stay
  intact whatever a message holds, and a damaged branding state stops the
  command with a message saying how to recover. Decisions: 0120, 0121, 0122, 0123, 0237,
  0238, 0263.
  Pull request: [#99](https://github.com/Cosmyx/OrcaSlicer/pull/99).

### CI - DEV twin

<!-- Reserved for the adaptations of the twin CI branch ci/cosmyx-dev. -->

- Guard: on the twin CI branch `ci/cosmyx-dev`, the reviewed state is pinned
  to the tag `v2.5.3` (`upstream.branch`, `reviewed_commit`, tree and blobs of
  the tag); the guard code is the one of `ci/cosmyx`. Pull request: none yet
  (twin branch). Decisions: 0254.

- Build: add the twin CI branch `ci/cosmyx-dev`, the CI of `ci/cosmyx`
  adjusted to the build scripts of upstream `v2.5.3` for DEV: the Linux preset
  caches are shipped by unpacking and repacking the AppImage (no
  `build_linux.sh -P`), the Windows installer is built in the foreground
  before the portable zip, the copies (`build-app.yml`, the Windows signing
  script) follow `v2.5.3`, the macOS display tests are kept off and run on a
  hosted Mac as on `ci/cosmyx`, and the differences are listed in
  `wiki/cosmyx-ci/twin.md`. Pull request: none yet (twin branch).
  Decisions: 0254.
