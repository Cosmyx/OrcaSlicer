# CosmoSlice changelog

One line per merge into DEV_V<n>, written by the integration, newest first.

## V8 (Orca 2.5.3)

- CI runs (Build all, draft release, upstream mirror) are reported to the Cosmyx n8n webhook again ([#147](https://github.com/Cosmyx/OrcaSlicer/pull/147))
- Show "feature in development" instead of the cloud login, and keep the login side panel hidden (temporary) ([#166](https://github.com/Cosmyx/OrcaSlicer/pull/166))
- Write the tool change before the new tool's fan command, so each tool gets its own fan speed ([#165](https://github.com/Cosmyx/OrcaSlicer/pull/165))
- Add a per-filament ironing temperature, used while that filament irons ([#164](https://github.com/Cosmyx/OrcaSlicer/pull/164))
- List the Cosmyx machines first in the setup guide, then Custom, then the other vendors ([#163](https://github.com/Cosmyx/OrcaSlicer/pull/163))
- Add the Cosmyx 3D Models menu to the right-click menus on Cosmyx printers, with the Cosmyx calibration and handy models ([#161](https://github.com/Cosmyx/OrcaSlicer/pull/161))
- Show the Cosmyx setup animation on the Device tab of a Cosmyx printer with no connection set up ([#160](https://github.com/Cosmyx/OrcaSlicer/pull/160))
- Know whether the selected printer is a Cosmyx machine, so Cosmyx-only features follow the printer ([#159](https://github.com/Cosmyx/OrcaSlicer/pull/159))
- Keep the cloud session in its own keychain entry; users already signed in sign in once more ([#153](https://github.com/Cosmyx/OrcaSlicer/pull/153))
- Show the CosmoSlice version like the release tag, 2.5.3.8, and check updates against it ([#158](https://github.com/Cosmyx/OrcaSlicer/pull/158))
- Check for updates on the Cosmyx releases ([#157](https://github.com/Cosmyx/OrcaSlicer/pull/157))
- Keep stealth mode always on and finish the setup guide without its stealth and network plugin pages ([#156](https://github.com/Cosmyx/OrcaSlicer/pull/156))
- Offer exactly the 22 CosmoSlice languages in Preferences ([#154](https://github.com/Cosmyx/OrcaSlicer/pull/154))
- Keep CosmoSlice's user data under a Cosmyx folder and install it apart from OrcaSlicer ([#153](https://github.com/Cosmyx/OrcaSlicer/pull/153))
- Name the CosmoSlice executable, installers and packages CosmoSlice ([#152](https://github.com/Cosmyx/OrcaSlicer/pull/152))
- Rename OrcaSlicer to CosmoSlice in the application and its translations ([#150](https://github.com/Cosmyx/OrcaSlicer/pull/150))
- Replace the OrcaSlicer logos by CosmoSlice's ([#151](https://github.com/Cosmyx/OrcaSlicer/pull/151))
- Add the Cosmyx printers, processes and filaments ([#149](https://github.com/Cosmyx/OrcaSlicer/pull/149))
- Add the CHT nozzle type the Cosmyx printers use ([#155](https://github.com/Cosmyx/OrcaSlicer/pull/155))
- Add Danish, Greek, British English, Finnish, Irish, Norwegian, Belgian Dutch, European Portuguese and Hong Kong Chinese, and write each feature's translations into the catalogues ([#148](https://github.com/Cosmyx/OrcaSlicer/pull/148))
- Run Cosmyx's build steps and signing on Orca's CI, and mirror OrcaSlicer main ([#147](https://github.com/Cosmyx/OrcaSlicer/pull/147))
