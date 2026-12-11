"""Tests of the build-time actions that call feature-owned scripts (decision
0252, contract: run as programs, never imported; absent means skipped in dev
and refused in release): .github/actions/prepare (prepare.py) and
.github/actions/package-names (its bash step, run here with fake scripts)."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

CI_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = CI_DIR.parents[2]
PREPARE_DIR = REPO_ROOT / ".github" / "actions" / "prepare"
NAMES_ACTION = REPO_ROOT / ".github" / "actions" / "package-names" / "action.yml"


def load_prepare():
    spec = importlib.util.spec_from_file_location("cosmyx_prepare_action", PREPARE_DIR / "prepare.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prepare = load_prepare()

# A feature script stand-in: appends its name and arguments to LOG, and the
# COSMYX_BRAND_MODE it sees to SEEN (when set); `mode` prints FAKE_BRAND_MODE.
# Exits with FAKE_EXIT_<STEM>_<FIRST ARGUMENT>, else FAKE_EXIT_<STEM>, else 0.
FAKE = textwrap.dedent("""\
    import os, sys
    from pathlib import Path
    name = Path(sys.argv[0]).name
    with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
        log.write(name + " " + " ".join(sys.argv[1:]) + "\\n")
    if os.environ.get("FAKE_SEEN"):
        with open(os.environ["FAKE_SEEN"], "a", encoding="utf-8") as seen:
            seen.write(name + " " + os.environ.get("COSMYX_BRAND_MODE", "-") + "\\n")
    if sys.argv[1:] == ["mode"]:
        print(os.environ.get("FAKE_BRAND_MODE", "tolerant"))
    key = "FAKE_EXIT_" + Path(sys.argv[0]).stem.upper()
    first = key + "_" + sys.argv[1].upper() if sys.argv[1:] else key
    sys.exit(int(os.environ.get(first, os.environ.get(key, "0"))))
""")

EVERY_EDIT = ["cli.py mode", "cli.py apply --ci", "worktree_clean.py hide"]

# A stand-in for scripts/cosmyx/trad.py (contract 2.2 of the base refactor plan):
# appends its arguments to FAKE_TRAD_LOG; `build --out DIR` writes
# DIR/<lang>/OrcaSlicer_<lang>.po for every non-empty cosmyx-src/trad/<lang>.jsonl
# and DIR/trad.json. FAKE_TRAD_EXIT_<COMMAND> makes a command fail;
# FAKE_TRAD_NO_INDEX=1 makes `build` forget trad.json.
FAKE_TRAD = textwrap.dedent("""\
    import json, os, sys
    from pathlib import Path
    args = sys.argv[1:]
    with open(os.environ["FAKE_TRAD_LOG"], "a", encoding="utf-8") as log:
        log.write(" ".join(args) + "\\n")
    command = args[0]
    code = int(os.environ.get("FAKE_TRAD_EXIT_" + command.upper(), "0"))
    if code or command == "check":
        sys.exit(code)
    root = Path(args[args.index("--root") + 1])
    out = Path(args[args.index("--out") + 1])
    out.mkdir(parents=True, exist_ok=True)
    languages = []
    for source in sorted((root / "cosmyx-src" / "trad").glob("*.jsonl")):
        text = source.read_text(encoding="utf-8")
        if not text.strip():
            continue
        languages.append(source.stem)
        target = out / source.stem / ("OrcaSlicer_" + source.stem + ".po")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("# built\\n" + text, encoding="utf-8", newline="\\n")
    if os.environ.get("FAKE_TRAD_NO_INDEX") != "1":
        (out / "trad.json").write_text(json.dumps({"languages": languages}) + "\\n", encoding="utf-8")
