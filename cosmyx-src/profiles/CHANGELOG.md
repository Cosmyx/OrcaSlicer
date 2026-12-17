# Profiles changelog

Feature `profiles`, pull request [#149](https://github.com/Cosmyx/OrcaSlicer/pull/149).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
The version is the one of the Cosmyx vendor bundle, written as in `resources/profiles/Cosmyx.json`, newest first.

Versions 01.07.00.18 to 02.00.00.07 shipped with the earlier CosmoSlice releases, built on OrcaSlicer 2.3.1 and then
2.5.2: their commits are not on this branch. The V8 rebuild on OrcaSlicer 2.5.3 brought bundle 02.00.00.07 over as it
was, so its content is the sum of every version below.

## 02.00.00.08 - 2026-12-15 {#v02-00-00-08}

For CosmoSlice 2.5.3.8.

### Fixed {#v02-00-00-08-fixed}

- The carbon-fibre filaments (Cosmyx PA6-CF, ENKY PETG CF, TECTONIC PP-CF15) require a nozzle hardness of HRC 40
  instead of 90-91, so they no longer warn on the Cosmyx printers with a CHT nozzle. The Metal Ceramique printers
  keep their brass nozzle and still warn with them, as OrcaSlicer does for any brass nozzle. The bundle needs the CHT
  nozzle type (branch printer/add-cht-nozzle).

## 02.00.00.07 - 2026-12-14 {#v02-00-00-07}

For CosmoSlice 2.5.2.8.

On 2026-12-15 the V8 rebuild brought this version over to OrcaSlicer 2.5.3 unchanged: CosmoSlice ships the eight
Cosmyx printers (Nova, Nova can-out, Nova Haute Temperature, Nova Double Tete, Nova Metal Ceramique, SuperNova,
SuperNova Double Tete and SuperNova Double Tete Metal Ceramique), with their processes and filaments.

### New {#v02-00-00-07-new}

- The bundle installs without asking: OrcaSlicer updates an installed Cosmyx bundle at the next start and says so in
  a notification. User presets are kept.
- The bundle's test lives in `cosmyx-src/profiles/`.

## 02.00.00.06 - 2026-12-14 {#v02-00-00-06}

For CosmoSlice 2.5.2.8.

### Fixed {#v02-00-00-06-fixed}

- Each printer preselects exactly the Cosmyx filaments its nozzles can use. The setup guide used to leave out the
  three Cosmyx ABS filaments, Cosmyx ULTEM on the Nova Haute Temperature and Zetamix Zirconia on the two Metal
  Ceramique printers, which had to be ticked by hand.

## 02.00.00.05 - 2026-12-14 {#v02-00-00-05}

For CosmoSlice 2.5.2.8.

### Breaking {#v02-00-00-05-breaking}

- TENET PP-CF15 is no longer offered for the Cosmyx printers. A user preset based on it keeps its settings but loses
  its parent: pick another filament (TECTONIC PP-CF15 is the closest) in your projects and presets.

### Fixed {#v02-00-00-05-fixed}

- TECTONIC PP-CF15 printed with too much cooling: its fan, minimum fan and overhang fan speeds go from 70% to 30%.
- ENKY TPU 95A under-extruded: it prints at a flow ratio of 1.05.

## 02.00.00.04 - 2026-12-09 {#v02-00-00-04}

For CosmoSlice 2.5.2.8.

### Fixed {#v02-00-00-04-fixed}

- Each Cosmyx printer model has its own model id. The Nova and the SuperNova Double Tete shared one, and the Nova and
  the SuperNova reused the Bambu Lab X1 Carbon ids, so switching printers kept the first one's picture and the
  Cosmyx printers were treated as X1s. User presets keep working.

## 02.00.00.03 - 2026-12-08 {#v02-00-00-03}

For CosmoSlice 2.5.2.8.

### Fixed {#v02-00-00-03-fixed}

- Cosmyx PLN and the two TECTONIC CPE filaments get new filament ids that match their current name and type, so the
  OrcaSlicer profile check passes. User presets attach to them by name and are not affected.

## 02.00.00.02 - 2026-12-08 {#v02-00-00-02}

For CosmoSlice 2.5.2.8.

### Breaking {#v02-00-00-02-breaking}

- The "0.20mm Cosmyx Support W" processes (for the Cosmyx Nova and for Metal and Ceramics) are withdrawn. A user
  preset based on them keeps its settings but loses its parent: pick another process in your projects.

## 02.00.00.01 - 2026-12-07 {#v02-00-00-01}

For CosmoSlice 2.5.2.8.

The changes made on 2026-12-03 and 2026-12-06, while the bundle still read 02.00.00.00, shipped with this version
and are listed here.

### Breaking {#v02-00-00-01-breaking}

- FILKEMP PLN is renamed Cosmyx PLN, under the Cosmyx brand. Projects and presets that used FILKEMP PLN need Cosmyx
  PLN picked again.
- The TECTONIC CPE JAUNE and CPE ROUGE filaments are now of type CPE, without the colour (they were "CPE Jaune" and
  "CPE Rouge"). A user filament preset that set one of the old types needs its type set to CPE again.

### Fixed {#v02-00-00-01-fixed}

- Filament changes work on single and dual extruder printers: the single-head printers use a manual filament change,
  and no printer retracts on a tool change any more (retraction length on tool change set to 0).
- The bundle index and every printer's default filaments point at Cosmyx PLN, so the renamed filament loads.
- The Nova bed texture draws its markings in white again, instead of black.

## 02.00.00.00 - 2026-11-25 {#v02-00-00-00}

For CosmoSlice 2.5.2.8.

The bundle is rebuilt on OrcaSlicer 2.5.2 for CosmoSlice 2.5.2-8, from the presets of bundle 7.

### Breaking {#v02-00-00-00-breaking}

- The preset names are no longer translated: they show under their original names in every language. Look for your
  printers, processes and filaments under those names.
- The Cosmyx textured bed temperatures are gone: each filament carries the same values as the plate temperatures of
  OrcaSlicer, and every printer defaults to the Textured PEI Plate. Check the plate in projects made with an earlier
  bundle.

### New {#v02-00-00-00-new}

- The eight Cosmyx printers ship as a standard OrcaSlicer vendor bundle that passes the OrcaSlicer profile checks,
  with ids of their own instead of ids that collided with Bambu Lab's.

### Fixed {#v02-00-00-00-fixed}

- Every Cosmyx printer defaults to the Textured PEI Plate, set on the printers themselves where OrcaSlicer reads it.
- The invalid Z-hop type "slope" is replaced by "Slope Lift", and printer names that no longer existed are removed
  from the filament and process lists.

## 01.07.00.18 - 2025-10-29 {#v01-07-00-18}

This number never moved during bundles 1 to 7 of CosmoSlice on OrcaSlicer 2.3.1, from October 2025 to November 2026:
every change of those bundles shipped under it and is listed here, with the bundle it came with.

### Breaking {#v01-07-00-18-breaking}

- Bundle 3: Nanoe Zetamix Zycro is renamed Zetamix Zirconia. Projects and presets that used it need Zetamix Zirconia
  picked again.
- Bundle 4: CosmoSlice offers only the Cosmyx printers, the Custom printers and the OrcaSlicer filament library; the
  printers of the other brands are removed. To print on another brand's printer, set it up as a custom printer.
- Bundle 4: the Cosmyx textured bed type, with its own temperatures on every filament, replaces the generic plates;
  later in bundle 4 it gave way again to the plate types of OrcaSlicer, each filament carrying a temperature for every
  plate. Check the plate in projects made with an earlier bundle.
- Bundle 4: the 0.2 mm nozzle printers and their processes are renamed for a 0.25 mm nozzle (for example Cosmyx Nova
  0.25 nozzle). Projects and presets made for a 0.2 nozzle printer need the 0.25 nozzle printer and process picked
  again.

### New {#v01-07-00-18-new}

- Bundle 1: the Cosmyx vendor, with seven printers (Nova, Nova Haute Temperature, Nova Double Tete, Nova Metal
  Ceramique, SuperNova, SuperNova Double Tete and SuperNova Double Tete Metal Ceramique) for 0.2 to 0.8 mm nozzles,
  their covers and beds, their processes, and the Cosmyx, CAPIFIL, ENKY, FILKEMP, FORMFUTURA, KIMYA, TECTONIC, TENET
  and Zetamix filaments.
- Bundle 1: each printer has its nozzle type: CHT on the Nova, SuperNova and Double Tete printers, tungsten carbide
  on the Nova Haute Temperature and brass on the Metal Ceramique printers.
- Bundle 2: the dual-head printers (Nova Double Tete, SuperNova Double Tete and its Metal Ceramique version) count a
  tool change time of 6.6 seconds in the print time estimate.
- Bundle 3: the preset names are translated, first in French, German and English, then in every language of
  CosmoSlice.
- Bundle 4: the Nova can-out printer, for 0.2 to 0.8 mm nozzles, with its cover, and every Cosmyx process and
  filament available on it.
- Bundle 4: the filaments that need a hardened nozzle say so: Cosmyx PA6-CF, TECTONIC PP-CF15 and TENET PP-CF15
  require HRC 91, ENKY PETG CF HRC 90.
- Bundle 4: every printer lifts the nozzle by 0.4 mm (slope lift) when it retracts, between 1 and 600 mm high.
- Bundle 4: a 0.20mm Standard @Cosmyx Common process for every 0.4 mm nozzle printer, and the default process of
  every printer.
- Bundle 4: the filaments are open to every Cosmyx printer, and every printer preselects them all.

### Fixed {#v01-07-00-18-fixed}

- Bundle 1: the SuperNova Double Tete printers have a printable height of 600 mm.
- Bundle 1: travel moves run at 350 mm/s with an acceleration of 6000 mm/s², instead of 400 to 500 mm/s.
- Bundle 2: the CAPIFIL PLA filaments (white, blue, black) print 5 °C hotter: 215 °C, 220 °C on the first layer.
- Bundle 4: FILKEMP PLN is of type PLN.
- Bundle 4: TECTONIC PP-CF15 prints at 290 °C instead of 275 °C.
- Bundle 4: Cosmyx ABS gets its missing ABS base settings (temperatures, cooling, volumetric speed), and the
  Zetamix, PETG and ASA filaments lose leftover plate temperatures.
- Bundle 4: missing preset name translations are added.
- Bundle 4: the PLA and other standard filaments are retuned (retraction speeds, automatic
  Z-hop, layer cooling time).
- Bundle 7: the Nova can-out start G-code has each command on its own line, so the printer runs every one of them.
