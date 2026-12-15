# 0184. The Cosmyx data folder is never the target of a legacy data migration

## Status

Accepted. Carries the decision of the same number from the archived install
paths branch, simplified for Orca v2.5.3. Amends 0180.

## Context

Decision 0180 records the user's choice: a Cosmyx build keeps its data in
`Cosmyx/OrcaSlicer` on every OS and starts fresh, with no migration.

Upstream has one legacy data folder migration: on Linux, inside a Flatpak,
`migrate_flatpak_legacy_datadir()` (`GUI_App.cpp`) copies the data folder of
the legacy app id `io.github.softfever.OrcaSlicer` into the data folder when
that one does not exist yet. With the Cosmyx folder it would look for
`.../io.github.softfever.OrcaSlicer/config/Cosmyx/OrcaSlicer`, which is
unlikely to exist but is not guaranteed not to.

No other upstream code copies a legacy data folder: Windows and macOS take
the data folder from `wxStandardPaths::GetUserDataDir()` and only create it;
`check_old_linux_datadir()` only compares paths.

## Decision

- `migrate_flatpak_legacy_datadir()` gets one inserted `return;` right after
  its "not running as a Flatpak" return, so it never copies anything.
- It is unconditional: the function is only called with `default_data_dir()`,
  which is either a portable `data_dir` folder (it exists, so upstream already
  returns before copying) or the Cosmyx folder. The archived predicate that
  told the two apart is not needed.

## Consequences

- A Cosmyx Flatpak starts with an empty `Cosmyx/OrcaSlicer` folder even when
  upstream's legacy Flatpak data exists.
- The manifest's read-only permission on the legacy folder stays upstream's
  and is unused.
- Removing it: delete the inserted line.
