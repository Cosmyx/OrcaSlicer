"""linux: manifest and checksums, smoke rules, ELF machines and the job flow
with a fake runner; the running interpreter as a real ELF file on Linux."""

from __future__ import annotations

import importlib
import json
import os
import signal
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from artifact_checks import inventory, linux  # noqa: E402
from artifact_checks.records import build_manifest, sha256sums  # noqa: E402

TAG = "2.6.0-dev-8_aa9dac8"
EXPECTATIONS = inventory.load_expectations()


def elf(machine: int) -> bytes:
    data = bytearray(64)
    data[:4] = b"\x7fELF"
    data[4], data[5] = 2, 1
    struct.pack_into("<H", data, 18, machine)
    struct.pack_into("<Q", data, 0x28, 64)
    struct.pack_into("<HH", data, 0x3A, 64, 0)
    return bytes(data)


class ManifestTests(unittest.TestCase):
    def test_manifest_is_sorted_posix_with_hashes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "b dir").mkdir()
            (root / "b dir" / "z.txt").write_bytes(b"z")
            (root / "a.txt").write_bytes(b"")
            manifest = build_manifest(root)
            self.assertEqual([e["path"] for e in manifest], ["a.txt", "b dir/z.txt"])
            self.assertEqual(manifest[0]["sha256"], "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")
            self.assertEqual(manifest[1]["size"], 1)
            sums = sha256sums([("x/b dir/z.txt", root / "b dir" / "z.txt"), ("x/a.txt", root / "a.txt")])
            self.assertEqual(sums.splitlines()[0].split("  ")[1], "x/a.txt")
            self.assertTrue(sums.endswith("\n"))


class SmokeTests(unittest.TestCase):
    def test_rules(self) -> None:
        cases = [
            ((0, "", False), "pass"),
            ((1, "Usage: orca-slicer [ OPTIONS ]", False), "pass"),
            ((1, "cannot open display", False), "fail"),
            # Linux numbers, whatever the host: SIGSEGV 11, SIGABRT 6, SIGBUS 7.
            ((-11, "", False), "fail"),
            ((128 + 6, "", False), "fail"),
            ((-7, "", False), "fail"),
            ((128 + 7, "", False), "fail"),
            ((None, "", True), "fail"),
        ]
        for (code, output, timed_out), expected in cases:
            with self.subTest(code=code, output=output):
                self.assertEqual(linux.smoke_status(code, output, timed_out, 60)[0], expected)

    def test_crash_names_are_the_linux_ones(self) -> None:
        self.assertEqual(linux.smoke_status(-7, "", False, 60), ("fail", "crashed with signal SIGBUS"))
        self.assertEqual(linux.smoke_status(128 + 11, "", False, 60), ("fail", "crashed with signal SIGSEGV"))
        # 10 is SIGBUS on macOS but SIGUSR1 on Linux: not a crash.
        self.assertEqual(linux.smoke_status(-10, "", False, 60)[0], "fail")
        self.assertIn("without a usage text", linux.smoke_status(-10, "", False, 60)[1])

    def test_imports_without_sigbus(self) -> None:
        # Windows has no signal.SIGBUS; the module (imported by the report cli on
        # every runner) must load there and keep the Linux table.
        saved = getattr(signal, "SIGBUS", None)
        if saved is not None:
            delattr(signal, "SIGBUS")
        try:
            module = importlib.reload(linux)
            self.assertEqual(module.CRASH_SIGNALS[7], "SIGBUS")
        finally:
            if saved is not None:
                signal.SIGBUS = saved
            importlib.reload(linux)

    def test_timeout_and_command(self) -> None:
        calls = []

        def hang(args, **kwargs):
            calls.append((args, kwargs))
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])

        record = linux.smoke("app", Path("root/AppRun"), 60, hang)
        self.assertEqual(record.status, "fail")
        self.assertEqual(calls[0][0][:2], ["xvfb-run", "-a"])
        self.assertEqual(calls[0][0][-1], "--help")
        self.assertEqual(calls[0][1]["timeout"], 60)


