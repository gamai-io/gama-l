"""The reviewer bundle has two verifiers; this keeps them from drifting apart.

`gama_pack.verify_bundle` is the producer's verifier. `spec/verify_gamab.py` is the independent one:
standard library only, written against the document rather than against the code. If they disagree on
a good bundle or on a tampered one, one of them is wrong and the format is not a format.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))          # discovery from the repo root does not add it
SPEC = ROOT.parents[1] / "spec" / "verify_gamab.py"
PROGRAM = """
prove inv1 = { account: "1200", currency: "BAM", amount: "117.00" }
prove inv2 = { account: "6000", currency: "BAM", amount: "50.00" }
"""


@unittest.skipUnless(SPEC.exists(), "spec/verify_gamab.py is not present in this checkout")
class GamabSpecTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.ledger = self.dir / "l.jsonl"
        (self.dir / "p.gm").write_text(PROGRAM)
        subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(self.dir),
                       env=dict(os.environ, PYTHONPATH=str(ROOT),
                                GAMA_L_PROOF_LEDGER=str(self.ledger)),
                       check=True, capture_output=True)
        self.seed = os.urandom(32)
        import gama_pack
        self.bundle = self.dir / "r.gamab"
        gama_pack.write_bundle(str(self.ledger), str(self.bundle), self.seed)

    def tearDown(self):
        self.tmp.cleanup()

    def _verify(self):
        done = subprocess.run([sys.executable, str(SPEC), str(self.bundle)],
                              capture_output=True, text=True, timeout=120)
        return done, json.loads(done.stdout or "{}")

    def test_the_independent_verifier_accepts_a_bundle_the_producer_wrote(self):
        done, result = self._verify()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["records"], 2)

    def test_both_verifiers_agree_on_a_tampered_bundle(self):
        with zipfile.ZipFile(self.bundle) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        members["receipts.jsonl"] = members["receipts.jsonl"].replace(b"117.00", b"999.00")
        with zipfile.ZipFile(self.bundle, "w") as archive:
            for name, data in members.items():
                archive.writestr(name, data)

        import gama_pack
        producer = gama_pack.verify_bundle(str(self.bundle))
        done, independent = self._verify()
        self.assertFalse(producer["ok"])
        self.assertEqual(done.returncode, 1)
        self.assertFalse(independent["ok"])
        joined = " ".join(producer["problems"]) + " " + " ".join(independent["problems"])
        self.assertIn("receipts.jsonl", joined)

    def test_the_independent_verifier_reports_an_extra_member(self):
        with zipfile.ZipFile(self.bundle, "a") as archive:
            archive.writestr("payload.sh", "echo hi")
        done, result = self._verify()
        self.assertEqual(done.returncode, 1)
        self.assertTrue(any("unexpected_file" in item for item in result["problems"]), result)


if __name__ == "__main__":
    unittest.main()
