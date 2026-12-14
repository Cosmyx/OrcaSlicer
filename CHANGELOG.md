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
  `resources/cosmyx` and `resources/info` folders the suite reads), this
  changelog, the decision register under `wiki/decisions/`, the justfile and
  the Cosmyx checks workflow. Pull request: https://github.com/Cosmyx/OrcaSlicer/pull/86. Decisions: 0001, 0002, 0003, 0004, 0005.

### libslic3r

<!-- cosmyx-slot: T1 -->

<!-- cosmyx-slot: T2 -->
- Add the CHT nozzle type (HRC 65) to the printer nozzle type choices,
  next to the upstream types, tungsten carbide included. Pull request: pending.
  Decisions: 0020, 0021, 0022.

<!-- cosmyx-slot: T3 -->

<!-- cosmyx-slot: T4 -->

### GUI

<!-- cosmyx-slot: T5 -->

<!-- cosmyx-slot: T6 -->

<!-- cosmyx-slot: T7 -->

<!-- cosmyx-slot: T11b -->

<!-- cosmyx-slot: T11c -->

<!-- cosmyx-slot: T11d -->

<!-- cosmyx-slot: T11e -->

<!-- cosmyx-slot: T11f -->

### i18n

<!-- cosmyx-slot: T8 -->

### CI-release

<!-- cosmyx-slot: T9 -->

<!-- cosmyx-slot: T10 -->

<!-- cosmyx-slot: T11a -->

<!-- cosmyx-slot: T13 -->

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
