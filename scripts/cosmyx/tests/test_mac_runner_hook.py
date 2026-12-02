"""Tests of the self-hosted macOS runner job hook (decision 0231).

scripts/cosmyx/mac_runner/job_cleanup.sh runs on the runner before and after
every job. It is run here with fake `security`, `mount` and `hdiutil`
commands that keep their state in files, so the test runs on any machine with
bash (macOS and Linux). Windows skips them: the hook only ever runs on the
self-hosted macOS runner, and under Git Bash the paths it sees are MSYS paths
(/c/Users/...) that do not match the native paths the test compares.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
HOOK = REPO / "scripts" / "cosmyx" / "mac_runner" / "job_cleanup.sh"
BASH = shutil.which("bash")

# Fake `security`: the search list lives in $FAKE/list (one path per line),
# the default keychain in $FAKE/default; every call is logged in $FAKE/calls.
FAKE_SECURITY = r"""#!/usr/bin/env bash
echo "security $*" >> "$FAKE/calls"
case "$1 $2 $3" in
  "list-keychains -d user")
    if [ "${4:-}" = "-s" ]; then
      shift 4
      : > "$FAKE/list"
      for k in "$@"; do echo "$k" >> "$FAKE/list"; done
    else
      while IFS= read -r k; do printf '    "%s"\n' "$k"; done < "$FAKE/list"
    fi ;;
  "default-keychain -d user")
    if [ "${4:-}" = "-s" ]; then
      echo "$5" > "$FAKE/default"
    elif [ -s "$FAKE/default" ]; then
      printf '    "%s"\n' "$(cat "$FAKE/default")"
    else
      echo "security: SecKeychainCopyDefault: A default keychain could not be found." >&2
      exit 50
    fi ;;
  *)
    if [ "$1" = delete-keychain ]; then rm -f "$2"; fi ;;
esac
"""

FAKE_MOUNT = r"""#!/usr/bin/env bash
cat "$FAKE/mounts"
"""

FAKE_HDIUTIL = r"""#!/usr/bin/env bash
echo "hdiutil $*" >> "$FAKE/calls"
"""


@unittest.skipIf(
    sys.platform == "win32",
    "job_cleanup.sh runs only on the self-hosted macOS runner; Git Bash path translation does not apply (decision 0231)",
)
@unittest.skipIf(BASH is None, "the job hook is a bash script and this machine has no bash")
class JobCleanupHook(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.fake = self.tmp / "fake"
        self.bin = self.tmp / "bin"
        self.home = self.tmp / "home"
        self.work = self.tmp / "runner work"
        for folder in (self.fake, self.bin, self.home / "Library" / "Keychains", self.work / "_temp"):
            folder.mkdir(parents=True)
        for name, body in (("security", FAKE_SECURITY), ("mount", FAKE_MOUNT), ("hdiutil", FAKE_HDIUTIL)):
            path = self.bin / name
            path.write_bytes(body.encode("utf-8"))
            path.chmod(0o755)
        for name in ("list", "default", "calls", "mounts"):
            (self.fake / name).write_text("", encoding="utf-8")
        self.login = self.home / "Library" / "Keychains" / "login.keychain-db"
        self.login.write_text("", encoding="utf-8")

    def keychain(self, name: str) -> Path:
        path = self.work / "_temp" / name
        path.write_text("", encoding="utf-8")
        return path

    def run_hook(self, **env: str) -> subprocess.CompletedProcess:
        environment = {
            "PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}",
            "HOME": str(self.home),
            "FAKE": str(self.fake),
            "RUNNER_TEMP": str(self.work / "_temp"),
        }
        environment.update(env)
        return subprocess.run([BASH, str(HOOK)], env=environment, capture_output=True, text=True, timeout=60)

    def lines(self, name: str) -> list[str]:
        return [line for line in (self.fake / name).read_text(encoding="utf-8").splitlines() if line]

    def test_removes_leftover_signing_keychain_and_keeps_the_others(self) -> None:
        leftover = self.keychain("cosmyx-signing.keychain-db")
        gone = self.work / "_temp" / "vanished.keychain-db"
        (self.fake / "list").write_text(f"{self.login}\n{leftover}\n{gone}\n", encoding="utf-8")
        result = self.run_hook()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.lines("list"), [str(self.login)])
        self.assertFalse(leftover.exists())
        self.assertIn(f"security delete-keychain {leftover}", self.lines("calls"))

    def test_resets_a_default_keychain_that_points_to_a_leftover(self) -> None:
        leftover = self.keychain("cosmyx-signing.keychain-db")
        (self.fake / "list").write_text(f"{leftover}\n", encoding="utf-8")
        (self.fake / "default").write_text(f"{leftover}\n", encoding="utf-8")
        result = self.run_hook()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.lines("default"), [str(self.login)])
        self.assertEqual(self.lines("list"), [])

    def test_clean_account_is_left_untouched(self) -> None:
        (self.fake / "list").write_text(f"{self.login}\n", encoding="utf-8")
        (self.fake / "default").write_text(f"{self.login}\n", encoding="utf-8")
        result = self.run_hook()
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.lines("calls")
        self.assertFalse([c for c in calls if " -s " in c or "delete-keychain" in c], calls)

    def test_account_without_any_keychain_does_not_fail(self) -> None:
        self.login.unlink()
        result = self.run_hook()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_detaches_images_mounted_under_the_work_folder_only(self) -> None:
        inside = self.work / "_temp" / "source" / "mnt"
        (self.fake / "mounts").write_text(
            "/dev/disk3s1s1 on / (apfs, sealed, local, read-only, journaled)\n"
            f"/dev/disk9s1 on {inside} (apfs, local, nodev, nosuid, read-only)\n"
            "/dev/disk8s1 on /Volumes/Other Disk (apfs, local, journaled)\n",
            encoding="utf-8",
        )
        result = self.run_hook(COSMYX_RUNNER_WORK=str(self.work))
        self.assertEqual(result.returncode, 0, result.stderr)
        detached = [c for c in self.lines("calls") if c.startswith("hdiutil detach")]
        self.assertEqual(detached, [f"hdiutil detach -force {inside}"])

    def test_no_work_folder_means_no_detach(self) -> None:
        (self.fake / "mounts").write_text("/dev/disk9s1 on /Volumes/Anything (apfs, local)\n", encoding="utf-8")
        environment_without_temp = {"RUNNER_TEMP": ""}
        result = self.run_hook(**environment_without_temp)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse([c for c in self.lines("calls") if c.startswith("hdiutil")])

    def test_hook_is_lf_only(self) -> None:
        self.assertNotIn(b"\r\n", HOOK.read_bytes())


if __name__ == "__main__":
    unittest.main()
