"""display_tests: the display-guarded Catch2 tests are read from the sources and
kept off a macOS runner without a screen only, through CTestCustom.cmake."""

from __future__ import annotations

import io
import json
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
# As upstream's test_mcp_results.cpp: guarded cases among plain ones, names with
# commas, quotes and apostrophes, a fixture case and a split literal.
SOURCE = (
    'TEST_CASE("a modal dialog\'s message reads its fields, choices, toggles and lists as they show", "[Mcp]")\n{\n'
    + GUARD + "    GuiApp app;\n}\n\n"
    'TEST_CASE("a picker the path can\'t serve is cancelled unseen", "[Mcp]")\n{\n    run();\n}\n\n'
    'TEST_CASE_METHOD(Fixture, "a \\"quoted\\" dialog", "[Mcp]")\n{\n' + GUARD + "}\n\n"
    'TEST_CASE("split " "name", "[Mcp]")\n{\n    if (!have_display())\n'
    '        SKIP("This integration test needs a display (for example, xvfb-run).");\n}\n'
    'TEST_CASE("another reason", "[Mcp]")\n{\n    SKIP("no IPv6 loopback");\n}\n'
)
GUARDED = ['a "quoted" dialog', "a modal dialog's message reads its fields, choices, toggles and lists as they show",
           "split name"]


def probe(count: str, code: int = 0, registered: list[str] | None = None, ctest_code: int = 0):
    """A runner answering the screen probe with count, and ctest's listing
    with the registered names (every guarded case by default)."""
    calls = []
    names = GUARDED + ["plain"] if registered is None else registered

    def run(args, **_kwargs):
        calls.append(list(args))
        if list(args) == dt.CTEST_LIST:
            listing = json.dumps({"kind": "ctestInfo", "tests": [{"name": n} for n in names]})
            return subprocess.CompletedProcess(args, ctest_code, listing, "")
        return subprocess.CompletedProcess(args, code, count, "")
    return run, calls


class ScanTests(unittest.TestCase):
    def test_guarded_cases_only(self) -> None:
        self.assertEqual(sorted(dt.guarded_in(SOURCE)), GUARDED)

    def test_sources_are_walked_and_deduplicated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "slic3rutils").mkdir()
            (root / "slic3rutils" / "test_mcp_results.cpp").write_text(SOURCE, encoding="utf-8")
            (root / "slic3rutils" / "copy.cpp").write_text(SOURCE, encoding="utf-8")
            (root / "notes.txt").write_text(SOURCE, encoding="utf-8")
            self.assertEqual(dt.display_tests(root), (GUARDED, [], 6))

    def test_catch2_names_of_scenarios_and_templates(self) -> None:
        source = ('SCENARIO("a window", "[Gui]")\n{\n' + GUARD + "}\n"
                  'SCENARIO_METHOD(Fx, "a fixture window", "[Gui]")\n{\n' + GUARD + "}\n"
                  'TEMPLATE_TEST_CASE("a canvas", "[Gui]", int, (std::pair<int,  float>))\n{\n' + GUARD + "}\n"
                  'TEMPLATE_TEST_CASE_METHOD(Fx, "a method canvas", "[Gui]", float)\n{\n' + GUARD + "}\n")
        self.assertEqual(dt.guarded_in(source), ["Scenario: a fixture window", "Scenario: a window",
                                                 "a canvas - int", "a canvas - std::pair<int, float>",
                                                 "a method canvas - float"])

    def test_a_guard_in_a_comment_or_string_is_not_a_guard(self) -> None:
        source = ('TEST_CASE("commented", "[x]")\n{\n    // SKIP("This test needs a display");\n'
                  '    /* SKIP("needs a display") */\n    auto s = "SKIP(\\"needs a display\\")";\n}\n')
        self.assertEqual(dt.guarded_in(source), [])

    def test_braces_in_literals_and_comments_do_not_end_a_body(self) -> None:
        source = ('TEST_CASE("braces", "[x]")\n{\n    auto a = "}}"; // }\n    char b = \'}\';\n'
                  '    auto c = R"x(})x";\n' + GUARD + "}\n")
        self.assertEqual(dt.guarded_in(source), ["braces"])

    def test_a_helper_guard_counts_for_its_callers_only(self) -> None:
        source = ("static void need_display() const\n{\n" + GUARD + "}\n"
                  "static void open_window()\n{\n    need_display();\n}\n"
                  'TEST_CASE("direct", "[x]")\n{\n    need_display();\n}\n'
                  'TEST_CASE("indirect", "[x]")\n{\n    open_window();\n}\n'
                  'TEST_CASE("unrelated", "[x]")\n{\n    CHECK(true);\n}\n')
        self.assertEqual(dt.guarded_in(source), ["direct", "indirect"])

    def test_a_fixture_constructor_guard_counts_for_its_method_cases(self) -> None:
        source = ("struct Screen\n{\n    Screen()\n    {\n" + GUARD + "    }\n};\n"
                  'TEST_CASE_METHOD(Screen, "with a screen", "[x]")\n{\n}\n'
                  'TEST_CASE("without", "[x]")\n{\n}\n')
        self.assertEqual(dt.guarded_in(source), ["with a screen"])

    def test_an_unresolved_guard_ignores_nothing_and_says_so(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.cpp").write_text("static void orphan()\n{\n" + GUARD + "}\n"
                                        'TEST_CASE("plain", "[x]")\n{\n}\n'
                                        'TEMPLATE_LIST_TEST_CASE("listed", "[x]", Types)\n{\n' + GUARD + "}\n",
                                        encoding="utf-8")
            names, warnings, guards = dt.display_tests(root)
        self.assertEqual((names, guards), ([], 2))
        self.assertEqual(len(warnings), 2, warnings)
        self.assertIn("orphan(), which no test case calls", warnings[0] + warnings[1])
        self.assertIn("TEMPLATE_LIST_TEST_CASE at", warnings[0] + warnings[1])


