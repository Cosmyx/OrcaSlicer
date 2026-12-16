# Offered UI languages changelog

What the offered-languages feature changes in the language selector, newest
first. One dated entry per change, in plain words.

## 2026-12-16

- The check that this feature edits upstream files only through its own hook
  lines no longer trips on the hook lines other Cosmyx features add to the
  same files; it still catches a stray extra line of this feature.

## 2026-12-15

- Preferences offers exactly 22 UI languages, each under its own name: the
  nine languages Cosmyx adds (Danish, Greek, British English, Finnish, Irish,
  Norwegian Bokmal, Belgian Dutch, European Portuguese, Hong Kong Chinese) now
  appear and load, and the Orca languages Cosmyx does not offer (Catalan,
  Czech, Basque, Hungarian, Lithuanian, Brazilian Portuguese, Russian, Thai,
  Turkish) are hidden; their catalogues still ship.
- A saved or system language that is not offered switches the UI to the
  closest offered one (same code, else same language, else British English),
  and that language is saved so Preferences shows it. Users who had English,
  or a hidden language, find British English selected after the update.
