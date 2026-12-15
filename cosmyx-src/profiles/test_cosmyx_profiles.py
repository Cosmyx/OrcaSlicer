"""Checks of the Cosmyx vendor bundle (resources/profiles/Cosmyx.json and
resources/profiles/Cosmyx/): the upstream profile tool's check passes on it,
and the choices the bundle is built on (ids, models, filaments, processes)
hold."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PROFILES_DIR = REPO_ROOT / "resources" / "profiles"
VENDOR = "Cosmyx"
BUNDLE_DIR = PROFILES_DIR / VENDOR
INDEX = PROFILES_DIR / f"{VENDOR}.json"
TOOL = REPO_ROOT / "scripts" / "orca_profile_tool.py"
PRINT_CONFIG_HPP = REPO_ROOT / "src" / "libslic3r" / "PrintConfig.hpp"
NOZZLE_INFO = REPO_ROOT / "resources" / "info" / "nozzle_info.json"
FILAMENT_LIBRARY_DIR = PROFILES_DIR / "OrcaFilamentLibrary"


def load_presets() -> dict[str, dict]:
    """Every preset of the bundle, by name."""
    presets = {}
    for path in BUNDLE_DIR.rglob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        presets[data["name"]] = data
    return presets


def load_library_presets() -> dict[str, dict]:
    """Every preset of OrcaFilamentLibrary, by name: Cosmyx filaments may inherit from it."""
    presets = {}
    for path in FILAMENT_LIBRARY_DIR.rglob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        if "name" in data:
            presets[data["name"]] = data
    return presets


def orca_nozzle_types() -> set[str]:
    """The nozzle_type keys Orca deserializes, read from the NozzleTypeStrToEumn map."""
    source = PRINT_CONFIG_HPP.read_text(encoding="utf-8")
    block = re.search(r"NozzleTypeStrToEumn\s*=\s*\{(.*?)\};", source, re.S)
    if block is None:
        raise AssertionError(f"NozzleTypeStrToEumn not found in {PRINT_CONFIG_HPP}")
    return set(re.findall(r'\{\s*"([^"]+)"\s*,', block.group(1)))


def as_list(value) -> list:
    """A config value as a list: nozzle_type is written both as a scalar and as an array."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def resolve(presets: dict[str, dict], name: str, key: str):
    """The value a preset gets for key, following its inherits chain."""
    while name:
        preset = presets[name]
        if key in preset:
            return preset[key]
        name = preset.get("inherits", "")
    return None


