# Update check changelog

Feature `update-check`, pull request [#157](https://github.com/Cosmyx/OrcaSlicer/pull/157).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: a build step (`cosmyx-src/update-check/point_update_check.py` in `cosmyx_steps.py`) rewrites the one
URL line of `src/libslic3r/AppConfig.cpp`; the git tree keeps the upstream URL. The step fails if that line is no
longer found exactly once. Its step script and tests live in `cosmyx-src/update-check/`.

## 1.0.0 - 2026-12-15 {#v1-0-0}

For CosmoSlice 2.5.3-8.

### New {#v1-0-0-new}

- The app looks for a new version on the Cosmyx GitHub releases instead of OrcaSlicer's server. It checks at startup
  and from Help > Check for Updates, at `https://api.github.com/repos/Cosmyx/OrcaSlicer/releases/latest`. Only the
  latest published release is offered, never a draft or a pre-release.
