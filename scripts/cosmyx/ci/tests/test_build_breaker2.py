"""Breaker tests, round 2, for the Cosmyx build workflows (task T3).

Each test pins one hole left by the round-1 fixes of decision 0248: it fails
until the hole is fixed, and its comment cites the behaviour expected (the
contract, the T3 breaker brief or upstream's build_linux.sh). PyYAML is needed;
the tests skip without it unless COSMYX_REQUIRE_YAML=1, like
test_build_workflows.py.
"""

from __future__ import annotations

import os
import re
import unittest
from pathlib import Path

CI_DIR = Path(__file__).resolve().parents[1]
ROOT = CI_DIR.parents[2]

try:
    import yaml
except ImportError:  # pragma: no cover - depends on the interpreter
    yaml = None

WORKFLOWS = ROOT / ".github" / "workflows"
BUILD = WORKFLOWS / "build.yml"
APP = WORKFLOWS / "build-app.yml"
BUILD_LINUX = ROOT / "build_linux.sh"


def load(path: Path) -> dict:
    if yaml is None:
        if os.environ.get("COSMYX_REQUIRE_YAML", "").strip() == "1":
            raise AssertionError("PyYAML is required (COSMYX_REQUIRE_YAML=1) but is not installed")
        raise unittest.SkipTest("PyYAML is not installed; the Linux tests job runs these with it")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if True in data:
        data["on"] = data.pop(True)
    return data


def build_linux_calls(workflow: dict) -> list[tuple[str, str]]:
    """(step name, getopts flags) of every ./build_linux.sh call of build_orca, in order."""
    calls = []
    for step in workflow["jobs"]["build_orca"]["steps"]:
        for match in re.finditer(r"\./build_linux\.sh\s+-(\w+)", str(step.get("run", ""))):
            calls.append((step.get("name", ""), match.group(1)))
    return calls


class LinuxSplitTest(unittest.TestCase):
    def test_the_linux_package_is_assembled_once(self) -> None:
        # The round-1 fix split upstream's single `./build_linux.sh -istrlLP`
        # into `-strlL` (build), Catch2, then `-irP` (package). build_linux.sh
        # runs build/src/build_linux_image.sh whenever -s OR -i is given
        # (`if [[ -n "${BUILD_IMAGE}" || -n "${BUILD_ORCA}" ]]`), and that
        # script starts with `rm -rf package`, copies resources, bundles the
        # whole dependency closure and audits it. So the -s call assembles
        # build/package (without the preset caches) before Catch2, and the -i
        # call throws it away and assembles it again: packaging runs twice per
        # Linux leg, and before Catch2, against contract 1.10's order
        # build -> Catch2 -> build_preset_cache -> packaging and the T3 brief
        # "nothing rebuilt twice". Upstream packed once.
        script = BUILD_LINUX.read_text(encoding="utf-8")
        self.assertRegex(script, r'-n "\$\{BUILD_IMAGE\}" \|\| -n "\$\{BUILD_ORCA\}"')
        calls = build_linux_calls(load(APP))
        packing = [(name, flags) for name, flags in calls if "s" in flags or "i" in flags]
        self.assertEqual(
            len(packing), 1,
            f"build_linux_image.sh runs once per build_linux.sh call with -s or -i: {packing}",
        )


class RerunTest(unittest.TestCase):
    def test_a_rerun_never_collides_with_an_earlier_attempts_artifacts(self) -> None:
        # T3 breaker angle "run re-run (same run_number)". upload-artifact v4+
        # refuses a name that already exists on the run (409 Conflict) unless
        # `overwrite: true`; artifacts of an earlier attempt stay on the run,
        # which is why upstream sets overwrite on every sha-named upload.
        # Here the names repeat across attempts too (ver, github.sha, a fixed
        # name), and the run can fail after uploading them:
        # - build-app: "Check exception throw info Win" runs after the Windows
        #   uploads on purpose, so re-running that failed leg fails on its
        #   first upload; re-running all jobs after a failed universal DMG
        #   (whose per-arch bundles are kept "for a re-run") fails the same way.
        # - build.yml plan: re-running all jobs of a release whose checks
        #   failed reuses the tag (contract open issue 8) and uploads
        #   cosmyx-release-notes again, which publish never deleted.
        uploads = []
        for path, job_id in ((APP, "build_orca"), (BUILD, "plan")):
            for step in load(path)["jobs"][job_id]["steps"]:
                if str(step.get("uses", "")).startswith("actions/upload-artifact@"):
                    uploads.append((path.name, step.get("name", ""), step.get("with") or {}))
        self.assertTrue(uploads)
        for file_name, name, with_ in uploads:
            with self.subTest(file=file_name, step=name):
                self.assertIs(with_.get("overwrite"), True)


if __name__ == "__main__":
    unittest.main()
