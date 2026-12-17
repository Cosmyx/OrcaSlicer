# CI changelog

What the `ci/adapt-orca-workflows` branch brings to Orca's CI, newest first.
One dated entry per change, in plain words.

## 2026-12-17

- CI runs are reported to the Cosmyx n8n webhook again (payload
  `cosmyx-ci-notify/2`, unchanged): every "Build all" and "Publish to draft
  release" run sends `build-done` / `build-failed` or `release-done` /
  `release-failed`, cancelled runs included, with the failed jobs and their
  log tails, the artifacts and the draft release. They are watched from the
  new `cosmyx-notify.yml` workflow, so Orca's workflow files are not changed.
  The upstream mirror sends `sync-safety-refused` or `sync-replay-failed` when
  it fails, and `upstream-release-available` while OrcaSlicer has a release
  newer than the fork's newest `UPSTREAM/<version>` branch. A notification
  never fails a run.

- macOS signing works with the fork's secrets: Orca's script unlocks its
  temporary keychain with the `.p12` password, so the keychain is now created
  with `P12_PASSWORD` too and the `KEYCHAIN_PASSWORD` secret is no longer used.

## 2026-12-16

- On the fork's self-hosted Mac, the user's default keychain and keychain
  search list are saved before the macOS build is signed and restored after
  it, even when signing fails, and the temporary signing keychain is deleted.

- The macOS jobs of "Build all" run on the fork's own Mac, named by the
  `COSMYX_MACOS_RUNNER` repository variable; pull requests from other forks
  stay on GitHub's runners. The steps that need sudo or change the machine
  (pf rule for the stapler, brew installs, deleting Xcodes) are skipped there.

## 2026-12-15

- Orca's scheduled workflows, bots and Flatpak build are turned off on the
  fork.
- A workflow keeps `UPSTREAM/main` an exact mirror of OrcaSlicer `main`.
- "Build all" runs the Cosmyx build steps listed in `cosmyx_steps.py`, through
  `ci.py`, before it builds.
- The Windows build is signed with Azure Artifact Signing
  (`cosmyx-src/ci/sign_windows_azure.ps1`, reached from
  `scripts/sign_windows.ps1`), never on `DEV_V<n>` branches.
- The macOS build is signed and notarized on the Cosmyx fork.
- The files of this feature live in `cosmyx-src/ci/`.
