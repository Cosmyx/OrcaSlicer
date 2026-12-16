"""Include-what-you-use checks of the cloud in development header.

The header is included by GUI_App.cpp before MainFrame.hpp, and GUI_App.hpp
only forward-declares MainFrame, so a header that passes wxGetApp().mainframe
on as a wxWindow* must include MainFrame.hpp itself: without it the MainFrame
type is incomplete and the conversion to wxWindow* does not compile. The check
covers every Cosmyx GUI source, not only this header.
"""

from __future__ import annotations

import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
COSMYX_GUI = REPO_ROOT / "src" / "slic3r" / "GUI" / "Cosmyx"
HEADER = COSMYX_GUI / "CloudInDevelopment.hpp"
MAINFRAME_INCLUDE = '#include "slic3r/GUI/MainFrame.hpp"'


def cosmyx_gui_sources() -> list[Path]:
    return sorted(p for p in COSMYX_GUI.rglob("*") if p.suffix in (".hpp", ".cpp", ".h"))


class MainFrameIncludeTests(unittest.TestCase):
    def test_header_is_scanned(self) -> None:
        self.assertIn(HEADER, cosmyx_gui_sources())

    def test_every_mainframe_user_includes_mainframe_header(self) -> None:
        for path in cosmyx_gui_sources():
            text = path.read_text(encoding="utf-8")
            if "wxGetApp().mainframe" not in text:
                continue
            with self.subTest(path=path.relative_to(REPO_ROOT).as_posix()):
                self.assertIn(MAINFRAME_INCLUDE, text.splitlines())


if __name__ == "__main__":
    unittest.main()
