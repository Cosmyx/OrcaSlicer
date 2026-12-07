"""Tests of the committed logo overlay (T11b): coverage, sizes and derived renders.

The fresh-render test needs the pinned resvg image (linux/amd64 containers in Docker, natively or emulated);
it skips, with the reason, on a host where that image cannot run, and in the cosmyx-prepare action of a build
leg, where it would add a resvg compile to every build.
"""

from __future__ import annotations

import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

COSMYX_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = COSMYX_DIR.parents[1]
if str(COSMYX_DIR) not in sys.path:
    sys.path.insert(0, str(COSMYX_DIR))

from branding import OVERLAY_DIR, file_sha256  # noqa: E402
from branding import manifest as manifest_module  # noqa: E402
from branding.derive import derive, icns, ico  # noqa: E402
from branding_fixture import skip_in_prepare  # noqa: E402

PREFIX = OVERLAY_DIR + "/"
# Upstream SVGs whose CosmoSlice replacement is the square master, not the upstream aspect ratio.
SQUARE_MASTER_EXCEPTIONS: set = set()
# Rows with no source yet: the asset must come from the user (never drawn or approximated here).
EXPECTED_MISSING = {
    "resources/images/OrcaSlicer_horizontal_dark.svg",
    "resources/images/OrcaSlicer_horizontal_light.svg",
    "resources/web/image/logo2.png",
}
# Rows outside the application icon, About dialog and splash screen: not overlaid here, the build keeps
# the Orca file.
NOT_OVERLAID = {
    "resources/images/OrcaSlicer-mac_128px.png",
    "resources/images/OrcaSlicer.icns",
    "resources/images/OrcaSlicerTitle.png",
    "resources/images/OrcaSlicer_154.png",
    "resources/images/OrcaSlicer_154_title.png",
    "resources/images/OrcaSlicer_192px_grayscale.png",
    "resources/images/OrcaSlicer_192px_transparent.png",
    "resources/images/OrcaSlicer_64.png",
    "resources/images/OrcaSlicer_gradient.svg",
    "resources/images/OrcaSlicer_gradient_circle.svg",
    "resources/images/OrcaSlicer_gradient_narrow.svg",
    "resources/images/OrcaSlicer_gray.svg",
    "resources/images/gcode.icns",
    "resources/images/stl.icns",
    "resources/images/studio_logo.svg",
}


def logo_rows() -> list:
    return manifest_module.load(REPO_ROOT).groups["logos"]


def overlaid_paths() -> list:
    """Logo rows that replace the Orca file: they name a Cosmyx image in `src` (decision 0238)."""
    return [row["dest"] for row in logo_rows() if "src" in row]


def overlay_file(dest: str) -> Path:
    """The Cosmyx image a logo row copies over `dest`."""
    (row,) = [row for row in logo_rows() if row["dest"] == dest]
    return manifest_module.src_path(REPO_ROOT, row["src"])


def derived_outputs() -> dict:
    return {entry.output[len(PREFIX) :]: entry for entry in derive.load_manifest(derive.MANIFEST, REPO_ROOT)}


def tracked_upstream_hashes() -> set:
    """sha256 of every tracked file outside the Cosmyx paths, as git stores it (raw bytes)."""
    process = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files", "-s", "--", "resources", "scripts/msix"],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    if process.returncode != 0:
        # git's own text, so a CI failure says why (for example a container
        # workspace git rejects as owned by another user).
        raise AssertionError(f"git ls-files failed ({process.returncode}): {process.stderr.strip()}")
    listing = process.stdout
    hashes = set()
    for line in listing.splitlines():
        path = line.split("\t", 1)[1]
        if re.search(r"\.(png|ico|icns|svg|gif)$", path):
            hashes.add(file_sha256(REPO_ROOT / path))
    return hashes


def svg_ratio(data: bytes) -> float:
    size = manifest_module._svg_size(data)
    width, height = (float(part) for part in size.split("x"))
    return width / height


