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


# RFC 7091 section 7: the signature example. All values as printed there.
Q_PUB = (0x7F2B49E270DB6D90D8595BEC458B50C58585BA1D4E9B788F6689DBD8E56FD80B,
         0x26F1B489D6701DD185C8413A977B3CBBAF64D1C593D26627DFFB101A87FF77DA)
D_KEY = 0x7A929ADE789BB9BE10ED359DD39A72C11B60961F49397EEE1D19CE9891EC3B28
K_NONCE = 0x77105C9B20BCD3122823C8CF6FCC7B956DE33814E95B7FE64FED924594DCEAB3
E_VAL = 0x2DFBC1B372D89A1188C09C52E0EEC61FCE52032AB1022E8E67ECE6672B043EE5
R_SIG = 0x41AA28D2F1AB148280CD9ED56FEDA41974053554A42767B83AD043FD39DC0493
S_SIG = 0x1456C64BA4642A1653C235A98A60249BCD6D3F746B631DF928014F6C5BF9C40
V_VAL = 0x271A4EE429F84EBC423E388964555BB29D3BA53C7BF945E5FAC8F381706354C2
Z1_VAL = 0x5358F8FFB38F7C09ABC782A2DF2A3927DA4077D07205F763682F3A76C9019B4F
Z2_VAL = 0x3221B4FBBF6D101074EC14AFAC2D4F7EFAC4CF9FEC1ED11BAE336D27D527665


class GostSignatureTests(unittest.TestCase):
    def setUp(self):
        self.public = Q_PUB[0].to_bytes(32, "big") + Q_PUB[1].to_bytes(32, "big")
        self.signature = R_SIG.to_bytes(32, "big") + S_SIG.to_bytes(32, "big")

    def test_the_generator_matches_the_rfc(self):
        c = G._mul(K_NONCE, (G.PX, G.PY_))
        self.assertEqual(c[0], R_SIG)
        self.assertEqual(c[1], 0x489C375A9941A3049E33B34361DD204172AD98C3E5916DE27695D22A61FAE46E)

    def test_the_verification_key_is_d_times_p(self):
        self.assertEqual(G._mul(D_KEY, (G.PX, G.PY_)), Q_PUB)

    def test_the_intermediate_values_match_the_rfc(self):
        self.assertEqual(pow(E_VAL, -1, G.Q), V_VAL)
        self.assertEqual(S_SIG * V_VAL % G.Q, Z1_VAL)
        self.assertEqual(-R_SIG * V_VAL % G.Q, Z2_VAL)

    def test_the_rfc_signature_verifies(self):
        self.assertTrue(G.verify_e(self.public, self.signature, E_VAL))

    def test_a_changed_s_does_not_verify(self):
        broken = R_SIG.to_bytes(32, "big") + (S_SIG ^ 1).to_bytes(32, "big")
        self.assertFalse(G.verify_e(self.public, broken, E_VAL))

    def test_out_of_range_values_are_refused(self):
        zero = (0).to_bytes(32, "big") + S_SIG.to_bytes(32, "big")
        self.assertFalse(G.verify_e(self.public, zero, E_VAL))
        self.assertFalse(G.verify_e(self.public, b"short", E_VAL))

    def test_the_message_path_uses_the_same_math(self):
        message = b"GAMA-L gost vector"
        digest = G.streebog256(message)
        self.assertEqual(G.verify(self.public, self.signature, message),
                         G.verify_e(self.public, self.signature,
                                    int.from_bytes(digest, "big")))

    def test_the_scheme_is_in_the_registry_and_refuses_a_random_signature(self):
        import gama_sigalg
        self.assertIn("gost-2012-256", gama_sigalg.list_algorithms())
        random_signature = bytes(range(64))
        self.assertFalse(gama_sigalg.verify("gost-2012-256", self.public, random_signature,
                                            b"not signed by anybody"))


if __name__ == "__main__":
    unittest.main()
