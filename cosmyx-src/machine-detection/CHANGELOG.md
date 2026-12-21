# Machine detection changelog

Feature `machine-detection`, pull request [#159](https://github.com/Cosmyx/OrcaSlicer/pull/159).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: two one-line hand edits of `src/slic3r/GUI/Tab.cpp` marked `Cosmyx`, no build step and no upstream
source list edit. The detection is header-only in `src/libslic3r/Cosmyx/CosmyxMachine.hpp`, the notification in
`src/slic3r/GUI/Cosmyx/CosmyxMachineHook.hpp` and `FlipNotifier.hpp`. The Catch2 tests are in
`cosmyx-src/machine-detection/tests/`, added by one hook line in `tests/CMakeLists.txt`, and `test_machine_hook.py`
pins the hook lines.

## 1.0.0 - 2026-12-16 {#v1-0-0}

For CosmoSlice 2.5.3-8.

### New {#v1-0-0-new}

- The application knows whether the selected printer is a Cosmyx machine. It is one when its preset, or the system
  preset it inherits from, belongs to the Cosmyx printer bundle; a custom printer with no system parent is not one.
  Features meant for Cosmyx machines only are told on startup and each time this changes; nothing visible changes
  until such a feature uses it.
