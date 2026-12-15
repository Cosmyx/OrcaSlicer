# Cosmyx recipes. `just` lists them; each module keeps its own recipes in its
# own file, imported below.

set windows-shell := ["powershell.exe", "-NoLogo", "-NoProfile", "-Command"]

python := if os_family() == "windows" { "python" } else { "python3" }

# List every recipe.
default:
    @just --list --unsorted

# Run the tests of the Cosmyx scripts (ci.py, the build steps, the branding engine).
test-scripts:
    {{python}} -m unittest discover -s scripts/cosmyx/tests

import 'scripts/cosmyx/branding/branding.just'
