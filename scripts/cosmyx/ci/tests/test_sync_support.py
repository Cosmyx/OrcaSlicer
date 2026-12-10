"""Throwaway local repositories for the sync tests: an upstream, a fork and a clone.

Nothing here ever reaches a real remote: every repository lives in a
temporary folder and git runs with an empty global configuration.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Dict, Optional
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]

AUTHOR = {"GIT_AUTHOR_NAME": "Ada Author", "GIT_AUTHOR_EMAIL": "ada@example.invalid",
          "GIT_COMMITTER_NAME": "Ada Author", "GIT_COMMITTER_EMAIL": "ada@example.invalid"}
SYNC_WORKFLOW = ".github/workflows/upstream-sync.yml"
# Every workflow a computed target must keep (sync_lib/regenerate.py REQUIRED_PATHS).
WORKFLOWS = {SYNC_WORKFLOW: "name: Cosmyx upstream sync\n", ".github/workflows/dev.yml": "name: Cosmyx DEV\n",
             ".github/workflows/build.yml": "name: Cosmyx build\n"}
CONFIG = ".github/cosmyx/sync-targets.json"


def targets_json(branches=("ci/cosmyx",), decisions=(), upstream_ref: str = "main", branch: str = "DEV",
                 previous: str = "DEV-previous", extra=()) -> str:
    """A sync targets file with one target (`branch`) plus the `extra` target dicts."""
    targets = [{"branch": branch, "upstream_ref": upstream_ref, "replay": list(branches), "previous": previous},
               *extra]
    data = {"schema": 1, "targets": targets}
    if decisions:
        data["decisions"] = list(decisions)
    return json.dumps(data, indent=2) + "\n"


class SyncCase(unittest.TestCase):
    """Base class: isolated git env, an upstream, an origin and a working clone."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="cosmyx-sync-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        empty = self.tmp / "gitconfig"
        empty.write_text("", encoding="utf-8")
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("GITHUB_", "GIT_")) and k not in ("UPSTREAM_SYNC_TOKEN", "GH_TOKEN")}
        env.update({"GIT_CONFIG_GLOBAL": str(empty), "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"})
        self.outputs_file = self.tmp / "outputs.txt"
        self.summary_file = self.tmp / "summary.md"
        env.update({"GITHUB_OUTPUT": str(self.outputs_file), "GITHUB_STEP_SUMMARY": str(self.summary_file),
                    "RUNNER_TEMP": str(self.tmp)})
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.upstream = self.tmp / "upstream.git"
        self.origin = self.tmp / "origin.git"
        self.run_git(["init", "-q", "--bare", str(self.upstream)])
        self.run_git(["init", "-q", "--bare", str(self.origin)])
        self.work = self.tmp / "work"
        self.run_git(["init", "-q", "-b", "main", str(self.work)])
        self.run_git(["remote", "add", "upstream", str(self.upstream)], cwd=self.work)
        self.run_git(["remote", "add", "origin", str(self.origin)], cwd=self.work)
        self.clock = 1_700_000_000

    # -- git ----------------------------------------------------------------

    def run_git(self, args, cwd: Optional[Path] = None, env: Optional[Dict[str, str]] = None,
                check: bool = True) -> str:
        full_env = dict(os.environ)
        full_env.update(AUTHOR)
        if env:
            full_env.update(env)
        completed = subprocess.run(["git", *args], cwd=str(cwd) if cwd else None, env=full_env,
                                   capture_output=True, text=True, encoding="utf-8")
        if check and completed.returncode != 0:
            raise AssertionError(f"git {' '.join(args)} failed: {completed.stderr}")
        return completed.stdout.strip()

    def commit(self, files: Dict[str, Optional[str]], message: str, author: Optional[Dict[str, str]] = None) -> str:
        """Write (or delete, value None) files in the clone and commit them with a fixed clock."""
        for name, content in files.items():
            path = self.work / name
            if content is None:
                self.run_git(["rm", "-q", "--", name], cwd=self.work)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
            self.run_git(["add", "--", name], cwd=self.work)
        self.clock += 60
        stamp = f"@{self.clock} +0100"
        env = {"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp, **(author or {})}
        self.run_git(["commit", "-q", "--allow-empty", "-m", message], cwd=self.work, env=env)
        return self.run_git(["rev-parse", "HEAD"], cwd=self.work)

    def checkout(self, ref: str, new_branch: Optional[str] = None) -> None:
        # Commits the sync made exist only on the origin until fetched.
        if self.tip(self.origin, "DEV"):
            self.run_git(["fetch", "-q", "origin", "+refs/heads/*:refs/remotes/origin/*"], cwd=self.work)
        args = ["checkout", "-q", "-f"] + (["-B", new_branch, ref] if new_branch else [ref])
        self.run_git(args, cwd=self.work)

    def push(self, remote: Path, sha: str, branch: str) -> None:
        self.run_git(["push", "-q", "-f", str(remote), f"{sha}:refs/heads/{branch}"], cwd=self.work)

    def tip(self, remote: Path, branch: str) -> Optional[str]:
        out = self.run_git(["rev-parse", "-q", "--verify", f"refs/heads/{branch}"], cwd=remote, check=False)
        return out or None

    def show(self, remote: Path, spec: str) -> str:
        return self.run_git(["show", spec], cwd=remote)

    def exists(self, remote: Path, commit: str, path: str) -> bool:
        return subprocess.run(["git", "cat-file", "-e", f"{commit}:{path}"], cwd=str(remote),
                              capture_output=True).returncode == 0

    # -- scenario -----------------------------------------------------------

    def make_upstream(self) -> str:
        self.commit({"src/a.txt": "a1\n", ".github/workflows/build_all.yml": "name: Build all\n",
                     "README.md": "upstream\n"}, "Initial upstream")
        sha = self.commit({"src/b.txt": "b1\n"}, "Upstream second")
        self.push(self.upstream, sha, "main")
        return sha

    def upstream_commit(self, files: Dict[str, Optional[str]], message: str = "Upstream change") -> str:
        self.checkout(self.tip(self.upstream, "main"), new_branch="main")
        sha = self.commit(files, message)
        self.push(self.upstream, sha, "main")
        return sha

    def make_ci(self, base: str, replay: Optional[str] = None, with_workflow: bool = True,
                extra: Optional[Dict[str, Optional[str]]] = None, branch: str = "ci/cosmyx") -> str:
        """A ci/cosmyx shaped branch: upstream base -> hand-made rename commit -> CI commits."""
        self.checkout(base, new_branch=branch)
        self.run_git(["mv", ".github", ".github_from_upstream"], cwd=self.work, check=False)
        self.commit({}, "ci(sync): move upstream .github to .github_from_upstream\n\nGenerated.\n\n"
                        f"Cosmyx-Generated: rename\nCosmyx-Upstream: {base}\nCosmyx-Replay: none")
        files: Dict[str, Optional[str]] = {CONFIG: replay or targets_json(),
                                           "scripts/cosmyx/ci/tool.py": "print('v1')\n"}
        if with_workflow:
            files.update(WORKFLOWS)
        self.commit(files, "ci(sync): add the sync\n\nWhy it exists.", author={
            "GIT_AUTHOR_NAME": "Rene Reviewer", "GIT_AUTHOR_EMAIL": "rene@example.invalid"})
        sha = self.commit(extra or {"wiki/cosmyx-ci/upstream-sync.md": "# Sync\n"}, "docs: describe the sync")
        self.push(self.origin, sha, branch)
        return sha

    def ci_commit(self, files: Dict[str, Optional[str]], message: str = "ci: change", branch: str = "ci/cosmyx") -> str:
        self.checkout(self.tip(self.origin, branch), new_branch=branch)
        sha = self.commit(files, message)
        self.push(self.origin, sha, branch)
        return sha

    def config_file(self, branches=("ci/cosmyx",), upstream_ref: str = "main") -> Path:
        path = self.tmp / "sync-targets.json"
        path.write_text(targets_json(branches, upstream_ref=upstream_ref), encoding="utf-8")
        return path

    def upstream_tag(self, sha: str, tag: str, annotated: bool = True) -> None:
        """Tag `sha` on the upstream (annotated by default, as upstream releases are)."""
        args = ["tag", "-f", "-a", tag, "-m", f"Release {tag}", sha] if annotated else ["tag", "-f", tag, sha]
        self.run_git(args, cwd=self.work)
        self.run_git(["push", "-q", "-f", str(self.upstream), f"refs/tags/{tag}"], cwd=self.work)

    def outputs(self) -> Dict[str, str]:
        """Last value of each output written so far (multiline values supported)."""
        result: Dict[str, str] = {}
        if not self.outputs_file.exists():
            return result
        lines = self.outputs_file.read_text(encoding="utf-8").split("\n")
        index = 0
        while index < len(lines):
            line = lines[index]
            if "<<" in line and "=" not in line.split("<<", 1)[0]:
                name, delimiter = line.split("<<", 1)
                end = lines.index(delimiter, index + 1)
                result[name] = "\n".join(lines[index + 1:end])
                index = end + 1
                continue
            if "=" in line:
                name, value = line.split("=", 1)
                result[name] = value
            index += 1
        return result

    def notify_items(self) -> list:
        """The items a step handed to the notify action, read from the file its output names."""
        return json.loads(Path(self.outputs()["notify_items_file"]).read_text(encoding="utf-8"))

    def summary(self) -> str:
        return self.summary_file.read_text(encoding="utf-8") if self.summary_file.exists() else ""
