"""Auditable gate decisions: canonical record, signature, replay (no network).

The gate itself is not imported here: these tests use a fake decider so they check
the audit trail, not `gama-decision`.
"""
import base64
import copy
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_policy as P  # noqa: E402
import gama_receipt as R  # noqa: E402

TOOL = "shell"
ARGS = {"command": "rm -rf build/", "cwd": "/repo"}
POLICY = {
    "version": 1,
    "rules": [
        {"id": "shell.rm", "tool": "shell", "decision": "deny", "tier": 2},
    ],
}
OTHER_POLICY = {
    "version": 2,
    "rules": [
        {"id": "shell.rm", "tool": "shell", "decision": "allow", "tier": 0},
    ],
}


def decider(tool, args, policy=POLICY):
    """A fake gate: deterministic in (tool, args, policy), like the real L0."""
    if tool == "shell" and "rm -rf" in str(args.get("command", "")):
        return {"decision": "deny", "tier": 2, "rule_id": "shell.rm",
                "reason": "recursive delete", "policy": policy}
    return {"decision": "allow", "tier": 0, "rule_id": "default.allow",
            "reason": "no rule matched", "policy": policy}


def fake_verdict():
    return decider(TOOL, ARGS)


class RecordTests(unittest.TestCase):
    def test_exactly_the_canonical_fields(self):
        rec = P.decision_record(TOOL, ARGS, fake_verdict(), policy=POLICY)
        self.assertEqual(sorted(rec), sorted(P.RECORD_FIELDS))
        self.assertEqual(rec["v"], 1)
        self.assertEqual(rec["tool"], "shell")
        self.assertEqual(rec["decision"], "deny")
        self.assertEqual(rec["tier"], 2)
        self.assertEqual(rec["rule_id"], "shell.rm")

    def test_args_are_bound_by_hash_not_copied(self):
        rec = P.decision_record(TOOL, ARGS, fake_verdict(), policy=POLICY)
        self.assertNotIn("args", rec)
        self.assertEqual(rec["args_sha256"], P.sha256_hex(ARGS))
        other = P.decision_record(TOOL, {"command": "ls"}, fake_verdict(), policy=POLICY)
        self.assertNotEqual(rec["args_sha256"], other["args_sha256"])

    def test_verdict_alias_and_missing_fields(self):
        rec = P.decision_record("sql", {}, {"verdict": "ASK"}, at="2026-12-07T00:00:00Z")
        self.assertEqual(rec["decision"], "ask")
        self.assertIsNone(rec["tier"])
        self.assertIsNone(rec["rule_id"])
        self.assertEqual(rec["policy_sha256"], "")

    def test_default_timestamp_is_iso_seconds(self):
        rec = P.decision_record(TOOL, ARGS, fake_verdict())
        self.assertRegex(rec["at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_policy_hash_ignores_key_order(self):
        a = {"version": 1, "rules": [{"id": "x", "tier": 2}]}
        b = {"rules": [{"tier": 2, "id": "x"}], "version": 1}
        self.assertEqual(P.policy_hash(a), P.policy_hash(b))
        self.assertEqual(P.policy_hash(a), P.sha256_hex(P.canonical_json(a)))

    def test_policy_hash_changes_when_the_policy_changes(self):
        self.assertNotEqual(P.policy_hash(POLICY), P.policy_hash(OTHER_POLICY))
        self.assertEqual(P.policy_hash(POLICY), P.policy_hash(copy.deepcopy(POLICY)))

    def test_record_hash_ignores_signature_and_extra_fields(self):
        rec = P.decision_record(TOOL, ARGS, fake_verdict(), policy=POLICY,
                                at="2026-12-07T00:00:00Z")
        before = P.record_hash(rec)
        rec["sig"] = "not-checked-here"
        rec["note"] = "operator comment"
        self.assertEqual(P.record_hash(rec), before)


class SignatureTests(unittest.TestCase):
    def setUp(self):
        self.record = P.decision_record(TOOL, ARGS, fake_verdict(), policy=POLICY,
                                        at="2026-12-07T00:00:00Z")
        self.seed = os.urandom(32)
        self.public_key = R.ed25519_public_key(self.seed)
        self.signed = P.sign_record(self.record, self.seed)

    def test_signature_is_ed25519_over_the_record_hash(self):
        self.assertEqual(self.signed["sig_alg"], "ed25519")
        self.assertEqual(self.signed["record_sha256"], P.record_hash(self.record))
        self.assertEqual(
            R.ed25519_verify(
                base64.b64decode(self.signed["public_key"]),
                base64.b64decode(self.signed["sig"]),
                self.signed["record_sha256"].encode("utf-8"),
            ),
            True,
        )

    def test_signed_record_verifies(self):
        with_key = P.verify_record(self.signed, self.public_key)
        self.assertTrue(with_key["ok"], with_key["problems"])
        self.assertEqual(with_key["problems"], [])
        self.assertEqual(with_key["record_sha256"], self.signed["record_sha256"])

    def test_signed_record_verifies_against_its_own_key(self):
        verdict = P.verify_record(self.signed)
        self.assertTrue(verdict["ok"], verdict["problems"])

    def test_signing_does_not_mutate_the_input(self):
        self.assertNotIn("sig", self.record)

    def test_unsigned_record_is_not_ok(self):
        verdict = P.verify_record(self.record, self.public_key)
        self.assertFalse(verdict["ok"])
        self.assertIn("record_sha256_mismatch", verdict["problems"])
        self.assertIn("missing_signature", verdict["problems"])

    def test_tampering_with_a_field_is_a_problem(self):
        for field, value in (("decision", "allow"), ("tier", 0),
                             ("rule_id", "default.allow"), ("reason", "ok"),
                             ("policy_sha256", P.policy_hash(OTHER_POLICY)),
                             ("tool", "sql")):
            tampered = copy.deepcopy(self.signed)
            tampered[field] = value
            verdict = P.verify_record(tampered, self.public_key)
            self.assertFalse(verdict["ok"], field)
            self.assertIn("record_sha256_mismatch", verdict["problems"], field)
            self.assertIn("bad_signature", verdict["problems"], field)

    def test_wrong_key_is_a_problem(self):
        other_seed = os.urandom(32)
        other_key = R.ed25519_public_key(other_seed)
        for key in (other_key, base64.b64encode(other_key)):
            verdict = P.verify_record(self.signed, key)
            self.assertFalse(verdict["ok"])
            self.assertIn("public_key_mismatch", verdict["problems"])
        # ... but it still verifies under its own embedded key
        self.assertTrue(P.verify_record(self.signed)["ok"])

    def test_extra_fields_outside_the_nine_stay_unsigned(self):
        annotated = dict(self.signed, ticket="OPS-17")
        self.assertTrue(P.verify_record(annotated, self.public_key)["ok"])

    def test_garbage_never_raises(self):
        for junk in (None, "record", [], {"sig": "%%%"}, {"v": 1, "sig_alg": "rsa"}):
            verdict = P.verify_record(junk, self.public_key)
            self.assertFalse(verdict["ok"])
            self.assertIsInstance(verdict["problems"], list)


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.record = P.decision_record(TOOL, ARGS, fake_verdict(), policy=POLICY,
                                        at="2026-12-07T00:00:00Z")
        # args are not in the record; a replaying caller attaches the request.
        self.record["args"] = dict(ARGS)

    def test_same_decider_passes(self):
        self.assertTrue(P.replay_decision(self.record, decider))

    def test_same_decider_passes_after_signing(self):
        signed = P.sign_record(self.record, os.urandom(32))
        self.assertTrue(P.replay_decision(signed, decider))

    def test_different_decider_fails(self):
        rec = P.decision_record(TOOL, ARGS, fake_verdict(), policy=POLICY,
                                at="2026-12-07T00:00:00Z")
        rec["args"] = dict(ARGS)

        def permissive(tool, args):
            return {"decision": "allow", "tier": 0, "rule_id": "default.allow",
                    "policy": POLICY}

        self.assertFalse(P.replay_decision(rec, permissive))

    def test_edited_args_fail_before_the_decider_runs(self):
        rec = copy.deepcopy(self.record)
        rec["args"] = {"command": "ls"}
        self.assertFalse(P.replay_decision(rec, decider))

    def test_changed_policy_hash_fails(self):
        def drifted(tool, args):
            return decider(tool, args, policy=OTHER_POLICY)

        self.assertFalse(P.replay_decision(self.record, drifted))

    def test_no_policy_on_either_side_is_not_a_mismatch(self):
        rec = P.decision_record(TOOL, ARGS, decider(TOOL, ARGS))
        rec["args"] = dict(ARGS)
        self.assertEqual(rec["policy_sha256"], "")
        self.assertTrue(P.replay_decision(rec, decider))

    def test_decider_that_raises_is_not_a_pass(self):
        def broken(tool, args):
            raise RuntimeError("gate unavailable")

        self.assertFalse(P.replay_decision(self.record, broken))

    def test_record_without_args_replays_with_empty_args(self):
        rec = P.decision_record("noop", {}, {"decision": "allow", "tier": 0,
                                             "rule_id": "default.allow"})
        self.assertTrue(P.replay_decision(
            rec, lambda tool, args: {"decision": "allow", "tier": 0,
                                     "rule_id": "default.allow"}))

    def test_tier_spellings_match(self):
        rec = P.decision_record("noop", {}, {"decision": "allow", "tier": "0",
                                             "rule_id": "r"})
        self.assertTrue(P.replay_decision(
            rec, lambda tool, args: {"decision": "ALLOW", "tier": 0, "rule_id": "r"}))


if __name__ == "__main__":
    unittest.main()
