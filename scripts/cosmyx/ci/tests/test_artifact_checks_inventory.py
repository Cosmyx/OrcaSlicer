"""inventory: artifact families, the required set and the build tag in names."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from artifact_checks import inventory  # noqa: E402

SHA = "aa9dac8f0123456789abcdef0123456789abcdef"
TAG = "2.6.0-dev-8_aa9dac8"
EXPECTATIONS = inventory.load_expectations()

# Every name the Cosmyx build uploads (plus the per-arch macOS names older
# builds made), with the family it must land in.
NAMES = {
    f"OrcaSlicer_Windows_{TAG}_x64_portable": ("windows-portable", "x64"),
    f"OrcaSlicer_Windows_{TAG}_arm64_portable": ("windows-portable", "arm64"),
    f"OrcaSlicer_Windows_{TAG}_x64": ("windows-installer", "x64"),
    f"OrcaSlicer_Windows_{TAG}_arm64": ("windows-installer", "arm64"),
    f"OrcaSlicer_Windows_{TAG}_x64_msvc": ("windows-installer", "x64"),
    f"OrcaSlicer_Mac_universal_{TAG}": ("mac-universal", ""),
    f"OrcaSlicer_Mac_arm64_{TAG}": ("mac-arm64", ""),
    f"OrcaSlicer_Mac_x86_64_{TAG}": ("mac-x86_64", ""),
    f"OrcaSlicer_Mac_bundle_arm64_{SHA}": ("mac-bundle", ""),
    f"OrcaSlicer_Linux_ubuntu_2404_{TAG}": ("linux-appimage", "x86_64"),
    f"OrcaSlicer_Linux_ubuntu_2404_aarch64_{TAG}": ("linux-appimage", "aarch64"),
}

# What the Cosmyx build no longer uploads (MSIX, profile validators): such a
# name is not an artifact the checks know, never a Windows installer.
DROPPED = (
    f"OrcaSlicer_Windows_MSIX_{TAG}_x64",
    f"CosmoSlice_Windows_MSIX_{TAG}_arm64",
    f"OrcaSlicer_profile_validator_Windows_{TAG}",
    f"OrcaSlicer_profile_validator_Mac_universal_DMG_{TAG}",
    f"OrcaSlicer_profile_validator_Linux_ubuntu_2404_{TAG}",
)

# The same names under the CosmoSlice product name.
COSMO_NAMES = {name.replace("OrcaSlicer_", "CosmoSlice_", 1): spec for name, spec in NAMES.items()}

# The seven artifacts of a build of every OS.
SEVEN = [
    f"CosmoSlice_Windows_{TAG}_x64_portable", f"CosmoSlice_Windows_{TAG}_x64",
    f"CosmoSlice_Windows_{TAG}_arm64_portable", f"CosmoSlice_Windows_{TAG}_arm64",
    f"CosmoSlice_Mac_universal_{TAG}",
    f"CosmoSlice_Linux_ubuntu_2404_{TAG}", f"CosmoSlice_Linux_ubuntu_2404_aarch64_{TAG}",
]


def api(names: list[str]) -> list[dict]:
    return [{"id": index + 1, "name": name, "expired": False} for index, name in enumerate(names)]


def run(branch: str = "DEV", event: str = "workflow_dispatch", conclusion: str = "success") -> dict:
    return {"head_branch": branch, "event": event, "conclusion": conclusion, "head_sha": SHA,
            "repository": {"full_name": "Cosmyx/OrcaSlicer"}, "head_repository": {"full_name": "Cosmyx/OrcaSlicer"}}


class ClassifyTests(unittest.TestCase):
    def test_every_uploaded_name_has_its_family(self) -> None:
        for name, (family, arch) in NAMES.items():
            with self.subTest(name=name):
                found = inventory.classify(name, EXPECTATIONS)
                self.assertIsNotNone(found)
                self.assertEqual((found.family, found.arch), (family, arch))

    def test_every_cosmoslice_name_has_its_family(self) -> None:
        for name, (family, arch) in COSMO_NAMES.items():
            with self.subTest(name=name):
                found = inventory.classify(name, EXPECTATIONS)
                self.assertIsNotNone(found)
                self.assertEqual((found.family, found.arch, found.tag or TAG), (family, arch, TAG))

    def test_dropped_artifacts_are_unknown(self) -> None:
        for name in DROPPED:
            with self.subTest(name=name):
                self.assertIsNone(inventory.classify(name, EXPECTATIONS))

    def test_expectations_name_no_dropped_family(self) -> None:
        ids = {spec["id"] for spec in EXPECTATIONS["families"]}
        self.assertFalse(ids & {"windows-msix", "windows-validator", "mac-validator", "linux-validator"})
        self.assertNotIn("OrcaSlicer_profile_validator.exe", EXPECTATIONS["windows"]["own_names"])

    def test_other_prefixes_are_unknown(self) -> None:
        for name in (f"Cosmoslice_Windows_{TAG}_x64", f"XCosmoSlice_Mac_universal_{TAG}",
                     f"CosmoSlice-Linux-flatpak_{TAG}_x86_64.flatpak"):
            with self.subTest(name=name):
                self.assertIsNone(inventory.classify(name, EXPECTATIONS))

    def test_msvc_flag_and_tag(self) -> None:
        found = inventory.classify(f"OrcaSlicer_Windows_{TAG}_x64_msvc", EXPECTATIONS)
        self.assertTrue(found.msvc)
        self.assertEqual(found.tag, TAG)

    def test_unknown_names(self) -> None:
        for name in (f"{SHA}-tests-linux-x86_64", "PDB", "generate_system_cache_Linux_ubuntu_2404_x"):
            with self.subTest(name=name):
                self.assertIsNone(inventory.classify(name, EXPECTATIONS))

    def test_inventory_groups_by_os_and_drops_ignored(self) -> None:
        found = inventory.inventory(api(list(NAMES) + list(DROPPED)), EXPECTATIONS)
        self.assertEqual(len(found["windows"]), 5)
        self.assertEqual(len(found["macos"]), 3)
        self.assertEqual(len(found["linux"]), 2)
        self.assertNotIn("mac-bundle", {a.family for a in found["macos"]})


class RequiredTests(unittest.TestCase):
    def statuses(self, build: dict, names: list[str]) -> dict[str, str]:
        found = inventory.inventory(api(names), EXPECTATIONS)
        return {r.artifact: r.status for r in inventory.required_records(build, found, EXPECTATIONS)}

    def test_required_set_is_the_seven_artifacts(self) -> None:
        self.assertEqual(len(EXPECTATIONS["required"]["artifacts"]), 7)
        self.assertEqual(sorted(self.statuses(run(), SEVEN).values()), ["pass"] * 7)

    def test_any_branch_is_checked(self) -> None:
        for branch in ("DEV", "release/2.6", "integration/v2.5.2", "feature/x"):
            with self.subTest(branch=branch):
                self.assertEqual(sorted(self.statuses(run(branch), SEVEN).values()), ["pass"] * 7)

    def test_missing_required_fails(self) -> None:
        # The universal DMG is the only macOS artifact: without it macOS was
        # not built (test_os_not_built_is_skipped).
        for missing in [n for n in SEVEN if "_Mac_" not in n]:
            with self.subTest(missing=missing):
                statuses = self.statuses(run(), [n for n in SEVEN if n != missing])
                self.assertEqual(list(statuses.values()).count("fail"), 1)

    def test_os_not_built_is_skipped(self) -> None:
        linux_only = [n for n in SEVEN if "_Linux_" in n]
        records = inventory.required_records(run(), inventory.inventory(api(linux_only), EXPECTATIONS), EXPECTATIONS)
        by_os = {}
        for record in records:
            by_os.setdefault(record.os, set()).add(record.status)
        self.assertEqual(by_os, {"windows": {"skip"}, "macos": {"skip"}, "linux": {"pass"}})

    def test_no_artifact_at_all_fails(self) -> None:
        self.assertEqual(set(self.statuses(run(), []).values()), {"fail"})

    def test_mixed_prefixes_pass(self) -> None:
        names = [n.replace("CosmoSlice_", "OrcaSlicer_", 1) if "_Mac_" in n else n for n in SEVEN]
        self.assertEqual(sorted(self.statuses(run(), names).values()), ["pass"] * 7)

    def test_two_packages_in_one_slot_fail_naming_both(self) -> None:
        orca = f"OrcaSlicer_Windows_{TAG}_x64_portable"
        names = SEVEN + [orca]
        found = inventory.inventory(api(names), EXPECTATIONS)
        records = inventory.required_records(run(), found, EXPECTATIONS)
        failed = [r for r in records if r.status == "fail"]
        self.assertEqual([r.artifact for r in failed], ["windows-portable x64"])
        self.assertIn(orca, failed[0].reason)
        self.assertIn(f"CosmoSlice_Windows_{TAG}_x64_portable", failed[0].reason)
        self.assertEqual(sorted(r.status for r in records if r is not failed[0]), ["pass"] * 6)

    def test_msvc_installer_does_not_count(self) -> None:
        names = [n for n in SEVEN if n != f"CosmoSlice_Windows_{TAG}_x64"] + [f"CosmoSlice_Windows_{TAG}_x64_msvc"]
        self.assertEqual(self.statuses(run(), names)["windows-installer x64"], "fail")

    def test_skipped_outside_dispatched_successful_builds(self) -> None:
        for build in (run(event="push"), run(event="pull_request"), run(conclusion="failure")):
            with self.subTest(build=build):
                self.assertEqual(set(self.statuses(build, []).values()), {"skip"})

    def test_required_for_os(self) -> None:
        found = inventory.inventory(api(SEVEN), EXPECTATIONS)
        for os_name, count in (("windows", 4), ("macos", 1), ("linux", 2)):
            with self.subTest(os=os_name):
                records = inventory.required_for_os(os_name, found[os_name], EXPECTATIONS)
                self.assertEqual([r.status for r in records], ["pass"] * count)
                self.assertEqual({r.os for r in records}, {os_name})
        records = inventory.required_for_os("windows", found["windows"][1:], EXPECTATIONS)
        self.assertEqual([r.status for r in records].count("fail"), 1)


class NamesTests(unittest.TestCase):
    def test_hash_lengths(self) -> None:
        for length in (7, 8, 9, 40):
            with self.subTest(length=length):
                name = f"OrcaSlicer_Mac_universal_2.6.0-dev-8_{SHA[:length]}"
                self.assertEqual(inventory.build_tag_hash(name, "2.6.0-dev-8", SHA), (True, SHA[:length]))

    def test_wrong_hash_or_version(self) -> None:
        self.assertFalse(inventory.build_tag_hash("OrcaSlicer_x_2.6.0-dev-8_aa9dac", "2.6.0-dev-8", SHA)[0])
        self.assertFalse(inventory.build_tag_hash("OrcaSlicer_x_2.6.0-dev-8_bbbbbbb", "2.6.0-dev-8", SHA)[0])
        self.assertFalse(inventory.build_tag_hash(f"OrcaSlicer_x_2.6.0-dev-9_{SHA[:7]}", "2.6.0-dev-8", SHA)[0])
        self.assertFalse(inventory.build_tag_hash("OrcaSlicer_x_V2.6.0", "2.6.0-dev-8", SHA)[0])

    def test_names_records(self) -> None:
        names = list(NAMES) + ["OrcaSlicer_Windows_V2.6.0_x64"]
        records = {r.artifact: r.status for r in inventory.names_records(names, "2.6.0-dev-8", SHA, EXPECTATIONS)}
        self.assertNotIn(f"OrcaSlicer_Mac_bundle_arm64_{SHA}", records)
        self.assertEqual(records["OrcaSlicer_Windows_V2.6.0_x64"], "fail")
        self.assertEqual(records[f"OrcaSlicer_Mac_universal_{TAG}"], "pass")

    def test_cosmoslice_names_records(self) -> None:
        names = list(COSMO_NAMES) + ["CosmoSlice_Windows_V2.6.0_x64", f"CosmoSlice-Linux-flatpak_{TAG}_x86_64.flatpak"]
        records = {r.artifact: r.status for r in inventory.names_records(names, "2.6.0-dev-8", SHA, EXPECTATIONS)}
        self.assertNotIn(f"CosmoSlice_Mac_bundle_arm64_{SHA}", records)
        self.assertNotIn(f"CosmoSlice-Linux-flatpak_{TAG}_x86_64.flatpak", records)
        self.assertEqual(records["CosmoSlice_Windows_V2.6.0_x64"], "fail")
        self.assertEqual(records[f"CosmoSlice_Mac_universal_{TAG}"], "pass")
        self.assertEqual(len(records), len(COSMO_NAMES))

    def test_names_skip_before_t6(self) -> None:
        records = inventory.names_records(list(NAMES), None, SHA, EXPECTATIONS)
        self.assertEqual({r.status for r in records}, {"skip"})
        self.assertIn("T6", records[0].reason)


if __name__ == "__main__":
    unittest.main()
