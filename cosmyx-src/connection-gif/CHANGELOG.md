# Connection GIF changelog

What the `printer/show-cosmyx-connection-gif` branch changes in the Device tab
page shown when a printer has no connection set up, newest first. One dated
entry per change, in plain words.

## 2026-12-16

- On a Cosmyx machine with no print host, the Device tab shows the Cosmyx
  setup animation instead of Orca's, with the same translated text. Every
  other printer keeps Orca's page, unchanged.
- Done by two one-line hand edits of `src/slic3r/GUI/PrinterWebView.cpp`
  marked `Cosmyx` (one include, one call opening `PrinterWebView::load_url()`),
  no build step and no upstream source list edit: the swap is header-only in
  `src/slic3r/GUI/Cosmyx/CosmyxConnectionPage.hpp` and `ConnectionPage.hpp`,
  and uses the Cosmyx machine detection. The page is
  `resources/cosmyx/web/missing_connection.html`, a copy of Orca's page that
  loads Orca's scripts and styles, with the Cosmyx GIF next to it. The Catch2
  tests are in `cosmyx-src/connection-gif/tests/`, added by one hook line in
  `tests/CMakeLists.txt`, and `test_connection_page.py` pins the hook lines,
  the page path and the copy against Orca's page.
