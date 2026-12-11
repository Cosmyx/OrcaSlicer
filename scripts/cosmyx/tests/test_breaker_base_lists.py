"""Breaker tests of the base registration lists and the script test runner.

The extender list (ConfigDefExtenders.inc) and the G-code hook list
(GCodeHooks.hpp) merge with merge=union (decision 0260). These tests run real
git merges and rebases on copies of the base files, to check what parallel
feature branches end up with. They also check the GUI entry point header and
the discovery of nested script tests.
"""

from __future__ import annotations

import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

COSMYX_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = COSMYX_DIR.parents[1]
LIB_MODULE = Path("src", "libslic3r", "Cosmyx")
GUI_MODULE = Path("src", "slic3r", "GUI", "Cosmyx")
EXTENDERS = LIB_MODULE / "ConfigDefExtenders.inc"
HOOKS = LIB_MODULE / "GCodeHooks.hpp"
GUI_HEADER = GUI_MODULE / "Cosmyx.hpp"


def load_runner():
    spec = importlib.util.spec_from_file_location("run_script_tests_breaker", COSMYX_DIR / "run_script_tests.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Repo:
    """A throwaway git repository seeded with the base Cosmyx files."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.env = dict(os.environ)
        self.env.update(
            GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
            GIT_CONFIG_NOSYSTEM="1", LC_ALL="C",
        )
        self.env.pop("GIT_DIR", None)
        self.env.pop("GIT_WORK_TREE", None)
        self.git("init", "-q", "-b", "main")
        self.git("config", "core.autocrlf", "false")
        for relative in (LIB_MODULE / ".gitattributes", EXTENDERS, HOOKS, GUI_HEADER):
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO_ROOT / relative, target)
        self.commit("base")

    def git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=self.root, env=self.env, capture_output=True, text=True, check=check)

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def read(self, relative: Path) -> str:
        return (self.root / relative).read_bytes().decode("utf-8")

    def write(self, relative: Path, text: str) -> None:
        (self.root / relative).write_bytes(text.encode("utf-8"))

    def append(self, relative: Path, line: str) -> None:
        self.write(relative, self.read(relative) + line + "\n")

    def remove_line(self, relative: Path, line: str) -> None:
        lines = self.read(relative).splitlines(keepends=True)
        self.write(relative, "".join(item for item in lines if item.rstrip("\n") != line))

    def branch(self, name: str, start: str) -> None:
        self.git("checkout", "-q", "-b", name, start)


def extender(name: str) -> str:
    return f"COSMYX_EXTENDER(extend_{name})"


def hook(name: str) -> str:
    return f'#include "{name}.hpp"'


class UnionListTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Repo(Path(self._tmp.name))

    def add_feature(self, branch: str, start: str, name: str) -> None:
        self.repo.branch(branch, start)
        self.repo.append(EXTENDERS, extender(name))
        self.repo.append(HOOKS, hook(name))
        self.repo.commit(branch)

    def assert_lists(self, present: list[str], absent: list[str]) -> None:
        extenders = self.repo.read(EXTENDERS).splitlines()
        hooks = self.repo.read(HOOKS).splitlines()
        for name in present:
            self.assertEqual(extenders.count(extender(name)), 1, extenders)
            self.assertEqual(hooks.count(hook(name)), 1, hooks)
        for name in absent:
            self.assertNotIn(extender(name), extenders)
            self.assertNotIn(hook(name), hooks)

    def test_two_appends_merge_into_both_lines(self) -> None:
        self.add_feature("a", "main", "a")
        self.add_feature("b", "main", "b")
        self.repo.branch("m", "a")
        self.repo.git("merge", "-q", "--no-edit", "b")
        self.assert_lists(["a", "b"], [])

    def test_two_appends_rebase_into_both_lines(self) -> None:
        self.add_feature("a", "main", "a")
        self.add_feature("b", "main", "b")
        self.repo.git("checkout", "-q", "b")
        self.repo.git("rebase", "-q", "a")
        self.assert_lists(["a", "b"], [])

    def test_append_without_final_newline_still_gives_separate_lines(self) -> None:
        self.repo.branch("a", "main")
        self.repo.write(EXTENDERS, self.repo.read(EXTENDERS) + extender("a"))
        self.repo.write(HOOKS, self.repo.read(HOOKS) + hook("a"))
        self.repo.commit("a")
        self.add_feature("b", "main", "b")
        self.repo.branch("m", "a")
        self.repo.git("merge", "-q", "--no-edit", "b")
        self.assert_lists(["a", "b"], [])

    def removal_and_append(self) -> None:
        # main carries features a and b; branch "drop" removes b, the last
        # line of each list (a feature leaving the fork, like a temporary
        # pull request dropped later), while branch "add" appends c.
        self.add_feature("with-a", "main", "a")
        self.add_feature("with-ab", "with-a", "b")
        self.repo.branch("drop", "with-ab")
        self.repo.remove_line(EXTENDERS, extender("b"))
        self.repo.remove_line(HOOKS, hook("b"))
        self.repo.commit("drop b")
        self.add_feature("add", "with-ab", "c")

    def test_removed_last_line_stays_removed_after_merge(self) -> None:
        # Union resolves the removal/append conflict by keeping both sides, so
        # the removed line comes back: extend_b then fails to link and b.hpp
        # fails to compile, since the removal also deleted their files.
        self.removal_and_append()
        self.repo.branch("m", "drop")
        self.repo.git("merge", "-q", "--no-edit", "add")
        self.assert_lists(["a", "c"], ["b"])

    def test_removed_last_line_stays_removed_after_rebase(self) -> None:
        self.removal_and_append()
        self.repo.git("checkout", "-q", "drop")
        self.repo.git("rebase", "-q", "add")
        self.assert_lists(["a", "c"], ["b"])


class GuiHeaderTests(unittest.TestCase):
    def test_two_features_declaring_entry_points_merge_cleanly(self) -> None:
        # Cosmyx.hpp is where features declare what upstream GUI files call.
        # Two features that each declare one entry point at the same place
        # must merge without a conflict, as the libslic3r lists do.
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            anchor = "namespace Cosmyx {\n"
            for name in ("a", "b"):
                repo.branch(name, "main")
                text = repo.read(GUI_HEADER)
                self.assertIn(anchor, text)
                repo.write(GUI_HEADER, text.replace(anchor, anchor + f"\nvoid feature_{name}();\n", 1))
                repo.commit(name)
            result = repo.git("merge-tree", "--write-tree", "a", "b", check=False)
            self.assertEqual(result.returncode, 0, result.stdout)


class RunnerDiscoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runner = load_runner()

    def test_nested_python_test_is_run(self) -> None:
        # A feature keeping its script tests in tests/<feature>/ must not be
        # skipped silently: the failing nested test must make the run fail.
        with tempfile.TemporaryDirectory() as tmp:
            nested = Path(tmp, "feature")
            nested.mkdir()
            Path(nested, "test_nested.py").write_text(
                "import unittest\n\n\nclass T(unittest.TestCase):\n"
                "    def test_fails(self):\n        self.fail('nested test ran')\n",
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                ok = self.runner.run_python_tests(Path(tmp))
            sys.modules.pop("test_nested", None)
            sys.modules.pop("feature.test_nested", None)
        self.assertFalse(ok)

    def test_nested_pester_file_is_found(self) -> None:
        # Pester itself recurses into Run.Path, but the runner decides from its
        # own top-level glob whether there is anything to run.
        with tempfile.TemporaryDirectory() as tmp:
            nested = Path(tmp, "feature")
            nested.mkdir()
            Path(nested, "Feature.Tests.ps1").write_text("Describe 'x' {}\n", encoding="utf-8")
            self.assertEqual(self.runner.pester_files(Path(tmp)), [nested / "Feature.Tests.ps1"])


if __name__ == "__main__":
    unittest.main()
