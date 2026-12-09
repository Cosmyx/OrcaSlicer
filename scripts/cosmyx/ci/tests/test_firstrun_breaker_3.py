"""Third breaker round on the first real build: the display-test bundle that a
headless self-hosted Mac packs and a GitHub-hosted Mac runs (display_tests.py
run). Each test states the expected behaviour it pins."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import display_tests as dt  # noqa: E402

EXE = "build/arm64/tests/slic3rutils/Release/slic3rutils_tests"


def _add_bytes(tar: tarfile.TarFile, name: str, payload: bytes, mode: int = 0o644) -> None:
    info = tarfile.TarInfo(name)
    info.size, info.mode = len(payload), mode
    tar.addfile(info, io.BytesIO(payload))


def _write(bundle: Path, workspace: str, members) -> None:
    data = {"version": dt.MANIFEST_VERSION, "workspace": workspace,
            "tests": [{"name": "a dialog", "executable": EXE, "args": ["a dialog"], "working_directory": None}]}
    with tarfile.open(bundle, "w") as tar:
        _add_bytes(tar, dt.MANIFEST, json.dumps(data).encode("utf-8"))
        members(tar)


class BundleRunBreakerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.hosted = self.root / "hosted"
        self.hosted.mkdir()
        self.bundle = self.root / "bundle.tar"
        self.calls: list[list[str]] = []
        self._env = {key: os.environ.get(key) for key in ("GITHUB_STEP_SUMMARY", "RUNNER_ENVIRONMENT")}
        os.environ["GITHUB_STEP_SUMMARY"] = str(self.root / "summary.md")

    def tearDown(self) -> None:
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    def run_fake(self, args, **kwargs):
        self.calls.append(list(args))
        return subprocess.CompletedProcess(args, 0, "", "")

    def run_bundle(self, link: bool = False):
        with redirect_stdout(io.StringIO()):
            try:
                return dt.run_bundle(self.bundle, self.hosted, link, self.run_fake)
            except (dt.CosmyxCIError, tarfile.TarError) as error:
                return error

    @unittest.skipIf(os.name == "nt", "extracting a symbolic link needs a privilege on Windows")
    def test_a_symlink_in_the_bundle_never_leads_a_test_outside_the_workspace(self) -> None:
        # Expected: run refuses a bundle whose member is a link leading outside
        # the workspace (as tarfile's "data" filter does), so the manifest's
        # relative-path check cannot be walked around and no program outside
        # the unpacked bundle is started as a "display test". Today the "tar"
        # filter extracts the link and the outside program is run.
        outside = self.root / "outside"
        target = outside / Path(EXE).relative_to("build")
        target.parent.mkdir(parents=True)
        target.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        for linkname in (str(outside), "../outside"):
            with self.subTest(linkname):
                self.calls.clear()
                if (self.hosted / "build").is_symlink():
                    (self.hosted / "build").unlink()

                def members(tar: tarfile.TarFile, linkname: str = linkname) -> None:
                    link = tarfile.TarInfo("build")
                    link.type, link.linkname = tarfile.SYMTYPE, linkname
                    tar.addfile(link)
                _write(self.bundle, "/runner/_work/repo/repo", members)
                result = self.run_bundle()
                started = [call for call in self.calls if call and call[0] != "sudo"]
                self.assertEqual(started, [], f"a program outside the workspace was started: {started}")
                self.assertIsInstance(result, (dt.CosmyxCIError, tarfile.TarError))

    def test_link_build_root_never_runs_sudo_on_a_self_hosted_runner(self) -> None:
        # Expected: --link-build-root creates a root-owned link with sudo only
        # on a GitHub-hosted runner (RUNNER_ENVIRONMENT=github-hosted), a
        # throwaway VM. On a self-hosted runner (the MacBook) it must refuse,
        # without any sudo call, rather than create links in its file system.
        _write(self.bundle, (self.root / "runner" / "_work" / "repo").as_posix(),
               lambda tar: _add_bytes(tar, EXE, b"#!/bin/sh\nexit 0\n", 0o755))
        os.environ["RUNNER_ENVIRONMENT"] = "self-hosted"
        result = self.run_bundle(link=True)
        self.assertEqual([call for call in self.calls if call[0] == "sudo"], [],
                         "sudo ran on a self-hosted runner")
        self.assertIsInstance(result, dt.CosmyxCIError)


if __name__ == "__main__":
    unittest.main()
