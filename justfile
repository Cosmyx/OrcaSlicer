# Cosmyx recipes. Run `just` to list them. Every recipe works from macOS, Linux
# and Windows: each one is a single call to Python, never a shell script.
# The CI recipes live in scripts/cosmyx/ci/justfile.

set windows-shell := ["powershell.exe", "-NoLogo", "-NoProfile", "-Command"]

# Python launcher name: `python` on Windows, `python3` elsewhere.
python := if os_family() == "windows" { "python" } else { "python3" }

# Feature recipes, one file per feature, loaded when present.
import? 'scripts/cosmyx/just/branding.just'
import? 'scripts/cosmyx/just/goldens.just'

# List every recipe.
default:
    @just --list

# Run the tooling script tests (Python unittest, plus Pester when PowerShell is installed).
test-scripts:
    {{python}} scripts/cosmyx/run_script_tests.py

# List the decision register (wiki/decisions) and fail on a misnamed or duplicate decision.
decisions:
    {{python}} scripts/cosmyx/decisions.py
