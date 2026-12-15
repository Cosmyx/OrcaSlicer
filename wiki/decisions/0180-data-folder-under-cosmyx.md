# 0180. The user data folder lives under a Cosmyx vendor folder on every OS

## Status

Accepted. Carries the decision of the same number from the archived install
paths branch, reworded for Orca v2.5.3. Amended by decision 0184.

## Context

Upstream OrcaSlicer keeps its user data (presets, app config, login token,
plugins, logs) in a folder named after `SLIC3R_APP_KEY` ("OrcaSlicer") right
under the per-user data root. A Cosmyx build installed next to upstream
OrcaSlicer would read and write the same folder, so one would change the
other's presets and sign-in.

## Decision

- Every OS nests the data folder under a `Cosmyx` folder; the data folder name
  stays `SLIC3R_APP_KEY`, and the config file stays `OrcaSlicer.conf`:
  - Windows: `%APPDATA%\Cosmyx\OrcaSlicer`;
  - macOS: `~/Library/Application Support/Cosmyx/OrcaSlicer`;
  - Linux: `$XDG_CONFIG_HOME/Cosmyx/OrcaSlicer` (`~/.config/Cosmyx/OrcaSlicer`),
    and the same inside the Flatpak sandbox.
- Windows and macOS: `GUI_App::init_app_config()` sets the wx vendor name to
  `Cosmyx` and makes `wxStandardPaths` use both the vendor and the app name,
  so `GetUserDataDir()` returns the nested folder for every caller (the data
  folder and the token fallback file of `OrcaCloudServiceAgent`). On Linux the
  same setting moves `GetUserDataDir()` from `~/.OrcaSlicer` to
  `~/.Cosmyx/OrcaSlicer`, so the token fallback file never meets upstream's.
- Linux: `default_data_dir()` returns `xdg_config_dir("Cosmyx/" SLIC3R_APP_KEY)`.
- No migration from the un-nested folder: a Cosmyx build starts fresh (user
  decision), including upstream's Flatpak legacy data (decision 0184). A
  portable `data_dir` folder next to the executable and `--datadir` still take
  precedence, as upstream.

## Consequences

- Users of a build that used the upstream folder set up their presets, login
  and plugins again. Cosmyx builds that already used `Cosmyx\OrcaSlicer` on
  Windows and macOS keep their data, since the path is the same.
- The wx vendor setting may also move other per-user wx folders, for example
  the local data folder the WebView2 runtime may use on Windows; they end up
  under `Cosmyx` too.
- Shared with upstream still: the file association ProgID, the D-Bus instance
  names, the bundle and Flatpak ids.
- Removing it: drop the hook lines listed in decision 0181 and restore the
  two upstream lines they changed; the build uses the upstream folder again.
