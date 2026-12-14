# Changelog

Changes made in the Cosmyx fork of OrcaSlicer. Upstream changes are not listed
here; see the upstream release notes.

## Rules

- Every change records one line here, in its own branch, in the same pull
  request. A branch without its line is not finished.
- Newest first: periods are months (`## YYYY-MM`), the current one at the top.
  Open a new period when the first change of a month lands.
- Inside a period, lines are grouped by area, always in this order:
  `repo` (tooling, layout, docs), `libslic3r` (slicing core), `GUI`,
  `i18n` (translations), `CI-release` (workflows, signing, releases),
  `profiles` (vendor printer, process and filament presets).
- Each line says what changed for someone reading the history, not how. It
  ends with the pull request link and the decisions it implements
  (`wiki/decisions/NNNN-slug.md`).
- Breaking changes, removals and migrations start with **Breaking:**,
  **Removed:** or **Migration:** and say what the reader has to do.
- Slot markers (`<!-- cosmyx-slot: Tn -->`) reserve a place for each planned
  task, so parallel branches never edit the same lines. A task inserts its line
  directly under its own marker and never removes or moves a marker.

## 2026-12

### GUI

- The setup guide's first page shows the CosmoSlice logo instead of the Orca
  one, and the About dialog banner shows the CosmoSlice wordmark instead of a
  black box: the vendored SVGs no longer use clip paths, which the in-app SVG
  renderer drew as solid black.
### CI-release

- No workflow of the release branch starts by itself any more: pushes, pull
  requests, schedules, issues and releases no longer trigger "Build all", the
  old upstream sync or the upstream bots, so the branch can be made the default
  branch while "Cosmyx build" is dispatched on it. Builds start only from
  "Cosmyx build", "Build all" or another manual run; the checks that follow a
  build still run after it.
- The Cosmyx prepare step uses the runner's own Python 3.9+ on self-hosted
  runners, so macOS builds on the self-hosted Mac no longer fail installing
  Python 3.12 (that install needs sudo and a `/Users/runner` folder).
### profiles

- The Cosmyx bundle now installs itself without asking (`force_update`): a
  user who already has an older Cosmyx bundle gets this one at the next start,
  with a notification, so every printer has its own model id and its full
  filament preselection. Cosmyx bundle 02.00.00.07.
- In the setup guide, every Cosmyx printer preselects all the Cosmyx
  filaments its nozzles can use, and only those: the three Cosmyx ABS
  filaments on every printer, Cosmyx ULTEM on the Nova Haute Temperature and
  Zetamix Zirconia on the Metal Ceramique printers were missing. Cosmyx
  bundle 02.00.00.06.
- The TENET PP-CF15 filament is removed from the Cosmyx bundle and from the
  default materials of every Cosmyx printer; user presets based on it keep
  their settings but lose their parent. TECTONIC PP-CF15 cools at 30%
  instead of 70% (fan and overhang fan), and ENKY TPU 95A prints with a
  flow ratio of 1.05. Cosmyx bundle 02.00.00.05.
- Each Cosmyx printer model has its own model id (CX-NOVA, CX-SUPERNOVA-DT…)
  instead of reused Bambu Lab ids: the sidebar showed the previous printer's
  picture after switching between Nova and SuperNova Double Tete, and Nova
  and SuperNova were treated as Bambu Lab X1 printers. Cosmyx bundle
  02.00.00.04.
- The Cosmyx PLN and TECTONIC CPE JAUNE and ROUGE filaments carry the ids
  OrcaSlicer derives from their current name and type again, so the bundle
  passes the OrcaSlicer profile check. Cosmyx bundle 02.00.00.03.
- **Removed:** the "0.20mm Cosmyx Support W" process presets (Cosmyx Nova
  and Metal and Ceramics). User presets based on them keep their settings but
  lose their parent; pick another Cosmyx process for them. Cosmyx bundle
  02.00.00.02.
- The Cosmyx Nova bed texture shows its markings in white, as drawn, instead
  of black: its colours are set on each shape rather than in CSS, which the
  in-app SVG renderer ignores. Cosmyx bundle 02.00.00.01.

## 2026-11

### repo

