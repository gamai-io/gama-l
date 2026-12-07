"""Attestation levels, provider signatures and replay metadata (no network)."""
import base64
import hashlib
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_attest as A  # noqa: E402
import gama_receipt as R  # noqa: E402

RESPONSE = '{"answer": 42}'
PROMPT = "what is the answer?"


def make_claim(response=RESPONSE, prompt=PROMPT, nonce=None, model_id="mock-1"):
    return {
        "scheme": "ed25519-provider",
        "model_id": model_id,
        "prompt_sha256": A.sha256_hex(prompt),
        "response_sha256": A.sha256_hex(response),
        "nonce": nonce if nonce is not None else os.urandom(16).hex(),
        "issued_at": "2026-12-07T00:00:00Z",
    }


def signed_record(claim=None, response=RESPONSE, prompt=PROMPT):
    seed = os.urandom(32)
    claim = claim if claim is not None else make_claim(response=response, prompt=prompt)
    signature = R.ed25519_sign(seed, A.canonical_claim(claim))
    public_key = R.ed25519_public_key(seed)
    record = {"model_id": claim["model_id"], "prompt": prompt, "response": response,
              "attestation": {"scheme": "ed25519-provider", "claim": claim,
                              "signature": base64.b64encode(signature).decode("ascii"),
                              "public_key": base64.b64encode(public_key).decode("ascii")}}
    return record, seed, signature, public_key


class CanonicalClaimTests(unittest.TestCase):
    def test_sorted_keys_without_whitespace(self):
        claim = make_claim()
        raw = A.canonical_claim(claim)
        self.assertEqual(raw, json.dumps(
            {name: claim[name] for name in A.CLAIM_FIELDS},
            sort_keys=True, separators=(",", ":")).encode("utf-8"))
        self.assertNotIn(b" ", raw)
        self.assertTrue(raw.startswith(b'{"issued_at":'))

    def test_field_order_does_not_matter(self):
        claim = make_claim()
        shuffled = dict(reversed(list(claim.items())))
        self.assertEqual(A.canonical_claim(claim), A.canonical_claim(shuffled))

    def test_missing_field_raises(self):
        claim = make_claim()
        del claim["nonce"]
        with self.assertRaises(ValueError):
            A.canonical_claim(claim)
        with self.assertRaises(ValueError):
            A.canonical_claim(["not", "an", "object"])


class ProviderSignatureTests(unittest.TestCase):
    def test_sign_and_verify(self):
        record, _seed, signature, public_key = signed_record()
        claim = record["attestation"]["claim"]
        sig_b64 = base64.b64encode(signature).decode("ascii")
        pk_b64 = base64.b64encode(public_key).decode("ascii")
        self.assertTrue(A.verify_provider_signature(claim, sig_b64, pk_b64))
        self.assertEqual(A.level(record), "provider-signed")
        verdict = A.check(record)
        self.assertEqual(verdict, {"level": "provider-signed", "ok": True, "problems": []})

    def test_wrong_key_is_rejected(self):
        record, _seed, signature, _public_key = signed_record()
        other_pk = R.ed25519_public_key(os.urandom(32))
        self.assertFalse(A.verify_provider_signature(
            record["attestation"]["claim"],
            base64.b64encode(signature).decode("ascii"),
            base64.b64encode(other_pk).decode("ascii")))

    def test_garbage_signature_bytes_return_false_not_raise(self):
        claim = make_claim()
        self.assertFalse(A.verify_provider_signature(claim, "not base64!!", "also not"))
        self.assertFalse(A.verify_provider_signature(claim, "", ""))

    def test_tampered_response_falls_to_unattested(self):
        record, _seed, _sig, _pk = signed_record()
        record["response"] = RESPONSE + " "
        verdict = A.check(record)
        self.assertEqual(verdict["level"], "unattested")
        self.assertFalse(verdict["ok"])
        self.assertIn("response_sha256 does not match sha256(response)", verdict["problems"])
        self.assertEqual(A.level(record), "unattested")

    def test_tampered_signature_falls_to_unattested(self):
        record, _seed, _sig, _pk = signed_record()
        raw = bytearray(base64.b64decode(record["attestation"]["signature"]))
        raw[0] ^= 0xFF
        record["attestation"]["signature"] = base64.b64encode(bytes(raw)).decode("ascii")
        verdict = A.check(record)
        self.assertEqual(verdict["level"], "unattested")
        self.assertIn("provider signature does not verify", verdict["problems"])

    def test_short_nonce_is_reported(self):
        claim = make_claim(nonce="abc123")
        record, _seed, _sig, _pk = signed_record(claim=claim)
        verdict = A.check(record)
        self.assertEqual(verdict["level"], "unattested")
        self.assertIn("nonce must be at least 32 hex characters", verdict["problems"])

    def test_claim_at_top_level_with_flat_attestation(self):
        record, seed, _sig, public_key = signed_record()
        claim = record["attestation"]["claim"]
        flat = {"scheme": "ed25519-provider", "signature": record["attestation"]["signature"],
                "public_key": record["attestation"]["public_key"],
                "response": record["response"], **claim}
        self.assertEqual(A.level(flat), "provider-signed")

    def test_signed_attestation_beats_replay_metadata(self):
        record, _seed, _sig, _pk = signed_record()
        record.update({"weights_sha256": "ab" * 32, "seed": "7", "sampler": "top-p"})
        self.assertEqual(A.level(record), "provider-signed")


class ReplayLevelTests(unittest.TestCase):
    def test_weights_and_sampler_is_replayed_not_proven(self):
        record = {"model_id": "mock-1", "weights_sha256": "cd" * 32,
                  "seed": "1234", "sampler": "temperature=0", "response": RESPONSE}
        verdict = A.check(record)
        self.assertEqual(verdict["level"], "replayed-from-weights")
        self.assertEqual(verdict["ok"], True)
        self.assertEqual(verdict["problems"], [])

    def test_incomplete_replay_metadata_is_unattested(self):
        record = {"model_id": "mock-1", "weights_sha256": "cd" * 32, "seed": "1234"}
        self.assertEqual(A.level(record), "unattested")
        self.assertFalse(A.check(record)["ok"])

    def test_failed_signature_does_not_fall_back_to_replay(self):
        record, _seed, _sig, _pk = signed_record()
        record.update({"weights_sha256": "ab" * 32, "seed": "7", "sampler": "top-p"})
        record["response"] = "different"
        self.assertEqual(A.level(record), "unattested")


class GarbageInputTests(unittest.TestCase):
    def test_malformed_records_never_raise(self):
        for value in (None, 0, "text", [], {}, {"attestation": 5},
                      {"attestation": {"scheme": "ed25519-provider"}},
                      {"attestations": [None, "x", {}]},
                      {"attestation": {"scheme": "ed25519-provider", "claim": {"nonce": 1}}},
                      {"response": 1, "attestation": {"scheme": "ed25519-provider",
                                                      "claim": {"scheme": "ed25519-provider"}}}):
            with self.subTest(value=value):
                verdict = A.check(value)
                self.assertEqual(verdict["level"], "unattested")
                self.assertFalse(verdict["ok"])
                self.assertIsInstance(verdict["problems"], list)
                self.assertGreaterEqual(len(verdict["problems"]), 1)

    def test_level_never_raises_on_garbage(self):
        self.assertEqual(A.level(object()), "unattested")
        self.assertEqual(A.level(b"\x00"), "unattested")


if __name__ == "__main__":
    unittest.main()
