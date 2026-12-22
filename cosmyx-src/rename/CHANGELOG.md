# Rename changelog

Feature `rename`, pull request [#150](https://github.com/Cosmyx/OrcaSlicer/pull/150).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: the rename runs as one step of the step list (`cosmyx-src/rename/rename_to_cosmoslice.py` in
`cosmyx_steps.py`) and reports any OrcaSlicer name left over; the git tree keeps the name OrcaSlicer. Its tables,
logic, step script and tests live in `cosmyx-src/rename/`.

## 1.0.0 - 2026-12-15 {#v1-0-0}

For CosmoSlice 2.5.3-8.

### New {#v1-0-0-new}

- The application is named CosmoSlice instead of OrcaSlicer, in every language. The name changes in the window
  titles, the About box, the installer, the macOS menu bar, the Linux desktop entry and the MSIX names, and the
  translations use the inflected forms each language needs.
