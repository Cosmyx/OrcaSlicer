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
- `src/slic3r/GUI/Cosmyx/Cosmyx.hpp`, the one header upstream GUI files
  include, follows the same pattern: `#pragma once` and a comment, then one
  `#include "<Feature>.hpp"` line per feature, appended. A feature declares its
  entry points in its own header in that folder, inside
  `Slic3r::GUI::Cosmyx`, never in `Cosmyx.hpp` itself: declarations written
  inside a shared namespace block land at the same place on every branch and
  conflict. `src/slic3r/GUI/Cosmyx/.gitattributes` sets
  `Cosmyx.hpp text eol=lf merge=union`.
- Union cannot carry a removal. When one branch deletes a line and another
  appends next to it, union keeps both sides, so the deleted line comes back,
  after a merge and after a rebase alike; no merge setting prevents it. In
  this repository features are never merged into DEV: they land through the
  integration of their pull requests, so dropping a feature means dropping its
  pull request, and its lines never reach the lists. A line left behind is
  still caught early by the script test `test_breaker_base_lists.py`, which
  runs with the other script tests, long before the C++ build would fail to
  link or compile.
- The lists follow a strict line convention, checked exactly rather than by
  reading C++. A list line is blank, a `//` comment line that does not end
  with a backslash (which would swallow the next line), `#pragma once` (in the
  two headers only: the extender list is included once per definition of
  `COSMYX_EXTENDER`, so there it would empty every include after the first),
  or an entry spelled exactly `COSMYX_EXTENDER(<identifier>)` (in
  `ConfigDefExtenders.inc`) or `#include "<relative/path>"` (in
  `GCodeHooks.hpp` and `Cosmyx.hpp`): no spaces inside, no trailing comment,
  no angle brackets. Any other line is refused, so a spelling the check cannot
  read never passes unchecked. For each entry:
  - the extender must be defined in a `.cpp` file under
    `src/libslic3r/Cosmyx/`: with `//` and `/* */` comments stripped, the file
    has `void <name>(...)` or `void Cosmyx::<name>(...)` followed by `{`
    (a comment between `)` and `{` is allowed). A commented-out definition
    does not count. The comment stripping is a regular expression that does
    not know string literals, so a `//` or `/*` inside a string can mislead
    it; the C++ build catches what it misreads;
  - the included file must exist, relative to the header or to `src/`, with
    the exact case of every path component, compared with the real directory
    listing, so an include that only builds on a case-insensitive file system
    (macOS, Windows) is refused on every OS.

  The check is no C++ parser on purpose: the real C++ build in CI remains the
  final guard for what it cannot see (a definition made by a macro, comment
  markers inside string literals).
- The flatpak-only `add_dependencies(libslic3r_tests cosmyx_tests)` of the
  first base is not carried: the Cosmyx CI builds no flatpak, and upstream's
  workflows do not run on the Cosmyx branches.

## Consequences

- Adding a feature touches no shared line: it adds its own source files, one
  line at the end of `ConfigDefExtenders.inc` and, if it acts on G-code, one
  line at the end of `GCodeHooks.hpp`, and, if upstream GUI files call it, one
  line at the end of `Cosmyx.hpp`.
- Removing a feature's line is done in the same change that removes its files;
  if union brings the line back, the stale line test names it.
- GitHub ignores merge attributes when it reports pull request mergeability,
  so a pull request may show a conflict on these files that a local git merge
  resolves cleanly.
- If a flatpak build with an explicit target list is ever used, ctest reports
  `cosmyx_tests_NOT_BUILT` until `cosmyx_tests` is added to that list.
- Removing the mechanism means replacing the two `#include` of the list by
  hand-written declarations and calls, writing the GUI declarations back into
  `Cosmyx.hpp`, dropping the `.gitattributes` lines and the stale line test.
