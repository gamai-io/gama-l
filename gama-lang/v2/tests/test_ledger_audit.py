"""Sequence numbers and the ledger audit: an excised record must not look like a valid chain."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = "prove a = { x: 1 }\nprove b = { x: 2 }\nprove c = { x: 3 }\n"


class LedgerAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "p.gm").write_text(PROGRAM)
        self.ledger = self.dir / "l.jsonl"
        env = dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_PROOF_LEDGER=str(self.ledger))
        done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"],
                              cwd=str(self.dir), env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)

    def tearDown(self):
        self.tmp.cleanup()

    def _audit(self, *args):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "audit",
                               str(self.ledger), *args],
                              env=env, capture_output=True, text=True, timeout=120)
        return done, json.loads(done.stdout)

    def test_a_clean_ledger_passes_the_audit(self):
        done, result = self._audit()
        self.assertEqual(done.returncode, 0)
        self.assertTrue(result["ok"])
        self.assertEqual(result["records"], 3)

    def test_a_removed_record_breaks_the_chain(self):
        lines = self.ledger.read_text().splitlines()
        self.ledger.write_text("\n".join(lines[:1] + lines[2:]) + "\n")
        done, result = self._audit()
        self.assertEqual(done.returncode, 1)
        errors = [p["error"] for p in result["problems"]]
        self.assertIn("chain", errors)

    def test_truncating_the_tail_is_caught_by_the_anchor(self):
        records = [json.loads(line) for line in self.ledger.read_text().splitlines()]
        anchor = self.dir / "anchor.json"
        anchor.write_text(json.dumps({"head": records[-1]["sha256"], "count": len(records)}))
        self.ledger.write_text("\n".join(self.ledger.read_text().splitlines()[:-1]) + "\n")
        done, result = self._audit("--anchor", str(anchor))
        self.assertEqual(done.returncode, 1)
        errors = [p["error"] for p in result["problems"]]
        self.assertIn("head_changed", errors)
        self.assertIn("truncated", errors)

    def test_the_ordinary_verifier_still_accepts_the_ledger(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "verify",
                               str(self.ledger)], env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("chain intact", done.stdout)


    def test_the_anchor_command_writes_head_and_count(self):
        out = self.dir / "head.json"
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "anchor",
                               str(self.ledger), "--out", str(out)],
                              env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        anchor = json.loads(out.read_text())
        self.assertEqual(anchor["count"], 3)
        self.assertEqual(len(anchor["head"]), 64)
        audit, result = self._audit("--anchor", str(out))
        self.assertEqual(audit.returncode, 0, audit.stdout)
        self.assertTrue(result["ok"])

if __name__ == "__main__":
    unittest.main()
