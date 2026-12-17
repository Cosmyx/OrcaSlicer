# Stealth mode changelog

What the `app/force-stealth-mode` branch changes in stealth mode and the
first-run setup guide, newest first. One dated entry per change, in plain
words.

## 2026-12-17

- Its Catch2 tests compile the nanosvg implementation, so they link.

## 2026-12-16

- Copies the Windows DLLs next to its Catch2 tests, so they run on Windows.

## 2026-12-15

- Stealth mode is always on: no cloud login, no profile sync and no online
  vendor profile update, whatever the setup guide, Preferences or the login
  dialog stored. The Preferences checkbox and the "Quit Stealth Mode" button
  stay visible but have no effect.
- The setup guide finishes on the filament page, without the stealth mode
  page and the network plugin page, and never downloads the network plugin.
- Done by one-line hand edits of Orca files marked `Cosmyx`, no build step;
  the guide policy is in `src/slic3r/GUI/Cosmyx/GuidePolicy.hpp` and the
  Catch2 tests are in `cosmyx-src/stealth-mode/tests/`.
