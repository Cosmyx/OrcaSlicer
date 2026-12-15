# Profiles changelog

What the `profiles/add-cosmyx-vendor` branch brings to the printer profiles,
newest first. One dated entry per change, in plain words.

## 2026-12-15

- Cosmyx vendor bundle 02.00.00.08: the carbon-fibre filaments (Cosmyx
  PA6-CF, ENKY PETG CF, TECTONIC PP-CF15) require a nozzle hardness of HRC 40
  instead of 90-91, so they no longer warn on the Cosmyx printers with a CHT
  nozzle. The Metal Ceramique printers keep their brass nozzle and still warn
  with them, as OrcaSlicer does for any brass nozzle. The bundle needs the CHT
  nozzle type (branch printer/add-cht-nozzle).
- CosmoSlice ships the Cosmyx vendor bundle 02.00.00.07: the eight Cosmyx
  printers (Nova, Nova can-out, Nova Haute Temperature, Nova Double Tete,
  Nova Metal Ceramique, SuperNova, SuperNova Double Tete and SuperNova Double
  Tete Metal Ceramique), with their processes and filaments.
- Each printer preselects only the Cosmyx filaments its nozzles can use, and
  the bundle installs without asking.
- The bundle's test lives in `cosmyx-src/profiles/`.
