# Cosmyx branding

The Cosmyx build ships the CosmoSlice look (logos, violet colours, product
name, dark mode) while the git tree stays OrcaSlicer: nothing upstream owns is
edited in git. Every build applies the branding to its checked-out tree, from
the tables under `cosmyx-src/branding/`, and a local checkout keeps the Orca
branding unless you run `just brand-apply`.

## What lives where

| Path | What it holds |
|------|---------------|
| `cosmyx-src/branding/manifest/<group>.json` | The image tables: one row per OrcaSlicer image, with the Cosmyx image that replaces it, if any. Groups: `logos`, `icons-a-m`, `icons-n-z`, `web`. |
| `cosmyx-src/branding/<any folder>/` | The Cosmyx images, named as you like (`overlay/` holds the existing ones). A row's `src` points at one. |
| `cosmyx-src/branding/colours.json` | The colour palette, literal text rows, scopes and allowed residue (see [Colours](#colours)). |
| `cosmyx-src/branding/product-name/` | The product name: `patches.json` text rows, `rename.json`, `allowlist.json` (see [Product name](#product-name)). |
| `wiki/cosmyx/branding-assets/<group>.md` | The review tables: `dest`, `src` (or "OrcaSlicer image kept") and `usage` of every row. |
| `scripts/cosmyx/branding/` | The engine: guards, apply, revert, sync. |

The Cosmyx images sit outside `resources/` because CMake installs that folder
whole: a file kept there would ship twice.

## Images

An image table is `{"schema": 2, "group": "<group>", "rows": [...]}`, rows
sorted by `dest` (decision 0238). A row is:

- `{"dest": "resources/images/OrcaSlicer.svg", "src": "overlay/resources/images/OrcaSlicer.svg"}`:
  the build copies the bytes of `cosmyx-src/branding/<src>` over `dest`.
  `src` may have any name: that is how a Cosmyx file named as the designer
  delivered it lands where OrcaSlicer expects it. It must have the extension
  of `dest` (bytes are copied, never converted).
- `{"dest": "resources/images/OrcaSlicer.svg"}`: an OrcaSlicer image known and
  kept on purpose. Never a finding.

`usage`, a free-text note shown in the review tables, is the only other field.
An unknown field, a `src` that is missing, a symlink, or of another extension,
and a table in any other schema are table errors (G6) on every build.

What the build does with each row:

1. **Replace.** A row with `src` whose `dest` the tree has: `src` is copied
   over `dest`.
2. **Skip.** A row with `src` whose `dest` the tree lacks is skipped (G3,
   info, on every build): expected when the Cosmyx tables are newer than the
   OrcaSlicer base being built. The engine never creates a file.
3. **Report new OrcaSlicer images.** An OrcaSlicer file that looks like a brand
   image (a teal SVG under `resources/images` or `resources/web`, or a file
   matching the logo name patterns of `manifest.py`) but has no row is a new
   OrcaSlicer image (G4): a warning on a development build, an error that
   refuses a release build (`release/*` branches and tags).

A Cosmyx file that no row points at is simply unused.

## Text rows

The colour literals (`colours.json` `literals`) and the product-name patches
(`product-name/patches.json` `rows`) share one row format, read by
`scripts/cosmyx/branding/textpatch.py`:

```json
{"file": "src/slic3r/GUI/Widget.cpp", "old": "wxColour(0, 150, 136)", "new": "wxColour(128, 0, 255)", "count": 1, "reason": "brand colour"}
```

`file`, `old`, `new` and `count` are required, `reason` is optional, any
other key is a table error. For each row, against the tree:

| `old` found in `file` | Row | Finding |
|-----------------------|-----|---------|
| exactly `count` times | applied | none |
| 0 times, or `file` absent (a stale row) | skipped | info, every build |
| another number of times | not applied | warning on a development build, error on a release build |

Rows on one file are checked in order, each on the text the applied rows
before it left.

## Workflow

1. **Add or change a Cosmyx image.** Put the file anywhere under
   `cosmyx-src/branding/`, point the row of the OrcaSlicer file it replaces at
   it (`"src"`), then run `just brand-table` to rewrite the review tables.
   Commit the image, the table and the review table together.
2. **See it.** `just brand-apply`, build, look, then `just brand-revert`.
3. **Check.** `just brand-check` runs every guard, writes nothing and lists
   every finding. `COSMYX_BRAND_REF=refs/heads/release/x just brand-check`
   checks as a release build.

After an upstream merge, the build report lists any new OrcaSlicer image. To
replace it, add its Cosmyx image as above; to keep it, run `just brand-sync`,
which adds `{"dest": ...}` for it (sync never writes a `src`).

## Logos

The `logos` rows with a `src` name files of two origins (decisions 0124-0126):

- **Vendored from CosmoSlice**: the files CosmoSlice already ships under the
  OrcaSlicer names, copied byte for byte.
- **Derived**: rasters rendered from the vendored master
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
the step summary, on every build kind, with:

- per group, the rows, the images replaced, the OrcaSlicer images kept, and the
  rows skipped;
- the skipped rows (`skipped_rows` in the JSON) and the new OrcaSlicer images
  (`new_orca_images`, and their own heading in the step summary);
- every guard finding, info included.

## Guards

The build checks the tables before it writes anything and the tree after.
"Release level" means a warning on a development build and an error that
refuses a release build (`release_level` in the engine):

| Guard | Checks | Level |
|-------|--------|-------|
| G3 | A row with `src` whose `dest` the tree lacks is skipped. | info |
| G4 | A brand-looking OrcaSlicer image without a row is listed as new. | release level |
| G5 | Colour text rows (stale: info; another count: release level), and no teal left in the colour scopes after apply unless allow-listed (release level). | see left |
| G6 | Every table can be read and is well formed: image rows clean, sorted, unique, in the right group, every `src` present, no symlink, with the extension of `dest`; text rows in the format above. A stale review table is a warning. | error |
| G7 | No CosmoSlice colour or name is committed in an upstream-owned file. | error |
| G8 | Product-name text rows (stale: info; another count: release level), and the app key (data folder, registry key) unchanged after apply (error). | see left |

A failed check before apply writes nothing; a failure after apply puts every
file back.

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
