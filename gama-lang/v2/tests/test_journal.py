"""A journal, a trial balance from it, and a lock that a period cannot be posted into again."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_journal as J

ENTRY = {"date": "2026-12-01", "description": "Invoice 1/2026",
         "lines": [{"account": "1200", "debit": "117.00"},
                   {"account": "6000", "credit": "117.00"}]}


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.journal = str(Path(self.tmp.name) / "j.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_balanced_entry_is_numbered_and_chained(self):
        first = J.post(self.journal, ENTRY)
        second = J.post(self.journal, ENTRY)
        self.assertEqual(first["number"], "202612-0001")
        self.assertEqual(second["number"], "202612-0002")
        self.assertEqual(second["prev"], first["sha256"])
        self.assertEqual(J.verify(self.journal)["ok"], True)

    def test_a_receipts_ledger_is_not_a_journal(self):
        """Appending a journal entry to a receipts ledger makes a file no tool can verify; refuse it."""
        receipts = str(Path(self.tmp.name) / "ledger.jsonl")
        Path(receipts).write_text(json.dumps({"name": "a", "value": {"x": 1}, "prev": "GENESIS",
                                              "sha256": "0" * 64}) + "\n")
        with self.assertRaises(J.JournalError) as caught:
            J.post(receipts, ENTRY)
        self.assertEqual(caught.exception.code, "journal_wrong_file")
        self.assertIn("receipts ledger", caught.exception.message)

    def test_an_unbalanced_entry_is_refused(self):
        bad = {"date": "2026-12-01", "lines": [{"account": "1", "debit": "10.00"},
                                               {"account": "2", "credit": "9.00"}]}
        with self.assertRaises(J.JournalError) as caught:
            J.post(self.journal, bad)
        self.assertEqual(caught.exception.code, "journal_unbalanced")
        self.assertFalse(Path(self.journal).exists())

    def test_a_line_with_both_sides_is_refused(self):
        bad = {"date": "2026-12-01", "lines": [{"account": "1", "debit": "1.00", "credit": "1.00"}]}
        with self.assertRaises(J.JournalError) as caught:
            J.post(self.journal, bad)
        self.assertEqual(caught.exception.code, "journal_bad_line")

    def test_more_decimals_than_the_currency_allows_is_refused(self):
        bad = {"date": "2026-12-01", "lines": [{"account": "1", "debit": "1.001"},
                                              {"account": "2", "credit": "1.001"}]}
        with self.assertRaises(J.JournalError) as caught:
            J.post(self.journal, bad)
        self.assertEqual(caught.exception.code, "journal_scale")

    def test_the_balance_is_computed_from_the_journal(self):
        J.post(self.journal, ENTRY)
        J.post(self.journal, {"date": "2026-11-30", "lines": [
            {"account": "1200", "debit": "50.00"}, {"account": "6000", "credit": "50.00"}]})
        total = J.balance(self.journal)
        self.assertTrue(total["ok"])
        self.assertEqual(total["accounts"]["1200"]["debit"], "167.00")
        december = J.balance(self.journal, "2026-12")
        self.assertEqual(december["accounts"]["1200"]["debit"], "117.00")

    def test_a_locked_period_refuses_a_new_entry_and_leaves_the_journal_alone(self):
        J.post(self.journal, ENTRY)
        before = Path(self.journal).read_text()
        lock = J.lock_period(self.journal, "2026-12")
        self.assertEqual(lock["period"], "2026-12")
        with self.assertRaises(J.JournalError) as caught:
            J.post(self.journal, dict(ENTRY, date="2026-12-15"))
        self.assertEqual(caught.exception.code, "period_locked")
        self.assertEqual(Path(self.journal).read_text(), before)

    def test_the_next_period_is_still_open(self):
        J.post(self.journal, ENTRY)
        J.lock_period(self.journal, "2026-12")
        later = J.post(self.journal, dict(ENTRY, date="2027-01-05"))
        self.assertEqual(later["number"], "202701-0002")

    def test_a_tampered_entry_breaks_the_journal(self):
        J.post(self.journal, ENTRY)
        lines = Path(self.journal).read_text().splitlines()
        record = json.loads(lines[0])
        record["lines"][0]["debit"] = "999.00"
        Path(self.journal).write_text(json.dumps(record) + "\n")
        result = J.verify(self.journal)
        self.assertFalse(result["ok"])
        self.assertIn("hash_mismatch", [p["error"] for p in result["problems"]])

    def test_a_signed_lock_names_the_head_it_covered(self):
        seed = os.urandom(32)
        entry = J.post(self.journal, ENTRY)
        lock = J.lock_period(self.journal, "2026-12", seed)
        self.assertEqual(lock["head"], entry["sha256"])
        self.assertEqual(lock["sig_alg"], "ed25519")

    def test_the_journal_can_be_written_as_gm(self):
        J.post(self.journal, ENTRY)
        program = J.to_program(self.journal)
        self.assertIn("prove 202612_0001", program)
        self.assertIn('"1200": "117.00"', program)


class JournalCliTests(unittest.TestCase):
    def _cli(self, *args, cwd):
        return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt"] + list(args),
                              cwd=str(cwd), env=dict(os.environ, PYTHONPATH=str(ROOT)),
                              capture_output=True, text=True, timeout=180)

    def test_post_lock_and_refusal_have_the_right_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "e.json").write_text(json.dumps(ENTRY))
            posted = self._cli("journal-post", "j.jsonl", "e.json", cwd=d)
            self.assertEqual(posted.returncode, 0, posted.stderr)
            balanced = self._cli("journal-balance", "j.jsonl", cwd=d)
            self.assertEqual(balanced.returncode, 0, balanced.stdout)
            locked = self._cli("journal-lock", "j.jsonl", "--period", "2026-12", cwd=d)
            self.assertEqual(locked.returncode, 0, locked.stderr)
            refused = self._cli("journal-post", "j.jsonl", "e.json", cwd=d)
            self.assertEqual(refused.returncode, 2)
            self.assertIn("period_locked", refused.stderr)
            checked = self._cli("journal-check", "j.jsonl", cwd=d)
            self.assertEqual(checked.returncode, 0, checked.stdout)


if __name__ == "__main__":
    unittest.main()
