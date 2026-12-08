"""A QR-sized proof: TLV bytes that say "this ledger head existed and was signed by this key".

Fiscal systems (ZATCA, ETA, KRA) all put a small, offline-checkable blob in a QR code: tag-length-
value, base64, no JSON parser needed on the scanner. This is that shape, with a signature so the
blob cannot be minted by anyone who merely read the ledger.

Tags: 1 head hash, 2 record count, 3 signer key id, 4 signature over `head|count`, 5 timestamp.
"""
from __future__ import annotations

import base64
import hashlib

TAGS = {1: "head", 2: "count", 3: "key_id", 4: "sig", 5: "at", 6: "total", 7: "currency"}


class QrError(ValueError):
    pass


def _tlv(tag: int, value: bytes) -> bytes:
    if len(value) > 255:
        raise QrError("value for tag %d is too long (%d bytes)" % (tag, len(value)))
    return bytes([tag, len(value)]) + value


def encode(head: str, count: int, key_id: str, sig_b64: str, at: str = "") -> str:
    """Return the base64 TLV payload that goes into the QR code."""
    parts = [_tlv(1, head.encode()), _tlv(2, str(int(count)).encode()),
             _tlv(3, key_id.encode()), _tlv(4, sig_b64.encode())]
    if at:
        parts.append(_tlv(5, at.encode()))
    return base64.b64encode(b"".join(parts)).decode()


def decode(payload: str) -> dict:
    try:
        raw = base64.b64decode(payload, validate=True)
    except Exception:
        raise QrError("payload is not base64") from None
    out = {}
    index = 0
    while index < len(raw):
        if index + 2 > len(raw):
            raise QrError("truncated tag header at %d" % index)
        tag = raw[index]
        length = raw[index + 1]
        value = raw[index + 2:index + 2 + length]
        if len(value) != length:
            raise QrError("truncated value for tag %d" % tag)
        if tag not in TAGS:
            raise QrError("unknown tag %d" % tag)
        out[TAGS[tag]] = value.decode("utf-8", "replace")
        index += 2 + length
    missing = [name for tag, name in TAGS.items() if tag in (1, 2, 3, 4) and name not in out]
    if missing:
        raise QrError("missing %s" % ", ".join(missing))
    return out


def signature_payload(head: str, count: int) -> bytes:
    return ("%s|%d" % (head, int(count))).encode()


def verify(payload: str, public_key: bytes | None = None) -> dict:
    """Check that the blob is well formed; verify the signature only if a key is given.

    Without a key this answers one question — "is this a complete, plausible blob?" — and says so
    with `signature_checked: False`. It is not a check of who issued it; that needs the issuer's
    public key, either passed here or through `verify_with_key`.
    """
    try:
        fields = decode(payload)
    except QrError as exc:
        return {"ok": False, "problems": [str(exc)], "signature_checked": False}
    problems = []
    head = fields.get("head", "")
    if len(head) != 64 or any(ch not in "0123456789abcdef" for ch in head):
        problems.append("head is not a sha256 hex digest")
    try:
        count = int(fields.get("count", "-1"))
        if count < 0:
            raise ValueError
    except ValueError:
        problems.append("count is not a number")
        count = -1
    try:
        base64.b64decode(fields.get("sig", ""), validate=True)
    except Exception:
        problems.append("signature is not base64")
    result = {"ok": not problems, "problems": problems, "head": head, "count": count,
              "key_id": fields.get("key_id"), "at": fields.get("at"),
              "signature_checked": False}
    if public_key is not None and not problems:
        import gama_receipt as R
        ok = R.ed25519_verify(public_key, base64.b64decode(fields["sig"]),
                              signature_payload(fields["head"], int(fields["count"])))
        result["signature_ok"] = ok
        result["signature_checked"] = True
        if not ok:
            result["ok"] = False
            result["problems"].append("signature does not verify with the given key")
    return result


def verify_with_key(payload: str, public_key: bytes) -> dict:
    """Check the signature against a key you bring, not one embedded in the blob."""
    return verify(payload, public_key)


# --------------------------------------------------------------------------- document QR
def document_payload(doc: dict, seed: bytes, at: str = "") -> tuple[str, str]:
    """A QR for one fiscal document: doc_id, pih, key id, signature over `doc_id|pih`.

    Tag 1 carries the document id here (a fiscal doc's own id) rather than a ledger head; tag 2
    carries its `pih` instead of a count. The layout is the same TLV so one scanner reads both, and
    the signature says which of the two it is looking at only through the tag meaning — which is why
    the payload also names its kind in `at` and the verifier is told which shape to expect.
    """
    import base64
    import gama_receipt as R
    doc_id = str(doc.get("doc_id") or "")
    pih = str(doc.get("pih") or "")
    if len(doc_id) != 64 or len(pih) != 64:
        raise QrError("document needs 64-character doc_id and pih")
    public = R.ed25519_public_key(seed)
    signature = R.ed25519_sign(seed, document_signed_bytes(doc_id, pih))
    fields = [_tlv(1, doc_id.encode()), _tlv(2, pih.encode()),
              _tlv(3, __import__("hashlib").sha256(public).hexdigest()[:16].encode()),
              _tlv(4, base64.b64encode(signature).decode().encode())]
    if at:
        fields.append(_tlv(5, at.encode()))
    for tag, key in ((6, "total"), (7, "currency")):
        if doc.get(key):
            fields.append(_tlv(tag, str(doc[key]).encode()))
    return base64.b64encode(b"".join(fields)).decode(), base64.b64encode(public).decode()


def document_signed_bytes(doc_id: str, pih: str) -> bytes:
    return ("doc|%s|%s" % (doc_id, pih)).encode()


def verify_document(payload: str, public_key: bytes | None = None) -> dict:
    """Check a document QR: shape always, signature when a key is given (same honesty as `scan`)."""
    import base64
    import gama_receipt as R
    try:
        fields = decode(payload)
    except QrError as exc:
        return {"ok": False, "problems": [str(exc)], "signature_checked": False}
    problems = []
    doc_id, pih = fields.get("head", ""), fields.get("count", "")
    for name, value in (("doc_id", doc_id), ("pih", pih)):
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            problems.append("%s is not a sha256 hex digest" % name)
    result = {"ok": not problems, "problems": problems, "doc_id": doc_id, "pih": pih,
              "key_id": fields.get("key_id"), "at": fields.get("at"),
              "total": fields.get("total"), "currency": fields.get("currency"),
              "signature_checked": False, "kind": "document"}
    if public_key is not None and not problems:
        ok = R.ed25519_verify(public_key, base64.b64decode(fields["sig"]),
                              document_signed_bytes(doc_id, pih))
        result["signature_ok"] = ok
        result["signature_checked"] = True
        if not ok:
            result["ok"] = False
            result["problems"].append("signature does not verify with the given key")
    return result
