# 0260. Feature extenders and G-code hooks register through one-line union lists

## Status

Accepted.

## Context

The Cosmyx libslic3r module has two places where every feature must register
itself: the print option dispatcher, called once from
`PrintConfigDef::PrintConfigDef()`, and `GCodeHooks.hpp`, the one Cosmyx header
`GCode.cpp` includes. On the first base both were hand-written: the dispatcher
called, and `ConfigDefExtensions.hpp` declared, the extenders of three features
(bed temperature off, CHT nozzle, ironing temperature), and `GCodeHooks.hpp`
included two of their headers. The base therefore carried stub files for
features that live on their own branches, and every feature branch edited the
same lines of the dispatcher, the header and the test, so parallel branches
conflicted with each other. Without the stubs, those hand-written calls would
not even link.

## Decision

- The feature stubs (`BedTemperatureOff`, `ChtNozzle`, `IroningTemperature`)
  leave the base. Each feature branch brings its own files.
- `src/libslic3r/Cosmyx/ConfigDefExtenders.inc` is an X-macro list: a comment
  header, then one `COSMYX_EXTENDER(extend_<feature>)` line per feature,
  appended at the end of the file. The base list is empty.
  - `ConfigDefExtensions.hpp` declares each extender by defining
    `COSMYX_EXTENDER(fn)` as `void fn(PrintConfigDef& def);` and including the
    list.
  - `ConfigDefExtensions.cpp` calls each extender from
    `extend_print_config_def()` by defining `COSMYX_EXTENDER(fn)` as `fn(def);`.
  - The `cosmyx_tests` case "Every Cosmyx extender can run on a definition"
    runs each listed extender the same way, so a listed extender that no
    feature file defines fails to link. An empty list compiles and passes.
- `src/libslic3r/Cosmyx/GCodeHooks.hpp` is `#pragma once` and a comment; a
  feature appends one `#include "<Feature>.hpp"` line. It uses `#pragma once`
  rather than an include guard so that the file has no closing line and an
  appended line is always the last one.
- `src/libslic3r/Cosmyx/.gitattributes` sets `merge=union` on both files (and
  LF on the folder), so two branches that each append a line merge, rebase and
  cherry-pick without a conflict. Order in either list carries no meaning, and
  a feature never edits another feature's line.
- The flatpak-only `add_dependencies(libslic3r_tests cosmyx_tests)` of the
  first base is not carried: the Cosmyx CI builds no flatpak, and upstream's
  workflows do not run on the Cosmyx branches.

## Consequences

- Adding a feature touches no shared line: it adds its own source files, one
  line at the end of `ConfigDefExtenders.inc` and, if it acts on G-code, one
  line at the end of `GCodeHooks.hpp`.
- GitHub ignores merge attributes when it reports pull request mergeability,
  so a pull request may show a conflict on these files that a local git merge
  resolves cleanly.
- If a flatpak build with an explicit target list is ever used, ctest reports
  `cosmyx_tests_NOT_BUILT` until `cosmyx_tests` is added to that list.
- Removing the mechanism means replacing the two `#include` of the list by
  hand-written declarations and calls, and dropping the `.gitattributes` lines.
