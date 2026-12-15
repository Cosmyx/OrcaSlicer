# Cosmyx branding

The Cosmyx build ships the CosmoSlice images while the git tree stays
OrcaSlicer: nothing upstream owns is edited in git. Every build applies the
branding to its checked-out tree, from the tables under
`cosmyx-src/branding/`, and a local checkout keeps the Orca branding unless
you run `just brand-apply`.

The engine also has a colour stage and a product-name stage. Each runs only
when its table exists (`colours.json`, `product-name/`), and neither table is
shipped: the colours are a later change, and the product name is renamed by
its own build step. Their sections below describe the engine, not what a
build changes today.

## The build step

The branding is one step of the step list (decision 0267): the line
`run("cosmyx-src/branding/apply_branding.py")` in `cosmyx_steps.py`. `ci.py` runs
the steps in order, from the repository root of a fresh checkout, before
"Build all" builds; once every step has run, the build commits the result
locally (`git add -A`, never pushed) and builds that commit.

`apply_branding.py` runs the engine's `apply` (`cli.py apply`), with
`--ci` when `GITHUB_ACTIONS` is `true` (annotations and the step summary).
Every finding is printed. Its exit code is the engine's: 0 when applied, 1
when refused or failed, 2 for a table or usage error; anything but 0 stops
`ci.py` and fails the build (decision 0268).

The engine's state and report sit under `build/cosmyx/`, which Orca's
`.gitignore` excludes (`/build*/`), so the local commit holds the branded
files only. A step that renames files must run after this one: a row whose
`dest` is gone is skipped, and the Orca image it named is no longer replaced.

## What lives where

