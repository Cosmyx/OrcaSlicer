# Packages changelog

What the `brand/rename-packages` branch brings to the package names, newest
first. One dated entry per change, in plain words.

## 2026-12-15

- Every package is named CosmoSlice: the Windows executable `CosmoSlice.exe`
  (command alias `cosmoslice.exe` in the MSIX), the installer, portable zip,
  MSIX, `CosmoSlice.app` and its DMG (volume CosmoSlice), the AppImage, the
  Flatpak bundle, and every CI artifact (`CosmoSlice_...`). The app key and
  data folder, `OrcaSlicer.conf`, the bundle id, the Linux binary
  `orca-slicer` and the Flatpak id stay OrcaSlicer.
- The renaming is a build step (`cosmyx-src/packages/rename_packages.py` in
  `cosmyx_steps.py`, after the rename step), so the build scripts and CMake
  write the CosmoSlice names; the workflows upload, sign and pack them under
  the name the step reports.
- A guard fails the build if the AppImage launcher name and the file made
  from it disagree, if a packaging name the build scripts hand to each other
  is left inconsistent, if a name that must stay OrcaSlicer changes, or if a
  row of the table no longer applies.
- The unsigned macOS app is sealed ad hoc and verified before it goes into
  its DMG, so macOS no longer reports it as damaged.
- Its table, step script and tests live in `cosmyx-src/packages/`.