""")


def quiet(args, **kwargs):
    """subprocess.run with the inner test runs' own report kept out of this suite's output."""
    kwargs.setdefault("stdout", subprocess.PIPE)
    kwargs.setdefault("stderr", subprocess.PIPE)
    return subprocess.run(args, **kwargs)


class PrepareCase(unittest.TestCase):
    """A scratch tree, fake feature scripts and the GitHub files prepare writes."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "work tree Δ"
        self.root.mkdir()
        self.log = Path(tmp.name) / "log.txt"
        self.seen = Path(tmp.name) / "seen.txt"
        self.summary = Path(tmp.name) / "summary.md"
        self.github_env = Path(tmp.name) / "github_env.txt"
        env = {k: v for k, v in os.environ.items() if not k.startswith("FAKE_") and k != "COSMYX_BRAND_MODE"}
        env.update(FAKE_LOG=str(self.log), FAKE_SEEN=str(self.seen), GITHUB_STEP_SUMMARY=str(self.summary),
                   GITHUB_ENV=str(self.github_env))
        env.pop("GITHUB_ACTIONS", None)
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def script(self, relative: str) -> None:
        path = self.root / Path(*relative.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(FAKE, encoding="utf-8")

    def all_scripts(self) -> None:
        for _title, relative, _args in prepare.EDITS:
            self.script(relative)

    def run_prepare(self, mode: str = "dev") -> tuple[int, str]:
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = prepare.main(["--mode", mode, "--root", str(self.root)], run=quiet)
        return code, stdout.getvalue()

    def logged(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def seen_modes(self) -> list[str]:
        return self.seen.read_text(encoding="utf-8").splitlines() if self.seen.exists() else []

    def exported(self) -> list[str]:
        return self.github_env.read_text(encoding="utf-8").splitlines() if self.github_env.exists() else []


class PrepareTests(PrepareCase):
    def test_runs_every_edit_in_order_hide_last(self) -> None:
        self.all_scripts()
        code, _ = self.run_prepare()
        self.assertEqual(code, 0)
        self.assertEqual(self.logged(), EVERY_EDIT)
        self.assertEqual([title for title, _script, _args in prepare.EDITS][-1],
                         "Hide the build-time edits from git diff")
        self.assertIn("### Prepare: Cosmyx build-time edits", self.summary.read_text(encoding="utf-8"))

    def test_branding_then_hide_and_no_languages_or_graft(self) -> None:
        # Decision 0258: the translations are copied from the plan job's build, so the
        # languages install/drop steps and the graft are gone, with their tests.
        order = [(relative, args) for _title, relative, args in prepare.EDITS]
        self.assertEqual(order, [
            ("scripts/cosmyx/branding/cli.py", ("apply", "--ci")),
            ("scripts/cosmyx/worktree_clean.py", ("hide",)),
        ])
        self.assertEqual(prepare.TEST_PATTERNS, ("test_worktree_clean.py", "test_branding_*.py"))
        source = (PREPARE_DIR / "prepare.py").read_text(encoding="utf-8")
        for name in ("languages.py", "i18n_graft", "graft", "localization/cosmyx", "test_languages"):
            with self.subTest(name):
                self.assertNotIn(name, source)

    def test_dev_brand_mode_comes_from_the_engine_and_reaches_every_step(self) -> None:
        self.all_scripts()
        os.environ["FAKE_BRAND_MODE"] = "tolerant"
        code, out = self.run_prepare("dev")
        self.assertEqual(code, 0)
        self.assertIn("Cosmyx branding mode: tolerant", out)
        self.assertEqual(self.exported(), ["COSMYX_BRAND_MODE=tolerant"])
        # `mode` itself runs before the export; every edit after it sees the mode.
        self.assertEqual(self.seen_modes()[0], "cli.py -")
        self.assertTrue(all(line.endswith(" tolerant") for line in self.seen_modes()[1:]), self.seen_modes())
        self.assertIn("Branding mode: tolerant", self.summary.read_text(encoding="utf-8"))

    def test_brand_mode_is_set_before_the_tests(self) -> None:
        self.all_scripts()
        tests = self.root / "scripts" / "cosmyx" / "tests"
        tests.mkdir(parents=True)
        (tests / "test_branding_mode.py").write_text(textwrap.dedent("""\
            import os, unittest
            class T(unittest.TestCase):
                def test_mode(self):
                    self.assertEqual(os.environ.get("COSMYX_BRAND_MODE"), "strict")
        """), encoding="utf-8")
        os.environ["FAKE_BRAND_MODE"] = "strict"
        self.assertEqual(self.run_prepare("dev")[0], 0)
        os.environ.pop("COSMYX_BRAND_MODE")
        os.environ["FAKE_BRAND_MODE"] = "tolerant"
        code, out = self.run_prepare("dev")
        self.assertEqual(code, 1)
        self.assertIn("test_branding_*.py failed", out)

    def test_release_brand_mode_is_always_strict(self) -> None:
        self.all_scripts()
        os.environ["FAKE_BRAND_MODE"] = "tolerant"
        os.environ["COSMYX_BRAND_MODE"] = "tolerant"
        code, _ = self.run_prepare("release")
        self.assertEqual(code, 0)
        self.assertNotIn("cli.py mode", self.logged())
        self.assertEqual(self.exported(), ["COSMYX_BRAND_MODE=strict"])
        self.assertTrue(all(line.endswith(" strict") for line in self.seen_modes()), self.seen_modes())

    def test_dev_without_branding_leaves_the_mode_unset(self) -> None:
        self.script("scripts/cosmyx/worktree_clean.py")
        code, _ = self.run_prepare("dev")
        self.assertEqual(code, 0)
        self.assertEqual(self.exported(), [])
        self.assertNotIn("COSMYX_BRAND_MODE", os.environ)
        self.assertEqual(self.seen_modes(), ["worktree_clean.py -"])

    def test_a_bad_brand_mode_fails_before_anything(self) -> None:
        self.all_scripts()
        for value, code_env in (("lenient", None), ("strict", "5")):
            with self.subTest(value=value, exit=code_env):
                self.log.unlink(missing_ok=True)
                os.environ["FAKE_BRAND_MODE"] = value
                if code_env:
                    os.environ["FAKE_EXIT_CLI_MODE"] = code_env
                code, out = self.run_prepare("dev")
                self.assertEqual(code, 1)
                self.assertIn("the branding mode cannot be chosen", out)
                self.assertEqual(self.logged(), ["cli.py mode"])
                self.assertEqual(self.exported(), [])

    def test_a_hung_brand_mode_times_out_with_an_error(self) -> None:
        self.all_scripts()
        (self.root / "scripts" / "cosmyx" / "branding" / "cli.py").write_text(
            "import time\ntime.sleep(60)\n", encoding="utf-8")
        with mock.patch.object(prepare, "MODE_TIMEOUT_SECONDS", 1):
            code, out = self.run_prepare("dev")
        self.assertEqual(code, 1)
        self.assertIn("::error::scripts/cosmyx/branding/cli.py mode did not finish within 1 seconds", out)
        self.assertEqual(self.exported(), [])
        self.assertEqual(self.logged(), [])

    def test_dev_skips_an_absent_script(self) -> None:
        self.script("scripts/cosmyx/worktree_clean.py")
        code, out = self.run_prepare("dev")
        self.assertEqual(code, 0)
        self.assertEqual(self.logged(), ["worktree_clean.py hide"])
        self.assertIn("::notice::Skipped: scripts/cosmyx/branding/cli.py is not on this branch", out)
        self.assertIn("Skipped: scripts/cosmyx/branding/cli.py is not on this branch",
                      self.summary.read_text(encoding="utf-8"))

    def test_dev_with_nothing_at_all_passes(self) -> None:
        code, _ = self.run_prepare("dev")
        self.assertEqual(code, 0)
        self.assertEqual(self.logged(), [])

    def test_release_refuses_an_absent_script(self) -> None:
        self.script("scripts/cosmyx/worktree_clean.py")
        code, out = self.run_prepare("release")
        self.assertEqual(code, 1)
        self.assertIn("::error::scripts/cosmyx/branding/cli.py is not on this branch", out)
        self.assertNotIn("worktree_clean.py hide", self.logged())

    def test_a_failing_edit_fails(self) -> None:
        self.all_scripts()
        os.environ["FAKE_EXIT_CLI_APPLY"] = "3"
        code, out = self.run_prepare()
        self.assertEqual(code, 1)
        self.assertIn("Apply the Cosmyx branding failed", out)
        self.assertNotIn("worktree_clean.py hide", self.logged())

    def test_tests_run_first_and_stop_the_edits(self) -> None:
        self.all_scripts()
        tests = self.root / "scripts" / "cosmyx" / "tests"
        tests.mkdir(parents=True)
        (tests / "test_branding_fake.py").write_text(textwrap.dedent("""\
            import os, unittest
            class T(unittest.TestCase):
                def test_profile(self):
                    self.assertEqual(os.environ.get("COSMYX_TEST_PROFILE"), "prepare")
                    self.assertEqual(os.environ.get("FAKE_TEST_OK"), "1")
        """), encoding="utf-8")
        os.environ["FAKE_TEST_OK"] = "1"
        self.assertEqual(self.run_prepare()[0], 0)
        self.assertEqual(self.logged(), EVERY_EDIT)
        self.log.unlink()
        os.environ["FAKE_TEST_OK"] = "0"
        code, out = self.run_prepare()
        self.assertEqual(code, 1)
        self.assertIn("test_branding_*.py failed", out)
        # Only the mode was read: no edit ran.
        self.assertEqual(self.logged(), ["cli.py mode"])

    def test_scripts_are_run_never_imported(self) -> None:
        self.all_scripts()
        self.script(prepare.TRAD)
        self.run_prepare()
        self.assertFalse([name for name in sys.modules if name in ("trad", "worktree_clean", "cli")
                          and str(self.root) in str(getattr(sys.modules[name], "__file__", ""))])

    def test_unknown_mode_is_a_usage_error(self) -> None:
        with self.assertRaises(SystemExit) as raised, mock.patch("sys.stderr", io.StringIO()):
            prepare.main(["--mode", "nightly", "--root", str(self.root)])
        self.assertEqual(raised.exception.code, 2)


class PrepareTranslationTests(PrepareCase):
    """Decision 0258: the plan job builds the translations (--trad-out), every leg copies
    them (--trad-dir) after the restore and the tests, before the branding."""

    def setUp(self) -> None:
        super().setUp()
        self.trad_log = self.log.with_name("trad.txt")
        os.environ["FAKE_TRAD_LOG"] = str(self.trad_log)
        self.out = self.log.with_name("trad out")

    def fake_trad(self) -> None:
        path = self.root / Path(*prepare.TRAD.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(FAKE_TRAD, encoding="utf-8")

    def jsonl(self, code: str, text: str) -> None:
        path = self.root / "cosmyx-src" / "trad" / f"{code}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def run_main(self, *argv: str) -> tuple[int, str]:
        stdout = io.StringIO()
        with redirect_stdout(stdout), mock.patch("sys.stderr", io.StringIO()):
            try:
                code = prepare.main(["--root", str(self.root), *argv], run=quiet)
            except SystemExit as raised:
                code = raised.code
        return code, stdout.getvalue()

    def trad_calls(self) -> list[str]:
        return self.trad_log.read_text(encoding="utf-8").splitlines() if self.trad_log.exists() else []

    def index(self, directory: Path) -> dict:
        return json.loads((directory / "trad.json").read_text(encoding="utf-8"))

    # --trad-out: the plan job.

    def test_out_runs_check_then_build_and_lists_the_languages(self) -> None:
        self.fake_trad()
        self.jsonl("fr", '{"msgid":"A","msgstr":"Á"}\n')
        self.jsonl("eo", '{"msgid":"B","msgstr":"Ĉ"}\n')
        self.jsonl("de", "")
        code, out = self.run_main("--mode", "dev", "--trad-out", str(self.out))
        self.assertEqual(code, 0, out)
        self.assertEqual(self.trad_calls(), [f"check --root {self.root.resolve()}",
                                             f"build --out {self.out.resolve()} --root {self.root.resolve()}"])
        self.assertEqual(self.index(self.out), {"languages": ["eo", "fr"]})
        self.assertIn("Built: eo, fr", self.summary.read_text(encoding="utf-8"))

    def test_out_applies_no_edit(self) -> None:
        self.all_scripts()
        self.fake_trad()
        code, _ = self.run_main("--mode", "release", "--trad-out", str(self.out))
        self.assertEqual(code, 0)
        self.assertEqual(self.logged(), [])
        self.assertEqual(self.exported(), [])
        self.assertEqual(self.index(self.out), {"languages": []})

    def test_out_without_trad_py_writes_an_empty_index_in_dev(self) -> None:
        code, out = self.run_main("--mode", "dev", "--trad-out", str(self.out))
        self.assertEqual(code, 0)
        self.assertIn("::notice::Skipped: scripts/cosmyx/trad.py is not on this branch", out)
        self.assertEqual(self.index(self.out), {"languages": []})

    def test_out_without_trad_py_fails_in_release(self) -> None:
        code, out = self.run_main("--mode", "release", "--trad-out", str(self.out))
        self.assertEqual(code, 1)
        self.assertIn("::error::scripts/cosmyx/trad.py is not on this branch", out)
        self.assertFalse((self.out / "trad.json").exists())

    def test_out_fails_when_check_fails_and_never_builds(self) -> None:
        self.fake_trad()
        os.environ["FAKE_TRAD_EXIT_CHECK"] = "1"
        code, out = self.run_main("--mode", "dev", "--trad-out", str(self.out))
        self.assertEqual(code, 1)
        self.assertIn("Check the Cosmyx translations failed", out)
        self.assertEqual(len(self.trad_calls()), 1)

    def test_out_fails_when_build_fails(self) -> None:
        self.fake_trad()
        os.environ["FAKE_TRAD_EXIT_BUILD"] = "1"
        code, out = self.run_main("--mode", "dev", "--trad-out", str(self.out))
        self.assertEqual(code, 1)
        self.assertIn("Build the Cosmyx translations failed", out)

    def test_out_fails_when_build_writes_no_index(self) -> None:
        self.fake_trad()
        os.environ["FAKE_TRAD_NO_INDEX"] = "1"
        code, out = self.run_main("--mode", "dev", "--trad-out", str(self.out))
        self.assertEqual(code, 1)
        self.assertIn("Cannot read the Cosmyx translations index", out)

    def test_trad_dir_cannot_go_with_another_action(self) -> None:
        for other in (("--trad-out", str(self.out)), ("--only-brand-mode",)):
            with self.subTest(other):
                self.assertEqual(self.run_main("--trad-dir", str(self.out), *other)[0], 2)

    # --trad-dir: every build leg.

    def built(self, languages: list[str], files: dict[str, str] | None = None) -> Path:
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "trad.json").write_text(json.dumps({"languages": languages}), encoding="utf-8")
        if files is None:
            files = {f"{code}/OrcaSlicer_{code}.po": f"# cosmyx {code}\n" for code in languages}
        for relative, text in files.items():
            path = self.out / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
        return self.out

    def catalogue(self, code: str) -> Path:
        return self.root / "localization" / "i18n" / code / f"OrcaSlicer_{code}.po"

    def orca(self, code: str) -> None:
        self.catalogue(code).parent.mkdir(parents=True, exist_ok=True)
        self.catalogue(code).write_text(f"# orca {code}\n", encoding="utf-8", newline="\n")

    def test_dir_copies_every_listed_language_new_ones_included(self) -> None:
        self.all_scripts()
        for code in ("fr", "de"):
            self.orca(code)
        self.built(["fr", "pt_BR", "eo"])
        code, out = self.run_main("--mode", "dev", "--trad-dir", str(self.out))
        self.assertEqual(code, 0, out)
        for lang in ("fr", "pt_BR", "eo"):
            with self.subTest(lang):
                self.assertEqual(self.catalogue(lang).read_bytes(), f"# cosmyx {lang}\n".encode())
        # A language Cosmyx does not offer is left as Orca ships it.
        self.assertEqual(self.catalogue("de").read_text(encoding="utf-8"), "# orca de\n")
        self.assertEqual(self.logged(), EVERY_EDIT)
        self.assertIn("- Copy the Cosmyx translations (fr, pt_BR, eo)", self.summary.read_text(encoding="utf-8"))

    def test_dir_copy_comes_before_the_branding(self) -> None:
        # The branding fails: the translations are already in place.
        self.all_scripts()
        self.built(["fr"])
        os.environ["FAKE_EXIT_CLI_APPLY"] = "3"
        code, _ = self.run_main("--mode", "dev", "--trad-dir", str(self.out))
        self.assertEqual(code, 1)
        self.assertTrue(self.catalogue("fr").is_file())

    def test_dir_copy_comes_after_the_tests(self) -> None:
        self.all_scripts()
        tests = self.root / "scripts" / "cosmyx" / "tests"
        tests.mkdir(parents=True)
        (tests / "test_worktree_clean.py").write_text(
            "import unittest\nclass T(unittest.TestCase):\n    def test_no(self):\n        self.fail()\n",
            encoding="utf-8")
        self.built(["fr"])
        code, out = self.run_main("--mode", "dev", "--trad-dir", str(self.out))
        self.assertEqual(code, 1)
        self.assertIn("test_worktree_clean.py failed", out)
        self.assertFalse(self.catalogue("fr").exists())

    def test_dir_with_no_language_copies_nothing(self) -> None:
        self.orca("fr")
        self.built([])
        code, _ = self.run_main("--mode", "release", "--trad-dir", str(self.out))
        # Release still refuses the missing branding engine, after the (empty) copy.
        self.assertEqual(code, 1)
        self.assertEqual(self.catalogue("fr").read_text(encoding="utf-8"), "# orca fr\n")
        code, _ = self.run_main("--mode", "dev", "--trad-dir", str(self.out))
        self.assertEqual(code, 0)
        self.assertIn("- Copy the Cosmyx translations (none built)", self.summary.read_text(encoding="utf-8"))

    def test_dir_without_index_fails(self) -> None:
        self.out.mkdir()
        code, out = self.run_main("--mode", "dev", "--trad-dir", str(self.out))
        self.assertEqual(code, 1)
        self.assertIn("Cannot read the Cosmyx translations index", out)

    def test_dir_refuses_a_name_that_is_not_a_language_code(self) -> None:
        for bad in ("../../escape", "fr/../de", "FR", "", "fr_br", 3, None):
            with self.subTest(bad):
                self.built([])
                (self.out / "trad.json").write_text(json.dumps({"languages": [bad]}), encoding="utf-8")
                code, out = self.run_main("--mode", "dev", "--trad-dir", str(self.out))
                self.assertEqual(code, 1)
                self.assertIn("is not {\"languages\"", out)
        for bad in ([], {"languages": "fr"}, "x"):
            with self.subTest(bad):
                (self.out / "trad.json").write_text(json.dumps(bad), encoding="utf-8")
                self.assertEqual(self.run_main("--mode", "dev", "--trad-dir", str(self.out))[0], 1)
        self.assertFalse((self.root / "localization").exists())

    def test_dir_fails_on_a_listed_language_without_catalogue(self) -> None:
        self.built(["fr"], files={})
        code, out = self.run_main("--mode", "dev", "--trad-dir", str(self.out))
        self.assertEqual(code, 1)
        self.assertIn("holds no .po file, yet trad.json lists fr", out)

    def test_out_then_dir_round_trip(self) -> None:
        # What the plan job writes is what a leg reads.
        self.fake_trad()
        self.jsonl("fr", '{"msgid":"A","msgstr":"Á"}\n')
        self.assertEqual(self.run_main("--mode", "dev", "--trad-out", str(self.out))[0], 0)
        self.assertEqual(self.run_main("--mode", "dev", "--trad-dir", str(self.out))[0], 0)
        self.assertEqual(self.catalogue("fr").read_text(encoding="utf-8"), '# built\n{"msgid":"A","msgstr":"Á"}\n')


class PrepareActionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = (PREPARE_DIR / "action.yml").read_text(encoding="utf-8")

    def test_mode_input_and_the_script(self) -> None:
        self.assertRegex(self.text, r"\n  mode:\n(?:    .+\n)*?    default: dev\n")
        self.assertIn("MODE: ${{ inputs.mode }}", self.text)
        self.assertIn('"$COSMYX_PYTHON" .github/actions/prepare/prepare.py --mode "$MODE"', self.text)

    def test_exports_the_interpreter(self) -> None:
        self.assertIn('echo "COSMYX_PYTHON=$PYTHON_PATH" >> "$GITHUB_ENV"', self.text)

    def test_no_feature_script_is_called_directly(self) -> None:
        for script in ("trad.py", "languages.py", "i18n_graft.py", "branding/cli.py", "worktree_clean.py"):
            self.assertNotIn(script, self.text)

    def test_trad_dir_input_reaches_prepare_through_env(self) -> None:
        # Empty (the default) copies nothing; set, prepare copies the plan job's build.
        self.assertRegex(self.text, r"\n  trad-dir:\n(?:    .+\n)*?    default: ''\n")
        self.assertIn("TRAD_DIR: ${{ inputs.trad-dir }}", self.text)
        self.assertIn('"$COSMYX_PYTHON" .github/actions/prepare/prepare.py --mode "$MODE" --trad-dir "$TRAD_DIR"',
                      self.text)

    def steps(self) -> list[str]:
        steps = self.text.split("\n    - name: ")[1:]
        self.assertTrue(steps, "the prepare action has no steps")
        return steps

    def step(self, name: str) -> tuple[int, str]:
        for index, step in enumerate(self.steps()):
            if step.splitlines()[0] == name:
                return index, step
        self.fail(f"no step named {name!r}")

    def test_workspace_is_trusted_before_any_git_use(self) -> None:
        # In a job container git rejects the workspace as owned by
        # another user unless it is in safe.directory, so the trust step comes first.
        steps = self.steps()
        first = steps[0]
        self.assertEqual(first.splitlines()[0], "Trust the workspace for git in a container")
        self.assertIn('git config --global --add safe.directory "$GITHUB_WORKSPACE"', first)
        self.assertIn("/.dockerenv", first)
        self.assertIn("/run/.containerenv", first)
        # Added once only: a reused workspace must not pile up safe.directory entries.
        self.assertIn('grep -qxF "$GITHUB_WORKSPACE"', first)
        for step in steps[1:]:
            with self.subTest(step=step.splitlines()[0]):
                self.assertNotIn("safe.directory", step)

    def test_container_and_self_hosted_runners_use_their_own_python(self) -> None:
        # setup-python has Ubuntu builds only and needs sudo on macOS,
        # so a container or a self-hosted runner uses its own python3 (3.9 or later).
        found, look = self.step("Look for a container Python")
        self.assertIn("id: container", look)
        for marker in ("/.dockerenv", "/run/.containerenv", '"${RUNNER_ENVIRONMENT:-}" = self-hosted',
                       "command -v python3", "sys.version_info < (3, 9)",
                       'echo "python=$(command -v python3)" >> "$GITHUB_OUTPUT"'):
            self.assertIn(marker, look)
        setup, python = self.step("Set up Python for the Cosmyx scripts")
        self.assertIn("if: ${{ steps.container.outputs.python == '' }}", python)
        self.assertIn("uses: actions/setup-python@", python)
        self.assertIn("update-environment: false", python)
        export, exported = self.step("Export the Cosmyx interpreter")
        self.assertIn("PYTHON_PATH: ${{ steps.container.outputs.python || steps.python.outputs.python-path }}",
                      exported)
        edits, _ = self.step("Apply the Cosmyx build-time edits")
        self.assertEqual([found, setup, export, edits], sorted([found, setup, export, edits]))
        self.assertGreater(found, 0)


def bash() -> str | None:
    return shutil.which("bash")


def names_step() -> str:
    """The run script of the "Rename the packages" step, dedented."""
    text = NAMES_ACTION.read_text(encoding="utf-8")
    block = text.split("      id: names\n", 1)[1].split("      run: |\n", 1)[1]
    lines = []
    for line in block.splitlines():
        if line.strip() and not line.startswith("        "):
            break
        lines.append(line[8:])
    return "\n".join(lines) + "\n"


@unittest.skipUnless(bash(), "bash is needed to run the action's step")
class PackageNamesStepTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.log = self.root / "log.txt"
        self.summary = self.root / "summary.md"
        (self.root / "step.sh").write_bytes(names_step().encode("utf-8"))

    def run_step(self, stage: str, mode: str = "dev") -> subprocess.CompletedProcess:
        env = {**os.environ, "STAGE": stage, "MODE": mode, "FAKE_LOG": str(self.log),
               "GITHUB_STEP_SUMMARY": str(self.summary), "COSMYX_PYTHON": sys.executable}
        return subprocess.run([bash(), "step.sh"], cwd=self.root, env=env, capture_output=True, text=True, encoding="utf-8",
                              check=False)

    def with_script(self) -> None:
        script = self.root / "scripts" / "cosmyx" / "package_names.py"
        script.parent.mkdir(parents=True)
        script.write_text(FAKE, encoding="utf-8")

    def test_absent_script_is_skipped_in_dev(self) -> None:
        done = self.run_step("linux")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("::notice::Skipped: scripts/cosmyx/package_names.py is not on this branch", done.stdout)
        self.assertIn("Skipped:", self.summary.read_text(encoding="utf-8"))

    def test_absent_script_fails_in_release(self) -> None:
        done = self.run_step("windows", "release")
        self.assertEqual(done.returncode, 1)
        self.assertIn("::error::scripts/cosmyx/package_names.py is not on this branch", done.stdout)

    def test_mac_app_names_the_dmg_too(self) -> None:
        self.with_script()
        done = self.run_step("mac-app")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.log.read_text(encoding="utf-8").splitlines(),
                         ["package_names.py mac-app", "package_names.py mac-upload"])

    def test_other_stages_run_once(self) -> None:
        self.with_script()
        for stage in ("windows", "linux"):
            self.log.unlink(missing_ok=True)
            done = self.run_step(stage)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertEqual(self.log.read_text(encoding="utf-8").splitlines(), [f"package_names.py {stage}"])

    def test_a_failing_script_fails(self) -> None:
        self.with_script()
        env_exit = {"FAKE_EXIT_PACKAGE_NAMES": "1"}
        with mock.patch.dict(os.environ, env_exit):
            done = self.run_step("linux")
        self.assertNotEqual(done.returncode, 0)

    def test_dropped_stages_are_refused(self) -> None:
        self.with_script()
        for stage in ("mac-upload", "flatpak", "msix", "linux; rm -rf ."):
            with self.subTest(stage=stage):
                done = self.run_step(stage)
                self.assertEqual(done.returncode, 2)
                self.assertFalse(self.log.exists())


class PackageNamesActionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = NAMES_ACTION.read_text(encoding="utf-8")

    def test_outputs(self) -> None:
        for package in ("dmg", "portable", "installer", "appimage"):
            for field in ("name", "path"):
                with self.subTest(output=f"{package}_{field}"):
                    self.assertIn(f"  {package}_{field}:\n", self.text)
                    self.assertIn(f"value: ${{{{ steps.names.outputs.{package}_{field} }}}}", self.text)

    def test_never_uploads_nor_deletes(self) -> None:
        self.assertNotIn("upload-artifact", self.text)
        self.assertNotIn("delete-artifact", self.text)
        self.assertNotIn("msix", self.text.lower())
        self.assertNotIn("flatpak", self.text.lower())

    def test_inputs_reach_the_shell_through_env_only(self) -> None:
        uses = [line.strip() for line in self.text.splitlines() if "${{ inputs." in line]
        self.assertEqual(uses, ["COSMYX_PKG_ARCH: ${{ inputs.stage == 'windows' && env.ARCH_SUFFIX || env.arch_suffix }}",
                                "STAGE: ${{ inputs.stage }}", "MODE: ${{ inputs.mode }}"])


if __name__ == "__main__":
    unittest.main()
