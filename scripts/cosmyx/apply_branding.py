"""Build step: apply the Cosmyx branding to this checkout (decision 0268).

Listed in cosmyx_steps.py, run by ci.py from the repository root before
"Build all" builds. ci.py passes no argument, so this step chooses them: it
runs the engine's `apply` (scripts/cosmyx/branding/cli.py), with GitHub
annotations and the step summary (`--ci`) when it runs in GitHub Actions.
Every finding is printed; the exit code is the engine's, so a refused or
failed apply (1) or a table error (2) fails the build.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from branding import cli  # noqa: E402


def arguments(env=None):
    """The engine command line of the build step."""
    env = os.environ if env is None else env
    return ["apply", "--ci"] if env.get("GITHUB_ACTIONS") == "true" else ["apply"]


def main(root=None, env=None, out=print):
    root = Path(root) if root else Path(__file__).resolve().parents[2]
    return cli.main(["--root", str(root), *arguments(env)], out=out)


if __name__ == "__main__":
    sys.exit(main())
