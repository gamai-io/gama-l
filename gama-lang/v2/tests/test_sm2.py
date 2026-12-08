"""SM3 and SM2 checked against vectors made by another implementation (OpenSSL)."""
import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_sigalg as SA
import gama_sm2 as S

# OpenSSL 3.0, `openssl ecparam -genkey -name SM2`; the public key and signature are public data.
PUBLIC_HEX = ("0412029ac42c65c976faa9ed72461dd414b7f381c0935abf1062e255bb199a41d"
              "c0c4e93be4be1afffd41f0429940c10c6c57c821f706c9ab399ea8fd0f6d22688")
# `openssl dgst -sm3 -sign ... -sigopt distid:1234567812345678` over MESSAGE
SIG_DEFAULT_ID = ("304502207f27d1146edcef77fc7433b665c425f50a5e47e82c08e807742e9da667ee2335"
                  "0221008c1b6efc83b241ae1b477904a870c8a5f4c6e33f04c0bc53ff599bd64f1e012e")
# the same key without a user id (openssl's default, empty id)
SIG_EMPTY_ID = ("3045022100c7a3503eb936426d59e87bfd1dce1450f03e44c2270a7d0910d81d30edeac437"
                "0220305801011e1e8b978a1d1e4321675283f9a865744df405c9fa2120b08934b911")
MESSAGE = b"GAMA-L sm2 vector\n"


class Sm3Tests(unittest.TestCase):
    def test_the_standard_vector(self):
        self.assertEqual(S.sm3(b"abc").hex(),
                         "66c7f0f462eeedd9d1f2d46bdc10e4e24167c4875cf2f7a2297da02b8f4ba8e0")

    def test_the_empty_string_vector(self):
        self.assertEqual(S.sm3(b"").hex(),
                         "1ab21d8355cfa17f8e61194831e81a8f22bec8c728fefb747ed035eb5082aa2b")

    def test_lengths_around_a_block_boundary(self):
        for size in (55, 56, 63, 64, 65, 128):
            self.assertEqual(len(S.sm3(b"a" * size)), 32)

    def test_a_changed_byte_changes_the_digest(self):
        self.assertNotEqual(S.sm3(b"abc"), S.sm3(b"abd"))


class Sm2Tests(unittest.TestCase):
    def setUp(self):
        self.public = bytes.fromhex(PUBLIC_HEX)

    def test_a_signature_with_the_standard_user_id_verifies(self):
        self.assertTrue(S.verify(self.public, bytes.fromhex(SIG_DEFAULT_ID), MESSAGE))

    def test_a_signature_with_an_empty_user_id_verifies_only_with_that_id(self):
        self.assertTrue(S.verify(self.public, bytes.fromhex(SIG_EMPTY_ID), MESSAGE, b""))
        self.assertFalse(S.verify(self.public, bytes.fromhex(SIG_EMPTY_ID), MESSAGE))

    def test_a_changed_message_fails(self):
        self.assertFalse(S.verify(self.public, bytes.fromhex(SIG_DEFAULT_ID),
                                  b"GAMA-L sm2 vector\nx"))

    def test_a_changed_signature_fails(self):
        signature = bytearray(bytes.fromhex(SIG_DEFAULT_ID))
        signature[-1] ^= 0x01
        self.assertFalse(S.verify(self.public, bytes(signature), MESSAGE))

    def test_a_truncated_signature_or_key_is_refused(self):
        self.assertFalse(S.verify(self.public, b"\x30\x01", MESSAGE))
        self.assertFalse(S.verify(b"\x04" + b"\x00" * 10, bytes.fromhex(SIG_DEFAULT_ID), MESSAGE))

    def test_an_spki_ending_in_the_point_is_accepted(self):
        spki = bytes.fromhex("3059301306072a8648ce3d020106082a811ccf5501822d034200") + self.public
        self.assertTrue(S.verify(spki, bytes.fromhex(SIG_DEFAULT_ID), MESSAGE))

    def test_a_raw_r_s_signature_is_accepted(self):
        # Some tools emit r||s. Deriving it from the DER here keeps the vector independent.
        r, s = 0x7f27d1146edcef77fc7433b665c425f50a5e47e82c08e807742e9da667ee2335, \
               0x8c1b6efc83b241ae1b477904a870c8a5f4c6e33f04c0bc53ff599bd64f1e012e
        self.assertTrue(S.verify(self.public, r.to_bytes(32, "big") + s.to_bytes(32, "big"),
                                 MESSAGE))


class RegistryTests(unittest.TestCase):
    def test_the_registry_names_every_scheme_it_implements(self):
        self.assertEqual(SA.list_algorithms(), ["ed25519", "gost-2012-256", "sm2-sm3"])

    def test_an_unknown_scheme_is_refused_not_ignored(self):
        with self.assertRaises(SA.SigAlgError):
            SA.verify("rsa-pkcs1", b"", b"", b"")

    def test_der_and_pem_keys_are_both_accepted(self):
        public = bytes.fromhex(PUBLIC_HEX)
        spki = bytes.fromhex("3059301306072a8648ce3d020106082a811ccf5501822d034200") + public
        signature = bytes.fromhex(SIG_DEFAULT_ID)
        self.assertTrue(SA.verify_der("sm2-sm3", spki, signature, MESSAGE))
        pem = (b"-----BEGIN PUBLIC KEY-----\n" + base64.encodebytes(spki) +
               b"-----END PUBLIC KEY-----\n")
        self.assertTrue(SA.verify_der("sm2-sm3", pem, signature, MESSAGE))


class CliTests(unittest.TestCase):
    def _cli(self, *args, cwd):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "sigalg"] +
                              list(args), cwd=str(cwd), env=env, capture_output=True, text=True,
                              timeout=180)

    def test_list_and_verify_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            public = bytes.fromhex(PUBLIC_HEX)
            spki = bytes.fromhex("3059301306072a8648ce3d020106082a811ccf5501822d034200") + public
            (d / "pub.der").write_bytes(spki)
            (d / "sig.der").write_bytes(bytes.fromhex(SIG_DEFAULT_ID))
            (d / "msg.txt").write_bytes(MESSAGE)
            listed = self._cli("list", cwd=d)
            self.assertEqual(listed.returncode, 0)
            self.assertIn("sm2-sm3", listed.stdout)
            good = self._cli("verify", "--alg", "sm2-sm3", "--pubkey", "pub.der",
                             "--sig", "sig.der", "--msg", "msg.txt", cwd=d)
            self.assertEqual(good.returncode, 0, good.stdout)
            (d / "msg.txt").write_bytes(MESSAGE + b"x")
            bad = self._cli("verify", "--alg", "sm2-sm3", "--pubkey", "pub.der",
                            "--sig", "sig.der", "--msg", "msg.txt", cwd=d)
            self.assertEqual(bad.returncode, 1)
            self.assertFalse(json.loads(bad.stdout)["ok"])


if __name__ == "__main__":
    unittest.main()
