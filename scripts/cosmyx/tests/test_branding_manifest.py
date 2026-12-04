"""Tests of the branding manifest: paths, hex rule, discovery, sync,
validation, older table formats, review tables and the ref policy."""

from __future__ import annotations

import json
import struct
import unittest

from branding_fixture import (
    REPO_ROOT,
    TreeCase,
    branding,
    manifest,
    png,
    read,
    render,
    svg,
    write,
)


def rows_by_path(root):
    return {row["path"]: (group, row) for group, row in manifest.load(root).rows()}


class PathRuleTest(unittest.TestCase):
    def test_rejects_unsafe_paths(self) -> None:
        for bad in ("", "/etc/passwd", "C:/x.svg", "C:x.svg", "a\\b.svg", "../x.svg", "a/../b.svg", "a//b", "a/./b", "a/"):
            with self.subTest(path=bad):
                with self.assertRaises(branding.BrandingError):
                    branding.check_relative(bad)

    def test_accepts_relative_posix_paths(self) -> None:
        for good in ("x.svg", "resources/images/a b.svg", "resources/web/\u00e9t\u00e9.svg"):
            self.assertEqual(branding.check_relative(good), good)

    def test_cosmyx_paths(self) -> None:
        self.assertTrue(branding.is_cosmyx_path("cosmyx-src/branding/colours.json"))
        self.assertTrue(branding.is_cosmyx_path("src/slic3r/GUI/Cosmyx/ColorMode.cpp"))
        self.assertTrue(branding.is_cosmyx_path("resources/images/menu_add_part_cosmyx.svg"))
        self.assertFalse(branding.is_cosmyx_path("src/slic3r/GUI/Plater.cpp"))


class HexRuleTest(unittest.TestCase):
    def test_forms_and_case(self) -> None:
        text = 'fill="#009688" style="fill:#26a69a" stop-color="#00675B80" x="#0096889"'
        self.assertEqual(branding.find_hexes(text), ["#009688", "#26A69A", "#00675B"])

    def test_skips_references_and_base64(self) -> None:
        text = 'href="#009688" xlink:href="#26A69A" fill="url(#00675B)" mask="url( '#52C7B8')"'
        self.assertEqual(branding.find_hexes(text), [])

    def test_family(self) -> None:
        for teal in ("#009688", "#26A69A", "#00675B", "#52C7B8", "#E5F0EE", "#223C3C"):
            self.assertTrue(branding.in_family(teal), teal)
        for other in ("#00AE42", "#1F8EEA", "#808080", "#8000FF", "#283232", "#000000"):
            self.assertFalse(branding.in_family(other), other)

    def test_text_hash_ignores_crlf(self) -> None:
        self.assertEqual(branding.content_sha256(b"a\r\nb\n", "svg"), branding.content_sha256(b"a\nb\n", "svg"))
        self.assertNotEqual(branding.content_sha256(b"a\r\nb\n", "png"), branding.content_sha256(b"a\nb\n", "png"))


class RefPolicyTest(unittest.TestCase):
    def test_kinds(self) -> None:
        cases = [
            ({}, "development"),
            ({"GITHUB_REF": "refs/heads/DEV"}, "development"),
            ({"GITHUB_REF": "refs/heads/MIXED"}, "development"),
            ({"GITHUB_REF": "refs/heads/release/2.6"}, "release"),
            ({"GITHUB_REF": "refs/tags/v2.6.0-8"}, "release"),
            ({"GITHUB_EVENT_NAME": "pull_request", "GITHUB_REF": "refs/pull/3/merge", "GITHUB_BASE_REF": "release/2.6"}, "development"),
            ({"COSMYX_BRAND_REF": "refs/tags/v1", "GITHUB_REF": "refs/heads/DEV"}, "release"),
        ]
        for env, expected in cases:
            with self.subTest(env=env):
                self.assertEqual(branding.ref_kind(env), expected)


