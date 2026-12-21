# Models menu changelog

Feature `models-menu`, pull request [#161](https://github.com/Cosmyx/OrcaSlicer/pull/161).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: three one-line hand edits of `src/slic3r/GUI/GUI_Factories.cpp` marked `Cosmyx` (one include, one
call in each context menu), no build step and no upstream source list edit. The menu, the catalogue and the
reinsertion slot are header-only in `src/slic3r/GUI/Cosmyx/` (`CosmyxModelsMenu.hpp`, `CosmyxModels.hpp`,
`ModelsMenuSlot.hpp`) and follow the Cosmyx machine flag of `CosmyxMachineHook.hpp`. The models, the Calage 3 preset
and the menu icon ship in `resources/cosmyx/`. The two headers holding strings are listed in
`localization/i18n/list.txt`, and their translations, in every language CosmoSlice ships, are in `I18N.json`. The
Catch2 tests are in `tests/`, added by one hook line in `tests/CMakeLists.txt`; `test_models_menu_hooks.py` pins the
hook lines, `test_models_icon.py` the icon palette and `test_models_i18n.py` the translations.

## 1.0.0 - 2026-12-16 {#v1-0-0}

For CosmoSlice 2.5.3-8.

### New {#v1-0-0-new}

- On a Cosmyx printer, right-clicking an empty space of the 3D view or a plate offers a "Cosmyx 3D Models" submenu,
  right after "Add Handy models". It holds Dual Head calibration models (Calage 1, 2 and 3 SNDT, Cube Bicolore),
  Single Head ones (Calage 1 Nova, Cosmyx Cube) and handy models (belt tension control, spool holder). On any other
  printer the submenu is hidden, and it comes back in the same place when a Cosmyx printer is selected again.
- Loading Calage 1 or Calage 3 offers to set up the print for it. Calage 1 offers to set the infill directions to
  0 degrees. Calage 3 offers its base settings and adds its modifier boxes to the objects it has just loaded, leaving
  the objects already on the plate alone; the change is one undo step.
