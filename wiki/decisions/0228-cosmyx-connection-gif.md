# 0228. Cosmyx setup GIF on the Device tab

## Status

Accepted.

## Context

When the selected printer has no print host, the Device tab shows Orca's
"missing connection" page, `resources/web/orca/missing_connection.html`, with
an animated GIF of the Orca connection setup. A Cosmyx machine is set up
differently, so it should show the Cosmyx setup GIF instead. Every other
printer must keep Orca's page, unchanged.

Constraints:

- Zero conflict with upstream (`CLAUDE.local.md`): no upstream file may be
  replaced or edited beyond a one-line hook (decision 0002), so Orca's page
  and GIF stay as they are.
- The page is translated by `add_page_strings()` in `PrinterWebView.cpp`: a
  user script injected into the view, keyed by the page's `data-i18n` ids.
- "Is the printer a Cosmyx machine" is answered by the machine hook
  (decision 0222), never by matching the preset name.
- The GIF is a user-provided asset; it is taken unchanged from the earlier
  CosmoSlice fork (blob `30ca9f052c421ae5936734328086dca02c786b50`).

`Sidebar::update_all_preset_comboboxes()` (`Plater.cpp`) builds Orca's page
URL whenever the printer has no web UI and sends it to the main frame, which
hands it to `PrinterWebView::load_url()`. That function is the only way a URL
reaches the view: the lazy first build, the deferred load while the tab is
hidden and every printer change go through it. `Tab::on_presets_changed()`
calls `Sidebar::update_presets(TYPE_PRINTER)`, which calls
`update_all_preset_comboboxes()`, so the page is rebuilt on every printer
change, the first load at startup included. No subscription to the machine
flag is needed. Selecting the Device tab reloads the current page (to replay
the GIF), whichever page it is.

## Decision

- `resources/cosmyx/web/missing_connection.html` is a copy of Orca's page:
  same markup, same `data-i18n` keys, so the same injected strings translate
  it in every language. It loads Orca's scripts and styles from `web/` by
  relative path (`../../web/...`) and shows `setup_connection.gif` from its
  own folder, which holds the Cosmyx GIF.
- `src/slic3r/GUI/Cosmyx/logic/ConnectionPage.{hpp,cpp}` (wxWidgets-free):
  `connection_page(bool printer_is_cosmyx)` returns the page path relative to
  the resources folder: `cosmyx/web/missing_connection.html` for a Cosmyx
  machine, `web/orca/missing_connection.html` otherwise.
- `src/slic3r/GUI/Cosmyx/CosmyxConnectionPage.{hpp,cpp}`:
  `use_cosmyx_connection_page(wxString& url)` rebuilds Orca's page URL with
  `file_url_from_path(resources_dir() / page)`, exactly as `Plater.cpp` does,
  and when `url` equals it, replaces it with the page that
  `connection_page(current_printer_is_cosmyx())` names. Any other URL (a
  printer's own web UI) is left untouched.
- Upstream hook, `src/slic3r/GUI/PrinterWebView.cpp`, two lines tagged
  `// Cosmyx`:
  - after `#include "PrinterWebView.hpp"` (line 1):
    `#include "Cosmyx/CosmyxConnectionPage.hpp" // Cosmyx`
  - first statement of `PrinterWebView::load_url()`:
    `Cosmyx::use_cosmyx_connection_page(url); // Cosmyx: ...`
- Why there and not in `Plater.cpp` where the URL is built: the build site is
  an `if` without braces, so the swap would have to follow the whole
  `if`/`else` block, and `Plater.cpp` line 2 already carries the include of
  feat/cosmyx-printer-connection, so a second include there would conflict
  between sibling branches. `PrinterWebView.cpp` is touched by no other Cosmyx
  branch, and `load_url()` is the single choke point.

## Consequences

- A non-Cosmyx printer gets the very URL upstream built: the function returns
  without changing it.
- If upstream renames or moves its page, the swap silently stops and Orca's
  page shows. `scripts/cosmyx/tests/test_connection_page.py` pins the page
  path against `Plater.cpp`, the two hook lines, the shared `data-i18n` keys
  and the linked files; `tests/cosmyx/test_cosmyx_connection_page.cpp` covers
  the choice and that the Cosmyx page and GIF ship. If upstream changes its
  page markup or adds strings, the Cosmyx copy follows by hand (the key test
  fails until it does).
- The flatpak test asset keeps `resources/cosmyx` (decision 0005), so the GIF
  (700 KB) is in it; the C++ test reads nothing under `resources/web`, which
  that asset drops.
- Removing it: delete the two `PrinterWebView.cpp` lines,
  `CosmyxConnectionPage.*`, `logic/ConnectionPage.*`, `resources/cosmyx/web/`
  and both tests.
