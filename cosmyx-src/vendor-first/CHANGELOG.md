# Vendor first changelog

Feature `vendor-first`, pull request [#163](https://github.com/Cosmyx/OrcaSlicer/pull/163).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: one hand edit of `resources/web/guide/21/common.js` marked `Cosmyx`, right after upstream's
Custom-first ordering. `test_vendor_first.py` pins the line and runs the ordering with node on a sample list.

To remove it: delete that line and this folder.

## 1.0.0 - 2026-12-16 {#v1-0-0}

For CosmoSlice 2.5.3.8.

### New {#v1-0-0-new}

- The printer page of the setup guide lists the Cosmyx machines first, then Custom, then the other vendors in
  alphabetical order. This holds on first run and in the add or remove printers dialog, and the vendor sidebar
  follows, since it is built from the list in page order.
