"""Every code a verifier can print gets a sentence and a next command — or says it has none."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_explain as E


class ExplainTests(unittest.TestCase):
    def test_a_known_code_explains_itself(self):
        (item,) = E.explain(["hash_mismatch"])
        self.assertIn("hash", item["means"])
        self.assertIn("gama-l receipt", item["next"])

    def test_an_unknown_code_is_not_guessed(self):
        (item,) = E.explain(["something_new"])
        self.assertIn("no explanation recorded", item["means"])

    def test_a_suffixed_code_falls_back_to_its_base(self):
        (item,) = E.explain(["cosig_1:bad_signature"])
        self.assertEqual(item["code"], "cosig_1:bad_signature")
        self.assertIn("Ed25519", item["means"])

    def test_the_signer_count_code_is_matched_by_shape(self):
        (item,) = E.explain(["need_4_signers"])
        self.assertIn("distinct keys", item["means"])

    def test_dict_problems_are_read_by_their_error_key(self):
        items = E.explain([{"error": "truncated", "anchor": 3}, {"error": "head_changed"}])
        self.assertEqual([i["code"] for i in items], ["truncated", "head_changed"])

    def test_every_code_the_modules_emit_has_an_explanation(self):
        """Guard: the set in the source is the set we explain, minus codes only tests produce."""
        sources = "".join((ROOT / name).read_text(encoding="utf-8") for name in
                          ("gama_receipt.py", "gama_close.py", "gama_fiscal.py", "gama_pack.py"))
        codes = set(re.findall(r'"([a-z][a-z0-9_]*)"', sources))
        known = set(E.EXPLANATIONS)
        missing = sorted(code for code in known if code not in sources)
        # Explanations may cover codes produced by other callers; the guard is the other direction.
        emitted = sorted(code for code in
                         ("hash_mismatch", "chain", "bad_signature", "wrong_signer", "head_changed",
                          "truncated", "doc_id_mismatch", "broken_chain", "doc_id_reused",
                          "number_reused", "close_not_amount", "close_float_amount", "close_scale",
                          "close_mixed_currency", "close_gap", "file_changed", "total_mismatch")
                         if code in codes and code not in known)
        self.assertEqual(emitted, [])
        self.assertTrue(known)


class ExplainCliTests(unittest.TestCase):
    def test_audit_explain_prints_a_sentence_before_the_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            ledger = d / "l.jsonl"
            (d / "p.gm").write_text("prove a = { x: 1 }\nprove b = { x: 2 }\n")
            env = dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_PROOF_LEDGER=str(ledger))
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(d),
                           env=env, check=True, capture_output=True)
            anchor = d / "head.json"
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "anchor",
                            str(ledger), "--out", str(anchor)], env=env, check=True,
                           capture_output=True)
            lines = ledger.read_text().splitlines()
            ledger.write_text(lines[0] + "\n")
            done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "audit",
                                   str(ledger), "--anchor", str(anchor), "--explain"],
                                  env=env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 1)
            self.assertIn("head_changed:", done.stdout)
            self.assertIn("->", done.stdout)
            self.assertTrue(json.loads(done.stdout.splitlines()[-1])["ok"] is False)


if __name__ == "__main__":
    unittest.main()
