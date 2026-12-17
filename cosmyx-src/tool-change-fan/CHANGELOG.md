# Tool change fan order changelog

What the `gcode/tool-change-before-fan` branch changes in the order of a tool
change and of the new tool's fan command, newest first. One dated entry per
change, in plain words.

## 2026-12-17

- Its Catch2 tests compile the nanosvg implementation, so they link.

## 2026-12-16

- At a tool change, the G-code now selects the new tool (`Tn`) before it sets
  that tool's part cooling fan speed, and the fan speed the tool change G-code
  resumes is sent after the `Tn` too. On printers with one part cooling fan per
  tool (toolchangers, IDEX), the fan command used to reach the tool being
  parked, so the new tool printed with the wrong fan state. Single fan printers
  print the same; only the order of two lines changes.
- Done by four hand edits of `src/libslic3r/GCode/CoolingBuffer.cpp` marked
  `Cosmyx` (one include, the `Tn` copy moved to the start of the tool change
  branch, two lines for the resume), no build step and no upstream source list
  edit: the resume check is header-only in
  `src/libslic3r/Cosmyx/ToolChangeFan.hpp`. The Catch2 tests are in
  `cosmyx-src/tool-change-fan/tests/`, added by one hook line in
  `tests/CMakeLists.txt`, and `test_tool_change_hook.py` pins the hook lines.
- To remove it: move the `Tn` copy back to the end of the tool change branch,
  restore `need_set_fan = true;` in the resume branch, delete the other
  `Cosmyx` lines of `CoolingBuffer.cpp` and the hook line of
  `tests/CMakeLists.txt`, then delete `src/libslic3r/Cosmyx/ToolChangeFan.hpp`
  and this folder.
