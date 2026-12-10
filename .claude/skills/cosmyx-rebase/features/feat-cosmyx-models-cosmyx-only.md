# feat/cosmyx-models-cosmyx-only (PR #129)

Analysed commits: `git log --no-merges origin/feat/cosmyx-models-cosmyx-only --not origin/DEV origin/feat/cosmyx-machine-hook` (7 commits: `17abcdde39`, `7e03407542`, `dffa9b086d`, `3edc61cc0d`, `735d14a12e`, `5282a5caf9`, `fe0410a850`). Compared with `origin/feat/cosmyx-machine-hook` (`876fced408`) and `upstream/v2.5.2`. Bundle 8.

## Purpose

Adds a top-level "Cosmyx 3D Models" submenu to the empty-space (default) context menu and the plate context menu, right after "Add Handy models", shown only while the selected printer is a Cosmyx machine (decision 0223). Groups: "Calibration Models Dual Head" (Calage 1, 2 and 3 SNDT, Cube Bicolore), "Calibration Models Single Head" (Cosmyx Calage 1 Nova, Cosmyx Cube) and "Cosmyx Handy Models" (belt tension control, spool holder). Calage 1 offers to set the print preset's infill directions to 0 degrees; Calage 3 offers its base print settings and replaces the modifiers of the objects it just loaded (only those) with the boxes of a JSON calibration preset. Restores the models of the earlier Cosmyx branch (tag `cosmyx-2.3.1-7`) with portable file names. Decisions: 0050 to 0055, 0223 (edits 0222). Changelog slot: T5 (GUI).

This branch replaces the closed PR #92 (`feat/cosmyx-models`): the menu and its gating ship as one branch and one changelog line (decision 0223). Commit mapping from #92 (`git range-diff`, all identical patches): `c80ccd6af2` -> `17abcdde39` (feature), `48351460f0` -> `7e03407542` (tests), `91f388914d` -> `dffa9b086d` (docs), `662b5d79fa` -> `3edc61cc0d` (unknown option refusal), `877ef97e52` -> `735d14a12e` (icon palette). New: `5282a5caf9` (gating), `fe0410a850` (decision 0223, one changelog line).

## Parent and dependencies

