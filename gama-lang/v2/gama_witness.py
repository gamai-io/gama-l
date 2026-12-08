"""Publishing a ledger head to a witness, and checking what came back.

A hash chain proves that a record was not changed *and* that it still sits where it sat. It does not
prove that the chain you are shown is the whole chain: a shortened ledger has a shorter, perfectly
valid history. Accounting solved that with a dated mark kept by someone else, and every modern
transparency log does the same thing — publish the head, let the other party keep the copy.

This module is the client, not the service:

    payload(ledger, seed)      what would be sent: head, count, timestamp, key id, Ed25519 signature
    publish(url, payload, yes) POST it, but only when `yes` is true; otherwise say what would go out
    check(witness, ledger)     compare a stored witness answer with the ledger, and verify the
                               witness's own signature when it has one

Nothing here sends anything unless the caller passes `yes`, and the tests use a local stub server.
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import json
import urllib.request

import gama_receipt as R

SCHEME = "gama-l.witness/1"


class WitnessError(ValueError):
    pass


def payload(ledger_path: str, seed: bytes, at: str | None = None) -> dict:
    """The exact bytes that would leave the machine, as a dict we can print and diff."""
    records = R.load_records(ledger_path)
    if not records:
        raise WitnessError("the ledger has no receipts to publish")
    head = str(records[-1].get("sha256"))
    count = len(records)
    public = R.ed25519_public_key(seed)
    signature = R.ed25519_sign(seed, _signed_bytes(head, count))
    return {"scheme": SCHEME, "head": head, "count": count,
            "at": at or datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "key_id": hashlib.sha256(public).hexdigest()[:16],
            "public_key": base64.b64encode(public).decode(),
            "sig": base64.b64encode(signature).decode()}


def _signed_bytes(head: str, count: int) -> bytes:
    return ("%s|%d" % (head, int(count))).encode()


def publish(url: str, body: dict, yes: bool = False, timeout: int = 20) -> dict:
    """POST the payload. Without `yes` nothing leaves the machine."""
    if not yes:
        return {"ok": False, "sent": False, "would_send": body, "url": url,
                "note": "dry run: pass --yes to publish"}
    request = urllib.request.Request(url, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
            status = response.status
    except Exception as exc:
        raise WitnessError("publish failed: %s" % exc) from None
    try:
        answer = json.loads(raw) if raw.strip() else {}
    except ValueError:
        answer = {"raw": raw}
    return {"ok": 200 <= status < 300, "sent": True, "status": status, "answer": answer}


def check(witness: dict, ledger_path: str, public_key: bytes | None = None) -> dict:
    """Compare a stored witness answer with the ledger it claims to mark."""
    problems = []
    records = R.load_records(ledger_path)
    head = str(records[-1].get("sha256")) if records else "GENESIS"
    if str(witness.get("head")) != head:
        problems.append("head_mismatch")
    try:
        count = int(witness.get("count"))
    except (TypeError, ValueError):
        count = -1
        problems.append("count_is_not_a_number")
    if count != len(records):
        problems.append("count_mismatch")
    if witness.get("sig_alg") == "ed25519" or witness.get("sig"):
        try:
            ok = R.ed25519_verify(base64.b64decode(witness.get("public_key") or ""),
                                  base64.b64decode(witness.get("sig") or ""),
                                  _signed_bytes(str(witness.get("head")), int(count)))
        except Exception:
            ok = False
        if not ok:
            problems.append("bad_signature")
        if public_key is not None:
            try:
                if base64.b64decode(witness.get("public_key") or "") != public_key:
                    problems.append("wrong_signer")
            except Exception:
                problems.append("wrong_signer")
    return {"ok": not problems, "problems": problems, "head": head, "count": len(records),
            "witness_head": witness.get("head"), "witness_count": witness.get("count"),
            "at": witness.get("at")}