class CustomFileTests(unittest.TestCase):
    def test_brackets_hold_any_name(self) -> None:
        text = dt.custom_file(["a ]=] b", 'q "x"'])
        self.assertTrue(text.startswith(dt.HEADER + "\n"))
        self.assertIn("[==[a ]=] b]==]", text)
        self.assertIn('[=[q "x"]=]', text)

    @unittest.skipUnless(shutil.which("ctest") and shutil.which("cmake"), "cmake is not installed")
    def test_ctest_runs_every_test_but_the_listed_ones(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src, build = Path(tmp) / "src", Path(tmp) / "build"
            (src / "sub").mkdir(parents=True)
            fail = f'"{sys.executable}" -c "raise SystemExit(1)"'
            ok = f'"{sys.executable}" -c "pass"'
            (src / "CMakeLists.txt").write_text(
                "cmake_minimum_required(VERSION 3.20)\nproject(t NONE)\nenable_testing()\n"
                f"add_test(NAME [==[{GUARDED[1]}]==] COMMAND {fail})\n"
                f"add_test(NAME plain COMMAND {ok})\nadd_subdirectory(sub)\n", encoding="utf-8")
            (src / "sub" / "CMakeLists.txt").write_text(
                f"add_test(NAME [==[{GUARDED[0]}]==] COMMAND {fail})\n", encoding="utf-8")
            subprocess.run(["cmake", "-S", str(src), "-B", str(build)], check=True, capture_output=True)
            (build / dt.CUSTOM_FILE).write_text(dt.custom_file(GUARDED), encoding="utf-8")
            done = subprocess.run(["ctest", "--test-dir", str(build), "-C", "Release", "--no-tests=error"], capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", check=False)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertIn("out of 1", done.stdout)


class PrepareTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.sources, self.test_dir = root / "tests", root / "build" / "tests"
        self.sources.mkdir()
        self.test_dir.mkdir(parents=True)
        (self.sources / "test_mcp_results.cpp").write_text(SOURCE, encoding="utf-8")
        self.custom = self.test_dir / dt.CUSTOM_FILE

    def prepare(self, platform: str, run):
        with redirect_stdout(io.StringIO()) as out:
            names = dt.prepare(self.test_dir, self.sources, platform, run)
        return names, out.getvalue()

    def test_headless_mac_lists_the_guarded_tests(self) -> None:
        run, calls = probe("0\n")
        names, out = self.prepare("darwin", run)
        self.assertEqual(names, GUARDED)
        self.assertEqual(calls, [dt.SCREEN_PROBE, dt.CTEST_LIST])
        self.assertEqual(self.custom.read_text(encoding="utf-8"), dt.custom_file(GUARDED))
        self.assertIn("::warning::3 Catch2 tests that need a display are not run", out)
        for name in GUARDED:
            self.assertIn(f"- {name}", out)

    def test_a_failed_probe_runs_everything_and_says_so(self) -> None:
        # Only a probe that reports 0 screens keeps tests off: a failure stays loud.
        self.custom.write_text(dt.custom_file(["old"]), encoding="utf-8")
        run, calls = probe("", code=1)
        names, out = self.prepare("darwin", run)
        self.assertEqual(names, [])
        self.assertEqual(calls, [dt.SCREEN_PROBE])
        self.assertFalse(self.custom.exists())
        self.assertIn("::warning::the screen probe (osascript) failed: every Catch2 test runs", out)

    def test_missing_osascript_runs_everything_and_says_so(self) -> None:
        def run(args, **_kwargs):
            raise FileNotFoundError(2, "No such file or directory", args[0])
        names, out = self.prepare("darwin", run)
        self.assertEqual(names, [])
        self.assertFalse(self.custom.exists())
        self.assertIn("screen probe (osascript) failed", out)

    def test_only_names_ctest_registered_are_kept_off(self) -> None:
        run, _ = probe("0", registered=[GUARDED[0], "plain"])
        names, out = self.prepare("darwin", run)
        self.assertEqual(names, [GUARDED[0]])
        self.assertEqual(self.custom.read_text(encoding="utf-8"), dt.custom_file([GUARDED[0]]))
        self.assertIn(f'::warning::"{GUARDED[2]}" is not a test ctest registered here', out)

    def test_without_a_ctest_listing_the_source_names_are_used(self) -> None:
        run, _ = probe("0", ctest_code=1)
        names, out = self.prepare("darwin", run)
        self.assertEqual(names, GUARDED)
        self.assertIn("ctest could not list the registered tests", out)

    def test_mac_with_a_screen_runs_everything_and_drops_a_stale_list(self) -> None:
        self.custom.write_text(dt.custom_file(["old"]), encoding="utf-8")
        run, _ = probe("1\n")
        self.assertEqual(self.prepare("darwin", run)[0], [])
        self.assertFalse(self.custom.exists())

    def test_other_os_never_probes_and_never_lists(self) -> None:
        run, calls = probe("0")
        for platform in ("linux", "win32"):
            self.assertEqual(self.prepare(platform, run)[0], [])
        self.assertEqual(calls, [])
        self.assertFalse(self.custom.exists())

    def test_a_file_not_ours_is_never_touched(self) -> None:
        self.custom.write_text("set(CTEST_CUSTOM_MAXIMUM_NUMBER_OF_ERRORS 5)\n", encoding="utf-8")
        run, _ = probe("1")
        self.prepare("darwin", run)
        self.assertTrue(self.custom.exists())
        run, _ = probe("0")
        with self.assertRaises(dt.CosmyxCIError):
            self.prepare("darwin", run)
        self.assertEqual(self.custom.read_text(encoding="utf-8"), "set(CTEST_CUSTOM_MAXIMUM_NUMBER_OF_ERRORS 5)\n")

    def test_headless_mac_without_any_guard_is_an_error(self) -> None:
        (self.sources / "test_mcp_results.cpp").write_text('TEST_CASE("x", "[Mcp]")\n{\n}\n', encoding="utf-8")
        run, _ = probe("0")
        with self.assertRaises(dt.CosmyxCIError):
            self.prepare("darwin", run)
        self.assertFalse(self.custom.exists())

    def test_cli_exit_codes(self) -> None:
        run, _ = probe("0")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(dt.main(["prepare", "--test-dir", str(self.test_dir), "--sources", str(self.sources)],
                                     run, "darwin"), 0)
            self.assertEqual(dt.main(["prepare", "--test-dir", str(self.test_dir / "none"),
                                      "--sources", str(self.sources)], run, "darwin"), 1)
        self.assertTrue(self.custom.exists())


if __name__ == "__main__":
    unittest.main()