- Parent: `feat/cosmyx-machine-hook` (PR #125), itself on `chore/cosmyx-foundation`. The gating reads `current_printer_is_cosmyx()` and `subscribe_printer_is_cosmyx()` from `src/slic3r/GUI/Cosmyx/CosmyxMachineHook.hpp` and relies on the `Tab.cpp` hook of that branch (see `feat-cosmyx-machine-hook.md`). Rebase that branch first.
- Data dependency: the flag is only true with the Cosmyx vendor bundle (`feat/cosmyx-profiles`, PR #126, vendor id `Cosmyx`); without it the submenu never shows.
- Uses the foundation GUI module (`src/slic3r/GUI/Cosmyx/Cosmyx.cmake`, glob of the folder and `logic/`); `tests/cosmyx/CMakeLists.txt` globs GUI `logic/*.cpp` into `cosmyx_tests`.
- Upstream symbols used: `MenuFactory::create_default_menu()`, `create_plate_menu()`, `update_default_menu()` (rebuilds the default menu in place), `append_submenu`, `append_menu_item` (`wxExtensions.hpp`), `Plater::load_files(files, LoadStrategy, ...)` returning loaded object indices, `LoadStrategy::LoadModel`, `Plater::take_snapshot`, `changed_object`, `get_view3D_canvas3D()`, `ObjectList::add_volumes_to_object_in_list`, `update_selections`, `MessageDialog`, `Tab::update_dirty`/`reload_config`, `preset_bundle->prints.get_edited_preset()`, `resources_dir()`, `Model::read_from_file`, `ModelObject`/`ModelVolume`, `DynamicPrintConfig::set_deserialize_strict`, icon loader (`resources/images/<name>.svg`), `wxEVT_DESTROY`.

## Changes

| File | Ownership | Exact hook line / anchor |
|---|---|---|
| `src/slic3r/GUI/GUI_Factories.cpp` | upstream hook (3 lines) | (1) `#include "Cosmyx/CosmyxModelsMenu.hpp" // Cosmyx` right after line 1 `#include "libslic3r/Config.hpp"`. (2) In `MenuFactory::create_default_menu()`, right after `append_submenu(&m_default_menu, sub_menu_handy, wxID_ANY, _L("Add Handy models"), "", "menu_add_part",` / `[]() {return true; }, m_parent);` and before the `// ORCA: Add Models` item: `Cosmyx::append_models_submenu(&m_default_menu, m_parent); // Cosmyx`. (3) In `MenuFactory::create_plate_menu()`, right after `append_submenu(menu, sub_menu_handy, wxID_ANY, _L("Add Handy models"), ...` and before its `// ORCA: Add Models` item: `Cosmyx::append_models_submenu(menu, m_parent); // Cosmyx`. The gating adds no upstream line (decision 0223). |
| `src/slic3r/GUI/Cosmyx/CosmyxModelsMenu.hpp`, `.cpp` | Cosmyx-owned | `append_models_submenu(wxMenu*, wxWindow* parent)`: one slot per menu (parent, anchor id = item appended just before, saved index, submenu item id); appends only if `current_printer_is_cosmyx()`; subscribes once (static flag) to the machine flag; on a flip to false destroys every slot's submenu, on a flip to true rebuilds it via `slot_insert_position()`; slots of a parent forgotten on its `wxEVT_DESTROY`; idempotent on re-entry from `update_default_menu()`. Load, infill suggestion and calibration preset flow with one undo snapshot. |
| `src/slic3r/GUI/Cosmyx/logic/CosmyxModels.hpp`, `.cpp` | Cosmyx-owned | wxWidgets-free catalogue (`cosmyx_models()`), `parse_calibration_preset()` (refuses malformed input and unknown options, `3edc61cc0d`), `make_modifier_mesh()`, `needs_zero_infill_direction()`, `differing_keys()`, `apply_calibration_modifiers()`. |
| `src/slic3r/GUI/Cosmyx/logic/MenuSlot.hpp`, `.cpp` | Cosmyx-owned | `slot_insert_position(item_ids, anchor_id, saved_index)`: after the anchor if present, else the saved index clamped to the end. |
| `resources/cosmyx/models/*.3mf`, `*.stl`, `resources/cosmyx/models/calibration/*.3mf` | Cosmyx-owned (assets) | Eight model files from `cosmyx-2.3.1-7`, lowercase names with underscores. |
| `resources/cosmyx/calibration/calage_3_modifiers.json` | Cosmyx-owned (data) | Calage 3 base settings (`infill_direction` 90, `solid_infill_direction` 90, `only_one_wall_first_layer`) and one region. |
| `resources/images/menu_add_part_cosmyx.svg` | new file in an upstream folder | Menu icon; must stay in `resources/images/` (the icon loader only looks there). Logo grey `#949494`, badge violet `#8000FF`, the palette of `menu_add_part` / `menu_add_modifier` (`735d14a12e`). Absent on v2.5.2 and DEV: no conflict possible. |
| `tests/cosmyx/test_cosmyx_models.cpp` | test | 10 Catch2 cases (see Verification). |
| `tests/cosmyx/test_cosmyx_menu_slot.cpp` | test | 6 Catch2 cases `[cosmyx][MenuSlot]`. |
| `scripts/cosmyx/tests/test_models_gating.py` | test | `FactoriesHookTests` (only the models menu hooks in `GUI_Factories.cpp`, each call follows the handy models item), `GatingSourceTests`. |
| `scripts/cosmyx/tests/test_models_icon.py` | test | `ModelsMenuIconTest` pins the icon palette. |
| `wiki/decisions/0050`..`0055`, `0223-models-menu-cosmyx-only.md` | docs | New decisions. |
| `wiki/decisions/0222-cosmyx-machine-detection.md` | docs (machine-hook's file) | Consumer list rewritten: the menu and its gating on this branch, both consumers based on the machine hook branch (`fe0410a850`). |
| `CHANGELOG.md` | docs | One GUI line under `<!-- cosmyx-slot: T5 -->` (menu, icon palette, Cosmyx-only gating, PR #129, decisions 0050..0055, 0223). |

Files touched outside Cosmyx-owned folders (`git diff origin/feat/cosmyx-machine-hook...origin/feat/cosmyx-models-cosmyx-only --stat`): `src/slic3r/GUI/GUI_Factories.cpp` (+3), `resources/images/menu_add_part_cosmyx.svg` (new file). No `test_foundation.py` or decision 0003 change: T5 is a foundation slot already listed in `SLOTS_BY_AREA["GUI"]`.

## Rebase risk zones

| Upstream file / anchor | In v2.5.2 | DEV vs v2.5.2 | Churn 2026 |
|---|---|---|---|
| `GUI_Factories.cpp` line 1 `#include "libslic3r/Config.hpp"` | present, line 1 | same | 78 commits on DEV since 2026-01-01 |
| `create_default_menu()` "Add Handy models" `append_submenu` | present, line 1715 (function at 1708), followed by `// ORCA: Add Models` at 1717 | line 1741 on DEV | same file |
| `create_plate_menu()` "Add Handy models" `append_submenu` | present, line 2080 (function at 1974), followed by `// ORCA: Add Models` at 2082 | line 2127 on DEV | same file |
| `update_default_menu()` destroys by labels `Add Primitive`, `Add Handy models`, `Show Labels` | present, lines 2805-2807 | DEV `GUI_Factories.cpp` +64/-11 vs tag elsewhere in the file | same file |

`git apply --check` of the branch's `GUI_Factories.cpp` hunk on the v2.5.2 file succeeds (offsets -26 and -47). Every anchor exists on v2.5.2. `resources/cosmyx/` and the icon are new files. The gating itself lives only in Cosmyx files, so it rebases with no upstream risk; its risk is the parent's `Tab.cpp` hook.

## Intent to preserve

- The "Cosmyx 3D Models" menu (icon `menu_add_part_cosmyx`, every OS, no platform check) appears at the top level of the empty-space and plate context menus, right after "Add Handy models", exactly once even after `update_default_menu()` rebuilds the menu. Items are found by id, never by translated label.
- It is shown only while the selected printer is a Cosmyx machine (decision 0223): hidden, not greyed out; destroyed on a flip to another printer, rebuilt right after "Add Handy models" on a flip back (saved index, clamped, when the anchor is gone); left out from the start when the first printer is not a Cosmyx machine. Rebuilt rather than detached: no menu item outside a menu, nothing leaks.
- Labels (msgids) stay as in decision 0055 so existing translations apply.
- Calage 3: modifiers replaced only on objects returned by `load_files` for this load; one undo snapshot; boxes rotated about X, Y then Z and translated in the rotated frame; base settings offered in a yes/no dialog, only differing keys applied.
- A calibration preset refuses unknown option keys (names the key).
- If upstream restructures the context menus, keep calling `append_models_submenu(menu, parent)` once per built menu right after the handy models entry; do not move logic or gating into upstream files. If `Plater::load_files` changes its return type, adapt only `CosmyxModelsMenu.cpp`. No command palette entries (decision 0053).

## Verification

Catch2 (`ctest --test-dir build -C Release -R cosmyx --output-on-failure`): `tests/cosmyx/test_cosmyx_models.cpp` ("Every Cosmyx model is shipped under a portable path", "Every Cosmyx group has models and a label", "Every Cosmyx model file loads", "The shipped Calage 3 preset parses", "A malformed calibration preset is refused", "A modifier box mesh keeps the original placement and faces outwards", "The zero infill direction suggestion triggers on any non-zero direction", "Only the preset settings that differ are reported", "Calibration modifiers replace only the modifiers of the given object", "Calibration modifiers apply to the shipped Calage 3 model"), `tests/cosmyx/test_cosmyx_menu_slot.cpp` (6 cases). `just test-scripts` (`test_models_gating.py`, `test_models_icon.py`, foundation slot checks); `just decisions`. GUI compile proof is the CI build of the branch. Manual: select a Cosmyx printer, right-click empty plate space and a plate ("Cosmyx 3D Models" present once, after "Add Handy models"); switch to another vendor's printer (gone); back to Cosmyx (back at the same place); load Calage 3 SNDT with another object on the plate, only the new object gets the modifier box. Context-menu GUI goldens change (regenerated on `test/cosmyx-gui-goldens`, not here).

## Known pitfalls

- `3edc61cc0d`: `set_deserialize_strict()` does not reject an unknown key (upstream's legacy-name pass clears it and only records it in the substitution context); `set_option()` passes its own context and throws when the key is recorded as unrecognized.
- Do not call `ModelObject::delete_volume()` to clear old modifiers: it folds the last volume's transform into the instances and moves the frame the boxes use (decision 0052).
- `update_default_menu()` rebuilds in place: a plain append would duplicate the item (decision 0050).
- Subscribing does not call the listener: the menu reads `current_printer_is_cosmyx()` when it builds, and the subscription is taken once (static flag).
- `.gitattributes` on DEV is `* text=auto` with no explicit binary rule for `.3mf`/`.stl`; git detects them as binary by content. They and the SVG must keep their bytes.
- New GUI sources must be listed for translation extraction (decision 0055); `localization/i18n/list.txt` is upstream-owned, handled by the translation task.
- `fe0410a850` edits decision 0222, a file of the parent branch: after rebasing the parent, keep this branch's consumer paragraph (it names this branch and `feat/cosmyx-printer-connection`).

## Shared files with other branches

- `src/slic3r/GUI/GUI_Factories.cpp`: only this branch (and the closed `feat/cosmyx-models`, and integration branches).
- `wiki/decisions/0222-cosmyx-machine-detection.md`: owned by `feat/cosmyx-machine-hook`; also edited by this branch; `feat/cosmyx-printer-connection` and `feat/cosmyx-connection-gif` carry the parent's version.
- `src/slic3r/GUI/Cosmyx/CosmyxMachineHook.*`: the parent's files, read only.
- `CHANGELOG.md` slot T5 (foundation slot, no `SLOTS_BY_AREA` change); `wiki/decisions` 0050..0059 range and 0223.
- `tests/cosmyx/CMakeLists.txt` globs GUI `logic/*.cpp`: `MenuSlot.cpp` and `CosmyxModels.cpp` are compiled into `cosmyx_tests` with every other branch's `logic/` files.
