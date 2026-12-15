# 0134. Literals and msgids are renamed together, never fuzzy

## Status

Accepted. Carries the decision of the same number from the archived
branding engine, reworded for the step list of decision 0267.

## Context

A translatable text names the product in its C++ literal and in its msgid in
the template and every catalogue. Renaming one without the other breaks the
translation lookup. Marking renamed entries fuzzy, as CosmoSlice once did,
hid their translations until a translator came back.

## Decision

- A `rename.json` row `{"old", "new"}` renames every C++ literal group
  (adjacent literals joined, decoded) and every hint whose value is `old`,
  and the msgid or msgid_plural `old` in the template and every
  `<lang>/*.po`. A row whose new msgid is already in a catalogue is skipped
  there and reported.
- In a `.po`, the product name in every translation of a renamed msgid
  becomes CosmoSlice, native spellings included (zh_CN and zh_TW 逆戟鲸/逆戟鯨,
  ko 오르카 and 오르카 슬라이서). Entries are never marked fuzzy and their flags
  stay. Untouched lines keep their bytes; a renamed string keeps its line
  layout when each line can be renamed on its own.
- The name is never replaced in URLs, file and path names, dotted ids,
  embedded source comment markers, identifiers the name runs into, before a
  combining mark, or in the names of upstream things (Orca Cube, Orca String
  Hell, Orca Tolerance Test, Orca YOLO, Orca Arena, Orca Palette, Orca Badge,
  OrcaSliced Combo, Orca Preset Bundle, Orca Filament Library). All capitals
  count as the name.
- The upstream cloud service's name (Orca Cloud, OrcaCloud) becomes "Cosmyx
  Cloud", never CosmoSlice, before the product name is looked at. A
  lowercase suffix glued to it stays; a word before it that depends on its
  first sound (an elision, the Hungarian article "az") needs an inflection
  row.
- Inflected languages glue a suffix to the name (cs "OrcaSliceru", fi
  "OrcaSlicerin", da and nb "OrcaSlicers"). The suffix depends on the new
  name, so it is never guessed: an `inflections.json` row
  `{"language", "old", "new"}`, written by a speaker of the language, gives
  the exact form or the phrase around the name and its new text. Rows match
  whole words, only in their catalogue's language, longest first. The
  Danish, Finnish and Norwegian rows carry the CosmoSlice forms of the
  catalogues Orca does not ship.

## Consequences

- Translations stay visible after the rename, in every catalogue, including
  the ones added later.
- An inflected form without its row stays and is reported (decision 0135).
- Removing it means deleting `rename.json` and `inflections.json`; the patch
  rows alone leave most texts saying OrcaSlicer.
