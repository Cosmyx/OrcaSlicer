# Vendor first changelog

What the `app/list-cosmyx-machines-first` branch changes in the order of the
printer list of the setup guide, newest first. One dated entry per change, in
plain words.

## 2026-12-16

- The printer page of the setup guide, shown on first run and by the add or
  remove printers dialog, lists the Cosmyx machines first, then Custom, then
  the other vendors in alphabetical order. The vendor sidebar follows, since it
  is built from the list in page order.
- Done by one hand edit of `resources/web/guide/21/common.js` marked `Cosmyx`,
  right after upstream's Custom-first ordering. `test_vendor_first.py` pins the
  line and runs the ordering with node on a sample list. Removing it takes
  deleting that line and this folder.
