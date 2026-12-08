"""A small registry of signature schemes a receipt may name.

A receipt says `sig_alg`; a verifier must either implement that name or refuse. This module is the
place where the name becomes code, so adding a scheme is one entry and one test rather than a
scattered `if` in five files.

    list_algorithms()                     -> ['ed25519', 'sm2-sm3']
    verify('sm2-sm3', pub, sig, message)  -> bool
    verify_der('sm2-sm3', spki, sig, msg) -> bool   (SPKI/PEM: the shape tools emit)

Nothing here signs. Verification is the half a verifier is allowed to have.
"""
from __future__ import annotations

import base64

import gama_gost
import gama_receipt
import gama_sm2

ALGORITHMS = {
    "ed25519": "Ed25519 over the raw message (RFC 8032)",
    "sm2-sm3": "SM2 over SM3 with the standard user id (GB/T 32918, GM/T 0003)",
    "gost-2012-256": "GOST R 34.10-2012 over Streebog-256 (RFC 7091 test parameters)",
}

DEFAULT_SM2_ID = b"1234567812345678"


class SigAlgError(ValueError):
    pass


def list_algorithms() -> list:
    return sorted(ALGORITHMS)


def verify(algorithm: str, public_key: bytes, signature: bytes, message: bytes,
           user_id: bytes | None = None) -> bool:
    if algorithm == "ed25519":
        return gama_receipt.ed25519_verify(public_key, signature, message)
    if algorithm == "gost-2012-256":
        return gama_gost.verify(public_key, signature, message)
    if algorithm == "sm2-sm3":
        # b"" is a real user id (openssl's default), so only `None` means "use the standard one".
        return gama_sm2.verify(public_key, signature, message,
                               DEFAULT_SM2_ID if user_id is None else user_id)
    raise SigAlgError("unknown sig_alg %r (have: %s)" % (algorithm, ", ".join(list_algorithms())))


def _unpem(data: bytes) -> bytes:
    """Strip PEM armour if it is there; DER passes through untouched."""
    if b"-----BEGIN" not in data:
        return data
    body = b"".join(line for line in data.splitlines() if b"-----" not in line)
    return base64.b64decode(body)


def verify_der(algorithm: str, public_key_der: bytes, signature: bytes, message: bytes,
               user_id: bytes | None = None) -> bool:
    """Verify with a key in the shape openssl writes it (SPKI/PEM)."""
    key = _unpem(public_key_der)
    if algorithm == "ed25519":
        # Ed25519 SPKI ends with the raw 32-byte key.
        return gama_receipt.ed25519_verify(key[-32:], signature, message)
    if algorithm == "gost-2012-256":
        return gama_gost.verify(key[-64:] if len(key) >= 64 else key, signature, message)
    if algorithm == "sm2-sm3":
        return gama_sm2.verify(key, signature, message,
                               DEFAULT_SM2_ID if user_id is None else user_id)
    raise SigAlgError("unknown sig_alg %r (have: %s)" % (algorithm, ", ".join(list_algorithms())))
