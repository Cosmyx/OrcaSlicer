# Package names

The rename step ([rename.md](rename.md)) names the application CosmoSlice but
keeps every file name. The packages step renames those too: every file a
user downloads, installs or runs, and every CI artifact, is named CosmoSlice
(decision 0210). Like the rename, it runs from `ci.py` on the build's fresh
checkout (a line of `cosmyx_steps.py`, right after the rename line, decision
0267), and the build commits the result locally, never pushed.

```sh
python3 cosmyx-src/packages/rename_packages.py [--root DIR]   # apply, then check
python3 cosmyx-src/packages/rename_packages.py --check        # check only
```

Everything sits in `cosmyx-src/packages/`: the table `packages.json`, the step
script `rename_packages.py`, its tests (`python3 -m unittest discover -s
cosmyx-src/packages -p 'test_*.py'`) and `CHANGELOG.md`. The table has the
format of the rename's `patches.json`, and the step applies it with the
rename's own code, so the two features share one patch-row machinery. It is
a separate feature because it changes what the workflows must look for.

## What is renamed

| OS | File | Named by |
|----|------|----------|
| Windows | `CosmoSlice.exe` (portable, installer, MSIX) | `OUTPUT_NAME`, version resource, `Process.cpp`, `BBLNetworkPlugin.cpp` rows |
| Windows | `CosmoSlice_Windows_Installer_V<ver>_<arch>.exe`, shortcuts | `CPACK_PACKAGE_FILE_NAME`, `CPACK_PACKAGE_EXECUTABLES`, `CPACK_CREATE_DESKTOP_LINKS`, `CPACK_NSIS_INSTALLED_ICON_NAME` rows |
| Windows | MSIX executable and alias `cosmoslice.exe` | `AppxManifest.xml` and `build_msix.ps1` rows |
| Windows | `CosmoSlice_Windows_<ver>_<arch>_portable.zip`, `CosmoSlice_Windows_MSIX_<ver>_<arch>.msix` | workflow |
| macOS | `build/<arch>/OrcaSlicer/CosmoSlice.app`, universal included | `build_release_macos.sh` rows |
| macOS | `CosmoSlice_Mac_universal_<ver>.dmg`, volume CosmoSlice | workflow |
| Linux | `CosmoSlice_Linux_V<ver>.AppImage`, launcher `CosmoSlice` | `build_appimage.sh.in`, `build_linux_image.sh.in` rows |
| Linux | `CosmoSlice_Linux_AppImage_Ubuntu2404[_aarch64]_<ver>.AppImage` | workflow |
| Flatpak | `CosmoSlice-Linux-flatpak_<ver>_<arch>.flatpak` (job off) | workflow |
| CI | every artifact `CosmoSlice_...`, the per-arch macOS bundles included | workflow |

The workflows are read by GitHub before the checkout, so a step cannot change
them: their names are hand edits marked `# Cosmyx`. Right after the steps,
"Name the Cosmyx packages" runs the guards and writes `PKG`, the name the
build gives its packages, to the job's environment; every upload, signing,
DMG and deploy step uses `${{ env.PKG }}`. The name comes from the tree, not
from the repository, so the workflow always looks for the files the build
wrote. Orca's nightly asset names (`asset_name:`) keep the upstream prefix;
those steps only run in Orca's repository. The Flatpak job, which runs no
step, sets `PKG` from the repository.

Before the unsigned DMG, "Seal the unsigned macOS app" keeps a signature that
verifies, refuses an identity signature that no longer does, seals anything
else ad hoc and verifies strictly: an unsealed bundle is reported damaged by
macOS. The signed path already verifies every app it signs.

## What stays OrcaSlicer

The app key and everything named after it (data folder, `OrcaSlicer.conf`,
`CFBundleExecutable`, the bundle id, the Flatpak id, the MSIX application
id), `CPACK_PACKAGE_NAME`, the upstream install folder and registry key lines
(the data folder feature overrides their values, [data-folder.md](data-folder.md)), the Linux
binary `orca-slicer`, `OrcaSlicer.dll`, the portable folder `OrcaSlicer`, the
`build/<arch>/OrcaSlicer` folder and the build tree's `OrcaSlicer.app`, the
profile validator, and `build_win.bat`, whose printed summary an upstream
test asserts. Existing installs, tools and scripts keep finding them.

## The guards

The step fails the build when:

- a table row is neither found `count` times nor already applied;
- the AppImage launcher `Name=` and the file the script moves after it
  disagree, or `APP_IMAGE` and the move in `build_linux_image.sh.in` do;
- the Windows executable is named differently anywhere it is named (version
  resource, NSIS icon and shortcuts, MSIX manifest and script, the network
  library lookup and its name length, the new-instance start);
- the macOS bundle has more than one name in `build_release_macos.sh`;
- the installer, the macOS app and the AppImage carry different names;
- a name listed as kept changes.

The same guards pass on an untouched tree, where every package is OrcaSlicer.
