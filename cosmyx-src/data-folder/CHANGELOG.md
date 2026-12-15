# Data folder changelog

What the `app/cosmyx-data-folder` branch brings to the user data folder and
the Windows install folder, newest first. One dated entry per change, in
plain words.

## 2026-12-15

- **Breaking:** user data now lives under a `Cosmyx` folder on every OS
  (`%APPDATA%\Cosmyx\OrcaSlicer`, `~/Library/Application Support/Cosmyx/OrcaSlicer`,
  `~/.config/Cosmyx/OrcaSlicer`), apart from upstream OrcaSlicer. Nothing is
  migrated, not even upstream's legacy Flatpak data: presets, login and
  plugins from the old folder must be set up again. Cosmyx builds that
  already used `Cosmyx\OrcaSlicer` on Windows and macOS keep theirs.
- The Windows installer installs to `Program Files\Cosmyx\CosmoSlice` under
  the uninstall key `Cosmyx CosmoSlice` and the publisher `Cosmyx`, side by
  side with upstream OrcaSlicer, and removes an earlier install only when its
  key (`Cosmyx OrcaSlicer`) and publisher identify it as Cosmyx.
- Done by one-line hand edits of Orca files marked `Cosmyx`, no build step;
  the installer values, the removal snippet and the tests live in
  `cosmyx-src/data-folder/`. Decisions: 0180, 0181, 0182, 0183, 0184.
