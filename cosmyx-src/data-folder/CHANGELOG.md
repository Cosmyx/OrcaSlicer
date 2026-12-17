# Data folder changelog

Feature `data-folder`, pull request [#153](https://github.com/Cosmyx/OrcaSlicer/pull/153).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: one-line hand edits of Orca files marked `Cosmyx`, no build step. The installer values, the removal
snippet and the tests live in `cosmyx-src/data-folder/`.

## 1.0.0 - 2026-12-15 {#v1-0-0}

For CosmoSlice 2.5.3.8.

### Breaking {#v1-0-0-breaking}

- User data now lives under a `Cosmyx` folder on every OS, apart from upstream OrcaSlicer. The folders are
  `%APPDATA%\Cosmyx\OrcaSlicer`, `~/Library/Application Support/Cosmyx/OrcaSlicer` and `~/.config/Cosmyx/OrcaSlicer`.
  Nothing is migrated, not even upstream's legacy Flatpak data: set up again the presets, login and plugins of the
  old folder. Cosmyx builds that already used `Cosmyx\OrcaSlicer` on Windows and macOS keep theirs.
- The cloud session is kept in its own system credential entry, so you have to sign in once more. The entry is
  `CosmoSlice/Auth` in the macOS keychain, the Windows Credential Manager or libsecret, apart from upstream
  OrcaSlicer's `OrcaSlicer/Auth`: the two apps no longer overwrite each other's sign-in, and macOS no longer asks for
  keychain access. The old `OrcaSlicer/Auth` entry is left in place and no longer read.

### New {#v1-0-0-new}

- On Windows, CosmoSlice installs side by side with upstream OrcaSlicer, in `Program Files\Cosmyx\CosmoSlice`. It
  uses the uninstall key `Cosmyx CosmoSlice` and the publisher `Cosmyx`, and removes an earlier install only when its
  key (`Cosmyx OrcaSlicer`) and publisher identify it as Cosmyx.
