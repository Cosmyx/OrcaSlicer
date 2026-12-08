"""Tests of the build's own checks: `cli.py check` and `cli.py smoke`, and the
signing modes of the Cosmyx build (decision 0252). The OS commands are
replaced by fakes; their own logic is tested in the other test files."""

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from artifact_checks import cli, signing_policy as sp  # noqa: E402
from artifact_checks.records import Record, read_jsonl, write_jsonl  # noqa: E402

TAG = "2.5.2-9_aa9dac8"
SHA = "aa9dac8" + "0" * 33
WIN_ALL = {f"{sp.SECRET_ENV_PREFIX}{name}": "true" for name in sp.SIGNING_SECRETS}
MAC_ALL = {f"{sp.SECRET_ENV_PREFIX}{name}": "true" for name in sp.MAC_SIGNING_SECRETS}
PACKAGES = {
    "windows": [f"CosmoSlice_Windows_{TAG}_x64_portable", f"CosmoSlice_Windows_{TAG}_x64",
                f"CosmoSlice_Windows_{TAG}_arm64_portable", f"CosmoSlice_Windows_{TAG}_arm64"],
    "macos": [f"CosmoSlice_Mac_universal_{TAG}"],
    "linux": [f"CosmoSlice_Linux_ubuntu_2404_{TAG}", f"CosmoSlice_Linux_ubuntu_2404_aarch64_{TAG}"],
}


class BuildModesTests(unittest.TestCase):
    ALL = {name: True for name in sp.SIGNING_SECRETS + sp.MAC_SIGNING_SECRETS}
    NONE = {name: False for name in sp.SIGNING_SECRETS + sp.MAC_SIGNING_SECRETS}

    def test_dev_signs_macos_only(self) -> None:
        self.assertEqual(sp.build_modes("dev", self.ALL, "Cosmyx/OrcaSlicer"), (sp.UNSIGNED_BY_DESIGN, sp.ENFORCE))
        self.assertEqual(sp.build_modes("dev", self.NONE), (sp.UNSIGNED_BY_DESIGN, sp.NOT_CONFIGURED))

    def test_release_signs_both(self) -> None:
        self.assertEqual(sp.build_modes("release", self.ALL), (sp.ENFORCE, sp.ENFORCE))
        partial = {**self.ALL, "AZURE_TENANT_ID": False, "TEAM_ID": False}
        self.assertEqual(sp.build_modes("release", partial), (sp.NOT_CONFIGURED, sp.NOT_CONFIGURED))

    def test_upstream_only_reports(self) -> None:
        for mode in sp.BUILD_MODES:
            with self.subTest(mode=mode):
                self.assertEqual(sp.build_modes(mode, self.ALL, sp.UPSTREAM_REPOSITORY), (sp.REPORT, sp.REPORT))

    def test_unknown_mode(self) -> None:
        with self.assertRaisesRegex(ValueError, "dev or release"):
            sp.build_modes("nightly", self.ALL)

    def test_release_unsigned_reason(self) -> None:
        self.assertEqual(sp.release_unsigned_reason("dev", "windows", self.NONE), "")
        self.assertEqual(sp.release_unsigned_reason("release", "linux", self.NONE), "")
        self.assertEqual(sp.release_unsigned_reason("release", "windows", self.ALL), "")
        reason = sp.release_unsigned_reason("release", "macos", {**self.ALL, "APP_PWD": False})
        self.assertIn("APP_PWD", reason)
        self.assertNotIn("AZURE", reason)


class FakeOsCommand:
    """Stands for cmd_windows/macos/linux: records its arguments and writes
    the records a test gives it, as the real command does."""

    def __init__(self, records_for) -> None:
        self.records_for = records_for
        self.calls = []

    def __call__(self, args, run=None) -> int:
        self.calls.append(args)
        write_jsonl(Path(args.out) / f"report-{args.os}.jsonl", self.records_for(args))
        return 0


class CommandTestCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.artifacts, self.out = self.root / "artifacts", self.root / "out"
        self.summary = self.root / "summary.md"
        self.subject = self.root / "subject"
        self.subject.mkdir()
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(sp.SECRET_ENV_PREFIX) and k not in ("GITHUB_REPOSITORY", "GITHUB_STEP_SUMMARY")}
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def packages(self, os_name: str, names: list[str] | None = None) -> None:
        for name in PACKAGES[os_name] if names is None else names:
            folder = self.artifacts / name
            folder.mkdir(parents=True)
            (folder / "package.bin").write_bytes(b"x")

    def run_cli(self, fake: FakeOsCommand, os_name: str, *argv: str) -> int:
        with mock.patch.dict(cli.OS_COMMANDS, {os_name: fake}), redirect_stdout(io.StringIO()):
            return cli.main(list(argv))


