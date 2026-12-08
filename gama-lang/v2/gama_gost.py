"""Streebog (GOST R 34.11-2012), 256-bit digest, from the constants in RFC 6986.

Written because a receipt format that names `gost-2012-256` must either implement it or refuse the
name, and the same is true of the curve that signs those digests. This module is the hash half.

The tables (Pi, Tau, A, C) are transcribed from RFC 6986 sections 6.2-6.5, and the tests are the two
informative examples from section 10, so the implementation is checked against the standard's own
numbers rather than against its own output.

Only the 256-bit digest is implemented: that is the one GOST R 34.10-2012 signs in the 256-bit
parameter sets, and a second variant nobody asked for is a second thing to get wrong.
"""
from __future__ import annotations

PI = bytes((
    252, 238, 221, 17, 207, 110, 49, 22, 251, 196, 250, 218, 35, 197, 4, 77,
    233, 119, 240, 219, 147, 46, 153, 186, 23, 54, 241, 187, 20, 205, 95, 193,
    249, 24, 101, 90, 226, 92, 239, 33, 129, 28, 60, 66, 139, 1, 142, 79,
    5, 132, 2, 174, 227, 106, 143, 160, 6, 11, 237, 152, 127, 212, 211, 31,
    235, 52, 44, 81, 234, 200, 72, 171, 242, 42, 104, 162, 253, 58, 206, 204,
    181, 112, 14, 86, 8, 12, 118, 18, 191, 114, 19, 71, 156, 183, 93, 135,
    21, 161, 150, 41, 16, 123, 154, 199, 243, 145, 120, 111, 157, 158, 178, 177,
    50, 117, 25, 61, 255, 53, 138, 126, 109, 84, 198, 128, 195, 189, 13, 87,
    223, 245, 36, 169, 62, 168, 67, 201, 215, 121, 214, 246, 124, 34, 185, 3,
    224, 15, 236, 222, 122, 148, 176, 188, 220, 232, 40, 80, 78, 51, 10, 74,
    167, 151, 96, 115, 30, 0, 98, 68, 26, 184, 56, 130, 100, 159, 38, 65,
    173, 69, 70, 146, 39, 94, 85, 47, 140, 163, 165, 125, 105, 213, 149, 59,
    7, 88, 179, 64, 134, 172, 29, 247, 48, 55, 107, 228, 136, 217, 231, 137,
    225, 27, 131, 73, 76, 63, 248, 254, 141, 83, 170, 144, 202, 216, 133, 97,
    32, 113, 103, 164, 45, 43, 9, 91, 203, 155, 37, 208, 190, 229, 108, 82,
    89, 166, 116, 210, 230, 244, 180, 192, 209, 102, 175, 194, 57, 75, 99, 182,
))

TAU = bytes((
    0, 8, 16, 24, 32, 40, 48, 56,
    1, 9, 17, 25, 33, 41, 49, 57,
    2, 10, 18, 26, 34, 42, 50, 58,
    3, 11, 19, 27, 35, 43, 51, 59,
    4, 12, 20, 28, 36, 44, 52, 60,
    5, 13, 21, 29, 37, 45, 53, 61,
    6, 14, 22, 30, 38, 46, 54, 62,
    7, 15, 23, 31, 39, 47, 55, 63,
))

A = (
    0x8E20FAA72BA0B470, 0x47107DDD9B505A38, 0xAD08B0E0C3282D1C, 0xD8045870EF14980E,
    0x6C022C38F90A4C07, 0x3601161CF205268D, 0x1B8E0B0E798C13C8, 0x83478B07B2468764,
    0xA011D380818E8F40, 0x5086E740CE47C920, 0x2843FD2067ADEA10, 0x14AFF010BDD87508,
    0x0AD97808D06CB404, 0x05E23C0468365A02, 0x8C711E02341B2D01, 0x46B60F011A83988E,
    0x90DAB52A387AE76F, 0x486DD4151C3DFDB9, 0x24B86A840E90F0D2, 0x125C354207487869,
    0x092E94218D243CBA, 0x8A174A9EC8121E5D, 0x4585254F64090FA0, 0xACCC9CA9328A8950,
    0x9D4DF05D5F661451, 0xC0A878A0A1330AA6, 0x60543C50DE970553, 0x302A1E286FC58CA7,
    0x18150F14B9EC46DD, 0x0C84890AD27623E0, 0x0642CA05693B9F70, 0x0321658CBA93C138,
    0x86275DF09CE8AAA8, 0x439DA0784E745554, 0xAFC0503C273AA42A, 0xD960281E9D1D5215,
    0xE230140FC0802984, 0x71180A8960409A42, 0xB60C05CA30204D21, 0x5B068C651810A89E,
    0x456C34887A3805B9, 0xAC361A443D1C8CD2, 0x561B0D22900E4669, 0x2B838811480723BA,
    0x9BCF4486248D9F5D, 0xC3E9224312C8C1A0, 0xEFFA11AF0964EE50, 0xF97D86D98A327728,
    0xE4FA2054A80B329C, 0x727D102A548B194E, 0x39B008152ACB8227, 0x9258048415EB419D,
    0x492C024284FBAEC0, 0xAA16012142F35760, 0x550B8E9E21F7A530, 0xA48B474F9EF5DC18,
    0x70A6A56E2440598E, 0x3853DC371220A247, 0x1CA76E95091051AD, 0x0EDD37C48A08A6D8,
    0x07E095624504536C, 0x8D70C431AC02A736, 0xC83862965601DD1B, 0x641C314B2B8EE083,
)

