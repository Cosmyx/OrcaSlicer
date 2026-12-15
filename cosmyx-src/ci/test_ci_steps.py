"""Tests for ci.py, the runner of the Cosmyx step list."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ci  # noqa: E402

LOG_STEP = (
    "import sys\n"
    "from pathlib import Path\n"
    "with open(Path('log.txt'), 'a', encoding='utf-8') as f:\n"
    "    f.write({name!r} + '\\n')\n"
    "sys.exit({code})\n"
)


class CiStepsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "cosmyx-src" / "feature").mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def step(self, name, code=0):
        (self.root / "cosmyx-src" / "feature" / f"{name}.py").write_text(
            LOG_STEP.format(name=name, code=code), encoding="utf-8")
        return f'run("cosmyx-src/feature/{name}.py")'

    def run_ci(self, lines):
        steps = self.root / "cosmyx_steps.py"
        steps.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return ci.main(steps, self.root)

    def log(self):
        log = self.root / "log.txt"
        return log.read_text(encoding="utf-8").split() if log.exists() else []

    def test_runs_listed_scripts_in_order(self):
        lines = [self.step("b"), self.step("a"), self.step("c")]
        self.assertEqual(self.run_ci(lines), 0)
        self.assertEqual(self.log(), ["b", "a", "c"])

    def test_stops_on_first_failure(self):
        lines = [self.step("a"), self.step("b", code=3), self.step("c")]
        self.assertEqual(self.run_ci(lines), 3)
        self.assertEqual(self.log(), ["a", "b"])

    def test_empty_list_is_ok(self):
        self.assertEqual(self.run_ci(["# no step yet"]), 0)
        self.assertEqual(self.log(), [])

    def test_parses_only_run_lines(self):
        text = "\n".join([
            "# run(\"cosmyx-src/feature/commented.py\")",
            "import os",
            "  run(\"cosmyx-src/feature/indented.py\")",
            "run('cosmyx-src/feature/single_quotes.py')",
            "run(\"cosmyx-src/feature/kept.py\")  ",
            "x = run(\"cosmyx-src/feature/assigned.py\")",
            "run(\"cosmyx-src/feature/second.py\")",
        ])
        self.assertEqual(ci.parse_steps(text),
                         ["cosmyx-src/feature/kept.py", "cosmyx-src/feature/second.py"])

    def test_repository_step_list_parses(self):
        text = (Path(ci.ROOT) / "cosmyx_steps.py").read_text(encoding="utf-8")
        for script in ci.parse_steps(text):
            self.assertTrue((Path(ci.ROOT) / script).is_file(), script)


if __name__ == "__main__":
    unittest.main()