class ProfileToolTests(unittest.TestCase):
    def test_upstream_check_passes_on_the_bundle(self) -> None:
        result = subprocess.run(
            [sys.executable, str(TOOL), "check", "--vendor", VENDOR],
            cwd=REPO_ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        self.assertEqual(result.returncode, 0, result.stdout[-4000:] + result.stderr[-4000:])


class BundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.presets = load_presets()
        cls.index = json.loads(INDEX.read_text(encoding="utf-8"))
        cls.printers = [
            name for name, data in cls.presets.items()
            if data.get("type") == "machine" and data.get("instantiation") == "true"
        ]
        cls.models = [data for data in cls.presets.values() if data.get("type") == "machine_model"]

    def test_vendor_id_and_major_version(self) -> None:
        self.assertEqual(self.index["name"], VENDOR)
        self.assertTrue(self.index["version"].startswith("02."), self.index["version"])

    def test_eight_models_with_their_cover(self) -> None:
        self.assertEqual(len(self.models), 8)
        for model in self.models:
            with self.subTest(model=model["name"]):
                self.assertTrue((BUNDLE_DIR / f"{model['name']}_cover.png").is_file())

    def test_model_ids_are_cosmyx_and_unique_across_vendors(self) -> None:
        # The sidebar caches the printer picture by model_id, and Bambu Lab
        # behaviour is keyed on its own ids (BL-P001 is the X1 Carbon): a
        # shared id showed the wrong printer picture after a printer change.
        expected = {
            "Cosmyx Nova": "CX-NOVA",
            "Cosmyx Nova Double Tete": "CX-NOVA-DT",
            "Cosmyx Nova Haute Temperature": "CX-NOVA-HT",
            "Cosmyx Nova Metal Ceramique": "CX-NOVA-MC",
            "Cosmyx Nova can-out": "CX-NOVA-CANOUT",
            "Cosmyx SuperNova": "CX-SUPERNOVA",
            "Cosmyx SuperNova Double Tete": "CX-SUPERNOVA-DT",
            "Cosmyx SuperNova Double Tete Metal Ceramique": "CX-SUPERNOVA-DT-MC",
        }
        self.assertEqual({model["name"]: model["model_id"] for model in self.models}, expected)
        other_ids = set()
        for path in PROFILES_DIR.glob("*/machine/**/*.json"):
            if path.relative_to(PROFILES_DIR).parts[0] == VENDOR:
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("type") == "machine_model" and data.get("model_id"):
                other_ids.add(data["model_id"])
        self.assertEqual(set(expected.values()) & other_ids, set())

    def test_index_paths_exist_with_their_exact_case(self) -> None:
        # The folders are compared name by name so a case mismatch fails on
        # case-insensitive file systems too.
        for key in ("machine_model_list", "machine_list", "process_list", "filament_list"):
            for entry in self.index[key]:
                with self.subTest(sub_path=entry["sub_path"]):
                    current = BUNDLE_DIR
                    for part in Path(entry["sub_path"]).parts:
                        self.assertIn(part, {child.name for child in current.iterdir()})
                        current = current / part

    def test_no_preset_name_translation_folder(self) -> None:
        self.assertFalse(any(child.name.lower() == "i18n" for child in BUNDLE_DIR.iterdir()))

    def test_no_cosmyx_bed_type(self) -> None:
        for name, data in self.presets.items():
            with self.subTest(preset=name):
                self.assertFalse([key for key in data if key.startswith("cosmyx_textured_bed")])
        # default_bed_type is a printer key: on a machine_model it has no effect.
        for printer in self.printers:
            with self.subTest(printer=printer):
                self.assertEqual(resolve(self.presets, printer, "default_bed_type"), "Textured PEI Plate")
        for model in self.models:
            with self.subTest(model=model["name"]):
                self.assertNotIn("default_bed_type", model)

    def test_every_printer_resolves_its_defaults(self) -> None:
        for printer in self.printers:
            with self.subTest(printer=printer):
                process = resolve(self.presets, printer, "default_print_profile")
                self.assertIn(process, self.presets)
                self.assertIn(printer, resolve(self.presets, process, "compatible_printers"))
                filaments = resolve(self.presets, printer, "default_filament_profile")
                self.assertTrue(filaments)
                for filament in filaments:
                    self.assertIn(filament, self.presets)
                    self.assertIn(printer, self.presets[filament]["compatible_printers"])

    def test_every_compatible_printer_exists(self) -> None:
        for name, data in self.presets.items():
            for printer in data.get("compatible_printers", []):
                with self.subTest(preset=name, printer=printer):
                    self.assertIn(printer, self.printers)

    def test_open_filaments_list_every_printer(self) -> None:
        # Filaments open to every printer list them all: upstream forbids an
        # empty compatible_printers on an instantiated vendor filament.
        for name, data in self.presets.items():
            if data.get("type") != "filament" or data.get("instantiation") != "true":
                continue
            with self.subTest(filament=name):
                self.assertTrue(data.get("compatible_printers"))

    def test_models_preselect_exactly_their_cosmyx_filaments(self) -> None:
        # The setup guide preselects a model's default_materials: every Cosmyx
        # filament one of the model's printers can use, and nothing else.
        for model in self.models:
            printers = {
                name for name in self.printers
                if self.presets[name].get("printer_model") == model["name"]
            }
            expected = {
                name for name, data in self.presets.items()
                if data.get("type") == "filament" and data.get("instantiation") == "true"
                and printers & set(data.get("compatible_printers", []))
            }
            listed = [name for name in model.get("default_materials", "").split(";") if name]
            with self.subTest(model=model["name"]):
                self.assertEqual(len(listed), len(set(listed)))
                self.assertEqual(set(listed), expected)

    def test_nozzle_types_are_known_to_orca(self) -> None:
        # An unknown enum value (the old "cht") fails to deserialize in Orca.
        known = orca_nozzle_types()
        self.assertIn("hardened_steel", known)
        for name, data in self.presets.items():
            if data.get("type") != "machine" or "nozzle_type" not in data:
                continue
            with self.subTest(machine=name):
                self.assertLessEqual(set(as_list(data["nozzle_type"])), known)

    def test_every_filament_fits_the_nozzle_of_a_compatible_printer(self) -> None:
        # Slicing warns when a filament needs a harder nozzle than the printer's.
        # Each filament must suit the nozzle of at least one of its Cosmyx
        # printers, otherwise the warning is permanent. Brass-nozzle printers
        # (Metal Ceramique) may still warn on carbon-fibre filaments: that is
        # Orca's own behaviour, kept on purpose.
        nozzle_hrc = json.loads(NOZZLE_INFO.read_text(encoding="utf-8"))["nozzle_hrc"]
        lookup = {**load_library_presets(), **self.presets}

        def printer_hrc(printer: str) -> int:
            # A multi-extruder printer is read by its hardest nozzle.
            return max(nozzle_hrc[nozzle] for nozzle in as_list(resolve(self.presets, printer, "nozzle_type")))

        for name, data in self.presets.items():
            if data.get("type") != "filament" or data.get("instantiation") != "true":
                continue
            with self.subTest(filament=name):
                required = int(as_list(resolve(lookup, name, "required_nozzle_HRC"))[0])
                printers = as_list(resolve(self.presets, name, "compatible_printers"))
                self.assertTrue(printers, "no compatible Cosmyx printer")
                self.assertLessEqual(required, max(printer_hrc(printer) for printer in printers))

    def test_sndt_defaults_to_the_common_standard_process(self) -> None:
        printer = "Cosmyx SuperNova Double Tete 0.4 nozzle"
        self.assertEqual(resolve(self.presets, printer, "default_print_profile"), "0.20mm Standard @Cosmyx Common")

    def test_no_support_w_process(self) -> None:
        # The "Support W" processes were withdrawn from the bundle.
        self.assertEqual([name for name in self.presets if "Support W" in name], [])

    def test_no_ip_address_in_the_bundle(self) -> None:
        # Bundle versions (NN.NN.NN.NN) are dotted quads too, so the version
        # value is left out of the scan.
        pattern = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
        for path in [INDEX, *BUNDLE_DIR.rglob("*.json")]:
            text = re.sub(r'"version":\s*"[^"]*"', "", path.read_text(encoding="utf-8"))
            with self.subTest(file=path.name):
                self.assertIsNone(pattern.search(text))

    def test_svgs_use_only_what_nanosvg_draws(self) -> None:
        # The bed is drawn with nanosvg, which ignores CSS (<style>, class), clip paths and masks:
        # a class-coloured bed texture came out black instead of white.
        unsupported = re.compile(r"<style\b|\sclass=\"|<clipPath\b|<mask\b|clip-path=\"url|mask=\"url")
        for path in BUNDLE_DIR.rglob("*.svg"):
            with self.subTest(file=path.name):
                self.assertIsNone(unsupported.search(path.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
