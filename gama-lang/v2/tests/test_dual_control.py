"""Two signatures on one receipt: the executor writes, the approver countersigns."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DualControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.env = dict(os.environ, PYTHONPATH=str(ROOT))
        for name in ("exec", "appr"):
            done = self._cli(["receipt", "keygen", name + ".key"])
            self.assertEqual(done.returncode, 0, done.stderr)
        (self.dir / "p.gm").write_text("prove a = { x: 1 }\n")
        self.ledger = self.dir / "l.jsonl"
        env = dict(self.env, GAMA_L_PROOF_KEY_FILE=str(self.dir / "exec.key"),
                   GAMA_L_PROOF_LEDGER=str(self.ledger))
        run = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"],
                             cwd=str(self.dir), env=env, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)

    def tearDown(self):
        self.tmp.cleanup()

    def _cli(self, args):
        return subprocess.run([sys.executable, str(ROOT / "gamal2.py")] + args, cwd=str(self.dir),
                              env=self.env, capture_output=True, text=True, timeout=120)

    def test_two_signers_satisfy_require_signers(self):
        signed = self._cli(["receipt", "cosign", "l.jsonl", "--key", "appr.key", "--role", "approver"])
        self.assertEqual(signed.returncode, 0, signed.stderr)
        self.assertEqual(json.loads(signed.stdout)["signed"], 1)
        done = self._cli(["receipt", "verify", "l.jsonl", "--require-signers", "2"])
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertNotIn("need_2_signers", done.stdout)

    def test_one_signer_is_not_enough_when_two_are_required(self):
        done = self._cli(["receipt", "verify", "l.jsonl", "--require-signers", "2"])
        self.assertEqual(done.returncode, 1)
        self.assertIn("need_2_signers", done.stdout)

    def test_a_tampered_second_signature_is_refused(self):
        self._cli(["receipt", "cosign", "l.jsonl", "--key", "appr.key"])
        record = json.loads(self.ledger.read_text().splitlines()[0])
        record["cosigs"][0]["sig"] = "A" * 88
        self.ledger.write_text(json.dumps(record) + "\n")
        done = self._cli(["receipt", "verify", "l.jsonl"])
        self.assertEqual(done.returncode, 1)
        self.assertIn("cosig_1:bad_signature", done.stdout)

    def test_a_tampered_hash_cannot_get_itself_countersigned(self):
        record = json.loads(self.ledger.read_text().splitlines()[0])
        original = record["sha256"]
        record["sha256"] = "f" * 64
        self.ledger.write_text(json.dumps(record) + "\n")
        signed = self._cli(["receipt", "cosign", "l.jsonl", "--key", "appr.key"])
        self.assertEqual(signed.returncode, 0, signed.stderr)
        done = self._cli(["receipt", "verify", "l.jsonl", "--require-signers", "2"])
        self.assertEqual(done.returncode, 1)
        self.assertIn("hash_mismatch", done.stdout)
        self.assertNotEqual(original, record["sha256"])

    def test_cosigning_twice_with_the_same_key_adds_nothing(self):
        first = self._cli(["receipt", "cosign", "l.jsonl", "--key", "appr.key"])
        second = self._cli(["receipt", "cosign", "l.jsonl", "--key", "appr.key"])
        self.assertEqual(json.loads(first.stdout)["signed"], 1)
        self.assertEqual(json.loads(second.stdout)["signed"], 0)


if __name__ == "__main__":
    unittest.main()
