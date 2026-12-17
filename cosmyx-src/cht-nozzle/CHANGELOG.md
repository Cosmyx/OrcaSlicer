# CHT nozzle changelog

What the CHT nozzle feature changes in the printer settings, newest first. One
dated entry per change, in plain words.

## 2026-12-17

- Its Catch2 tests compile the nanosvg implementation, so they link.

## 2026-12-15

- Printer settings offer a "CHT" nozzle type (key `cht`, hardness HRC 65), as
  Cosmyx 2.5.2-8 did. Machine profiles that write `"nozzle_type": "cht"`, as
  one value or one per extruder, load again instead of failing, the sidebar
  shows "CHT" instead of "-", and the filament hardness check uses 65.
  Tungsten carbide and every upstream nozzle type are kept as they were.
- The hooks in Orca files are single lines marked `// Cosmyx`, except the
  `"cht": 65,` line in `resources/info/nozzle_info.json`, which cannot carry a
  marker because JSON has no comments. Removing the feature takes deleting those
  lines, the `add_subdirectory` line in `tests/CMakeLists.txt` and this folder.
  Profiles that still write `cht` then fail to load again.
