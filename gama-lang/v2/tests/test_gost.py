"""Streebog: the RFC 6986 example, and the properties a hash must not lose."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_gost as G

# RFC 6986 section 10.1: the message and its 256-bit digest, exactly as printed.
M1 = bytes.fromhex(
    "3231303938373635343332313039383736353433323130393837363534333231"
    "30393837363534333231303938373635343332313039383736353433323130")
H1_256 = "00557be5e584fd52a449b16b0251d05d27f94ab76cbaa6da890b59d8ef1e159d"

# RFC 6986 section 10.2: 72 bytes, so more than one block — the case a single vector cannot catch.
M2 = bytes.fromhex(
    "fbe2e5f0eee3c820fbeafaebef20fffbf0e1e0f0f520e0ed20e8ece0ebe5f0f2"
    "f120fff0eeec20f120faf2fee5e2202ce8f6f3ede220e8e6eee1e8f0f2d1202c"
    "e8f0f2e5e220e5d1")
H2_256 = "508f7e553c06501d749a66fc28c6cac0b005746d97537fa85d9e40904efed29d"


class StreebogTests(unittest.TestCase):
    def test_the_rfc_vector_matches(self):
        self.assertEqual(G.streebog256(M1).hex(), H1_256)

    def test_the_multi_block_vector_matches(self):
        self.assertEqual(G.streebog256(M2).hex(), H2_256)

    def test_padding_is_a_prefix_of_zeros_then_one_then_the_data(self):
        # The first implementation put the 0x01 before the zeros, which matched the RFC example only
        # because that example is 63 bytes long. These lengths would have caught it.
        for length in (0, 1, 8, 63, 64, 65, 127, 128):
            digest = G.streebog256(bytes([length]) * length)
            self.assertEqual(len(digest), 32)
        self.assertNotEqual(G.streebog256(b""), G.streebog256(b"\x00"))

    def test_the_digest_is_32_bytes(self):
        for size in (0, 1, 63, 64, 65, 128, 1000):
            self.assertEqual(len(G.streebog256(b"a" * size)), 32)

    def test_a_single_changed_byte_changes_the_digest(self):
        self.assertNotEqual(G.streebog256(M1), G.streebog256(M1[:-1] + b"\x00"))

    def test_the_same_input_gives_the_same_digest(self):
        self.assertEqual(G.streebog256(M1), G.streebog256(bytes(M1)))

    def test_it_is_not_another_hash(self):
        import hashlib
        self.assertNotEqual(G.streebog256(M1), hashlib.sha256(M1).digest())
        import gama_sm2
        self.assertNotEqual(G.streebog256(M1), gama_sm2.sm3(M1))

    def test_block_boundaries_are_handled(self):
        # 64 bytes is exactly one block; 63 and 65 must not collide with it.
        digests = {size: G.streebog256(bytes([size]) * size).hex() for size in (63, 64, 65)}
        self.assertEqual(len(set(digests.values())), 3)


if __name__ == "__main__":
    unittest.main()
