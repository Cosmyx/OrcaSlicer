"""UTF-8 standard streams for the Cosmyx CI entry points.

Python writes to a pipe in the locale encoding: cp1252 on a Windows runner,
so a path or a message with a non-ASCII letter reaches the Actions log (or a
parent process decoding UTF-8) as invalid bytes. Every entry point calls
`use_utf8_stdio()` first, so its output is UTF-8 on every OS.
"""

from __future__ import annotations

import sys


def use_utf8_stdio() -> None:
    """Switch stdout and stderr to UTF-8; streams that cannot be switched
    (already replaced by a test, or closed) are left as they are."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None and not getattr(stream, "closed", False):
            reconfigure(encoding="utf-8", errors="backslashreplace")
