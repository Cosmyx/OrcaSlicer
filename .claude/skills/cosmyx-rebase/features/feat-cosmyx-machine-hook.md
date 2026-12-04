# feat/cosmyx-machine-hook (PR #125)

Own commits: `git log --no-merges origin/feat/cosmyx-machine-hook --not origin/DEV origin/chore/cosmyx-foundation` (5 commits: `26ebbe34bb`, `95ebd61e19`, `1939d2418a`, `6c5b823551`, `876fced408`). Compared with `origin/DEV` and `upstream/v2.5.2`.

## Purpose

The GUI learns whether the selected printer is a Cosmyx machine: its preset, or the system preset it inherits from, belongs to the Cosmyx printer bundle (vendor id `Cosmyx`, compared exactly; a custom printer with no system parent is not one). Cosmyx-only features read the flag when they build their UI and follow its flips each time the printer changes, the first preset load at startup included (decision 0222). Nothing visible changes by itself: the consumers are separate branches stacked on it, the "Cosmyx 3D Models" submenu (`feat/cosmyx-models-cosmyx-only`, #129, decision 0223), the Cosmyx connection GIF (`feat/cosmyx-connection-gif`, #133) and, in bundle 9, the Cosmyx printer dialog (`feat/cosmyx-printer-connection`, #127). Changelog slot T28 (GUI).

## Parent and dependencies

- Parent: `chore/cosmyx-foundation` (`876fced408` moved it off `feat/cosmyx-models`, whose PR #92 is closed; decision 0222).
- Children: `feat/cosmyx-models-cosmyx-only` (#129), `feat/cosmyx-connection-gif` (#133), `feat/cosmyx-printer-connection` (#127, bundle 9); each uses `current_printer_is_cosmyx()` and the subscription.
- Data dependency: the flag is only ever true with the Cosmyx vendor bundle (`feat/cosmyx-profiles`, PR #126, vendor id `Cosmyx`). Without it no Cosmyx-only feature ever shows.
- Upstream APIs it relies on: `Tab::on_presets_changed()` with its `if (m_type == Preset::TYPE_PRINTER)` block calling `wxGetApp().switch_printer_agent()`, `PresetCollection::get_edited_preset_with_vendor_profile()`, `VendorProfile::id`, `wxGetApp().preset_bundle`.

## Changes

| File | Kind | What it does |
|------|------|--------------|
| `src/slic3r/GUI/Tab.cpp` | upstream hook | `#include "Cosmyx/CosmyxMachineHook.hpp" // Cosmyx` right after `#include "Tab.hpp"` (line 2; line 1 is a comment). In `Tab::on_presets_changed()`, inside the `TYPE_PRINTER` block, right after `wxGetApp().switch_printer_agent();`: `Cosmyx::notify_printer_changed(); // Cosmyx: Cosmyx machine flag (decision 0222)`. |
| `src/libslic3r/Cosmyx/CosmyxMachine.hpp`, `.cpp` | Cosmyx-owned | `COSMYX_VENDOR_ID`, `is_cosmyx_vendor()`, `is_cosmyx_printer(const PresetBundle&)`. |
| `src/slic3r/GUI/Cosmyx/logic/FlipNotifier.hpp`, `.cpp` | Cosmyx-owned | wxWidgets-free cached boolean, listeners called on the first value and each flip only. |
| `src/slic3r/GUI/Cosmyx/CosmyxMachineHook.hpp`, `.cpp` | Cosmyx-owned | `current_printer_is_cosmyx()`, `subscribe_printer_is_cosmyx()` / `unsubscribe_printer_is_cosmyx()`, `notify_printer_changed()`. |
| `tests/cosmyx/test_cosmyx_machine.cpp`, `test_cosmyx_flip_notifier.cpp` | test | Catch2 cases for vendor detection and the notifier. |
| `scripts/cosmyx/tests/test_machine_hook.py` | test | Pins the two `Tab.cpp` hook lines and their anchors. |
| `scripts/cosmyx/tests/test_foundation.py`, `wiki/decisions/0003-changelog-slots.md` | foundation data | T28 added to the GUI slot list. |
| `wiki/decisions/0222-cosmyx-machine-detection.md` | data (docs) | The decision (models-cosmyx-only appends a paragraph to it). |
| `CHANGELOG.md` | data (docs) | One GUI line under `<!-- cosmyx-slot: T28 -->`, opened right after T11f. |

## Rebase risk zones

| Upstream file / function | In v2.5.2 | DEV vs v2.5.2 | Churn 2026 |
|--------------------------|-----------|---------------|-----------|
| `src/slic3r/GUI/Tab.cpp`, include block | `#include "Tab.hpp"` at line 2 | same line on DEV; 99 changed lines in the file | 424 commits on DEV |
| `src/slic3r/GUI/Tab.cpp`, `Tab::on_presets_changed()` | `wxGetApp().switch_printer_agent();` at line 2834 | same line on DEV | 424 commits on DEV |

The `Tab.cpp` anchors are unchanged on v2.5.2.

## Intent to preserve

- One flag, read from the edited printer preset's vendor id, exactly `Cosmyx`; never the vendor name, never a translated label.
- The hook runs on every printer change, the first preset load at startup included: no second hook for startup.

If upstream moves the printer-agent switch: keep `notify_printer_changed()` at the point where every printer preset change (startup included) passes, in the printer tab's preset-changed path. If `get_edited_preset_with_vendor_profile()` changes, adapt only `CosmyxMachine.cpp`.

## Verification

Catch2 `tests/cosmyx/test_cosmyx_machine.cpp`, `test_cosmyx_flip_notifier.cpp` (in `cosmyx_tests`, run by the CI build); `python3 scripts/cosmyx/run_script_tests.py` (hook pins, slot list); `just decisions`. The visible checks live in the consumers' sheets.

## Known pitfalls

- Subscribing does not call the listener: a consumer must read `current_printer_is_cosmyx()` when it builds its UI.
- Its `test_foundation.py` `SLOTS_BY_AREA["GUI"]` line is a one-line list, so every branch adding a GUI slot (dark-default, external-machines, update-check, printer-connection) conflicts textually there: keep the union of the slots.

## Shared files with other branches

- `src/slic3r/GUI/Tab.cpp`: only this branch.
- `CHANGELOG.md` (slot T28, right after T11f, like T24, T26, T31, T33, T34: keep every block), `test_foundation.py` and decision 0003 (union of slots), `wiki/decisions` number 0222.
