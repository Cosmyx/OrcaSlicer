"""Run the Cosmyx build steps listed in cosmyx_steps.py (decision 0267).

Each step is a line run("cosmyx-src/<feature>/<script>.py") in the step list. The
scripts run in order, from the repository root, with this same Python; the
first one that fails stops the run with its exit code.
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STEP = re.compile(r'^run\("([^"]+)"\)\s*$')


def parse_steps(text):
    """Return the script paths of the run("...") lines, in order."""
    return [m.group(1) for m in map(STEP.match, text.splitlines()) if m]


def main(steps_file=None, root=None):
    root = Path(root) if root else ROOT
    steps_file = Path(steps_file) if steps_file else root / "cosmyx_steps.py"
    steps = parse_steps(steps_file.read_text(encoding="utf-8"))
    if not steps:
        print("ci.py: no Cosmyx step listed")
    for script in steps:
        print(f"ci.py: running {script}", flush=True)
        code = subprocess.call([sys.executable, str(root / script)], cwd=root)
        if code != 0:
            print(f"ci.py: {script} failed with exit code {code}", file=sys.stderr)
            return code
    return 0


if __name__ == "__main__":
    sys.exit(main())
