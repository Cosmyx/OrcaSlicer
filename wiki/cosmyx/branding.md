# Cosmyx branding

The Cosmyx build ships the CosmoSlice look (logos, charter colours, product
name, dark mode) while the git tree stays OrcaSlicer: nothing upstream owns is
edited in git. Every build applies the branding to its checked-out tree, from
the tables under `cosmyx-src/branding/`, and a local checkout keeps the Orca
branding unless you run `just brand-apply`.

## What lives where

| Path | What it holds |
|------|---------------|
| `cosmyx-src/branding/manifest/<group>.json` | One row per upstream image the build replaces. Groups: `logos`, `icons-a-m`, `icons-n-z`, `web`. |
| `cosmyx-src/branding/overlay/<path>` | The vendored replacement for the upstream file at `<path>` (for example `overlay/resources/images/OrcaSlicer.svg`). |
| `cosmyx-src/branding/colours.json` | The colour palette, mappings, literal rows, snippets, scopes and allowed residue (see [Colours](#colours)). |
| `cosmyx-src/branding/product-name/` | The product name: `patches.json`, `rename.json`, `allowlist.json`, `inflections.json` (see [Product name](#product-name)). |
| `wiki/cosmyx/branding-assets/<group>.md` | The review tables, generated from the manifest. |
| `scripts/cosmyx/branding/` | The engine: guards, apply, revert, sync. |

The overlay sits outside `resources/` because CMake installs that folder
whole: a file kept there would ship twice.

## Statuses

Each manifest row has one status:

- `missing`: no replacement yet. The build keeps the OrcaSlicer file.
- `to-validate`: a replacement is in the overlay and applied, but you have not
  approved it yet.
- `validated`: you looked at the replacement and approved it.

Development builds (pull requests, `DEV`, `MIXED`, local runs) apply whatever
is there and only warn about `missing` and `to-validate` rows. Release builds
(`release/*` branches and tags) fail until every row is `validated`.

## Workflow

1. **Add or change a replacement.** Put the file in
   `cosmyx-src/branding/overlay/` at the upstream path, then run
   `just brand-sync`. The row records the file's hash and becomes
   `to-validate`. Commit the overlay file, the manifest and the review tables
   together.
2. **Review.** Read `wiki/cosmyx/branding-assets/<group>.md` for what is
   pending, and look at the images themselves. To see them in the app, run
   `just brand-apply`, build, look, then `just brand-revert`.
3. **Validate (you only).** In your own terminal:

   ```text
   just brand-validate logos --i-am-the-user
   ```

   The argument is a group name or a path glob
   (`'resources/images/OrcaSlicer_*'`). The command lists the rows and asks
   you to type `validate`. It refuses without the flag, without a terminal and
   in CI. Agents never run it: validation is your approval, and an agent's
   approval is not one.
4. **Check.** `just brand-check` runs every guard and writes nothing.

## Logos

The `logos` rows come from two sources (decisions 0124-0126):

- **Vendored from CosmoSlice** (source `cosmoslice`): the files CosmoSlice
  already ships under the OrcaSlicer names, copied byte for byte. The
  `source_ref` names the CosmoSlice commit.
- **Derived** (source `derived`): rasters rendered from the vendored master
  `overlay/resources/images/OrcaSlicer.svg`, as listed in
  `scripts/cosmyx/branding/derive/derived-assets.toml`: the multi-size Windows
  icon, the macOS `.icns` files, the four MSIX tiles, the grayscale and title
  logos, and the web header logo. Never edit one by hand. To change them,
  change the master or the list, then:

  ```text
  just brand-derive              # re-render, rewrite only what changed
  just brand-refresh <path>      # for each rewritten file: back to to-validate
  ```

  `just brand-derive-check` fails when a committed output differs from a
  fresh render, `just brand-derive-stable` renders twice and compares. They
  render in the pinned resvg image (`scripts/cosmyx/branding/derive/Dockerfile`),
  so they need Docker with Linux containers.

Still missing, to be provided (never drawn here):

- `resources/images/OrcaSlicer_horizontal_light.svg` and
  `OrcaSlicer_horizontal_dark.svg`: SVG, 214x80 viewBox, the logo and the
  CosmoSlice wordmark for light and dark backgrounds (Troubleshoot dialog).
- `resources/web/image/logo2.png`: PNG 339x406, unreferenced upstream.

## After an upstream merge

Upstream may add, change or remove images. The build reports it (warnings on
development builds, errors on release builds):

- a new teal icon or a new `OrcaSlicer*` image without a row (G4), or a
  changed or removed file whose row has no replacement yet (G3): run
  `just brand-sync` and commit the result;
- a changed upstream file under a replacement (G3): check that the
  replacement still fits the new upstream file, then run
  `just brand-refresh <path>`. The row goes back to `to-validate`, so it needs
  your validation again.

If you change an overlay file after it was recorded, the hash no longer
matches (G1) and the build fails: run `just brand-refresh <path>` and validate
it again.

## Guards

The build checks the tables before it writes anything and the tree after:

| Guard | Checks |
|-------|--------|
| G1 | Every replacement has its overlay file with the recorded hash, and the branded file carries it. |
| G2 | Every overlay file has a manifest row. |
| G3 | The upstream file still exists with the recorded hash. |
| G4 | Every teal SVG under `resources/images` and `resources/web`, and every branding image, has a row. |
| G5 | Colour rewrites match their exact counts, and no teal is left in the colour scopes unless allow-listed. |
| G6 | The tables are valid, sorted and canonical, and the review tables are up to date. |
| G7 | No CosmoSlice colour or name is committed in an upstream-owned file. |
| G8 | Product-name patches and rename rows match, literals and msgids are renamed together, no visible upstream name is left outside the allowlist, the app key (data folder, registry key) is unchanged, every packaging pin (AppImage intermediate file names, Linux binary name, CPack package name, Flatpak id) is identical after apply, and the AppImage launcher name matches the file its script moves. |

A failed check before apply writes nothing; a failure after apply puts every
file back.

The tables are written for DEV. A build of a tree whose upstream base is not
DEV (an integration onto an older upstream tag: a pull request into
`cosmyx-ci/<tag>`, or an `integration/<tag>` branch) brands in tolerant mode:
a colour or product-name row whose file or text that tree lacks entirely, and
a replacement of an upstream file it does not have, are skipped with a
warning. A text found with another count still fails. DEV, MIXED and release
builds are strict. `just brand-mode` prints the mode the environment selects;
`just brand-apply tolerant` brands an older tree locally (decision 0122).

Line endings never matter. A Windows checkout (`core.autocrlf`, the default on
the runners) has CRLF text files: every match and count is made on LF text, a
patched file is written back with its own line ending (never a mix), and the
canonical-form checks and SVG hashes compare LF content, so a tree brands and
checks the same on every OS.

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
- `just brand-sync`, `brand-refresh` and `brand-validate` refuse a branded
  tree: revert first.
- The last run's report is `build/cosmyx/branding-report.json`.

## Colours

The build gives CosmoSlice the colours of the Cosmyx machine charter: one
colour per role (decision 0230). Everything is in
`cosmyx-src/branding/colours.json`; the stage itself is
`scripts/cosmyx/branding/colours.py`.

| Role | Dark (what ships) | Light |
|------|-------------------|-------|
| Selection, focus, current tab, toggle and radio on, link, information, safe action, icon pictogram accent | `#3D8BFF`; fill `#2463C9`, hover `#3E76CF`, pressed `#1F54AB`, focus ring `#8AB8FF` | text `#1567D8`, border `#3886FA` |
| Progress, loading, current step, brand mark (one per screen) | `#A472F5` | `#8000FF`, text `#834FCF` |
| Success, checked box, end of a flow | `#3CCB7F`, fill `#1F9D5C` | text `#007D37`, border `#009D55` |
| Attention, modified value | `#F5A623`, fill `#D98500` | text `#A35900`, border `#C37700` |
| Error, delete | `#F0524F`, fill `#C42B2B` | text `#CC2D31`, border `#EF514E` |
| Not an action: hover border, grid | grey ramp | grey ramp |

The teal accent of a small icon pictogram is drawn in the charter blue
(`#1567D8`, dark variants and web images `#3D8BFF`): grey made the
pictograms too faint, as the user found on 2026-11-30. A logo, a brand mark
or an illustration whose drawing relies on the teal (a printer picture, a
guide image, the Orca whale picture) is a brand mark instead: it takes the
brand violet.

Grey ramp, dark: `#111113` deep background, `#1C1C1F` background, `#2A2A2E`
surface, `#38383D` raised surface, `#4A4A50` border, `#6B6B73` disabled,
`#8E8E96` text 2, `#B4B4BB` text 3, `#DCDCE0` text, `#F2F2F4` title. Light:
`#DADADF`, `#EDEDF0`, `#F7F7F9`, `#E2E2E6`, `#ACACB3`, `#82838B`, `#626169`,
`#44444A`, `#29282C`, `#18171A`.

### How a colour changes

1. **Literal rows** (`literals`) rewrite the colours written as numbers, for
   example `wxColour(0, 150, 136)`, `ImVec4(0.00f, 0.59f, 0.53f, ...)`,
   `0x009688` or `rgba(0, 150, 136, .18)`. Each row names one file, the exact
   text, its replacement and how many times the text occurs. A row that no
   longer matches its count stops the build before anything is written. Rows
   written by hand (the confirm and alert buttons, the ImGui texture
   placeholder, the default filament colour) run first; the tuple rows are
   generated on the text they leave.
2. **Snippets** (`snippets`) insert one line after an exact anchor, on the
   text the literal rows leave. Three add dark-map keys to `StateColor.cpp`
   for roles that need their own dark colour (progress, success, hover
   border); four add the bare keys `BitmapCache.cpp` needs to recolour the
   CSS form (`fill:#...`) of the SVG icons in dark mode.
3. **The hex rewrite** changes every `#RRGGBB` (any case; an 8-digit colour
   keeps its alpha) whose colour is the `from` of a mapping, to its `to`, in
   uppercase. It never touches an `href`, a `url(...)` reference, a URL
   fragment (`https://...#009688`), a numeric character reference
   (`&#009688;`) or base64 data, and nothing outside the scopes.
4. **The leftover check** runs on the branded tree. Any teal left in the
   scopes (hex, colour tuple or `0xRRGGBB`), and any mapped colour where a
   mapping applies, fails the build unless an `allow_residue` row permits that
   exact count in that file. Every key of the dark map (`gDarkColors`) must be
   unique: `std::map` would drop a duplicate without a word.

The scopes are the GUI sources (`src/slic3r/`, except
`src/slic3r/GUI/Cosmyx/`), the web pages (`resources/web/` `.css`, `.html`,
`.htm`, `.js`, except the vendored Elegoo page and xterm) and, for literal
rows only, `src/libslic3r/Color.hpp`. Filament colours stay as they are
(the profiles, the colour picker swatches), except the default filament
colour: one literal row turns the `#26A69A` fallback of `PresetBundle.cpp`
into the dark grey `#242323` (decision 0128). The
functional highlights drawn on the 3D scene (gizmos, UV editor, sketch snaps)
stay too: those have `allow_residue` rows with their reason. `#00AE42` (the green the
SVG icons use as a placeholder) and `#1F8EEA` are not teal for the engine;
`#FEFFFF` (near white) is ignored too.

### Scoped mappings

Orca draws most roles with the same `#009688`, so a mapping row may say where
it applies:

- `files`: fnmatch globs on the repository path (`!` excludes);
- `context`: a regular expression searched in the line that holds the colour.

The most specific row wins: files and context, then files, then context, then
a row with neither. Between two `files` rows, the glob with more literal
characters wins. Two rows that still tie on one line stop the build. Before
apply, a scoped row that matches nothing in the scopes is a warning: upstream
changed the line it was written for.

Where the colour reaches the screen matters. A wx colour that goes through the
dark map (`StateColor`, `darkModeColorFor`) is written as its light key and
the dark map gives the dark colour; ImGui, the 3D scene and wx colours drawn
directly never go through it, so their rows give the dark colour itself.
Error and warning colours, which Orca draws both ways, take the dark base
everywhere (dark mode is forced). Orca's light greys in C++ are left as they
are: several would collapse onto one ramp step and duplicate dark-map keys,
and light mode is off. The light ramp is applied to the light block of the web
`global.css`.

Rows whose `files` only name SVG images give the role of each teal icon
(blue for pictograms and for selected, active, on and hover, green for
checked and success, violet for loading, steps, logos and illustrations).
They never reach the code scopes: the SVG candidates resolve them per icon.
The filament-colour placeholder of `BitmapCache` is the grey `#44444A`, and
the icon that carries it (`outlined_rect.svg`) keeps that grey through its own
row, since the branded code looks for that exact colour to swap in the
filament colour.

### Mappings

Every mapping is a proposal until you validate it: `source` says whether the
colour is yours (`user`) or derived from yours (`derived`), and `status` is
`to-validate` until you change it to `validated` in `colours.json` yourself.
Development builds warn while a mapping is `to-validate`; release builds fail.
You validated the charter roles on 2026-11-30: every row built from them is
`validated`. You validated the same day the rows that read the role of one
site beyond those decisions (direct wx draws in blue, a few success sites, the
send dialog's cancel button, the system-value green, hover icons), so every
mapping is now `validated`.

Contrast is the WCAG 2 ratio of the colour on white (`#FFFFFF`) and on the
dark screen background (`#1C1C1F`). Dark mode is forced, so the dark column is
the one that matters most: 3 is the minimum for large text and UI parts, 4.5
for body text.

| From | To | Scope | Role | Source | From on white / dark | To on white / dark |
|------|----|-------|------|--------|----------------------|--------------------|
| `#009688` | `#1567D8` | all | light base: selection, focus, tab, toggle, link, info (blue) | user | 3.67 / 4.63 | 5.30 / 3.21 |
| `#00675B` | `#3D8BFF` | all | dark base: selection, focus, tab, toggle, link, info (blue) | user | 6.79 / 2.50 | 3.31 / 5.13 |
| `#26A69A` | `#3E76CF` | all | light hover (button hover fill) | derived | 3.00 / 5.67 | 4.47 / 3.80 |
| `#008172` | `#3E76CF` | all | dark hover (button hover fill) | derived | 4.79 / 3.55 | 4.47 / 3.80 |
| `#00897B` | `#1F54AB` | all | pressed (button pressed fill) | derived | 4.32 / 3.94 | 7.21 / 2.36 |
| `#33ABA1` | `#6AA5FF` | all | hover in one-layer icons | derived | 2.81 / 6.06 | 2.49 / 6.83 |
| `#BFE1DE` | `#E2E2E6` | all | light checked item / selected row (raised surface) | derived | 1.40 / 12.18 | 1.29 / 13.16 |
| `#223C3C` | `#38383D` | all | dark checked item / selected row (raised surface) | derived | 11.80 / 1.44 | 11.66 / 1.46 |
| `#E5F0EE` | `#D1DAEB` | all | light focused item (blue 14%) | derived | 1.16 / 14.60 | 1.41 / 12.09 |
| `#283232` | `#2D384B` | all | dark focused item (blue 14%) | derived | 13.19 / 1.29 | 11.81 / 1.44 |
| `#52C7B8` | `#6AA5FF` | all | hover on checked item, SVG green replace (was lavender) | user | 2.05 / 8.27 | 2.49 / 6.83 |
| `#4DB6AC` | `#6AA5FF` | all | accent in images (was lavender) | user | 2.44 / 6.96 | 2.49 / 6.83 |
| `#009687` | `#3D8BFF` | all | link (drawn without the dark map), chips | derived | 3.68 / 4.62 | 3.31 / 5.13 |
| `#009789` | `#3D8BFF` | all | link (About, HTML) | derived | 3.63 / 4.69 | 3.31 / 5.13 |
| `#009C88` | `#3D8BFF` | all | text selection background (ImGui, alpha kept) | derived | 3.44 / 4.95 | 3.31 / 5.13 |
| `#00BFBF` | `#3D8BFF` | all | text selection background (notifications) | derived | 2.28 / 7.45 | 3.31 / 5.13 |
| `#007A74` | `#2463C9` | all | info banner fill (CAD sketch) | derived | 5.20 / 3.27 | 5.67 / 3.00 |
| `#22BFB0` | `#8AB8FF` | all | focus ring on a blue fill, dark | derived | 2.30 / 7.41 | 2.02 / 8.40 |
| `#00FFD4` | `#1567D8` | all | focus ring, light (was lavender) | derived | 1.29 / 13.16 | 5.30 / 3.21 |
| `#244945` | `#38383D` | all | web dark selected row (was #382D43) | derived | 9.93 / 1.71 | 11.66 / 1.46 |
| `#5EEAD4` | `#3D8BFF` | all | web dark link text | derived | 1.48 / 11.49 | 3.31 / 5.13 |
| `#8DE5D6` | `#6AA5FF` | all | web dark own-plugin chip text (info, was lavender) | derived | 1.47 / 11.59 | 2.49 / 6.83 |
| `#00FFEA` | `#3D8BFF` | all | homepage link button | derived | 1.27 / 13.35 | 3.31 / 5.13 |
| `#00C8B4` | `#3D8BFF` | all | texture projector selection frame | derived | 2.12 / 8.03 | 3.31 / 5.13 |
| `#009688` | `#3D8BFF` | line `\b(?:ImVec4\|IM_COL32\|ImColor\|ImU32\|ColorRGBA?\|ImGui\|to_ImVec4)\b` | ImGui and 3D-scene UI colour (no dark map): selection blue | derived | 3.67 / 4.63 | 3.31 / 5.13 |
| `#009688` | `#3D8BFF` | line `(?:SetTextForeground\|SetForegroundColour\|SetBackgroundColour\|wxPen\|wxBrush)\((?!.*darkModeColorFor)` | wx colour drawn directly (no dark map): selection blue | derived | 3.67 / 4.63 | 3.31 / 5.13 |
| `#009688` | `#2463C9` | line `(?:wxColour\(0, 150, 136\)\|0x009688),\s*(?:\(int\)\s*)?StateColor::Normal` | primary button fill (StateColor Normal) | derived | 3.67 / 4.63 | 5.67 / 3.00 |
| `#009688` | `#3E76CF` | `src/slic3r/GUI/ImGuiWrapper.cpp`, line `ImGuiCol_ButtonHovered` | primary button hover (ImGui) | derived | 3.67 / 4.63 | 4.47 / 3.80 |
| `#009688` | `#1F54AB` | `src/slic3r/GUI/ImGuiWrapper.cpp`, line `ImGuiCol_ButtonActive` | primary button pressed (ImGui) | derived | 3.67 / 4.63 | 7.21 / 2.36 |
| `#009688` | `#2A2A2E` | `src/slic3r/GUI/SelectMachine.cpp`, line `cancel_bg` | cancel button of the send dialog: neutral N0 surface, not a blue fill | derived | 3.67 / 4.63 | 14.29 / 1.19 |
| `#009688` | `#1567D8` | `src/slic3r/GUI/Widgets/SwitchButton.cpp` | toggle on (switch), blue | derived | 3.67 / 4.63 | 5.30 / 3.21 |
| `#009688` | `#A472F5` | `src/slic3r/GUI/Widgets/ProgressBar.hpp` | progress bar (drawn directly) | derived | 3.67 / 4.63 | 3.33 / 5.10 |
| `#009688` | `#8000FF` | `src/slic3r/GUI/Widgets/ProgressDialog.cpp` | progress dialog gauge (dark map -> #A472F5) | derived | 3.67 / 4.63 | 6.25 / 2.72 |
| `#009688` | `#A472F5` | `src/slic3r/GUI/Widgets/ProgressDialog.cpp`, line `SetForegroundColour` | progress dialog gauge (drawn directly) | derived | 3.67 / 4.63 | 3.33 / 5.10 |
| `#009688` | `#8000FF` | `src/slic3r/GUI/GUI_App.cpp`, line `m_progress_fg_color` | splash progress (dark map -> #A472F5) | derived | 3.67 / 4.63 | 6.25 / 2.72 |
| `#009688` | `#8000FF` | `src/slic3r/GUI/Widgets/StepCtrl.cpp` | step control: reached / current step (dark map -> #A472F5) | derived | 3.67 / 4.63 | 6.25 / 2.72 |
| `#009688` | `#A472F5` | `src/slic3r/GUI/Widgets/StepCtrl.cpp`, line `SetTextForeground` | step control: step number drawn directly | derived | 3.67 / 4.63 | 3.33 / 5.10 |
| `#009688` | `#8000FF` | `src/slic3r/GUI/Widgets/SideTools.cpp`, line `m_connection_info` | "Connecting..." loading chip (dark map -> #A472F5) | derived | 3.67 / 4.63 | 6.25 / 2.72 |
| `#009688` | `#A472F5` | `src/slic3r/GUI/StatusPanel.cpp`, line `m_staticText_progress_percent\|STAGE_TEXT_COL` | print progress text and stage (drawn directly) | derived | 3.67 / 4.63 | 3.33 / 5.10 |
| `#009688` | `#A472F5` | `src/slic3r/GUI/SlicingProgressNotification.cpp`, line `progress_color` | slicing progress bar (ImGui) | derived | 3.67 / 4.63 | 3.33 / 5.10 |
| `#009688` | `#A472F5` | `src/slic3r/GUI/ImGuiWrapper.cpp`, line `PlotHistogram` | ImGui progress (PlotHistogram) | derived | 3.67 / 4.63 | 3.33 / 5.10 |
| `#009688` | `#A472F5` | `src/slic3r/GUI/GLCanvas3D.cpp`, line `BAR PROGRESS` | canvas progress bar (ImGui) | derived | 3.67 / 4.63 | 3.33 / 5.10 |
| `#009688` | `#A472F5` | `src/slic3r/GUI/MultiTaskManagerPage.cpp`, `src/slic3r/GUI/MultiMachineManagerPage.cpp`, `src/slic3r/GUI/SendMultiMachinePage.cpp`, line `SetPen\|SetBrush` | print progress bars of the multi-device pages (drawn directly) | derived | 3.67 / 4.63 | 3.33 / 5.10 |
| `#009688` | `#A472F5` | `resources/web/dialog/PluginsDialog/styles.css`, `resources/web/guide/0/load.css`, line `border-top-color\|^\s*color\s*:` | web loading spinner and loading tip | derived | 3.67 / 4.63 | 3.33 / 5.10 |
| `#009687` | `#8000FF` | `src/slic3r/GUI/TroubleshootDialog.cpp`, line `logo_line` | brand mark line (dark map -> #A472F5) | derived | 3.68 / 4.62 | 6.25 / 2.72 |
| `#009688` | `#3CCB7F` | `src/slic3r/GUI/SelectMachine.cpp`, `src/slic3r/GUI/SendToPrinter.cpp`, line `m_statictext_finish` | success: send / print finished text (drawn directly) | derived | 3.67 / 4.63 | 2.09 / 8.13 |
| `#26A69A` | `#3CCB7F` | `src/slic3r/GUI/ReleaseNote.cpp`, line `m_test_right_msg` | success: firmware test passed message (drawn directly) | derived | 3.00 / 5.67 | 2.09 / 8.13 |
| `#009688` | `#3CCB7F` | `src/slic3r/GUI/DeviceTab/wgtDeviceNozzleRack.cpp`, `src/slic3r/GUI/DeviceTab/wgtDeviceNozzleSelect.cpp`, `src/slic3r/GUI/DeviceTab/wgtDeviceNozzleRackUpdate.cpp`, line `accent green` | success: nozzle status OK ("accent green", drawn directly) | derived | 3.67 / 4.63 | 2.09 / 8.13 |
| `#26A69A` | `#3CCB7F` | `src/slic3r/GUI/CameraPopup.cpp`, line `wxColour\(170, 0, 0\)` | success: camera connected state (drawn directly) | derived | 3.00 / 5.67 | 2.09 / 8.13 |
| `#009688` | `#82838B` | `src/slic3r/GUI/Widgets/TextInput.cpp`, `src/slic3r/GUI/Widgets/SpinInput.cpp`, `src/slic3r/GUI/Widgets/TempInput.cpp`, `src/slic3r/GUI/Widgets/ComboBox.cpp`, `src/slic3r/GUI/Widgets/DropDown.cpp`, line `StateColor::Hovered` | input hover border grey (dark map -> #8E8E96) | derived | 3.67 / 4.63 | 3.77 / 4.51 |
| `#009688` | `#82838B` | `src/slic3r/GUI/Plater.cpp`, line `bd_hover` | panel hover border grey | derived | 3.67 / 4.63 | 3.77 / 4.51 |
| `#009688` | `#4A4A50` | `src/slic3r/GUI/GCodeViewer.cpp`, line `grid_secondary_color` | G-code viewer secondary grid (non-action) | derived | 3.67 / 4.63 | 8.80 / 1.93 |
| `#009688` | `#44444A` | `src/slic3r/GUI/BitmapCache.cpp`, line `new_color` | SVG filament-colour placeholder = decorative icon grey | derived | 3.67 / 4.63 | 9.67 / 1.76 |
| `#F1754E` | `#F5A623` | all | modified value / warning text (attention yellow) | derived | 2.84 / 5.99 | 2.03 / 8.39 |
| `#F1754F` | `#F5A623` | all | modified switch border (attention yellow) | derived | 2.84 / 5.99 | 2.03 / 8.39 |
| `#FD6F28` | `#F5A623` | `src/slic3r/GUI/GUI_App.cpp`, `src/slic3r/GUI/ImGuiWrapper.cpp` | modified value label, dark (attention yellow) | derived | 2.81 / 6.06 | 2.03 / 8.39 |
| `#FC4D01` | `#A35900` | `src/slic3r/GUI/GUI_App.cpp` | modified value label, light (attention yellow text) | derived | 3.39 / 5.02 | 5.27 / 3.23 |
| `#F07E4A` | `#F5A623` | all | web warning colour (attention yellow) | derived | 2.70 / 6.30 | 2.03 / 8.39 |
| `#FF6F00` | `#F5A623` | all | warning / secondary colour, dark map key and direct draws (attention yellow) | derived | 2.79 / 6.09 | 2.03 / 8.39 |
| `#D15B00` | `#F5A623` | all | warning / secondary colour, dark value (attention yellow) | derived | 4.03 / 4.22 | 2.03 / 8.39 |
| `#F59B16` | `#F5A623` | all | notification warning (attention yellow) | derived | 2.19 / 7.76 | 2.03 / 8.39 |
| `#E14747` | `#F0524F` | all | error text / alert colour (drawn directly) | derived | 4.04 / 4.20 | 3.49 / 4.88 |
| `#D01B1B` | `#F0524F` | all | error, dark map key and direct draws (error red) | derived | 5.45 / 3.12 | 3.49 / 4.88 |
| `#BB2A3A` | `#F0524F` | all | error, dark value | derived | 5.99 / 2.84 | 3.49 / 4.88 |
| `#2778D2` | `#3D8BFF` | all | info blue, dark value of #1F8EEA | derived | 4.46 / 3.81 | 3.31 / 5.13 |
| `#73DC67` | `#3CCB7F` | `src/slic3r/GUI/GUI_App.cpp` | system value label, dark (success green) | derived | 1.73 / 9.85 | 2.09 / 8.13 |
| `#1A8439` | `#007D37` | `src/slic3r/GUI/GUI_App.cpp` | system value label, light (success green text) | derived | 4.77 / 3.56 | 5.26 / 3.23 |
| `#242428` | `#111113` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: side tab bar / web sidebar background -> deep background | derived | 15.46 / 1.10 | 18.86 / 1.11 |
| `#2D2D30` | `#111113` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: top bar / main tab bar -> deep background | derived | 13.73 / 1.24 | 18.86 / 1.11 |
| `#2D2D31` | `#1C1C1F` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: window background -> background | derived | 13.71 / 1.24 | 17.00 / 1.00 |
| `#36363C` | `#2A2A2E` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: title gradient top -> surface | derived | 12.00 / 1.42 | 14.29 / 1.19 |
| `#36363B` | `#2A2A2E` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: title gradient bottom, row highlight -> surface | derived | 12.02 / 1.41 | 14.29 / 1.19 |
| `#36363D` | `#2A2A2E` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: secondary background -> surface | derived | 11.99 / 1.42 | 14.29 / 1.19 |
| `#333337` | `#2A2A2E` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: disabled element background -> surface | derived | 12.58 / 1.35 | 14.29 / 1.19 |
| `#3E3E45` | `#2A2A2E` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: button background -> surface | derived | 10.61 / 1.60 | 14.29 / 1.19 |
| `#4D4D54` | `#38383D` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: button hover background -> raised surface | derived | 8.38 / 2.03 | 11.66 / 1.46 |
| `#4A4A51` | `#4A4A50` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: input / combo border -> border | derived | 8.79 / 1.93 | 8.80 / 1.93 |
| `#4C4C55` | `#4A4A50` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: separator / title line -> border | derived | 8.49 / 2.00 | 8.80 / 1.93 |
| `#54545B` | `#38383D` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: sidebar panel, selected button -> raised surface | derived | 7.51 / 2.26 | 11.66 / 1.46 |
| `#53545A` | `#38383D` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: dimmed element -> raised surface | derived | 7.54 / 2.25 | 11.66 / 1.46 |
| `#27272A` | `#4A4A50` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: toggle off track -> border | derived | 14.89 / 1.14 | 8.80 / 1.93 |
| `#65656A` | `#6B6B73` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: disabled text on boxes -> disabled | derived | 5.80 / 2.93 | 5.28 / 3.22 |
| `#818183` | `#6B6B73` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: disabled text -> disabled | derived | 3.89 / 4.37 | 5.28 / 3.22 |
| `#818182` | `#6B6B73` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: disabled icon line -> disabled | derived | 3.89 / 4.37 | 5.28 / 3.22 |
| `#B3B3B5` | `#B4B4BB` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: input side text, icon text -> text 3 | derived | 2.09 / 8.12 | 2.06 / 8.25 |
| `#B3B3B4` | `#B4B4BB` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: label text -> text 3 | derived | 2.10 / 8.11 | 2.06 / 8.25 |
| `#B2B3B5` | `#B4B4BB` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: sidebar label -> text 3 | derived | 2.10 / 8.10 | 2.06 / 8.25 |
| `#E5E5E4` | `#DCDCE0` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: softer text -> text | derived | 1.26 / 13.49 | 1.37 / 12.43 |
| `#E5E5E5` | `#DCDCE0` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: column header text -> text | derived | 1.26 / 13.50 | 1.37 / 12.43 |
| `#E5E5E6` | `#DCDCE0` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: search list text -> text | derived | 1.26 / 13.50 | 1.37 / 12.43 |
| `#EFEFF0` | `#DCDCE0` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: button / input text -> text | derived | 1.15 / 14.79 | 1.37 / 12.43 |
| `#FFFFFE` | `#DCDCE0` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: main text -> text | derived | 1.00 / 16.99 | 1.37 / 12.43 |
| `#D8D9D9` | `#DCDCE0` | `src/slic3r/GUI/Widgets/StateColor.cpp`, `src/slic3r/GUI/BitmapCache.cpp`, `resources/web/*`, `!resources/web/dialog/ColorPickerDialog/*` | dark grey: toggle thumb -> text | derived | 1.41 / 12.02 | 1.37 / 12.43 |
| `#818183` | `#B4B4BB` | `src/slic3r/GUI/BitmapCache.cpp`, line `#808080` | dark grey: SVG icon line colour -> text 3 | derived | 3.89 / 4.37 | 2.06 / 8.25 |
| `#909090` | `#8E8E96` | `src/slic3r/GUI/Widgets/StateColor.cpp`, line `"#6B6A6A"` | dark grey: dimmed button text (dark map value) -> text 2 | derived | 3.19 / 5.33 | 3.25 / 5.23 |
| `#2D2D31` | `#2A2A2E` | `src/slic3r/GUI/ImGuiWrapper.cpp`, `src/slic3r/GUI/NotificationManager.cpp`, line `COL_WINDOW_BG_DARK\|dark\|Dark` | dark grey: ImGui windows and notifications -> surface | derived | 13.71 / 1.24 | 14.29 / 1.19 |
| `#3D3D45` | `#4A4A50` | `src/slic3r/GUI/ImGuiWrapper.cpp`, line `COL_SEPARATOR_DARK` | dark grey: ImGui separator -> border | derived | 10.76 / 1.58 | 8.80 / 1.93 |
| `#2B2B2B` | `#1C1C1F` | `src/slic3r/GUI/GUI_App.cpp`, line `m_color_window_default` | dark grey: default window colour -> background | derived | 14.16 / 1.20 | 17.00 / 1.00 |
| `#54545B` | `#38383D` | `src/slic3r/GUI/GUI_App.cpp`, line `m_color_selected_btn_bg` | dark grey: selected button background -> raised surface | derived | 7.51 / 2.26 | 11.66 / 1.46 |
| `#FFFFFF` | `#EDEDF0` | `resources/web/include/global.css`, line `--bg-color\s*:` | light grey: web light background -> background | derived | 1.00 / 17.00 | 1.17 / 14.55 |
| `#F4F4F4` | `#F7F7F9` | `resources/web/include/global.css`, line `--bg-color-secondary` | light grey: web light secondary background -> surface | derived | 1.10 / 15.46 | 1.07 / 15.89 |
| `#F0F0F0` | `#DADADF` | `resources/web/include/global.css`, line `--bg-color-alt` | light grey: web light alternate background -> deep background | derived | 1.14 / 14.92 | 1.39 / 12.20 |
| `#262E30` | `#29282C` | `resources/web/include/global.css`, line `--(?:fg-color\|button-fg)-text` | light grey: web light text -> text | derived | 13.85 / 1.23 | 14.64 / 1.16 |
| `#363636` | `#44444A` | `resources/web/include/global.css`, line `--fg-color-label` | light grey: web light label -> text 3 | derived | 12.08 / 1.41 | 9.67 / 1.76 |
| `#ACACAC` | `#82838B` | `resources/web/include/global.css`, line `--fg-color-disabled` | light grey: web light disabled text -> disabled | derived | 2.27 / 7.49 | 3.77 / 4.51 |
| `#DBDBDB` | `#ACACB3` | `resources/web/include/global.css`, line `--border-color` | light grey: web light border -> border | derived | 1.38 / 12.28 | 2.26 / 7.53 |
| `#7C8282` | `#626169` | `resources/web/include/global.css`, line `--icon-color` | light grey: web light icon -> text 2 | derived | 3.91 / 4.35 | 6.12 / 2.78 |
| `#6B6B6B` | `#82838B` | `resources/web/include/global.css`, line `--button-fg-disabled` | light grey: web light disabled button text -> disabled | derived | 5.33 / 3.19 | 3.77 / 4.51 |
| `#DFDFDF` | `#E2E2E6` | `resources/web/include/global.css`, line `--button-bg-normal` | light grey: web light button background -> raised surface | derived | 1.33 / 12.76 | 1.29 / 13.16 |
| `#D4D4D4` | `#DADADF` | `resources/web/include/global.css`, line `--button-bg-hover` | light grey: web light button hover -> deep background | derived | 1.48 / 11.47 | 1.39 / 12.20 |
| `#949494` | `#B4B4BB` | `resources/web/include/global.css`, line `--icon-color` | web dark icon -> text 3 | derived | 3.03 / 5.60 | 2.06 / 8.25 |
| `#E14747` | `#C42B2B` | `resources/web/include/global.css`, line `--button-bg-alert` | web alert button fill -> red fill | derived | 4.04 / 4.20 | 5.63 / 3.02 |
| `#009688` | `#1567D8` | `resources/images/*.svg` | icons: pictogram accent -> charter blue (dark map -> #3D8BFF) | derived | 3.67 / 4.63 | 5.30 / 3.21 |
| `#009688` | `#44444A` | `resources/images/outlined_rect.svg` | icons: filament-colour placeholder -> grey the branded BitmapCache replaces (new_color) | derived | 3.67 / 4.63 | 9.67 / 1.76 |
| `#009688` | `#3D8BFF` | `resources/images/*_dark*.svg` | icons, dark variants: pictogram accent -> charter blue | derived | 3.67 / 4.63 | 3.31 / 5.13 |
| `#009688` | `#1567D8` | `resources/images/*select*.svg`, `resources/images/*active*.svg`, `resources/images/*_on*.svg`, `resources/images/radio_*.svg`, `resources/images/toggle_on*.svg` | icons: selected / active / on state -> blue | derived | 3.67 / 4.63 | 5.30 / 3.21 |
| `#009688` | `#3D8BFF` | `resources/images/*select*_dark*.svg`, `resources/images/*active*_dark*.svg`, `resources/images/*_on*_dark*.svg`, `resources/images/*active_dark*.svg` | icons, dark variants: selected / active / on state -> blue | derived | 3.67 / 4.63 | 3.31 / 5.13 |
| `#009688` | `#1567D8` | `resources/images/*_hover*.svg` | icons: hover state -> blue | derived | 3.67 / 4.63 | 5.30 / 3.21 |
| `#009688` | `#3D8BFF` | `resources/images/*_hover*_dark*.svg`, `resources/images/*_hover_dark*.svg` | icons, dark variants: hover state -> blue | derived | 3.67 / 4.63 | 3.31 / 5.13 |
| `#009688` | `#007D37` | `resources/images/check_on*.svg`, `resources/images/check_half*.svg` | icons: checkbox checked -> green (dark map -> #3CCB7F) | derived | 3.67 / 4.63 | 5.26 / 3.23 |
| `#009688` | `#8000FF` | `resources/images/loading*.svg`, `resources/images/step_1*.svg`, `resources/images/step_2*.svg`, `resources/images/design_step*.svg`, `resources/images/ip_address_step*.svg` | icons: loading / step -> violet (dark map -> #A472F5) | derived | 3.67 / 4.63 | 6.25 / 2.72 |
| `#009688` | `#8000FF` | `resources/images/ams_1_tray.svg`, `resources/images/ams_4_tray.svg`, `resources/images/ams_humidity_tips.svg`, `resources/images/backup_tips_img.svg`, `resources/images/block_notification_error.svg`, `resources/images/disable_ams_demo_icon.svg`, `resources/images/ext_image_default.svg`, `resources/images/ext_image_n1.svg`, `resources/images/ext_image_n2s.svg`, `resources/images/ext_image_n7.svg`, `resources/images/ext_image_o1s.svg`, `resources/images/ext_image_o_left.svg`, `resources/images/ext_image_o_right.svg`, `resources/images/ext_image_xp.svg`, `resources/images/fan_dash_bk.svg`, `resources/images/filament_green.svg`, `resources/images/info.svg`, `resources/images/left_nozzle.svg`, `resources/images/pipe_of_empty.svg`, `resources/images/pipe_of_filled.svg`, `resources/images/right_nozzle.svg`, `resources/images/single_nozzle_n.svg` | icons: logos, brand marks and illustrations -> brand violet (dark map -> #A472F5) | derived | 3.67 / 4.63 | 6.25 / 2.72 |
| `#009688` | `#007D37` | `resources/images/completed*.svg`, `resources/images/create_success*.svg`, `resources/images/notification_slicing_complete*.svg`, `resources/images/printer_sync_ok*.svg`, `resources/images/step_is_ok*.svg` | icons: success / completed / synced -> green | derived | 3.67 / 4.63 | 5.26 / 3.23 |
| `#009688` | `#3D8BFF` | `resources/web/*.svg` | web images: pictogram accent -> charter blue (drawn as is on dark) | derived | 3.67 / 4.63 | 3.31 / 5.13 |
| `#009688` | `#A472F5` | `resources/web/guide/0/loading.svg` | web images: loading -> violet (drawn as is on dark) | derived | 3.67 / 4.63 | 3.33 / 5.10 |
| `#009688` | `#3CCB7F` | `resources/web/*greencheck.svg` | web images: success check -> green (drawn as is on dark) | derived | 3.67 / 4.63 | 2.09 / 8.13 |

To see the table again, with the blends and the contrast of text on each
fill, run `just brand-colour-candidates` (it writes nothing).

Points to look at when you review:

- The light key `#1567D8` is 3.21 on the dark background. It ships only where
  a wx colour skips the dark map and no scoped row catches the site.
- White text on the blue fill `#2463C9` is 5.67, on the hover `#3E76CF` 4.47
  (large text).
- `toolbar_background_dark.png` must follow the ImGui toolbar grey: that grey
  keeps Orca's value until the image is provided.
- Icons drawn by OpenGL or ImGui (`GLTexture`, the toolbar and gizmo icons)
  keep the colour of their file on disk until their SVG is replaced (see SVG
  candidates below).

### SVG candidates

The SVG icons are not rewritten at build time: each one takes its charter
colour through an overlay file, proposed by a tool and approved by you
(decision 0131).

1. `just brand-candidates` writes one recoloured copy of every icon whose row
   is still `missing` to `build/cosmyx/candidates/`, using only the
   `validated` mappings, resolved per file like the build does (a scoped row
   wins over the global one for the files it names). It lists the icons that
   still hold teal without a mapping, and the teal icons that have no row yet
   (run `just brand-sync`). `just brand-candidates --pending` also uses the
   SVG-only rows still `to-validate`, to show you a proposed icon role
   before you validate its row.
2. `just brand-review` writes the review sheets to `build/cosmyx/review/`
   (open `index.html`): each icon before and after, on white with the light
   colour map and on `#1C1C1F` with the dark map the app applies.
3. `just brand-accept <group or glob>` copies the candidates you approve
   into the overlay as `to-validate` rows, for example
   `just brand-accept icons-a-m` or
   `just brand-accept 'resources/images/toggle_*'`. Commit the overlay, the
   manifest and the review tables per group, then validate them with
   `just brand-validate`.

Nothing under `build/` is committed.

### After an upstream merge

A literal row whose count changed, or a new teal colour, stops the build
(G5). Run `just brand-colour-literals` to regenerate the tuple rows from the
tree (rows written by hand, whose reason does not start with `tuple `, are
kept), review the diff of `colours.json`, and add a mapping or an
`allow_residue` row for a new teal colour.

## Dark mode

Dark mode is forced for everyone, on every system, and cannot be switched
off: there is no way back to the light theme, and the Windows Preferences
toggle has no effect (decision 0139). Replacements therefore only need to
look right on the dark background; the `_dark` variants of the logos are the
ones on screen.
