# Windows code signing (Azure Artifact Signing)

Cosmyx Windows builds are Authenticode-signed with Azure Artifact Signing
(formerly Trusted Signing): the portable app, the profile validator, the NSIS
plugins, the installer's payload, the uninstaller and the installer itself.
Every signature is timestamped.

## How it works

| Piece | Role |
|-------|------|
| `.github/actions/cosmyx-sign/action.yml` | `setup`, `sign` and `verify` modes, called from three `# Cosmyx` steps in `build_orca.yml`. |
| `scripts/cosmyx/sign_windows_azure.ps1` | Signs with Jsign (`--storetype TRUSTEDSIGNING`), or checks the signatures with `-Verify`. |
| `scripts/sign_windows.ps1` | Upstream's script; one `# Cosmyx` line hands over to ours when `COSMYX_SIGN_BACKEND` is `azure`. |
| `CMakeLists.txt` (upstream, unchanged) | Wires `scripts/sign_windows.ps1` into the NSIS build when `ORCA_SIGN_KMS_KEY` is defined; `setup` sets it to the sentinel `cosmyx-azure`. |

The build steps, in order:

1. `setup` (before "Build slicer Win"): downloads upstream's pinned Jsign, sets
   up Java, exports `COSMYX_SIGN_*`, `ORCA_SIGN_JSIGN` and the CMake sentinel.
2. `sign` (after the build, before the installer): Azure login with OIDC, an
   access token exported masked as `COSMYX_SIGN_TOKEN`, then signs the shipped
   files. The background cpack reuses them and signs the uninstaller and the
   installer.
3. `verify` (after the installer): checks every file, the installer, its
   payload and the uninstaller a silent install writes. The installer is
   found by `scripts/cosmyx/find_windows_installer.ps1` under any product
   prefix (`OrcaSlicer_` or `CosmoSlice_Windows_Installer_*.exe`); a signed
   build without one fails, except on self-hosted runners, which build none.

Builds that are signed: every "Build all" run of this repository that is
not a pull request and not MIXED, on any branch (DEV, `release/*`,
`integration/*`, any dispatched or pushed branch), when the `AZURE_*` signing
secrets are set (decisions 0098, 0232). Not signed, on purpose, to stay
within the signing quota: the Cosmyx dev build (`cosmyx-dev-build.yml`), pull
requests and MIXED. The artifact checks show those as an explicit skip,
"Windows unsigned by design (dev build / pull request / MIXED, decision
0232)", and still run every other Windows check. `build_all` does not run on
DEV pushes; start it by hand with `just build-all DEV`.

## Signing quota

Azure Artifact Signing bills and caps signatures per month (5000 on the
current plan). Every file signed is one signature; files already signed by
their publisher are left alone. One Windows leg signs:

| What | Signatures | Where the count comes from |
|------|-----------:|----------------------------|
| Portable app (`.exe`, `.dll`, `.pyd` without a signature) | about 60 | A MIXED x64 portable artifact of 2026-11: 75 PE files, 60 unsigned (the app, OCCT `TK*.dll`, FFmpeg, GMP/MPFR, the bundled Python runtime and its `.pyd`). The Microsoft runtime, WebView2 loader, OpenSSL and `uv.exe` are already signed. |
| Profile validator | 1 | `OrcaSlicer_profile_validator.exe`, when the leg builds it. |
| NSIS plugins | 32 | NSIS 3.13 ships 16 `x86-ansi` and 16 `x86-unicode` plugin DLLs, all unsigned; the signed-plugin cache of upstream is keyed on its own certificate and is not used here, so they are signed on every leg. |
| Uninstaller and installer | 2 | Signed by the installer build. |
| **One leg** | **about 95** | |

A "Build all" run builds Windows x64 and arm64, so **one signed run costs
about 190 signatures**. In the 30 days to 2026-12-02 there were 31 "Build all"
runs that would now be signed (dispatches outside MIXED; the scheduled DEV
runs build no Windows package), which is **about 5,900 signatures, above the
5000 quota**. Runs that fail before the signing step cost nothing. To stay
under it: dispatch fewer full builds (the dev build is unsigned and usually
enough to test a branch), or cut the per-run count, for example by caching
the signed NSIS plugins (-64 per run). The count printed by "Cosmyx sign
Windows binaries" (`N of M files to sign`) is the exact figure of a run.

## What to set in GitHub

