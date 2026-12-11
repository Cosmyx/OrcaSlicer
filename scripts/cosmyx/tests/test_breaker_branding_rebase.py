"""Breaker tests of the branding engine moved onto the Cosmyx base.

On the base, the CI's prepare step copies the Cosmyx translation catalogues
into Orca's tracked `localization/i18n/<lang>/` folders before it runs
`branding/cli.py apply --ci` (decision 0256). The engine's old exemption
`localization/cosmyx/*` no longer covers those catalogues, and guard G7 reads
the working tree of tracked files (`git grep` without `--cached`), so a Cosmyx
translation naming CosmoSlice makes G7 refuse the build.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from branding_fixture import REPO_ROOT, TreeCase, write

PREPARE_SCRIPT = REPO_ROOT / ".github" / "actions" / "prepare" / "prepare.py"
PO = "localization/i18n/fr/OrcaSlicer_fr.po"
ORCA_PO = 'msgid "OrcaSlicer"\nmsgstr "OrcaSlicer"\n'
# What trad.py builds for French once a Cosmyx string names the product.
COSMYX_PO = ORCA_PO + '\nmsgid "About CosmoSlice"\nmsgstr "A propos de CosmoSlice"\n'


def copy_translations(root: Path, trad_dir: Path) -> None:
    """Copy the catalogues the way the CI's prepare step does."""
    if PREPARE_SCRIPT.is_file():
        spec = importlib.util.spec_from_file_location("cosmyx_prepare", PREPARE_SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.copy_translations(root, trad_dir)
    else:
        shutil.copyfile(trad_dir / "fr" / "OrcaSlicer_fr.po", root / PO)


class BuildTimeTranslationsTest(TreeCase):
    use_git = True

    def setUp(self) -> None:
        super().setUp()
        write(self.root, PO, ORCA_PO)
        self.commit("orca catalogue")
        trad = tempfile.TemporaryDirectory()
        self.addCleanup(trad.cleanup)
        trad_dir = Path(trad.name)
        write(trad_dir, "trad.json", json.dumps({"languages": ["fr"]}))
        write(trad_dir, "fr/OrcaSlicer_fr.po", COSMYX_PO)
        copy_translations(self.root, trad_dir)
        self.assertIn(b"CosmoSlice", (self.root / PO).read_bytes())

    def test_g7_ignores_the_translations_copied_at_build_time(self) -> None:
        # G7 guards what is committed; the copied catalogue is a build-time edit.
        self.assertEqual([str(f) for f in self.findings(guard="G7")], [])

    def test_apply_after_the_translation_copy_is_not_refused(self) -> None:
        # The CI order of decision 0256: copy the translations, then apply --ci.
        code, lines = self.apply(ci=True)
        self.assertEqual(code, 0, "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
