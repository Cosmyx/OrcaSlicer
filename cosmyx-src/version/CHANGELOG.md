# Version changelog

What the `app/set-cosmyx-version` branch brings to the CosmoSlice version,
newest first. One dated entry per change, in plain words.

## 2026-12-17

- Its Catch2 tests compile the nanosvg implementation, so they link.

## 2026-12-16

- Copies the Windows DLLs next to its Catch2 tests, so they run on Windows.
- Fixes the build of the version tests: they no longer ask Catch2 to print a
  parsed version it cannot show.

## 2026-12-15

- The CosmoSlice version is written like the release tag: Orca's version
  followed by the Cosmyx patch number, `2.5.3.8` for tag `v2.5.3.8`. It
  replaces the `2.5.2-8` form of the earlier builds.
- It is what the About dialog, the splash screen, the network test and
  troubleshoot dialogs show, and what the update check compares with the
  latest release. The update popup and "Skip this Version" show and store the
  tag as written (`2.5.3.8`, not `2.5.308`), and a skipped version is compared
  by number, so `2.5.3.10` comes after `2.5.3.9`.
- The packages are named after it too: DMG, portable zip, Windows installer,
  MSIX file and AppImage.
- 3MF, preset and project files keep Orca's version (`2.5.3`), so OrcaSlicer
  still opens them without calling them newer. The macOS bundle version stays
  Orca's as well.
- The patch number lives in `cosmyx-src/version/patch.txt` (`8`); Orca's
  version comes from `version.inc`. A build step
  (`cosmyx-src/version/set_cosmyx_version.py` in `cosmyx_steps.py`) writes the
  version into the built tree; the git tree keeps upstream's lines. The step
  fails if one of the lines it rewrites is no longer found exactly once.
- Its step script, its tests and its Catch2 tests live in
  `cosmyx-src/version/`; the C++ helpers are in
  `src/slic3r/GUI/Cosmyx/CosmyxVersion.hpp`.
