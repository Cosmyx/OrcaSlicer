# Version changelog

Feature `version`, pull request [#158](https://github.com/Cosmyx/OrcaSlicer/pull/158).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: the patch number lives in `cosmyx-src/version/patch.txt` (`8`); Orca's version comes from
`version.inc`. A build step (`cosmyx-src/version/set_cosmyx_version.py` in `cosmyx_steps.py`) writes the version into
the built tree; the git tree keeps upstream's lines. The step fails if one of the lines it rewrites is no longer found
exactly once. Its step script, its tests and its Catch2 tests live in `cosmyx-src/version/`; the C++ helpers are in
`src/slic3r/GUI/Cosmyx/CosmyxVersion.hpp`.

## 1.0.0 - 2026-12-15 {#v1-0-0}

For CosmoSlice 2.5.3.8.

### New {#v1-0-0-new}

- The CosmoSlice version is written like the release tag, `2.5.3.8` for tag `v2.5.3.8`. It is Orca's version
  followed by the Cosmyx patch number, and replaces the `2.5.2-8` form of the earlier builds.
- The About dialog, the splash screen and the network test and troubleshoot dialogs show the CosmoSlice version, and
  the update check compares it with the latest release. The update popup and "Skip this Version" show and store the
  tag as written (`2.5.3.8`, not `2.5.308`), and a skipped version is compared by number, so `2.5.3.10` comes after
  `2.5.3.9`.
- The packages are named after the CosmoSlice version: DMG, portable zip, Windows installer, MSIX file and AppImage.
- 3MF, preset and project files keep Orca's version (`2.5.3`), so OrcaSlicer still opens them without calling them
  newer. The macOS bundle version stays Orca's as well.
