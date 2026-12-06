"""The 60-second demo: one command, then a second process verifies the receipt."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(args, cwd):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT)
    env.pop("GAMA_L_PROOF_KEY", None)
    return subprocess.run([sys.executable, str(ROOT / "gamal2.py")] + args, cwd=str(cwd),
                          env=env, capture_output=True, text=True, timeout=180)


class PlayTests(unittest.TestCase):
    def test_play_runs_and_verifies_in_another_process(self):
        with tempfile.TemporaryDirectory() as tmp:
            done = _run(["play"], tmp)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertIn("second process verified", done.stdout)
            self.assertIn('"ok": true', done.stdout)

    def test_version_prints_something(self):
        with tempfile.TemporaryDirectory() as tmp:
            done = _run(["--version"], tmp)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertTrue(done.stdout.startswith("gama-l "), done.stdout)


if __name__ == "__main__":
    unittest.main()