| Path | What it holds |
|------|---------------|
| `cosmyx-src/branding/manifest/<group>.json` | The image tables: one row per OrcaSlicer image, with the Cosmyx image that replaces it, if any. Groups: `logos`, `icons-a-m`, `icons-n-z`, `web`. |
| `cosmyx-src/branding/<any folder>/` | The Cosmyx images, named as you like (`overlay/` holds the existing ones). A row's `src` points at one. |
| `cosmyx-src/branding/colours.json` | The colour palette, literal text rows, scopes and allowed residue (see [Colours](#colours)). |
| `cosmyx-src/branding/product-name/` | The product name: `patches.json` text rows, `rename.json`, `allowlist.json` (see [Product name](#product-name)). |
| `wiki/cosmyx/branding-assets/<group>.md` | The review tables: `dest`, `src` (or "OrcaSlicer image kept") and `usage` of every row. |
| `cosmyx-src/branding/*.py` | The engine, the Python package `branding` (guards, apply, revert, sync). |
| `cosmyx-src/branding/derive/` | The rasters derived from the SVG master, and the pinned resvg image that renders them (see [Logos](#logos)). |
| `cosmyx-src/branding/branding.just` | The `brand-*` recipes, imported by the root `justfile`. |
| `cosmyx-src/branding/apply_branding.py` | The build step (see [The build step](#the-build-step)). |
| `cosmyx-src/branding/test_*.py`, `branding_fixture.py` | The tests of the engine, the derivation, the recipes and the build step. |
| `cosmyx-src/branding/CHANGELOG.md` | What the branding brings, in dated entries. |

The Cosmyx images sit outside `resources/` because CMake installs that folder
whole: a file kept there would ship twice.

The feature folder is itself the `branding` package: the build step, the
scripts and the tests put `cosmyx-src/` on `sys.path` and import `branding`.
The modules `manifest.py` and `overlay.py` sit beside the data folders
`manifest/` and `overlay/`; those folders hold no `__init__.py`, so Python
imports the modules.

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
and a table in any other schema are table errors (G6) on every build. So is a
`dest` that is a symlink, or lies under a symlinked folder: the overlay
writes only regular files of the tree, never through a link that may lead
out of it.

Every path a table names (`dest`, `src`, a text row's `file`) must be one a
checkout can hold on macOS, Linux and Windows alike, or G6 refuses it on
every OS: none of the characters `< > : " | ? *` or a control character
(a newline included), no Windows device name (`CON`, `PRN`, `AUX`, `NUL`,
`CONIN$`, `CONOUT$`, `COM1` to `COM9`, `LPT1` to `LPT9`, and `COM` or `LPT`
followed by a superscript 1, 2 or 3, in any case, with any extension and
with spaces before it, such as `con.svg` or `CON .svg`), and no part ending
with a dot or a space. `COM0` and `LPT0` are allowed, as Git for Windows
allows them. Such a name
validates on macOS and Linux, but a Windows checkout cannot hold it, or
(`a.svg:x`) writes an NTFS alternate stream instead of the file.
No part may name the `.git` folder either, under any spelling Git itself
refuses to check out (core.protectNTFS and core.protectHFS): `.git` in any
case, its Windows short name `git~1` in any case, either one followed by
dots or spaces, and `.git` holding the invisible Unicode characters HFS+
ignores. A text row naming `.git/config` or `GIT~1/config` would otherwise
rewrite the repository's own configuration.
Nor may a part name a file Git reads from the checkout to decide how it
treats the tree: `.gitattributes`, `.gitmodules`, `.gitignore` and
`.mailmap`, in any folder and any case, followed by dots or spaces or holding
the characters HFS+ ignores, and their Windows short names as Git matches
them (`gitatt~1` to `gitatt~4` or `gi7d29~N`, `gitmod~N` or `gi7eba~N`,
`gitign~N` or `gi250a~N`, `mailma~N` or `maba30~N`). Git matches the whole
part, so `.github`, `.gitignore.svg` or `.git-blame-ignore-revs` are allowed.
A colour row turning `eol=lf` into `eol=crlf` in `.gitattributes` would
otherwise change how Git converts every file of the checkout.

The colour `scopes` (globs read by G5 after apply, `!` to exclude) follow
the same rules for every part holding no glob character (`* ? [`); a
malformed scope is a G6 error. No scope walk enters a `.git` folder, so a
scope `*` reads the tree only. No file is read through a symlink either: a
file that is a symlink, lies under a symlinked folder (a scope starting at
one included), or resolves outside the repository or into a `.git` folder
is left out of the scan, and of the discovery walk too. A scope path is
read only under its exact on-disk spelling (case and Unicode form), so a
macOS or Windows disk reads what Linux reads, and each file is listed
once, under its own name. A scope is only
read, never written, so a glob may still match a `.gitignore`.

What the build does with each row:

1. **Replace.** A row with `src` whose `dest` the tree has: `src` is copied
   over `dest`.
2. **Skip.** A row with `src` whose `dest` the tree lacks is skipped (G3,
   info, on every build): expected when the Cosmyx tables are newer than the
   OrcaSlicer base being built. The engine never creates a file. "The tree
   has `dest`" means a regular file under that exact spelling, compared with
   the folder's entries: a row naming `Grey.svg` for the tree's `grey.svg` is
   skipped on every OS, as Linux would, never written into `grey.svg` by a
   case-insensitive macOS or Windows disk.
3. **Report new OrcaSlicer images.** An OrcaSlicer file that looks like a brand
   image (a teal SVG under `resources/images` or `resources/web`, or a file
   matching the logo name patterns of `manifest.py`) but has no row is a new
   OrcaSlicer image (G4): a warning on a development build, an error that
   refuses a release build (see [Release level](#release-level)).

A Cosmyx file that no row points at is simply unused.

## Logos

The overlay holds the CosmoSlice application icon (window, taskbar, dock,
executable, installer, Linux desktop and MSIX icons), the About dialog logos
and the splash screen, light and dark, and the setup guide logo; every other
`logos` row keeps the Orca file. Their rows are in
`cosmyx-src/branding/manifest/logos.json` and the review table
[branding-assets/logos.md](branding-assets/logos.md).

- **Vendored** (decision 0124), byte for byte from CosmoSlice:
  `OrcaSlicer.svg` (the master), `OrcaSlicer.png`, `OrcaSlicer_32px.png`,
  `OrcaSlicer_128px.png`, `OrcaSlicer_192px.png`, `OrcaSlicer-mac_256px.ico`,
  `OrcaSlicerTitle.ico`, `OrcaSlicer_about.svg`, `OrcaSlicer_about_dark.svg`,
  `splash_logo.svg` and `splash_logo_dark.svg`, under
  `overlay/resources/images/`.
- **Derived** (decisions 0125 and 0126) from the master by
  `cosmyx-src/branding/derive/derive.py`, as listed in
  `derived-assets.toml`: `resources/Icon.icns`, `resources/images/OrcaSlicer.ico`,
  `resources/web/image/logo.png` and the four `scripts/msix/assets/` PNGs,
  each at the sizes of the Orca file it replaces. They are committed, and
  never edited by hand.

The derived files render in a pinned image only (resvg 0.48.1 built in a
digest-pinned Rust image, copied into a digest-pinned Python image, run as
linux/amd64), so every machine gets the same bytes. The recipes need Docker:

- `just brand-derive` renders them again and rewrites those whose bytes
  changed;
- `just brand-derive-check` fails when a committed file differs from a fresh
  render (the test `test_branding_logos.py` does the same, and skips with
  its reason where the image cannot run);
- `just brand-derive-stable` renders twice and compares.

The first run builds the image (several minutes under emulation on arm64).
The overlay SVGs hold no clip path, mask, `<style>` or `class`: nanosvg,
which draws every SVG in the app, ignores them and would paint black.

## Text rows

The colour literals (`colours.json` `literals`) and the product-name patches
(`product-name/patches.json` `rows`) share one row format, read by
`cosmyx-src/branding/textpatch.py`:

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

No row is ever dropped without a finding. The rows are sorted as above
twice: on the unbranded tree before anything is written, then right before
they are applied, on the files as the earlier stages left them (the overlay
runs first, then the colour rows, then the product-name rows). A row is known
by its position in its table, never by its text, so two equal rows each keep
their own finding. The report gives the second sort:

- A row an earlier stage made applicable (its `old` is the text another row
  writes) is applied and has no finding.
- A row found as expected on the unbranded tree but not once an earlier
  stage wrote its file is a conflict between the tables, not an older
  OrcaSlicer base: it is not applied, and is at release level whether it is
  now absent or of another count.

A release-level error found at that point refuses the build, and the tree is
put back as apply found it, the previous branding included.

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

## Build report

Every apply writes `build/cosmyx/branding-report.json` and, in CI, a section of
the step summary, on every build kind, with:

- per group, the rows, the images replaced, the OrcaSlicer images kept, and the
  rows skipped;
- the skipped rows (`skipped_rows` in the JSON) and the new OrcaSlicer images
  (`new_orca_images`, and their own heading in the step summary);
- every guard finding, info included.

In CI (`apply --ci`), errors and warnings are also GitHub annotations
(`::warning file=<path>::<message>`). Their text is escaped as GitHub's
workflow commands require (`%`, CR and LF in the message; also `:` and `,`
in the path), and so are the plain log lines of the other findings, so a
multi-line message (git's own errors are) stays one annotation and no line of
it is ever run as a command. In the step summary, a path is a code span, a
one-line message has `&`, `<` and `>` escaped, and a multi-line message is a
code block under its bullet, so no message breaks the layout.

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
| G7 | No CosmoSlice colour or name, in any case, is committed in an upstream-owned file (it reads the index, so the edits of an earlier build step are not refused): error. When it cannot check (see below): release level. | see left |
| G8 | Product-name text rows (stale: info; another count: release level), and the app key (data folder, registry key) unchanged after apply (error). | see left |

A failed check before apply writes nothing; a failure after apply puts every
file back. On a tree already branded, apply first runs G6 and G7, which read
only the tables and the git index, and refuses there without touching the
tree. The other checks need the unbranded tree, so apply reverts the previous
branding before running them; if one of them refuses, the previous branded
files are written back, and the refused apply leaves the tree as it found it.

G7 counts occurrences, not lines: an `allow_residue` row gives the number of
times a colour appears in the committed file, counted by the same hex rule as
G5, and a finding says how many times the colour or the name appears. The
name is matched in any case, like the colours: `cosmoslice.example` or
`COSMOSLICE_DIR` counts as the name. Every git call the engine reads turns
colour off, prints paths relative to the root whatever `grep.fullName` says,
and ignores the user's pager, so a `color.ui=always` setting changes nothing.
It also drops the variables that point git at another repository or index
(`GIT_DIR`, `GIT_INDEX_FILE`, `GIT_WORK_TREE` and the rest of git's own
`rev-parse --local-env-vars` list), so running it from a git hook changes
nothing either. Paths are relative to `--root`: a root below the top of its
repository is checked as itself.

When G7 cannot check, it says so at release level, never passing silently:
no `git` program, a root outside a git checkout, a root under which the index
tracks nothing (a source archive unpacked, untracked or ignored, inside
another repository), or a git call that fails (a broken config, a workspace
git refuses as owned by another user). A development build warns; a release
build is refused.

### Release level

A build is at release level, first rule that matches:

1. `COSMYX_BRAND_REF` (a full ref such as `refs/tags/v1`): release for a
   `release/*` branch or a tag, development otherwise. For local runs and
   tests.
2. A pull request: development, whatever branch it targets.
3. `GITHUB_REF`: release for a `release/*` branch or a tag, development
   otherwise (a local run without it is development).

`COSMYX_BRAND_REF` is read with its surrounding spaces stripped, and a blank
value counts as unset: it never hides `GITHUB_REF`. The engine has no mode of
its own (decision 0238).

Line endings never matter. A Windows checkout (`core.autocrlf`, the default on
the runners) has CRLF text files: every match and count is made on LF text, a
patched file is written back with its own line ending (never a mix), and the
table checks compare LF content, so a tree brands and checks the same on every
OS.

## Local use

- `just brand-apply` brands your checkout; `just brand-revert` restores every
  file byte for byte (the backups live in `build/cosmyx/branding-state/`).
  Running `brand-apply` twice is the same as once. A state file
  (`build/cosmyx/branding-state/state.json`) that is not the shape the
  engine writes stops `apply`, `revert` and `check` with exit code 2 and a
  message naming it: check the branded files out again from git, then delete
  `build/cosmyx/branding-state/`.
- `just brand-sync` refuses a branded tree: revert first.
- `just brand-table` rewrites the review tables alone.
- The last run's report is `build/cosmyx/branding-report.json`.
- `COSMYX_BRAND_REF=refs/heads/release/x just brand-check` shows what a
  release build would refuse.
