"""Breaker tests for scripts/cosmyx/ci/profiles.py (task T4, decisions 0249 and 0250).

Each test pins a behaviour the profile checks must have and that the first
implementation misses. The expected behaviour is cited in each test.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import profiles  # noqa: E402
import test_profiles as base  # noqa: E402


class InheritanceBreakerTests(base.TreeCase):
    def test_a_broken_link_shadowed_by_a_duplicate_name_is_reported(self) -> None:
        # Plan section 2: "for every Cosmyx preset, each inherits resolves". Orca installs
        # a vendor's presets in listing order and keeps the first base of a name
        # (PresetBundle::commit_vendor_preset / install.config_maps.emplace), so this
        # first-listed duplicate with a missing parent makes Orca fail the whole vendor
        # ("Can not find inherits"). The check keeps the last file of the name only and
        # never walks the first one.
        path = self.vendor / "process" / "dup_common.json"
        path.write_text(json.dumps({"type": "process", "name": "fdm_process_cosmyx_common",
                                    "inherits": "Missing parent", "instantiation": "false"}, indent="\t") + "\n",
                        encoding="utf-8")
        index = self.index()
        index["process_list"].insert(0, {"name": "fdm_process_cosmyx_common", "sub_path": "process/dup_common.json"})
        self.write_index(index)
        errors = self.inheritance_errors()
        self.assertTrue(any("dup_common.json" in e for e in errors), errors)

    def test_a_child_listed_before_its_parent_is_reported(self) -> None:
        # Plan section 2: each inherits must resolve to a preset "that Orca will load".
        # Orca resolves a parent only from presets already installed earlier in the
        # same list (PresetBundle::install_vendor_entries commits in listing order and
        # resolve_vendor_preset looks the parent up in install.config_maps), so a child
        # listed before its parent fails to load. The check ignores the order.
        index = self.index()
        index["process_list"].reverse()
        self.assertEqual(index["process_list"][0]["name"], "0.20mm Standard @Cosmyx Nova")
        self.write_index(index)
        errors = self.inheritance_errors()
        self.assertTrue(any("fdm_process_cosmyx_common" in e for e in errors), errors)


class EncodingBreakerTests(base.TreeCase):
    def test_check_on_a_non_utf8_index_fails_cleanly(self) -> None:
        # Contract 1.3: "1 the check failed ... No traceback for expected failures".
        # Preset files that are not UTF-8 are reported ("is not UTF-8"); the index
        # itself raises UnicodeDecodeError out of main() instead.
        index_path = self.root / base.INDEX_REL
        index_path.write_bytes(index_path.read_bytes().replace(
            b"Synthetic Cosmyx bundle", "Synth\u00e9tique".encode("latin-1")))
        try:
            code, out, err = self.run_cli("check", "--latest-version", "none")
        except UnicodeDecodeError as error:
            self.fail(f"check raised {error!r} instead of exiting 1 with a message")
        self.assertEqual(code, 1)
        self.assertIn("UTF-8", out + err)


if __name__ == "__main__":
    import unittest

    unittest.main()
