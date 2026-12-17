# CI changelog

Feature `ci`, pull request [#147](https://github.com/Cosmyx/OrcaSlicer/pull/147).

Maintainers only: this feature is not listed in the CosmoSlice changelog.

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: the files of this feature live in `cosmyx-src/ci/`, with their unittest suites (`test_*.py`). Orca's
workflows carry only short hooks marked `# Cosmyx`: the nightly schedule, bots and Flatpak jobs turned off, the "Run the
Cosmyx steps" step of `build_orca.yml` (`ci.py` runs the step list of `cosmyx_steps.py`), the macOS runner choice
(`COSMYX_MACOS_RUNNER`) and the keychain save and restore around signing on the self-hosted Mac, the macOS signing and
notarization gate with `P12_PASSWORD` for the temporary keychain, the Windows Azure Artifact Signing setup
(`scripts/sign_windows.ps1` hands over to `sign_windows_azure.ps1`, never on `DEV*` branches), and the
`cosmyx_changelogs` job of `build_all.yml`, which calls `cosmyx-changelogs.yml`. The n8n notifications are sent from
`cosmyx-notify.yml` through `workflow_run` and from the upstream mirror (`cosmyx-upstream-mirror.yml`), with `notify.py`
and the `cosmyx-notify` action. The changelogs are checked and assembled by `changelog.py`.

## 1.0.0 - 2026-12-15 {#v1-0-0}

For CosmoSlice 2.5.3.8.

### New {#v1-0-0-new}

- Orca's scheduled workflows, bots and Flatpak build are turned off on the fork.
- `UPSTREAM/main` is kept an exact mirror of OrcaSlicer `main` by a scheduled workflow.
- "Build all" runs the Cosmyx build steps before it builds, so every package is CosmoSlice.
- The Windows build is signed with Azure Artifact Signing, except on the `DEV_V<n>` development branches.
- The macOS build is signed and notarized on the fork.
- The macOS jobs of "Build all" run on the fork's own Mac, named by the `COSMYX_MACOS_RUNNER` repository variable.
  Pull requests from other forks stay on GitHub's runners, and the steps that need sudo or change the machine are
  skipped there. The user's keychains are put back after signing, even when it fails.
- CI runs are reported to the Cosmyx n8n webhook: every "Build all" and "Publish to draft release" run, and the
  upstream mirror when it fails or when OrcaSlicer has a newer release. A notification never fails a run.
- Every feature keeps a changelog by version, checked by `changelog.py check`, and the CosmoSlice changelog is
  assembled from them by `changelog.py assemble`: each breaking change whole, with what you have to do, and the first
  sentence of each new feature and fix. A feature for maintainers only is left out of it. `changelog.py tags` lists
  the feature tags a release creates.
- Every "Build all" run uploads the assembled CosmoSlice changelog and the profiles changelog as build artifacts.
