"""Static guard: every text read, write and subprocess decoding in the Cosmyx CI
scripts names UTF-8, and every entry point writes UTF-8 to its standard streams.

Without an explicit encoding Python uses the locale one, cp1252 on a Windows
runner: a non-ASCII byte then breaks a read or a parent decoding the output.
"""

from __future__ import annotations

import ast
import io
import sys
import unittest
from pathlib import Path

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

from utf8_stdio import use_utf8_stdio  # noqa: E402

SUBPROCESS_CALLS = {"run", "check_output", "check_call", "call", "Popen"}
PATH_TEXT_CALLS = {"read_text", "write_text"}


def _keyword(call: ast.Call, name: str) -> ast.keyword | None:
    return next((k for k in call.keywords if k.arg == name), None)


def _name(func: ast.expr) -> str | None:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _is_binary_mode(call: ast.Call, position: int) -> bool:
    mode_kw = _keyword(call, "mode")
    mode = call.args[position] if len(call.args) > position else (mode_kw.value if mode_kw else None)
    return isinstance(mode, ast.Constant) and isinstance(mode.value, str) and "b" in mode.value


def text_io_without_encoding(source: str) -> list[tuple[int, str]]:
    """(line, call) of every text-mode open, Path text call or text subprocess
    call with no `encoding`. A call forwarding **kwargs is not judged."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or _keyword(node, "encoding"):
            continue
        if any(k.arg is None for k in node.keywords):
            continue
        name = _name(node.func)
        if isinstance(node.func, ast.Name) and name == "open" and not _is_binary_mode(node, 1):
            found.append((node.lineno, "open"))
        elif isinstance(node.func, ast.Attribute) and name == "open" and isinstance(node.func.value, ast.Name) \
                and node.func.value.id in ("io", "codecs") and not _is_binary_mode(node, 1):
            found.append((node.lineno, f"{node.func.value.id}.open"))
        elif name in PATH_TEXT_CALLS:
            found.append((node.lineno, name))
        elif name in SUBPROCESS_CALLS:
            text = _keyword(node, "text") or _keyword(node, "universal_newlines")
            if text and not (isinstance(text.value, ast.Constant) and text.value.value is False):
                found.append((node.lineno, f"{name}(text=...)"))
    return found


def python_files() -> list[Path]:
    return sorted(p for p in CI_DIR.rglob("*.py") if "__pycache__" not in p.parts)


def entry_points() -> list[Path]:
    return [p for p in python_files() if "tests" not in p.relative_to(CI_DIR).parts
            and 'if __name__ == "__main__":' in p.read_text(encoding="utf-8")]


class GuardSelfTest(unittest.TestCase):
    def test_flags_every_unencoded_form(self) -> None:
        source = (
            "open(p)\nopen(p, 'w')\nio.open(p)\np.read_text()\np.write_text(s)\n"
            "subprocess.run(a, text=True)\nrun(a, universal_newlines=True)\nsubprocess.Popen(a, text=flag)\n"
        )
        self.assertEqual([line for line, _ in text_io_without_encoding(source)], list(range(1, 9)))

    def test_accepts_encoded_binary_and_forwarded_calls(self) -> None:
        source = (
            "open(p, encoding='utf-8')\nopen(p, 'rb')\nopen(p, mode='wb')\np.read_text(encoding='utf-8')\n"
            "subprocess.run(a, text=True, encoding='utf-8')\nsubprocess.run(a)\nsubprocess.run(a, text=False)\n"
            "run(a, **kwargs)\nself.subTest(text=t)\nopener.open(request)\n"
        )
        self.assertEqual(text_io_without_encoding(source), [])


class CiScriptsTextIoTest(unittest.TestCase):
    def test_every_text_io_names_its_encoding(self) -> None:
        problems = [f"{path.relative_to(CI_DIR).as_posix()}:{line}: {call}"
                    for path in python_files()
                    for line, call in text_io_without_encoding(path.read_text(encoding="utf-8"))]
        self.assertEqual(problems, [], "add encoding=\"utf-8\" to these calls")

    def test_every_entry_point_switches_to_utf8_stdio(self) -> None:
        self.assertTrue(entry_points())
        for path in entry_points():
            with self.subTest(path=path.relative_to(CI_DIR).as_posix()):
                block = path.read_text(encoding="utf-8").split('if __name__ == "__main__":', 1)[1]
                self.assertIn("use_utf8_stdio()", block)


class Utf8StdioTest(unittest.TestCase):
    def test_locale_encoded_streams_become_utf8(self) -> None:
        streams = [io.TextIOWrapper(io.BytesIO(), encoding="cp1252") for _ in range(2)]
        saved = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = streams
        try:
            use_utf8_stdio()
            for stream in streams:
                stream.write("caf\u00e9 \u2713")
                stream.flush()
        finally:
            sys.stdout, sys.stderr = saved
        for stream in streams:
            self.assertEqual(stream.buffer.getvalue(), "caf\u00e9 \u2713".encode("utf-8"))

    def test_streams_without_reconfigure_are_left_alone(self) -> None:
        replaced = io.StringIO()
        saved = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = replaced, replaced
        try:
            use_utf8_stdio()
        finally:
            sys.stdout, sys.stderr = saved
        self.assertEqual(replaced.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
