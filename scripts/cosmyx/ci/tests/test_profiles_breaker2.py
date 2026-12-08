"""Breaker tests, round 2, for scripts/cosmyx/ci/profiles.py (task T4, decisions 0249 and 0250).

Each test pins a behaviour the profile checks must have and that the
implementation at the end of round 1 misses. The expected behaviour is cited
in each test.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import test_profiles as base  # noqa: E402


class IndexEntryBreakerTests(base.TreeCase):
    def test_an_index_entry_without_a_name_is_not_a_loaded_parent(self) -> None:
        # Plan section 2: each inherits resolves to a preset "that Orca will load". Orca keeps
        # an index entry only when it has both a name and a sub_path
        # (PresetBundle::parse_vendor_json, get_name_and_subpath: `if (!name.empty() &&
        # !subpath.empty())`), and drops it silently otherwise. Here the process base has
        # lost its "name" in the index: Orca never loads it, so its child fails with
        # "Can not find inherits" and the whole vendor is refused. The check takes the
        # name from the file and passes.
        index = self.index()
        entry = next(e for e in index["process_list"] if e["name"] == "fdm_process_cosmyx_common")
        del entry["name"]
        self.write_index(index)
        errors = self.inheritance_errors()
        self.assertTrue(any("fdm_process_cosmyx_common" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
