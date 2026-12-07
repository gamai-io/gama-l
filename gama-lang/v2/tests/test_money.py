"""Money and VAT: minor units, rounding modes, and the per-line vs total difference."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_money as M


class MoneyTests(unittest.TestCase):
    def test_minor_units_follow_iso_4217(self):
        self.assertEqual(M.quantize("1234.565", "JPY"), M.quantize("1235", "JPY"))
        self.assertEqual(str(M.quantize("1.2345", "KWD")), "1.234")
        self.assertEqual(str(M.quantize("1.005", "BAM")), "1.00")   # half-even
        self.assertEqual(str(M.quantize("1.005", "BAM", "half_up")), "1.01")

    def test_unknown_currency_is_refused(self):
        with self.assertRaises(M.MoneyError):
            M.quantize(1, "XYZ")
        with self.assertRaises(M.MoneyError):
            M.quantize(1, "BAM", "nearest")

    def test_vat_uses_the_named_rounding(self):
        result = M.vat("27939.60", "0.17")
        self.assertEqual(str(result["vat"]), "4749.73")
        self.assertEqual(str(result["gross"]), "32689.33")
        self.assertEqual(result["currency"], "BAM")
        other = M.vat("0.005", "1", "BAM", "half_up")
        self.assertEqual(str(other["vat"]), "0.01")

    def test_per_line_and_total_differ_by_a_cent(self):
        lines = ["0.005", "0.005", "0.005"]
        per_line = M.vat_lines(lines, "1", "BAM", True, "half_up")
        total = M.vat_lines(lines, "1", "BAM", False, "half_up")
        self.assertEqual(str(per_line["vat"]), "0.03")
        self.assertEqual(str(total["vat"]), "0.02")

    def test_parse_accepts_both_separator_styles(self):
        self.assertEqual(str(M.parse("1.234,56")), "1234.56")
        self.assertEqual(str(M.parse("1,234.56")), "1234.56")
        self.assertEqual(str(M.parse("(1.234,56)")), "-1234.56")

    def test_format_names_the_currency(self):
        self.assertEqual(M.format("4749.73", "BAM"), "BAM 4749.73")
        self.assertEqual(M.format("1234.5", "JPY"), "JPY 1234")


class MoneyBuiltinTests(unittest.TestCase):
    def _run(self, body):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(body)
            env = dict(os.environ, PYTHONPATH=str(ROOT))
            return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", str(path)],
                                  env=env, capture_output=True, text=True, timeout=120)

    def test_vat_builtin_returns_a_record(self):
        done = self._run('let v = vat(27939.60, 0.17)\nprint v.vat\nprint v.gross\n')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.split(), ["4749.73", "32689.33"])

    def test_an_unknown_currency_is_a_clear_error(self):
        done = self._run('print money(1, "XYZ")\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("unknown currency", done.stderr)


if __name__ == "__main__":
    unittest.main()
