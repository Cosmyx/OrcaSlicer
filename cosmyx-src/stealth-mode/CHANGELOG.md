# Stealth mode changelog

Feature `stealth-mode`, pull request [#156](https://github.com/Cosmyx/OrcaSlicer/pull/156).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: one-line hand edits of Orca files marked `Cosmyx`, no build step; the guide policy is in
`src/slic3r/GUI/Cosmyx/GuidePolicy.hpp` and the Catch2 tests are in `cosmyx-src/stealth-mode/tests/`.

## 1.0.1 - 2026-12-23 {#v1-0-1}

For CosmoSlice 2.5.4-9.

### Fixed {#v1-0-1-fixed}

- Orca 2.5.4's test that signing in turns stealth mode off now expects stealth mode to stay on, as CosmoSlice forces
  it.

## 1.0.0 - 2026-12-15 {#v1-0-0}

For CosmoSlice 2.5.3-8.

### New {#v1-0-0-new}

- Stealth mode is always on: no cloud login, no profile sync and no online vendor profile update, whatever the setup
  guide, Preferences or the login dialog stored. The Preferences checkbox and the "Quit Stealth Mode" button stay
  visible but have no effect.
- The setup guide finishes on the filament page, without the stealth mode page and the network plugin page, and never
  downloads the network plugin.
