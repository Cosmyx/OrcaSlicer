# CHT nozzle changelog

Feature `cht-nozzle`, pull request [#155](https://github.com/Cosmyx/OrcaSlicer/pull/155).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: the hooks in Orca files are single lines marked `// Cosmyx`, except the `"cht": 65,` line in
`resources/info/nozzle_info.json`, which cannot carry a marker because JSON has no comments. The Catch2 tests are in
`cosmyx-src/cht-nozzle/tests/`, added by one `add_subdirectory` line in `tests/CMakeLists.txt`.

To remove it: delete those lines, the `add_subdirectory` line in `tests/CMakeLists.txt` and this folder. Profiles that
still write `cht` then fail to load again.

## 1.0.0 - 2026-12-15 {#v1-0-0}

For CosmoSlice 2.5.3-8.

### New {#v1-0-0-new}

- Printer settings offer a "CHT" nozzle type (key `cht`, hardness HRC 65), as Cosmyx 2.5.2-8 did. Machine profiles
  that write `"nozzle_type": "cht"`, as one value or one per extruder, load again instead of failing, the sidebar
  shows "CHT" instead of "-", and the filament hardness check uses 65. Tungsten carbide and every upstream nozzle type
  are kept as they were.