class ImageSizeTest(TreeCase):
    def test_sizes(self) -> None:
        ico = b"\x00\x00\x01\x00" + struct.pack("<H", 2) + bytes([16, 16]) + b"\x00" * 14 + bytes([0, 0]) + b"\x00" * 14
        gif = b"GIF89a" + struct.pack("<HH", 7, 9)
        cases = {
            "a.png": (png(3, 5), "3x5"),
            "a.ico": (ico, "16,256"),
            "a.gif": (gif, "7x9"),
            "a.icns": (b"icns\x00\x00\x00\x08", "multi"),
            "a.svg": ('<svg width="10" height="12.5"></svg>', "10x12.5"),
            "b.svg": (svg("#000", 24), "24x24"),
        }
        for name, (content, expected) in cases.items():
            with self.subTest(name=name):
                self.assertEqual(manifest.image_size(write(self.root, f"sizes/{name}", content)), expected)


# A row as the older tables (and the branches that still ship them) write it.
OLD_ROW = {
    "path": "resources/images/apple.svg",
    "format": "svg",
    "size": "16x16",
    "usage": "icon",
    "kind": "recolour",
    "source": "candidate",
    "source_ref": "abc",
    "status": "to-validate",
    "upstream_sha256": "0" * 64,
    "override_sha256": "1" * 64,
}


class SyncTest(TreeCase):
    def test_discovery_groups_and_minimal_rows(self) -> None:
        rows = rows_by_path(self.root)
        expected = {
            "resources/images/OrcaSlicer.svg": "logos",
            "resources/images/OrcaSlicer_32px.png": "logos",
            "scripts/msix/assets/StoreLogo.png": "logos",
            "resources/images/apple.svg": "icons-a-m",
            "resources/images/zebra.svg": "icons-n-z",
            "resources/web/img/check_g.svg": "web",
        }
        self.assertEqual({path: group for path, (group, _) in rows.items()}, expected)
        for path, (_, row) in rows.items():
            self.assertEqual(row, {"path": path})
        self.assertEqual(manifest.validate(self.root), [])

    def test_sync_is_deterministic(self) -> None:
        before = {group: read(self.root, f"{branding.MANIFEST_DIR}/{group}.json") for group in branding.GROUPS}
        tables = {group: read(self.root, f"{branding.TABLES_DIR}/{group}.md") for group in branding.GROUPS}
        stats = self.sync()
        self.assertEqual((stats["added"], stats["dropped"]), (0, 0))
        for group in branding.GROUPS:
            self.assertEqual(read(self.root, f"{branding.MANIFEST_DIR}/{group}.json"), before[group])
            self.assertEqual(read(self.root, f"{branding.TABLES_DIR}/{group}.md"), tables[group])
        self.assertTrue(before["logos"].endswith(b"\n"))
        self.assertNotIn(b"\r", before["logos"])

    def test_older_rows_are_kept_as_written(self) -> None:
        current = manifest.load(self.root)
        current.groups["icons-a-m"] = [dict(OLD_ROW)]
        manifest.save(self.root, current)
        self.sync()
        self.assertEqual(rows_by_path(self.root)["resources/images/apple.svg"][1], OLD_ROW)

    def test_drops_rows_without_target_or_overlay(self) -> None:
        self.add_overlay("resources/images/zebra.svg", svg("#8000FF"))
        (self.root / "resources/images/apple.svg").unlink()
        (self.root / "resources/images/zebra.svg").unlink()
        stats = self.sync()
        self.assertEqual(stats["dropped"], 1)
        rows = rows_by_path(self.root)
        self.assertNotIn("resources/images/apple.svg", rows)
        # A row with an overlay file stays: apply skips it while the target is absent.
        self.assertIn("resources/images/zebra.svg", rows)

    def test_keeps_a_row_whose_image_is_no_longer_teal(self) -> None:
        write(self.root, "resources/images/zebra.svg", svg("#808080"))
        self.assertEqual(self.sync()["dropped"], 0)
        self.assertIn("resources/images/zebra.svg", rows_by_path(self.root))

    def test_overlay_file_gets_a_minimal_row(self) -> None:
        self.add_overlay("resources/images/OrcaSlicer_new.svg", svg("#8000FF", 8))
        group, row = rows_by_path(self.root)["resources/images/OrcaSlicer_new.svg"]
        self.assertEqual((group, row), ("logos", {"path": "resources/images/OrcaSlicer_new.svg"}))


