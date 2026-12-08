"""Breaker tests for scripts/cosmyx/ci/release.py and release_lib (task T4, decision 0251).

Each test pins a behaviour the release mode must have and that the first
implementation misses. The expected behaviour is cited in each test. GitHub is
a fake and the remote a local bare repository: nothing leaves the machine.
"""

from __future__ import annotations

import json
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import profiles  # noqa: E402
import test_profiles  # noqa: E402
import test_release  # noqa: E402
import test_release_publish as base_publish  # noqa: E402
from release_lib import plan, publish  # noqa: E402

done = base_publish.done


class MarkerInjectionTests(unittest.TestCase):
    def test_a_marker_quoted_in_the_notes_does_not_replace_the_recorded_version(self) -> None:
        # Contract 1.11: the latest recorded version is the marker `publish` writes at the
        # end of the body. The notes come from CHANGELOG.md entries, which may quote the
        # marker (the T4 docs do). profiles.py reads the first marker of the body, so a
        # quoted one wins: a placeholder makes every later profile check fail, a high
        # value blocks every later build.
        for quoted in ("AA.BB.CC.DD", "99.99.99.99"):
            with self.subTest(quoted=quoted):
                notes = ("# CosmoSlice 2.5.2-9\n\n## Build and release\n\n"
                         f"- Releases record `<!-- cosmyx-profile-version: {quoted} -->` in their body.\n")
                body = publish.release_body(notes, "02.01.00.42")
                fake = test_profiles.FakeGh(release={"tag_name": "v2.5.2.9", "body": body})
                try:
                    version, _ = profiles.latest_recorded_version("o/r", fake)
                except profiles.ProfileError as error:
                    self.fail(f"the quoted marker was read instead of the last one: {error}")
                self.assertEqual(str(version), "02.01.00.42")


class AssetBreakerTests(base_publish.AssetCase):
    def test_an_empty_portable_folder_is_refused(self) -> None:
        # Plan section 2 and decision 0251: the release gets the 7 deliverables, each
        # Windows portable folder zipped. An empty portable folder (a failed packaging
        # step, a download that kept only the folder) is zipped and published as an empty
        # archive instead of being refused.
        folder = next(p for p in self.assets.iterdir() if p.name.endswith("_x64_portable"))
        shutil.rmtree(folder)
        folder.mkdir()
        with self.assertRaises(plan.ReleaseError):
            publish.check_assets(publish.find_assets(self.assets))


class StatefulGh:
    """A draft release with assets, answering the gh calls a publish may make."""

    def __init__(self, assets: list[str]) -> None:
        self.assets = list(assets)
        self.exists = True
        self.calls: list[list[str]] = []

    def _release(self) -> dict:
        return {"id": 7, "tag_name": "v2.5.2.9", "draft": True, "prerelease": False, "isDraft": True,
                "isPrerelease": False,
                "assets": [{"id": 100 + i, "name": name, "apiUrl": f"https://api.invalid/assets/{100 + i}",
                            "url": f"https://api.invalid/assets/{100 + i}"} for i, name in enumerate(self.assets)]}

    def __call__(self, args):
        args = list(args)
        self.calls.append(args)
        if args[0] == "api":
            path = next(a for a in args[1:] if a.startswith("repos/") or "/assets/" in a)
            if "/git/ref/tags/" in path:
                return done("{}")
            if "DELETE" in args and "/assets/" in path:
                asset_id = int(path.rstrip("/").rsplit("/", 1)[1])
                self.assets = [a["name"] for a in self._release()["assets"] if a["id"] != asset_id]
                return done()
            if "/releases" in path and self.exists:
                data = self._release()
                return done(json.dumps([data] if path.endswith("/releases") else data))
            raise AssertionError(f"unexpected gh api call {args}")
        if args[:2] == ["release", "view"]:
            return done(json.dumps(self._release())) if self.exists else done(returncode=1, stderr="not found")
        if args[:2] == ["release", "edit"]:
            return done()
        if args[:2] == ["release", "upload"]:
            for name in (Path(a).name for a in args[3:] if not a.startswith("-") and Path(a).is_file()):
                if name not in self.assets:
                    self.assets.append(name)
            return done()
        if args[:2] == ["release", "delete-asset"]:
            self.assets.remove(args[3])
            return done()
        if args[:2] == ["release", "delete"]:
            assert "--cleanup-tag" not in args, "the CI never deletes a tag"
            self.exists, self.assets = False, []
            return done()
        if args[:2] == ["release", "create"]:
            self.exists = True
            self.assets = [Path(a).name for a in args[3:] if not a.startswith("-") and Path(a).is_file()]
            return done()
        raise AssertionError(f"unexpected gh call {args}")


class DraftUpdateBreakerTests(base_publish.AssetCase):
    def test_an_updated_draft_holds_exactly_the_seven_assets(self) -> None:
        # Plan section 2 / decision 0251: the release holds exactly the 7 deliverables.
        # An existing draft (an earlier failed publish of the same tag, with another build
        # suffix) is updated with `upload --clobber`, which keeps its stale assets: the
        # draft ends with 8 files, two DMGs among them.
        stale = "CosmoSlice_Mac_universal_2.5.2-9_0000000.dmg"
        fake = StatefulGh([stale])
        upload = self.base / "upload"
        staged = publish.stage_assets(publish.find_assets(self.assets), upload)
        body = self.base / "body.md"
        body.write_text("notes\n", encoding="utf-8")
        publish.publish("v2.5.2.9", "o/r", body, staged, fake)
        self.assertEqual(sorted(fake.assets), sorted(p.name for p in staged))


class TagReuseBreakerTests(unittest.TestCase):
    """`release.py plan` on a throwaway repository, as in test_release.CliTests."""

    setUp = test_release.CliTests.setUp
    tearDown = test_release.CliTests.tearDown
    configure = test_release.CliTests.configure
    set_display = test_release.CliTests.set_display
    git = staticmethod(test_release.CliTests.git)
    remote_refs = test_release.CliTests.remote_refs
    run_cli = test_release.CliTests.run_cli
    clone = test_release.CliTests.clone

    def test_a_tag_on_a_foreign_commit_above_the_base_is_not_reused(self) -> None:
        # Task T4: "re-run on the same base reuses an existing tag that points to the same
        # commit, otherwise exit 1"; decision 0251: reuse when the tag is on the base or on
        # "its notes commit". The plan only checks that the tagged commit's first parent is
        # the base, so a tag on any commit made on top of the base (here one that changes
        # code, not the notes) is reused, and the release builds that commit.
        (self.root / "README").write_text("not release notes\n", encoding="utf-8")
        self.git(self.root, "checkout", "-q", "-b", "release/2.5.2.9_20261202")
        self.git(self.root, "add", "README")
        self.git(self.root, "commit", "-q", "-m", "foreign")
        self.git(self.root, "tag", "-a", "v2.5.2.9", "-m", "foreign")
        self.git(self.root, "push", "-q", "origin", "release/2.5.2.9_20261202", "v2.5.2.9")
        before = self.remote_refs()
        code, text, _ = self.run_cli("--date", "20261205", "--push", root=self.clone())
        self.assertEqual(code, 1, text)
        self.assertEqual(self.remote_refs(), before)


if __name__ == "__main__":
    unittest.main()
