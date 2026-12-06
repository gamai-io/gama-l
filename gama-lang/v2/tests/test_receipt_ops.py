"""Offline receipt operations: hashes, witness signatures, mandate wrapping."""
import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gamal2  # noqa: E402
import gama_receipt as R  # noqa: E402


class ReceiptHashTests(unittest.TestCase):
    def test_hash_matches_the_interpreter(self):
        rec = {"name": "doc.posted", "value": {"invoice": "MOCK-1", "total": 117.0},
               "prev": "GENESIS"}
        raw = gamal2._proof_raw(rec["name"], rec["value"])
        payload = gamal2._proof_payload("GENESIS", raw, None, None)
        self.assertEqual(R.record_hash(rec), hashlib.sha256(payload.encode()).hexdigest())

    def test_intent_changes_the_hash(self):
        base = {"name": "a", "value": 1, "prev": "GENESIS"}
        self.assertNotEqual(R.record_hash(base), R.record_hash(dict(base, intent="post")))


class Ed25519Tests(unittest.TestCase):
    # RFC 8032 section 7.1, test 1 (empty message)
    PUB = "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
    SIG = ("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
           "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")

    def test_rfc8032_vector_verifies(self):
        self.assertTrue(R.ed25519_verify(bytes.fromhex(self.PUB), bytes.fromhex(self.SIG), b""))

    def test_flipped_bit_fails(self):
        bad = bytearray(bytes.fromhex(self.SIG)); bad[0] ^= 1
        self.assertFalse(R.ed25519_verify(bytes.fromhex(self.PUB), bytes(bad), b""))

    def test_wrong_message_fails(self):
        self.assertFalse(R.ed25519_verify(bytes.fromhex(self.PUB), bytes.fromhex(self.SIG), b"x"))


class WitnessAndWrapTests(unittest.TestCase):
    def _ledger(self, tmp):
        return Path(tmp) / "l.jsonl"

    def test_witness_signature_is_checked(self):
        rec = {"name": "doc", "value": 1, "prev": "GENESIS"}
        digest = R.record_hash(rec)
        good = {"alg": "ed25519",
                "public_key": base64.b64encode(bytes.fromhex(Ed25519Tests.PUB)).decode(),
                "sig": base64.b64encode(bytes.fromhex(Ed25519Tests.SIG)).decode()}
        self.assertEqual(R.check_witnesses({"witnesses": [good]}, ""), [])  # empty message signed
        self.assertEqual(R.check_witnesses({"witnesses": [dict(good, sig=base64.b64encode(b"x" * 64).decode())]}, digest),
                         ["witness_1:bad_signature"])

    def test_wrap_mandate_makes_an_envelope(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "m.json"
            src.write_text(json.dumps({"body": {"amount": "117.00", "payee": "X"},
                                       "hash": "a" * 64}))
            out = Path(tmp) / "env.json"
            result = R.wrap_mandate(str(src), out=str(out))
            self.assertTrue(result["ok"], result)
            env = json.loads(out.read_text())
            self.assertEqual(env["schema"], "gamai.receipt/1")
            self.assertEqual(env["hashes"]["mandate"], "a" * 64)

    def test_cli_verify_reports_a_tampered_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "l.jsonl"
            rec = {"name": "doc.posted", "value": {"total": 117.0}, "prev": "GENESIS"}
            digest = R.record_hash(rec)
            rec.update({"sha256": digest, "id": digest[:16]})
            ledger.write_text(json.dumps(rec) + "\n")
            good = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "verify",
                                   str(ledger), "--json"], capture_output=True, text=True)
            self.assertEqual(good.returncode, 0, good.stdout + good.stderr)
            ledger.write_text(json.dumps(dict(rec, value={"total": 117.01})) + "\n")
            bad = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "verify",
                                  str(ledger), "--json"], capture_output=True, text=True)
            self.assertEqual(bad.returncode, 1, bad.stdout)
            self.assertIn("hash_mismatch", bad.stdout)


if __name__ == "__main__":
    unittest.main()
