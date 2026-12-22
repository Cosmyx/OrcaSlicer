"""Checks of the CosmoSlice name in the embedded browser's User-Agent.

The User-Agent is edited by hand in Orca's files, with no build step, so that a
merge conflicts as soon as upstream changes one of these lines. These tests read
the source and pin the edit: no file sends or looks for BBL-Slicer or BBL-Language
any more, the edited lines are exactly the marked ones, and the bundled pages still recognise
the slicer from the new User-Agent.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
WEBVIEW = REPO_ROOT / "src" / "slic3r" / "GUI" / "Widgets" / "WebView.cpp"
LOGIN = REPO_ROOT / "src" / "slic3r" / "GUI" / "WebUserLoginDialog.cpp"
PAGES_API = [REPO_ROOT / "resources" / "web" / folder / "globalapi.js"
             for folder in ("include", "guide/js", "dialog/js", "homepage/js")]

# The User-Agent tags only: the Bambu cloud header X-BBL-Language stays.
OLD_NAMES = (b"BBL-Slicer", b"BBL-Language/")
INCLUDE = '#include "slic3r/GUI/Cosmyx/CosmyxVersion.hpp" // Cosmyx'
VERSION = "Slic3r::GUI::CosmyxVersion::app_version()"
INDENT = " " * 47
MAC = ('"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) '
       'CosmoSlice/v%s (%s)", // Cosmyx')
WEBVIEW_LINES = [
    INCLUDE,
    '    return wxString::Format("%s CosmoSlice/v%s (%s)", stock, ' + VERSION + ', // Cosmyx',
    " " * 28 + 'Slic3r::GUI::wxGetApp().dark_mode() ? "dark" : "light"); // Cosmyx',
    INDENT + '"AppleWebKit/537.36 (KHTML, like Gecko) Chrome/107.0.0.0 Safari/537.36 Edg/107.0.1418.52 '
             'CosmoSlice/v%s (%s)", // Cosmyx',
    INDENT + VERSION + ', Slic3r::GUI::wxGetApp().dark_mode() ? "dark" : "light")); // Cosmyx',
    "        webView->SetUserAgent(wxString::Format(" + MAC,
    INDENT + VERSION + ', Slic3r::GUI::wxGetApp().dark_mode() ? "dark" : "light")); // Cosmyx',
    "        webView->SetUserAgent(wxString::Format(" + MAC,
    INDENT + VERSION + ', dark ? "dark" : "light")); // Cosmyx',
]
LOGIN_LINES = [
    INCLUDE,
    '        m_bbl_user_agent = wxString::Format("CosmoSlice/v%s", CosmyxVersion::app_version()); // Cosmyx',
]
PAGE_LINE = "\tlet bMatch=navigator.userAgent.match(  RegExp('CosmoSlice','i') ); // Cosmyx"


def shipped_sources() -> list[Path]:
    """The C++ sources and the bundled web pages: every text the app is built from or loads."""
    suffixes = {".cpp", ".hpp", ".h", ".c", ".mm", ".js", ".html", ".htm"}
    roots = [REPO_ROOT / "src", REPO_ROOT / "resources" / "web"]
    return sorted(path for root in roots for path in root.rglob("*") if path.suffix in suffixes and path.is_file())


def lines_of(path: Path) -> list[str]:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n").split("\n")


class UserAgentTests(unittest.TestCase):
    def test_no_file_sends_or_looks_for_the_old_name(self) -> None:
        found = [f"{path.relative_to(REPO_ROOT)}: {name.decode()}" for path in shipped_sources()
                 for name in OLD_NAMES if name in path.read_bytes()]
        self.assertEqual(found, [], "a Bambu name is back: upstream changed the User-Agent, review the change")

    def test_webview_edits_are_the_marked_lines(self) -> None:
        self.assertEqual([line for line in lines_of(WEBVIEW) if "Cosmyx" in line], WEBVIEW_LINES)

    def test_every_user_agent_carries_the_cosmoslice_version(self) -> None:
        text = WEBVIEW.read_text(encoding="utf-8")
        # Orca's Bambu client version went away with BBL-Slicer/v%s: each agent gives CosmoSlice's own.
        self.assertNotIn("get_bbl_client_version()", text)
        # Nothing reads the language tag, so it went too, with its variables.
        self.assertNotIn("language_code", text)
        self.assertEqual(text.count("CosmoSlice/v%s"), 4)
        self.assertEqual(text.count(VERSION), 4)

    def test_includes_follow_the_own_header(self) -> None:
        self.assertEqual(lines_of(WEBVIEW)[2:4], ['#include "slic3r/GUI/GUI_App.hpp"', INCLUDE])
        self.assertEqual(lines_of(LOGIN)[:2], ['#include "WebUserLoginDialog.hpp"', INCLUDE])

    def test_login_dialog_names_cosmoslice(self) -> None:
        self.assertEqual([line for line in lines_of(LOGIN) if "Cosmyx" in line], LOGIN_LINES)

    def test_bundled_pages_still_find_the_slicer(self) -> None:
        agent = MAC.split('"')[1] % ("2.5.3-8", "dark")
        pattern = re.search(r"RegExp\('([^']+)','i'\)", PAGE_LINE).group(1)
        self.assertIsNotNone(re.search(pattern, agent, re.IGNORECASE))
        for page in PAGES_API:
            with self.subTest(page=str(page.relative_to(REPO_ROOT))):
                self.assertEqual([line for line in lines_of(page) if "Cosmyx" in line], [PAGE_LINE])

    def test_pages_keep_their_line_endings(self) -> None:
        for page in PAGES_API:
            data = page.read_bytes()
            with self.subTest(page=str(page.relative_to(REPO_ROOT))):
                # All CRLF or all LF, as upstream wrote the file.
                self.assertIn(data.count(b"\r\n"), (0, data.count(b"\n")))


if __name__ == "__main__":
    unittest.main()
