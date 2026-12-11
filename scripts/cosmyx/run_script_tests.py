"""Run the Cosmyx tooling script tests.

- test_*.py files in scripts/cosmyx/tests and its subfolders (no __init__.py
  needed; fixtures/ and hidden folders are skipped) run with the standard
  library unittest runner. A file that fails to import, or from which no test
  is collected, fails the run; a file raising unittest.SkipTest at import is
  reported as skipped, with its reason. Each folder's helper modules are
  imported apart, so two folders may hold helpers of the same name. A folder
  with __init__.py is a package, as in unittest discovery: its test files are
  imported as package modules, so relative imports work.
- *.Tests.ps1 files, in the same folders (fixtures/ skipped too), run with
  Pester, given the file list. When no PowerShell is installed, Pester is
  skipped with a message, unless COSMYX_REQUIRE_PESTER=1 is set (the Windows CI
  leg sets it), in which case a missing PowerShell is an error.
"""

from __future__ import annotations

import os
import importlib.util
import shutil
import subprocess
import sys
import traceback
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent / "tests"


def find_powershell() -> str | None:
    """Return the PowerShell executable to run Pester with, if any."""
    for name in ("pwsh", "powershell"):
        path = shutil.which(name)
        if path:
            return path
    return None


def test_files(directory: Path, pattern: str) -> list[Path]:
    """Files matching pattern under directory, outside fixtures/, __pycache__/ and hidden folders."""
    return sorted(
        path for path in directory.rglob(pattern)
        if not any(part in ("fixtures", "__pycache__") or part.startswith(".")
                   for part in path.relative_to(directory).parent.parts)
    )


def pester_files(directory: Path) -> list[Path]:
    return test_files(directory, "*.Tests.ps1")


def load_test_module(directory: Path, path: Path):
    """Import one test file under a name unique in the tree (feature.test_x for a nested one).

    Like unittest discovery, the file's folder is importable while it loads,
    for its helpers; in a package (folders with __init__.py), the folder above
    the outermost package is, and the file is a module of that package. The modules it imports from the tree are dropped from the
    module cache afterwards, so that two folders may each keep a helpers.py:
    the test module keeps its own reference to its helper.
    """
    name = ".".join(path.relative_to(directory).with_suffix("").parts)
    top = path.parent
    while top != directory and (top / "__init__.py").is_file():
        top = top.parent
    if top != path.parent:
        name = ".".join(path.relative_to(top).with_suffix("").parts)
    saved_path, before = list(sys.path), set(sys.modules)
    sys.path.insert(0, str(top))
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path[:] = saved_path
        tree = directory.resolve()
        for added in set(sys.modules) - before - {name}:
            origin = getattr(sys.modules[added], "__file__", None)
            if origin and Path(origin).resolve().is_relative_to(tree):
                del sys.modules[added]


def run_python_tests(directory: Path) -> bool:
    """Run every test file; a file that fails to import or holds no test fails the run."""
    suite = unittest.TestSuite()
    ok = True
    for path in test_files(directory, "test_*.py"):
        try:
            tests = unittest.defaultTestLoader.loadTestsFromModule(load_test_module(directory, path))
        except unittest.SkipTest as skip:
            # The file asks to be skipped whole (as unittest discovery allows):
            # one skipped test carries its reason into the report.
            suite.addTest(unittest.FunctionTestCase(unittest.skip(str(skip))(lambda: None),
                                                    description=f"{path} (skipped at import)"))
            continue
        except Exception:  # noqa: BLE001 - any import failure is reported and fails the run
            print(f"Cannot import {path}:\n{traceback.format_exc()}", file=sys.stderr)
            ok = False
            continue
        if tests.countTestCases() == 0:
            print(f"No test collected from {path}.", file=sys.stderr)
            ok = False
        suite.addTests(tests)
    return unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() and ok


def run_pester_tests(directory: Path, powershell: str | None, require: bool) -> bool:
    files = pester_files(directory)
    if not files:
        print("Pester: no *.Tests.ps1 files, nothing to run.")
        return True
    if powershell is None:
        if require:
            print("Pester: PowerShell is required (COSMYX_REQUIRE_PESTER=1) but not installed.", file=sys.stderr)
            return False
        print("Pester skipped: PowerShell (pwsh) is not installed on this machine.")
        return True
    # The file list, not the folder, so that Pester skips fixtures/ as Python
    # discovery does. PowerShell single-quoted strings escape a quote by doubling it.
    paths = ", ".join("'" + str(path).replace("'", "''") + "'" for path in files)
    command = (
        "$ErrorActionPreference = 'Stop'; Import-Module Pester -MinimumVersion 5.0; "
        "$config = New-PesterConfiguration; "
        f"$config.Run.Path = @({paths}); "
        "$config.Run.Exit = $true; $config.Output.Verbosity = 'Detailed'; "
        "Invoke-Pester -Configuration $config"
    )
    completed = subprocess.run([powershell, "-NoLogo", "-NoProfile", "-Command", command], check=False)
    return completed.returncode == 0


def main() -> int:
    require = os.environ.get("COSMYX_REQUIRE_PESTER") == "1"
    python_ok = run_python_tests(TESTS_DIR)
    pester_ok = run_pester_tests(TESTS_DIR, find_powershell(), require)
    return 0 if python_ok and pester_ok else 1


if __name__ == "__main__":
    sys.exit(main())
