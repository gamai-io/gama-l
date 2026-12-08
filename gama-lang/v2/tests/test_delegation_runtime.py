"""A delegation that has expired or been revoked stops the run before it writes anything."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_authority as A
import gama_receipt as R

PROGRAM = "prove a = { x: 1 }\n"


class RevocationTests(unittest.TestCase):
    def setUp(self):
        self.seed = os.urandom(32)
        self.public = R.ed25519_public_key(self.seed)
        self.scope = {"max_amount": "100", "currency": "BAM", "tools": ["pay"],
                      "expires_at": "2030-01-31"}
        self.delegation = A.create(self.seed, "clerk", self.scope, at="2026-12-01T00:00:00+00:00")

    def test_a_revocation_names_the_claim_digest_and_verifies(self):
        statement = A.revoke(self.seed, self.delegation, "laptop stolen")
        self.assertEqual(statement["target"], A.digest_of(self.delegation))
        self.assertTrue(A.verify_revocation(statement, self.public)["ok"])

    def test_a_revocation_signed_by_somebody_else_is_refused_when_pinned(self):
        statement = A.revoke(os.urandom(32), self.delegation)
        self.assertIn("wrong_signer", A.verify_revocation(statement, self.public)["problems"])

    def test_a_revoked_delegation_reports_revoked(self):
        statement = A.revoke(self.seed, self.delegation)
        verdict = A.verify(self.delegation, self.public, "2026-12-07", [statement])
        self.assertFalse(verdict["ok"])
        self.assertIn("revoked", verdict["problems"])

    def test_a_revocation_for_another_delegation_does_not_apply(self):
        other = A.create(self.seed, "clerk", dict(self.scope, max_amount="10"))
        statement = A.revoke(self.seed, other)
        verdict = A.verify(self.delegation, self.public, "2026-12-07", [statement])
        self.assertTrue(verdict["ok"], verdict)

    def test_three_storage_shapes_load(self):
        statement = A.revoke(self.seed, self.delegation)
        as_object = json.dumps(statement)
        as_array = json.dumps([statement])
        as_lines = as_object + "\n"
        for text in (as_object, as_array, as_lines):
            self.assertEqual([item["target"] for item in A.load_revocations(text)],
                             [statement["target"]])
        self.assertEqual(A.load_revocations(""), [])


class RuntimeGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "p.gm").write_text(PROGRAM)
        self.boss = self.dir / "boss.key"
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "keygen",
                        str(self.boss)], env=env, check=True, capture_output=True)

    def tearDown(self):
        self.tmp.cleanup()

    def _delegate(self, name, expires, subject="clerk"):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        path = self.dir / name
        done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "delegate",
                               "--key", str(self.boss), "--subject", subject,
                               "--max-amount", "100", "--tools", "pay",
                               "--expires", expires, "--out", str(path)],
                              env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return path

    def _run(self, delegation, ledger, extra=None):
        env = dict(os.environ, PYTHONPATH=str(ROOT),
                   GAMA_L_DELEGATION=str(delegation), GAMA_L_PROOF_LEDGER=str(ledger))
        if extra:
            env.update(extra)
        return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"],
                              cwd=str(self.dir), env=env, capture_output=True, text=True,
                              timeout=180)

    def test_a_live_delegation_lets_the_run_through(self):
        live = self._delegate("live.json", "2030-01-31")
        ledger = self.dir / "l.jsonl"
        done = self._run(live, ledger)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(ledger.read_text().splitlines()), 1)

    def test_an_expired_delegation_writes_nothing(self):
        expired = self._delegate("expired.json", "2020-01-31")
        ledger = self.dir / "l.jsonl"
        done = self._run(expired, ledger)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("delegation_expired", done.stderr)
        self.assertFalse(ledger.exists())

    def test_a_revoked_delegation_writes_nothing(self):
        live = self._delegate("live.json", "2030-01-31")
        revocation = self.dir / "rev.json"
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "revoke",
                        "--key", str(self.boss), "--delegation", str(live),
                        "--reason", "stolen", "--out", str(revocation)],
                       env=env, check=True, capture_output=True)
        ledger = self.dir / "l.jsonl"
        done = self._run(live, ledger, {"GAMA_L_DELEGATION_REVOCATIONS": str(revocation)})
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("delegation_revoked", done.stderr)
        self.assertFalse(ledger.exists())

    def test_a_tampered_delegation_is_invalid_not_silently_accepted(self):
        live = self._delegate("live.json", "2030-01-31")
        record = json.loads(live.read_text())
        record["scope"]["max_amount"] = "9999"
        live.write_text(json.dumps(record))
        ledger = self.dir / "l.jsonl"
        done = self._run(live, ledger)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("delegation_invalid", done.stderr)
        self.assertFalse(ledger.exists())

    def test_an_unreadable_delegation_is_reported_by_name(self):
        ledger = self.dir / "l.jsonl"
        done = self._run(self.dir / "missing.json", ledger)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("delegation_unreadable", done.stderr)


if __name__ == "__main__":
    unittest.main()
