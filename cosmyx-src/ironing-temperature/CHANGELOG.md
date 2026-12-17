# Ironing temperature changelog

Feature `ironing-temperature`, pull request [#164](https://github.com/Cosmyx/OrcaSlicer/pull/164).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: hook lines marked `Cosmyx` in Orca files, no source list edit: three in
`src/libslic3r/PrintConfig.cpp` (include, option definition, range check), four in `src/libslic3r/GCode.cpp`
(include, ironing start and end, tool change, wipe tower), one in `src/libslic3r/Preset.cpp`, one in
`src/slic3r/GUI/Tab.cpp`, one in `tests/CMakeLists.txt` and one in `localization/i18n/list.txt`. The code is
header-only in `src/libslic3r/Cosmyx/IroningTemperature.hpp` and `IroningTemperatureGCode.hpp`. The Catch2 tests are
in `cosmyx-src/ironing-temperature/tests/`, `test_ironing_hooks.py` pins the hook lines, and `I18N.json` holds the
translations.

To remove it: delete those two headers, the hook lines (restore `return Slic3r::validate(fpc, under_cli);` in
`DynamicPrintConfig::validate()`) and this folder. Profiles and projects that saved a value then hold an unknown key,
which the loader ignores.

## 1.0.0 - 2026-12-16 {#v1-0-0}

For CosmoSlice 2.5.3.8.

### New {#v1-0-0-new}

- Each filament can have its own ironing temperature (Filament > Print temperature > Ironing temperature, advanced
  mode). The nozzle switches to it while ironing and goes back to the print temperature afterwards, including for a
  tool left after ironing on multi-tool printers, before the tool change and before its wipe tower block. 0, the
  default, changes nothing, so existing profiles and projects print as before. Values outside 0 to 500 are refused
  when the configuration is checked before slicing, like any other out of range setting.
