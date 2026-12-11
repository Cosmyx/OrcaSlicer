# 0252. CI signing in dev and release, and the build's own checks

## Status

Accepted. Amended by decision 0256: `prepare` also exports the branding
mode. Superseded by decision 0258 for the translation graft below: `prepare`
copies the catalogues the plan job built with `trad.py`.

## Context

The Cosmyx build is one workflow with a `mode` input (`dev` or `release`,
decision 0248). Before it, signing, package names, the build-time edits and
the artifact checks were spread over hooks in upstream's workflows and a
separate `workflow_run` workflow. Azure Artifact Signing counts every
signature against a monthly quota; Apple notarization has no quota. Windows
signing goes through upstream's `scripts/sign_windows.ps1`, which CMake wires
into the NSIS installer build, and which Cosmyx must not edit (decision
0243). The edits the build applies before compiling (translations graft,
branding, package names) are code of open feature branches, which the CI must
not add (decision 0243).

## Decision

- Signing policy: dev signs and notarizes macOS and leaves Windows unsigned by
  design; release signs both. The checks follow the same rule from the build
  mode (`signing_policy.build_modes`), and a release whose signing secrets are
  missing fails its checks instead of shipping unsigned.
- Windows hook: `.github/actions/sign-windows/sign_windows.ps1` is upstream's
  `scripts/sign_windows.ps1` whole, plus the one line that hands over to
  `scripts/cosmyx/ci/sign_windows_azure.ps1` when `COSMYX_SIGN_BACKEND` is
  `azure`. The build copies it over the workspace file before signing (never
  committed); the `setup` step fails when the hook is missing. The upstream
  guard tracks upstream's file (decision 0247), and a test checks that the copy
  is exactly upstream's file plus that line.
- Feature scripts (`i18n_graft.py`, `branding/cli.py`, `worktree_clean.py`,
  `package_names.py`, `cosmyx_version.py`) are run as programs after a presence
  check, never imported: absent in dev mode is a notice and a skip, absent in
  release mode is a failure naming the file. One exception is kept from the
  shipped-content checks: the translations check imports `parse_po` from
  `i18n_graft.py` when present, because the script has no command that prints
  a parsed catalogue; it skips when the script is absent.
- The checks run in the same build run, per built OS, through two commands:
  `artifact_checks/cli.py check` (static checks, required set, names,
  translations, models, signatures by mode) and `cli.py smoke` (run the app
  and slice). The required set is the seven packages of the build; MSIX, PDB,
  Flatpak and the profile validators are no longer expected.
- `package-names` only renames and outputs names and paths; the build uploads.
- The composite actions call their scripts directly (`prepare.py`,
  `macos_signing/cli.py`), not through the CI justfile: they run before any
  step installs `just` (right after the checkout) or on the macOS combine job,
  which does not install it. The justfile keeps the recipes for people and
  for the `checks-<os>` jobs.

### Rules the signing keeps

These rules came with the signing and check code ported into the CI. They
are restated here so that the register holds them with the code.