class LogoRowsTest(unittest.TestCase):
    def test_the_overlay_covers_exactly_the_expected_rows(self) -> None:
        for row in logo_rows():
            with self.subTest(path=row["dest"]):
                self.assertEqual("src" in row, row["dest"] not in EXPECTED_MISSING | NOT_OVERLAID)
                if "src" in row:
                    self.assertTrue(manifest_module.src_path(REPO_ROOT, row["src"]).is_file())

    def test_overlay_svgs_use_only_what_nanosvg_draws(self) -> None:
        # The app draws SVGs with nanosvg, which ignores <clipPath>, <mask> and CSS (<style>, class):
        # clip shapes are painted as plain black fills (a clipped About banner came out as a black
        # box hiding the wordmark) and class colours fall back to black.
        for dest in overlaid_paths():
            if not dest.endswith(".svg"):
                continue
            with self.subTest(path=dest):
                text = overlay_file(dest).read_text(encoding="utf-8")
                self.assertIsNone(re.search(r"<clipPath\b|<mask\b|clip-path=\"url|mask=\"url|<style\b|\sclass=\"", text))

    def test_every_overlay_image_replaces_an_existing_orca_file(self) -> None:
        for path in overlaid_paths():
            with self.subTest(path=path):
                self.assertTrue((REPO_ROOT / path).is_file())

    def test_derived_outputs_have_a_row_and_one_master(self) -> None:
        outputs = derived_outputs()
        self.assertLessEqual(set(outputs), set(overlaid_paths()))
        for entry in outputs.values():
            self.assertEqual(entry.source, PREFIX + "resources/images/OrcaSlicer.svg")

    def test_no_overlay_file_is_an_orca_original(self) -> None:
        upstream = tracked_upstream_hashes()
        for path in overlaid_paths():
            with self.subTest(path=path):
                self.assertNotIn(file_sha256(overlay_file(path)), upstream)

    def test_sizes_match_the_orca_file(self) -> None:
        for path in overlaid_paths():
            overlay = overlay_file(path)
            target = REPO_ROOT / path
            suffix = overlay.suffix.lower()
            with self.subTest(path=path):
                if suffix in (".png", ".ico"):
                    self.assertEqual(manifest_module.image_size(overlay), manifest_module.image_size(target))
                elif suffix == ".icns":
                    sizes = sorted({icns.png_size(payload)[0] for _, payload in icns.parse_icns(overlay.read_bytes())})
                    self.assertEqual(tuple(sizes), icns.REQUIRED_SIZES)
                elif path not in SQUARE_MASTER_EXCEPTIONS:
                    self.assertAlmostEqual(svg_ratio(overlay.read_bytes()), svg_ratio(target.read_bytes()), places=2)

    def test_ico_layout_matches_upstream(self) -> None:
        path = "resources/images/OrcaSlicer.ico"
        entries = ico.parse_ico(overlay_file(path).read_bytes())
        upstream = sorted({size for size, _, _ in ico.parse_ico((REPO_ROOT / path).read_bytes())})
        self.assertEqual([size for size, _, _ in entries], upstream)
        self.assertEqual(
            [kind for size, kind, _ in entries], ["png" if size == 256 else "bmp" for size, _, _ in entries]
        )


class FreshRenderTest(unittest.TestCase):
    @skip_in_prepare("builds the pinned resvg image; runs in cosmyx-checks and `just test-scripts`")
    def test_derived_outputs_equal_a_fresh_render(self) -> None:
        reason = derive.docker_unavailable() if derive.shutil.which("resvg") is None else None
        if reason:
            self.skipTest(f"pinned resvg image unavailable ({reason}); run `just brand-derive-check` where it is")
        if derive.shutil.which("resvg"):
            stale = derive.check(derive.load_manifest(), REPO_ROOT, derive.resvg_renderer())
            self.assertEqual(stale, [])
            return
        result = derive.run_in_docker("check", capture=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(", 0 stale", result.stdout)


class GitFailureTest(unittest.TestCase):
    def test_git_failure_reports_git_message(self) -> None:
        failed = subprocess.CompletedProcess([], 128, stdout="", stderr="fatal: detected dubious ownership\n")
        with mock.patch.object(subprocess, "run", return_value=failed):
            with self.assertRaises(AssertionError) as caught:
                tracked_upstream_hashes()
        self.assertIn("fatal: detected dubious ownership", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
