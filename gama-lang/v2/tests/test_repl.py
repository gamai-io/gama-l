"""`gama-l repl`: state persists across lines, blocks work, an error does not end the session."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _repl(text: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "repl", *args],
                          input=text, capture_output=True, text=True, timeout=120)


class ReplTests(unittest.TestCase):
    def test_state_persists_and_expressions_print(self):
        done = _repl("let x = 2\nx * 21\n")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip().splitlines()[-1], "42")

    def test_a_multi_line_function_works(self):
        done = _repl("fn double(n: Int) -> Int {\n  return n * 2\n}\ndouble(21)\n")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip().splitlines()[-1], "42")

    def test_an_error_does_not_end_the_session(self):
        done = _repl("print missing_name\n1 + 1\n")
        self.assertIn("GamaRuntimeError", done.stderr)
        self.assertEqual(done.stdout.strip().splitlines()[-1], "2")

    def test_reset_clears_state(self):
        done = _repl("let z = 1\n:reset\nz\n")
        self.assertIn("unknown variable z", done.stderr)

    def test_load_runs_a_file_first(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pre.gm"
            path.write_text("let answer = 41\n")
            done = _repl("answer + 1\n", "--load", str(path))
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.strip().splitlines()[-1], "42")


if __name__ == "__main__":
    unittest.main()
