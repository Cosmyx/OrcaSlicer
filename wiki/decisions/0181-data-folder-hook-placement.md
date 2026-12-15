# 0181. The data folder is set by one-line hand edits, without a helper module

## Status

Accepted. Carries the decision of the same number from the archived install
paths branch, reworked for Orca v2.5.3; it absorbs the archived decision 0185
(the upstream data folder test).

## Context

The archived version added `src/libslic3r/Cosmyx/DataDir.*` and
`src/slic3r/GUI/Cosmyx/AppPaths.*`, two include lines and a Catch2 suite, to
hold one constant and two small helpers. On Orca v2.5.3 every place that
needs the vendor folder fits in one line, and the other Cosmyx features are
build steps that commit no upstream line. A build step for five lines would
hide a conflict with the next Orca tag behind a "row not found" at build
time, where a hand edit shows it in the merge itself.

## Decision

- Hand edits of Orca files, each one line marked `// Cosmyx` or `# Cosmyx`,
  no build step, no new C++ file:
  - `src/slic3r/GUI/GUI_App.cpp`, right after `SetAppName(SLIC3R_APP_KEY);`
    in `init_app_config()`: `SetVendorName("Cosmyx");` and
    `wxStandardPaths::Get().UseAppInfo(AppInfo_VendorName | AppInfo_AppName)`.
    It leaves the commented `SetAppDisplayName` line below untouched, since
    the rename step patches that exact line.
  - `src/slic3r/GUI/GUI_App.cpp`, in `migrate_flatpak_legacy_datadir()`, right
    after the "not running as a Flatpak" return: an unconditional `return;`
    (decision 0184).
  - `src/libslic3r/utils.cpp`, the last line of `default_data_dir()`:
    `xdg_config_dir("Cosmyx/" SLIC3R_APP_KEY)` (Linux only, where upstream
    already joins with `/`).
  - `tests/libslic3r/test_utils.cpp`: upstream's `default_data_dir` test
    expects `/tmp/xdg-test/Cosmyx/OrcaSlicer`.
  - `CMakeLists.txt`: `include(${CMAKE_SOURCE_DIR}/cosmyx-src/data-folder/installer.cmake)`
    right before `include(CPack)`, after every upstream `CPACK_*` value.
- `check_old_linux_datadir()` is left as upstream: it returns true whether
  or not the data folder is the default one, so its default path changes
  nothing.
- The Cosmyx module foundation (`src/*/Cosmyx/` folders globbed by CMake and
  a `tests/cosmyx` Catch2 suite) is not needed for this feature; it comes
  with the first feature whose C++ does not fit in one-line hooks.
- `cosmyx-src/data-folder/test_data_folder.py` pins every hook line, its
  place, and that all of them name the same vendor folder.

## Consequences

- Three added lines and two changed upstream lines, in four Orca files;
  `git grep -n Cosmyx` lists them. A conflict with an Orca tag lands on one
  of these lines and stays local.
- Removing it: delete the added lines and restore the two changed upstream
  lines.
