"""Merging two copies: only when one extends the other, and with a proof that can be checked."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_receipt as R

BASE = """
prove a = { x: 1 }
prove b = { x: 2 }
"""

LONGER = BASE + "prove c = { x: 3 }\n"


class MergeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.a = self.dir / "a.jsonl"
        self.b = self.dir / "b.jsonl"
        self._run(BASE, self.a)
        self._run(LONGER, self.b)

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, program, ledger):
        (self.dir / "p.gm").write_text(program)
        env = dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_PROOF_LEDGER=str(ledger))
        subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(self.dir),
                       env=env, check=True, capture_output=True)

    def test_the_longer_copy_is_taken_and_the_proof_names_both_heads(self):
        out = self.dir / "m.jsonl"
        result = R.merge_files(str(self.a), str(self.b), str(out))
        self.assertTrue(result["ok"])
        self.assertEqual(result["proof"]["taken_from"], "b")
        self.assertEqual(result["proof"]["merged_count"], 3)
        self.assertEqual(result["proof"]["common_prefix"], 2)
        self.assertEqual(len(R.load_records(str(out))), 3)

    def test_identical_copies_merge_to_the_same_ledger(self):
        out = self.dir / "m.jsonl"
        result = R.merge_files(str(self.a), str(self.a), str(out))
        self.assertTrue(result["ok"])
        self.assertEqual(result["proof"]["taken_from"], "identical")

    def test_diverged_copies_are_refused_with_the_index(self):
        lines = self.b.read_text().splitlines()
        record = json.loads(lines[1])
        record["value"] = {"x": 99}
        record["sha256"] = R.record_hash(record)
        record["id"] = record["sha256"][:16]
        lines[1] = json.dumps(record)
        self.b.write_text("\n".join(lines) + "\n")
        out = self.dir / "m.jsonl"
        result = R.merge_files(str(self.a), str(self.b), str(out))
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "merge_diverged")
        self.assertEqual(result["first_divergence"], 2)
        self.assertFalse(out.exists())

    def test_a_record_that_no_longer_hashes_to_itself_is_refused(self):
        lines = self.a.read_text().splitlines()
        record = json.loads(lines[0])
        record["value"] = {"x": 7}          # content edited, stored sha256 left alone
        lines[0] = json.dumps(record)
        self.a.write_text("\n".join(lines) + "\n")
        result = R.merge_files(str(self.a), str(self.b), str(self.dir / "m.jsonl"))
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "merge_hash_mismatch")
        self.assertEqual(result["index"], 1)
        self.assertFalse((self.dir / "m.jsonl").exists())

    def test_a_signed_proof_verifies_and_a_wrong_key_is_reported(self):
        seed = os.urandom(32)
        out = self.dir / "m.jsonl"
        proof = R.merge_files(str(self.a), str(self.b), str(out), seed)["proof"]
        self.assertTrue(R.verify_merge(proof, str(out), R.ed25519_public_key(seed))["ok"])
        other = R.ed25519_public_key(os.urandom(32))
        self.assertIn("wrong_signer", R.verify_merge(proof, str(out), other)["problems"])

    def test_a_proof_does_not_cover_a_different_ledger(self):
        out = self.dir / "m.jsonl"
        proof = R.merge_files(str(self.a), str(self.b), str(out))["proof"]
        self.assertIn("merged_head_mismatch", R.verify_merge(proof, str(self.a))["problems"])


class MergeCliTests(unittest.TestCase):
    def test_merge_then_verify_and_refusal_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            env = dict(os.environ, PYTHONPATH=str(ROOT))
            def build(program, ledger):
                (d / "p.gm").write_text(program)
                subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(d),
                               env=dict(env, GAMA_L_PROOF_LEDGER=str(ledger)), check=True,
                               capture_output=True)
            build(BASE, d / "a.jsonl")
            build(LONGER, d / "b.jsonl")
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "keygen",
                            str(d / "k.key")], env=env, check=True, capture_output=True)
            merged = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "merge",
                                     str(d / "a.jsonl"), str(d / "b.jsonl"), "--out", str(d / "m.jsonl"),
                                     "--proof", str(d / "p.json"), "--key", str(d / "k.key")],
                                    env=env, capture_output=True, text=True)
            self.assertEqual(merged.returncode, 0, merged.stderr)
            checked = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt",
                                      "merge-verify", str(d / "p.json"), "--ledger", str(d / "m.jsonl"),
                                      "--pubkey", str(d / "k.key.pub")],
                                     env=env, capture_output=True, text=True)
            self.assertEqual(checked.returncode, 0, checked.stdout)


if __name__ == "__main__":
    unittest.main()
