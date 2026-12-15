# Profiles changelog

What the `profiles/add-cosmyx-vendor` branch brings to the printer profiles,
newest first. One dated entry per change, in plain words.

## 2026-12-15

- CosmoSlice ships the Cosmyx vendor bundle 02.00.00.07: the eight Cosmyx
  printers (Nova, Nova can-out, Nova Haute Temperature, Nova Double Tete,
  Nova Metal Ceramique, SuperNova, SuperNova Double Tete and SuperNova Double
  Tete Metal Ceramique), with their processes and filaments.
- Each printer preselects only the Cosmyx filaments its nozzles can use, and
  the bundle installs without asking.
- The bundle's test lives in `cosmyx-src/profiles/`.
