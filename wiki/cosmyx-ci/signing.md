# Packaging and signing

What the Cosmyx build (`.github/workflows/build.yml`) does to its packages
between the checkout and the upload, through four composite actions. Which
packages are built and uploaded is in [build.md](build.md); the checks run on
them afterwards are in [artifact-checks.md](artifact-checks.md).

| Action | When | What |
|---|---|---|
| `prepare` | right after the checkout, every OS | build-time edits: Cosmyx translations, branding, hidden from `git diff`; branding mode |
| `package-names` | after packaging (`mac-app`, `windows`, `linux`) | renames the packages to CosmoSlice and outputs their names and paths |
| `sign-macos` | on the universal app, dev and release | Developer ID signing, notarization, stapling, DMG rebuilt and verified |
| `sign-windows` | release only (`setup`, `sign`, `verify`) | Azure Artifact Signing of the shipped files and the installer |

## Signing policy

| Mode | macOS | Windows |
|---|---|---|
| `dev` | signed and notarized | unsigned by design |
| `release` | signed and notarized | signed |

Windows is signed in release mode only because Azure Artifact Signing counts
every signature against a monthly quota. macOS has no quota. A release whose
signing secrets are missing fails its checks (`a release build is signed, but
these secrets are not set: ...`): a release is never published unsigned
(decision 0252).

## Feature scripts the actions call

The build-time edits and the package names are code of the feature branches,
not of the CI: `scripts/cosmyx/trad.py`, `scripts/cosmyx/branding/cli.py`,
`scripts/cosmyx/worktree_clean.py` and `scripts/cosmyx/package_names.py`. The
actions run them as programs, never import them, and only when the built
branch has them:

- dev mode: a missing script is skipped with a notice and the summary line
  `Skipped: <path> is not on this branch`; the build goes on with upstream's
  names and branding;
- release mode: a missing script fails the step and names the file. Build a
  release from the integration branch, which carries them.

Both actions take an optional `mode` input (`dev` by default). `prepare` also
takes `trad-dir`, the folder of the translations the plan job built (empty:
none copied), and exports `COSMYX_PYTHON` for the later Cosmyx steps.

### Translations, built once

The Cosmyx translations (`cosmyx-src/trad/<lang>.jsonl`) are built once per
run, on Linux, in the plan job of `build.yml` (decision 0258): it installs
gettext, runs `build-plan trad`, which calls `prepare.py --trad-out DIR`, and
uploads DIR as the artifact `cosmyx-trad`. `prepare.py --trad-out` runs
`trad.py check` then `trad.py build --out DIR`; trad.py writes
`DIR/<lang>/OrcaSlicer_<lang>.po` (the Cosmyx entries merged over Orca's
catalogue, Cosmyx first) for every language with entries, and
`DIR/trad.json`, `{"languages": [...]}`. Without `trad.py`, a dev build writes
an empty `trad.json` with a notice, a release fails. Every build leg downloads
`cosmyx-trad` before `prepare`, which copies the listed catalogues in (step 3
below). One gettext builds them, so the three OS compile the same `.po` files
(each leg compiles its `.mo` files with its own `msgfmt`), and a bad
translation fails the run before any deps or app job.

### Prepare, in order

`prepare.py` (decision 0256) first restores the committed tree: a runner
that keeps its workspace (the self-hosted Mac) still holds the files an
earlier run edited and hid with skip-worktree, so every skip-worktree bit is
cleared and those files are checked out of `HEAD` (a git failure fails the
step with an error). It does this itself, since `worktree_clean.py` may be
absent. The build jobs also clear the bits before their checkout (see
[build](build.md)). Then it runs, each step only when the branch has its
script:

1. Branding mode, exported as `COSMYX_BRAND_MODE` to the steps below and,
   through `GITHUB_ENV`, to the rest of the job: `strict` in release mode,
   whatever was set before; in dev mode the output of
   `scripts/cosmyx/branding/cli.py mode`: its last line, `strict` or
   `tolerant` (undecodable bytes in earlier log lines are replaced, not
   fatal). Anything else, a non-zero exit or no answer within 60 seconds
   fails. A branch without the branding engine leaves it unset. A
   `GITHUB_ENV` that cannot be written fails the step with an error.
2. The fast tests of the scripts (`COSMYX_TEST_PROFILE=prepare`):
   `test_worktree_clean.py` and `test_branding_*.py`, each file only when
   present. A failure stops before any edit. The translation tests
   (`test_trad.py`) need gettext and run in the tests job instead, where
   `COSMYX_REQUIRE_GETTEXT=1` on Linux turns a missing gettext into a failure.
3. With `trad-dir`: the catalogues of every language listed in its
   `trad.json` are copied into `localization/i18n/<lang>/` (a language Orca
   lacks gets its folder); Orca's `run_gettext` compiles them with the rest.
   A missing or malformed `trad.json`, a name that is not a language code, or
   a listed language without a `.po` fails the step. Languages Cosmyx lacks
   are left as Orca ships them.
4. `branding/cli.py apply --ci`.
5. `worktree_clean.py hide`, last, so every edit above is hidden from
   `git diff`. A new language folder is untracked: the next checkout's clean
   removes it.

