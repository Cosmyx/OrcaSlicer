# Update check changelog

What the `app/check-cosmyx-releases` branch brings to the update check, newest
first. One dated entry per change, in plain words.

## 2026-12-15

- The app looks for a new version on the Cosmyx GitHub releases
  (`https://api.github.com/repos/Cosmyx/OrcaSlicer/releases/latest`) instead
  of OrcaSlicer's server, at startup and from Help > Check for Updates. Only
  the latest published release is offered, never a draft or a pre-release.
- It is a build step (`cosmyx-src/update-check/point_update_check.py` in
  `cosmyx_steps.py`) that rewrites the one URL line of
  `src/libslic3r/AppConfig.cpp`; the git tree keeps the upstream URL. The step
  fails if that line is no longer found exactly once.
- Its step script and tests live in `cosmyx-src/update-check/`.
