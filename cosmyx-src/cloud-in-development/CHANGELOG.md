# Cloud in development changelog

Feature `cloud-in-development`, pull request [#166](https://github.com/Cosmyx/OrcaSlicer/pull/166).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

This feature is temporary: it is dropped at V9, or as soon as the Cosmyx cloud server is ready. Nothing else depends
on it.

How it is built: five one-line hand edits marked `Cosmyx`: one include and three calls in
`src/slic3r/GUI/GUI_App.cpp`, and one line in `src/libslic3r/AppConfig.cpp` for the side panel. The message is
header-only in `src/slic3r/GUI/Cosmyx/CloudInDevelopment.hpp`, which includes `MainFrame.hpp` itself, and is listed
in `localization/i18n/list.txt`; its translations are in `I18N.json`. The Catch2 test is in `tests/`, added by one
hook line in `tests/CMakeLists.txt`. `test_cloud_hooks.py` pins the hook lines and `test_cloud_includes.py` the
header's include.

To remove it: delete the lines marked `Cosmyx` that name this feature in `GUI_App.cpp`, `AppConfig.cpp`,
`localization/i18n/list.txt` and `tests/CMakeLists.txt`, the header, and this folder.

## 1.0.0 - 2026-12-16 {#v1-0-0}

For CosmoSlice 2.5.3.8.

### New {#v1-0-0-new}

- The cloud login is not offered yet: the Login buttons and every feature that asks for a cloud login show a
  "feature in development" message instead of the login dialog.
- The home page Cloud entry shows the same "feature in development" message instead of opening the OrcaCloud sign-in
  page. It goes back to the Recent board, and the login side panel of the home page stays hidden whatever the
  preference says.
