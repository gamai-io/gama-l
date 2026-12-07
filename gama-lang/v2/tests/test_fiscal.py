"""A fiscal profile: fields, a chained document id, and what a verifier can still catch."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_fiscal as F

DOCS = [
    {"number": "1/2026", "issued_at": "2026-12-01", "currency": "BAM", "total": "117.00"},
    {"number": "2/2026", "issued_at": "2026-12-02", "currency": "BAM", "total": "234.00"},
    {"number": "3/2026", "issued_at": "2026-12-03", "currency": "BAM", "total": "351.00"},
]


class FiscalTests(unittest.TestCase):
    def setUp(self):
        self.sealed = F.chain(DOCS)

    def test_the_first_document_points_at_genesis(self):
        self.assertEqual(self.sealed[0]["pih"], F.GENESIS)

    def test_each_document_points_at_the_previous_id(self):
        self.assertEqual(self.sealed[1]["pih"], self.sealed[0]["doc_id"])
        self.assertEqual(self.sealed[2]["pih"], self.sealed[1]["doc_id"])

    def test_a_clean_chain_verifies(self):
        result = F.verify_chain(self.sealed)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["documents"], 3)
        self.assertEqual(result["head"], self.sealed[-1]["doc_id"])

    def test_a_changed_amount_is_caught(self):
        sealed = [dict(doc) for doc in self.sealed]
        sealed[1]["total"] = "999.00"
        errors = [p["error"] for p in F.verify_chain(sealed)["problems"]]
        self.assertIn("doc_id_mismatch", errors)

    def test_a_document_inserted_in_the_middle_breaks_the_links(self):
        sealed = list(self.sealed)
        sealed.insert(1, dict(self.sealed[0], number="9/2026"))
        errors = [p["error"] for p in F.verify_chain(sealed)["problems"]]
        self.assertIn("broken_chain", errors)
        self.assertIn("doc_id_reused", errors)

    def test_a_reused_number_is_caught_even_when_the_ids_differ(self):
        sealed = F.chain(list(DOCS), )
        sealed[1]["number"] = sealed[0]["number"]
        sealed[1]["doc_id"] = F.digest(sealed[1])
        sealed[2]["pih"] = sealed[1]["doc_id"]
        errors = [p["error"] for p in F.verify_chain(sealed)["problems"]]
        self.assertIn("number_reused", errors)

    def test_the_profile_is_inside_the_digest(self):
        self.assertNotEqual(F.digest(self.sealed[0], "gama-l.invoice/1"),
                            F.digest(self.sealed[0], "gama-l.invoice/2"))

    def test_a_missing_field_is_refused_with_a_reason(self):
        with self.assertRaises(F.FiscalError) as caught:
            F.chain([{"number": "1/2026", "issued_at": "2026-12-01", "currency": "BAM"}])
        self.assertIn("total", str(caught.exception))

    def test_placing_a_document_after_the_wrong_parent_is_refused(self):
        doc = dict(self.sealed[2])          # points at sealed[1]
        with self.assertRaises(F.FiscalError) as caught:
            F.doc_id(doc, self.sealed[0]["doc_id"])
        self.assertIn("pih", str(caught.exception))

    def test_doc_id_and_digest_agree_for_the_same_position(self):
        doc = {key: value for key, value in self.sealed[1].items() if key != "doc_id"}
        self.assertEqual(F.doc_id(doc, self.sealed[0]["doc_id"]), self.sealed[1]["doc_id"])

    def test_a_bad_pih_is_refused(self):
        with self.assertRaises(F.FiscalError):
            F.digest(dict(self.sealed[0], pih="not-a-hash"))


class CliTests(unittest.TestCase):
    def _run(self, *args):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", *args],
                              env=env, capture_output=True, text=True, timeout=120)

    def test_seal_then_verify_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "raw.jsonl").write_text("\n".join(json.dumps(doc) for doc in DOCS) + "\n")
            sealed = self._run("doc-chain", str(d / "raw.jsonl"), "--seal", str(d / "s.jsonl"))
            self.assertEqual(sealed.returncode, 0, sealed.stdout + sealed.stderr)
            checked = self._run("doc-chain", str(d / "s.jsonl"))
            self.assertEqual(checked.returncode, 0, checked.stdout)
            self.assertTrue(json.loads(checked.stdout)["ok"])

    def test_a_single_document_digest_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            doc = dict(DOCS[0], pih=F.GENESIS)
            (d / "one.json").write_text(json.dumps(doc))
            done = self._run("doc-digest", str(d / "one.json"))
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(json.loads(done.stdout)["doc_id"], F.digest(doc))


if __name__ == "__main__":
    unittest.main()
