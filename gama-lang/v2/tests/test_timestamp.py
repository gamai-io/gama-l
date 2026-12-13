"""A TSA anchor: request shape, reply parsing, and what "verified" may mean offline."""
import base64
import hashlib
import unittest

import gama_timestamp as T


def _synthetic_reply(gen_time: str = "20261213120000Z") -> bytes:
    """A minimal DER blob with status 0 and a GeneralizedTime, for parser tests only.

    It is NOT a token: no signature, no TSA. Tests that need a real token are marked skipped, because
    a fabricated token must never be accepted as evidence.
    """
    stamp = gen_time.encode()
    body = b"\x30" + bytes([len(stamp) + 2]) + b"\x18" + bytes([len(stamp)]) + stamp
    return b"\x30" + bytes([len(body) + 3]) + b"\x0a\x01\x00" + body


class RequestTests(unittest.TestCase):
    def test_the_request_is_a_der_sequence_with_version_one(self):
        der = T.request("ab" * 32)
        self.assertEqual(der[0], 0x30)
        self.assertIn(b"\x02\x01\x01", der)

    def test_the_sha256_oid_is_encoded_correctly(self):
        der = T.request("ab" * 32)
        # 2.16.840.1.101.3.4.2.1 -> 06 09 60 86 48 01 65 03 04 02 01
        self.assertIn(bytes.fromhex("0609608648016503040201"), der)

    def test_the_digest_is_carried_verbatim(self):
        digest = "cd" * 32
        self.assertIn(bytes.fromhex(digest), T.request(digest))

    def test_a_bad_digest_is_refused_before_any_network_call(self):
        with self.assertRaises(T.TimestampError) as caught:
            T.stamp("abc")
        self.assertEqual(caught.exception.code, "bad_digest")

    def test_cert_request_boolean_can_be_off(self):
        self.assertNotIn(b"\x01\x01\xff", T.request("ab" * 32, cert_req=False))


class ReplyTests(unittest.TestCase):
    def test_a_granted_reply_yields_the_time(self):
        parsed = T.parse_reply(_synthetic_reply())
        self.assertTrue(parsed["granted"])
        self.assertEqual(parsed["gen_time"], "2026-12-13T12:00:00Z")

    def test_an_empty_or_non_der_reply_is_refused(self):
        with self.assertRaises(T.TimestampError):
            T.parse_reply(b"")
        with self.assertRaises(T.TimestampError):
            T.parse_reply(b"not der at all")

    def test_a_reply_without_a_time_is_refused(self):
        with self.assertRaises(T.TimestampError):
            T.parse_reply(b"\x30\x03\x0a\x01\x00")


class VerifyTests(unittest.TestCase):
    def setUp(self):
        reply = _synthetic_reply()
        self.anchor = {"scheme": "gama-l.tsa/1", "digest": "ab" * 32, "tsa": "https://example.invalid",
                       "gen_time": "2026-12-13T12:00:00Z",
                       "reply_sha256": hashlib.sha256(reply).hexdigest(),
                       "reply_bytes": len(reply),
                       "reply_b64": base64.b64encode(reply).decode()}

    def test_a_consistent_anchor_passes_the_offline_checks(self):
        result = T.verify(self.anchor)
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["fingerprint_checked"])

    def test_a_changed_reply_is_reported(self):
        broken = dict(self.anchor, reply_b64=base64.b64encode(_synthetic_reply("20270101000000Z")).decode())
        result = T.verify(broken)
        self.assertFalse(result["ok"])
        self.assertIn("reply_changed", result["problems"])

    def test_a_changed_time_is_reported(self):
        result = T.verify(dict(self.anchor, gen_time="2030-01-01T00:00:00Z"))
        self.assertFalse(result["ok"])
        self.assertIn("time_changed", result["problems"])

    def test_an_anchor_that_is_not_ours_is_refused(self):
        self.assertIn("not_a_tsa_anchor", T.verify({"scheme": "x"})["problems"])

    @unittest.skip("a real TSA token is not reproducible offline; verify it against the TSA certificate")
    def test_a_real_token_verifies_against_the_tsa_certificate(self):
        pass


if __name__ == "__main__":
    unittest.main()
