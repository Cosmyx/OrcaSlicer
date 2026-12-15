"""The hints file: `resources/data/hints.ini`.

A hint text is a msgid too (the template extracts it), so a hint is renamed
together with its msgid in the catalogues.
"""

from __future__ import annotations

import re

from .tokens import replace_tokens

HINTS_FILE = "resources/data/hints.ini"

_SECTION = re.compile(r"^\s*\[(?P<name>[^\]]+)\]\s*$")
_TEXT = re.compile(r"^(?P<lead>\s*text\s*=\s*)(?P<value>.*?)(?P<trail>\s*)$")
_HINT_ESCAPES = {"n": "\n", '"': '"', "\\": "\\", "t": "\t"}
_HINT_ENCODE = {"\\": "\\\\", "\n": "\\n", '"': '\\"', "\t": "\\t"}


def decode_hint(raw: str) -> str:
    out = []
    i = 0
    while i < len(raw):
        if raw[i] == "\\" and i + 1 < len(raw) and raw[i + 1] in _HINT_ESCAPES:
            out.append(_HINT_ESCAPES[raw[i + 1]])
            i += 2
        else:
            out.append(raw[i])
            i += 1
    return "".join(out)


def encode_hint(value: str) -> str:
    return "".join(_HINT_ENCODE.get(char, char) for char in value)


def hint_lines(text: str) -> list[tuple[int, str, str]]:
    """(line index, section, raw value) of every `text = ...` line."""
    found = []
    section = ""
    for index, line in enumerate(text.split("\n")):
        header = _SECTION.match(line)
        if header:
            section = header.group("name")
            continue
        if line.lstrip().startswith(("#", ";")):
            continue
        match = _TEXT.match(line)
        if match and section:
            found.append((index, section, match.group("value")))
    return found


def rename_hints(text: str, mapping: dict) -> tuple[str, dict]:
    """`text` with every hint whose decoded value is a key of `mapping` renamed."""
    lines = text.split("\n")
    counts: dict = {}
    for index, _, raw in hint_lines(text):
        old = decode_hint(raw)
        new = mapping.get(old)
        if new is None:
            continue
        counts[old] = counts.get(old, 0) + 1
        body = replace_tokens(raw)
        if decode_hint(body) != new:
            body = encode_hint(new)
        match = _TEXT.match(lines[index])
        lines[index] = match.group("lead") + body + match.group("trail")
    return "\n".join(lines), counts
