"""Breaker tests, round 2, of the "Cosmyx release" workflow (task T10, decision 0251).

They attack the exception of build.yml's publisher gate for the workflow bot:
a build dispatched with the workflow token runs as `github-actions[bot]` and
passes only when `release_run` names a "Cosmyx release" run of a publisher.
Anyone who can make the bot dispatch build.yml (any workflow with
`actions: write`, which every writer can add on a branch of their own) picks
`release_run` freely, so the run it names must really be the release that
started this build. GitHub is a fake: nothing leaves the machine.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import release  # noqa: E402
from release_lib import dispatch, plan  # noqa: E402

BOT = dispatch.WORKFLOW_BOT
BUILD_RUN_ID = "500"

# A "Cosmyx release" run of publisher alice, as GET /actions/runs/{id} returns it.
RELEASE_RUN = {
    "id": 7, "name": "Cosmyx release", "path": ".github/workflows/release.yml", "event": "workflow_dispatch",
    "head_branch": "DEV", "status": "completed", "conclusion": "success",
    "created_at": "2026-12-10T09:00:00Z", "run_started_at": "2026-12-10T09:00:00Z",
    "updated_at": "2026-12-10T09:02:00Z",
    "actor": {"login": "alice"}, "triggering_actor": {"login": "alice"},
}
# The build this gate runs in ($GITHUB_RUN_ID), started by the bot.
BUILD_RUN = {
    "id": int(BUILD_RUN_ID), "name": "Cosmyx build", "path": ".github/workflows/build.yml",
    "event": "workflow_dispatch", "head_branch": "release/2.5.2.9", "status": "in_progress", "conclusion": None,
    "created_at": "2026-12-10T09:01:30Z", "run_started_at": "2026-12-10T09:01:30Z",
    "updated_at": "2026-12-10T09:05:00Z",
    "actor": {"login": BOT}, "triggering_actor": {"login": BOT},
}


def run_gate(release_run: dict, release_run_arg: str = "7") -> tuple[int, str, list]:
    """`release.py publisher` as build.yml runs it for a bot-dispatched build."""
    calls: list = []

    def fake(args):
        calls.append(list(args))
        path = next((arg for arg in args if "/actions/runs/" in arg), "")
        answer = BUILD_RUN if path.rstrip("/").endswith(f"/runs/{BUILD_RUN_ID}") else release_run
        return subprocess.CompletedProcess(args, 0, json.dumps(answer), "")

    out = io.StringIO()
    env = {key: value for key, value in os.environ.items() if key != "GITHUB_STEP_SUMMARY"}
    env.update({"GITHUB_RUN_ID": BUILD_RUN_ID, "GITHUB_REPOSITORY": "o/r"})
    with mock.patch.dict(os.environ, env, clear=True), redirect_stdout(out):
        code = release.main(["publisher", f"--actor={BOT}", f"--actor={BOT}", "--publishers=bob,alice",
                             "--repo=o/r", f"--release-run={release_run_arg}"], gh_run=fake)
    return code, out.getvalue(), calls


class BotExceptionTests(unittest.TestCase):
    def test_the_genuine_release_run_lets_its_build_through(self) -> None:
        # Control: the build release.yml has just dispatched passes the gate.
        code, out, _ = run_gate(RELEASE_RUN)
        self.assertEqual(code, 0, out)

    def test_a_release_run_that_failed_or_was_cancelled_vouches_for_no_build(self) -> None:
        # release.yml dispatches the build as the last step of its only job
        # that can succeed: a run that ended in failure or was cancelled never
        # started a build (refused publisher, refused cut, failed dispatch).
        # Its id named in release_run of a bot build is a forgery and must be
        # refused, while a run still in progress or successful is accepted.
        for conclusion in ("failure", "cancelled", "timed_out", "startup_failure"):
            run = {**RELEASE_RUN, "conclusion": conclusion}
            with self.subTest(conclusion):
                with self.assertRaises(plan.ReleaseError):
                    dispatch.check_release_run(run, "bob,alice")
                code, out, _ = run_gate(run)
                self.assertEqual(code, 1, out)
        self.assertEqual(dispatch.check_release_run({**RELEASE_RUN, "status": "in_progress", "conclusion": None},
                                                    "bob,alice"), "alice")

    def test_an_old_release_run_cannot_vouch_for_a_later_build(self) -> None:
        # A publisher's successful release of months ago stays readable
        # forever. A writer adds a workflow that dispatches build.yml in
        # release mode on a release branch with release_run set to that old
        # run: the bot passes the gate and tags, signs and drafts a release no
        # publisher asked for. The run named must have dispatched this build,
        # so it cannot have ended before this build run was created.
        old = {**RELEASE_RUN, "created_at": "2026-01-05T09:00:00Z", "run_started_at": "2026-01-05T09:00:00Z",
               "updated_at": "2026-01-05T09:02:00Z"}
        code, out, _ = run_gate(old)
        self.assertEqual(code, 1, out)
        # A release run started after this build cannot have dispatched it either.
        later = {**RELEASE_RUN, "created_at": "2026-12-10T10:00:00Z", "run_started_at": "2026-12-10T10:00:00Z",
                 "updated_at": "2026-12-10T10:02:00Z"}
        code, out, _ = run_gate(later)
        self.assertEqual(code, 1, out)

    def test_a_release_run_that_is_not_a_run_id_is_refused(self) -> None:
        # release_run is free text spliced into the API path. A value such as
        # `7/../../../../repos/<owner>/<fork>/actions/runs/9` points the check
        # at a run of another repository, where a publisher's own
        # "Cosmyx release" run passes every test. Only a run id (digits) may
        # be looked up, and the run read back must be the one named.
        forged = "7/../../../../repos/alice/fork/actions/runs/9"
        code, out, _ = run_gate({**RELEASE_RUN, "id": 9}, forged)
        self.assertEqual(code, 1, out)
        code, out, _ = run_gate({**RELEASE_RUN, "id": 9}, "7")
        self.assertEqual(code, 1, out)


if __name__ == "__main__":
    unittest.main()