Repository secrets (Settings, Secrets and variables, Actions, Secrets). These
are the ones the previous Cosmyx pipeline already used, so they are in place.
With none of them set, the build runs unsigned; with only some, the setup step
fails and names the missing ones.

| Secret | Value |
|--------|-------|
| `AZURE_CLIENT_ID` | Application (client) ID of the Entra application. |
| `AZURE_TENANT_ID` | Directory (tenant) ID. |
| `AZURE_SUBSCRIPTION_ID` | Subscription that holds the signing account. |
| `AZURE_TRUSTED_SIGNING_ENDPOINT` | Account endpoint, for example `https://weu.codesigning.azure.net/`. |
| `AZURE_CODE_SIGNING_NAME` | Artifact Signing account name. |
| `AZURE_CERT_PROFILE_NAME` | Certificate profile name. |

Optional repository variables (Variables tab), none needed to sign:

| Variable | Value |
|----------|-------|
| `COSMYX_SIGN_EKU` | Pin: the EKU of our identity validation, `1.3.6.1.4.1.311.97.<...>` (not `.97.1.0`). Stable across certificate renewals; preferred. |
| `COSMYX_SIGN_SUBJECT` | Pin: the certificate subject as Windows prints it, for example `CN=Cosmyx, O=Cosmyx, L=City, C=FR`. |

Without pins, the verify step accepts any Artifact Signing certificate
(decision 0099). Each run prints `Signer of the files named directly: Subject
'...', EKU ...` in "Cosmyx verify Windows signatures": copy the
`1.3.6.1.4.1.311.97.` EKU other than `.97.1.0` into `COSMYX_SIGN_EKU`, or the
subject into `COSMYX_SIGN_SUBJECT`.

## What to set up in Azure

The account, the certificate profile, the Entra application and its role come
from the previous pipeline. What changes is the OIDC subject. The repository's
OIDC subject template is set to the claims `repository_owner_id`,
`repository_id` and `workflow`, so the token of a job names the workflow that
runs it, not the branch (decision 0098). For a reusable workflow such as
`build_orca.yml`, `workflow` is the name of the calling workflow: "Build all".
Only "Build all" signs Windows (decision 0232), so one credential covers every
signed branch, and none is needed per branch.

1. In Entra ID, open the application whose client ID is `AZURE_CLIENT_ID`,
   then Certificates & secrets, Federated credentials, Add credential,
   scenario "Other issuer":
   - Issuer `https://token.actions.githubusercontent.com`
   - Subject identifier
     `repository_owner_id:94719957:repository_id:677761253:workflow:Build all`
     (exactly, with the space in the workflow name)
   - Audience `api://AzureADTokenExchange`
2. No credential for "Cosmyx dev build": the dev build never signs Windows.
   Older credentials (per branch, `environment:azure-signing`) no longer match
   any token and can be deleted.
3. Check that the application still has the role "Artifact Signing
   Certificate Profile Signer" (formerly "Trusted Signing Certificate Profile
   Signer") on the certificate profile or the signing account.
4. Check the template with
   `gh api repos/Cosmyx/OrcaSlicer/actions/oidc/customization/sub`: it must
   show `use_default: false` and the three claims above. A token whose subject
   does not match fails "Log in to Azure" with `AADSTS70021`.

Security: the subject names the repository by its numeric IDs (a renamed or
re-created repository does not match) and the workflow by its name. Anyone
with write access can push a branch whose "Build all" runs and signs, and can
change that workflow on their branch; signing is therefore as trusted as
write access to the repository. Pull requests from forks get no OIDC token and
no secrets, and pull requests are never signed anyway.

## Checking locally

- `just test-scripts` runs the Pester tests of the script (when `pwsh` is
  installed) and the checks of the workflow and action wiring.
- `just sign-dryrun <path>` prints the Jsign command and the files that would
  be signed. It needs `COSMYX_SIGN_ENDPOINT`, `COSMYX_SIGN_ACCOUNT`,
  `COSMYX_SIGN_PROFILE` and `ORCA_SIGN_JSIGN` in the environment (any values).

## Decisions

0090 Jsign backend, 0092 token resource, 0094 token lifetime, 0095 upstream
hooks, 0097 tests, 0098 settings from secrets and OIDC by workflow (supersedes
0091 and 0093), 0099 verify by Artifact Signing EKU (supersedes 0096), 0232
which builds sign Windows (the signing quota).
