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
# The strict line convention of the union lists (decision 0260): a list holds
# blank lines, "//" comment lines not ending with a backslash (which would
# swallow the next line), "#pragma once" in the two headers only (the extender
# list is included once per definition of COSMYX_EXTENDER), and entry lines
# spelled exactly like these; any other line is refused rather than read loosely.
EXTENDER_LINE = re.compile(r"COSMYX_EXTENDER\(([A-Za-z_]\w*)\)")
INCLUDE_LINE = re.compile(r'#include "([\w.-]+(?:/[\w.-]+)*)"')
COMMENTS = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)


def exists_exact(base: Path, relative: str) -> bool:
    """relative names a file under base with this exact case, on every OS."""
    current = base
    for part in relative.split("/"):
        if not current.is_dir() or part not in os.listdir(current):
            return False
        current = current / part
    return current.is_file()


def stale_lines(root: Path) -> list[str]:
    """Lines of the union lists that break the convention or point at code that does not exist.

    Union keeps a line one branch removed when another branch appends next to
    it, so a dropped feature can leave its line behind. This names such a line
    long before the C++ build fails to link or compile. It reads no C++: an
    extender counts as defined when, comments stripped, a .cpp file under the
    module has "void <name>(...) {" or "void Cosmyx::<name>(...) {". The C++
    build stays the final guard.
    """
    stale = []
    sources = COMMENTS.sub(" ", "\n".join(path.read_bytes().decode("utf-8")
                                          for path in sorted((root / LIB_MODULE).rglob("*.cpp"))))
    for relative, entry in ((EXTENDERS, EXTENDER_LINE), (HOOKS, INCLUDE_LINE), (GUI_HEADER, INCLUDE_LINE)):
        for number, text in enumerate((root / relative).read_bytes().decode("utf-8").splitlines(), start=1):
            match = entry.fullmatch(text)
            if not match:
                comment = text.startswith("//") and not text.endswith("\\")
                pragma = text == "#pragma once" and relative != EXTENDERS
                if text and not comment and not pragma:
                    stale.append(f"{relative.as_posix()}:{number}: not a list line of the convention: {text}")
            elif entry is EXTENDER_LINE:
                name = match.group(1)
                if not re.search(rf"\bvoid\s+(?:Cosmyx\s*::\s*)?{name}\s*\([^;{{}})]*\)\s*\{{", sources):
                    stale.append(f"{relative.as_posix()}: {name} is defined in no .cpp file under {LIB_MODULE.as_posix()}")
            elif not any(exists_exact(base, match.group(1)) for base in ((root / relative).parent, root / "src")):
                stale.append(f"{relative.as_posix()}: {match.group(1)} does not exist")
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

    def test_module_folders_force_lf_on_every_file(self) -> None:
        # Both module folders pin LF on every file, not only on their lists,
        # so a file written on Windows never lands with CRLF; the lists keep
        # merge=union on top of it.
        unions = {LIB_MODULE: (EXTENDERS, HOOKS), GUI_MODULE: (GUI_HEADER,)}
        for module, lists in unions.items():
            for relative in (module / "NewFeature.cpp", module / "logic" / "NewLogic.hpp", *lists):
                attrs = subprocess.run(
                    ["git", "check-attr", "text", "eol", "merge", "--", relative.as_posix()],
                    cwd=REPO_ROOT, capture_output=True, text=True, check=True).stdout
                self.assertIn(": text: set", attrs, attrs)
                self.assertIn(": eol: lf", attrs, attrs)
                self.assertEqual(": merge: union" in attrs, relative in lists, attrs)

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


