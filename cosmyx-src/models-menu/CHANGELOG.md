# Models menu changelog

What the `app/add-cosmyx-models-menu` branch changes in the context menus,
newest first. One dated entry per change, in plain words.

## 2026-12-17

- Its Catch2 tests compile the nanosvg implementation, so they link.

## 2026-12-16

- Fixes the Windows build of the models menu tests: the libraries they
  load are copied next to them, as for Orca's own tests.
- Right-clicking an empty space of the 3D view or a plate offers a
  "Cosmyx 3D Models" submenu, right after "Add Handy models", while the
  selected printer is a Cosmyx machine: Dual Head calibration models (Calage 1,
  2 and 3 SNDT, Cube Bicolore), Single Head ones (Calage 1 Nova, Cosmyx Cube)
  and handy models (belt tension control, spool holder). On any other printer
  the submenu is hidden, and it comes back in the same place when a Cosmyx
  printer is selected again.
- Calage 1 offers to set the infill directions to 0 degrees. Calage 3 offers
  its base settings and adds its modifier boxes to the objects it has just
  loaded, leaving the objects already on the plate alone; the change is one
  undo step.
- Done by three one-line hand edits of `src/slic3r/GUI/GUI_Factories.cpp`
  marked `Cosmyx` (one include, one call in each context menu), no build step
  and no upstream source list edit: the menu, the catalogue and the reinsertion
  slot are header-only in `src/slic3r/GUI/Cosmyx/` (`CosmyxModelsMenu.hpp`,
  `CosmyxModels.hpp`, `ModelsMenuSlot.hpp`) and follow the Cosmyx machine flag
  of `CosmyxMachineHook.hpp`. The models, the Calage 3 preset and the menu icon
  ship in `resources/cosmyx/`. The two headers holding strings are listed in
  `localization/i18n/list.txt`, and their translations, in every
  language CosmoSlice ships, are in `I18N.json`. The Catch2 tests are in `tests/`, added by one hook line in
  `tests/CMakeLists.txt`; `test_models_menu_hooks.py` pins the hook lines,
  `test_models_icon.py` the icon palette and `test_models_i18n.py` the
  translations.
