# Connection GIF changelog

Feature `connection-gif`, pull request [#160](https://github.com/Cosmyx/OrcaSlicer/pull/160).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: two one-line hand edits of `src/slic3r/GUI/PrinterWebView.cpp` marked `Cosmyx` (one include, one
call opening `PrinterWebView::load_url()`), no build step and no upstream source list edit. The swap is header-only in
`src/slic3r/GUI/Cosmyx/CosmyxConnectionPage.hpp` and `ConnectionPage.hpp`, and uses the Cosmyx machine detection.
The page is `resources/cosmyx/web/missing_connection.html`, a copy of Orca's page that loads Orca's scripts and styles,
with the Cosmyx GIF next to it. The Catch2 tests are in `cosmyx-src/connection-gif/tests/`, added by one hook line in
`tests/CMakeLists.txt`, and `test_connection_page.py` pins the hook lines, the page path and the copy against Orca's
page.

## 1.0.0 - 2026-12-16 {#v1-0-0}

For CosmoSlice 2.5.3.8.

### New {#v1-0-0-new}

- On a Cosmyx machine with no print host, the Device tab shows the Cosmyx setup animation instead of Orca's. The text
  stays the same, translated, and every other printer keeps Orca's page, unchanged.
