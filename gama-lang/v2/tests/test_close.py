"""A closing that can be recomputed — and the arithmetic it refuses to guess."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_close as C

PROGRAM = """
prove inv1 = { account: "1200", currency: "BAM", amount: "117.00" }
prove inv2 = { account: "1200", currency: "BAM", amount: "234.00" }
prove inv3 = { account: "6000", currency: "BAM", amount: "50.00" }
"""


class ClosingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.ledger = self.dir / "l.jsonl"
        self._write(PROGRAM)

    def test_a_journal_is_not_a_receipts_ledger(self):
        """Pointing close at a journal must say so, not report a hash mismatch in record 1."""
        journal = self.dir / "j.jsonl"
        journal.write_text(json.dumps({"scheme": "gama-l.journal/1", "number": "202612-0001",
                                       "date": "2026-12-01", "description": "x", "currency": "BAM",
                                       "lines": [{"account": "kupci", "debit": "1.00"},
                                                 {"account": "prihodi", "credit": "1.00"}],
                                       "prev": "GENESIS", "sha256": "0" * 64}) + "\n")
        with self.assertRaises(C.CloseError) as caught:
            C.build(str(journal))
        self.assertEqual(caught.exception.code, "close_wrong_ledger")
        self.assertIn("journal-balance", caught.exception.message)

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, program):
        (self.dir / "p.gm").write_text(program)
        env = dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_PROOF_LEDGER=str(self.ledger))
        done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"],
                              cwd=str(self.dir), env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def _append_raw(self, value):
        """Append a record with a valid hash but an arbitrary value (no interpreter in the way)."""
        import gama_receipt as R
        records = R.load_records(str(self.ledger))
        prev = records[-1]["sha256"] if records else "GENESIS"
        record = {"name": "raw%d" % (len(records) + 1), "value": value, "prev": prev}
        record["sha256"] = R.record_hash(record)
        record["id"] = record["sha256"][:16]
        with open(self.ledger, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")

    def test_the_totals_are_the_ones_in_the_receipts(self):
        body = C.build(str(self.ledger))
        self.assertEqual(body["accounts"]["1200"]["total"], "351.00")
        self.assertEqual(body["accounts"]["6000"]["total"], "50.00")
        self.assertEqual(body["total"], "401.00")
        self.assertEqual(body["count"], 3)

    def test_cover_accepts_a_directory_of_closings(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            first = C.build(str(self.ledger), 1, 1)
            second = C.build(str(self.ledger), 2, 3, first)
            for name, body in (("close-1.json", first), ("close-2.json", second)):
                (out / name).write_text(json.dumps(body))
            env = dict(os.environ, PYTHONPATH=str(ROOT))
            done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt",
                                   "close-cover", str(out)], env=env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertEqual(json.loads(done.stdout)["covered_records"], 3)

    def test_cover_reports_a_gap_between_two_closings(self):
        first = C.build(str(self.ledger), 1, 1)
        third = C.build(str(self.ledger), 3, 3)
        result = C.cover([first, third])
        self.assertFalse(result["ok"])
        self.assertEqual(result["gaps"], [{"after": 1, "before": 3, "missing": 1}])

    def test_cover_accepts_a_contiguous_run(self):
        first = C.build(str(self.ledger), 1, 2)
        second = C.build(str(self.ledger), 3, 3, first)
        result = C.cover([second, first])
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["covered_records"], 3)
        self.assertEqual([r["from_index"] for r in result["ranges"]], [1, 3])

    def test_cover_reports_an_overlap(self):
        first = C.build(str(self.ledger), 1, 2)
        again = C.build(str(self.ledger), 1, 2)
        result = C.cover([first, again])
        self.assertFalse(result["ok"])
        self.assertEqual(result["overlaps"], [{"from": 1, "to": 2}])

    def test_cover_reports_a_broken_close_chain(self):
        first = C.build(str(self.ledger), 1, 1)
        stranger = dict(C.build(str(self.ledger), 2, 2), prev_close="0" * 64)
        result = C.cover([first, stranger])
        self.assertFalse(result["ok"])
        self.assertTrue(result["problems"][0].startswith("broken_close_chain"))

    def test_a_period_selects_its_records(self):
        import datetime
        body = C.build(str(self.ledger), period=datetime.date.today().strftime("%Y-%m"))
        self.assertEqual(body["count"], 3)
        self.assertEqual(body["period"], datetime.date.today().strftime("%Y-%m"))
        self.assertTrue(C.verify(body, str(self.ledger))["ok"])

    def test_a_period_without_receipts_is_refused(self):
        with self.assertRaises(C.CloseError) as caught:
            C.build(str(self.ledger), period="1999-01")
        self.assertEqual(caught.exception.code, "close_empty_period")

    def test_a_malformed_period_is_refused(self):
        for bad in ("2026-13", "2026", "december"):
            with self.assertRaises(C.CloseError) as caught:
                C.build(str(self.ledger), period=bad)
            self.assertEqual(caught.exception.code, "close_bad_period")

    def test_a_period_and_an_index_range_together_are_refused(self):
        with self.assertRaises(C.CloseError) as caught:
            C.build(str(self.ledger), 1, 2, None, "2026-12")
        self.assertEqual(caught.exception.code, "close_bad_period")

    def test_the_csv_has_one_row_per_account_and_a_total(self):
        text = C.to_csv(C.build(str(self.ledger)))
        lines = text.strip().splitlines()
        self.assertEqual(lines[0], "account,currency,count,total")
        self.assertIn("1200,BAM,2,351.00", lines)
        self.assertEqual(lines[-1], "TOTAL,BAM,3,401.00")

    def test_the_csv_omits_a_total_when_currencies_differ(self):
        self._write('prove e = { account: "9999", currency: "EUR", amount: "9.00" }\n')
        text = C.to_csv(C.build(str(self.ledger)))
        self.assertNotIn("TOTAL", text)
        self.assertIn("1200,BAM,2,351.00", text)
        self.assertIn("9999,EUR,1,9.00", text)

    def test_a_closing_verifies_against_its_own_ledger(self):
        body = C.build(str(self.ledger))
        result = C.verify(body, str(self.ledger))
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["recomputed"])

    def test_a_changed_total_is_caught(self):
        body = C.build(str(self.ledger))
        body["accounts"]["1200"]["total"] = "999.00"
        result = C.verify(body, str(self.ledger))
        self.assertFalse(result["ok"])
        self.assertTrue(any(item.endswith("_mismatch") for item in result["problems"]))

    def test_a_removed_receipt_changes_the_records_digest(self):
        body = C.build(str(self.ledger))
        lines = self.ledger.read_text().splitlines()
        self.ledger.write_text("\n".join([lines[0], lines[2]]) + "\n")
        result = C.verify(body, str(self.ledger))
        self.assertFalse(result["ok"])
        self.assertIn("close_chain_broken", result["problems"])

    def test_a_float_amount_is_refused(self):
        self._append_raw({"account": "1", "currency": "BAM", "amount": 10.5})
        with self.assertRaises(C.CloseError) as caught:
            C.build(str(self.ledger))
        self.assertEqual(caught.exception.code, "close_float_amount")

    def test_a_receipt_without_an_amount_is_refused_not_skipped(self):
        self._write('prove note = { text: "no money here" }\n')
        with self.assertRaises(C.CloseError) as caught:
            C.build(str(self.ledger))
        self.assertEqual(caught.exception.code, "close_not_amount")

    def test_two_currencies_in_one_account_are_refused(self):
        self._write('prove e = { account: "1200", currency: "EUR", amount: "9.00" }\n')
        with self.assertRaises(C.CloseError) as caught:
            C.build(str(self.ledger))
        self.assertEqual(caught.exception.code, "close_mixed_currency")

    def test_a_third_decimal_in_bam_is_refused(self):
        self._write('prove e = { account: "1", currency: "BAM", amount: "1.001" }\n')
        with self.assertRaises(C.CloseError) as caught:
            C.build(str(self.ledger))
        self.assertEqual(caught.exception.code, "close_scale")

    def test_a_closing_range_must_continue_the_previous_one(self):
        first = C.build(str(self.ledger), 1, 2)
        with self.assertRaises(C.CloseError) as caught:
            C.build(str(self.ledger), 3, 3, dict(first, **{"to_index": 1}))
        self.assertEqual(caught.exception.code, "close_gap")
        second = C.build(str(self.ledger), 3, 3, first)
        self.assertEqual(second["prev_close"], first["close_id"])

    def test_a_signed_closing_reports_a_wrong_signer(self):
        seed = os.urandom(32)
        body = C.sign(C.build(str(self.ledger)), seed)
        self.assertTrue(C.verify(body, str(self.ledger))["ok"])
        other = __import__("gama_receipt").ed25519_public_key(os.urandom(32))
        self.assertIn("wrong_signer", C.verify(body, str(self.ledger), other)["problems"])

    def test_an_empty_ledger_is_refused(self):
        empty = self.dir / "empty.jsonl"
        empty.write_text("")
        with self.assertRaises(C.CloseError) as caught:
            C.build(str(empty))
        self.assertEqual(caught.exception.code, "close_empty_period")


class CloseCliTests(unittest.TestCase):
    def test_close_then_verify_round_trips_and_reports_a_bad_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            ledger = d / "l.jsonl"
            (d / "p.gm").write_text(PROGRAM)
            env = dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_PROOF_LEDGER=str(ledger))
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(d),
                           env=env, check=True, capture_output=True)
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "keygen",
                            str(d / "k.key")], env=env, check=True, capture_output=True)
            made = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "close",
                                   str(ledger), "--key", str(d / "k.key"), "--out", str(d / "c.json")],
                                  env=env, capture_output=True, text=True)
            self.assertEqual(made.returncode, 0, made.stderr)
            checked = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt",
                                      "close-verify", str(d / "c.json"), "--ledger", str(ledger),
                                      "--pubkey", str(d / "k.key.pub")],
                                     env=env, capture_output=True, text=True)
            self.assertEqual(checked.returncode, 0, checked.stdout)
            self.assertTrue(json.loads(checked.stdout)["ok"])


if __name__ == "__main__":
    unittest.main()
