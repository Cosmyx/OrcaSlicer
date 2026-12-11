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

No row is ever dropped without a finding. The rows are sorted as above twice:
on the unbranded tree before anything is written, and again right before
they are applied, on the files as the earlier stages left them (the overlay
runs first, then the colour rows, then the product-name rows). A row is
known by its position in its table, never by its text, so two equal rows are
judged each on its own. Once a table is applied, its rows are reported as
the second sort found them, not the first: a row stale or of another count
both times is listed once, as above, even when another row of the table
reads the same finding (each row keeps its own, so `check` and `apply` list
as many), and a row an earlier stage made
applicable (its `old` is the text another row writes) is applied and keeps
no finding. A row found as
expected on the unbranded tree but no longer once an earlier stage wrote its
file (the overlay replaced it, another row changed its text) is a conflict
between the tables themselves, not an older OrcaSlicer base: it is not
applied and is at release level whether it is now absent or of another
count. A release-level error found at that point refuses the build, and the
tree is put back as apply found it, the previous branding included.

## Workflow

1. **Add or change a Cosmyx image.** Put the file anywhere under
   `cosmyx-src/branding/`, point the row of the OrcaSlicer file it replaces at
   it (`"src"`), then run `just brand-table` to rewrite the review tables.
   Commit the image, the table and the review table together.
2. **See it.** `just brand-apply`, build, look, then `just brand-revert`.
3. **Check.** `just brand-check` runs every guard, writes nothing and lists
   every finding. `COSMYX_BRAND_MODE=strict just brand-check` (or
   `COSMYX_BRAND_REF=refs/heads/release/x just brand-check`) checks as a
   release build.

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
| G7 | No CosmoSlice colour or name, in any case, is committed in an upstream-owned file (it reads the index, so build-time copies such as the translation catalogues are not refused): error. When it cannot check (see below): release level. | see left |
| G8 | Product-name text rows (stale: info; another count: release level), and the app key (data folder, registry key) unchanged after apply (error). | see left |

A failed check before apply writes nothing; a failure after apply puts every
file back. On a tree already branded, apply first runs G6 and G7, which read
only the tables and the git index, and refuses there without touching the
tree. The other checks need the unbranded tree, so apply reverts the previous
branding before running them; if one of them refuses, the previous branded
files are written back with the skip-worktree bits the CI hide step had set
on them, and the refused apply leaves the tree as it found it.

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

1. `COSMYX_BRAND_MODE=strict`: release. The Cosmyx CI sets it on every
   release-mode build, whatever ref it was dispatched from.
2. `COSMYX_BRAND_MODE` set to anything but `strict`, `tolerant` or empty: the
   engine stops with an error naming the value (exit 2), before `apply`
   writes anything.
3. `COSMYX_BRAND_REF` (a full ref such as `refs/tags/v1`): release for a
   `release/*` branch or a tag, development otherwise. For local runs and
   tests.
4. A pull request: development, whatever branch it targets.
5. `GITHUB_REF`: release for a `release/*` branch or a tag, development
   otherwise (a local run without it is development).

Both variables are read with their surrounding spaces stripped, and a blank
value counts as unset: a blank `COSMYX_BRAND_REF` never hides `GITHUB_REF`.
`tolerant` or unset changes nothing: rules 3 to 5 decide. The engine has no
mode of its own (decision 0238): `cli.py mode`, which the CI calls to choose
the mode it exports in a development-mode build, always prints `tolerant`
(decision 0263).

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
- `COSMYX_BRAND_MODE=strict just brand-check` shows what a release build
  would refuse.

## Dark mode

Dark mode is forced for everyone, on every system, and cannot be switched
off: there is no way back to the light theme, and the Windows Preferences
toggle has no effect (a decision of the dark-mode branch, not on this
branch). Replacements therefore only need to
look right on the dark background; the `_dark` variants of the logos are the
ones on screen.
