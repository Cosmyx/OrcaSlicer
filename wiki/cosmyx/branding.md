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
| `cosmyx-src/branding/product-name/` | The product name: `patches.json`, `rename.json`, `allowlist.json`, `inflections.json` (see [Product name](#product-name)). |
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
| G8 | Product-name patches and rename rows match, literals and msgids are renamed together, no visible upstream name is left outside the allowlist, the app key (data folder, registry key) is unchanged, every packaging pin (AppImage intermediate file names, Linux binary name, CPack package name, Flatpak id) is identical after apply, and the AppImage launcher name matches the file its script moves. | error; a pinned text or the AppImage lines gone upstream, residue and a missing inflection row warn on development builds and fail release builds |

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

- a **stale** row (its text is gone upstream): an error; drop or update the row;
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
