"""A reviewer package: move it anywhere, check it offline, get told which file moved."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_pack as P

PROGRAM = """
prove inv1 = { account: "1200", currency: "BAM", amount: "117.00" }
prove inv2 = { account: "1200", currency: "BAM", amount: "234.00" }
prove inv3 = { account: "6000", currency: "BAM", amount: "50.00" }
"""


class PackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.ledger = self.dir / "l.jsonl"
        (self.dir / "p.gm").write_text(PROGRAM)
        subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(self.dir),
                       check=True, capture_output=True,
                       env=dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_PROOF_LEDGER=str(self.ledger)))
        self.seed = os.urandom(32)
        self.public = __import__("gama_receipt").ed25519_public_key(self.seed)

    def tearDown(self):
        self.tmp.cleanup()

    def _pack(self, name="pack", **kwargs):
        out = self.dir / name
        P.build(str(self.ledger), str(out), self.seed, **kwargs)
        return out

    def test_the_package_carries_the_receipts_it_sums(self):
        out = self._pack()
        self.assertTrue((out / "close.json").exists())
        self.assertTrue((out / "manifest.json").exists())
        lines = (out / "receipts.jsonl").read_text().splitlines()
        self.assertEqual(len(lines), 3)

    def test_a_clean_package_verifies_without_the_original_ledger(self):
        out = self._pack()
        moved = self.dir / "moved"
        out.rename(moved)
        result = P.verify(str(moved), self.public)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["recomputed"])
        self.assertTrue(result["signed"])

    def test_a_changed_receipt_is_named_in_the_verdict(self):
        out = self._pack()
        lines = (out / "receipts.jsonl").read_text().splitlines()
        record = json.loads(lines[0])
        record["value"]["amount"] = "999.00"
        lines[0] = json.dumps(record)
        (out / "receipts.jsonl").write_text("\n".join(lines) + "\n")
        result = P.verify(str(out), self.public)
        self.assertFalse(result["ok"])
        self.assertIn("file_changed: receipts.jsonl", result["problems"])
        self.assertIn("close_hash_mismatch", result["problems"])

    def test_a_changed_total_in_the_closing_is_caught(self):
        out = self._pack()
        closing = json.loads((out / "close.json").read_text())
        closing["total"] = "999.00"
        (out / "close.json").write_text(json.dumps(closing))
        result = P.verify(str(out), self.public)
        self.assertFalse(result["ok"])
        self.assertIn("file_changed: close.json", result["problems"])

    def test_a_key_that_did_not_sign_is_reported(self):
        out = self._pack()
        other = __import__("gama_receipt").ed25519_public_key(os.urandom(32))
        self.assertIn("wrong_signer", P.verify(str(out), other)["problems"])

    def test_an_unsigned_package_says_so(self):
        out = self.dir / "unsigned"
        P.build(str(self.ledger), str(out), None)
        result = P.verify(str(out))
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["signed"])

    def test_a_missing_package_is_a_clear_error(self):
        result = P.verify(str(self.dir / "nothing-here"))
        self.assertFalse(result["ok"])
        self.assertTrue(result["problems"][0].startswith("unreadable_package"))


class PackCliTests(unittest.TestCase):
    def test_close_pack_then_verify_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            ledger = d / "l.jsonl"
            (d / "p.gm").write_text(PROGRAM)
            env = dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_PROOF_LEDGER=str(ledger))
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(d),
                           env=env, check=True, capture_output=True)
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "keygen",
                            str(d / "k.key")], env=env, check=True, capture_output=True)
            made = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt",
                                   "close-pack", str(ledger), "--out", str(d / "pack"),
                                   "--key", str(d / "k.key")],
                                  env=env, capture_output=True, text=True)
            self.assertEqual(made.returncode, 0, made.stderr)
            checked = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt",
                                      "close-pack-verify", str(d / "pack"),
                                      "--pubkey", str(d / "k.key.pub")],
                                     env=env, capture_output=True, text=True)
            self.assertEqual(checked.returncode, 0, checked.stdout)
            self.assertTrue(json.loads(checked.stdout)["ok"])


if __name__ == "__main__":
    unittest.main()