class TableValidationTest(TreeCase):
    def edit(self, group, change) -> None:
        path = self.root / branding.MANIFEST_DIR / f"{group}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        change(data)
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    def assert_problem(self, text: str) -> None:
        problems = manifest.validate(self.root)
        self.assertTrue(any(text in problem for problem in problems), problems)

    def test_unsorted_rows(self) -> None:
        self.edit("logos", lambda data: data["rows"].reverse())
        self.assert_problem("not sorted")

    def test_duplicate_across_groups(self) -> None:
        row = rows_by_path(self.root)["resources/images/apple.svg"][1]
        self.edit("logos", lambda data: data["rows"].append(dict(row, path="resources/images/apple.svg")))
        self.assert_problem("is listed in")

    def test_older_fields_are_accepted_and_ignored(self) -> None:
        # Tables written before rows were reduced to `path` keep loading,
        # whatever their status, hashes or other fields say.
        for status in ("missing", "to-validate", "validated", "anything"):
            with self.subTest(status=status):
                self.edit("icons-a-m", lambda data: data["rows"].__setitem__(0, dict(OLD_ROW, status=status)))
                self.assertEqual(manifest.validate(self.root), [])
                self.assertEqual(manifest.load(self.root).by_path()["resources/images/apple.svg"][1]["status"], status)

    def test_row_needs_a_path(self) -> None:
        self.edit("web", lambda data: data["rows"][0].pop("path"))
        self.assert_problem("non-empty string")

    def test_wrong_group(self) -> None:
        self.edit("icons-n-z", lambda data: data["rows"][0].update(path="resources/images/b.svg"))
        self.assert_problem("belongs to group icons-a-m")

    def test_unsafe_path(self) -> None:
        self.edit("logos", lambda data: data["rows"][0].update(path="../evil.svg"))
        self.assert_problem("'..'")

    def test_crlf_checkout_is_valid(self) -> None:
        # A Windows checkout (core.autocrlf) turns the committed LF into CRLF.
        for group in branding.GROUPS:
            path = self.root / branding.MANIFEST_DIR / f"{group}.json"
            path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
            table = render.table_path(self.root, group)
            table.write_bytes(table.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(manifest.validate(self.root), [])
        self.assertEqual(render.stale(self.root, manifest.load(self.root)), [])

    def test_missing_group_file(self) -> None:
        (self.root / branding.MANIFEST_DIR / "web.json").unlink()
        self.assert_problem("web.json is missing")


class ReviewTableTest(TreeCase):
    def test_shows_replaced_and_kept_rows(self) -> None:
        self.add_overlay("resources/images/apple.svg", svg("#8000FF"))
        text = read(self.root, f"{branding.TABLES_DIR}/icons-a-m.md").decode("utf-8")
        self.assertIn("| `resources/images/apple.svg` | Cosmyx image | - |", text)
        self.assertIn("Rows: 1 (1 replaced by a Cosmyx image, 0 kept).", text)
        logos = read(self.root, f"{branding.TABLES_DIR}/logos.md").decode("utf-8")
        self.assertIn("| `resources/images/OrcaSlicer.svg` | OrcaSlicer image kept | - |", logos)
        self.assertNotIn("status", logos.lower())

    def test_usage_of_older_rows_is_shown(self) -> None:
        current = manifest.load(self.root)
        current.groups["icons-a-m"] = [dict(OLD_ROW)]
        manifest.save(self.root, current)
        render.write(self.root, manifest.load(self.root))
        text = read(self.root, f"{branding.TABLES_DIR}/icons-a-m.md").decode("utf-8")
        self.assertIn("| `resources/images/apple.svg` | OrcaSlicer image kept | icon |", text)


class CommittedTablesTest(unittest.TestCase):
    """The tables committed in this repository."""

    def test_valid_and_rendered(self) -> None:
        self.assertEqual(manifest.validate(REPO_ROOT), [])
        self.assertEqual(render.stale(REPO_ROOT, manifest.load(REPO_ROOT)), [])


if __name__ == "__main__":
    unittest.main()
