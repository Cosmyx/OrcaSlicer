"""Tests for `release.py publish` and release_lib.publish (decision 0251).

Ported from #136 (scripts/cosmyx/tests/test_release_publish.py): the draft
checks and the asset assembly, now on the folder of the build's own run with
the 7 deliverables, and the profile version marker in the body. GitHub is a
fake: nothing is created.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI_DIR))

import profiles  # noqa: E402
import release  # noqa: E402
from release_lib import plan, publish  # noqa: E402

VER = "2.5.2-9_4a8748a"
# One subfolder per downloaded artifact, as actions/download-artifact lays them out.
ARTIFACTS = {
    f"CosmoSlice_Mac_universal_{VER}/CosmoSlice_Mac_universal_{VER}.dmg": b"dmg",
    f"CosmoSlice_Windows_{VER}_x64/CosmoSlice_Windows_Installer_{VER}_x64.exe": b"exe x64",
    f"CosmoSlice_Windows_{VER}_arm64/CosmoSlice_Windows_Installer_{VER}_arm64.exe": b"exe arm64",
    f"CosmoSlice_Windows_{VER}_x64_portable/CosmoSlice.exe": b"app x64",
    f"CosmoSlice_Windows_{VER}_x64_portable/resources/profiles/Cosmyx.json": b"{}",
    f"CosmoSlice_Windows_{VER}_arm64_portable/CosmoSlice.exe": b"app arm64",
    f"CosmoSlice_Linux_ubuntu_2404_{VER}/CosmoSlice_Linux_ubuntu_2404_{VER}.AppImage": b"appimage x64",
    f"CosmoSlice_Linux_ubuntu_2404_aarch64_{VER}/CosmoSlice_Linux_ubuntu_2404_aarch64_{VER}.AppImage": b"arm",
}


def done(stdout: str = "", returncode: int = 0, stderr: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


class FakeGh:
    """Answers the gh calls of publish() from a small in-memory state."""

    def __init__(self, tag_exists: bool = True, release: dict | None = None, fail_on: str | None = None) -> None:
        self.tag_exists = tag_exists
        self.release = release
        self.fail_on = fail_on
        self.calls: list[list[str]] = []
        self.bodies: list[str] = []

    def __call__(self, args):
        args = list(args)
        self.calls.append(args)
        if "--notes-file" in args:
            self.bodies.append(Path(args[args.index("--notes-file") + 1]).read_text(encoding="utf-8"))
        if self.fail_on and args[:2] == ["release", self.fail_on]:
            return done(returncode=1, stderr="HTTP 422")
        if args[0] == "api" and "/git/ref/tags/" in args[1]:
            return done("{}") if self.tag_exists else done(returncode=1, stderr="gh: Not Found (HTTP 404)")
        if args[:2] == ["release", "view"]:
            return done(json.dumps(self.release)) if self.release is not None else done(returncode=1,
                                                                                       stderr="release not found")
        if args[:2] in (["release", "create"], ["release", "edit"], ["release", "upload"]):
            return done()
        raise AssertionError(f"unexpected gh call {args}")


class AssetCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.assets = self.base / "assets"
        for relative, data in ARTIFACTS.items():
            path = self.assets / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.notes = self.base / "v2.5.2.9.md"
        self.notes.write_text("# CosmoSlice 2.5.2-9\n\nBased on OrcaSlicer 2.5.2.\n", encoding="utf-8")
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        for name in ("GITHUB_STEP_SUMMARY", "GITHUB_OUTPUT", "GITHUB_REPOSITORY"):
            os.environ.pop(name, None)

    def tearDown(self) -> None:
        self.env.stop()
        self.tmp.cleanup()


class AssembleTests(AssetCase):
    def test_the_seven_deliverables_are_found(self) -> None:
        assets = publish.find_assets(self.assets)
        publish.check_assets(assets)
        self.assertEqual(sorted((a.kind, a.name) for a in assets), sorted([
            ("macOS DMG", f"CosmoSlice_Mac_universal_{VER}.dmg"),
            ("Windows installer", f"CosmoSlice_Windows_Installer_{VER}_x64.exe"),
            ("Windows installer", f"CosmoSlice_Windows_Installer_{VER}_arm64.exe"),
            ("Windows portable", f"CosmoSlice_Windows_{VER}_x64_portable.zip"),
            ("Windows portable", f"CosmoSlice_Windows_{VER}_arm64_portable.zip"),
            ("Linux AppImage", f"CosmoSlice_Linux_ubuntu_2404_{VER}.AppImage"),
            ("Linux AppImage", f"CosmoSlice_Linux_ubuntu_2404_aarch64_{VER}.AppImage"),
        ]))

    def test_a_missing_os_refuses(self) -> None:
        for path in self.assets.glob("CosmoSlice_Linux_*"):
            for child in path.iterdir():
                child.unlink()
            path.rmdir()
        with self.assertRaisesRegex(plan.ReleaseError, r"found 5 \(Linux AppImage: 0 \(expected 2\)\)"):
            publish.check_assets(publish.find_assets(self.assets))

    def test_an_extra_file_of_a_kind_refuses(self) -> None:
        (self.assets / "extra").mkdir()
        (self.assets / "extra" / "Other.dmg").write_bytes(b"x")
        with self.assertRaisesRegex(plan.ReleaseError, "macOS DMG: 2"):
            publish.check_assets(publish.find_assets(self.assets))

    def test_the_same_name_twice_refuses(self) -> None:
        source = next(self.assets.rglob("*_x64.exe"))
        (self.assets / "copy").mkdir()
        (self.assets / "copy" / source.name).write_bytes(b"x")
        (next(self.assets.rglob("*_arm64.exe"))).unlink()
        with self.assertRaisesRegex(plan.ReleaseError, "same file name twice"):
            publish.check_assets(publish.find_assets(self.assets))

    def test_no_assets_folder(self) -> None:
        with self.assertRaisesRegex(plan.ReleaseError, "does not exist"):
            publish.find_assets(self.base / "nowhere")

    def test_portable_folders_are_zipped_with_their_content(self) -> None:
        staged = publish.stage_assets(publish.find_assets(self.assets), self.base / "upload")
        self.assertEqual(len(staged), 7)
        archive = self.base / "upload" / f"CosmoSlice_Windows_{VER}_x64_portable.zip"
        with zipfile.ZipFile(archive) as opened:
            self.assertEqual(sorted(opened.namelist()), ["CosmoSlice.exe", "resources/", "resources/profiles/",
                                                         "resources/profiles/Cosmyx.json"])
        dmg = self.base / "upload" / f"CosmoSlice_Mac_universal_{VER}.dmg"
        self.assertEqual(dmg.read_bytes(), b"dmg")


class BodyTests(unittest.TestCase):
    def test_the_body_ends_with_the_marker_profiles_reads_back(self) -> None:
        body = publish.release_body("# Notes\n\n- a\n\n\n", "02.01.00.42")
        self.assertTrue(body.endswith("- a\n\n<!-- cosmyx-profile-version: 02.01.00.42 -->\n"))
        fake = lambda args: done(json.dumps({"tag_name": "v2.5.2.9", "body": body}))  # noqa: E731
        version, _ = profiles.latest_recorded_version("o/r", fake)
        self.assertEqual(str(version), "02.01.00.42")

    def test_title(self) -> None:
        self.assertEqual(publish.release_title("v2.5.2.9"), "CosmoSlice 2.5.2-9")


class PublishTests(AssetCase):
    def files(self) -> list[Path]:
        return publish.stage_assets(publish.find_assets(self.assets), self.base / "upload")

    def body(self) -> Path:
        path = self.base / "body.md"
        path.write_text("body\n", encoding="utf-8")
        return path

    def test_creates_the_draft_on_the_existing_tag(self) -> None:
        fake = FakeGh()
        files = self.files()
        result = publish.publish("v2.5.2.9", "Cosmyx/OrcaSlicer", self.body(), files, fake)
        self.assertEqual(result, "created draft release v2.5.2.9")
        create = fake.calls[-1]
        self.assertEqual(create[:3], ["release", "create", "v2.5.2.9"])
        for flag in ("--draft", "--verify-tag"):
            self.assertIn(flag, create)
        self.assertEqual(create[create.index("--title") + 1], "CosmoSlice 2.5.2-9")
        self.assertEqual(create[create.index("--repo") + 1], "Cosmyx/OrcaSlicer")
        self.assertEqual(sorted(a for a in create if a.endswith((".dmg", ".exe", ".zip", ".AppImage"))),
                         sorted(str(f) for f in files))
        self.assertEqual(fake.calls[0], ["api", "repos/Cosmyx/OrcaSlicer/git/ref/tags/v2.5.2.9"])

    def test_without_repo_gh_uses_the_checkout(self) -> None:
        fake = FakeGh()
        publish.publish("v2.5.2.9", "", self.body(), self.files(), fake)
        self.assertEqual(fake.calls[0][1], "repos/{owner}/{repo}/git/ref/tags/v2.5.2.9")
        self.assertNotIn("--repo", fake.calls[-1])

    def test_an_existing_draft_gets_the_new_body_and_assets(self) -> None:
        fake = FakeGh(release={"isDraft": True, "isPrerelease": False})
        result = publish.publish("v2.5.2.9", "o/r", self.body(), self.files(), fake)
        self.assertEqual(result, "updated draft release v2.5.2.9")
        self.assertEqual([c[:2] for c in fake.calls[2:]], [["release", "edit"], ["release", "upload"]])
        self.assertIn("--clobber", fake.calls[-1])

    def test_a_published_release_is_refused(self) -> None:
        fake = FakeGh(release={"isDraft": False, "isPrerelease": False})
        with self.assertRaisesRegex(plan.ReleaseError, "already published"):
            publish.publish("v2.5.2.9", "o/r", self.body(), self.files(), fake)
        self.assertFalse(any(c[:2] in (["release", "create"], ["release", "upload"]) for c in fake.calls))

    def test_a_pre_release_is_refused(self) -> None:
        with self.assertRaisesRegex(plan.ReleaseError, "pre-release"):
            publish.publish("v2.5.2.9", "o/r", self.body(), self.files(),
                            FakeGh(release={"isDraft": True, "isPrerelease": True}))

    def test_a_missing_tag_is_refused_and_no_tag_is_created(self) -> None:
        fake = FakeGh(tag_exists=False)
        with self.assertRaisesRegex(plan.ReleaseError, "does not exist on GitHub"):
            publish.publish("v2.5.2.9", "o/r", self.body(), self.files(), fake)
        self.assertEqual(len(fake.calls), 1)

    def test_a_gh_failure_is_reported(self) -> None:
        with self.assertRaisesRegex(plan.ReleaseError, "creating draft release v2.5.2.9 failed: HTTP 422"):
            publish.publish("v2.5.2.9", "o/r", self.body(), self.files(), FakeGh(fail_on="create"))


class ReleaseLinksTests(unittest.TestCase):
    def test_links_of_the_draft(self) -> None:
        fake = FakeGh(release={"url": "https://github.com/o/r/releases/tag/untagged-1", "assets": [
            {"name": "b.exe", "url": "https://github.com/o/r/releases/download/untagged-1/b.exe"},
            {"name": "a.dmg", "url": "https://github.com/o/r/releases/download/untagged-1/a.dmg"}, {"size": 3}]})
        links = publish.release_links("v2.5.2.9", "o/r", fake)
        self.assertEqual(fake.calls[0], ["release", "view", "v2.5.2.9", "--repo", "o/r", "--json", "url,assets"])
        self.assertEqual(links["url"], "https://github.com/o/r/releases/tag/untagged-1")
        self.assertEqual([a["name"] for a in links["assets"]], ["a.dmg", "b.exe"])

    def test_unreadable_draft_gives_none(self) -> None:
        self.assertIsNone(publish.release_links("v1", "o/r", FakeGh()))
        self.assertIsNone(publish.release_links("v1", "o/r", FakeGh(release={"assets": []})))

        def garbage(args):
            return done("not json")
        self.assertIsNone(publish.release_links("v1", "o/r", garbage))


class CliTests(AssetCase):
    def run_cli(self, *extra: str, fake: FakeGh | None = None, version: str = "02.01.00.42",
                tag: str = "v2.5.2.9") -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out):
            code = release.main(["publish", "--tag", tag, "--assets-dir", str(self.assets), "--notes",
                                 str(self.notes), "--profile-version", version, "--repo", "o/r", *extra],
                                gh_run=fake or FakeGh())
        return code, out.getvalue()

    def test_publish_sends_notes_and_marker(self) -> None:
        fake = FakeGh()
        summary = self.base / "summary.md"
        with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}):
            code, text = self.run_cli(fake=fake)
        self.assertEqual(code, 0, text)
        self.assertEqual(fake.bodies, ["# CosmoSlice 2.5.2-9\n\nBased on OrcaSlicer 2.5.2.\n\n"
                                       "<!-- cosmyx-profile-version: 02.01.00.42 -->\n"])
        report = summary.read_text(encoding="utf-8")
        self.assertIn("### Publish: CosmoSlice 2.5.2-9", report)
        self.assertIn("Cosmyx profile version: 02.01.00.42", report)
        self.assertEqual(report.count("\n- Windows portable:"), 2)

    def test_publish_outputs_the_draft_links_for_the_notification(self) -> None:
        fake = FakeGh(release={"isDraft": True, "isPrerelease": False, "assets": [],
                               "url": "https://github.com/o/r/releases/tag/untagged-1"})
        output = self.base / "output.txt"
        with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}):
            code, text = self.run_cli(fake=fake)
        self.assertEqual(code, 0, text)
        lines = output.read_text(encoding="utf-8").splitlines()
        self.assertIn("release_url=https://github.com/o/r/releases/tag/untagged-1", lines)
        self.assertIn("release_assets=[]", lines)

    def test_unreadable_draft_only_warns(self) -> None:
        code, text = self.run_cli(fake=FakeGh())
        self.assertEqual(code, 0, text)
        self.assertIn("::warning::Could not read back the draft release", text)

    def test_dry_run_calls_nothing(self) -> None:
        fake = FakeGh()
        code, text = self.run_cli("--dry-run", fake=fake)
        self.assertEqual(code, 0, text)
        self.assertEqual(fake.calls, [])
        self.assertIn("Dry run: draft release v2.5.2.9 not created", text)

    def test_dry_run_still_checks_the_assets(self) -> None:
        next(self.assets.rglob("*.dmg")).unlink()
        code, text = self.run_cli("--dry-run")
        self.assertEqual(code, 1)
        self.assertIn("macOS DMG: 0", text)

    def test_bad_inputs_are_refused_before_github(self) -> None:
        for kwargs in ({"version": "2.1.0.1"}, {"tag": "v2.5.2"}):
            with self.subTest(kwargs=kwargs):
                fake = FakeGh()
                code, text = self.run_cli(fake=fake, **kwargs)
                self.assertEqual(code, 1)
                self.assertIn("::error::", text)
                self.assertEqual(fake.calls, [])

    def test_missing_notes_are_refused(self) -> None:
        self.notes.unlink()
        code, text = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("notes file", text)


if __name__ == "__main__":
    unittest.main()
