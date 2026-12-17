# Packages changelog

Feature `packages`, pull request [#152](https://github.com/Cosmyx/OrcaSlicer/pull/152).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: the renaming is a build step (`cosmyx-src/packages/rename_packages.py` in `cosmyx_steps.py`, after the
rename step), so the build scripts and CMake write the CosmoSlice names; the workflows upload, sign and pack them under
the name the step reports. A guard fails the build if the AppImage launcher name and the file made from it disagree, if
a packaging name the build scripts hand to each other is left inconsistent, if a name that must stay OrcaSlicer changes,
or if a row of the table no longer applies. An unsigned macOS build is sealed ad hoc and verified before it goes into
its DMG, so macOS does not report it as damaged. Its table, step script and tests live in `cosmyx-src/packages/`.

## 1.0.0 - 2026-12-15 {#v1-0-0}

For CosmoSlice 2.5.3.8.

### New {#v1-0-0-new}

- Every package is named CosmoSlice. That covers the Windows installer, portable zip and MSIX, `CosmoSlice.exe`
  (`cosmoslice.exe` from the MSIX command alias), `CosmoSlice.app` and its DMG (volume CosmoSlice), the AppImage, the
  Flatpak bundle and every CI artifact (`CosmoSlice_...`). The app key and data folder, `OrcaSlicer.conf`, the bundle
  id, the Linux binary `orca-slicer` and the Flatpak id stay OrcaSlicer.
