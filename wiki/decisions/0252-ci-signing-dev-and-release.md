# 0252. CI signing in dev and release, and the build's own checks

## Status

Accepted.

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
  checks of decision 0148: the translations check imports `parse_po` from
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
  for the `checks` job.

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
