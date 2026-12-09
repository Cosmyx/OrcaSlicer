"""Every run summary write and annotation of the notify modules is bounded (wiki/cosmyx-ci/notify.md, "Bounds").

Text that did not originate as a literal in our code (exception text,
looked-up values, caller input, the HTTP status) reaches the run summary or an
annotation only through notify.summary_text: masked, one line, cut to
MAX_NOTE. Two checks hold the whole class, not one instance:

- a static one: every write_summary/annotate/print call in notify.py and
  notify_github.py only interpolates summary_text(...), constants or the few
  locals built from them;
- a table-driven one: every path of notify.send and notify.main is driven
  with a 64 KiB multi-line error carrying a forged "Notification sent" line
  and a secret, and every captured line must stay bounded, unforged and masked.
"""

from __future__ import annotations

import ast
import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import notify  # noqa: E402

NOW = datetime(2026, 12, 9, 10, 30, 0, tzinfo=timezone.utc)
SECRET = "cred-value-123"
# A forged status line no real delivery can write.
FORGED = "Notification sent (HTTP 299)."
EVIL = "boom " + SECRET + "\n" + FORGED + "\r\n" + ("x" * 1023 + "\n") * 64
# Longest fixed text our code adds around one bounded external piece.
FIXED_ROOM = 120
ENV = {
    "GITHUB_REPOSITORY": "Owner/Repo",
    "GITHUB_SERVER_URL": "https://github.com",
    "GITHUB_RUN_ID": "123",
    "GITHUB_RUN_ATTEMPT": "1",
    "GITHUB_REF_NAME": "DEV",
    "GITHUB_SHA": "a" * 40,
    "COSMYX_WEB_CREDENTIALS": SECRET,
}
OUTPUT_CALLS = {"write_summary", "annotate", "print", "write"}
# Locals the output calls may interpolate. Each assignment to one is checked too:
# `message` must itself be bounded; `heading` and `note` must keep these exact
# forms (`problem` is validated against PROBLEMS, `notes` come out of make_payload
# through summary_text).
SAFE_LOCALS = {"heading", "note", "message"}
KNOWN_FORMS = {
    "heading": "f'### Notify: {problem}'",
    "note": "''.join((f'\\n{line}' for line in notes))",
}


class EvilApi:
    """Stands for GitHubApi: every lookup raises the evil text."""

    usable = True
    repository = "Owner/Repo"

    def get_json(self, path: str) -> Any:
        raise RuntimeError(EVIL)

    def get_log(self, job_id: int) -> str:
        raise RuntimeError(EVIL)


