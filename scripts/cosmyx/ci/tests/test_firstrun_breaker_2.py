"""Second breaker round on the first-real-build fixes of display_tests: the
ignore list must reach the exact ctest names on every run of a self-hosted
runner, and a guard must count for the case that holds it and for no other."""

from __future__ import annotations

import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import display_tests as dt  # noqa: E402

GUARD = '''#if defined(__linux__)
    if (!std::getenv("DISPLAY") && !std::getenv("WAYLAND_DISPLAY"))
        SKIP("This test needs a display (for example, xvfb-run).");
#endif
'''
HAS_CTEST = shutil.which("ctest") is not None


def resolve(*sources: tuple[str, str]) -> list[str]:
    return dt._resolve([dt._scan(text, path) for path, text in sources])[0]


class RealCtestTests(unittest.TestCase):
    """prepare against a real ctest: the test folder holds a CTestTestfile.cmake
    as catch_discover_tests writes it (add_test([==[<Catch2 name>]==] ...)),
    and only the screen probe is faked (0 screens)."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.sources, self.test_dir = root / "tests", root / "build" / "tests"
        self.sources.mkdir()
        self.test_dir.mkdir(parents=True)

    def write(self, guarded: str) -> None:
        source = f'TEST_CASE("{guarded}", "[Mcp]")\n{{\n{GUARD}}}\n\nTEST_CASE("plain", "[Unit]")\n{{\n}}\n'
        (self.sources / "test_mcp.cpp").write_text(source, encoding="utf-8")
        fail, ok = f'"{sys.executable}" -c "raise SystemExit(1)"', f'"{sys.executable}" -c "pass"'
        (self.test_dir / "CTestTestfile.cmake").write_text(
            f"add_test([==[{guarded}]==] {fail})\nadd_test([==[plain]==] {ok})\n", encoding="utf-8")

    def prepare(self) -> list[str]:
        def run(args, **kwargs):
            if list(args) == dt.SCREEN_PROBE:
                return subprocess.CompletedProcess(args, 0, "0\n", "")
            return subprocess.run(args, **kwargs)
        with redirect_stdout(io.StringIO()):
            return dt.prepare(self.test_dir, self.sources, "darwin", run)

    def ctest(self) -> subprocess.CompletedProcess:
        return subprocess.run(["ctest", "--no-tests=error"], cwd=str(self.test_dir), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", check=False)

    @unittest.skipUnless(HAS_CTEST, "ctest is not installed")
    def test_the_second_run_on_a_kept_build_folder_still_keeps_the_guarded_test_off(self) -> None:
        # The self-hosted Mac keeps its build folder between runs (the module
        # docstring), so the CTestCustom.cmake of the previous run is there when
        # `ctest --show-only=json-v1` lists the registered tests. ctest applies
        # CTEST_CUSTOM_TESTS_IGNORE to that listing, so the guarded test is
        # missing from it, is dropped as "not registered here", and the new run
        # writes no ignore list: every other run, the display test runs and traps.
        self.write("a dialog opens")
        self.assertEqual(self.prepare(), ["a dialog opens"])
        self.assertEqual(self.prepare(), ["a dialog opens"])
        done = self.ctest()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    @unittest.skipUnless(HAS_CTEST, "ctest is not installed")
    def test_a_guarded_name_with_a_semicolon_is_kept_off(self) -> None:
        # Upstream names hold semicolons ("A newer holder replaces the
        # registration; the older one leaves it alone"). CMake reads the ignore
        # list as a list, so a bracket argument "a; b" becomes the two entries
        # "a" and " b" and ctest still runs the test. ctest keeps it off only
        # when the semicolon is escaped ("\;"), as CatchAddTests.cmake does for tags.
        self.write("a dialog opens; its owner is told")
        self.assertEqual(self.prepare(), ["a dialog opens; its owner is told"])
        done = self.ctest()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


class OwnershipTests(unittest.TestCase):
    def test_a_same_named_helper_in_another_file_does_not_ignore_its_callers(self) -> None:
        # Test files define file-local helpers with common names. A guard in
        # test_mcp.cpp's pump_events() says nothing about test_queue.cpp's own
        # static pump_events(): keeping "the queue drains" off drops a test that
        # needs no display.
        guarded = ("tests/test_mcp.cpp", "static void pump_events()\n{\n" + GUARD + "    wxYield();\n}\n\n"
                   'TEST_CASE("a dialog opens", "[Mcp]")\n{\n    pump_events();\n}\n')
        plain = ("tests/test_queue.cpp", "static void pump_events()\n{\n    queue.drain();\n}\n\n"
                 'TEST_CASE("the queue drains", "[Unit]")\n{\n    pump_events();\n}\n')
        self.assertEqual(resolve(guarded, plain), ["a dialog opens"])

    def test_a_guard_in_a_fixture_constructor_with_an_initializer_list_counts(self) -> None:
        # The fixture-constructor rule must hold for the usual constructor form,
        # with a member initializer list: the brace follows "frame(...)", not
        # "DialogFixture()", and the guard is attributed to a helper "frame()"
        # that no case calls, so the fixture case still runs and traps.
        source = ("struct DialogFixture\n{\n    DialogFixture() : frame(new wxFrame(nullptr, wxID_ANY, \"t\"))\n"
                  "    {\n" + GUARD + "    }\n    wxFrame* frame;\n};\n\n"
                  'TEST_CASE_METHOD(DialogFixture, "a dialog opens", "[Mcp]")\n{\n    CHECK(frame);\n}\n')
        self.assertEqual(resolve(("tests/test_mcp.cpp", source)), ["a dialog opens"])

    def test_a_guarded_case_with_braces_in_preprocessor_branches_is_kept_off(self) -> None:
        # Each #if branch opens its own brace and one closes them: the compiler
        # sees one pair, a plain brace count sees one too many, loses the case's
        # body, and reports the guard as "in no test case".
        source = ('TEST_CASE("a dialog opens", "[Mcp]")\n{\n' + GUARD
                  + "#ifdef _WIN32\n    if (use_native) {\n#else\n    if (use_native && have_gtk) {\n#endif\n"
                  "        open_dialog();\n    }\n}\n")
        self.assertEqual(resolve(("tests/test_mcp.cpp", source)), ["a dialog opens"])


if __name__ == "__main__":
    unittest.main()
