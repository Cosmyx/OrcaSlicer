"""Run the Cosmyx CI script tests: unittest files, then Pester files.

Discovers `tests/test_*.py` (unittest) and `tests/*.Tests.ps1` (Pester 5)
next to this script. PowerShell or Pester missing is a notice and a skip,
unless `COSMYX_REQUIRE_PESTER=1`, which makes it a failure (the Windows CI
job sets it). Exit 0 when everything ran green, 1 otherwise.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Mapping, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import EXIT_FAILED, EXIT_OK, annotate, run_main, write_summary  # noqa: E402
from utf8_stdio import use_utf8_stdio  # noqa: E402

DEFAULT_TESTS_DIR = Path(__file__).resolve().parent / "tests"
REQUIRE_PESTER_ENV = "COSMYX_REQUIRE_PESTER"
PESTER_MIN_VERSION = "5.0.0"


def pester_required(environ: Mapping[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return (env.get(REQUIRE_PESTER_ENV) or "").strip() == "1"


def find_pwsh() -> str | None:
    """PowerShell 7 first, then Windows PowerShell where it exists."""
    for name in ("pwsh", "powershell"):
        found = shutil.which(name)
        if found:
            return found
    return None


def ps_quote(text: str) -> str:
    """A PowerShell single-quoted literal (no expansion; ' doubled)."""
    return "'" + text.replace("'", "''") + "'"


def pester_command(pwsh: str, files: Sequence[Path]) -> list[str]:
    paths = ", ".join(ps_quote(str(path)) for path in files)
    script = (
        "$ErrorActionPreference = 'Stop'; "
        f"Import-Module Pester -MinimumVersion {PESTER_MIN_VERSION}; "
        "$c = New-PesterConfiguration; "
        f"$c.Run.Path = @({paths}); "
        "$c.Run.Exit = $true; "
        "$c.Output.Verbosity = 'Detailed'; "
        "Invoke-Pester -Configuration $c"
    )
    return [pwsh, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script]


def pester_available(pwsh: str) -> bool:
    probe = f"if (Get-Module -ListAvailable Pester | Where-Object {{ $_.Version -ge [version]'{PESTER_MIN_VERSION}' }}) {{ exit 0 }} else {{ exit 1 }}"
    completed = subprocess.run(
        [pwsh, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", probe],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return completed.returncode == 0


def run_unittests(tests_dir: Path, verbosity: int = 2) -> bool:
    if not any(tests_dir.glob("test_*.py")):
        print(f"No unittest files in {tests_dir}.")
        return True
    sys.path.insert(0, str(tests_dir))
    suite = unittest.TestLoader().discover(str(tests_dir), pattern="test_*.py", top_level_dir=str(tests_dir))
    result = unittest.TextTestRunner(verbosity=verbosity).run(suite)
    return result.wasSuccessful()


def run_pester(tests_dir: Path, required: bool) -> bool:
    files = sorted(tests_dir.glob("*.Tests.ps1"))
    pwsh = find_pwsh()
    missing = None
    if pwsh is None:
        missing = "PowerShell is not installed"
    elif (files or required) and not pester_available(pwsh):
        missing = f"Pester {PESTER_MIN_VERSION} or later is not installed"
    if missing:
        if required:
            annotate("error", f"{missing}, and {REQUIRE_PESTER_ENV}=1 requires it. Install PowerShell 7 and Pester 5.")
            return False
        if files:
            annotate("notice", f"Skipped: {missing}; {len(files)} Pester files not run (set {REQUIRE_PESTER_ENV}=1 to require them).")
            write_summary(f"Skipped: {missing}; Pester tests not run.")
        return True
    if not files:
        print("No Pester files.")
        return True
    assert pwsh is not None
    completed = subprocess.run(pester_command(pwsh, files), check=False)
    return completed.returncode == 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run_tests.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("--tests-dir", type=Path, default=DEFAULT_TESTS_DIR, help="folder to discover tests in")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    tests_dir: Path = args.tests_dir

    def body() -> int:
        if not tests_dir.is_dir():
            annotate("error", f"Tests folder not found: {tests_dir}")
            return EXIT_FAILED
        python_ok = run_unittests(tests_dir)
        pester_ok = run_pester(tests_dir, pester_required())
        ok = python_ok and pester_ok
        write_summary(
            "### Tests: Cosmyx CI scripts\n"
            f"- Python (unittest): {'passed' if python_ok else 'FAILED'}\n"
            f"- PowerShell (Pester): {'passed or skipped' if pester_ok else 'FAILED'}"
        )
        return EXIT_OK if ok else EXIT_FAILED

    return run_main(body)


if __name__ == "__main__":
    use_utf8_stdio()
    sys.exit(main())