A release fails at the first missing script in this order: a tree without
the branding engine fails before the branding.

`package-names` never uploads nor deletes an artifact: the build uploads the
seven packages itself. Its outputs are `dmg_name`/`dmg_path` (stage `mac-app`,
which also runs the script's `mac-upload` stage), `portable_name`/`portable_path`
and `installer_name`/`installer_path` (`windows`), `appimage_name`/`appimage_path`
(`linux`); they are empty when the script is absent.

## macOS

`sign-macos` takes the seven Apple secrets as inputs (a step's `if:` cannot
read secrets). None set: signing is off with a notice. Some set: the step
fails and names the missing ones. All set: a temporary keychain is made, the
apps of `apps-dir` are signed inside out, notarized and stapled, the DMGs
rebuilt under the same names, signed, notarized and stapled, then verified.
The keychain, the user's keychain search list and the `pf` rule (hosted runners
only) are restored by a cleanup step that always runs. Notary logs are kept as
an artifact on failure.

| Secret | Input |
|---|---|
| `BUILD_CERTIFICATE_BASE64` | `certificate-base64` |
| `P12_PASSWORD` | `p12-password` |
| `KEYCHAIN_PASSWORD` | `keychain-password` |
| `MACOS_CERTIFICATE_ID` | `certificate-id` |
| `APPLE_DEV_ACCOUNT` | `apple-id` |
| `APP_PWD` | `app-password` |
| `TEAM_ID` | `team-id` |

The script behind it is `scripts/cosmyx/ci/macos_signing/cli.py`. It reads
every secret from the environment, never from its command line. On a Mac:

- `just -f scripts/cosmyx/ci/justfile sign-macos dryrun <path/to/App.app>`
  signs a copy ad hoc and verifies it;
- `just -f scripts/cosmyx/ci/justfile sign-macos status` lists the signing
  step (`Cosmyx sign and notarize macOS`) of the latest Cosmyx build runs.

## Windows

`scripts/sign_windows.ps1` is upstream's, and CMake wires it into the NSIS
installer build when `ORCA_SIGN_KMS_KEY` is defined. It is never edited in
git. `.github/actions/sign-windows/sign_windows.ps1` is a copy of it, whole,
plus one line after `$ErrorActionPreference = 'Stop'` that hands over to
`scripts/cosmyx/ci/sign_windows_azure.ps1` when `COSMYX_SIGN_BACKEND` is
`azure`. The build copies it over the workspace file before the `setup` step;
`setup` fails when the hook is missing. `.github/cosmyx/upstream-github.json`
tracks upstream's file, so the upstream guard fails when upstream changes it:
copy the new upstream file into the action folder, add the line again, then
acknowledge it. `test_sign_actions.py` checks that the copy is exactly
upstream's file plus that line.

- `setup`: checks the six Azure secrets (none: unsigned with a notice; some:
  fails), checks the hook, downloads the pinned Jsign (`JSIGN_VERSION`,
  `JSIGN_SHA256` from the job environment), sets up Java and exports the
  signing environment with the `ORCA_SIGN_KMS_KEY` sentinel.
- `sign`: logs in to Azure with OIDC (the job needs `id-token: write`), exports
  a masked access token for the background installer build and signs the
  shipped files.
- `verify`: checks the shipped files, the installer, its payload and the
  uninstaller a silent install writes; a missing installer fails unless
  `require-installer` is `false`.

| Secret or variable | Input |
|---|---|
| `AZURE_TRUSTED_SIGNING_ENDPOINT` | `endpoint` |
| `AZURE_CODE_SIGNING_NAME` | `account` |
| `AZURE_CERT_PROFILE_NAME` | `certificate-profile` |
| `AZURE_CLIENT_ID` | `client-id` |
| `AZURE_TENANT_ID` | `tenant-id` |
| `AZURE_SUBSCRIPTION_ID` | `subscription-id` |
| `COSMYX_SIGN_SUBJECT` (variable, optional pin) | `subject` |
| `COSMYX_SIGN_EKU` (variable, optional pin) | `eku` |

### Azure: the federated credential names the workflow

The repository's OIDC subject template carries the claims
`repository_owner_id`, `repository_id` and `workflow`, so the token names the
workflow that runs the job. The signing job now runs in "Cosmyx build", so the
Entra application whose client ID is `AZURE_CLIENT_ID` needs a federated
credential (issuer `https://token.actions.githubusercontent.com`, audience
`api://AzureADTokenExchange`) with the subject
`repository_owner_id:<owner id>:repository_id:<repository id>:workflow:Cosmyx build`.
Without it, "Log in to Azure" fails with `AADSTS70021`. The credential of
"Build all" can be deleted once that workflow is gone.

## Removing it

Remove the action folders, `scripts/cosmyx/ci/macos_signing/`,
`scripts/cosmyx/ci/sign_windows_azure.ps1`,
`scripts/cosmyx/ci/find_windows_installer.ps1`, their tests, the
`sign_windows.ps1` entry of `upstream-github.json`, and the steps of the build
that call them.

## Decisions

0252: signing in dev and release, the package names, and the rules the Windows
and macOS signing keep.
