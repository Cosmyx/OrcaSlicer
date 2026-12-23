# CosmoSlice changelog

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
This file is assembled from the changelog of every feature: each line names its pull request and the feature's
version.

Versions up to 2.5.2-8 were released before the changelog was kept by version; their changes are not listed here.

## 2.5.4-9 - Unreleased {#v2-5-4-9}

Based on OrcaSlicer 2.5.4.

### New {#v2-5-4-9-new}

- CosmoSlice 2.5.4-9 is based on OrcaSlicer 2.5.4: the patch number goes from 8 to 9, so the app, its packages and the
  update check say `2.5.4-9`. ([#158](https://github.com/Cosmyx/OrcaSlicer/pull/158), version 1.1.0)
- The embedded browser introduces itself as CosmoSlice instead of BBL-Slicer, so a page that shows the User-Agent no
  longer names Bambu Lab. ([#167](https://github.com/Cosmyx/OrcaSlicer/pull/167), user-agent 1.0.0)

### Fixed {#v2-5-4-9-fixed}

- Orca 2.5.4's test that signing in turns stealth mode off now expects stealth mode to stay on, as CosmoSlice forces it.
  ([#156](https://github.com/Cosmyx/OrcaSlicer/pull/156), stealth-mode 1.0.1)

## 2.5.3-8 - 2026-12-21 {#v2-5-3-8}

Based on OrcaSlicer 2.5.3.

### Breaking {#v2-5-3-8-breaking}

- User data now lives under a `Cosmyx` folder on every OS, apart from upstream OrcaSlicer. The folders are
  `%APPDATA%\Cosmyx\OrcaSlicer`, `~/Library/Application Support/Cosmyx/OrcaSlicer` and `~/.config/Cosmyx/OrcaSlicer`.
  Nothing is migrated, not even upstream's legacy Flatpak data: set up again the presets, login and plugins of the old
  folder. Cosmyx builds that already used `Cosmyx\OrcaSlicer` on Windows and macOS keep theirs.
  ([#153](https://github.com/Cosmyx/OrcaSlicer/pull/153), data-folder 1.0.0)
- The cloud session is kept in its own system credential entry, so you have to sign in once more. The entry is
  `CosmoSlice/Auth` in the macOS keychain, the Windows Credential Manager or libsecret, apart from upstream OrcaSlicer's
  `OrcaSlicer/Auth`: the two apps no longer overwrite each other's sign-in, and macOS no longer asks for keychain
  access. The old `OrcaSlicer/Auth` entry is left in place and no longer read.
  ([#153](https://github.com/Cosmyx/OrcaSlicer/pull/153), data-folder 1.0.0)

### New {#v2-5-3-8-new}

- CosmoSlice adds nine languages OrcaSlicer does not ship: Danish, Greek, British English, Finnish, Irish, Norwegian
  Bokmal, Belgian Dutch, European Portuguese and Hong Kong Chinese.
  ([#148](https://github.com/Cosmyx/OrcaSlicer/pull/148), languages 1.0.0)
- The application is named CosmoSlice instead of OrcaSlicer, in every language.
  ([#150](https://github.com/Cosmyx/OrcaSlicer/pull/150), rename 1.0.0)
- The OrcaSlicer logos are replaced by CosmoSlice's. ([#151](https://github.com/Cosmyx/OrcaSlicer/pull/151), branding
  1.0.0)
- Every package is named CosmoSlice. ([#152](https://github.com/Cosmyx/OrcaSlicer/pull/152), packages 1.0.0)
- On Windows, CosmoSlice installs side by side with upstream OrcaSlicer, in `Program Files\Cosmyx\CosmoSlice`.
  ([#153](https://github.com/Cosmyx/OrcaSlicer/pull/153), data-folder 1.0.0)
- Preferences offers exactly 22 UI languages, each under its own name.
  ([#154](https://github.com/Cosmyx/OrcaSlicer/pull/154), languages-offer 1.0.0)
- A saved or system language that is not offered switches the interface to the closest offered one.
  ([#154](https://github.com/Cosmyx/OrcaSlicer/pull/154), languages-offer 1.0.0)
- Printer settings offer a "CHT" nozzle type (key `cht`, hardness HRC 65), as Cosmyx 2.5.2-8 did.
  ([#155](https://github.com/Cosmyx/OrcaSlicer/pull/155), cht-nozzle 1.0.0)
- Stealth mode is always on: no cloud login, no profile sync and no online vendor profile update, whatever the setup
  guide, Preferences or the login dialog stored. ([#156](https://github.com/Cosmyx/OrcaSlicer/pull/156), stealth-mode
  1.0.0)
- The setup guide finishes on the filament page, without the stealth mode page and the network plugin page, and never
  downloads the network plugin. ([#156](https://github.com/Cosmyx/OrcaSlicer/pull/156), stealth-mode 1.0.0)
- The app looks for a new version on the Cosmyx GitHub releases instead of OrcaSlicer's server.
  ([#157](https://github.com/Cosmyx/OrcaSlicer/pull/157), update-check 1.0.0)
- The CosmoSlice version is semver and written like the release tag, `2.5.3-8` for tag `v2.5.3-8`.
  ([#158](https://github.com/Cosmyx/OrcaSlicer/pull/158), version 1.0.0)
- The About dialog, the splash screen and the network test and troubleshoot dialogs show the CosmoSlice version, and the
  update check compares it with the latest release. ([#158](https://github.com/Cosmyx/OrcaSlicer/pull/158), version
  1.0.0)
- The packages are named after the CosmoSlice version: DMG, portable zip, Windows installer, MSIX file and AppImage.
  ([#158](https://github.com/Cosmyx/OrcaSlicer/pull/158), version 1.0.0)
- 3MF, preset and project files keep Orca's version (`2.5.3`), so OrcaSlicer still opens them without calling them
  newer. ([#158](https://github.com/Cosmyx/OrcaSlicer/pull/158), version 1.0.0)
- The application knows whether the selected printer is a Cosmyx machine.
  ([#159](https://github.com/Cosmyx/OrcaSlicer/pull/159), machine-detection 1.0.0)
- On a Cosmyx machine with no print host, the Device tab shows the Cosmyx setup animation instead of Orca's.
  ([#160](https://github.com/Cosmyx/OrcaSlicer/pull/160), connection-gif 1.0.0)
- On a Cosmyx printer, right-clicking an empty space of the 3D view or a plate offers a "Cosmyx 3D Models" submenu,
  right after "Add Handy models". ([#161](https://github.com/Cosmyx/OrcaSlicer/pull/161), models-menu 1.0.0)
- Loading Calage 1 or Calage 3 offers to set up the print for it.
  ([#161](https://github.com/Cosmyx/OrcaSlicer/pull/161), models-menu 1.0.0)
- The printer page of the setup guide lists the Cosmyx machines first, then Custom, then the other vendors in
  alphabetical order. ([#163](https://github.com/Cosmyx/OrcaSlicer/pull/163), vendor-first 1.0.0)
- Each filament can have its own ironing temperature (Filament > Print temperature > Ironing temperature, advanced
  mode). ([#164](https://github.com/Cosmyx/OrcaSlicer/pull/164), ironing-temperature 1.0.0)
- The cloud login is not offered yet: the Login buttons and every feature that asks for a cloud login show a "feature in
  development" message instead of the login dialog. ([#166](https://github.com/Cosmyx/OrcaSlicer/pull/166),
  cloud-in-development 1.0.0)
- The home page Cloud entry shows the same "feature in development" message instead of opening the OrcaCloud sign-in
  page. ([#166](https://github.com/Cosmyx/OrcaSlicer/pull/166), cloud-in-development 1.0.0)

### Fixed {#v2-5-3-8-fixed}

- The carbon-fibre filaments (Cosmyx PA6-CF, ENKY PETG CF, TECTONIC PP-CF15) require a nozzle hardness of HRC 40 instead
  of 90-91, so they no longer warn on the Cosmyx printers with a CHT nozzle.
  ([#149](https://github.com/Cosmyx/OrcaSlicer/pull/149), profiles 02.00.00.08)
- On printers with one part cooling fan per tool (toolchangers, IDEX), the new tool now prints with its own fan setting
  after a tool change. ([#165](https://github.com/Cosmyx/OrcaSlicer/pull/165), tool-change-fan 1.0.0)