<!-- cosmyx-slot: T0 -->
- Add the Cosmyx foundation: the libslic3r and GUI Cosmyx modules with their
  one-line upstream hooks, the cosmyx_tests suite (built and run by every
  test leg, the flatpak one included, whose test asset keeps the
  `resources/cosmyx` and `resources/info` folders the suite reads, checked
  in whichever workflow file the upstream base keeps that job), this
  changelog, the decision register under `wiki/decisions/`, the justfile and
  the Cosmyx checks workflow. Pull request: https://github.com/Cosmyx/OrcaSlicer/pull/86. Decisions: 0001, 0002, 0003, 0004, 0005.

<!-- cosmyx-slot: T17 -->
- **Breaking:** user data now lives under a `Cosmyx` folder on every OS
  (`%APPDATA%\Cosmyx\OrcaSlicer`, `~/Library/Application Support/Cosmyx/OrcaSlicer`,
  `~/.config/Cosmyx/OrcaSlicer`), apart from upstream OrcaSlicer. Nothing is
  migrated, not even upstream's legacy Flatpak data: presets, login and plugins
  from the old folder must be set up again (Cosmyx builds that already used `Cosmyx\OrcaSlicer` on Windows and macOS keep
  theirs). The Windows installer installs to `Program Files\Cosmyx\CosmoSlice`
  under the uninstall key `Cosmyx CosmoSlice`, side by side with upstream
  OrcaSlicer, and removes an earlier Cosmyx install only when its key and
  publisher identify it as Cosmyx. Pull request: pending. Decisions: 0180,
  0181, 0182, 0183, 0184.

<!-- cosmyx-slot: T20 -->
- A branding image table changed on two branches is now merged row by row
  (schema 2 `dest`/`src` rows): the rows of both sides are kept, a Cosmyx
  replacement winning over a kept OrcaSlicer image; two different
  replacements for one image, or a table still in the old status format,
  stop the run. The integration no longer reads the removed row statuses.
  Pull request: https://github.com/Cosmyx/OrcaSlicer/pull/115. Decisions: 0215, 0238.
- `just cosmo-integrate` and `just cosmo-rebase-check` take `--bundle N` to
  build one Cosmyx bundle: every branch of the integration list now has a
  `bundle` (8 for the bundle-7 features rebased on OrcaSlicer 2.5.2, the
  integration and build tooling and the base branding, 9 for the new features), and only the
  branches of bundle N or earlier are kept; without the option every branch
  is kept as before. A branch whose parent is in a later bundle is refused.
  A branch may list several parents (`parents`), each checked the same way.
  Pull request: https://github.com/Cosmyx/OrcaSlicer/pull/115. Decisions: 0226.
- Add `just cosmo-integrate [BASE]`, which rebuilds a throwaway integration
  branch (`ci/cosmyx-integration` on DEV, `integration/<BASE>` on any other
  base, so both coexist) from every Cosmyx pull request branch (on a base
  other than DEV, each branch's own commits are first replayed onto it as
  `rebase/<BASE>/<branch>`, so DEV's newer commits are not dragged in) and
  resolves the known conflicts (changelog slots, slot lists, branding tables,
  recorded resolutions) inside the merge commits, stopping on any other one,
  and `just cosmo-rebase-check TAG`, a dry run that replays every branch onto
  an upstream tag and prints a conflict table. `--push --build` builds the
  integration through a never-merged draft pull request into
  `cosmyx-ci/<BASE>`, a branch pushed at the base commit, which the Cosmyx
  dev build workflow builds; `--os LIST` picks its OSes through the pull
  request's `build:*` labels. On a base other than DEV, a resolution that
  copies a replayed commit's whole file is refused (`--allow-whole-copy PATH`
  accepts one), and upstream files changed by more than `--drift-threshold`
  lines are listed in a drift warning (`--strict-drift` stops the run). The
  branch list and
  order live in `scripts/cosmyx/integrate/branches.json`. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/115.
  Decisions: 0215.

<!-- cosmyx-slot: T27 -->
- Add the versioned changelogs under `cosmyx-src/changelog/`: `ORCASLICER.md`
  lists the OrcaSlicer changes from 2.0.0 to 2.5.2, the base Cosmyx
  bundle 8 is rebased on, and `COSMYX.md` lists the content of each Cosmyx
  bundle: commits for bundles 1 to 7, then features for bundle 8 (the bundle 7
  content on OrcaSlicer 2.5.2, plus the CosmoSlice name, application logos and
  install paths, and the integration and build tooling) and bundle 9 (the new
  features). Pull request: https://github.com/Cosmyx/OrcaSlicer/pull/124. Decision: 0226.

