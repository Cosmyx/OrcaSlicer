"""Checks of the Cosmyx connection page and of its hook lines.

CosmyxConnectionPage.hpp needs wxWidgets and wxGetApp(), which the Catch2
target of this feature does not build, so these tests read the source tree and
pin the facts the swap relies on: PrinterWebView.cpp carries exactly one
include and one call, the call is the first statement of
PrinterWebView::load_url(), the page path is the one Plater.cpp builds, and the
Cosmyx page is Orca's page with only the GIF changed. The choice itself is
covered by tests/test_connection_page.cpp.
"""

from __future__ import annotations

import hashlib
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
RESOURCES = REPO_ROOT / "resources"
VIEW = REPO_ROOT / "src" / "slic3r" / "GUI" / "PrinterWebView.cpp"
PLATER = REPO_ROOT / "src" / "slic3r" / "GUI" / "Plater.cpp"
CHOICE = REPO_ROOT / "src" / "slic3r" / "GUI" / "Cosmyx" / "ConnectionPage.hpp"
TESTS_CMAKE = REPO_ROOT / "tests" / "CMakeLists.txt"
ORCA_PAGE = RESOURCES / "web" / "orca" / "missing_connection.html"
COSMYX_PAGE = RESOURCES / "cosmyx" / "web" / "missing_connection.html"
COSMYX_GIF = COSMYX_PAGE.parent / "setup_connection.gif"
ORCA_GIF = ORCA_PAGE.parent / "setup_connection.gif"

INCLUDE = '#include "Cosmyx/CosmyxConnectionPage.hpp" // Cosmyx'
CALL = ("    Cosmyx::use_cosmyx_connection_page(url); "
        "// Cosmyx: Cosmyx setup GIF on a Cosmyx machine without a connection")
LOAD_URL = "void PrinterWebView::load_url(wxString& url, wxString apikey)"
TESTS_HOOK = ("add_subdirectory(${CMAKE_SOURCE_DIR}/cosmyx-src/connection-gif/tests "
              "${CMAKE_CURRENT_BINARY_DIR}/cosmyx_connection_gif) # Cosmyx")
# The user-provided Cosmyx setup GIF, taken unchanged from the earlier fork.
GIF_BLOB = "30ca9f052c421ae5936734328086dca02c786b50"


def attribute_values(html: str, name: str) -> set[str]:
    return set(re.findall(rf'\b{re.escape(name)}="([^"]+)"', html))


def git_blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def constant(name: str) -> str:
    source = CHOICE.read_text(encoding="utf-8")
    return re.search(rf'{name}\s*=\s*"([^"]+)"', source).group(1)


class ViewHookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.lines = VIEW.read_text(encoding="utf-8").splitlines()

    def test_include_follows_the_own_header(self) -> None:
        self.assertEqual(self.lines.count(INCLUDE), 1)
        self.assertEqual(self.lines[self.lines.index(INCLUDE) - 1], '#include "PrinterWebView.hpp"')

    def test_call_opens_load_url(self) -> None:
        start = self.lines.index(LOAD_URL)
        self.assertEqual(self.lines[start + 1], "{")
        self.assertEqual(self.lines[start + 2], CALL)
        self.assertEqual(self.lines.count(CALL), 1)

    def test_only_two_hook_lines(self) -> None:
        self.assertEqual([line for line in self.lines if "Cosmyx" in line], [INCLUDE, CALL])


class TestsHookTests(unittest.TestCase):
    def test_the_catch2_target_is_added_by_one_line(self) -> None:
        lines = TESTS_CMAKE.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines.count(TESTS_HOOK), 1)
        self.assertEqual(lines[lines.index(TESTS_HOOK) - 1], "add_subdirectory(sla_print)")
        self.assertEqual([line for line in lines if "connection-gif" in line], [TESTS_HOOK])


class OrcaPageTests(unittest.TestCase):
    def test_choice_names_the_page_plater_builds(self) -> None:
        # use_cosmyx_connection_page() only swaps the exact URL Plater.cpp
        # builds; a renamed upstream page would silently disable the swap.
        page = constant("ORCA_CONNECTION_PAGE")
        plater = PLATER.read_text(encoding="utf-8")
        self.assertEqual(plater.count(f'boost::filesystem::path(resources_dir()) / "{page}"'), 1)
        self.assertTrue((RESOURCES / page).is_file())

    def test_choice_names_the_cosmyx_page(self) -> None:
        self.assertEqual(RESOURCES / constant("COSMYX_CONNECTION_PAGE"), COSMYX_PAGE)


class CosmyxPageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.html = COSMYX_PAGE.read_text(encoding="utf-8")
        self.orca = ORCA_PAGE.read_text(encoding="utf-8")

    def test_same_translated_strings_as_orca(self) -> None:
        keys = attribute_values(self.orca, "data-i18n")
        self.assertTrue(keys)
        self.assertEqual(attribute_values(self.html, "data-i18n"), keys)

    def test_same_scripts_and_styles_as_orca(self) -> None:
        # The copy loads Orca's files from web/, never copies of them.
        def resolved(page: Path, html: str) -> set[Path]:
            links = attribute_values(html, "src") | attribute_values(html, "href")
            return {(page.parent / link).resolve() for link in links if not link.endswith(".gif")}

        self.assertEqual(resolved(COSMYX_PAGE, self.html), resolved(ORCA_PAGE, self.orca))

    def test_same_markup_as_orca_but_the_paths(self) -> None:
        # Undo the path changes and drop the explanatory comment: what is left
        # must be Orca's page, so an upstream edit of the page shows up here.
        copy = re.sub(r"<!--.*?-->\s*", "", self.html, flags=re.S)
        copy = copy.replace("../../web/orca/", "").replace("../../web/", "../")

        def words(text: str) -> list[str]:
            return text.split()

        self.assertEqual(words(copy), words(self.orca))

    def test_every_linked_file_exists(self) -> None:
        links = attribute_values(self.html, "src") | attribute_values(self.html, "href")
        self.assertGreater(len(links), 1)
        for link in links:
            with self.subTest(link=link):
                self.assertTrue((COSMYX_PAGE.parent / link).is_file())

    def test_shows_the_cosmyx_gif(self) -> None:
        self.assertIn("setup_connection.gif", attribute_values(self.html, "src"))
        data = COSMYX_GIF.read_bytes()
        self.assertTrue(data.startswith(b"GIF89a"))
        self.assertEqual(git_blob_id(data), GIF_BLOB)
        self.assertNotEqual(data, ORCA_GIF.read_bytes())

    def test_orca_page_and_gif_are_untouched(self) -> None:
        self.assertNotIn("Cosmyx", self.orca)


if __name__ == "__main__":
    unittest.main()
