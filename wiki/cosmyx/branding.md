# Cosmyx branding

The Cosmyx build ships the CosmoSlice look (logos, violet colours, product
name, dark mode) while the git tree stays OrcaSlicer: nothing upstream owns is
edited in git. Every build applies the branding to its checked-out tree, from
the tables under `cosmyx-src/branding/`, and a local checkout keeps the Orca
branding unless you run `just brand-apply`.

## What lives where

| Path | What it holds |
|------|---------------|
| `cosmyx-src/branding/overlay/<path>` | The Cosmyx images, each at the path of the OrcaSlicer file it replaces (for example `overlay/resources/images/OrcaSlicer.svg`). |
| `cosmyx-src/branding/manifest/<group>.json` | The table of where each image goes: one row per target path. Groups: `logos`, `icons-a-m`, `icons-n-z`, `web`. |
| `cosmyx-src/branding/colours.json` | The colour palette, mappings, literal rows, snippets, scopes and allowed residue (see [Colours](#colours)). |
| `cosmyx-src/branding/product-name/` | The product name: `patches.json`, `rename.json`, `allowlist.json` (see [Product name](#product-name)). |
| `wiki/cosmyx/branding-assets/<group>.md` | The review tables: for every row, whether the build puts a Cosmyx image or keeps the OrcaSlicer one. |
| `scripts/cosmyx/branding/` | The engine: guards, apply, revert, sync. |

The overlay sits outside `resources/` because CMake installs that folder
whole: a file kept there would ship twice.

## Images

The image part of the engine does three things, and nothing more
(decision 0238):

1. **Replace.** For every row that has a Cosmyx image in the overlay, when the
   tree has the target file, the build copies the Cosmyx image over it.
2. **Skip.** When the tree does not have the target file, the row is skipped
   and listed in the build report (G3). The overlay never creates a file.
3. **Report new OrcaSlicer images.** An OrcaSlicer file that looks like a brand
   image (a teal SVG under `resources/images` or `resources/web`, or a file
   matching the logo name patterns of `manifest.py`) but has no row is listed
   in the build report as a new OrcaSlicer image (G4), and kept as it is.

None of these ever fails a build, development or release alike. A row without
a Cosmyx image only records an OrcaSlicer image that is known and kept, so it
is no longer reported as new.

A row needs only its `path`: `{"path": "resources/images/OrcaSlicer.svg"}`.
Rows written with more fields (`status`, hashes, `size`, `usage`, `kind`,
`source`, `format`) still load: the engine ignores those fields, and the
review tables show `usage` when it is there.

## Workflow

1. **Add or change a Cosmyx image.** Put the file in
   `cosmyx-src/branding/overlay/` at the path of the OrcaSlicer file it
   replaces, then run `just brand-sync`, which adds the row when it is new and
   rewrites the review tables. Commit the image, the manifest and the tables
   together.
2. **See it.** `just brand-apply`, build, look, then `just brand-revert`.
3. **Check.** `just brand-check` runs every guard and writes nothing; it lists
   the skipped rows and the new OrcaSlicer images.

After an upstream merge, the build report lists any new OrcaSlicer image. To
replace it, add its Cosmyx image as above; to keep it, run `just brand-sync`,
which records it with a row of its own.

## Logos

The `logos` rows come from two sources (decisions 0124-0126):

- **Vendored from CosmoSlice** (source `cosmoslice`): the files CosmoSlice
  already ships under the OrcaSlicer names, copied byte for byte. The
  `source_ref` names the CosmoSlice commit.
- **Derived** (source `derived`): rasters rendered from the vendored master
  `overlay/resources/images/OrcaSlicer.svg`, as listed in
  `scripts/cosmyx/branding/derive/derived-assets.toml`: the multi-size Windows
  icon, the macOS app icon and the four MSIX tiles. Never edit one by hand. To
  change them, change the master or the list, then:

  ```text
  just brand-derive              # re-render into the overlay, rewrite only what changed
  just brand-sync                # rewrite the review tables
  ```

  `just brand-derive-check` fails when a committed output differs from a
  fresh render, `just brand-derive-stable` renders twice and compares. They
  render in the pinned resvg image (`scripts/cosmyx/branding/derive/Dockerfile`),
  so they need Docker with Linux containers.

The overlay covers the application icon (window, taskbar, dock, executable,
installer, Linux desktop and MSIX icons), the About dialog logos and the splash
screen. The other `logos` rows have no Cosmyx image, so the build keeps the
OrcaSlicer files for them.

Still to be provided (never drawn here):

- `resources/images/OrcaSlicer_horizontal_light.svg` and
  `OrcaSlicer_horizontal_dark.svg`: SVG, 214x80 viewBox, the logo and the
  CosmoSlice wordmark for light and dark backgrounds (Troubleshoot dialog).
- `resources/web/image/logo2.png`: PNG 339x406, unreferenced upstream.

## Build report

Every apply writes `build/cosmyx/branding-report.json` and, in CI, a section of
the step summary with:

- per group, the rows, the images replaced, the OrcaSlicer images kept, and the
  rows skipped;
- the new OrcaSlicer images, under their own heading;
- every guard finding.

## Guards

The build checks the tables before it writes anything and the tree after:

| Guard | Checks | Level |
|-------|--------|-------|
| G2 | An overlay file without a row is not applied; a symlinked overlay file is refused. | warning; error for a symlink |
| G3 | A row whose target the tree lacks is skipped. | info |
| G4 | A brand-looking OrcaSlicer image without a row is listed as new. | warning |
| G5 | Colour rewrites match their exact counts, and no teal is left in the colour scopes unless allow-listed. | error |
| G6 | The tables can be read (paths clean, sorted, unique, in the right group); the review tables are up to date. | error; warning for a stale review table |
| G7 | No CosmoSlice colour or name is committed in an upstream-owned file. | error |
| G8 | Product-name patches match their exact counts, and the app key (data folder, registry key) is unchanged. | error |

A failed check before apply writes nothing; a failure after apply puts every
file back.

The colour and product-name tables are written for DEV. A build of a tree
whose upstream base is not DEV (an integration onto an older upstream tag: a
pull request into `cosmyx-ci/<tag>`, or an `integration/<tag>` branch) brands
them in tolerant mode: a row whose file or text that tree lacks entirely is
skipped with a warning. A text found with another count still fails. DEV,
MIXED and release builds are strict. `just brand-mode` prints the mode the
environment selects; `just brand-apply tolerant` brands an older tree locally
(decision 0122). Images do not depend on the mode.

Line endings never matter. A Windows checkout (`core.autocrlf`, the default on
the runners) has CRLF text files: every match and count is made on LF text, a
patched file is written back with its own line ending (never a mix), and the
table checks compare LF content, so a tree brands and checks the same on every
OS.

## Local use

- `just brand-apply` brands your checkout; `just brand-revert` restores every
  file byte for byte (the backups live in `build/cosmyx/branding-state/`).
  Running `brand-apply` twice is the same as once.
- `just brand-sync` refuses a branded tree: revert first.
- `just brand-table` rewrites the review tables alone.
- The last run's report is `build/cosmyx/branding-report.json`.

## Dark mode

Dark mode is forced for everyone, on every system, and cannot be switched
off: there is no way back to the light theme, and the Windows Preferences
toggle has no effect (decision 0139). Replacements therefore only need to
look right on the dark background; the `_dark` variants of the logos are the
ones on screen.
