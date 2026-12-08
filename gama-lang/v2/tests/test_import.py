"""An ERP export becomes receipts, and two dialects of the same export close to the same hash."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_import as I

BS_CSV = ("Broj;Konto;Datum;Duguje\n"
          "1/2026;1200;2026-12-01;1.234,56\n"
          "2/2026;6000;2026-12-02;50,00\n")
BS_MAP = {"delimiter": ";", "decimal": ",", "thousands": ".", "currency": "BAM", "header": True,
          "columns": {"number": "Broj", "account": "Konto", "date": "Datum", "amount": "Duguje"}}

DE_CSV = ('Broj,Konto,Datum,Duguje\n'
          '1/2026,1200,2026-12-01,"1,234.56"\n'
          '2/2026,6000,2026-12-02,"50.00"\n')
DE_MAP = {"delimiter": ",", "decimal": ".", "thousands": ",", "currency": "BAM", "header": True,
          "columns": {"number": "Broj", "account": "Konto", "date": "Datum", "amount": "Duguje"}}

BALANCED_CSV = ("Konto;Duguje;Potrazuje\n"
                "1200;117,00;0,00\n"
                "6000;0,00;117,00\n")
BALANCED_MAP = {"delimiter": ";", "decimal": ",", "thousands": ".",
                "columns": {"account": "Konto", "amount": "Duguje", "debit": "Duguje",
                            "credit": "Potrazuje"}}


class ImportTests(unittest.TestCase):
    def test_both_dialects_read_the_same_number(self):
        bs = I.read_rows(BS_CSV, I.parse_map(BS_MAP))
        de = I.read_rows(DE_CSV, I.parse_map(DE_MAP))
        self.assertEqual([row["amount"] for row in bs], ["1234.56", "50.00"])
        self.assertEqual([row["amount"] for row in de], ["1234.56", "50.00"])

    def test_totals_match_between_dialects(self):
        bs = I.totals(I.read_rows(BS_CSV, I.parse_map(BS_MAP)), I.parse_map(BS_MAP))
        de = I.totals(I.read_rows(DE_CSV, I.parse_map(DE_MAP)), I.parse_map(DE_MAP))
        self.assertEqual(bs["accounts"], de["accounts"])

    def test_parentheses_and_signs_are_negative(self):
        text = "Konto;Iznos\n1;(1.000,50)\n2;-2,00\n"
        spec = I.parse_map({"delimiter": ";", "decimal": ",", "thousands": ".",
                            "columns": {"account": "Konto", "amount": "Iznos"}})
        rows = I.read_rows(text, spec)
        self.assertEqual([row["amount"] for row in rows], ["-1000.50", "-2.00"])

    def test_an_unbalanced_period_is_refused(self):
        text = "Konto;Duguje;Potrazuje\n1200;100,00;0,00\n6000;0,00;90,00\n"
        spec = I.parse_map(BALANCED_MAP)
        with self.assertRaises(I.ImportError) as caught:
            I.totals(I.read_rows(text, spec), spec)
        self.assertEqual(caught.exception.code, "close_unbalanced")

    def test_a_balanced_period_reports_balanced(self):
        result = I.totals(I.read_rows(BALANCED_CSV, I.parse_map(BALANCED_MAP)),
                          I.parse_map(BALANCED_MAP))
        self.assertTrue(result["balanced"])
        self.assertEqual(result["debit"], "117.00")

    def test_a_bad_number_names_the_line(self):
        text = "Konto;Iznos\n1;abc\n"
        spec = I.parse_map({"delimiter": ";", "decimal": ",", "thousands": ".",
                            "columns": {"account": "Konto", "amount": "Iznos"}})
        with self.assertRaises(I.ImportError) as caught:
            I.read_rows(text, spec)
        self.assertEqual(caught.exception.code, "close_not_amount")
        self.assertIn("line 2", caught.exception.message)

    def test_a_map_without_an_amount_is_refused(self):
        with self.assertRaises(I.ImportError) as caught:
            I.parse_map({"columns": {"account": "Konto"}})
        self.assertEqual(caught.exception.code, "import_bad_map")

    def test_the_program_escapes_awkward_names(self):
        program = I.to_program([{"account": "1", "currency": "BAM", "amount": "1.00",
                                 "number": "1/2026", "date": ""}])
        self.assertIn("prove r_1_2026 =", program)
        self.assertNotIn("1/2026 =", program)


class EndToEndTests(unittest.TestCase):
    def test_two_dialects_of_one_export_close_to_the_same_hash(self):
        import gama_close
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = dict(os.environ, PYTHONPATH=str(ROOT))
            hashes = []
            for name, text, mapping in (("bs", BS_CSV, BS_MAP), ("de", DE_CSV, DE_MAP)):
                csv_path = root / ("%s.csv" % name)
                csv_path.write_text(text)
                map_path = root / ("%s.json" % name)
                map_path.write_text(json.dumps(mapping))
                made = root / ("%s.gm" % name)
                done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt",
                                       "import-csv", str(csv_path), "--map", str(map_path),
                                       "--out", str(made)], env=env, capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr)
                ledger = root / ("%s.jsonl" % name)
                run = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", str(made)],
                                     cwd=str(root), env=dict(env, GAMA_L_PROOF_LEDGER=str(ledger)),
                                     capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stderr)
                closing = gama_close.build(str(ledger))
                hashes.append((closing["accounts_digest"], closing["total"]))
            self.assertEqual(hashes[0], hashes[1])

    def test_an_unbalanced_export_exits_non_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "b.csv").write_text("Konto;Duguje;Potrazuje\n1200;100,00;0,00\n6000;0,00;90,00\n")
            (root / "b.json").write_text(json.dumps(BALANCED_MAP))
            done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "import-csv",
                                   str(root / "b.csv"), "--map", str(root / "b.json"), "--json"],
                                  env=dict(os.environ, PYTHONPATH=str(ROOT)),
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode, 2)
            self.assertIn("close_unbalanced", done.stderr)


if __name__ == "__main__":
    unittest.main()
