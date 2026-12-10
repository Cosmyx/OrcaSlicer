"""Items and summaries reach the notify action as files, never through the environment or argv (decision 0255).

Linux caps each environment variable and each command-line argument at
128 KiB. A report listing many pull requests, files or commits must never go
through either: producers write it to a file (notify.write_outputs), the
workflows pass the file path (items-file, summary-file), and notify.py reads it.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import common  # noqa: E402
import notify  # noqa: E402

ROOT = common.repo_root()
ACTION = ROOT / ".github" / "actions" / "notify" / "action.yml"
WORKFLOWS = ROOT / ".github" / "workflows"
# Producer outputs that can grow with the number of pull requests, files or commits.
GROWING = ("notify_items", "notify_summary")


class FilesCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="cosmyx-notify-files-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.output = self.tmp / "output.txt"
        env = {k: v for k, v in os.environ.items() if k not in common.SECRET_ENV_NAMES}
        env.update({"GITHUB_OUTPUT": str(self.output), "GITHUB_STEP_SUMMARY": str(self.tmp / "summary.md"),
                    "RUNNER_TEMP": str(self.tmp)})
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def outputs(self) -> dict:
        return dict(line.split("=", 1) for line in self.output.read_text(encoding="utf-8").splitlines() if "=" in line)

    def dry_run(self, *argv: str) -> dict:
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            code = notify.main(["send", "--problem", "prs-in-conflict", "--no-lookup", "--dry-run", *argv])
        self.assertEqual(code, notify.EXIT_OK)
        return json.loads(out.getvalue())


class WriteOutputsTest(FilesCase):
    def test_items_and_summary_go_to_files_in_runner_temp(self) -> None:
        items = [{"kind": "pr", "id": str(n), "details": {"conflict_files": ["f" * 200] * 20}} for n in range(100)]
        notify.write_outputs(items, "12 pull request(s) to DEV do not rebase onto it")
        out = self.outputs()
        self.assertNotIn("notify_items", out)
        self.assertEqual(out["notify_summary"], "12 pull request(s) to DEV do not rebase onto it")
        items_path, summary_path = Path(out["notify_items_file"]), Path(out["notify_summary_file"])
        self.assertEqual({items_path.parent, summary_path.parent}, {self.tmp})
        self.assertEqual(json.loads(items_path.read_text(encoding="utf-8")), items)
        self.assertEqual(summary_path.read_text(encoding="utf-8"), out["notify_summary"])
        # The output file stays small whatever the items weigh.
        self.assertLess(self.output.stat().st_size, 1024)

    def test_each_step_writes_its_own_files(self) -> None:
        notify.write_outputs([{"kind": "commit", "id": "a"}], "first")
        first = self.outputs()["notify_items_file"]
        notify.write_outputs([{"kind": "commit", "id": "b"}], "second")
        second = self.outputs()["notify_items_file"]
        self.assertNotEqual(first, second)
        self.assertEqual(json.loads(Path(first).read_text(encoding="utf-8"))[0]["id"], "a")


class ReadFilesTest(FilesCase):
    def test_files_win_over_the_inline_values(self) -> None:
        notify.write_outputs([{"kind": "pr", "id": "7", "details": {"mergeable": None, "reason": "gone"}}],
                             "from the file")
        out = self.outputs()
        payload = self.dry_run("--items-json", '[{"kind": "job", "id": "inline"}]', "--summary", "inline",
                               "--items-file", out["notify_items_file"], "--summary-file", out["notify_summary_file"])
        self.assertEqual([i["id"] for i in payload["items"]], ["7"])
        self.assertEqual(payload["items"][0]["details"]["reason"], "gone")
        self.assertEqual(payload["summary"], "from the file")

    def test_empty_paths_keep_the_inline_values(self) -> None:
        payload = self.dry_run("--items-json", '[{"kind": "job", "id": "inline"}]', "--summary", "inline",
                               "--items-file", "", "--summary-file", "")
        self.assertEqual([i["id"] for i in payload["items"]], ["inline"])
        self.assertEqual(payload["summary"], "inline")

    def test_an_unreadable_file_falls_back_to_the_inline_values(self) -> None:
        missing = str(self.tmp / "missing.json")
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            code = notify.main(["send", "--problem", "integration-report", "--no-lookup", "--dry-run",
                                "--items-json", '[{"kind": "job", "id": "integration: failure"}]',
                                "--items-file", missing, "--summary-file", missing, "--summary", "fallback"])
        self.assertEqual(code, notify.EXIT_OK)
        text = out.getvalue()
        self.assertIn("::warning::notify: the items file could not be read (FileNotFoundError)", text)
        payload = json.loads(text[text.index("{"):])
        self.assertEqual([i["id"] for i in payload["items"]], ["integration: failure"])
        self.assertEqual(payload["summary"], "fallback")

    def test_reason_must_be_a_string(self) -> None:
        with self.assertRaises(notify.UsageError):
            notify.parse_items(json.dumps([{"kind": "pr", "id": "1", "details": {"reason": 3}}]))


class ActionAndWorkflowsTest(unittest.TestCase):
    def test_the_action_passes_the_file_paths(self) -> None:
        text = ACTION.read_text(encoding="utf-8")
        for name, flag in (("items", "items"), ("summary", "summary")):
            env = f"NOTIFY_{name.upper()}_FILE"
            self.assertIn(f"{env}: ${{{{ inputs.{name}-file }}}}", text)
            self.assertIn(f'--{flag}-file "${env}"', text)
            self.assertRegex(text, rf"(?m)^  {name}-file:\n")

    def test_no_workflow_hands_a_growing_output_inline(self) -> None:
        for path in sorted(WORKFLOWS.glob("*.yml")):
            text = path.read_text(encoding="utf-8")
            for name in GROWING:
                with self.subTest(workflow=path.name, output=name):
                    # Only the *_file outputs may be read.
                    self.assertEqual(re.findall(rf"outputs\.{name}\b(?!_file)", text), [])

    def test_every_producer_notification_reads_its_files(self) -> None:
        sync = (WORKFLOWS / "upstream-sync.yml").read_text(encoding="utf-8")
        for step in ("branches", "releases", "twin", "guard"):
            with self.subTest(step=step):
                self.assertIn(f"items-file: ${{{{ steps.{step}.outputs.notify_items_file }}}}", sync)
                self.assertIn(f"summary-file: ${{{{ steps.{step}.outputs.notify_summary_file }}}}", sync)
        dev = (WORKFLOWS / "dev.yml").read_text(encoding="utf-8")
        for step in ("guard", "branches", "outcome"):
            with self.subTest(workflow="dev.yml", step=step):
                self.assertIn(f"items-file: ${{{{ steps.{step}.outputs.notify_items_file }}}}", dev)
                self.assertIn(f"summary-file: ${{{{ steps.{step}.outputs.notify_summary_file }}}}", dev)
        integration = (WORKFLOWS / "integration.yml").read_text(encoding="utf-8")
        self.assertIn("items-file: ${{ steps.check.outputs.notify_items_file }}", integration)
        self.assertIn("summary-file: ${{ steps.check.outputs.notify_summary_file }}", integration)
        # A check that failed before its report still sends the failed job.
        self.assertIn("""items: '[{"kind": "job", "id": "integration: failure"}]'""", integration)


if __name__ == "__main__":
    unittest.main()
