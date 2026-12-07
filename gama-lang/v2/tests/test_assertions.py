"""`assert`, `expect_eq` and `gama-l test FILE`: a .gm file can be its own test."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(args, cwd=None):
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    return subprocess.run([sys.executable, str(ROOT / "gamal2.py")] + args, env=env, cwd=cwd,
                          capture_output=True, text=True, timeout=120)


class AssertionTests(unittest.TestCase):
    def _file(self, tmp, body):
        path = Path(tmp) / "case.gm"
        path.write_text(body)
        return path

    def test_assert_passes_and_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._file(tmp, 'assert(1 + 1 == 2)\nexpect_eq(2, 2)\n')
            done = _run(["test", str(path)], cwd=tmp)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("2 assertion(s)", done.stderr)

    def test_assert_failure_exits_nonzero_with_the_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._file(tmp, 'assert(1 == 2, "one is not two")\n')
            done = _run(["test", str(path)], cwd=tmp)
            self.assertEqual(done.returncode, 1)
            self.assertIn("one is not two", done.stderr)

    def test_expect_eq_shows_both_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._file(tmp, 'expect_eq("a", "b")\n')
            done = _run(["test", str(path)], cwd=tmp)
            self.assertEqual(done.returncode, 1)
            self.assertIn("'a' != 'b'", done.stderr)

    def test_a_clean_file_reports_zero_assertions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._file(tmp, 'print "nothing to prove"\n')
            done = _run(["test", str(path)], cwd=tmp)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("0 assertion(s)", done.stderr)


if __name__ == "__main__":
    unittest.main()