def static_and_runs(args) -> list[Record]:
    """What an OS command writes: a static check per package, and the runs."""
    names = sorted(p.name for p in Path(args.artifacts).iterdir())
    records = [Record(args.os, name, "", "names" if args.os == "linux" else "payload", "pass") for name in names]
    runs = "pass" if args.exec_ok == "true" else "skip"
    records += [Record(args.os, name, "", check, runs, "ran" if runs == "pass" else "built from a fork")
                for name in names for check in ("smoke", "slice")]
    return records


class CheckTests(CommandTestCase):
    def check(self, fake, os_name="linux", mode="dev", *extra: str) -> int:
        return self.run_cli(fake, os_name, "check", "--os", os_name, "--mode", mode, "--artifacts",
                            str(self.artifacts), "--out", str(self.out), "--subject", str(self.subject),
                            "--tools", str(self.subject), "--head-sha", SHA, "--step-summary", str(self.summary),
                            *extra)

    def test_passes_and_never_runs_the_app(self) -> None:
        self.packages("linux")
        fake = FakeOsCommand(static_and_runs)
        self.assertEqual(self.check(fake), 0)
        self.assertEqual(fake.calls[0].exec_ok, "false")
        records = read_jsonl(self.out / "check" / "report-linux.jsonl")
        self.assertTrue(records)
        self.assertFalse([r for r in records if r.check in ("smoke", "slice")])
        required = read_jsonl(self.out / "check" / "report-required-linux.jsonl")
        self.assertEqual([r.status for r in required], ["pass", "pass"])
        self.assertTrue((self.out / "check" / "junit.xml").is_file())
        summary = self.summary.read_text(encoding="utf-8")
        self.assertTrue(summary.startswith("### Checks: linux packages\n"))
        self.assertIn("**Result: passed**", summary)

    def test_missing_required_package_fails(self) -> None:
        self.packages("linux", PACKAGES["linux"][:1])
        self.assertEqual(self.check(FakeOsCommand(static_and_runs)), 1)
        self.assertIn("linux-appimage aarch64", (self.out / "check" / "report.md").read_text(encoding="utf-8"))

    def test_a_failing_record_fails(self) -> None:
        self.packages("linux")
        fake = FakeOsCommand(lambda args: [Record("linux", PACKAGES["linux"][0], "", "elf", "fail", "bad ELF")])
        self.assertEqual(self.check(fake), 1)

    def test_artifacts_of_other_oses_are_ignored(self) -> None:
        self.packages("linux")
        self.packages("windows")
        fake = FakeOsCommand(static_and_runs)
        self.assertEqual(self.check(fake), 0)
        self.assertEqual(len(read_jsonl(self.out / "check" / "report-required-linux.jsonl")), 2)

    def test_dev_windows_is_unsigned_by_design(self) -> None:
        self.packages("windows")
        os.environ.update(WIN_ALL)
        fake = FakeOsCommand(static_and_runs)
        self.assertEqual(self.check(fake, "windows", "dev"), 0)
        self.assertEqual(fake.calls[0].mode, sp.UNSIGNED_BY_DESIGN)

    def test_release_windows_is_enforced(self) -> None:
        self.packages("windows")
        os.environ.update(WIN_ALL)
        fake = FakeOsCommand(static_and_runs)
        self.assertEqual(self.check(fake, "windows", "release"), 0)
        self.assertEqual(fake.calls[0].mode, sp.ENFORCE)

    def test_release_without_secrets_fails(self) -> None:
        for os_name in ("windows", "macos"):
            with self.subTest(os=os_name):
                self.out = self.root / f"out-{os_name}"
                self.packages(os_name)
                self.assertEqual(self.check(FakeOsCommand(static_and_runs), os_name, "release"), 1)
                text = (self.out / "check" / "report.md").read_text(encoding="utf-8")
                self.assertIn("a release build is signed", text)

    def test_dev_macos_is_signed(self) -> None:
        self.packages("macos")
        os.environ.update(MAC_ALL)
        fake = FakeOsCommand(static_and_runs)
        self.assertEqual(self.check(fake, "macos", "dev"), 0)
        self.assertEqual(fake.calls[0].mode, sp.ENFORCE)
        os.environ.pop(f"{sp.SECRET_ENV_PREFIX}TEAM_ID")
        self.out = self.root / "out-unset"
        fake = FakeOsCommand(static_and_runs)
        self.check(fake, "macos", "dev")
        self.assertEqual(fake.calls[0].mode, sp.NOT_CONFIGURED)

    def test_head_sha_defaults_to_the_checkout(self) -> None:
        self.packages("linux")
        fake = FakeOsCommand(static_and_runs)
        with mock.patch.object(cli, "head_commit", return_value=SHA) as head:
            self.run_cli(fake, "linux", "check", "--os", "linux", "--mode", "dev", "--artifacts", str(self.artifacts),
                         "--out", str(self.out), "--subject", str(self.subject), "--tools", str(self.subject))
        head.assert_called_once_with(self.subject)
        self.assertEqual(fake.calls[0].head_sha, SHA)

    def test_strict_fails_a_skip(self) -> None:
        self.packages("linux")
        fake = FakeOsCommand(lambda args: [Record("linux", PACKAGES["linux"][0], "", "elf", "skip", "no tool")])
        self.assertEqual(self.check(fake), 0)
        self.out = self.root / "out-strict"
        self.assertEqual(self.check(fake, "linux", "dev", "--strict"), 1)

    def test_display_version_failure_is_a_fail_record(self) -> None:
        self.packages("linux")
        with mock.patch.object(cli.content, "display_version", side_effect=RuntimeError("bad patch_version")):
            self.assertEqual(self.check(FakeOsCommand(static_and_runs)), 1)
        self.assertIn("bad patch_version", (self.out / "check" / "report.md").read_text(encoding="utf-8"))

    def test_unknown_mode_is_a_usage_error(self) -> None:
        with self.assertRaises(SystemExit) as raised, mock.patch("sys.stderr", io.StringIO()):
            self.check(FakeOsCommand(static_and_runs), "linux", "nightly")
        self.assertEqual(raised.exception.code, 2)


