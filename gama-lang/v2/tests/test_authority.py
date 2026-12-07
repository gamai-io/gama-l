"""Scoped, signed authority: a delegation may narrow, never widen."""
import copy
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

SCOPE = {"max_amount": "500", "currency": "BAM", "tools": ["pay", "lookup"],
         "expires_at": "2030-01-31"}


class AuthorityTests(unittest.TestCase):
    def setUp(self):
        self.seed = os.urandom(32)
        self.public = R.ed25519_public_key(self.seed)
        self.parent = A.create(self.seed, "renato", SCOPE, at="2026-12-01T00:00:00+00:00")

    def test_a_valid_delegation_verifies(self):
        result = A.verify(self.parent, self.public, now="2026-12-07")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["scope"]["max_amount"], "500")

    def test_a_changed_field_breaks_the_signature(self):
        tampered = copy.deepcopy(self.parent)
        tampered["scope"]["max_amount"] = "5000"
        result = A.verify(tampered, now="2026-12-07")
        self.assertFalse(result["ok"])
        self.assertIn("bad_signature", result["problems"])

    def test_another_key_is_refused_when_pinned(self):
        result = A.verify(self.parent, R.ed25519_public_key(os.urandom(32)), now="2026-12-07")
        self.assertIn("wrong_signer", result["problems"])

    def test_a_non_ascii_subject_round_trips(self):
        record = A.create(self.seed, "Željko Ćorić",
                          {"max_amount": "10", "currency": "EUR", "tools": ["pay"],
                           "expires_at": "2030-01-31"}, at="2026-12-01T00:00:00+00:00")
        result = A.verify(record, self.public, now="2026-12-07")
        self.assertTrue(result["ok"], result)

    def test_the_delegation_uses_the_named_canonical_scheme(self):
        import gama_canon
        record = A.create(self.seed, "x", SCOPE, at="2026-12-01T00:00:00+00:00")
        body = {name: record[name] for name in A.CLAIM_FIELDS}
        expected = (A.SCHEME + "\n" + gama_canon.canonical(body)).encode()
        self.assertTrue(R.ed25519_verify(self.public, __import__("base64").b64decode(record["sig"]),
                                        expected))

    def test_a_key_id_that_does_not_match_the_public_key_is_refused(self):
        forged = copy.deepcopy(self.parent)
        forged["key_id"] = "deadbeefdeadbeef"
        result = A.verify(forged, now="2026-12-07")
        self.assertFalse(result["ok"])
        self.assertIn("key_id_mismatch", result["problems"])

    def test_a_chain_must_narrow_at_every_hop(self):
        middle = A.create(self.seed, "cfo",
                          {"max_amount": "300", "currency": "BAM", "tools": ["pay"],
                           "expires_at": "2029-06-30"})
        leaf = A.create(self.seed, "clerk",
                        {"max_amount": "100", "currency": "BAM", "tools": ["pay"],
                         "expires_at": "2029-01-31"})
        good = A.verify_chain([self.parent, middle, leaf], now="2026-12-07")
        self.assertTrue(good["ok"], good)
        wide = A.create(self.seed, "clerk",
                        {"max_amount": "900", "currency": "BAM", "tools": ["pay"],
                         "expires_at": "2029-01-31"})
        bad = A.verify_chain([self.parent, middle, wide], now="2026-12-07")
        self.assertFalse(bad["ok"])
        self.assertIn("hop_2:amount_widened", bad["problems"])

    def test_a_chain_with_a_forged_hop_fails_on_that_hop(self):
        middle = A.create(self.seed, "cfo",
                          {"max_amount": "300", "currency": "BAM", "tools": ["pay"],
                           "expires_at": "2029-06-30"})
        tampered = copy.deepcopy(middle)
        tampered["scope"]["max_amount"] = "900"
        result = A.verify_chain([self.parent, tampered], now="2026-12-07")
        self.assertFalse(result["ok"])
        self.assertIn("hop_1:bad_signature", result["problems"])

    def test_an_expired_delegation_is_reported(self):
        result = A.verify(self.parent, now="2031-01-01")
        self.assertFalse(result["ok"])
        self.assertIn("expired", result["problems"])

    def test_a_narrower_child_is_accepted(self):
        child = A.create(self.seed, "clerk",
                         {"max_amount": "100", "currency": "BAM", "tools": ["pay"],
                          "expires_at": "2029-01-31"})
        verdict = A.narrows(child, self.parent)
        self.assertTrue(verdict["ok"], verdict)

    def test_widening_the_amount_is_refused(self):
        child = A.create(self.seed, "clerk",
                         {"max_amount": "5000", "currency": "BAM", "tools": ["pay"],
                          "expires_at": "2029-01-31"})
        verdict = A.narrows(child, self.parent)
        self.assertFalse(verdict["ok"])
        self.assertIn("amount_widened", verdict["problems"])

    def test_adding_a_tool_or_extending_the_expiry_is_refused(self):
        tools = A.create(self.seed, "clerk",
                         {"max_amount": "100", "currency": "BAM", "tools": ["pay", "mail"],
                          "expires_at": "2029-01-31"})
        self.assertIn("tools_widened: mail", A.narrows(tools, self.parent)["problems"][0])
        longer = A.create(self.seed, "clerk",
                          {"max_amount": "100", "currency": "BAM", "tools": ["pay"],
                           "expires_at": "2031-01-31"})
        self.assertIn("expiry_extended", A.narrows(longer, self.parent)["problems"])

    def test_the_cli_refuses_a_widened_child(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            env = dict(os.environ, PYTHONPATH=str(ROOT))
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "keygen",
                            str(d / "k.key")], env=env, check=True, capture_output=True)
            def make(name, amount):
                return subprocess.run(
                    [sys.executable, str(ROOT / "gamal2.py"), "receipt", "delegate",
                     "--key", str(d / "k.key"), "--subject", name, "--max-amount", amount,
                     "--currency", "BAM", "--tools", "pay", "--expires", "2030-01-31",
                     "--out", str(d / (name + ".json"))],
                    env=env, capture_output=True, text=True)
            make("boss", "500")
            make("clerk", "5000")
            checked = subprocess.run(
                [sys.executable, str(ROOT / "gamal2.py"), "receipt", "check-delegation",
                 str(d / "clerk.json"), "--parent", str(d / "boss.json")],
                env=env, capture_output=True, text=True)
            self.assertEqual(checked.returncode, 1)
            self.assertIn("amount_widened", checked.stdout)


if __name__ == "__main__":
    unittest.main()
