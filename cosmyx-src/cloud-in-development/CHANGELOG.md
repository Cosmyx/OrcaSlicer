# Cloud in development changelog

What the `app/show-cloud-in-development` branch changes in how the application
offers the cloud login, newest first. One dated entry per change, in plain
words.

This feature is temporary: it is dropped at V9, or as soon as the Cosmyx cloud
server is ready. Nothing else depends on it.

## 2026-12-17

- Its Catch2 tests compile the nanosvg implementation, so they link.

## 2026-12-16

- Copies the Windows DLLs next to its Catch2 tests, so they run on Windows.
- Fixes the build: the message header now includes `MainFrame.hpp` itself,
  as `GUI_App.cpp` includes the header before `MainFrame.hpp`;
  `test_cloud_includes.py` checks it.
- The cloud login is not offered yet: the Login buttons and every feature that
  asks for a cloud login show a "feature in development" message instead of the
  login dialog.
- The home page Cloud entry no longer opens the OrcaCloud sign-in page: it
  goes back to the Recent board and shows the same message. The login side
  panel of the home page stays hidden whatever the preference says.
- Done by five one-line hand edits marked `Cosmyx`: one include and three calls
  in `src/slic3r/GUI/GUI_App.cpp`, and one line in `src/libslic3r/AppConfig.cpp`
  for the side panel. The message is header-only in
  `src/slic3r/GUI/Cosmyx/CloudInDevelopment.hpp`, listed in
  `localization/i18n/list.txt`; its translations are in `I18N.json`. The Catch2
  test is in `tests/`, added by one hook line in `tests/CMakeLists.txt`, and
  `test_cloud_hooks.py` pins the hook lines.
- To remove it: delete the lines marked `Cosmyx` that name this feature in
  `GUI_App.cpp`, `AppConfig.cpp`, `localization/i18n/list.txt` and
  `tests/CMakeLists.txt`, the header, and this folder.
