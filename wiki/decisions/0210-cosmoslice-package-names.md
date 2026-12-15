# 0210. Every package a user sees is named CosmoSlice

## Status

Accepted. Carries the decision of the same number from the archived
branding engine, reworded for the step list of decision 0267. Amends
decision 0132, which kept the package and executable file names.

## Context

The rename step (decision 0132) names the application CosmoSlice but keeps
every file name: `orca-slicer.exe`, the installer, portable, MSIX, DMG,
AppImage and Flatpak files, `OrcaSlicer.app` and the CI artifacts. Every one
of them should say CosmoSlice. No upstream line is committed (zero
conflict), what the build or the CI reads by name must keep working, and the
workflows cannot be changed by a step, since GitHub reads them before the
checkout.

## Decision

- `cosmyx-src/packages/rename_packages.py`, a step of `cosmyx_steps.py` run
  after the rename, applies the patch rows of `cosmyx-src/packages/packages.json`
  with the rename's patch-row code: the Windows `OUTPUT_NAME` and
  `OriginalFilename`, the new-instance start (`Process.cpp` starts the
  running executable by its own file name), the network library lookup
  (`BBLNetworkPlugin.cpp`, name and length), `CPACK_PACKAGE_FILE_NAME`, the
  NSIS icon and shortcuts, the MSIX `Executable`, alias and script check, the
  macOS bundle copies of `build_release_macos.sh`, and the AppImage file
  `APP_IMAGE` with its move in `build_linux_image.sh.in`. The build scripts
  then write CosmoSlice-named files.
- The workflows are hand edits marked `# Cosmyx`: a step right after the
  steps writes `PKG`, the package name the tree carries, to the job's
  environment, and every upload, signing, DMG and deploy path or artifact
  name uses it. Orca's nightly asset names keep the upstream prefix. The
  Flatpak job, which runs no step, takes `PKG` from the repository.
- The unsigned macOS app is sealed ad hoc and verified before its DMG.
- Kept: the app key, data folder, `OrcaSlicer.conf`, `CFBundleExecutable`,
  the bundle, Flatpak and MSIX application ids, `CPACK_PACKAGE_NAME`, the
  upstream install folder and registry key lines (their values are
  overridden by decision 0182), the Linux binary `orca-slicer`,
  `OrcaSlicer.dll`, the portable and build folders named `OrcaSlicer`, the
  profile validator, and `build_win.bat`.
- Guards, run by the step and on their own with `--check`: a row that no
  longer applies, an AppImage launcher name that differs from the file made
  from it, a packaging name the build scripts hand to each other left
  inconsistent, package names that differ between OSes, or a kept name that
  changes, fails the build.

## Consequences

- A user sees CosmoSlice on every file downloaded, installed or run, and in
  every CI artifact.
- An upstream change to one of these lines fails the step until its row is
  updated, instead of shipping half-renamed packages.
- Removing it means deleting the step line, `cosmyx-src/packages/`, the
  "Name the Cosmyx packages" and "Seal the unsigned macOS app" steps, and
  reverting the `${{ env.PKG }}` names of the workflows to `OrcaSlicer`; the
  packages are named OrcaSlicer again.
