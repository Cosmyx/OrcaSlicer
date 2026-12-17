# Machine detection changelog

What the `printer/detect-cosmyx-machine` branch changes in how the application
knows whether the selected printer is a Cosmyx machine, newest first. One dated
entry per change, in plain words.

## 2026-12-17

- Its Catch2 tests compile the nanosvg implementation, so they link.

## 2026-12-16

- Copies the Windows DLLs next to its Catch2 tests, so they run on Windows.
- The application knows whether the selected printer is a Cosmyx machine: its
  preset, or the system preset it inherits from, belongs to the Cosmyx printer
  bundle. A custom printer with no system parent is not one. Features meant for
  Cosmyx machines only are told on startup and each time this changes; nothing
  visible changes until such a feature uses it.
- Done by two one-line hand edits of `src/slic3r/GUI/Tab.cpp` marked `Cosmyx`,
  no build step and no upstream source list edit: the detection is header-only
  in `src/libslic3r/Cosmyx/CosmyxMachine.hpp`, the notification in
  `src/slic3r/GUI/Cosmyx/CosmyxMachineHook.hpp` and `FlipNotifier.hpp`. The
  Catch2 tests are in `cosmyx-src/machine-detection/tests/`, added by one hook
  line in `tests/CMakeLists.txt`, and `test_machine_hook.py` pins the hook
  lines.