C = (
    "b1085bda1ecadae9ebcb2f81c0657c1f2f6a76432e45d016714eb88d7585c4fc"
    "4b7ce09192676901a2422a08a460d31505767436cc744d23dd806559f2a64507",
    "6fa3b58aa99d2f1a4fe39d460f70b5d7f3feea720a232b9861d55e0f16b50131"
    "9ab5176b12d699585cb561c2db0aa7ca55dda21bd7cbcd56e679047021b19bb7",
    "f574dcac2bce2fc70a39fc286a3d843506f15e5f529c1f8bf2ea7514b1297b7b"
    "d3e20fe490359eb1c1c93a376062db09c2b6f443867adb31991e96f50aba0ab2",
    "ef1fdfb3e81566d2f948e1a05d71e4dd488e857e335c3c7d9d721cad685e353f"
    "a9d72c82ed03d675d8b71333935203be3453eaa193e837f1220cbebc84e3d12e",
    "4bea6bacad4747999a3f410c6ca923637f151c1f1686104a359e35d7800fffbd"
    "bfcd1747253af5a3dfff00b723271a167a56a27ea9ea63f5601758fd7c6cfe57",
    "ae4faeae1d3ad3d96fa4c33b7a3039c02d66c4f95142a46c187f9ab49af08ec6"
    "cffaa6b71c9ab7b40af21f66c2bec6b6bf71c57236904f35fa68407a46647d6e",
    "f4c70e16eeaac5ec51ac86febf240954399ec6c7e6bf87c9d3473e33197a93c9"
    "0992abc52d822c3706476983284a05043517454ca23c4af38886564d3a14d493",
    "9b1f5b424d93c9a703e7aa020c6e41414eb7f8719c36de1e89b4443b4ddbc49a"
    "f4892bcb929b069069d18d2bd1a5c42f36acc2355951a8d9a47f0dd4bf02e71e",
    "378f5a541631229b944c9ad8ec165fde3a7d3a1b258942243cd955b7e00d0984"
    "800a440bdbb2ceb17b2b8a9aa6079c540e38dc92cb1f2a607261445183235adb",
    "abbedea680056f52382ae548b2e4f3f38941e71cff8a78db1fffe18a1b336103"
    "9fe76702af69334b7a1e6c303b7652f43698fad1153bb6c374b4c7fb98459ced",
    "7bcd9ed0efc889fb3002c6cd635afe94d8fa6bbbebab07612001802114846679"
    "8a1d71efea48b9caefbacd1d7d476e98dea2594ac06fd85d6bcaa4cd81f32d1b",
    "378ee767f11631bad21380b00449b17acda43c32bcdf1d77f82012d430219f9b"
    "5d80ef9d1891cc86e71da4aa88e12852faf417d5d9b21b9948bc924af11bd720",
)

MASK = (1 << 512) - 1


def _l(chunk: int) -> int:
    out = 0
    for bit in range(64):
        if (chunk >> bit) & 1:
            out ^= A[63 - bit]
    return out


def _L(state: int) -> int:
    out = 0
    for index in range(8):
        chunk = (state >> (64 * index)) & ((1 << 64) - 1)
        out |= _l(chunk) << (64 * index)
    return out


def _P(state: int) -> int:
    src = state.to_bytes(64, "big")
    out = bytearray(64)
    # RFC: out[Tau(j)] = in[j], with a_j numbered from the right.
    for j in range(64):
        out[63 - TAU[j]] = src[63 - j]
    return int.from_bytes(out, "big")


def _S(state: int) -> int:
    return int.from_bytes(bytes(PI[b] for b in state.to_bytes(64, "big")), "big")


def _LPS(state: int) -> int:
    return _L(_P(_S(state)))


def _E(key: int, message: int) -> int:
    state = message
    for round_number in range(12):
        state = _LPS(state ^ key)
        key = _LPS(key ^ int(C[round_number], 16))
    return state ^ key


