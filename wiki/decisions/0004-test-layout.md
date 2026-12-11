# 0004. Test layout

## Status

Accepted. Amended: `scripts/cosmyx/run_script_tests.py` discovers and runs
the script tests itself rather than through `unittest discover`, so that a
test file never goes silently unrun:

- it finds `test_*.py` in `scripts/cosmyx/tests/` and its subfolders, with or
  without `__init__.py`, skipping `fixtures/`, `__pycache__/` and hidden
  folders;
- a file that fails to import, or from which no test is collected, fails the
  run; a file raising `unittest.SkipTest` at import is reported as skipped,
  with its reason;
- each file's helper modules are dropped from the module cache after it loads,
  so two folders may each keep a helper of the same name;
- a folder with `__init__.py` is a package, as in `unittest` discovery: its
  test files load as package modules, so relative imports work;
- Pester gets the explicit list of `*.Tests.ps1` files, so it skips
  `fixtures/` as the Python side does.

Removing this takes going back to `unittest discover` and a Pester folder
path, which loses the per-file collection check and the same-named helpers.

## Context

Every Cosmyx change ships with its tests. The upstream unit test job runs
everything ctest discovers, and its workflow is an upstream file.

## Decision

- C++ tests live in `tests/cosmyx/`, built as `cosmyx_tests` and discovered by
  ctest like the upstream suites, so the existing unit test job runs them
  without any workflow change.
- The suite globs `test_*.cpp` and `src/slic3r/GUI/Cosmyx/logic/*.cpp`, reuses
  the print fixtures of `tests/fff_print/test_helpers.cpp`, links
  `test_common`, `libslic3r` and Catch2, and uses the libslic3r precompiled
  header like `fff_print`. Every test case carries the `[cosmyx]` tag.
- Tooling scripts are tested in `scripts/cosmyx/tests/`: `test_*.py` with the
  Python standard library `unittest`, and `*.Tests.ps1` with Pester for
  PowerShell scripts. `just test-scripts` runs both and skips Pester with a
  message when PowerShell is not installed.
- The CI tests job runs `scripts/cosmyx/run_script_tests.py` on Linux, macOS
  and Windows (decision 0256); Pester is required on the Windows leg.

## Consequences

- No local build is needed to add a test; CI compiles and runs it.
- Removing the suite means deleting `tests/cosmyx/` and its
  `add_subdirectory` hook.
