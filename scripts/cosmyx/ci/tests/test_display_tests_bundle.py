"""display_tests: the parser holes of the second breaker round stay closed, and
the display tests a headless Mac keeps off are packed (prepare --bundle) and
run exactly, by executable and Catch2 arguments, on another Mac (run)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import display_tests as dt  # noqa: E402

GUARD = '''#if defined(__linux__)
    if (!std::getenv("DISPLAY") && !std::getenv("WAYLAND_DISPLAY"))
        SKIP("This test needs a display (for example, xvfb-run).");
#endif
'''


@contextmanager
def hosted_runner(value: str | None = "github-hosted"):
    """Run the block with RUNNER_ENVIRONMENT set to value (unset for None)."""
    old = os.environ.get("RUNNER_ENVIRONMENT")
    if value is None:
        os.environ.pop("RUNNER_ENVIRONMENT", None)
    else:
        os.environ["RUNNER_ENVIRONMENT"] = value
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("RUNNER_ENVIRONMENT", None)
        else:
            os.environ["RUNNER_ENVIRONMENT"] = old


def resolve(*sources: tuple[str, str]) -> tuple[list[str], list[str], int]:
    return dt._resolve([dt._scan(text, path) for path, text in sources])


class ParserTests(unittest.TestCase):
    def test_only_the_first_branch_braces_count(self) -> None:
        masked = dt._first_branches("#if A\n{ a\n#elif B\n{ b\n#else\n{ c\n#endif\n}\n")
        self.assertEqual(masked.count("{"), 1)
        self.assertEqual(masked.count("}"), 1)

    def test_a_guarded_case_in_an_else_branch_is_named_not_dropped(self) -> None:
        source = '#ifdef _WIN32\n#else\nTEST_CASE("a dialog", "[Mcp]")\n{\n' + GUARD + "}\n#endif\n"
        names, warnings, guards = resolve(("tests/a.cpp", source))
        self.assertEqual((names, guards), ([], 1))
        self.assertEqual(len(warnings), 1)
        self.assertIn("tests/a.cpp", warnings[0])

    def test_constructor_name_behind_initializer_lists(self) -> None:
        for head in ("F() : a(1), b{2}, c(g(3)) ", "F(int x) noexcept : Base<int>(x), m{} ", "F() : m(x) "):
            with self.subTest(head):
                text = dt._mask(head + "{")
                self.assertEqual(dt._function_name(text, len(text) - 1), "F")
        self.assertIsNone(dt._function_name("if (x) {", 7))
        self.assertEqual(dt._function_name("std::string a::b() const {", 25), "b")

    def test_a_header_helper_counts_for_the_files_including_it(self) -> None:
        header = ("tests/utils/gui.hpp", "inline void need_screen()\n{\n" + GUARD + "}\n")
        user = ("tests/test_a.cpp", '#include "utils/gui.hpp"\nTEST_CASE("a", "[x]")\n{\n    need_screen();\n}\n')
        other = ("tests/test_b.cpp", 'static void need_screen() {}\nTEST_CASE("b", "[x]")\n{\n    need_screen();\n}\n')
        self.assertEqual(resolve(header, user, other)[0], ["a"])

    def test_a_source_helper_declared_in_a_header_counts_for_its_includers(self) -> None:
        header = ("tests/gui.hpp", "void need_screen();\n")
        body = ("tests/gui.cpp", '#include "gui.hpp"\nvoid need_screen()\n{\n' + GUARD + "}\n")
        user = ("tests/test_a.cpp", '#include "gui.hpp"\nTEST_CASE("a", "[x]")\n{\n    need_screen();\n}\n')
        stranger = ("tests/test_b.cpp", 'TEST_CASE("b", "[x]")\n{\n    need_screen();\n}\n')
        self.assertEqual(resolve(header, body, user, stranger)[0], ["a"])

    def test_a_semicolon_is_escaped_in_the_ignore_list(self) -> None:
        self.assertIn("  [=[a\\; b]=]\n", dt.custom_file(["a; b"]))


def ctest_entry(name: str, exe: Path, cwd: Path | None) -> dict:
    entry = {"name": name, "command": [exe.as_posix(), name.replace(",", "\\,"), "--warn", "NoAssertions"]}
    if cwd is not None:
        entry["properties"] = [{"name": "LABELS", "value": ["Mcp"]},
                               {"name": "WORKING_DIRECTORY", "value": cwd.as_posix()}]
    return entry


class BundleTests(unittest.TestCase):
    """prepare --bundle on a headless Mac (probe faked), then run."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.work = self.root / "build-runner"
        self.sources = self.work / "tests"
        self.test_dir = self.work / "build" / "arm64" / "tests"
        self.exe_dir = self.test_dir / "slic3rutils" / "Release"
        (self.exe_dir / "CMakeFiles").mkdir(parents=True)
        (self.exe_dir / "CMakeFiles" / "big.o").write_bytes(b"o")
        (self.exe_dir / "python" / "lib").mkdir(parents=True)
        (self.exe_dir / "python" / "lib" / "libpython.dylib").write_bytes(b"lib")
        self.exe = self.exe_dir / "slic3rutils_tests"
        self.exe.write_bytes(b"exe")
        self.sources.mkdir()
        (self.sources / "test_mcp_ui.cpp").write_text(
            'TEST_CASE("a dialog, opened", "[Mcp]")\n{\n' + GUARD + '}\nTEST_CASE("plain", "[Mcp]")\n{\n}\n',
            encoding="utf-8")
        self.bundle = self.root / "out" / "bundle.tar"
        self.entries = [ctest_entry("a dialog, opened", self.exe, self.test_dir / "slic3rutils"),
                        ctest_entry("plain", self.exe, self.test_dir / "slic3rutils")]
        self.ctest_code = 0

    def fake(self, args, **_kwargs):
        if list(args) == dt.SCREEN_PROBE:
            return subprocess.CompletedProcess(args, 0, "0\n", "")
        if list(args) == dt.CTEST_LIST:
            return subprocess.CompletedProcess(args, self.ctest_code, json.dumps({"tests": self.entries}), "")
        raise AssertionError(args)

    def prepare(self, bundle: Path | None = None) -> tuple[list[str], str]:
        with redirect_stdout(io.StringIO()) as out:
            names = dt.prepare(self.test_dir, self.sources, "darwin", self.fake, bundle, self.work)
        return names, out.getvalue()

    def test_the_bundle_holds_the_list_and_the_executable_folder(self) -> None:
        names, out = self.prepare(self.bundle)
        self.assertEqual(names, ["a dialog, opened"])
        self.assertIn("skipped=true", out)
        self.assertIn("count=1", out)
        self.assertIn("job display-tests-macos", out)
        with tarfile.open(self.bundle) as tar:
            members = set(tar.getnames())
            data = dt.read_manifest(tar)
        self.assertIn("build/arm64/tests/slic3rutils/Release/slic3rutils_tests", members)
        self.assertIn("build/arm64/tests/slic3rutils/Release/python/lib/libpython.dylib", members)
        self.assertFalse([m for m in members if "CMakeFiles" in m])
        self.assertEqual(data["workspace"], self.work.as_posix())
        self.assertEqual(data["tests"], [{
            "name": "a dialog, opened",
            "executable": "build/arm64/tests/slic3rutils/Release/slic3rutils_tests",
            "args": ["a dialog\\, opened", "--warn", "NoAssertions"],
            "working_directory": "build/arm64/tests/slic3rutils",
        }])

    def test_no_bundle_and_no_output_without_a_bundle_path_or_without_tests(self) -> None:
        names, out = self.prepare()
        self.assertEqual(names, ["a dialog, opened"])
        self.assertNotIn("skipped=", out)
        self.entries = [self.entries[1]]
        names, out = self.prepare(self.bundle)
        self.assertEqual(names, [])
        self.assertNotIn("skipped=", out)
        self.assertFalse(self.bundle.exists())

    def test_a_bundle_needs_the_ctest_listing(self) -> None:
        self.ctest_code = 1
        with redirect_stdout(io.StringIO()), self.assertRaises(dt.CosmyxCIError):
            dt.prepare(self.test_dir, self.sources, "darwin", self.fake, self.bundle, self.work)

    def test_an_executable_outside_the_workspace_is_refused(self) -> None:
        self.entries[0]["command"][0] = (self.root / "elsewhere" / "t").as_posix()
        with redirect_stdout(io.StringIO()), self.assertRaises(dt.CosmyxCIError):
            dt.prepare(self.test_dir, self.sources, "darwin", self.fake, self.bundle, self.work)
        del self.entries[0]["command"]
        with redirect_stdout(io.StringIO()), self.assertRaises(dt.CosmyxCIError):
            dt.prepare(self.test_dir, self.sources, "darwin", self.fake, self.bundle, self.work)

    def run_bundle(self, codes: dict[str, int], link: bool = False, recorded: str | None = None):
        self.prepare(self.bundle)
        if recorded is not None:
            self.rewrite_manifest(lambda data: data.update(workspace=recorded))
        hosted = self.root / "hosted"
        hosted.mkdir(exist_ok=True)
        calls = []

        def run(args, **kwargs):
            calls.append((list(args), kwargs.get("cwd")))
            if args[0] == "sudo":
                return subprocess.CompletedProcess(args, 0, "", "")
            return subprocess.CompletedProcess(args, codes[args[1]], "output\n", "")
        summary = self.root / "summary.md"
        old = os.environ.get("GITHUB_STEP_SUMMARY")
        os.environ["GITHUB_STEP_SUMMARY"] = str(summary)
        try:
            with redirect_stdout(io.StringIO()) as out:
                try:
                    result = dt.run_bundle(self.bundle, hosted, link, run)
                except dt.CosmyxCIError as error:
                    result = error
        finally:
            if old is None:
                os.environ.pop("GITHUB_STEP_SUMMARY")
            else:
                os.environ["GITHUB_STEP_SUMMARY"] = old
        # A run refused before any test has no summary.
        text = summary.read_text(encoding="utf-8") if summary.exists() else ""
        return result, calls, text, out.getvalue(), hosted

    def rewrite_manifest(self, change) -> None:
        with tarfile.open(self.bundle) as tar:
            data = json.loads(tar.extractfile(dt.MANIFEST).read())
            members = [(m, tar.extractfile(m).read() if m.isfile() else None) for m in tar.getmembers()
                       if m.name != dt.MANIFEST]
        change(data)
        payload = json.dumps(data).encode("utf-8")
        with tarfile.open(self.bundle, "w") as tar:
            info = tarfile.TarInfo(dt.MANIFEST)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
            for member, content in members:
                tar.addfile(member, io.BytesIO(content) if content is not None else None)

    def test_run_executes_exactly_the_listed_tests_and_tabulates_them(self) -> None:
        result, calls, summary, out, hosted = self.run_bundle({"a dialog\\, opened": 0})
        self.assertEqual(result, [("a dialog, opened", "passed")])
        exe = hosted / "build/arm64/tests/slic3rutils/Release/slic3rutils_tests"
        self.assertTrue(exe.is_file())
        self.assertEqual(calls, [([str(exe), "a dialog\\, opened", "--warn", "NoAssertions", "--warn",
                                   "UnmatchedTestSpec"], str(hosted / "build/arm64/tests/slic3rutils"))])
        self.assertIn("1 of 1 passed", summary)
        self.assertIn("| a dialog, opened | build/arm64/tests/slic3rutils/Release/slic3rutils_tests | passed |",
                      summary)
        self.assertIn("::group::a dialog, opened: passed", out)

    def test_run_fails_on_a_failed_unmatched_skipped_or_crashed_test(self) -> None:
        for code, label in ((42, "failed (exit 42)"), (3, "not found"), (2, "not found"), (4, "skipped"),
                            (-5, "failed (signal 5)")):
            with self.subTest(code):
                result, _, summary, _, _ = self.run_bundle({"a dialog\\, opened": code})
                self.assertIsInstance(result, dt.CosmyxCIError)
                self.assertIn(label, str(result))
                self.assertIn("0 of 1 passed", summary)

    def test_run_fails_when_the_executable_is_missing(self) -> None:
        self.prepare(self.bundle)
        self.rewrite_manifest(lambda data: data["tests"][0].update(executable="build/none/t"))
        hosted = self.root / "hosted"
        with redirect_stdout(io.StringIO()), self.assertRaises(dt.CosmyxCIError) as caught:
            dt.run_bundle(self.bundle, hosted, False, lambda *a, **k: self.fail("nothing runs"))
        self.assertIn("not found (no executable)", str(caught.exception))

    def test_link_build_root_links_the_recorded_workspace_here(self) -> None:
        recorded = (self.root / "runner" / "_work" / "repo").as_posix()
        with hosted_runner():
            result, calls, _, out, hosted = self.run_bundle({"a dialog\\, opened": 0}, link=True, recorded=recorded)
        self.assertEqual(calls[:2], [(["sudo", "mkdir", "-p", str(Path(recorded).parent)], None),
                                     (["sudo", "ln", "-s", str(hosted.resolve()), str(Path(recorded))], None)])
        self.assertIn(f"Linked {Path(recorded)} to {hosted.resolve()}", out)
        _, calls, _, _, _ = self.run_bundle({"a dialog\\, opened": 0}, link=False, recorded=recorded)
        self.assertFalse([c for c in calls if c[0][0] == "sudo"])

    def test_link_build_root_never_replaces_an_existing_path(self) -> None:
        existing = self.root / "runner" / "_work" / "repo"
        existing.mkdir(parents=True)
        with hosted_runner():
            result, calls, _, _, _ = self.run_bundle({"a dialog\\, opened": 0}, link=True,
                                                     recorded=existing.as_posix())
        self.assertIsInstance(result, dt.CosmyxCIError)
        self.assertIn("never replaced", str(result))
        self.assertEqual(calls, [])
        self.assertTrue(existing.is_dir() and not existing.is_symlink())

    def test_link_build_root_is_refused_without_a_runner_environment(self) -> None:
        recorded = (self.root / "runner" / "_work" / "repo").as_posix()
        with hosted_runner(None):
            result, calls, _, _, _ = self.run_bundle({"a dialog\\, opened": 0}, link=True, recorded=recorded)
        self.assertIsInstance(result, dt.CosmyxCIError)
        self.assertEqual(calls, [])

    def test_a_bundle_above_the_size_limit_is_refused_before_unpacking(self) -> None:
        self.prepare(self.bundle)
        hosted = self.root / "hosted"
        for limit in (self.bundle.stat().st_size - 1, 1):
            with self.subTest(limit), mock.patch.object(dt, "MAX_BUNDLE_BYTES", limit), \
                    redirect_stdout(io.StringIO()), self.assertRaises(dt.CosmyxCIError) as caught:
                dt.run_bundle(self.bundle, hosted, False, lambda *a, **k: self.fail("ran"))
            self.assertIn("limit", str(caught.exception))
            self.assertFalse(hosted.exists())

    @unittest.skipIf(os.name == "nt", "extracting a symbolic link needs a privilege on Windows")
    def test_links_inside_the_workspace_unpack_and_links_out_stop_everything(self) -> None:
        def link(name: str, target: str, kind: bytes = tarfile.SYMTYPE) -> tarfile.TarInfo:
            info = tarfile.TarInfo(name)
            info.type, info.linkname = kind, target
            return info
        self.prepare(self.bundle)
        with tarfile.open(self.bundle) as tar:
            kept = [(m, tar.extractfile(m).read() if m.isfile() else None) for m in tar.getmembers()]
        exe = "build/arm64/tests/slic3rutils/Release/slic3rutils_tests"
        cases = {"inside": ([(link("build/arm64/latest", "tests"), None)], True),
                 "hard link out": ([(link("build/h", "../x", tarfile.LNKTYPE), None)], False),
                 "nested symlink out": ([(link("build/arm64/up", "../../.."), None)], False),
                 "fifo": ([(link("build/f", "", tarfile.FIFOTYPE), None)], False)}
        for label, (extra, accepted) in cases.items():
            with self.subTest(label):
                hosted = self.root / label.replace(" ", "-")
                with tarfile.open(self.bundle, "w") as tar:
                    for member, content in kept + extra:
                        tar.addfile(member, io.BytesIO(content) if content is not None else None)
                ran = []
                with redirect_stdout(io.StringIO()):
                    try:
                        dt.run_bundle(self.bundle, hosted, False,
                                      lambda args, **k: ran.append(args) or subprocess.CompletedProcess(args, 0))
                        error = None
                    except dt.CosmyxCIError as caught:
                        error = caught
                if accepted:
                    self.assertIsNone(error)
                    self.assertTrue((hosted / "build/arm64/latest").is_symlink())
                else:
                    self.assertIsInstance(error, dt.CosmyxCIError)
                    self.assertEqual(ran, [])
                    self.assertFalse((hosted / exe).exists(), "something was unpacked")

    def test_invalid_or_unsafe_manifests_are_refused(self) -> None:
        for change in (lambda d: d.update(version=9), lambda d: d.update(tests=[]),
                       lambda d: d["tests"][0].update(executable="/abs/t"),
                       lambda d: d["tests"][0].update(working_directory="../up"),
                       lambda d: d["tests"][0].update(args="x")):
            with self.subTest(change):
                self.prepare(self.bundle)
                self.rewrite_manifest(change)
                with redirect_stdout(io.StringIO()), self.assertRaises(dt.CosmyxCIError):
                    dt.run_bundle(self.bundle, self.root / "hosted", False, lambda *a, **k: self.fail("ran"))

    def test_an_absent_bundle_with_if_present_runs_nothing_and_says_so(self) -> None:
        # The hosted job runs after every successful macOS build and downloads
        # the bundle by name: no artifact means the build Mac kept nothing off.
        summary = self.root / "summary.md"
        old = os.environ.get("GITHUB_STEP_SUMMARY")
        os.environ["GITHUB_STEP_SUMMARY"] = str(summary)
        try:
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(dt.run_bundle(self.root / "none" / "b.tar", self.root, True,
                                               lambda *a, **k: self.fail("ran"), if_present=True), [])
                self.assertEqual(dt.main(["run", "--bundle", str(self.root / "none.tar"), "--if-present",
                                          "--link-build-root"], lambda *a, **k: self.fail("ran"), "darwin"), 0)
        finally:
            if old is None:
                os.environ.pop("GITHUB_STEP_SUMMARY")
            else:
                os.environ["GITHUB_STEP_SUMMARY"] = old
        self.assertIn("nothing to run", out.getvalue())
        self.assertEqual(summary.read_text(encoding="utf-8").count(dt.NOTHING_KEPT_OFF), 2)
        # Anything else at that path is still an error, and without the flag absence is one too.
        (self.root / "folder.tar").mkdir()
        with redirect_stdout(io.StringIO()):
            with self.assertRaises(dt.CosmyxCIError):
                dt.run_bundle(self.root / "folder.tar", self.root, False, if_present=True)
            with self.assertRaises(dt.CosmyxCIError):
                dt.run_bundle(self.root / "none.tar", self.root, False)

    def test_cli_runs_both_commands(self) -> None:
        with redirect_stdout(io.StringIO()):
            self.assertEqual(dt.main(["prepare", "--test-dir", str(self.test_dir), "--sources", str(self.sources),
                                      "--bundle", str(self.bundle), "--workspace", str(self.work)],
                                     self.fake, "darwin"), 0)
            self.assertEqual(dt.main(["run", "--bundle", str(self.root / "none.tar")], self.fake, "darwin"), 1)
        self.assertTrue(self.bundle.is_file())


@unittest.skipIf(os.name == "nt", "the fake test executable is a POSIX script")
class RealRunTests(unittest.TestCase):
    def test_a_real_executable_receives_its_exact_arguments_and_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            exe = root / "build" / "tests" / "t"
            exe.parent.mkdir(parents=True)
            exe.write_text(f"#!{sys.executable}\nimport sys\nsys.exit(0 if sys.argv[1] == 'a\\\\, b' else 42)\n",
                           encoding="utf-8")
            exe.chmod(0o755)
            data = dt.manifest(["a, b"], {"a, b": ctest_entry("a, b", exe, None)}, root)
            bundle = root / "b.tar"
            dt.write_bundle(bundle, data, root)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(dt.run_bundle(bundle, root / "hosted"), [("a, b", "passed")])


if __name__ == "__main__":
    unittest.main()
