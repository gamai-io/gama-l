"""SM3 and SM2 verification, in plain Python, so a receipt can name a scheme we can actually check.

Why this exists: `sha256` + Ed25519 is one answer to "who signed this", and it is not the only one in
use. Chinese fiscal and government systems sign with SM2 over SM3 (GM/T 0003, GB/T 32918), and a
receipt format that cannot verify those signatures is a receipt format for one market.

This module verifies only. It never signs: the private key belongs where the signer is, and an
implementation that offers to sign is an implementation that will be asked to hold a key.

The curve parameters and the default user id are from GB/T 32918.5. The tests run against a signature
made by OpenSSL's independent implementation, not against our own output.
"""
from __future__ import annotations

# --------------------------------------------------------------------------- SM3
IV = (0x7380166F, 0x4914B2B9, 0x172442D7, 0xDA8A0600,
      0xA96F30BC, 0x163138AA, 0xE38DEE4D, 0xB0FB0E4E)
MASK = 0xFFFFFFFF


def _rotl(x: int, n: int) -> int:
    n &= 31
    return ((x << n) | (x >> (32 - n))) & MASK


def _p0(x: int) -> int:
    return x ^ _rotl(x, 9) ^ _rotl(x, 17)


def _p1(x: int) -> int:
    return x ^ _rotl(x, 15) ^ _rotl(x, 23)


def _compress(v: list, block: bytes) -> None:
    w = [int.from_bytes(block[i * 4:i * 4 + 4], "big") for i in range(16)]
    for j in range(16, 68):
        w.append(_p1(w[j - 16] ^ w[j - 9] ^ _rotl(w[j - 3], 15)) ^ _rotl(w[j - 13], 7) ^ w[j - 6])
    w1 = [w[j] ^ w[j + 4] for j in range(64)]
    a, b, c, d, e, f, g, h = v
    for j in range(64):
        if j < 16:
            ff = a ^ b ^ c
            gg = e ^ f ^ g
        else:
            ff = (a & b) | (a & c) | (b & c)
            gg = (e & f) | (~e & g & MASK)
        t = _rotl(a, 12)
        ss1 = _rotl((t + e + _rotl(0x79CC4519 if j < 16 else 0x7A879D8A, j)) & MASK, 7)
        ss2 = ss1 ^ t
        tt1 = (ff + d + ss2 + w1[j]) & MASK
        tt2 = (gg + h + ss1 + w[j]) & MASK
        d, c, b, a = c, _rotl(b, 9), a, tt1
        h, g, f, e = g, _rotl(f, 19), e, _p0(tt2)
    for index, value in enumerate((a, b, c, d, e, f, g, h)):
        v[index] ^= value


def sm3(data: bytes) -> bytes:
    """The SM3 digest (GB/T 32905)."""
    message = bytearray(data)
    bit_length = len(message) * 8
    message.append(0x80)
    while len(message) % 64 != 56:
        message.append(0)
    message += bit_length.to_bytes(8, "big")
    state = list(IV)
    for offset in range(0, len(message), 64):
        _compress(state, bytes(message[offset:offset + 64]))
    return b"".join(value.to_bytes(4, "big") for value in state)


# --------------------------------------------------------------------------- SM2 curve
P = 0xFFFFFFFEFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF00000000FFFFFFFFFFFFFFFF
A = 0xFFFFFFFEFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF00000000FFFFFFFFFFFFFFFC
B = 0x28E9FA9E9D9F5E344D5A9E4BCF6509A7F39789F515AB8F92DDBCBD414D940E93
N = 0xFFFFFFFEFFFFFFFFFFFFFFFFFFFFFFFF7203DF6B21C6052B53BBF40939D54123
GX = 0x32C4AE2C1F1981195F9904466A39C9948FE30BBFF2660BE1715A4589334C74C7
GY = 0xBC3736A2F4F6779C59BDCEE36B692153D0A9877CC62A474002DF32E52139F0A0

Point = tuple


def _inv(x: int) -> int:
    return pow(x % P, P - 2, P)


def _add(p: Point | None, q: Point | None) -> Point | None:
    if p is None:
        return q
    if q is None:
        return p
    if p[0] == q[0] and (p[1] + q[1]) % P == 0:
        return None
    if p == q:
        lam = (3 * p[0] * p[0] + A) * _inv(2 * p[1]) % P
    else:
        lam = (q[1] - p[1]) * _inv(q[0] - p[0]) % P
    x = (lam * lam - p[0] - q[0]) % P
    return (x, (lam * (p[0] - x) - p[1]) % P)


def _mul(k: int, point: Point) -> Point | None:
    result = None
    addend = point
    while k:
        if k & 1:
            result = _add(result, addend)
        addend = _add(addend, addend)
        k >>= 1
    return result


G = (GX, GY)


class Sm2Error(ValueError):
    pass


def decode_point(data: bytes) -> Point:
    """Accept 04||X||Y, or a SubjectPublicKeyInfo that ends with it."""
    if len(data) == 65 and data[0] == 4:
        return (int.from_bytes(data[1:33], "big"), int.from_bytes(data[33:65], "big"))
    if len(data) > 65 and data[-65] == 4:
        return (int.from_bytes(data[-64:-32], "big"), int.from_bytes(data[-32:], "big"))
    raise Sm2Error("public key is neither an uncompressed point nor an SPKI ending in one")


def decode_signature(data: bytes) -> tuple[int, int]:
    """Accept a DER SEQUENCE of two INTEGERs, or the raw 64-byte r||s some tools emit."""
    if len(data) == 64:
        return int.from_bytes(data[:32], "big"), int.from_bytes(data[32:], "big")
    if not data or data[0] != 0x30:
        raise Sm2Error("signature is not a DER SEQUENCE")
    index = 2 if data[1] < 0x80 else 2 + (data[1] & 0x7F)
    values = []
    while index < len(data) and len(values) < 2:
        if data[index] != 0x02:
            raise Sm2Error("expected an INTEGER inside the signature")
        length = data[index + 1]
        index += 2
        values.append(int.from_bytes(data[index:index + length], "big"))
        index += length
    if len(values) != 2:
        raise Sm2Error("signature does not carry two integers")
    return values[0], values[1]


def _z(public: Point, user_id: bytes) -> bytes:
    entl = (len(user_id) * 8).to_bytes(2, "big")
    parts = [entl, user_id] + [value.to_bytes(32, "big")
                               for value in (A, B, GX, GY, public[0], public[1])]
    return sm3(b"".join(parts))


def verify(public_key: bytes, signature: bytes, message: bytes,
           user_id: bytes = b"1234567812345678") -> bool:
    """Verify an SM2 signature over `message` with the default user id (GB/T 32918.5)."""
    try:
        public = decode_point(public_key)
        r, s = decode_signature(signature)
    except Sm2Error:
        return False
    if not (1 <= r < N and 1 <= s < N):
        return False
    e = int.from_bytes(sm3(_z(public, user_id) + message), "big")
    t = (r + s) % N
    if t == 0:
        return False
    point = _add(_mul(s, G), _mul(t, public))
    if point is None:
        return False
    return (e + point[0]) % N == r