- Settings from secrets: every signing action takes its secrets as inputs (a
  step's `if:` cannot read secrets) and checks them first: none set, signing
  is off with a notice; some set, the step fails and names the missing ones;
  all set, it signs. No job-level `env` exposes a secret. Scripts read their
  settings from the environment, never from their command line, and redact
  every secret value from their output. A pull request from a fork and the
  upstream repository get no secrets and never sign.
- No opt-in variable: what signs follows the build mode only. The old
  `COSMYX_SIGN_ALL_REFS` switch is read nowhere, not even as a no-op (a
  switch that does nothing suggests a policy that no longer exists), and a
  test pins its absence from the checks.
- Windows, which signature is ours: the certificate carries the Artifact
  Signing EKU `1.3.6.1.4.1.311.97.1.0` and code signing
  `1.3.6.1.5.5.7.3.3`, plus, when set, the repository variables
  `COSMYX_SIGN_SUBJECT` and `COSMYX_SIGN_EKU` as pins. No thumbprint is pinned:
  Artifact Signing renews its short-lived certificates, so a thumbprint would
  break at each renewal. Without pins the check passes with a warning that
  prints the subjects and EKUs seen, so the pins can be copied from a run.
- Windows verification fails on an unsigned file, on a file of ours without a
  timestamp, on a file named directly that is not ours, and on any status but
  `Valid`. Every PE file, found by its magic bytes, is checked: the portable
  folders, the NSIS installer, its payload (unpacked with 7-Zip 23.01 or
  newer) and, on x64, the uninstaller a silent install writes. The payload
  holds every PE file of the portable folder of the same architecture with
  the same SHA-256. The installer is found by `*_Windows_Installer_*.exe`, any
  product prefix; a missing installer fails unless `require-installer` is
  `false`.
- A dev build leaves Windows unsigned, and the checks report each of its
  signature records as an explicit by-design skip, never a pass, so a reader
  cannot mistake an unsigned build for a checked one.
- macOS signing goes inside out: Mach-O files are found by their magic bytes,
  symbolic links are never followed or signed, nested bundles are signed
  deepest first and files before bundles at the same depth, the app last, so
  a bundle is always sealed after everything inside it. `--deep` is never
  used to sign (deprecated, and it cannot sign this layout). Each item gets
  `--force --options runtime --timestamp` with upstream's
  `scripts/disable_validation.entitlements`; Mach-O object files cannot be
  signed and are left out. An app without any Mach-O file is an error.
- Notarization runs in two rounds, the apps (zipped with `ditto`) then the
  DMGs: every file is submitted, then waited for. Tool errors are retried,
  `Invalid` or `Rejected` is final and its log is kept, and stapling is
  retried. The Apple ID password reaches `notarytool` through a keychain
  profile written on stdin into the temporary keychain, never as an argument
  of any process; without that keychain the script stops instead of touching
  a user's login keychain.
- The keychain is temporary (in `RUNNER_TEMP`), first in the search list
  while the job runs, and a cleanup step that always runs restores the search
  list and default keychain and deletes it. On GitHub-hosted runners UDP 443
  is blocked with `pf` so the stapler falls back to TCP; never on a
  self-hosted runner (`COSMYX_MACOS_RUNNER`), where `pf` is machine-wide and
  the runner account has no sudo.
- Each DMG is rebuilt from the stapled app with upstream's `create_dmg`
  (volume name from `CFBundleName`), signed with a timestamp, notarized and
  stapled. The last stage fails the step on any problem: deep strict verify;
  for every Mach-O file and bundle a `Developer ID Application:` authority,
  the team of `TEAM_ID`, the hardened runtime, a secure timestamp and no
  `get-task-allow`; Gatekeeper (`spctl`) accepts the apps and the DMGs as
  notarized Developer ID; `stapler validate` passes. An ad-hoc dry run
  (identity `-`) skips what needs Apple.
- The tests run the whole flow with a fake runner on every OS; the tests that
  need the real `codesign` run on macOS and skip elsewhere with that reason
  (signing a macOS app is macOS-only by nature).

### Rules the artifact checks keep

- Each OS collects facts with its own tools behind one interface:
  `facts_windows.ps1` is the only PowerShell and decides nothing; every rule
  lives in Python and is tested on any OS from fact records or a fake runner.
  Tests that need a real tool run on the OS that has it and skip elsewhere
  with their reason.
- A build whose head repository is not this repository, or is unknown, is
  never executed: the AppImage is unpacked with `unsquashfs` at its runtime's
  end instead of `--appimage-extract`, and there is no run and no slice.
  Those checks are skipped by design (`signing_policy.exec_ok`).
- Strict mode (`--strict`) turns every skipped check into a failure, except
  the skips by design: a binary that cannot run on the runner, a fork build,
  no required set for the run, signatures a dev build leaves out on purpose.
  Without that exception a build with an arm64 package could never pass.
- Everything read from an artifact is data: file names, reasons and tool
  output are escaped before they reach the summary and `junit.xml`, and a
  package that cannot be opened is a failure record, so a hostile file name
  can neither forge a result line nor end a job before it writes its records.
- The allowlist (`data/allowlist.json`) lists the binaries that are not ours:
  every entry has a reason and may expire; an unknown key, a missing reason or
  an expired entry fails the check; an entry that matched no file is stale (a
  failure when signatures are enforced). `unsigned-ok` never covers a file the
  build signs by name. It ships empty and is filled from the report of the
  first signed run, through a reviewed pull request.
- macOS: every Mach-O file of each attached DMG has exactly the architectures
  of its package (`lipo -archs`) unless an `arch-exempt` entry covers it.
  Signed builds enforce Developer ID on every DMG: the checks of the signing
  stage above, with `TEAM_ID` as the only secret value the checks read.
- Linux: every ELF file of the x64 AppImage is x86_64; aarch64 checks the
  runtime's machine only.
- Run and slice, where the runner can execute the package: `--help` within
  60 s (a hang or a crash fails; a nonzero exit passes only after a usage
  text), then the slice of the shipped `cosmyx/models/cosmyx_cube.3mf` within
  300 s, judged on `result.json` and the `plate_*.gcode` markers. On macOS the
  executable is the one `CFBundleExecutable` names, and one that resolves
  outside `Contents/MacOS` fails without being run; on Windows a temporary
  copy of the portable folder is run, never the artifact itself. Crashes are
  named (signal, NTSTATUS). Limits live in `data/expectations.json`.
- Windows runs use a pinned Mesa software OpenGL: one `mesa-dist-win` release
  (MIT), its `-release-msvc.7z` asset pinned with its SHA-256, size and the
  hash of each file taken. The files go next to the exe and in `mesa/`, first
  on `PATH`, with `GALLIUM_DRIVER=llvmpipe`, so the CPU renderer is always
  used on runners without a GPU. `--sw-renderer` is never passed (the launcher
  rejects it). A pin moves only to a release at least two weeks old, to stay
  clear of fresh regressions. Mesa never goes into a package.
- Shipped content: every package with a product prefix is named after the
  build tag `<display version>_<short hash>` (the hash a prefix of the built
  commit, 7 characters or more); every translated entry of
  `localization/cosmyx/` reads the same from the shipped catalogues; every
  file of `resources/cosmyx/` ships with the same SHA-256.
- Package names: `package-names` renames what the workflow names (the DMG,
  installer, portable and AppImage) to CosmoSlice, from the feature's
  `package_names.py`; intermediate names upstream's scripts rely on
  (`OrcaSlicer.app` for the macOS combine job, the portable build folder) are
  kept.

## Consequences

- A dev build of a branch without the feature scripts still builds, with
  upstream's names and branding; only a release requires them.
- The Azure federated credential must name the "Cosmyx build" workflow
  (`workflow:Cosmyx build` in its subject), or Windows signing fails at the
  Azure login.
- When upstream changes `scripts/sign_windows.ps1`, the guard and the copy
  test fail until the copy is redone and acknowledged.
- Removing this means deleting the four actions, `scripts/cosmyx/ci/artifact_checks/`,
  `scripts/cosmyx/ci/macos_signing/`, the two PowerShell scripts, their tests,
  the `sign_windows.ps1` guard entry, and the build steps that call them.
