# 0230. Colours follow the Cosmyx charter roles, with scoped mappings

## Status

Accepted. Supersedes the violet targets of decisions 0127 and 0130 (their
engine rules stay).

## Context

The first colour table (decision 0127) turned every Orca teal into a violet.
The Cosmyx machine charter gives violet to the brand and to what advances only
(D01: progress, loading, current step) and one colour to each role (D02):
blue for selection, focus, information and safe actions, green for success and
checked items, yellow for attention, red for errors, grey for everything that
is not an action. Six rows of the old table even mapped to colours the charter
forbids in a UI (`#B4B9DD` lavender, `#382D43`).

Orca draws thirteen of these roles with the same `#009688`. The engine mapped
one colour to one colour for every file of its scopes, so one Orca colour
could carry only one role.

## Decision

- **Roles.** The user validated on 2026-11-30 the role page
  (`cosmoslice-couleurs.html`): Orca's teal is the selection blue by default
  (light key `#1567D8`, dark `#3D8BFF`; fills `#2463C9`, hover `#3E76CF`,
  pressed `#1F54AB`, focus ring `#8AB8FF`); OK and Confirm buttons are blue,
  green only marks a successful end; checked boxes are green, toggles and
  radio buttons blue; Orca's modified-value orange becomes the attention
  yellow `#F5A623`; the teal accent of icon pictograms becomes the selection
  blue (the user first chose grey, then on 2026-11-30, after a side-by-side
  comparison, found grey too faint: light `#1567D8`, dark variants and web
  images `#3D8BFF`); hover borders are
  grey, blue only marks keyboard focus; errors are `#F0524F`; the dark grey
  ramp is the charter's, the light ramp the derived one on the page. The
  lavender and `#382D43` targets are gone from the table and the palette.
- **Scoped mappings (schema 2).** A `mappings` row may carry `files`
  (fnmatch globs, `!` excludes) and `context` (a regular expression searched
  in the line that holds the colour). The most specific matching row wins:
  files and context, then files, then context, then global; between two
  `files` rows the glob with more literal characters wins; two rows that still
  tie on a line stop the build. A schema 1 table is a valid schema 2 table.
- **Literal rows after hand rows.** `brand-colour-literals` counts the tuple
  and `0xRRGGBB` rows on the text the hand-written rows leave, with the scoped
  table; when one text needs two colours in one file, the row targets the
  whole line.
- **Guards.** After apply, every key of `gDarkColors` (`StateColor.cpp`) must
  be unique: a duplicate is silently dropped by `std::map`. Before apply, a
  scoped row that matches nothing in the colour scopes is a warning (upstream
  drift), and snippets are checked on the text the literal rows leave.
- **Dark map.** A wx role that goes through the dark map gets a light key and a
  dark-map entry (snippets: progress `#8000FF` -> `#A472F5`, success `#007D37`
  -> `#3CCB7F`, hover border `#82838B` -> `#8E8E96`). ImGui, the 3D scene and
  wx colours drawn directly never go through it, so their rows carry the dark
  value. The error and warning colours, which Orca draws both ways, take the
  dark base everywhere, since dark mode is forced (decision 0139).
- **Icons.** The SVG roles are rows whose `files` only name SVG images: they
  never reach the code scopes and are resolved per icon by the SVG candidates.
  The `#009688` filament-colour placeholder of `BitmapCache` becomes the
  grey `#44444A`; its icon, `outlined_rect.svg`, keeps that grey through a
  row scoped to it by name, because the branded code swaps that exact
  colour for the filament colour (in the wx bitmap and the ImGui texture).
- **Logos and illustrations are brand marks.** The pictogram blue is for
  small UI glyphs. An SVG whose drawing relies on the teal (printer and extruder
  pictures, AMS, nozzle, spool and pipe illustrations, guide pictures, the
  Orca whale pictures) is a brand mark, as the user found on 2026-11-30;
  it takes the brand violet of D01 (`#8000FF`, dark map `#A472F5`) through
  a row scoped to those files by name. The list is a judgement on each file,
  so a new illustration is added to the row by name.
- **Light greys in C++ stay Orca's.** Several Orca light greys would collapse
  onto one ramp step and so duplicate dark-map keys; light mode is off. The
  light ramp is applied to the web light CSS (`global.css`), where light and
  dark are written apart.
- **The engine extension lives on `feat/cosmyx-colours`**, its only consumer,
  in `scripts/cosmyx/branding/colours.py` and `guards.py`.

## Consequences

- Rows built from the validated decisions are `validated`. Rows that read a
  site's role beyond them were `to-validate` until the user approved them on
  2026-11-30. A new row starts `to-validate` again, failing release builds
  until it is approved. The logo and illustration row was approved on
  2026-11-30.
- `toolbar_background_dark.png` must follow `COL_TOOLBAR_BG_DARK`: the
  toolbar grey keeps Orca's value until that image is provided.
- Every teal role changed colour: a build of this table no longer looks like
  the violet builds.
- Removing scoped mappings means turning each scoped row back into exact
  literal rows (about 180) and dropping the dark-map guard.
