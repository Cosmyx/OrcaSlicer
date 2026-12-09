"""Breaker round on the first-real-build fixes: display_tests must write the
exact names ctest registers through catch_discover_tests, and only for cases
that carry the guard; the NSIS /D= switch must reach the installer unquoted;
an artifact with several AppImages must not pass on the strength of one."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import display_tests as dt  # noqa: E402
import test_artifact_checks_linux as linux_tests  # noqa: E402
import test_artifact_checks_windows as windows_tests  # noqa: E402
from artifact_checks import linux  # noqa: E402

GUARD = '''#if defined(__linux__)
    if (!std::getenv("DISPLAY") && !std::getenv("WAYLAND_DISPLAY"))
        SKIP("This test needs a display (for example, xvfb-run).");
#endif
'''


class RegisteredNameTests(unittest.TestCase):
    """CTEST_CUSTOM_TESTS_IGNORE matches exact ctest names, and ctest names are
    the names Catch2 lists (CatchAddTests.cmake: add_test(plain_name ...))."""

    def test_scenario_is_registered_with_its_prefix(self) -> None:
        # catch_test_macros.hpp: #define SCENARIO( ... ) TEST_CASE( "Scenario: " __VA_ARGS__ )
        # Upstream's fff_print suites use SCENARIO; a guarded one must be ignored
        # under the name ctest runs, or it still SIGTRAPs on a headless Mac.
        source = 'SCENARIO("a window opens", "[Gui]")\n{\n' + GUARD + "}\n"
        self.assertEqual(dt.guarded_in(source), ["Scenario: a window opens"])

    def test_template_test_case_is_registered_once_per_type(self) -> None:
        # catch_template_test_registry.hpp: Name " - " + type, one case per type.
        source = 'TEMPLATE_TEST_CASE("a canvas draws", "[Gui]", int, float)\n{\n' + GUARD + "}\n"
        self.assertEqual(sorted(dt.guarded_in(source)), ["a canvas draws - float", "a canvas draws - int"])


class GuardOwnershipTests(unittest.TestCase):
    def test_a_guard_in_a_helper_after_a_case_does_not_ignore_that_case(self) -> None:
        # A case body ends at its closing brace, not at the next TEST_CASE: a
        # helper defined between two cases holds the guard for the case that
        # calls it. Keeping "plain maths" off the run drops a test that needs no
        # display (a weakened check), while "a dialog opens" still runs and traps.
        source = (
            'TEST_CASE("plain maths", "[Unit]")\n{\n    CHECK(1 + 1 == 2);\n}\n\n'
            "static void need_display()\n{\n" + GUARD + "}\n\n"
            'TEST_CASE("a dialog opens", "[Mcp]")\n{\n    need_display();\n}\n'
        )
        self.assertNotIn("plain maths", dt.guarded_in(source))


def nsis_install_dir(args: list[str]) -> str | None:
    """The folder an NSIS installer started with args installs to, as its own
    command-line parser reads it (exehead WinMain): a switch counts only when
    the four characters ' /D=' stand as is in the command line, so a quoted
    "/D=..." is ignored and the default folder is used (None)."""
    line = subprocess.list2cmdline(args)
    at = line.find(" /D=")
    return line[at + 4:] if at >= 0 else None


class NsisQuotingTests(unittest.TestCase):
    def test_install_folder_with_a_space_reaches_nsis_unquoted(self) -> None:
        # subprocess on Windows joins a list with list2cmdline, which quotes an
        # argument holding a space: "/D=C:\a b\installed". NSIS then ignores /D=
        # and installs to its default folder, so Uninstall.exe is never where
        # the check looks. The policy comment itself says /D= must be unquoted.
        case = windows_tests.CollectTests("test_collects_every_pe")
        case.setUp()
        self.addCleanup(case.doCleanups)
        plain = case.fake_run

        def run(args, **kwargs):
            args = [str(a) for a in args]
            if args[1:2] == ["/S"]:
                case.calls.append(args)
                target = nsis_install_dir(args)
                if target is not None:
                    Path(target).mkdir(parents=True)
                    (Path(target) / "Uninstall.exe").write_bytes(windows_tests.pe_bytes())
                return subprocess.CompletedProcess(args, 0, "", "")
            return plain(args, **kwargs)
        case.fake_run = run
        collected = case.collect(work=Path(case.tmp.name) / "check out")
        failed = [r for r in collected.records if r.status == "fail"]
        self.assertFalse(failed, failed)
        self.assertIn("installed/Uninstall.exe", [i.path for i in collected.items])


class SeveralAppImagesTests(unittest.TestCase):
    def test_an_artifact_with_two_appimages_does_not_pass_on_one(self) -> None:
        # The fix picks the first .AppImage by name; a second one in the same
        # artifact is never extracted, run or sliced, yet the artifact passes.
        # Either every AppImage is checked or the artifact fails as ambiguous.
        case = linux_tests.CheckTests("test_full_flow")
        case.setUp()
        self.addCleanup(case.doCleanups)
        name = f"OrcaSlicer_Linux_ubuntu_2404_{linux_tests.TAG}"
        (case.artifacts / name / "zz_other.AppImage").write_bytes(b"not an AppImage")
        artifact = next(a for a in case.artifacts_list() if a.name == name)
        records = linux.check(case.artifacts, [artifact], case.work, case.subject, linux_tests.EXPECTATIONS, True,
                              case.fake_run)
        extracted = [c[0] for c in case.calls if c[-1] == "--appimage-extract"]
        failed = [r for r in records if r.status == "fail"]
        self.assertTrue(failed or len(extracted) == 2, (extracted, records))


if __name__ == "__main__":
    unittest.main()