class ElfTests(unittest.TestCase):
    def test_elf_records(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "usr" / "lib").mkdir(parents=True)
            (root / "AppRun").write_bytes(elf(0x3E))
            (root / "usr" / "lib" / "libx.so").write_bytes(elf(0xB7))
            statuses = {r.path: r.status for r in linux.elf_records("app", root, "x86_64")}
            self.assertEqual(statuses, {"AppRun": "pass", "usr/lib/libx.so": "fail"})
            self.assertEqual(linux.elf_records("app", root / "usr" / "lib" / "none", "x86_64")[0].status, "fail")

    @unittest.skipUnless(sys.platform.startswith("linux"), "the running interpreter is an ELF file on Linux only")
    def test_real_interpreter(self) -> None:
        import platform
        expected = {"x86_64": "x86_64", "aarch64": "aarch64"}.get(platform.machine())
        if expected is None:
            self.skipTest(f"machine {platform.machine()} not covered")
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "python"
            target.write_bytes(Path(sys.executable).resolve().read_bytes())
            self.assertEqual(linux.elf_records("py", Path(tmp), expected)[0].status, "pass")


class CheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.artifacts, self.work, self.subject = root / "artifacts", root / "work", root / "subject"
        self.subject.mkdir()
        (self.subject / "version.inc").write_text('set(SLIC3R_APP_NAME "OrcaSlicer")\nset(SoftFever_VERSION "2.6.0-dev")\n',
                                                  encoding="utf-8")
        for name, data in ((f"OrcaSlicer_Linux_ubuntu_2404_{TAG}", elf(0x3E)),
                           (f"OrcaSlicer_Linux_ubuntu_2404_aarch64_{TAG}", elf(0xB7)),
                           (f"OrcaSlicer_profile_validator_Linux_ubuntu_2404_{TAG}", elf(0x3E))):
            (self.artifacts / name).mkdir(parents=True)
            (self.artifacts / name / "file.AppImage").write_bytes(data)
        self.calls = []

    def fake_run(self, args, **kwargs):
        args = [str(a) for a in args]
        self.calls.append(args)
        if args[-1] == "--appimage-extract":
            # As subprocess does: a relative program is looked up from the cwd it runs in.
            program = Path(kwargs.get("cwd") or ".") / args[0]
            if not program.is_file():
                raise FileNotFoundError(2, "No such file or directory", args[0])
        if args[-1] == "--appimage-extract" or args[0] == "unsquashfs":
            if args[0] == "unsquashfs":
                root = Path(args[args.index("-d") + 1])
            else:
                root = Path(kwargs["cwd"]) / "squashfs-root"
            (root / "resources" / "i18n").mkdir(parents=True)
            (root / "resources" / "profiles").mkdir()
            (root / "resources" / "cosmyx" / "models").mkdir(parents=True)
            (root / "resources" / "cosmyx" / "models" / "cosmyx_cube.3mf").write_bytes(b"3mf")
            (root / "AppRun").write_bytes(elf(0x3E))
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[-1] == "--help":
            return subprocess.CompletedProcess(args, 0, "Usage:", "")
        if "--slice" in args:
            out = Path(args[args.index("--outputdir") + 1])
            (out / "result.json").write_text(json.dumps({"return_code": 0}), encoding="utf-8")
            gcode = "; HEADER_BLOCK_START\n; generated by OrcaSlicer 2.6.0-dev on 2026-11-19\n; CONFIG_BLOCK_START\n"
            gcode += ";TYPE:Outer wall\n" + "G1 X1 Y1 E0.1\n" * 120
            (out / "plate_1.gcode").write_text(gcode, encoding="utf-8")
            return subprocess.CompletedProcess(args, 0, "", "")
        raise AssertionError(f"unexpected {args}")

    def artifacts_list(self):
        # As cli.downloaded does: a folder of no known family (the profile
        # validator the build no longer uploads) is not checked.
        found = [inventory.classify(p.name, EXPECTATIONS) for p in sorted(self.artifacts.iterdir())]
        return [a for a in found if a is not None]

    def test_full_flow(self) -> None:
        manifests = {}
        hooked = []
        records = linux.check(self.artifacts, self.artifacts_list(), self.work, self.subject, EXPECTATIONS, True,
                              self.fake_run, lambda a, tree: hooked.append(a.name) or [], manifests)
        x64 = {r.check: r.status for r in records if r.artifact == f"OrcaSlicer_Linux_ubuntu_2404_{TAG}"}
        self.assertEqual((x64["elf"], x64["smoke"], x64["slice"]), ("pass", "pass", "pass"))
        aarch = [r for r in records if "aarch64" in r.artifact]
        self.assertEqual({r.check: r.status for r in aarch}, {"elf": "pass", "smoke": "skip", "slice": "skip"})
        self.assertTrue(all(r.by_design for r in aarch if r.status == "skip"))
        self.assertEqual(len(hooked), 1)
        self.assertIn("AppRun", [e["path"] for e in next(iter(manifests.values()))])
        self.assertFalse([r for r in records if "validator" in r.artifact])

    def test_every_appimage_is_checked_and_several_fail_by_name(self) -> None:
        # One AppImage per Linux artifact: a second one fails the artifact with
        # both names, and is still unpacked and run, so neither passes unseen.
        name = f"OrcaSlicer_Linux_ubuntu_2404_{TAG}"
        (self.artifacts / name / "second.AppImage").write_bytes(elf(0x3E))
        artifact = next(a for a in self.artifacts_list() if a.name == name)
        records = linux.check(self.artifacts, [artifact], self.work, self.subject, EXPECTATIONS, True, self.fake_run)
        failed = [r for r in records if r.status == "fail"]
        self.assertEqual(len(failed), 1, failed)
        self.assertIn("file.AppImage", failed[0].reason)
        self.assertIn("second.AppImage", failed[0].reason)
        extracted = sorted(Path(c[0]).name for c in self.calls if c[-1] == "--appimage-extract")
        self.assertEqual(extracted, ["file.AppImage", "second.AppImage"])
        self.assertEqual([r.status for r in records if r.check == "smoke"], ["pass", "pass"])

    def test_relative_folders_as_the_workflow_passes_them(self) -> None:
        # The real layout of a dev run: the job downloads each artifact into
        # artifacts/<artifact name>/ and runs from the checkout with relative
        # --artifacts and --out; the AppImage name carries the distribution and
        # version, next to a file that is not the package.
        name = "OrcaSlicer_Linux_ubuntu_2404_V2.6.0-dev"
        folder = self.artifacts / name
        folder.mkdir()
        (folder / "OrcaSlicer_Linux_AppImage_Ubuntu2404_V2.6.0-dev.AppImage").write_bytes(elf(0x3E))
        (folder / "A.sha256").write_text("x", encoding="utf-8")
        here = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, here)
        artifact = inventory.classify(name, EXPECTATIONS)
        self.assertIsNotNone(artifact)
        records = linux.check(Path("artifacts"), [artifact], Path("work"), self.subject, EXPECTATIONS, True,
                              self.fake_run)
        status = {r.check: r.status for r in records}
        self.assertEqual((status["elf"], status["smoke"], status["slice"]), ("pass", "pass", "pass"), records)
        extract = next(c for c in self.calls if c[-1] == "--appimage-extract")
        self.assertTrue(extract[0].endswith(".AppImage"), extract)

    def fork_check(self, unsquashfs: str | None):
        # shutil.which is pinned so the result does not depend on the host having unsquashfs.
        with mock.patch.object(linux.shutil, "which", lambda name: unsquashfs if name == "unsquashfs" else None):
            records = linux.check(self.artifacts, self.artifacts_list(), self.work, self.subject, EXPECTATIONS,
                                  False, self.fake_run)
        self.assertFalse(any(c[-1] in ("--appimage-extract", "--help") or "--slice" in c for c in self.calls))
        return {r.check: r for r in records if r.artifact == f"OrcaSlicer_Linux_ubuntu_2404_{TAG}"}

    def test_fork_build_is_never_executed(self) -> None:
        # With unsquashfs the AppImage is unpacked without running it; smoke and slice are skipped by design.
        x64 = self.fork_check("/usr/bin/unsquashfs")
        self.assertEqual(sum(c[0] == "unsquashfs" for c in self.calls), 1)
        self.assertEqual(x64["elf"].status, "pass")
        self.assertEqual((x64["smoke"].status, x64["slice"].status), ("skip", "skip"))
        self.assertTrue(x64["smoke"].by_design and x64["slice"].by_design)

    def test_fork_build_without_unsquashfs_fails_cleanly(self) -> None:
        x64 = self.fork_check(None)
        self.assertEqual(self.calls, [])
        self.assertEqual(list(x64), ["elf"])
        self.assertEqual(x64["elf"].status, "fail")
        self.assertIn("unsquashfs", x64["elf"].reason)


if __name__ == "__main__":
    unittest.main()
