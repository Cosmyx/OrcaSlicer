# Branding changelog

Feature `branding`, pull request [#151](https://github.com/Cosmyx/OrcaSlicer/pull/151).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: the branding engine runs as one step of the step list (`cosmyx-src/branding/apply_branding.py` in
`cosmyx_steps.py`). Its upstream guard skips a line of an Orca file that carries a `# Cosmyx` or `// Cosmyx` comment
(a marker inside a string literal does not count), so deliberate hand edits pass. The derived rasters are rendered
again with `just brand-derive`, which needs Docker. The engine, its recipes, its tests and its tables live in
`cosmyx-src/branding/`.

## 1.0.0 - 2026-12-15 {#v1-0-0}

For CosmoSlice 2.5.3-8.

### New {#v1-0-0-new}

- The OrcaSlicer logos are replaced by CosmoSlice's. This covers the application icon (window, taskbar, dock,
  executable, installer, Linux desktop and MSIX icons), the About dialog and splash screen logos, light and dark, and
  the setup guide logo.
