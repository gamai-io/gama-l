"""Receipts signed with Ed25519: created by keygen, checked offline, refused when altered."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PROGRAM = 'prove doc.posted {\n  invoice: "MOCK-1",\n  total: 117.00\n}\nverify doc.posted\n'


class SignedReceiptTests(unittest.TestCase):
    def _cli(self, args, env, cwd):
        return subprocess.run([sys.executable, str(ROOT / "gamal2.py")] + args, cwd=str(cwd),
                              env=env, capture_output=True, text=True, timeout=120)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.env = dict(os.environ, PYTHONPATH=str(ROOT))
        made = self._cli(["receipt", "keygen", ".gama/receipt.key"], self.env, self.dir)
        self.assertEqual(made.returncode, 0, made.stderr)
        self.key_id = json.loads(made.stdout)["key_id"]
        (self.dir / "p.gm").write_text(PROGRAM)
        self.ledger = self.dir / "l.jsonl"
        self.env["GAMA_L_PROOF_LEDGER"] = str(self.ledger)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_receipt_is_signed_and_checks(self):
        run = self._cli(["run", "p.gm"], self.env, self.dir)
        self.assertEqual(run.returncode, 0, run.stderr)
        record = json.loads(self.ledger.read_text().splitlines()[0])
        self.assertEqual(record["sig_alg"], "ed25519")
        self.assertEqual(len(record["sig"]), 88)
        verify = self._cli(["receipt", "verify", "l.jsonl"], self.env, self.dir)
        self.assertEqual(verify.returncode, 0, verify.stdout)
        self.assertNotIn("signature_not_checked", verify.stdout)

    def test_a_changed_signature_is_refused(self):
        self._cli(["run", "p.gm"], self.env, self.dir)
        record = json.loads(self.ledger.read_text().splitlines()[0])
        record["sig"] = "A" * 88
        self.ledger.write_text(json.dumps(record) + "\n")
        verify = self._cli(["receipt", "verify", "l.jsonl"], self.env, self.dir)
        self.assertEqual(verify.returncode, 1)
        self.assertIn("bad_signature", verify.stdout)

    def test_a_different_signer_is_refused_when_pinned(self):
        self._cli(["run", "p.gm"], self.env, self.dir)
        other = self.dir / "other"
        other.mkdir()
        self._cli(["receipt", "keygen", "k"], self.env, other)
        env = dict(self.env, GAMA_L_PROOF_PUBKEY=str(other / "k.pub"))
        verify = self._cli(["receipt", "verify", "l.jsonl"], env, self.dir)
        self.assertEqual(verify.returncode, 1)
        self.assertIn("wrong_signer", verify.stdout)

    def test_an_unsigned_ledger_fails_require_signature(self):
        unsigned = dict(self.env, GAMA_L_PROOF_SIGN="0",
                        GAMA_L_PROOF_KEY_FILE=str(self.dir / "missing.key"))
        (self.dir / ".gama" / "receipt.key").rename(self.dir / "saved.key")
        run = self._cli(["run", "p.gm"], unsigned, self.dir)
        self.assertEqual(run.returncode, 0, run.stderr)
        verify = self._cli(["receipt", "verify", "l.jsonl", "--require-signature"], unsigned, self.dir)
        self.assertEqual(verify.returncode, 1)
        self.assertIn("missing_signature", verify.stdout)


if __name__ == "__main__":
    unittest.main()
