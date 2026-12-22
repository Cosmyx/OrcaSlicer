# Cosmyx recipes. `just` lists them; each module keeps its own recipes in its
# own file, imported below.

set windows-shell := ["powershell.exe", "-NoLogo", "-NoProfile", "-Command"]

python := if os_family() == "windows" { "python" } else { "python3" }

# List every recipe.
default:
    @just --list --unsorted

# Run the tests of every feature folder under cosmyx-src/ (ci.py, the build steps, the branding engine).
test-scripts:
    {{python}} -c "import pathlib, subprocess, sys; dirs = sorted(d for d in pathlib.Path('cosmyx-src').iterdir() if any(d.glob('test_*.py'))); sys.exit(max([subprocess.call([sys.executable, '-m', 'unittest', 'discover', '-s', str(d), '-p', 'test_*.py']) for d in dirs] + [0]))"

import 'cosmyx-src/branding/branding.just'
