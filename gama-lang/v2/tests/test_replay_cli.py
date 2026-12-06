"""Two runs of the same file must produce the same receipt."""
import json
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
                          env=env, capture_output=True, text=True, timeout=300)


class ReplayTests(unittest.TestCase):
    def test_replay_of_a_proof_is_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "p.gm"
            src.write_text('prove doc.posted {\n  invoice: "MOCK-1",\n  total: 117.00\n}\n')
            done = _run(["replay", "p.gm"], tmp)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            report = json.loads(done.stdout.strip().splitlines()[-1])
            self.assertTrue(report["same_receipts"])
            self.assertTrue(report["same_output"])
            self.assertEqual(report["receipts"], 1)

    def test_replay_reports_a_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            done = _run(["replay", "nope.gm"], tmp)
            self.assertEqual(done.returncode, 2)
            self.assertIn("no such file", done.stderr)


if __name__ == "__main__":
    unittest.main()
