# feat/cosmyx-connection-gif (PR #133)

Analysed commits: `git log --no-merges origin/feat/cosmyx-connection-gif --not origin/DEV origin/feat/cosmyx-machine-hook` (3 commits: `6d3b485a55`, `3baf0bd41a`, `1590a50038`). Compared with `origin/feat/cosmyx-machine-hook` (`876fced408`) and `upstream/v2.5.2`. Bundle 8.

## Purpose

When the selected printer has no print host, the Device tab shows Orca's "missing connection" page with Orca's setup GIF. On a Cosmyx machine it now shows a Cosmyx copy of that page, with the same text and `data-i18n` keys (translated by the same injected strings) and the Cosmyx setup GIF, taken unchanged from the earlier fork (blob `30ca9f052c421ae5936734328086dca02c786b50`). Every other printer keeps Orca's page and URL unchanged. Decision 0228. Changelog slot T33 (GUI, new).

## Parent and dependencies

- Parent: `feat/cosmyx-machine-hook` (PR #125). The choice uses `current_printer_is_cosmyx()` from `src/slic3r/GUI/Cosmyx/CosmyxMachineHook.hpp` (decision 0222, see `feat-cosmyx-machine-hook.md`), never the preset name. No subscription to the flag: `Tab::on_presets_changed()` -> `Sidebar::update_presets(TYPE_PRINTER)` -> `update_all_preset_comboboxes()` rebuilds the page URL on every printer change, startup included (decision 0228). `current_printer_is_cosmyx()` reads the edited preset bundle live (not the notifier's cached value), so it does not matter that `update_presets(m_type)` runs before the parent's `Cosmyx::notify_printer_changed()` line in `Tab::on_presets_changed()`.
- Data dependency: the flag is only true with the Cosmyx vendor bundle (`feat/cosmyx-profiles`, PR #126).
- Upstream things it relies on: `PrinterWebView::load_url(wxString& url, wxString apikey)` as the single path every URL takes to the view; `Sidebar::update_all_preset_comboboxes()` in `Plater.cpp` building `file_url_from_path(boost::filesystem::path(resources_dir()) / "web/orca/missing_connection.html")`; `add_page_strings()` in `PrinterWebView.cpp` translating the page by `data-i18n` ids (`printer_connection`, `printer_connection_setup`); Orca's page assets `web/orca/css/home.css`, `web/orca/css/dark.css`, `web/include/i18n.js`, `web/include/jquery-3.6.0.min.js`, `web/homepage/js/json2.js`, `web/homepage/js/globalapi.js`, `web/homepage/js/home.js`.

## Changes

| File | Ownership | Exact hook line / anchor |
|---|---|---|
| `src/slic3r/GUI/PrinterWebView.cpp` | upstream hook (2 lines) | (1) `#include "Cosmyx/CosmyxConnectionPage.hpp" // Cosmyx` right after line 1 `#include "PrinterWebView.hpp"`. (2) First statement of `void PrinterWebView::load_url(wxString& url, wxString apikey)`, right after its opening `{` and before the commented `//    this->Show();`: `Cosmyx::use_cosmyx_connection_page(url); // Cosmyx: Cosmyx connection GIF (decision 0228)`. |
| `src/slic3r/GUI/Cosmyx/CosmyxConnectionPage.hpp`, `.cpp` | Cosmyx-owned | `use_cosmyx_connection_page(wxString& url)`: rebuilds Orca's URL the way `Plater.cpp` does (`file_url_from_path(resources_dir() / page)`) and, when `url` equals it, replaces it with `connection_page(current_printer_is_cosmyx())`. Any other URL is left as is. |
| `src/slic3r/GUI/Cosmyx/logic/ConnectionPage.hpp`, `.cpp` | Cosmyx-owned | wxWidgets-free: `ORCA_CONNECTION_PAGE = "web/orca/missing_connection.html"`, `COSMYX_CONNECTION_PAGE = "cosmyx/web/missing_connection.html"`, `connection_page(bool)`. |
| `resources/cosmyx/web/missing_connection.html` | Cosmyx-owned (data) | Copy of Orca's page; loads Orca's styles and scripts through `../../web/...`, shows `setup_connection.gif` from its own folder. |
| `resources/cosmyx/web/setup_connection.gif` | Cosmyx-owned (asset, 700722 bytes) | The Cosmyx setup GIF, user-provided, unchanged. |
| `tests/cosmyx/test_cosmyx_connection_page.cpp` | test | 3 Catch2 cases `[cosmyx][ConnectionPage]`; reads only `resources/cosmyx` (the flatpak test asset drops `resources/web`, decision 0005). |
| `scripts/cosmyx/tests/test_connection_page.py` | test | `HookTests` (include follows the own header, call opens `load_url`, only two hook lines), `OrcaPageTests` (logic names the page `Plater.cpp` builds), `CosmyxPageTests` (same translated strings, same scripts and styles as Orca, every linked file exists, shows the Cosmyx GIF). |
| `scripts/cosmyx/tests/test_foundation.py` | foundation data | `SLOTS_BY_AREA["GUI"]` gains `"T33"` (after `"T28"`). |
| `wiki/decisions/0003-changelog-slots.md` | foundation data | `GUI` marker list gains T33. |
| `wiki/decisions/0228-cosmyx-connection-gif.md` | docs | The decision. |
| `CHANGELOG.md` | docs | New `<!-- cosmyx-slot: T33 -->` block in `### GUI`, opened right after the T28 block (machine hook line) and before `### i18n`; PR #133, decision 0228. |

Files touched outside Cosmyx-owned folders (`git diff origin/feat/cosmyx-machine-hook...origin/feat/cosmyx-connection-gif --stat`): only `src/slic3r/GUI/PrinterWebView.cpp` (+2). Orca's page and GIF (`resources/web/orca/`) are not touched.

## Rebase risk zones

| Upstream file / anchor | In v2.5.2 | DEV vs v2.5.2 | Churn 2026 |
|---|---|---|---|
| `PrinterWebView.cpp` line 1 `#include "PrinterWebView.hpp"` | present, line 1 | same | 18 commits on DEV since 2026-01-01 |
| `PrinterWebView::load_url(wxString& url, wxString apikey)` opening | present, line 225, body starts `//    this->Show();` | line 226 on DEV; file +4/-2 elsewhere | same file |
| `Plater.cpp` page URL `"web/orca/missing_connection.html"` (pinned by `OrcaPageTests`, not edited) | present, line 3848 | - | - |
| `resources/web/orca/missing_connection.html` keys and linked files (pinned by `CosmyxPageTests`) | `data-i18n` `printer_connection`, `printer_connection_setup`; same 2 styles and 5 scripts | identical on DEV | - |

`git apply --check` of the branch's `PrinterWebView.cpp` hunk on the v2.5.2 file succeeds (offset -1). Every anchor and every linked Orca asset exists on v2.5.2.

## Intent to preserve

- A Cosmyx machine without a connection shows the Cosmyx page and GIF; any other printer gets the very URL upstream built; a printer's own web UI URL is never replaced.
- The swap happens at the single choke point every URL passes (`load_url()`), not where `Plater.cpp` builds the URL (an `if` without braces, and `Plater.cpp` line 2 already carries the include of `feat/cosmyx-printer-connection`, decision 0228).
- Orca's page and GIF stay untouched (no upstream file replaced); the Cosmyx page keeps Orca's markup and `data-i18n` keys so translations apply.
- If upstream moves or renames its page, update `ORCA_CONNECTION_PAGE` only, and the Cosmyx copy by hand if the markup or keys change. If upstream adds another URL entry path that bypasses `load_url()`, move the call to the new choke point; keep it one line.

## Verification

Catch2 `tests/cosmyx/test_cosmyx_connection_page.cpp` ("A printer that is not a Cosmyx machine keeps Orca's page", "A Cosmyx machine gets the Cosmyx page", "The Cosmyx page and its GIF ship in the resources"): `ctest --test-dir build -C Release -R cosmyx --output-on-failure`. `just test-scripts` (`test_connection_page.py`, foundation slot checks); `just decisions`. Manual: select a Cosmyx printer with no print host, open the Device tab (Cosmyx GIF, translated text); select another vendor's printer without host (Orca's GIF); a printer with a host shows its web UI.

## Known pitfalls

- If upstream renames its page or changes how `Plater.cpp` builds the URL, the string comparison silently fails and Orca's page shows; `OrcaPageTests` catches it.
- If upstream adds strings or changes the page markup, `test_same_translated_strings_as_orca` / `test_same_scripts_and_styles_as_orca` fail until the Cosmyx copy follows.
- The Cosmyx page reaches Orca's assets by relative path `../../web/...` from `resources/cosmyx/web/`: moving either folder breaks styles and scripts.
- The GIF is a user-provided asset: never regenerate or replace it; `.gitattributes` (`* text=auto`) detects it as binary by content.
- The flatpak test asset keeps `resources/cosmyx` (decision 0005), so the GIF is in it; the C++ test must not read `resources/web`.

## Shared files with other branches

- `src/slic3r/GUI/PrinterWebView.cpp`: no other Cosmyx feature branch edits it (integration and release branches carry it).
- `scripts/cosmyx/tests/test_foundation.py` `SLOTS_BY_AREA["GUI"]` (one-line list) and decision 0003: every branch adding a GUI slot (machine-hook T28, dark-default, external-machines, update-check, printer-connection) conflicts textually there; keep the union of the slots.
- `CHANGELOG.md` slot T33, opened after the T28 block like the other new GUI slots: keep every block.
- `wiki/decisions` number 0228.