class StaleLineShapeTests(unittest.TestCase):
    """stale_lines must judge the code the compiler sees, not one spelling of it.

    A false positive turns a correct feature red; a false negative lets a line
    union brought back reach the C++ build, which the check exists to prevent.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        for relative in (EXTENDERS, HOOKS, GUI_HEADER):
            (self.root / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO_ROOT / relative, self.root / relative)

    def append(self, relative: Path, text: str) -> None:
        path = self.root / relative
        path.write_bytes(path.read_bytes() + (text + "\n").encode("utf-8"))

    def source(self, text: str) -> None:
        (self.root / LIB_MODULE / "Feature.cpp").write_bytes(text.encode("utf-8"))

    def test_qualified_definition_is_not_stale(self) -> None:
        # Valid C++: the extender is declared in Slic3r::Cosmyx and defined by its qualified name.
        self.append(EXTENDERS, "COSMYX_EXTENDER(extend_feature)")
        self.source("namespace Slic3r {\nvoid Cosmyx::extend_feature(PrintConfigDef& def)\n{\n}\n}\n")
        self.assertEqual(stale_lines(self.root), [])

    def test_comment_between_signature_and_body_is_not_stale(self) -> None:
        self.append(EXTENDERS, "COSMYX_EXTENDER(extend_feature)")
        self.source("void extend_feature(PrintConfigDef& def) // adds the feature options\n{\n}\n")
        self.assertEqual(stale_lines(self.root), [])

    def test_commented_out_definition_is_stale(self) -> None:
        self.append(EXTENDERS, "COSMYX_EXTENDER(extend_feature)")
        for text in ("// void extend_feature(PrintConfigDef& def) {}\n",
                     "/*\nvoid extend_feature(PrintConfigDef& def) {}\n*/\n"):
            with self.subTest(text=text):
                self.source(text)
                self.assertEqual(len(stale_lines(self.root)), 1)

    def test_list_line_spelled_differently_is_checked(self) -> None:
        # Both compile, so union can bring either back like the plain spelling.
        for text in ("COSMYX_EXTENDER( extend_gone )", "COSMYX_EXTENDER(extend_gone) // feature gone"):
            with self.subTest(text=text):
                self.setUp()
                self.append(EXTENDERS, text)
                self.assertEqual(len(stale_lines(self.root)), 1)

    def test_include_spelled_differently_is_checked(self) -> None:
        for text in ("#include <libslic3r/Cosmyx/Gone.hpp>", '#  include "Gone.hpp"', '#include "Gone.hpp" // gone'):
            with self.subTest(text=text):
                self.setUp()
                self.append(HOOKS, text)
                self.assertEqual(len(stale_lines(self.root)), 1)

    def test_include_differing_by_case_is_stale_on_every_os(self) -> None:
        # Compiles on macOS and Windows, fails on Linux: the check must say so on every OS.
        (self.root / LIB_MODULE / "Feature.hpp").write_bytes(b"#pragma once\n")
        self.append(HOOKS, '#include "feature.hpp"')
        self.assertEqual(len(stale_lines(self.root)), 1)

    def test_pragma_once_in_extender_list_is_refused(self) -> None:
        # The extender list is included once per definition of COSMYX_EXTENDER.
        # A "#pragma once" line there makes every include after the first one
        # empty: the extenders are declared but never called, and the C++ test
        # that runs each listed extender then runs none, so nothing turns red.
        self.append(EXTENDERS, "#pragma once")
        self.append(EXTENDERS, "COSMYX_EXTENDER(extend_feature)")
        self.source("void extend_feature(PrintConfigDef& def)\n{\n}\n")
        self.assertEqual(len(stale_lines(self.root)), 1)

    def test_comment_continued_by_backslash_is_refused(self) -> None:
        # A "//" comment ending with a backslash swallows the next line: the
        # compiler never sees the entry that line holds, while the check reads it.
        self.append(EXTENDERS, "// feature notes \\")
        self.append(EXTENDERS, "COSMYX_EXTENDER(extend_feature)")
        self.source("void extend_feature(PrintConfigDef& def)\n{\n}\n")
        self.assertEqual(len(stale_lines(self.root)), 1)


class RunnerBreakerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runner = load_runner()

    def run_tree(self, files: dict[str, str]) -> bool:
        with tempfile.TemporaryDirectory() as tmp:
            for relative, text in files.items():
                path = Path(tmp, relative)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            saved_path, saved_modules = list(sys.path), set(sys.modules)
            try:
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    return self.runner.run_python_tests(Path(tmp))
            finally:
                sys.path[:] = saved_path
                for name in set(sys.modules) - saved_modules:
                    sys.modules.pop(name, None)

    def test_nested_helpers_with_the_same_name_do_not_collide(self) -> None:
        # Two features each keep a helpers.py beside their tests (the runner makes
        # the folder importable for that); each test must get its own helper.
        test = ("import unittest\nimport helpers\n\n\nclass T(unittest.TestCase):\n"
                "    def test_own_helper(self):\n        self.assertEqual(helpers.NAME, {name!r})\n")
        files = {}
        for name in ("alpha", "beta"):
            files[f"{name}/helpers.py"] = f"NAME = {name!r}\n"
            files[f"{name}/test_{name}.py"] = test.format(name=name)
        self.assertTrue(self.run_tree(files))

    def test_nested_file_without_tests_fails_although_others_run(self) -> None:
        # A feature's test file whose tests are never collected (a typo in a
        # method name) must not pass silently because another file ran tests.
        passing = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n"
        typo = "import unittest\n\n\nclass T(unittest.TestCase):\n    def tset_feature(self):\n        self.fail()\n"
        self.assertFalse(self.run_tree({"test_ok.py": passing, "feature/test_feature.py": typo}))

    def test_pester_does_not_run_fixtures(self) -> None:
        # Python discovery skips fixtures/; Pester, given the whole folder,
        # recurses into it and runs a fixture's *.Tests.ps1 as a real test.
        commands = []
        fake = lambda command, **kwargs: commands.append(command) or subprocess.CompletedProcess(command, 0)  # noqa: E731
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp, "feature", "Feature.Tests.ps1")
            fixture = Path(tmp, "fixtures", "Broken.Tests.ps1")
            for path in (real, fixture):
                path.parent.mkdir(parents=True)
                path.write_text("Describe 'x' {}\n", encoding="utf-8")
            saved, self.runner.subprocess.run = self.runner.subprocess.run, fake
            try:
                with redirect_stdout(io.StringIO()):
                    self.runner.run_pester_tests(Path(tmp), "pwsh", True)
            finally:
                self.runner.subprocess.run = saved
            script = commands[0][-1]
            whole_folder = f"$config.Run.Path = '{str(Path(tmp)).replace(chr(39), chr(39) * 2)}'" in script
            self.assertFalse(whole_folder and "fixtures" not in script, script)

    def test_relative_import_in_a_package_folder_runs(self) -> None:
        # A feature folder with __init__.py whose test imports its helper with
        # a relative import is a valid unittest layout ("python -m unittest
        # discover" runs it); the runner must not fail it at import.
        test = ("import unittest\nfrom .helpers import NAME\n\n\nclass T(unittest.TestCase):\n"
                "    def test_helper(self):\n        self.assertEqual(NAME, 'feature')\n")
        self.assertTrue(self.run_tree({"feature/__init__.py": "", "feature/helpers.py": "NAME = 'feature'\n",
                                       "feature/test_feature.py": test}))

    def test_module_level_skip_is_a_skip_not_a_failure(self) -> None:
        # unittest.SkipTest raised at import is the explicit way to skip a whole
        # file (an OS-specific tool missing, with its reason); unittest discovery
        # reports it as skipped. The runner must not turn it into an import failure.
        passing = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n"
        skipped = "import unittest\n\nraise unittest.SkipTest('needs a tool this OS lacks')\n"
        self.assertTrue(self.run_tree({"test_ok.py": passing, "test_os_only.py": skipped}))


if __name__ == "__main__":
    unittest.main()
