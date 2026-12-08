"""The QR payload: TLV bytes with a signature a scanner can check offline."""
import base64
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_qr
import gama_receipt as R


class QrTests(unittest.TestCase):
    def setUp(self):
        self.seed = os.urandom(32)
        self.public = R.ed25519_public_key(self.seed)
        self.head = "a" * 64

    def _payload(self, head=None, count=3):
        head = head or self.head
        sig = base64.b64encode(R.ed25519_sign(self.seed, gama_qr.signature_payload(head, count))).decode()
        return gama_qr.encode(head, count, "0123456789abcdef", sig, "2026-12-07T20:00:00+00:00")

    def test_round_trip(self):
        fields = gama_qr.decode(self._payload())
        self.assertEqual(fields["head"], self.head)
        self.assertEqual(fields["count"], "3")
        self.assertEqual(fields["key_id"], "0123456789abcdef")

    def test_the_right_key_verifies(self):
        result = gama_qr.verify_with_key(self._payload(), self.public)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["signature_ok"])

    def test_a_changed_head_breaks_the_signature(self):
        raw = base64.b64decode(self._payload())
        tampered = base64.b64encode(raw.replace(b"a" * 64, b"b" * 64)).decode()
        result = gama_qr.verify_with_key(tampered, self.public)
        self.assertFalse(result["ok"])
        self.assertFalse(result["signature_ok"])

    def test_a_wrong_key_is_refused(self):
        result = gama_qr.verify_with_key(self._payload(), R.ed25519_public_key(os.urandom(32)))
        self.assertFalse(result["ok"])
        self.assertIn("does not verify", result["problems"][0])

    def test_without_a_key_the_signature_is_reported_as_unchecked(self):
        result = gama_qr.verify(self._payload())
        self.assertTrue(result["ok"])
        self.assertFalse(result["signature_checked"])
        self.assertNotIn("signature_ok", result)

    def test_a_forged_blob_passes_the_shape_check_but_fails_with_the_key(self):
        forged = base64.b64encode(
            R.ed25519_sign(os.urandom(32), gama_qr.signature_payload(self.head, 3))).decode()
        payload = gama_qr.encode(self.head, 3, "0123456789abcdef", forged)
        self.assertTrue(gama_qr.verify(payload)["ok"])          # shape only
        checked = gama_qr.verify(payload, self.public)
        self.assertFalse(checked["ok"])
        self.assertTrue(checked["signature_checked"])

    def test_a_truncated_payload_is_refused(self):
        payload = self._payload()
        raw = base64.b64decode(payload)
        broken = base64.b64encode(raw[:-5]).decode()
        result = gama_qr.verify(broken)
        self.assertFalse(result["ok"])

    def test_a_document_payload_round_trips_and_is_signed_over_doc_id_and_pih(self):
        doc = {"doc_id": "a" * 64, "pih": "b" * 64, "total": "117.00", "currency": "BAM"}
        payload, public_b64 = gama_qr.document_payload(doc, self.seed)
        result = gama_qr.verify_document(payload, self.public)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["signature_ok"])
        self.assertEqual(result["doc_id"], doc["doc_id"])
        self.assertEqual(result["total"], "117.00")
        self.assertEqual(base64.b64decode(public_b64), self.public)

    def test_swapping_the_pih_breaks_a_document_signature(self):
        doc = {"doc_id": "a" * 64, "pih": "b" * 64}
        payload, _ = gama_qr.document_payload(doc, self.seed)
        raw = base64.b64decode(payload).replace(b"b" * 64, b"c" * 64)
        result = gama_qr.verify_document(base64.b64encode(raw).decode(), self.public)
        self.assertFalse(result["ok"])
        self.assertFalse(result["signature_ok"])

    def test_a_document_without_ids_is_refused(self):
        with self.assertRaises(gama_qr.QrError):
            gama_qr.document_payload({"doc_id": "short", "pih": "b" * 64}, self.seed)

    def test_a_document_without_a_key_is_only_shape_checked(self):
        doc = {"doc_id": "a" * 64, "pih": "b" * 64}
        payload, _ = gama_qr.document_payload(doc, self.seed)
        result = gama_qr.verify_document(payload)
        self.assertTrue(result["ok"])
        self.assertFalse(result["signature_checked"])

    def test_the_cli_emits_and_scans(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            env = dict(os.environ, PYTHONPATH=str(ROOT))
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "keygen",
                            str(d / "k.key")], env=env, check=True, capture_output=True)
            (d / "p.gm").write_text("prove a = { x: 1 }\n")
            ledger = d / "l.jsonl"
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(d),
                           env=dict(env, GAMA_L_PROOF_LEDGER=str(ledger)), check=True,
                           capture_output=True)
            made = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "qr",
                                   str(ledger), "--key", str(d / "k.key")], env=env,
                                  capture_output=True, text=True, check=True)
            payload = made.stdout.strip()
            good = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "scan",
                                   payload, "--pubkey", str(d / "k.key.pub")], env=env,
                                  capture_output=True, text=True)
            self.assertEqual(good.returncode, 0, good.stdout)
            self.assertIn('"ok": true', good.stdout)


if __name__ == "__main__":
    unittest.main()
