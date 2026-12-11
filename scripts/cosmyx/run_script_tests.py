"""Run the Cosmyx tooling script tests.

- test_*.py files in scripts/cosmyx/tests and its subfolders (no __init__.py
  needed; fixtures/ and hidden folders are skipped) run with the standard
  library unittest runner. A file that fails to import, or test files that run
  no test at all, fail the run.
- *.Tests.ps1 files, in the same folders, run with Pester. When no PowerShell is installed, Pester is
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
    """Import one test file under a name unique in the tree (feature.test_x for a nested one)."""
    name = ".".join(path.relative_to(directory).with_suffix("").parts)
    # Like unittest discovery, the file's folder is importable, for its helpers.
    if str(path.parent) not in sys.path:
        sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def run_python_tests(directory: Path) -> bool:
    files = test_files(directory, "test_*.py")
    suite = unittest.TestSuite()
    import_ok = True
    for path in files:
        try:
            suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(load_test_module(directory, path)))
        except Exception:  # noqa: BLE001 - any import failure is reported and fails the run
            print(f"Cannot import {path}:\n{traceback.format_exc()}", file=sys.stderr)
            import_ok = False
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if files and result.testsRun == 0:
        print(f"No test ran although {len(files)} test file(s) exist under {directory}.", file=sys.stderr)
        return False
    return import_ok and result.wasSuccessful()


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
    # PowerShell single-quoted strings escape a quote by doubling it.
    quoted_dir = str(directory).replace("'", "''")
    command = (
        "$ErrorActionPreference = 'Stop'; Import-Module Pester -MinimumVersion 5.0; "
        "$config = New-PesterConfiguration; "
        f"$config.Run.Path = '{quoted_dir}'; "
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
