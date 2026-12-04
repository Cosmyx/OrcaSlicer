# feat/cosmyx-logos (PR #101)

## Purpose

Ships the CosmoSlice logos in Cosmyx builds. The upstream files keep their OrcaSlicer names and stay untouched in git; the branding engine (PR #99) copies the vendored replacements over them at build time.

Bundle 8 ships only the application icon (window, taskbar, dock, executable, installer, Linux desktop and MSIX icons), the About logos and the splash screen (`7977095f91`): 17 rows of `logos.json` carry a `src` (36 rows in all, schema 2, engine `51c894b6ae` merged in `d991084d0d`):

- `resources/Icon.icns`; `resources/images/OrcaSlicer.{svg,png,ico}`, `OrcaSlicer-mac_256px.ico`, `OrcaSlicerTitle.ico`, `OrcaSlicer_{32px,128px,192px}.png`, `OrcaSlicer_about.svg`, `OrcaSlicer_about_dark.svg`, `splash_logo.svg`, `splash_logo_dark.svg`; `scripts/msix/assets/{Square150x150Logo,Square44x44Logo,Square44x44Logo.targetsize-44_altform-unplated,StoreLogo}.png`. Each `src` is `overlay/<dest>` (under `cosmyx-src/branding/`).
- Sources: vendored byte for byte from the CosmoSlice repository (commits `d317226e47`, `bab368d306`) or derived from the vendored SVG master `overlay/resources/images/OrcaSlicer.svg` by `just brand-derive` in a pinned resvg Docker image (ICO, ICNS, PNG sizes, MSIX tiles).
- The other logos (file-type icons, bed texture, web logos, Troubleshoot and unreferenced logos) are `{"dest"}` rows here: the build keeps the OrcaSlicer files. They move to `feat/cosmyx-logos-extra` (#130, bundle 9). Still to be provided by the user and never drawn by an agent: `OrcaSlicer_horizontal_light.svg`, `OrcaSlicer_horizontal_dark.svg` (SVG 214x80 viewBox, logo plus CosmoSlice wordmark), `resources/web/image/logo2.png` (PNG 339x406).

There is no validation step: a row with a `src` is applied by every build (decision 0238).

Decisions: 0124 (logos vendored from CosmoSlice), 0125 (rasters derived by a recipe), 0126 (pinned resvg image). Changelog slot T11b (area `GUI`).

## Parent and dependencies

- Parent: `ci/cosmyx-branding-engine` (PR #99), which needs `feat/cosmyx-translations` (#95) and #86. PR #101 targets `DEV` and shows the parents' commits until they merge.
- Depends on the engine's schema 2 image tables (`{dest, src}`), its image copy, `brand-sync` / `brand-table`, guards G3, G4 and G6, and the `import?` line for `branding-logos.just` in `branding.just`. Merges of the engine: `77a3ff1b77` (reduced engine), `d991084d0d` (dest/src engine `51c894b6ae`, tables converted).
- External source: the CosmoSlice repository (commits `d317226e47`, `bab368d306`, `03d998431f`; the files were copied with `git show <commit>:<path>`). Those commits are not in this repository, so the vendored bytes cannot be regenerated here, only re-copied from CosmoSlice.
- Docker with linux/amd64 containers for `brand-derive*` (resvg 0.48.1 built with `cargo install --locked` in a digest-pinned `rust:1.90-slim-bookworm`, copied into a digest-pinned `python:3.12-slim-bookworm`).
- Upstream files it depends on: the 37 upstream paths of the `logos` rows (list in `wiki/cosmyx/branding-assets/logos.md`): `resources/Icon.icns`; `resources/images/OrcaSlicer*` (`.svg`, `.png`, `.ico`, `.icns`, `_about(_dark).svg`, `_gradient*.svg`, `_gray.svg`, `_horizontal_{light,dark}.svg`, `_192px*.png`, `_154*`, `_128px`, `_32px`, `_64`), `OrcaSlicer-mac_128px.png`, `OrcaSlicer-mac_256px.ico`, `OrcaSlicerTitle.{ico,png}`, `splash_logo(_dark).svg`, `studio_logo.svg`, `stl.icns`, `gcode.icns`; `resources/profiles/Custom/orcaslicer_bed_texture.svg`; `resources/web/image/logo.png` and `logo2.png`; `scripts/msix/assets/{Square150x150Logo,Square44x44Logo,Square44x44Logo.targetsize-44_altform-unplated,StoreLogo}.png`. The `usage` column names the C++ call sites (MainFrame.cpp, AboutDialog.cpp, MsgDialog.cpp, ConfigWizard.cpp, GUI_App.cpp, TroubleshootDialog.cpp, `OrcaSlicer.rc.in`, `MacOSXBundleInfo.plist.in`, `AppxManifest.xml`, `src/CMakeLists.txt`): free text for the reviewer, but the dimensions and ICO layout must still match.

## Changes

| File | Kind | What it does |
|---|---|---|
| `cosmyx-src/branding/overlay/resources/...`, `overlay/scripts/msix/assets/*` | data (binary and SVG) | The 17 vendored or derived Cosmyx files, stored at `overlay/<dest>` (for example `overlay/resources/images/OrcaSlicer.svg`, `overlay/scripts/msix/assets/StoreLogo.png`). |
| `cosmyx-src/branding/manifest/logos.json` | data | Schema 2, 36 rows sorted by `dest`: 17 `{"dest", "src", "usage"}` rows, the others `{"dest", "usage"}` (OrcaSlicer image kept). `usage` names the C++ call sites (free text for the reviewer). |
| `scripts/cosmyx/branding/derive/derive.py`, `icns.py`, `ico.py`, `raster.py`, `__init__.py` | Cosmyx-owned tool | Port of the CosmoSlice `brand_assets` tool: `write`, `check`, `stable` modes; resvg render, minimal PNG codec, deterministic ICO writer (32-bit BMP entries below 256 px, PNG at 256 px, like upstream), ICNS writer, grayscale variant (ITU-R BT.601 luma in integer arithmetic, alpha kept). `--docker` builds the image (tag is a hash of the Dockerfile) and runs the script inside it as linux/amd64. |
| `scripts/cosmyx/branding/derive/derived-assets.toml` | Cosmyx-owned data | The derivation list: `[[derived]]` tables `{source, output, format (png/ico/icns), size (px or list), grayscale}`. Sizes are those of the upstream file each output replaces. |
| `scripts/cosmyx/branding/derive/Dockerfile` | Cosmyx-owned CI image | Pinned renderer (digests of the Rust and Python images, `resvg 0.48.1 --locked`). Needs no build context (`docker build -`). |
| `scripts/cosmyx/just/branding-logos.just` | Cosmyx-owned | Recipes `brand-derive`, `brand-derive-check`, `brand-derive-stable`. |
| `scripts/cosmyx/tests/test_branding_derive.py` | test | Fake-renderer unit tests of the manifest, the three modes, ICO/ICNS/PNG codecs, grayscale and the Docker command line (run on every OS without Docker). |
| `scripts/cosmyx/tests/test_branding_logos.py` | test | Committed overlay checks: the set of `src` rows is pinned (`7977095f91`); derived rows match the derivation list; no overlay file equals an Orca original; raster sizes match the manifest (exceptions: `OrcaSlicer_gradient_narrow.svg` and `studio_logo.svg`, square master, unreferenced upstream); ICO layout matches upstream; grayscale logo has no colour; every derived output equals a fresh render in the pinned image (skipped with the reason where linux/amd64 containers cannot run, and in the prepare action). |
| `wiki/cosmyx/branding-assets/logos.md`, `wiki/cosmyx/branding.md`, `wiki/decisions/0124-0126*.md` | docs | Regenerated review table, a `## Logos` section (sources, derive workflow, assets still to provide), three decisions. |
| `CHANGELOG.md` | docs | One line under slot T11b. |

No upstream file is edited in git.

## Rebase risk zones

- The logo files are stable upstream (`resources/images/OrcaSlicer*` and `scripts/msix/assets` barely change), and every `dest` of the 17 `src` rows exists on v2.5.1, v2.5.2 and `DEV`. A `dest` the base lacks is skipped (G3, info); never edit the row for it.
- Because the upstream originals are replaced, a redrawn or resized upstream logo is silently overwritten by the Cosmyx one: compare with `git diff <old>..<new> -- <dest>` and report a changed size or ICO layout to the user (it fails `test_ico_layout_matches_upstream` / `test_sizes_match_the_orca_file`).
- A renamed or new `OrcaSlicer_*` variant is a new OrcaSlicer image (G4: warning on development builds, error on release builds): `just brand-sync` adds a `{"dest"}` row for it; giving it a `src` is the user's choice.
- Rendering tooling: `Dockerfile` digests can disappear from registries; `derive` bytes depend on resvg 0.48.1. A fresh render where linux/amd64 containers cannot run is skipped, never failed (`6d5c93ebc8`).
- Conflicts with `feat/cosmyx-logos-extra` (#130, bundle 9) in `logos.json`: union of rows keyed by `dest`, a row with `src` wins (what `just cosmo-integrate` does).

## Intent to preserve

- The branded app shows the CosmoSlice application icon, About logos and splash where upstream shows the Orca ones, with the upstream file names, sizes and ICO/ICNS layouts, so no C++ or CMake change is needed.
- Vendored files are byte-identical copies from the cited CosmoSlice commit; derived files are only ever produced by `just brand-derive` from the master SVG, never edited by hand; assets are never drawn, generated, downloaded or approximated by an agent. Missing assets are requested from the user with exact file, format, size and use.
- The 17 `src` rows stay exactly as they are: a rebase never adds, removes or changes a `src`.
- If the master SVG or the derivation list changes, run `just brand-derive` (needs Docker) and commit the outputs with the tables.

## Verification

After the rebase, from the repository root:

- `just brand-check` (0 errors expected).
- `python3 scripts/cosmyx/branding/cli.py render --check` (review table in sync).
- `just brand-derive-check` (needs Docker, linux/amd64): fails if a committed derived file differs from a fresh render. `just brand-derive-stable` renders twice and compares.
- `just brand-apply`, inspect `build/cosmyx/branding-report.json` (17 logos replaced), then `just brand-revert`; `git status --short` must be empty afterwards.
- `PYTHONDONTWRITEBYTECODE=1 COSMYX_TEST_PROFILE=prepare python3 -m unittest discover -s scripts/cosmyx/tests -p 'test_branding_*.py' -t scripts/cosmyx/tests`, then `python3 scripts/cosmyx/run_script_tests.py`.
- Table sanity: `logos.json` is schema 2 with 17 rows carrying a `src`.
- `just decisions`.

## Known pitfalls

- `6d5c93ebc8` on the arm64 Linux build leg the fresh-render test built the pinned image and died with "exec format error"; it now skips with the daemon's reason and carries `skip_in_prepare`.
- `0601d2dcc0` the overlay test failed with a bare `CalledProcessError` (exit 128) in the Flatpak container (dubious ownership); it now reports git's message.
- ICO details: the upstream icon has 16/32/48/64/128/256 entries; `OrcaSlicer_154_title.png` is 184 px like upstream.
- `4fcac3b009` and the merge `77a3ff1b77` belong to older table formats; they replay as they are and only the tip format counts.
- The first build on a machine compiles resvg (several minutes under emulation on arm64).

## Shared files with other branches

- `cosmyx-src/branding/manifest/logos.json` and `wiki/cosmyx/branding-assets/logos.md`: created by the engine, given `src` here and in `feat/cosmyx-logos-extra`; merged as a union of rows keyed by `dest` (a row with `src` wins), then `brand-sync` / `brand-table`.
- `cosmyx-src/branding/overlay/`: shared tree with the bundle-9 branding branches; a file no row points at is simply unused.
- `wiki/cosmyx/branding.md`: this branch adds the `## Logos` section; colours adds `## Colours`; others add their own. Keep all sections on conflict.
- `wiki/decisions/`: 0124-0126 are this branch's numbers (engine 0120-0123, colours 0127-0130).
- `CHANGELOG.md`: slot T11b only.
- `scripts/cosmyx/just/branding-logos.just`: own file, loaded by the `import?` line in `branding.just`; no shared edit.
- `.github/workflows/cosmyx-checks.yml`: its Linux leg is where the fresh-render test runs; no edit here.