def _call_name(node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _unsafe_parts(node: ast.AST) -> list[str]:
    """Interpolated parts of an output argument that are not known to be bounded."""
    if isinstance(node, ast.Constant):
        return []
    if isinstance(node, ast.Call) and _call_name(node) == "summary_text":
        return []
    if isinstance(node, ast.Name) and (node.id.isupper() or node.id in SAFE_LOCALS):
        return []
    if isinstance(node, ast.JoinedStr):
        return [part for value in node.values for part in _unsafe_parts(value)]
    if isinstance(node, ast.FormattedValue):
        return _unsafe_parts(node.value)
    return [ast.unparse(node)]


class StaticSummaryWritesTest(unittest.TestCase):
    def test_every_output_call_interpolates_only_bounded_text(self) -> None:
        for name in ("notify.py", "notify_github.py"):
            tree = ast.parse((CI_DIR / name).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or _call_name(node) not in OUTPUT_CALLS:
                    continue
                if _call_name(node) == "write" and ast.unparse(node.func) != "sys.stdout.write":
                    continue
                if ast.unparse(node.func) == "sys.stdout.write":
                    # The dry run prints the masked JSON payload: one line, bounded by fit_payload.
                    self.assertEqual(ast.unparse(node.args[0]), "redact(body.decode('utf-8'), env) + '\\n'",
                                     f"{name}:{node.lineno}")
                    continue
                args = node.args[1:] if _call_name(node) == "annotate" else node.args
                for arg in args:
                    self.assertEqual(_unsafe_parts(arg), [],
                                     f"{name}:{node.lineno} writes unbounded text; route it through summary_text")


    def test_every_safe_local_is_assigned_bounded_text(self) -> None:
        for name in ("notify.py", "notify_github.py"):
            tree = ast.parse((CI_DIR / name).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Assign):
                    continue
                for target in node.targets:
                    if not isinstance(target, ast.Name) or target.id not in SAFE_LOCALS:
                        continue
                    where = f"{name}:{node.lineno} assigns {target.id}"
                    if target.id in KNOWN_FORMS:
                        self.assertEqual(ast.unparse(node.value), KNOWN_FORMS[target.id], where)
                    else:
                        self.assertEqual(_unsafe_parts(node.value), [], f"{where} from unbounded text")


class EveryPathStaysBoundedTest(unittest.TestCase):
    def setUp(self) -> None:
        self.out: list[str] = []
        for target in ("write_summary", "annotate"):
            patcher = mock.patch.object(notify, target, side_effect=self.capture(target))
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch("sys.stdout")
        patcher.start()
        self.addCleanup(patcher.stop)

    def capture(self, target: str) -> Callable[..., None]:
        def record(*args: Any) -> None:
            self.out.append(args[-1] if target == "annotate" else args[0])
        return record

    def send(self, env: dict[str, str], **kwargs: Any) -> None:
        notify.send("build-failed", '[{"kind": "job", "id": "build: failure"}, {"kind": "pr", "id": "7"}]',
                    "", kwargs.pop("dry_run", False), environ=env, now=NOW, **kwargs)

    def assert_bounded(self, path: str) -> None:
        self.assertTrue(self.out, f"{path}: nothing written")
        for text in self.out:
            lines = text.split("\n")
            for line in lines:
                self.assertNotIn("\r", line, f"{path}: carriage return in {line[:80]!r}")
                self.assertLessEqual(len(line), notify.MAX_NOTE + FIXED_ROOM, f"{path}: {line[:80]!r}")
                self.assertNotIn(SECRET, line, f"{path}: secret in {line[:80]!r}")
            # Quoted inside a flattened note is harmless; starting a line of its own is forgery.
            self.assertFalse(any(line.startswith(FORGED) for line in lines), f"{path}: forged line")
            self.assertLessEqual(sum(line.startswith("Notification ") for line in lines), 1, path)

    def test_every_path(self) -> None:
        hook = {**ENV, "COSMYX_WEBHOOK_URL": "https://example.invalid/hook"}
        paths: dict[str, Callable[[], None]] = {
            "dry run with failing lookups": lambda: self.send(ENV, dry_run=True, api=EvilApi()),
            "no webhook": lambda: self.send({k: v for k, v in ENV.items() if k != "COSMYX_WEB_CREDENTIALS"},
                                            api=EvilApi()),
            "no credentials": lambda: self.send({**ENV, "COSMYX_WEBHOOK_URL": "https://example.invalid/hook",
                                                 "COSMYX_WEB_CREDENTIALS": ""}, api=EvilApi()),
            "credentials with a line break": lambda: self.send({**hook, "COSMYX_WEB_CREDENTIALS": SECRET + "\nx"},
                                                               api=EvilApi()),
            "delivery error": lambda: self.run_with(hook, post=mock.MagicMock(side_effect=OSError(EVIL))),
            "odd delivery status": lambda: self.run_with(hook, post=mock.MagicMock(return_value=EVIL)),
            "failing lookups, sent": lambda: self.run_with(hook),
            "enrich crash": lambda: self.run_with(hook, enrich=mock.MagicMock(side_effect=RuntimeError(EVIL))),
            "usage error": self.usage_error,
        }
        for path, drive in paths.items():
            with self.subTest(path=path):
                self.out.clear()
                drive()
                self.assert_bounded(path)

    def run_with(self, env: dict[str, str], **patches: Any) -> None:
        """Send with `patches` applied to notify (name -> mock), delivery answering 200 unless patched."""
        patches.setdefault("post", mock.MagicMock(return_value=200))
        with mock.patch.multiple(notify, **patches):
            self.send(env, api=EvilApi())

    def usage_error(self) -> None:
        items = '[{"kind": "job", "id": "x", "' + EVIL.replace("\n", "\\n").replace("\r", "\\r") + '": 1}]'
        with mock.patch.dict(os.environ, {"COSMYX_WEB_CREDENTIALS": SECRET}):
            code = notify.main(["send", "--problem", "build-failed", "--items-json", items, "--no-lookup"])
        self.assertEqual(code, notify.EXIT_USAGE)


if __name__ == "__main__":
    unittest.main()
