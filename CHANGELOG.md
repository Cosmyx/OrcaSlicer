# Cosmyx changelog

What changes in CosmoSlice on top of OrcaSlicer, newest first.

Rules: one line per change, in English, written for a reader of the history
(what changed, not how), with its pull request link and the decision it
implements. Lines sit under the current period (`## <month> <year>`), in the
area they touch (`### <area>`). Breaking changes, removals and migrations
start with **Breaking:** and say what the reader has to do.

## December 2026

### Branding

- The build applies the CosmoSlice logos: the application icon (window,
  taskbar, dock, executable, installer, Linux desktop and MSIX icons), the
  About dialog and splash screen logos, light and dark, and the setup guide
  logo replace the OrcaSlicer ones, through the branding engine run as one
  step of the step list. The derived rasters are rendered again with
  `just brand-derive` (needs Docker). Decision 0268.
