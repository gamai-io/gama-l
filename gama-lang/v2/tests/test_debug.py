"""`gama-l debug`: breakpoints, step, print, locals — scripted so it can run in CI."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = "let total = 0\nlet a = 2\ntotal = a * 21\nprint total\n"


class DebugTests(unittest.TestCase):
    def _run(self, program, commands, *args):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(program)
            script = Path(tmp) / "cmds.txt"
            script.write_text(commands)
            return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "debug", str(path),
                                   "--commands", str(script), *args],
                                  capture_output=True, text=True, timeout=120)

    def test_a_breakpoint_prints_and_continues_to_the_end(self):
        done = self._run(PROGRAM, "p a\nl\nc\n", "--break", "3")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("(gama) line 3", done.stdout)
        self.assertIn("\n  2\n", done.stdout)
        self.assertTrue(done.stdout.rstrip().endswith("42"))

    def test_step_stops_before_the_first_statement(self):
        done = self._run(PROGRAM, "c\n", "--step")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("(gama) line 1", done.stdout)

    def test_an_unknown_command_does_not_crash(self):
        done = self._run(PROGRAM, "zzz\nc\n", "--break", "2")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("unknown command", done.stdout)

    def test_a_breakpoint_can_be_added_at_run_time(self):
        done = self._run(PROGRAM, "b 4\nc\nc\n", "--break", "2")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("breakpoint at line 4", done.stdout)
        self.assertIn("(gama) line 4", done.stdout)


if __name__ == "__main__":
    unittest.main()
