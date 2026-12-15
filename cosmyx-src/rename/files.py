"""Text files read as LF and written back with their own line ending.

A Windows checkout (core.autocrlf) holds CRLF files; the rename matches on LF
text and writes a changed file back with the line ending it had, so it gives
the same result on every OS.
"""

from __future__ import annotations

from pathlib import Path


class RenameError(Exception):
    """A table or an input file the rename cannot use."""


def line_ending(data: bytes) -> str:
    """The dominant line ending of `data`: CRLF when most lines end with it."""
    crlf = data.count(b"\r\n")
    return "\r\n" if crlf > data.count(b"\n") - crlf else "\n"


def read(path: Path, errors: str = "strict") -> tuple[str, str]:
    """(LF text, line ending) of a file. A file that is not UTF-8 raises
    RenameError unless `errors` lets it through."""
    data = path.read_bytes()
    try:
        return data.replace(b"\r\n", b"\n").decode("utf-8", errors), line_ending(data)
    except UnicodeDecodeError as error:
        raise RenameError(f"{path}: not UTF-8: {error}") from error


def write(path: Path, text: str, eol: str, errors: str = "strict") -> None:
    """Write LF `text` with `eol` throughout."""
    data = text.encode("utf-8", errors)
    path.write_bytes(data if eol == "\n" else data.replace(b"\n", eol.encode("ascii")))
