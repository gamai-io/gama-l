"""A proof must be verifiable by a process that never ran the code that wrote it."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(script: str, ledger: Path, cwd: Path) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["GAMA_L_PROOF_LEDGER"] = str(ledger)
    env.pop("GAMA_L_PROOF_KEY", None)
    env["PYTHONPATH"] = str(ROOT)
    return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", str(script)],
                          cwd=str(cwd), env=env, capture_output=True, text=True, timeout=120)


class CrossProcessVerifyTests(unittest.TestCase):
    def test_verify_in_a_fresh_process(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "write.gm").write_text('prove doc.posted {\n  invoice: "MOCK-1",\n  total: 117.00\n}\n')
            (d / "read.gm").write_text("verify doc.posted\n")
            ledger = d / "ledger.jsonl"

            first = _run(d / "write.gm", ledger, d)
            self.assertEqual(first.returncode, 0, first.stderr)

            second = _run(d / "read.gm", ledger, d)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertIn('"ok": true', second.stdout)

    def test_a_tampered_ledger_fails_and_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "write.gm").write_text('prove doc.posted {\n  invoice: "MOCK-1",\n  total: 117.00\n}\n')
            (d / "read.gm").write_text("verify doc.posted\n")
            ledger = d / "ledger.jsonl"
            _run(d / "write.gm", ledger, d)
            ledger.write_text(ledger.read_text().replace("117.00", "117.01"))

            bad = _run(d / "read.gm", ledger, d)
            self.assertEqual(bad.returncode, 1, bad.stdout)
            self.assertIn("hash_mismatch", bad.stdout)


if __name__ == "__main__":
    unittest.main()