class SmokeTests(CommandTestCase):
    def smoke(self, fake, os_name="linux") -> int:
        return self.run_cli(fake, os_name, "smoke", "--os", os_name, "--artifacts", str(self.artifacts),
                            "--out", str(self.out), "--subject", str(self.subject), "--step-summary", str(self.summary))

    def test_keeps_only_the_runs(self) -> None:
        self.packages("linux")
        fake = FakeOsCommand(static_and_runs)
        self.assertEqual(self.smoke(fake), 0)
        self.assertEqual(fake.calls[0].exec_ok, "true")
        self.assertTrue(fake.calls[0].no_install)
        records = read_jsonl(self.out / "smoke" / "report-linux.jsonl")
        self.assertEqual({r.check for r in records}, {"smoke", "slice"})
        self.assertEqual(len(records), 4)
        self.assertIn("### Checks: linux packages", self.summary.read_text(encoding="utf-8"))

    def test_a_crash_fails(self) -> None:
        self.packages("linux")
        fake = FakeOsCommand(lambda args: [Record("linux", PACKAGES["linux"][0], "", "smoke", "fail", "SIGSEGV")])
        self.assertEqual(self.smoke(fake), 1)

    def test_a_package_that_could_not_be_opened_fails(self) -> None:
        self.packages("linux")
        name = PACKAGES["linux"][0]
        fake = FakeOsCommand(lambda args: [Record("linux", name, "", "elf", "fail", "could not unpack: truncated")])
        self.assertEqual(self.smoke(fake), 1)
        records = read_jsonl(self.out / "smoke" / "report-linux.jsonl")
        failed = [r for r in records if r.artifact == name]
        self.assertEqual(failed[0].status, "fail")
        self.assertIn("truncated", failed[0].reason)

    def test_no_package_fails(self) -> None:
        self.artifacts.mkdir()
        self.assertEqual(self.smoke(FakeOsCommand(lambda args: [])), 1)

    def test_check_and_smoke_reports_stay_apart(self) -> None:
        self.packages("linux")
        fake = FakeOsCommand(static_and_runs)
        self.smoke(fake)
        self.run_cli(fake, "linux", "check", "--os", "linux", "--mode", "dev", "--artifacts", str(self.artifacts),
                     "--out", str(self.out), "--subject", str(self.subject), "--tools", str(self.subject),
                     "--head-sha", SHA)
        check = read_jsonl(self.out / "check" / "report-linux.jsonl")
        self.assertFalse([r for r in check if r.check in ("smoke", "slice")])
        smoke = read_jsonl(self.out / "smoke" / "report-linux.jsonl")
        self.assertEqual({r.check for r in smoke}, {"smoke", "slice"})


if __name__ == "__main__":
    unittest.main()
