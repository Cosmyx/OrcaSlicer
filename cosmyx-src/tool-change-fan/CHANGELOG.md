# Tool change fan order changelog

Feature `tool-change-fan`, pull request [#165](https://github.com/Cosmyx/OrcaSlicer/pull/165).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: four hand edits of `src/libslic3r/GCode/CoolingBuffer.cpp` marked `Cosmyx` (one include, the `Tn`
copy moved to the start of the tool change branch, two lines for the resume), no build step and no upstream source
list edit. The resume check is header-only in `src/libslic3r/Cosmyx/ToolChangeFan.hpp`. The Catch2 tests are in
`cosmyx-src/tool-change-fan/tests/`, added by one hook line in `tests/CMakeLists.txt`, and `test_tool_change_hook.py`
pins the hook lines.

To remove it: move the `Tn` copy back to the end of the tool change branch, restore `need_set_fan = true;` in the
resume branch, delete the other `Cosmyx` lines of `CoolingBuffer.cpp` and the hook line of `tests/CMakeLists.txt`,
then delete `src/libslic3r/Cosmyx/ToolChangeFan.hpp` and this folder.

## 1.0.0 - 2026-12-16 {#v1-0-0}

For CosmoSlice 2.5.3-8.

### Fixed {#v1-0-0-fixed}

- On printers with one part cooling fan per tool (toolchangers, IDEX), the new tool now prints with its own fan
  setting after a tool change. The G-code selects the new tool (`Tn`) before it sets that tool's part cooling fan
  speed, and the fan speed the tool change G-code resumes is sent after the `Tn` too; the fan command used to reach
  the tool being parked. Single fan printers print the same; only the order of two lines changes.