### libslic3r

<!-- cosmyx-slot: T1 -->

<!-- cosmyx-slot: T2 -->
- Add the CHT nozzle type (HRC 65) to the printer nozzle type choices,
  next to the upstream types, tungsten carbide included. Pull request: pending.
  Decisions: 0020, 0021, 0022.

<!-- cosmyx-slot: T3 -->
- Add a per-filament ironing temperature (Filament > Print temperature): the
  nozzle switches to it while ironing and goes back to the print temperature
  afterwards, including for a tool left after ironing on multi-tool printers.
  0, the default, changes nothing. Values outside 0 to 500 are refused when
  the configuration is checked before slicing, like any other out of range
  setting. Pull request: pending. Decisions: 0030, 0031, 0032, 0033, 0034,
  0035, 0036.

<!-- cosmyx-slot: T4 -->
- Fix the order of a tool change and its fan commands: the new tool's part
  cooling fan speed, and the fan resume that follows a change G-code, are now
  written after its `Tn`, so printers with one fan per tool drive the right
  fan. Pull request: #91. Decisions: 0040.

### GUI

<!-- cosmyx-slot: T5 -->
- Add the "Cosmyx 3D Models" menu to the empty-space and plate context menus:
  Dual Head calibration models (Calage 1, 2 and 3 SNDT, Cube Bicolore), Single
  Head ones (Calage 1 Nova, Cosmyx Cube) and handy models (belt tension
  control, spool holder). Calage 1 offers 0 degree infill directions; Calage 3
  offers its base settings and adds its modifier boxes to the loaded objects
  only. The menu icon uses the grey and violet of its sibling menu icons.
  The menu is shown only while the selected printer is a Cosmyx machine: it
  disappears when another printer is selected and comes back right after "Add
  Handy models" when a Cosmyx printer is selected again. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/129. Decisions: 0050, 0051, 0052,
  0053, 0054, 0055, 0223.

<!-- cosmyx-slot: T6 -->
- Show the version as `<OrcaSlicer version>-<Cosmyx patch>` (for example
  `2.6.0-8`, or `2.6.0-dev-8` on a development base; the patch starts at 8)
  in the About dialog, the splash screen, the network test and the
  troubleshoot dialogs, and name CI builds and artifacts
  `<that version>_<short commit hash>`. Pull request: pending.
  Decisions: 0060, 0061, 0062, 0063, 0064.

<!-- cosmyx-slot: T7 -->
- Stealth mode is always on: no cloud login, profile sync or online vendor
  update, whatever the Preferences or the login dialog say, and the setup
  guide finishes without the stealth mode and network plugin pages. Pull
  request: pending. Decisions: 0070, 0071, 0072, 0073.

<!-- cosmyx-slot: T11b -->
- Ship the CosmoSlice application icon, About dialog logos and splash
  screen in Cosmyx builds: 11 files vendored from CosmoSlice (window,
  taskbar and Linux desktop icons, About banner, splash) and 6 rasters
  derived from the CosmoSlice SVG master by `just brand-derive` in a pinned
  resvg image (multi-size Windows icon, macOS app icon, MSIX tiles). The
  other logos (file-type icons, bed texture, web and dialog logos) keep the
  Orca files for now. Pull request: #101. Decisions: 0124, 0125, 0126.

<!-- cosmyx-slot: T11c -->

<!-- cosmyx-slot: T11d -->

