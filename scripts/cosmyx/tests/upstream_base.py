"""Whether this checkout is built on an OrcaSlicer base other than DEV.

Test helper, not a test module (the runner only collects test_*.py). The
Cosmyx tables are written for DEV; on an older upstream base (an
integration/<tag> branch, or a build pull request into cosmyx-ci/<tag>) a
real-tree test accepts what that base does not have yet, while DEV keeps
failing on it. The branding engine has no such mode any more (decision
0238), so the tests that need it detect the base here, as the engine did.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

CI_BASE_PREFIX = "cosmyx-ci/"
DEV_CI_BASE = f"{CI_BASE_PREFIX}DEV"
INTEGRATION_REF_PREFIX = "refs/heads/integration/"
RELEASE_REF_PREFIXES = ("refs/tags/", "refs/heads/release/")


def on_release_ref(root: Path, env: dict | None = None) -> bool:
    """True when building a release branch or tag: from the CI ref, or from the
    branch checked out at `root`, so a local run of a release checkout sees what
    its CI run sees."""
    env = os.environ if env is None else env
    ref = env.get("COSMYX_BRAND_REF", env.get("GITHUB_REF", ""))
    return ref.startswith(RELEASE_REF_PREFIXES) or local_ref(root).startswith(RELEASE_REF_PREFIXES)


def local_ref(root: Path) -> str:
    """The full ref checked out at `root` when `root` is the top of a git
    worktree, else "" (detached HEAD, no git, a folder inside another repository)."""
    try:
        process = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--show-toplevel", "--symbolic-full-name", "HEAD"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return ""
    lines = process.stdout.decode("utf-8", "replace").splitlines()
    if process.returncode != 0 or len(lines) != 2:
        return ""
    try:
        if Path(lines[0]).resolve() != Path(root).resolve():
            return ""
    except OSError:
        return ""
    return lines[1].strip()


def off_dev(root: Path, env: dict | None = None) -> bool:
    """True for a tree whose upstream base is not DEV; never for a release ref."""
    env = os.environ if env is None else env
    if env.get("COSMYX_BRAND_REF", env.get("GITHUB_REF", "")).startswith(RELEASE_REF_PREFIXES):
        return False
    base = env.get("GITHUB_BASE_REF", "")
    return (
        (base.startswith(CI_BASE_PREFIX) and base != DEV_CI_BASE)
        or env.get("GITHUB_REF", "").startswith(INTEGRATION_REF_PREFIX)
        or local_ref(root).startswith(INTEGRATION_REF_PREFIX)
    )
