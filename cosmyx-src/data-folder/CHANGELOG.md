# Data folder changelog

What the `app/cosmyx-data-folder` branch brings to the user data folder and
the Windows install folder, newest first. One dated entry per change, in
plain words.

## 2026-12-16

- **Breaking:** the cloud session is kept in its own system credential entry
  (`CosmoSlice/Auth` in the macOS keychain, the Windows Credential Manager or
  libsecret), apart from upstream OrcaSlicer's `OrcaSlicer/Auth`: the two apps
  no longer overwrite each other's sign-in, and macOS no longer asks for
  keychain access. Migration: a user already signed in signs in once more; the
  old `OrcaSlicer/Auth` entry is left in place and no longer read.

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
  `cosmyx-src/data-folder/`.
