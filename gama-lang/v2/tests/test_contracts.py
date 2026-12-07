"""Static contracts: proven, refuted, and the important third answer — unknown."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_contracts as C

SOURCE = """
fn fee(n: Int) -> Int requires n >= 0 {
  return n * 2
}
fn bad(n: Int) -> Int requires 2 > 3 {
  return n
}
fn mid(n: Int) -> Int requires n > 0 ensures result > 0 {
  return n
}
"""


class AssumptionTests(unittest.TestCase):
    def test_a_range_is_parsed(self):
        name, rng = C.parse_assumption("n=1..10")
        self.assertEqual(name, "n")
        self.assertEqual((rng.lo, rng.hi), (Decimal(1), Decimal(10)))

    def test_negative_and_decimal_bounds_are_allowed(self):
        _, rng = C.parse_assumption("x=-2.5..0")
        self.assertEqual((rng.lo, rng.hi), (Decimal("-2.5"), Decimal(0)))

    def test_a_reversed_or_malformed_range_is_refused(self):
        for bad in ("n=10..1", "n", "n=1", "1=2..3"):
            with self.assertRaises(C.ContractError):
                C.parse_assumption(bad)


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.report = C.check_source(SOURCE, dict([C.parse_assumption("n=1..10")]))

    def _find(self, function, kind):
        return [f for f in self.report["findings"]
                if f["function"] == function and f["kind"] == kind][0]

    def test_a_true_clause_is_proven(self):
        self.assertEqual(self._find("fee", "requires")["verdict"], "proven")

    def test_a_clause_no_input_can_satisfy_is_refuted(self):
        self.assertEqual(self._find("bad", "requires")["verdict"], "refuted")
        self.assertFalse(self.report["ok"])

    def test_an_undecidable_clause_says_unknown_and_is_not_success(self):
        item = self._find("mid", "ensures")
        self.assertEqual(item["verdict"], "unknown")
        self.assertIn("result", item["detail"])

    def test_the_counts_add_up(self):
        self.assertEqual(self.report["clauses"], 4)
        self.assertEqual(self.report["proven"] + self.report["refuted"] + self.report["unknown"], 4)

    def test_without_assumptions_the_parameter_clause_is_unknown(self):
        report = C.check_source(SOURCE)
        fee = [f for f in report["findings"] if f["function"] == "fee"][0]
        self.assertEqual(fee["verdict"], "unknown")

    def test_an_assumption_that_contradicts_the_clause_refutes_it(self):
        report = C.check_source(SOURCE, dict([C.parse_assumption("n=-10..-1")]))
        fee = [f for f in report["findings"] if f["function"] == "fee"][0]
        self.assertEqual(fee["verdict"], "refuted")


class CliTests(unittest.TestCase):
    def _check(self, *extra):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(SOURCE)
            env = dict(os.environ, PYTHONPATH=str(ROOT))
            return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "check", str(path),
                                   "--contracts", *extra],
                                  env=env, capture_output=True, text=True, timeout=120)

    def test_the_cli_reports_verdicts_and_fails_on_a_refutation(self):
        done = self._check("--assume", "n=1..10")
        self.assertEqual(done.returncode, 1)
        self.assertIn("proven   fee requires", done.stdout)
        self.assertIn("refuted  bad requires", done.stdout)
        self.assertIn("unknown  mid ensures", done.stdout)

    def test_json_output_has_the_same_verdicts(self):
        done = self._check("--assume", "n=1..10", "--json-errors")
        report = json.loads(done.stdout)
        self.assertEqual(report["refuted"], 1)
        self.assertFalse(report["ok"])

    def test_a_bad_assumption_is_a_usage_error_not_a_crash(self):
        done = self._check("--assume", "n=oops")
        self.assertEqual(done.returncode, 2)
        self.assertIn("expected NAME=LO..HI", done.stderr)


if __name__ == "__main__":
    unittest.main()
