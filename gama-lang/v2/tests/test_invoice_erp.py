"""The ERP vertical: PDV 17%, one posting, idempotent, refused when the amount changes."""
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ERP = ROOT.parents[1] / "examples" / "erp"


@unittest.skipUnless((ERP / "invoice_erp.gm").is_file(), "examples/erp is not present")
class InvoiceErpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        for name in ("invoice_erp.gm", "kupdob_demo.sqlite"):
            shutil.copyfile(ERP / name, self.dir / name)
        self.ledger = self.dir / "proofs.jsonl"
        self.env = dict(os.environ,
                        GAMA_L_DB=str(self.dir / "kupdob_demo.sqlite"),
                        GAMA_L_PROOF_LEDGER=str(self.ledger),
                        PYTHONPATH=str(ROOT))
        self.env.pop("GAMA_L_PROOF_KEY", None)

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self):
        return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "invoice_erp.gm"],
                              cwd=str(self.dir), env=self.env, capture_output=True, text=True,
                              timeout=120)

    def test_posting_is_idempotent_and_verified_offline(self):
        first = self._run()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("32689.33", first.stdout)          # 27,939.60 + 17%
        second = self._run()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(len(self.ledger.read_text().splitlines()), 1)

        verify = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "verify",
                                 str(self.ledger)], env=self.env, capture_output=True, text=True)
        self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)

    def test_a_changed_amount_is_refused(self):
        self.assertEqual(self._run().returncode, 0)
        con = sqlite3.connect(self.dir / "kupdob_demo.sqlite")
        con.execute("UPDATE kupdob SET neto = 27939.61 WHERE konto = '211008'")
        con.commit()
        con.close()
        changed = self._run()
        self.assertEqual(changed.returncode, 1)
        self.assertIn("duplicate key", changed.stderr)


if __name__ == "__main__":
    unittest.main()
