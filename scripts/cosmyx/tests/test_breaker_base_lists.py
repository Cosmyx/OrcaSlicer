"""Breaker tests of the base registration lists and the script test runner.

The extender list (ConfigDefExtenders.inc), the G-code hook list
(GCodeHooks.hpp) and the GUI entry point list (Cosmyx.hpp) merge with
merge=union (decision 0260). These tests run real git merges and rebases on
copies of the base files, to check what parallel feature branches end up with.
Union cannot carry a removal, so every listed line must point at code that
exists: that check runs on this checkout and on the merged copies. They also
check the discovery of nested script tests.
"""

from __future__ import annotations

import importlib.util
import io
import os
import re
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
EXTENDER_LINE = re.compile(r"COSMYX_EXTENDER\((\w+)\)")
INCLUDE_LINE = re.compile(r'#include "([^"]+)"')


def stale_lines(root: Path) -> list[str]:
    """Lines of the union lists that point at code that does not exist.

    Union keeps a line one branch removed when another branch appends next to
    it, so a dropped feature can leave its line behind. This names such a line
    long before the C++ build fails to link or compile.
    """
    stale = []
    sources = "\n".join(path.read_bytes().decode("utf-8") for path in sorted((root / LIB_MODULE).rglob("*.cpp")))
    for text in (root / EXTENDERS).read_bytes().decode("utf-8").splitlines():
        match = EXTENDER_LINE.fullmatch(text.strip())
        if match and not re.search(rf"\bvoid\s+{match.group(1)}\s*\([^;{{}})]*\)\s*\{{", sources):
            stale.append(f"{EXTENDERS.as_posix()}: {match.group(1)} is defined in no .cpp file under {LIB_MODULE.as_posix()}")
    for header in (HOOKS, GUI_HEADER):
        for text in (root / header).read_bytes().decode("utf-8").splitlines():
            match = INCLUDE_LINE.fullmatch(text.strip())
            if match and not any((base / match.group(1)).is_file() for base in ((root / header).parent, root / "src")):
                stale.append(f"{header.as_posix()}: {match.group(1)} does not exist")
    return stale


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
        for relative in (LIB_MODULE / ".gitattributes", GUI_MODULE / ".gitattributes", EXTENDERS, HOOKS, GUI_HEADER):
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

    def add_feature_files(self, name: str) -> None:
        self.write(LIB_MODULE / f"{name}.cpp", f"void extend_{name}(PrintConfigDef& def)\n{{\n}}\n")
        self.write(LIB_MODULE / f"{name}.hpp", "#pragma once\n")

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
        self.repo.add_feature_files(name)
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
        # line of each list, and its files (a feature leaving the fork), while
        # branch "add" appends c.
        self.add_feature("with-a", "main", "a")
        self.add_feature("with-ab", "with-a", "b")
        self.repo.branch("drop", "with-ab")
        self.repo.remove_line(EXTENDERS, extender("b"))
        self.repo.remove_line(HOOKS, hook("b"))
        (self.repo.root / LIB_MODULE / "b.cpp").unlink()
        (self.repo.root / LIB_MODULE / "b.hpp").unlink()
        self.repo.commit("drop b")
        self.add_feature("add", "with-ab", "c")

    def assert_resurrected_line_reported(self) -> None:
        # Union resolves the removal/append conflict by keeping both sides, so
        # the removed line comes back; no merge setting can prevent that (decision
        # 0260). The stale line check must name it instead of the C++ build.
        self.assert_lists(["a", "c"], [])
        self.assertEqual(stale_lines(self.repo.root), [
            f"{EXTENDERS.as_posix()}: extend_b is defined in no .cpp file under {LIB_MODULE.as_posix()}",
            f"{HOOKS.as_posix()}: b.hpp does not exist",
        ])

    def test_removed_line_brought_back_by_merge_is_reported(self) -> None:
        self.removal_and_append()
        self.repo.branch("m", "drop")
        self.repo.git("merge", "-q", "--no-edit", "add")
        self.assert_resurrected_line_reported()

    def test_removed_line_brought_back_by_rebase_is_reported(self) -> None:
        self.removal_and_append()
        self.repo.git("checkout", "-q", "drop")
        self.repo.git("rebase", "-q", "add")
        self.assert_resurrected_line_reported()

    def test_clean_lists_report_nothing(self) -> None:
        self.add_feature("a", "main", "a")
        self.assertEqual(stale_lines(self.repo.root), [])


class StaleLineTests(unittest.TestCase):
    def test_every_listed_line_of_this_checkout_points_at_existing_code(self) -> None:
        self.assertEqual(stale_lines(REPO_ROOT), [])


class GuiHeaderTests(unittest.TestCase):
    def test_two_features_declaring_entry_points_merge_cleanly(self) -> None:
        # Cosmyx.hpp is how upstream GUI files reach what features declare.
        # Each feature declares its entry points in its own header and appends
        # one include line here (decision 0260); two such features must merge
        # without a conflict and keep both lines, as the libslic3r lists do.
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            for name in ("a", "b"):
                repo.branch(name, "main")
                repo.write(GUI_MODULE / f"Feature{name}.hpp", f"#pragma once\nvoid feature_{name}();\n")
                repo.append(GUI_HEADER, f'#include "Feature{name}.hpp"')
                repo.commit(name)
            result = repo.git("merge-tree", "--write-tree", "a", "b", check=False)
            self.assertEqual(result.returncode, 0, result.stdout)
            tree = result.stdout.split()[0]
            merged = repo.git("show", f"{tree}:{GUI_HEADER.as_posix()}").stdout.splitlines()
            self.assertEqual([text for text in merged if text.startswith("#include")],
                             ['#include "Featurea.hpp"', '#include "Featureb.hpp"'])

    def test_header_ends_with_its_comment(self) -> None:
        # An appended line must be the last one: no closing brace or guard
        # may follow, or union appends land after it.
        text = (REPO_ROOT / GUI_HEADER).read_bytes().decode("utf-8")
        self.assertTrue(text.endswith("\n"))
        self.assertTrue(text.splitlines()[-1].startswith("//"), text.splitlines()[-1])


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

    def run_quietly(self, files: dict[str, str]) -> bool:
        with tempfile.TemporaryDirectory() as tmp:
            for relative, text in files.items():
                path = Path(tmp, relative)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                ok = self.runner.run_python_tests(Path(tmp))
            for relative in files:
                sys.modules.pop(".".join(Path(relative).with_suffix("").parts), None)
        return ok

    def test_test_files_that_run_no_test_fail(self) -> None:
        self.assertFalse(self.run_quietly({"test_empty.py": "X = 1\n"}))

    def test_import_error_fails(self) -> None:
        passing = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n"
        self.assertFalse(self.run_quietly({"test_ok.py": passing, "test_broken.py": "raise ImportError('x')\n"}))

    def test_fixtures_are_not_run(self) -> None:
        passing = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n"
        failing = passing.replace("pass", "self.fail('fixture ran')")
        self.assertTrue(self.run_quietly({"test_ok.py": passing, "fixtures/test_fixture.py": failing}))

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
