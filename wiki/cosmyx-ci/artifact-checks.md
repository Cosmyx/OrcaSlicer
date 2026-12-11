# Artifact checks and smoke run

The `checks-<os>` jobs of the Cosmyx build (`.github/workflows/build.yml`) inspects
the packages the same run built, one job per built OS, after they are
uploaded: signatures, installer payload, architectures, ELF files, the build
tag in the names, the shipped translations and models, the required set; then
it runs the app and slices a sample model. A failure fails the run. Decision
0252: same run, signing by mode, and the rules the checks keep.

## Commands

The leg downloads the run's artifacts into `artifacts/<artifact name>/` and
runs, from the checkout of the built commit:

```text
just -f scripts/cosmyx/ci/justfile artifact-checks --os <windows|macos|linux> --mode <dev|release> --artifacts artifacts --out out
just -f scripts/cosmyx/ci/justfile smoke --os <windows|macos|linux> --artifacts artifacts --out out
```

| Option | Command | Meaning |
|---|---|---|
| `--os` | both | the OS whose packages are checked; other folders are ignored |
| `--mode` | `artifact-checks` | the build mode, which sets the signing rules (below) |
| `--strict` | `artifact-checks` | a check skipped for another reason than design fails |
| `--head-sha` | `artifact-checks` | the built commit, for the names check (default: `HEAD` of the checkout) |
| `--tools` | `artifact-checks` | the checkout holding `scripts/cosmyx` (default: this checkout) |
| `--subject` | both | the checkout of the built commit (default: this checkout) |
| `--no-install` | `artifact-checks` | never run the Windows installer (`smoke` never does) |
| `--work`, `--step-summary` | both | scratch folder; summary file (default `$GITHUB_STEP_SUMMARY`) |

`artifact-checks` writes to `out/check/`, `smoke` to `out/smoke/`: the records
(`report-*.jsonl`), `junit.xml`, `report.md`, and for `artifact-checks`
`SHA256SUMS` and `manifest.json`. Each appends its report to the step summary
under `### Checks: <os> packages` and exits 1 when a check fails.

Environment the leg passes: `COSMYX_HAS_<SECRET>` set to
`${{ secrets.<SECRET> != '' }}` for the six Azure and the seven Apple secrets
(only whether each is set reaches the script), `COSMYX_MAC_TEAM_ID` (the
`TEAM_ID` secret, macOS leg only, compared with the signatures),
`COSMYX_SIGN_SUBJECT` and `COSMYX_SIGN_EKU` (optional Windows pins),
`COSMYX_MESA_CACHE` (Windows: cached Mesa archive). The Linux leg installs
`xvfb`, `squashfs-tools` and the app's runtime libraries first.

## Signing modes

| Build mode | Windows | macOS |
|---|---|---|
| `dev` | `unsigned-by-design`: every signature record is an explicit skip naming decision 0252; the other Windows checks still apply | `enforce` when the seven Apple secrets are set, else `not-configured` |
| `release` | `enforce`; secrets missing: the check fails | `enforce`; secrets missing: the check fails |

In `enforce` mode Windows files must be signed by our Artifact Signing
identity (the Artifact Signing and code signing EKUs, plus the optional pins)
and timestamped, or be vendor files of the allowlist; macOS apps, Mach-O files
and DMGs must carry the `TEAM_ID` Developer ID with the hardened runtime and a
secure timestamp, be notarized, stapled and accepted by Gatekeeper.

## What is checked

- **Required set**: every package of the checked OS: Windows x64 and arm64
  portable and installer, the universal DMG, the Linux x86_64 and aarch64
  AppImages, exactly one package each (seven for `os=all`). A slot holding
  two packages (for example an `OrcaSlicer_` and a `CosmoSlice_` portable)
  fails and names both. MSIX, PDB, Flatpak and the profile validators are not
  built.
- **Windows**: every PE file of the portable folders, the installer, its
  payload (7-Zip 23.01 or newer) and the uninstaller a silent install writes
  (x64, installed with an absolute `/D=` under the work folder, last and
  unquoted even with spaces, as NSIS requires); the payload matches the portable folder file for file.
