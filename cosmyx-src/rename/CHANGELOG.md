# Rename changelog

What the `brand/rename-to-cosmoslice` branch brings to the product name,
newest first. One dated entry per change, in plain words.

## 2026-12-15

- The build renames OrcaSlicer to CosmoSlice in the application (window
  titles, About box, installer, macOS menu bar, Linux desktop entry, MSIX
  names) and in its translations, with the inflected forms each language
  needs; the git tree keeps the name OrcaSlicer.
- The rename runs as one step of the step list
  (`cosmyx-src/rename/rename_to_cosmoslice.py` in `cosmyx_steps.py`) and
  reports any OrcaSlicer name left over.
- Its tables, logic, step script and tests live in `cosmyx-src/rename/`.
