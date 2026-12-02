"""Checks of the Cosmyx connection page (decision 0228): PrinterWebView.cpp
carries exactly one include and one call, the call is the first statement of
PrinterWebView::load_url(), the Cosmyx page reuses the translated strings of
Orca's page, and every file it loads exists.

The C++ choice itself is covered by tests/cosmyx/test_cosmyx_connection_page.cpp.
These checks read the whole source tree, which the flatpak test asset does not
ship (decision 0005)."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
RESOURCES = REPO_ROOT / "resources"
VIEW = REPO_ROOT / "src" / "slic3r" / "GUI" / "PrinterWebView.cpp"
PLATER = REPO_ROOT / "src" / "slic3r" / "GUI" / "Plater.cpp"
LOGIC = REPO_ROOT / "src" / "slic3r" / "GUI" / "Cosmyx" / "logic" / "ConnectionPage.cpp"
ORCA_PAGE = RESOURCES / "web" / "orca" / "missing_connection.html"
COSMYX_PAGE = RESOURCES / "cosmyx" / "web" / "missing_connection.html"
INCLUDE = '#include "Cosmyx/CosmyxConnectionPage.hpp" // Cosmyx'
CALL = "Cosmyx::use_cosmyx_connection_page(url); // Cosmyx"
LOAD_URL = "void PrinterWebView::load_url(wxString& url, wxString apikey)"


def attribute_values(html: str, name: str) -> set[str]:
    return set(re.findall(rf'\b{re.escape(name)}="([^"]+)"', html))


def require_upstream(test: unittest.TestCase, *paths: Path) -> None:
    """Skips, saying why, on a base whose upstream lacks the page or the view."""
    for path in paths:
        if not path.is_file():
            test.skipTest(f"upstream base has no {path.relative_to(REPO_ROOT).as_posix()}")


class HookTests(unittest.TestCase):
    def setUp(self) -> None:
        require_upstream(self, VIEW)
        self.lines = VIEW.read_text(encoding="utf-8").splitlines()

    def test_include_follows_the_own_header(self) -> None:
        index = self.lines.index('#include "PrinterWebView.hpp"')
        self.assertEqual(self.lines[index + 1], INCLUDE)

    def test_call_opens_load_url(self) -> None:
        start = self.lines.index(LOAD_URL)
        self.assertEqual(self.lines[start + 1], "{")
        self.assertTrue(self.lines[start + 2].strip().startswith(CALL), self.lines[start + 2])

    def test_only_two_hook_lines(self) -> None:
        mine = [line for line in self.lines if "// Cosmyx" in line]
        self.assertEqual(len(mine), 2)


class OrcaPageTests(unittest.TestCase):
    def test_logic_names_the_page_plater_builds(self) -> None:
        # use_cosmyx_connection_page() only swaps the exact URL Plater.cpp
        # builds; a renamed upstream page would silently disable the swap.
        require_upstream(self, PLATER)
        logic = LOGIC.read_text(encoding="utf-8")
        page = re.search(r'ORCA_CONNECTION_PAGE\s*=\s*"([^"]+)"', logic).group(1)
        plater = PLATER.read_text(encoding="utf-8")
        self.assertIn(f'boost::filesystem::path(resources_dir()) / "{page}"', plater)
        self.assertTrue((RESOURCES / page).is_file())


class CosmyxPageTests(unittest.TestCase):
    def setUp(self) -> None:
        require_upstream(self, ORCA_PAGE)
        self.html = COSMYX_PAGE.read_text(encoding="utf-8")

    def test_same_translated_strings_as_orca(self) -> None:
        orca = attribute_values(ORCA_PAGE.read_text(encoding="utf-8"), "data-i18n")
        self.assertTrue(orca)
        self.assertEqual(attribute_values(self.html, "data-i18n"), orca)

    def test_same_scripts_and_styles_as_orca(self) -> None:
        # The copy loads Orca's files from web/, never copies of them.
        def resolved(page: Path, html: str) -> set[Path]:
            links = attribute_values(html, "src") | attribute_values(html, "href")
            return {(page.parent / link).resolve() for link in links if not link.endswith(".gif")}

        orca = resolved(ORCA_PAGE, ORCA_PAGE.read_text(encoding="utf-8"))
        self.assertEqual(resolved(COSMYX_PAGE, self.html), orca)

    def test_every_linked_file_exists(self) -> None:
        links = attribute_values(self.html, "src") | attribute_values(self.html, "href")
        self.assertGreater(len(links), 1)
        for link in links:
            with self.subTest(link=link):
                self.assertTrue((COSMYX_PAGE.parent / link).is_file())

    def test_shows_the_cosmyx_gif(self) -> None:
        self.assertIn("setup_connection.gif", attribute_values(self.html, "src"))
        cosmyx_gif = COSMYX_PAGE.parent / "setup_connection.gif"
        orca_gif = ORCA_PAGE.parent / "setup_connection.gif"
        self.assertTrue(cosmyx_gif.read_bytes().startswith(b"GIF89a"))
        self.assertNotEqual(cosmyx_gif.read_bytes(), orca_gif.read_bytes())


if __name__ == "__main__":
    unittest.main()
