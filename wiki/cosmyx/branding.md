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
| `cosmyx-src/branding/product-name/` | The product name: `patches.json` text rows, `rename.json`, `allowlist.json`, `inflections.json` (see [Product name](#product-name)). |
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
| G8 | Product-name text rows (stale: info; another count: release level); rename, allowlist and inflection rows match (a row whose text the tree lacks entirely is stale: info, skipped); literals and msgids are renamed together, no visible upstream name is left outside the allowlist, the app key (data folder, registry key) is unchanged, every packaging pin (AppImage intermediate file names, Linux binary name, CPack package name, Flatpak id) is identical after apply, and the AppImage launcher name matches the file its script moves. | error; another count, a pinned text or the AppImage lines gone upstream, residue and a missing inflection row are release level |

A failed check before apply writes nothing; a failure after apply puts every
file back.

Line endings never matter. A Windows checkout (`core.autocrlf`, the default on
the runners) has CRLF text files: every match and count is made on LF text, a
patched file is written back with its own line ending (never a mix), and the
table checks compare LF content, so a tree brands and checks the same on every
OS.

## Product name

The build shows the name CosmoSlice, including the installer's Apps &
features name, the Start menu and desktop shortcut label and the Flatpak
software centre name and description (decision 0132). The app key stays
OrcaSlicer, so the data folder, `OrcaSlicer.conf`, the bundle id, the Linux
binary `orca-slicer` and the Flatpak id do not change. The Windows install folder, registry
key and installer window title belong to the installer identity
(`cmake/cosmyx/Packaging.cmake`, decision 0182).

Four tables in `cosmyx-src/branding/product-name/`:

| Table | Rows | What it does |
|-------|------|--------------|
| `patches.json` | `{file, old, new, count, reason}` | Exact text patches, applied first: `SLIC3R_APP_NAME`, the display-name macros, packaging names, window titles, and the machine-read sites rewired to `SLIC3R_APP_KEY` (decision 0133). |
| `rename.json` | `{kind, old, new, source}` | Whole texts: a `msgid` row renames the C++ literal (or hint) and the msgid in the template and every catalogue together, translations included, never fuzzy; a `literal` row renames a visible text without a msgid (decision 0134). |
| `allowlist.json` | `msgid`, `literal` or `text` rows with a `reason` | Texts that keep the upstream name on purpose: credits, upstream releases, CLI output, compared or persisted tags, ids sent to other services, icon names (decision 0135). |
| `inflections.json` | `{language, old, new, source}` | Per catalogue language, an inflected name (cs "OrcaSliceru", hu "OrcaSlicerrel", eu "OrcaSlicerren") or a phrase around the inflected, plain or hyphenated name (hu "az OrcaSlicer" -> "a CosmoSlice", eu "Orca-ren" -> "CosmoSlice-en"), and its CosmoSlice form, written by a speaker of that language, never guessed; a row whose `old` names the cloud (hu "az OrcaCloud" -> "a Cosmyx Cloud") renames the words around Cosmyx Cloud; sorted by language, then `old` (decision 0134). |

The upstream cloud service becomes Cosmyx Cloud (Orca Cloud, OrcaCloud), a
brand name kept in English in every language; a suffix glued to it in a
translation stays, and a word before it that changes with it (ca/fr "d'",
hu "az") needs an inflection row (decision 0134).

Names that name an upstream thing are never rewritten: Orca Cube,
Orca String Hell, Orca Tolerance Test, Orca YOLO, Orca Arena, Orca Palette,
Orca Badge, OrcaSliced Combo, Orca Preset Bundle, Orca Filament Library, and
any name inside a URL, file or path name, or dotted id. Names tied to the app
key stay too, because they point at real files: `OrcaSlicer.conf` and the
Windows data folder (`%APPDATA%\OrcaSlicer`). `OrcaSlicer.app` and
`OrcaSlicer.AppImage` become `CosmoSlice.app` and `CosmoSlice.AppImage`, the
packages' own names. "ORCA SLICER" and "ORCASLICER" become "CosmoSlice".

### Package names

Every package a user downloads or runs is named CosmoSlice (decision 0210):

| Package | Name |
|---------|------|
| Windows executable (portable, installer, MSIX) | `CosmoSlice.exe`; MSIX command alias `cosmoslice.exe` |
| Windows installer | `CosmoSlice_Windows_Installer_V<version>_<arch>.exe` |
| Windows artifacts | `CosmoSlice_Windows_<ver><arch>_portable`, `CosmoSlice_Windows_<ver><arch>`, `CosmoSlice_Windows_MSIX_<ver><arch>` |
| macOS | `CosmoSlice.app` in `CosmoSlice_Mac_universal_<ver>.dmg` (volume CosmoSlice), artifact `CosmoSlice_Mac_universal_<ver>`; on a pull request, `CosmoSlice_Mac_<arch>_<ver>` per arch |
| Linux AppImage | launcher name CosmoSlice, file `CosmoSlice_Linux_AppImage<ubuntu><arch>_<ver>.AppImage`, artifact `CosmoSlice_Linux_ubuntu_<ubuntu><arch>_<ver>` |
| Flatpak | `CosmoSlice-Linux-flatpak_<ver>_<arch>.flatpak` (file and artifact) |

`<ver>` is the workflow's `env.ver`; `<arch>` is its arch suffix (Windows
`_x64`, `_arm64`, plus `_msvc` on a cl build; Linux empty or `_aarch64`).

What the build names (the executable, the installer, the AppImage launcher
and the file appimagetool makes from it) is patched before the build by
`patches.json`. What only the workflow names is renamed by the action
`.github/actions/cosmyx-package-names` (`scripts/cosmyx/package_names.py`,
names in `packages.json`), from five `# Cosmyx` hook steps: `mac-app` (before
the Cosmyx macOS signing, which then signs `CosmoSlice.app` and rebuilds its
DMG), `mac-upload`, `windows`, `linux` and `flatpak` (in
`build_flatpak.yml`). Each stage uploads the CosmoSlice packages and deletes
the upstream `OrcaSlicer_` artifacts it replaces. The profile validator is not
exported (decision 0211).

The MSIX identity comes from repository variables, set by a repository admin
(decision 0212): `ORCA_MSIX_IDENTITY_NAME` = `Cosmyx.CosmoSlice`,
`ORCA_MSIX_PUBLISHER_DISPLAY_NAME` = `Cosmyx`, and `ORCA_MSIX_PUBLISHER` =
the signing certificate's subject once that certificate exists (unset until
then: the upstream default applies).

After an upstream merge, `just brand-check` (or the next build) reports:

- a **stale** row (its text is gone upstream): info, the row is skipped;
  drop or update it once the change is in DEV;
- **residue** (a new text naming OrcaSlicer): a warning on development
  builds, an error on release builds. Run `just brand-name-candidates`: it
  prints proposed rename rows and the other literals; add each one to
  `rename.json`, `patches.json`, or `allowlist.json` with its reason.

Translations of renamed strings get CosmoSlice in place of the name,
including the native spellings in Chinese and Korean; nothing else in the
translations changes. An inflected name (the name with a grammatical suffix
glued to it) is renamed only by its `inflections.json` row; a row may also
be a phrase around the name when a word next to it changes with the new name
(the Hungarian article az becomes a; a Basque suffix follows the new name's
sound). Rows match whole words, in their language only, longest first, before
the plain rule. Without a row an inflected name stays, and G8 reports "needs inflection row" (a warning on development
builds, an error on release builds). `just brand-name-inflections` lists every
form still without a row, per language, with an example msgid and
translation (`just brand-name-inflections OUT=<file>` writes it to a file);
hand each language to a speaker of it.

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