- **macOS**: every Mach-O file of each mounted DMG has the family's
  architectures and a valid signature; the Developer ID rules above.
- **Linux**: every ELF file of the x86_64 AppImage is x86_64; the aarch64
  AppImage's runtime is aarch64. Every `.AppImage` of an artifact is checked
  (unpacked, run and sliced on x86_64); an artifact holding more than one
  fails and names them all.
- **Every OS**: names carry `<display version>_<short hash>` (the display
  version comes from `scripts/cosmyx/cosmyx_version.py --root <subject>
  version`, run as a program; a failure of that script fails the check), the
  Cosmyx translations read the same from the shipped catalogues, and the files
  of `resources/cosmyx/` are shipped unchanged. A part whose sources are not on
  the built branch is skipped and says so.
- **Translations**: each entry of `cosmyx-src/trad/<lang>.jsonl` of the built
  commit must read the same from the shipped
  `i18n/<lang>/OrcaSlicer.mo`, looked up with its `msgctxt` when it has one;
  each plural form is read through a count the catalogue's plural rule maps to
  it. The check reads the jsonl lines itself (the header line of a new
  language carries no entry) and never runs `trad.py`: the build already
  refused a malformed file, so a line that is not JSON fails here too. A
  language with entries but no shipped `.mo` fails; a language whose file is
  empty is not checked; without `cosmyx-src/trad/` or any entry, the check is
  skipped.

## Smoke run

`smoke` runs `<app> --help` (60 s) and slices the shipped
`cosmyx/models/cosmyx_cube.3mf` (300 s, G-code header, config block, feature
types and at least 100 `G1` moves): the x64 portable folder on Windows with the
pinned Mesa software OpenGL (decision 0252), the app of the mounted universal
DMG on macOS, the unpacked x86_64 AppImage under `xvfb-run` on Linux. A crash is
named from its signal or NTSTATUS code. The arm64 and aarch64 packages are not
run on the x64 runners (skipped by design). A package the checks could not
open fails the smoke run with that reason, never a silent pass.

## Allowlist

`scripts/cosmyx/ci/artifact_checks/data/allowlist.json` lists the binaries
that are not ours (decision 0252): `vendor` entries (path glob and publisher
subject), `unsigned-ok` for an unsigned file the build cannot sign,
`arch-exempt` for a macOS file with fewer architectures, each with a reason
and an optional `expires` date. Stale entries fail in `enforce` mode. It
ships empty: the first signed release lists the vendor files to add.

## Updating the Mesa pin

The pin is `mesa_win` in `data/expectations.json`: `version`, `url` of the
`mesa3d-<version>-release-msvc.7z` asset, its `sha256` and `size`, and the
SHA-256 of each file taken from the archive. Pick a release at least two weeks
old with no OpenGL regression reported for the MSVC x64 build, hash the
archive and the three files, update the pin and record a decision that
updates the Mesa rule of 0252.

## Checking a run by hand

```text
just -f scripts/cosmyx/ci/justfile artifact-checks-local --run-id <id> --build-mode <dev|release>
```

runs `artifact_checks/cli.py local`: it downloads a finished run's artifacts
for the host OS (read-only `gh` calls), takes the built commit's data files
from the local git history and runs that OS's checks there
(`build/cosmyx/artifacts/<id>/out/report.md`).
`--build-mode` is the run's `mode` input and is required: the run object the
API returns does not carry it, and the checks never guess it from the branch
or the workflow name, so `local` and `resolve` without it stop with exit code
2. It cannot read the secrets: set `COSMYX_HAS_<SECRET>=true` for the secrets
the run had.

## Code

`scripts/cosmyx/ci/artifact_checks/`: `cli.py` (entry point), `inventory.py`
(families, required set, names), `signing_policy.py` (modes), `allowlist.py`,
`policy_windows.py` with `facts_windows.ps1`, `macos.py`, `linux.py`,
`slice.py`, `smoke_native.py`, `mesa_win.py`, `content.py`, `report.py`; data
in `data/`. Tests: `scripts/cosmyx/ci/tests/test_artifact_checks_*.py`,
`test_breaker_*.py` and `artifact_checks_windows.Tests.ps1`, run by
`just -f scripts/cosmyx/ci/justfile test`.
