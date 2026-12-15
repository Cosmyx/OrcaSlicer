# Branding changelog

What the `brand/apply-logos` branch brings to the CosmoSlice branding, newest
first. One dated entry per change, in plain words.

## 2026-12-15

- The build replaces the OrcaSlicer logos by CosmoSlice's: the application
  icon (window, taskbar, dock, executable, installer, Linux desktop and MSIX
  icons), the About dialog and splash screen logos, light and dark, and the
  setup guide logo.
- The branding engine runs as one step of the step list
  (`cosmyx-src/branding/apply_branding.py` in `cosmyx_steps.py`), decision
  0268.
- The derived rasters are rendered again with `just brand-derive`, which needs
  Docker.
- The engine, its recipes, its tests and its tables live in
  `cosmyx-src/branding/`.
