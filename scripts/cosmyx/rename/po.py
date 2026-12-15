"""Rename msgids in a gettext catalogue, leaving every other line as it is.

A catalogue is read as blocks of lines separated by blank lines (the layout
msgmerge writes). In a block whose msgid (or msgid_plural) is an old text of
the rename table:

- the msgid becomes the new text;
- in a `.po`, the product name in every translation (msgstr, msgstr[n])
  becomes CosmoSlice, through `tokens.replace_tokens` with the catalogue's
  language and inflection rows;
- flags and comments stay: an entry is never marked fuzzy, so a renamed
  string keeps showing its translation.

A string keeps its line layout when renaming each of its lines gives the new
value; otherwise it is written again, wrapped the way gettext wraps. Obsolete
entries (`#~`) and the header are never touched.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .cpp import decode, encode
from .tokens import replace_tokens

WRAP_WIDTH = 79
_KEYWORD = re.compile(r'^(?P<kw>msgctxt|msgid_plural|msgid|msgstr(?:\[\d+\])?)[ \t]+"(?P<body>(?:[^"\\]|\\.)*)"[ \t]*$')
_CONTINUATION = re.compile(r'^"(?P<body>(?:[^"\\]|\\.)*)"[ \t]*$')


@dataclass
class Entry:
    """One block of a catalogue. `strings` maps a keyword to the indices of
    its lines in `lines` (keyword line first, then continuations)."""

    lines: list
    strings: dict = field(default_factory=dict)
    fuzzy: bool = False

    def value(self, keyword: str) -> str | None:
        if keyword not in self.strings:
            return None
        return decode("".join(_body(self.lines[index]) for index in self.strings[keyword]))

    def translations(self) -> list[str]:
        return [keyword for keyword in self.strings if keyword.startswith("msgstr")]


def _body(line: str) -> str:
    match = _KEYWORD.match(line) or _CONTINUATION.match(line)
    return match.group("body")


def parse_block(lines: list[str]) -> Entry:
    entry = Entry(lines)
    keyword = None
    for index, line in enumerate(lines):
        if line.startswith("#,") and "fuzzy" in (flag.strip() for flag in line[2:].split(",")):
            entry.fuzzy = True
        match = _KEYWORD.match(line)
        if match:
            keyword = match.group("kw")
            entry.strings[keyword] = [index]
        elif keyword is not None and _CONTINUATION.match(line):
            entry.strings[keyword].append(index)
        else:
            keyword = None
    return entry


def blocks(text: str) -> list[list[str]]:
    """The LF text as blocks of lines; blank lines are blocks of their own."""
    result: list[list[str]] = []
    for line in text.split("\n"):
        if not line.strip() or not result or not result[-1][-1].strip():
            result.append([line])
        else:
            result[-1].append(line)
    return result


def format_string(keyword: str, value: str) -> list[str]:
    """`keyword "value"` as gettext writes it: one line when it fits,
    otherwise an empty first string, lines split after each newline and
    wrapped after spaces."""
    escaped = encode(value)
    single = f'{keyword} "{escaped}"'
    inner_newline = "\\n" in (escaped[:-2] if escaped.endswith("\\n") else escaped)
    if len(single) <= WRAP_WIDTH and not inner_newline:
        return [single]
    lines = [f'{keyword} ""']
    for piece in re.split(r"(?<=\\n)", escaped):
        current = ""
        for token in re.split(r"(?<= )", piece):
            if current and len(current) + len(token) > WRAP_WIDTH - 2:
                lines.append(f'"{current}"')
                current = ""
            current += token
        if current:
            lines.append(f'"{current}"')
    return lines


def _rewrite(entry: Entry, keyword: str, new: str, rename_line) -> dict:
    """{line index: replacement lines} turning `keyword`'s string into `new`."""
    indices = entry.strings[keyword]
    edits = {}
    for index in indices:
        line = entry.lines[index]
        body = _body(line)
        edits[index] = [line.replace(f'"{body}"', f'"{rename_line(body)}"', 1)]
    if decode("".join(_body(edits[index][0]) for index in indices)) == new:
        return edits
    edits = {index: [] for index in indices}
    edits[indices[0]] = format_string(keyword, new)
    return edits


def rename(text: str, mapping: dict, language: str | None, inflections: dict | None = None):
    """(new LF text, entries renamed, skipped olds, [(msgstr, language)] of the
    renamed confirmed translations before the rename).

    `language` is None for the template. An old text whose new text is
    already a msgid of the catalogue is skipped (the rename would duplicate
    the message)."""
    parsed = [parse_block(lines) for lines in blocks(text)]
    present = {entry.value("msgid") for entry in parsed} | {entry.value("msgid_plural") for entry in parsed}
    skipped = sorted(old for old, new in mapping.items() if old in present and new in present)
    live = {old: new for old, new in mapping.items() if old not in skipped}
    renamed = 0
    translations = []
    out: list[str] = []
    for entry in parsed:
        edits: dict = {}
        hit = False
        for keyword in ("msgid", "msgid_plural"):
            value = entry.value(keyword)
            if value and value in live:
                edits.update(_rewrite(entry, keyword, live[value], replace_tokens))
                hit = True
        if hit and language is not None:
            for keyword in entry.translations():
                value = entry.value(keyword)
                if value and not entry.fuzzy:
                    translations.append(value)
                new = replace_tokens(value, language, inflections=inflections)
                if new != value:
                    edits.update(
                        _rewrite(entry, keyword, new, lambda body: replace_tokens(body, language, inflections=inflections))
                    )
        renamed += hit
        for index, line in enumerate(entry.lines):
            out += edits.get(index, [line])
    return "\n".join(out), renamed, skipped, translations
