"""Comparing two ledgers: where they part, and which side has the extra records."""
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

PROGRAM = """
prove a = { x: 1 }
prove b = { x: 2 }
prove c = { x: 3 }
"""

MORE = PROGRAM + 'prove d = { x: 4 }\n'


class DiffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.a = self.dir / "a.jsonl"
        self.b = self.dir / "b.jsonl"
        self._build(PROGRAM, self.a)
        self.b.write_text(self.a.read_text())

    def tearDown(self):
        self.tmp.cleanup()

    def _build(self, program, ledger):
        (self.dir / "p.gm").write_text(program)
        env = dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_PROOF_LEDGER=str(ledger))
        subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(self.dir),
                       env=env, check=True, capture_output=True)

    def test_identical_ledgers(self):
        result = R.diff_files(str(self.a), str(self.b))
        self.assertTrue(result["identical"])
        self.assertEqual(result["common_prefix"], 3)
        self.assertIsNone(result["first_divergence"])

    def test_an_extended_ledger_shares_its_whole_prefix(self):
        self._build(MORE, self.b)
        result = R.diff_files(str(self.a), str(self.b))
        self.assertFalse(result["identical"])
        self.assertEqual(result["common_prefix"], 3)
        self.assertIsNone(result["first_divergence"])
        self.assertEqual(result["only_in_a_count"], 0)
        self.assertEqual(result["only_in_b_count"], 1)
        self.assertEqual(result["only_in_b"][0]["index"], 4)

    def test_a_shortened_ledger_shows_the_missing_tail(self):
        lines = self.b.read_text().splitlines()
        self.b.write_text("\n".join(lines[:2]) + "\n")
        result = R.diff_files(str(self.a), str(self.b))
        self.assertEqual(result["common_prefix"], 2)
        self.assertEqual(result["only_in_a_count"], 1)
        self.assertEqual(result["only_in_a"][0]["index"], 3)

    def test_an_edited_record_is_the_first_divergence(self):
        record = json.loads(self.b.read_text().splitlines()[1])
        record["value"] = {"x": 99}
        record["sha256"] = R.record_hash(record)
        record["id"] = record["sha256"][:16]
        lines = self.b.read_text().splitlines()
        lines[1] = json.dumps(record)
        self.b.write_text("\n".join(lines) + "\n")
        result = R.diff_files(str(self.a), str(self.b))
        self.assertEqual(result["common_prefix"], 1)
        self.assertEqual(result["first_divergence"], 2)
        self.assertEqual(result["only_in_a_count"], 2)
        self.assertEqual(result["only_in_b_count"], 2)


class DiffCliTests(unittest.TestCase):
    def _cli(self, *args, cwd):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt"] + list(args),
                              cwd=str(cwd), env=env, capture_output=True, text=True, timeout=120)

    def test_identical_exits_zero_and_diff_exits_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            ledger = d / "a.jsonl"
            (d / "p.gm").write_text("prove a = { x: 1 }\n")
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(d),
                           env=dict(os.environ, PYTHONPATH=str(ROOT),
                                    GAMA_L_PROOF_LEDGER=str(ledger)),
                           check=True, capture_output=True)
            (d / "b.jsonl").write_text(ledger.read_text())
            same = self._cli("diff", str(ledger), str(d / "b.jsonl"), cwd=d)
            self.assertEqual(same.returncode, 0, same.stdout)
            self.assertTrue(json.loads(same.stdout)["identical"])
            (d / "b.jsonl").write_text("")
            different = self._cli("diff", str(ledger), str(d / "b.jsonl"), cwd=d)
            self.assertEqual(different.returncode, 1)


if __name__ == "__main__":
    unittest.main()