<!-- cosmyx-slot: T11e -->
- Name the application CosmoSlice in every build: window titles, About,
  installers, Start menu and desktop shortcuts, menus, the Flatpak software
  centre name and description, hints, the setup guide, and 144 interface
  texts with their translations in every language (never marked fuzzy).
  The cloud service reads Cosmyx Cloud wherever the interface names it
  (menus, dialogs, tooltips, notifications, the homepage, the setup guide
  and the plugin and preset-export pages), translations included.
  Every package is named CosmoSlice too: the Windows executable
  (CosmoSlice.exe, command alias cosmoslice.exe in the MSIX), the installer,
  portable, MSIX, DMG (volume CosmoSlice), CosmoSlice.app, AppImage and
  Flatpak files, the AppImage launcher, and every CI artifact
  (`CosmoSlice_...`); the profile validator is no longer exported. The app
  key and data folder, OrcaSlicer.conf, the bundle id, the Linux binary
  orca-slicer and the Flatpak id stay OrcaSlicer, and G-code still says
  "generated by OrcaSlicer" so every tool keeps reading it.
  Names written with a grammatical suffix in inflected languages (Czech,
  Hungarian, Basque, Swedish) are renamed from a per-language table written
  by speakers (including the words next to the name that change with it,
  such as the Hungarian article), and reported until their row exists;
  "ORCA SLICER" is renamed
  whole; texts naming the config file or the Windows data folder keep
  pointing at their real OrcaSlicer names, and texts naming the .app or the
  AppImage follow their CosmoSlice names. A guard fails the build if the
  AppImage launcher name and the file made from it disagree, or if the
  rename changes a packaging name the build scripts rely on.
  The renamed CosmoSlice.app is sealed (ad hoc when the build is unsigned)
  and verified before it goes into the DMG, so macOS no longer reports it
  as damaged; a bundle that does not verify fails the build.
  Exception texts that upstream tests assert (the plugin host's "OrcaSlicer
  application is not initialized") are kept, and a test fails if the rename
  ever rewrites a text an upstream test asserts.
  The Python plugin API help for request_permissions() is renamed by a patch
  on its first line only, so it is renamed on every upstream base whatever
  the wording of the rest.
  Rename, allowlist and inflection rows whose text the tree does not have
  at all (an older upstream base) are skipped and reported as info on every
  build, like the other stale branding rows. On an older base the
  package-name wiring tests skip hook anchors that base lacks and find the
  Flatpak hook in build_all.yml where there is no build_flatpak.yml.
  A guard reports any new upstream text naming OrcaSlicer; recipe
  `just brand-name-candidates` proposes the rows. The cloud web pane and
  the plugin hub fall back to CosmoCloud (orca-cloud.cosmyx3d.fr) instead of
  cloud.orcaslicer.com. Pull request: pending.
  Decisions: 0132, 0133, 0134, 0135, 0201, 0210, 0211, 0212.
- Keep the cloud session in its own system keychain entry (CosmoSlice/Auth)
  instead of OrcaSlicer's: macOS no longer asks to read OrcaSlicer's entry,
  and an OrcaSlicer installed on the same machine keeps its own session.
  **Migration:** a user signed in to the cloud signs in once more after the
  update. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/137. Decisions: 0241.

<!-- cosmyx-slot: T11f -->

<!-- cosmyx-slot: T28 -->
- The GUI now knows whether the selected printer is a Cosmyx machine: its
  preset, or the system preset it inherits from, belongs to the Cosmyx
  printer bundle (vendor id `Cosmyx`). A custom printer with no system parent
  is not one. Cosmyx-only features use this flag and follow it each time the
  printer changes, the first preset load at startup included. Nothing visible
  changes by itself. Pull request: https://github.com/Cosmyx/OrcaSlicer/pull/125.
  Decision: 0222.

<!-- cosmyx-slot: T33 -->
- On a Cosmyx printer with no connection set up, the Device tab shows the
  Cosmyx setup animation instead of Orca's. The page keeps Orca's text and
  translations; every other printer keeps Orca's page unchanged. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/133. Decision: 0228.

<!-- cosmyx-slot: T34 -->
- The cloud login is not offered yet: the Login buttons and every feature
  that asks for a cloud login now show a "feature in development" message
  instead of the login dialog. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/134. Decisions: 0229.
- The home page Cloud entry no longer opens the OrcaCloud sign-in page: it
  shows the same "feature in development" message, and the login side panel
  of the home page stays hidden whatever the preference says. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/134. Decisions: 0240.

<!-- cosmyx-slot: T26 -->
- The update check (at startup and from Help > Check for Updates) now looks
  for releases of the Cosmyx fork on GitHub instead of OrcaSlicer's, and only
  ever offers a published release (never a draft, pre-release, dev or nightly
  build), tagged `v<OrcaSlicer base>.<Cosmyx patch>` (for example `v2.5.2.8`)
  and shown as `2.5.2-8`. It never goes online in Stealth mode: the menu
  command then says so. The "Check for stable updates only" box is gone from
  the update popup. "Publish to draft release" now publishes the CosmoSlice
  files of a Build all run, refuses a tag outside that convention or a build
  of another version, and creates the draft on the run's commit when it is
  missing (the `RELEASE_PUBLISHER` repository variable must name who may run
  it). The Stealth mode message is translated into French and
  machine-translated for review into the 20 other offered UI languages.
  Pull request: https://github.com/Cosmyx/OrcaSlicer/pull/122.
  Decision: 0221.

<!-- cosmyx-slot: T37 -->
- The setup guide lists the Cosmyx machines first, before Custom and the
  other vendors, in the first-run wizard and in the add or remove printers
  dialog. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/138. Decisions: 0242.

### i18n

<!-- cosmyx-slot: T8 -->
- Fill the Cosmyx catalogues in all 22 OrcaSlicer languages (CHT nozzle,
  ironing temperature, Cosmyx models), using each language's OrcaSlicer terms
  for shared words. Pull request: pending.
- Translate the Cosmyx strings: per-feature catalogues under
  `localization/cosmyx/` (cht-nozzle, ironing-temperature, models) for every
  OrcaSlicer language, seeded from the previous Cosmyx branch, grafted into
  the OrcaSlicer catalogues by every desktop build, Flatpak included (its
  job hooked in whichever workflow file the upstream base keeps it, its
  container workspace trusted for git), without marking the build "-dirty"
  (the edited files are hidden from git diff).
  Recipes `just i18n-extract`, `i18n-seed`, `i18n-graft`, `i18n-ungraft`,
  `worktree-hidden`. The graft accepts UTF-8 catalogues only, reads strings
  holding Unicode line separators, and never glues an entry to a catalogue
  without a final newline. A script test fails when the catalogues are out of
  date with the sources, and `just i18n-coverage` lists the missing
  translations (a gate with `COSMYX_I18N_STRICT=1`). Pull request: pending. Decisions: 0080, 0081, 0082
  (superseded), 0083, 0084, 0085, 0086, 0087, 0088.

### CI-release

<!-- cosmyx-slot: T9 -->
- Sign the Windows build of release builds ("Build all" on a `release/*`
  branch or a `v*` tag, as "Cosmyx build" in RELEASE mode starts it) with
  Azure Artifact Signing: the app, the installer's payload, the uninstaller
  and the installer are signed and timestamped, then checked; a signed build
  that wrote no installer (`OrcaSlicer_` or `CosmoSlice_` prefix) fails. Every
  other build (DEV, MIXED, feature branches, the Cosmyx dev build, pull
  requests) stays unsigned by design to fit the monthly signing quota (about
  190 signatures per release build). Uses the repository's existing `AZURE_*`
  signing secrets and is off without them. **Migration:** the OIDC subject is
  now per workflow: add the Entra federated credential
  `repository_owner_id:94719957:repository_id:677761253:workflow:Build all`,
  see `wiki/cosmyx/windows-signing.md`. **Removed:** `COSMYX_SIGN_ALL_REFS`.
  Pull request: https://github.com/Cosmyx/OrcaSlicer/pull/96. Decisions: 0090,
  0092, 0094, 0095, 0097, 0098, 0099, 0232.

<!-- cosmyx-slot: T10 -->
- Add the scheduled upstream sync: every two hours `Orca-Upstream` mirrors
  upstream `main`, `MIXED` is rebuilt as `DEV` merged with it (a conflict fails
  the run and lists the files), `build_all` runs on `MIXED` when it moved, and
  the upstream bots are kept disabled by a scheduled workflow policy. Needs the
  `UPSTREAM_SYNC_TOKEN` secret. Pull request: https://github.com/Cosmyx/OrcaSlicer/pull/87. Cosmyx-owned
  `cosmyx-*.yml` workflows may be scheduled without a policy entry. Decisions:
  0100, 0101, 0102, 0103, 0104, 0105.

<!-- cosmyx-slot: T11a -->
- Apply the Cosmyx branding at build time from tables under
  `cosmyx-src/branding/`, with guards before and after, an exact revert, and a
  clean git tree. Image rows are `{"dest", "src"}` (the Cosmyx file `src`,
  any name, copied over `dest`) or `{"dest"}` (OrcaSlicer image kept); a row
  whose `dest` the tree lacks is skipped. Colour and product-name text rows
  share one format, `{"file", "old", "new", "count", "reason"?}`: a stale row
  is skipped. Skipped rows are info on every build; a new OrcaSlicer image
  without a row and a text row found with another count are warnings on
  development builds and refuse a release; every build report lists every
  finding. **Breaking:** the image tables move to schema 2 and text rows lose
  `find`/`replace`; tables in the older formats are refused until converted,
  and the strict/tolerant mode (`just brand-mode`, `--mode`,
  `COSMYX_BRAND_MODE`) is gone. Malformed tables, symlinks, case-only path
  differences and failing stages are refused and reverted with a report, and
  an interrupted revert can be resumed. Recipes `just brand-check`,
  `brand-apply`, `brand-revert`, `brand-sync`, `brand-table`; workflow in
  `wiki/cosmyx/branding.md`. Pull request: #99. Decisions: 0120, 0122, 0123,
  0238 (superseding 0121 and 0237).

<!-- cosmyx-slot: T13 -->
- Check every "Build all" and "Cosmyx dev build" run's artifacts on their own
  OS: Windows signatures
  and installer payload, macOS architectures and arm64 signatures, Linux ELF
  files with a smoke run and a slice, plus the build tag in the names and the
  shipped translations and models. Posts the commit status
  `cosmyx/artifact-checks`; Windows signatures are enforced on release builds
  ("Build all" on a `release/*` branch or a `v*` tag), and shown as an
  explicit "unsigned by design" skip on every other build (see
  `wiki/cosmyx/artifact-checks.md`). macOS signatures are checked on every
  build.
  **Removed:** the `COSMYX_SIGN_ALL_REFS` variable is no longer read. File names and tool output from a build
  cannot forge the summary or break junit.xml, and a damaged package or
  undecodable output is a failed check, not a crashed job. Artifacts named
  `OrcaSlicer_*` or `CosmoSlice_*` (with `orca-slicer.exe` or `CosmoSlice.exe`)
  are both accepted, and a build without the profile validator passes. Pull
  request: pending. Decisions: 0140, 0141, 0142, 0143, 0144, 0145, 0146, 0147, 0148,
  0149, 0234, 0235.

<!-- cosmyx-slot: T15 -->
- Sign every macOS build with the Cosmyx Developer ID certificate, on every
  branch and event (MIXED, same-repository pull requests and the per-arch DMGs
  of `cosmyx-dev-build` included; not pull requests from forks), notarise and staple
  the apps and the DMGs, and verify them before upload; each DMG keeps the
  name of the app it holds (`CosmoSlice_Mac_universal_<ver>.dmg` for
  `CosmoSlice.app`, `CosmoSlice_Mac_arm64_<ver>.dmg` for a development
  build). The artifact checks then
  enforce Developer ID, team, notarisation and stapling on every DMG,
  per-arch included, after every build. Uses
  the repository's existing Apple signing secrets and is off without them;
  the app-specific password never appears on a command line. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/105. Decisions: 0150, 0151, 0152, 0153, 0154, 0155, 0156, 0157, 0158,
  0159, 0233.
  pending. Decisions: 0150, 0151, 0152, 0153, 0154, 0155, 0156, 0157, 0158,
  0159.

<!-- cosmyx-slot: T16a -->
- Run the Windows x64 and macOS apps after every "Build all" run, as on Linux:
  `--help` and a slice of the shipped cube, judged on the G-code it writes. On
  Windows the app runs from a temporary copy with a pinned, hash-checked Mesa
  software OpenGL (mesa-dist-win 26.2.5, MIT, test-only, never shipped). The
  macOS run never executes a file outside the app bundle. The Windows run
  starts `CosmoSlice.exe`, or `orca-slicer.exe` for an unrenamed build, and
  fails naming both when neither is there. See
  `wiki/cosmyx/artifact-checks.md`. Pull request: pending. Decisions: 0160,
  0161.

<!-- cosmyx-slot: T19 -->
- **Removed:** the Flatpak build and its unit tests no longer run, on every
  build: the fork does not ship a Flatpak and the leg was often red. Setting
  the repository variable `COSMYX_FLATPAK` to `true` turns them back on.
  The switch sits on the Flatpak job in whichever workflow file the upstream
  base keeps it. Pull request: https://github.com/Cosmyx/OrcaSlicer/pull/113. Decisions: 0213.

<!-- cosmyx-slot: T22 -->
- A "Build all" or "Cosmyx dev build" run whose macOS jobs were cancelled because GitHub could not
  acquire a hosted runner now reruns its failed jobs by itself, after a
  15-minute wait and up to the fifth attempt. Runs cancelled by a user or by a
  newer push are left alone.
  Pull request: https://github.com/Cosmyx/OrcaSlicer/pull/116. Decisions: 0217.

<!-- cosmyx-slot: T23 -->
- Add the Cosmyx dev build: integration builds of any base (DEV or an older
  tag) compile only the OSes picked by the `build:linux`, `build:windows`,
  `build:macos-arm64` and `build:macos-x86_64` pull request labels (Linux,
  Windows and macOS arm64 when none is set) or by the manual run's
  checkboxes, run their unit tests, and ship a CosmoSlice DMG per built macOS
  arch, sealed and verified so macOS does not report the app as damaged,
  and signed, notarised and stapled with the Developer ID certificate on
  every run, MIXED included, when the run has the secrets (not for pull
  requests from forks; a tree without the signing action fails). Windows is
  not signed in a dev build. `build_all.yml` stays the release validation build. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/119. Decisions: 0218.

<!-- cosmyx-slot: T32 -->
- The large caches that "Build all" saves on MIXED (compiler and
  flatpak-builder caches, and anything of 256 MB or more) are now deleted
  while and after it runs, so they no longer evict the deps caches that the
  builds of DEV and of the pull requests need. MIXED builds compile cold.
  Pull request: https://github.com/Cosmyx/OrcaSlicer/pull/132. Decisions: 0227.

<!-- cosmyx-slot: T35 -->
- macOS jobs of "Build all" and "Cosmyx dev build" can run on a self-hosted
  Apple Silicon Mac: set the repository variable `COSMYX_MACOS_RUNNER` to
  `cosmyx-macos-arm64` to use it, delete it to go back to GitHub-hosted
  runners. Pull requests from forks always stay on hosted runners. On the Mac,
  `brew install` and the signing action's pf rule are skipped, and a job hook
  removes the signing keychains and disk images a cancelled job leaves and
  empties the job's workspace, so a sparse checkout cannot break the next job
  on the same Mac. The
  runner is installed by hand, isolated in its own account and volume, as
  `wiki/cosmyx/mac-runner.md` describes. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/135. Decisions: 0231.

<!-- cosmyx-slot: T36 -->
- Add the "Cosmyx build" workflow (`just cosmyx-build <branch> <DEV|RELEASE>`)
  with two modes on the branch picked in "Use workflow from". DEV starts
  "Build all" on it: macOS signed, Windows unsigned by design. RELEASE makes
  a release of the version already in the code: it refuses a development
  base or a version already tagged, checks the branding as the release build
  will (any branding error refuses it), writes the release notes from this
  changelog (the entries added since the previous release, breaking changes
  first)
  under `cosmyx-src/release-notes/`, commits them on a new branch
  `release/<version>_<YYYYMMDD>`, pushes it with the annotated tag
  `v<version>`, then builds that branch, which signs Windows and macOS.
  "Publish to draft release" puts those notes in the draft and accepts the
  annotated tag. `just release-plan` is a local dry run. Only the logins in
  `RELEASE_PUBLISHER` may make a release. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/136. Decision: 0236.

### profiles

<!-- cosmyx-slot: T30 -->
- Add the Cosmyx vendor bundle: the eight Cosmyx printer models (Nova,
  Nova can-out, Nova Haute Temperature, Nova Double Tete, Nova Metal
  Ceramique, SuperNova, SuperNova Double Tete and its Metal Ceramique
  version) with their processes and filaments, from the 2.3.1 standard line,
  as bundle version 02.00.00.00. **Removed:** the Cosmyx bed type; every
  printer now defaults to the Textured PEI Plate. Preset names are kept,
  so user presets made from the old Cosmyx pack still find their parents;
  setting and filament ids are new. Pull request:
  https://github.com/Cosmyx/OrcaSlicer/pull/126. Decision: 0224.
