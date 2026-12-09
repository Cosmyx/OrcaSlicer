# Twin CI for upstream v2.5.3

`ci/cosmyx-dev` is the CI that the `DEV` target replays, here pinned to the
upstream tag `v2.5.3` (commit `40c05129f566`). It is `ci/cosmyx` adjusted to that tag
([twin CI branches](upstream-sync.md#twin-ci-branches)). This page lists the
differences between upstream `main` (as reviewed by `ci/cosmyx`) and `v2.5.3`
that matter to the Cosmyx CI, and what the twin does about each one.

## Adjusted on the twin

| Upstream difference | `main` | `v2.5.3` | Twin |
|---|---|---|---|
| Preset caches on Linux | `build_linux.sh -P` ships them into the package before `-i` packs the AppImage | no `-P`; `build_orca.yml` unpacks the AppImage, runs `build_preset_cache.sh` on it and on `build/package`, then packs it again | `Package Linux AppImage` runs `build_linux.sh -isrlL`, then v2.5.3's `Build system preset cache (Linux)` step, before the regression tests and the upload |
| libstdc++ assertions | `SLIC3R_GLIBCXX_ASSERTIONS` CMake option, set by `build_orca.yml` | no such option | `ORCA_EXTRA_BUILD_ARGS` dropped from the Linux build and packaging steps |
| `scripts/sign_windows.ps1` | `ORCA_SIGN_REUSE` record, signed files copied by the installer hook | no reuse | the copy is v2.5.3's file plus the Azure dispatch line; the Azure script keeps its own reuse, and `Create installer Win` passes `ORCA_SIGN_REUSE` (marked `# Cosmyx`) |
| Windows installer | built in the background (`Start installer Win`, `Finish installer Win`) while the zip is packed | `Create installer Win` in the foreground, the zip packed after the signature checks | v2.5.3's order |
| Signed NSIS plugin cache | `Restore`/`Save signed NSIS plugins`, `cert-id` output | absent | absent (upstream's own signing path, which never runs on the fork) |
| Windows artifact suffix | `_msvc` for a cl build | none | none: the Cosmyx build is clang only |
| macOS pull request DMGs | per-arch DMG on `pull_request`, bundle packed otherwise | bundle always packed | bundle always packed (the Cosmyx build never runs on `pull_request`) |
| Guard state | blobs and tree of `main` | blobs and tree of the tag | `upstream-github.json` pinned to `v2.5.3` (`upstream.branch` is the tag); the guard code is shared with `ci/cosmyx` |

## Same on both, checked

- `build_linux.sh` keeps the flags the CI uses (`-d -r -l -L -t -s -i -u`),
  the `-t` (tests only) and `-s` (slicer and package) split, and builds the
  named targets `OrcaSlicer`, `OrcaSlicer_profile_validator`,
  `generate_system_cache` and `tests/all`, so the Linux compile, Catch2 and
  packaging split works unchanged.
- Identical files: `build_release_macos.sh`, `build_win.bat`,
  `scripts/build_preset_cache.bat`, `scripts/retry.sh`,
  `scripts/create_dmg.sh`, `scripts/check_appimage_libs.sh`,
  `scripts/linux.d/debian`, `.github/actions/apt-install-deps/action.yml`,
  `.github/workflows/build_deps.yml`, the GMP and MPFR recipes.
- `scripts/build_preset_cache.sh` differs only inside its pruning; its
  arguments are the same. `scripts/run_unit_tests.sh` differs by a comment.
- The CMake signing hook (`ORCA_SIGN_KMS_KEY` wiring `scripts/sign_windows.ps1`
  into NSIS) is the same.
- macOS display tests: `unit-tests-prepare` reads the same
  `SKIP("This test needs a display ...")` guard. On `v2.5.3` it finds one
  guard, which keeps one Catch2 case off a Mac without a screen
  (`JPEG texture decoding coexists with thumbnails and video frames`, in
  `tests/slic3rutils/test_timelapse_codecs.cpp`); `main` has more. The
  `display-tests-macos` job runs it on a GitHub-hosted Mac, unchanged.
- The artifact checks (`artifact_checks/`) are shared: the AppImage is run and
  the NSIS installer silently installed from absolute paths, `/D=` last and
  unquoted, on both bases. The seven artifacts keep the same names.
- The replayed CI code (`scripts/cosmyx/ci/`, `build.yml`, the sync and its
  targets file, the allowed decisions) is identical to `ci/cosmyx`; only the
  adaptation commits above differ.

## Differences that do not reach the CI

- `deps/`: `main` makes OpenVDB optional and changes the OpenSSL, CURL and OCCT
  recipes. The deps cache key hashes `deps/`, so the two bases keep separate
  deps caches.
- `scripts/ci_deps_cache.sh`: `main` also reads `WORKFLOW_REF`; the Cosmyx CI
  does not call it.
- `tests/CMakeLists.txt`: `main` adds the automation tests and fails a Catch2
  case without assertions; `v2.5.3` runs fewer test cases.
- `OrcaSlicer_profile_validator`: `main` adds a profile library export the
  Cosmyx CI does not use.
- `unit_tests.yml`: `main` adds Windows crash dumps; the Cosmyx copy never took
  those lines.

## What only a real build proves

- The Linux AppImage repacked by `appimagetool` after the preset caches, on
  both arches.
- The external slicer regression tests, cloned at the tip of their own
  repository, against the `v2.5.3` engine.
- The Azure-signed Windows installer with the foreground `cpack` and the
  reused signatures.
- The `v2.5.3` deps build on every OS, since its cache starts empty.
- The display test kept off the self-hosted Mac, run from the uploaded bundle
  on the hosted Mac against the `v2.5.3` build.