def _g(n: int, h: int, m: int) -> int:
    return _E(_LPS(h ^ n), m) ^ h ^ m


def _int(block: bytes) -> int:
    return int.from_bytes(block, "big")


IV256 = 0x0101010101010101 * (2 ** 448 + 2 ** 384 + 2 ** 320 + 2 ** 256 + 2 ** 192 + 2 ** 128 + 2 ** 64 + 1)


def streebog256(data: bytes) -> bytes:
    """The 256-bit digest of `data` (GOST R 34.11-2012)."""
    if isinstance(data, (bytearray, memoryview)):
        data = bytes(data)
    h = IV256
    n = 0
    sigma = 0
    tail = data
    while len(tail) >= 64:
        block = tail[-64:]
        tail = tail[:-64]
        h = _g(n, h, _int(block))
        n = (n + 512) & MASK
        sigma = (sigma + _int(block)) & MASK
    # RFC section 9: m = 0^(511-|M|) || 1 || M, and the zeros come *before* the one. For a
    # byte-aligned tail of k bytes that is (63-k) zero bytes, then 0x01, then the k bytes.
    padding = b"\x00" * (63 - len(tail)) + b"\x01" + tail
    h = _g(n, h, _int(padding))
    n = (n + len(tail) * 8) & MASK
    sigma = (sigma + _int(padding)) & MASK
    h = _g(0, h, n)
    h = _g(0, h, sigma)
    return h.to_bytes(64, "big")[:32]


# --------------------------------------------------------------------------- GOST R 34.10-2012
# Parameters of the test example in RFC 7091 section 7.1 (decimal and hex given there; these are the
# hex values, transcribed from the same document as the hash tables).
P = 0x8000000000000000000000000000000000000000000000000000000000000431
A_CURVE = 0x7
B_CURVE = 0x5FBFF498AA938CE739B8E022FBAFEF40563F6E6A3472FC2A514C0CE9DAE23B7E
M_ORDER = 0x8000000000000000000000000000000150FE8A1892976154C59CFC193ACCF5B3
Q = 0x8000000000000000000000000000000150FE8A1892976154C59CFC193ACCF5B3
PX = 0x2
PY_ = 0x8E2A8A0E65147D4BD6316030E16D19C85C97F0A9CA267122B96ABBCEA7E8FC8


class GostError(ValueError):
    pass


def _inv(x: int, modulus: int) -> int:
    return pow(x % modulus, modulus - 2, modulus)


def _add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and (y1 + y2) % P == 0:
        return None
    if p1 == p2:
        if y1 == 0:
            return None
        lam = (3 * x1 * x1 + A_CURVE) * _inv(2 * y1, P) % P
    else:
        lam = (y2 - y1) * _inv(x2 - x1, P) % P
    x3 = (lam * lam - x1 - x2) % P
    return (x3, (lam * (x1 - x3) - y1) % P)


def _mul(k: int, point):
    result = None
    addend = point
    while k:
        if k & 1:
            result = _add(result, addend)
        addend = _add(addend, addend)
        k >>= 1
    return result


def _decode_point(data: bytes) -> tuple:
    if len(data) == 64:
        return (int.from_bytes(data[:32], "big"), int.from_bytes(data[32:], "big"))
    if len(data) == 65 and data[0] == 4:
        return (int.from_bytes(data[1:33], "big"), int.from_bytes(data[33:], "big"))
    raise GostError("public key must be 04||X||Y or raw X||Y (64 bytes)")


def _decode_signature(data: bytes) -> tuple:
    if len(data) == 64:
        return int.from_bytes(data[:32], "big"), int.from_bytes(data[32:], "big")
    raise GostError("a GOST signature is exactly 64 bytes (r||s)")


def verify_e(public_key: bytes, signature: bytes, e: int) -> bool:
    """Verification with the precomputed integer `e` (RFC 7091 section 6.2, steps 4-7)."""
    try:
        point = _decode_point(public_key)
        r, s = _decode_signature(signature)
    except GostError:
        return False
    if not (0 < r < Q and 0 < s < Q):
        return False
    e = e % Q or 1
    v = _inv(e, Q)
    z1 = s * v % Q
    z2 = (-r * v) % Q
    c = _add(_mul(z1, (PX, PY_)), _mul(z2, point))
    if c is None:
        return False
    return c[0] % Q == r


def verify(public_key: bytes, signature: bytes, message: bytes) -> bool:
    """Verify a GOST R 34.10-2012 signature over `message` with Streebog-256.

    The hash is read as a big-endian integer and reduced modulo q, which is the convention this
    module implements and states: the digest bytes are the vector with the high-order bits first.
    """
    digest = streebog256(message)
    return verify_e(public_key, signature, int.from_bytes(digest, "big"))
