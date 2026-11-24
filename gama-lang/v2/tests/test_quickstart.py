"""Quickstart guarantees for gama-l: run, check, and a tamper-evident proof."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest

V2 = Path(__file__).resolve().parents[1]


def gamal(*args: str) -> list[str]:
    return [sys.executable, str(V2 / "gamal2.py"), *args]

PROOF = """let total = 117.00
prove invoice = { invoice: "MOCK-2026-001", count: 1, total: total }
print invoice
verify invoice
"""


def run_source(code: str) -> list[dict]:
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "x.gm"
        p.write_text(code)
        out = subprocess.run(gamal("run", str(p)),
                             capture_output=True, text=True, timeout=60)
        assert out.returncode == 0, out.stderr
        return [json.loads(l) for l in out.stdout.splitlines() if l.strip().startswith("{")]


class Quickstart(unittest.TestCase):
    def test_print(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "h.gm"
            p.write_text('print "Zdravo iz GAMA-L 2"\n')
            out = subprocess.run(gamal("run", str(p)),
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertEqual(out.stdout.strip(), "Zdravo iz GAMA-L 2")

    def test_check_ok(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "h.gm"
            p.write_text('print "x"\n')
            out = subprocess.run(gamal("check", str(p)),
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_proof_verifies(self) -> None:
        rows = run_source(PROOF)
        proof = rows[0]
        verdict = rows[-1]
        self.assertEqual(proof["name"], "invoice")
        self.assertEqual(len(proof["sha256"]), 64)
        self.assertTrue(verdict["ok"])
        self.assertEqual(verdict["expected"], proof["sha256"])

    def test_proof_is_tamper_evident(self) -> None:
        a = run_source(PROOF)[0]["sha256"]
        b = run_source(PROOF.replace("117.00", "118.00"))[0]["sha256"]
        self.assertNotEqual(a, b)


if __name__ == "__main__":
    unittest.main()
