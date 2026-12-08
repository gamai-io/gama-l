"""Signed authority with a scope, and the rule that a delegation may never widen it.

A receipt says what happened; a delegation says who was allowed to cause it. The record is signed by
the grantor and carries a scope: a maximum amount in a named currency, a list of tools, and an
expiry. A child delegation is accepted only if its scope is a subset of its parent's — the failure
mode this guards against is the quiet escalation "max 500" becoming "max 5000" one level down.

The shape is modelled on the Russian МЧД (machine-readable power of attorney) and, closer to home, on
what our own `gama-mandate` does for a single payment: authority is data, signed, with a scope, and a
verifier enforces the scope rather than trusting the bearer.
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import json
from decimal import Decimal

SCHEME = "gama-l.authority/1"
CLAIM_FIELDS = ("v", "scheme", "subject", "scope", "issued_at")
SCOPE_FIELDS = ("max_amount", "currency", "tools", "expires_at")


class AuthorityError(ValueError):
    pass


def _canon(value) -> str:
    """One scheme for new code: `gama-l.jcs1`, so a delegation and a document sort keys the same way.

    (The receipt envelope keeps its own pinned canonicaliser, because changing it would change the
    hash of every receipt already written. New formats use `gama_canon`.)
    """
    import gama_canon
    return gama_canon.canonical(value)


def claim_bytes(claim: dict) -> bytes:
    missing = [name for name in CLAIM_FIELDS if name not in claim]
    if missing:
        raise AuthorityError("claim is missing %s" % ", ".join(missing))
    body = {name: claim[name] for name in CLAIM_FIELDS}
    return (SCHEME + "\n" + _canon(body)).encode("utf-8")


def _check_scope(scope) -> dict:
    if not isinstance(scope, dict):
        raise AuthorityError("scope must be an object")
    missing = [name for name in SCOPE_FIELDS if name not in scope]
    if missing:
        raise AuthorityError("scope is missing %s" % ", ".join(missing))
    try:
        amount = Decimal(str(scope["max_amount"]))
    except Exception:
        raise AuthorityError("max_amount is not a number") from None
    if amount < 0:
        raise AuthorityError("max_amount must not be negative")
    if not isinstance(scope["currency"], str) or not scope["currency"]:
        raise AuthorityError("currency must be a string")
    tools = scope["tools"]
    if not isinstance(tools, list) or not all(isinstance(t, str) for t in tools):
        raise AuthorityError("tools must be a list of strings")
    try:
        datetime.date.fromisoformat(str(scope["expires_at"])[:10])
    except ValueError:
        raise AuthorityError("expires_at must be an ISO date") from None
    return {"max_amount": str(amount), "currency": scope["currency"].upper(),
            "tools": sorted(set(tools)), "expires_at": str(scope["expires_at"])[:10]}


def create(seed: bytes, subject: str, scope: dict, at: str | None = None) -> dict:
    """Sign a delegation. The key id is derived from the public key, not chosen."""
    import gama_receipt as R
    if not isinstance(subject, str) or not subject:
        raise AuthorityError("subject must be a non-empty string")
    claim = {"v": 1, "scheme": SCHEME, "subject": subject,
             "scope": _check_scope(scope),
             "issued_at": at or datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    public = R.ed25519_public_key(seed)
    signature = R.ed25519_sign(seed, claim_bytes(claim))
    return dict(claim, key_id=hashlib.sha256(public).hexdigest()[:16],
                public_key=base64.b64encode(public).decode(),
                sig=base64.b64encode(signature).decode())


def verify(record: dict, public_key: bytes | None = None, now: str | None = None,
           revocations: list | None = None) -> dict:
    """Check the signature, the scope's shape, the expiry, and optionally who signed it."""
    import gama_receipt as R
    problems = []
    try:
        claim = {name: record[name] for name in CLAIM_FIELDS}
        scope = _check_scope(claim["scope"])
    except (KeyError, AuthorityError) as exc:
        return {"ok": False, "problems": [str(exc)]}
    try:
        ok = R.ed25519_verify(base64.b64decode(record.get("public_key") or ""),
                              base64.b64decode(record.get("sig") or ""),
                              claim_bytes(claim))
    except Exception:
        ok = False
    if not ok:
        problems.append("bad_signature")
    if public_key is not None:
        try:
            if base64.b64decode(record.get("public_key") or "") != public_key:
                problems.append("wrong_signer")
        except Exception:
            problems.append("wrong_signer")
    derived = hashlib.sha256(base64.b64decode(record.get("public_key") or b"")).hexdigest()[:16] \
        if record.get("public_key") else ""
    if record.get("key_id") and record.get("key_id") != derived:
        problems.append("key_id_mismatch")
    today = (now or datetime.date.today().isoformat())[:10]
    if scope["expires_at"] < today:
        problems.append("expired")
    if revocations:
        hit = is_revoked(record, revocations)
        if hit is not None:
            problems.append("revoked")
    return {"ok": not problems, "problems": problems, "subject": claim["subject"],
            "scope": scope, "key_id": record.get("key_id")}


def narrows(child: dict, parent: dict) -> dict:
    """True when every dimension of `child` is inside `parent` (never widening)."""
    problems = []
    try:
        c = _check_scope(child.get("scope") if "scope" in child else child)
        p = _check_scope(parent.get("scope") if "scope" in parent else parent)
    except AuthorityError as exc:
        return {"ok": False, "problems": [str(exc)]}
    if c["currency"] != p["currency"]:
        problems.append("currency_changed")
        if Decimal(c["max_amount"]) != 0:
            problems.append("currency_mismatch_with_amount")
    elif Decimal(c["max_amount"]) > Decimal(p["max_amount"]):
        problems.append("amount_widened")
    extra_tools = sorted(set(c["tools"]) - set(p["tools"]))
    if extra_tools:
        problems.append("tools_widened: " + ",".join(extra_tools))
    if c["expires_at"] > p["expires_at"]:
        problems.append("expiry_extended")
    return {"ok": not problems, "problems": problems,
            "child": c, "parent": p}


def verify_chain(records: list, public_key: bytes | None = None, now: str | None = None,
                 revocations: list | None = None) -> dict:
    """Verify a delegation from a root down to `records[-1]`: every hop signed, every hop narrower.

    Checking only the last record would let a clerk present a narrow delegation while the widening
    happened in a hop nobody looked at.
    """
    problems = []
    if not records:
        return {"ok": False, "problems": ["empty_chain"]}
    for index, record in enumerate(records):
        verdict = verify(record, public_key, now, revocations)
        if not verdict["ok"]:
            problems.extend("hop_%d:%s" % (index, item) for item in verdict["problems"])
        if index:
            link = narrows(record, records[index - 1])
            problems.extend("hop_%d:%s" % (index, item) for item in link["problems"])
    return {"ok": not problems, "hop_count": len(records),
            "root": records[0].get("subject"), "leaf": records[-1].get("subject"),
            "problems": problems[:20]}


def digest_of(record: dict) -> str:
    """The digest of the signed claim itself: what a revocation or a receipt names."""
    claim = {name: record[name] for name in CLAIM_FIELDS}
    return hashlib.sha256(claim_bytes(claim)).hexdigest()


REVOCATION_SCHEME = "gama-l.revocation/1"


def revoke(seed: bytes, record: dict, reason: str = "", at: str | None = None) -> dict:
    """Sign a statement that this delegation is withdrawn, naming its claim digest.

    The revocation is a separate signed object on purpose: a delegation is immutable once issued, so
    withdrawing it must not mean editing it. Anything that verifies a delegation takes a list of
    revocations; nothing here reaches into the delegation itself.
    """
    import gama_receipt as R
    target = digest_of(record)
    claim = {"scheme": REVOCATION_SCHEME, "target": target,
             "subject": record.get("subject"), "reason": str(reason or ""),
             "at": at or datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    public = R.ed25519_public_key(seed)
    body = (REVOCATION_SCHEME + "\n" + _canon(claim)).encode("utf-8")
    return dict(claim, key_id=hashlib.sha256(public).hexdigest()[:16],
                public_key=base64.b64encode(public).decode(),
                sig=base64.b64encode(R.ed25519_sign(seed, body)).decode())


def verify_revocation(record: dict, public_key: bytes | None = None) -> dict:
    import gama_receipt as R
    problems = []
    claim = {key: record.get(key) for key in ("scheme", "target", "subject", "reason", "at")}
    if claim["scheme"] != REVOCATION_SCHEME:
        problems.append("not_a_revocation")
    try:
        ok = R.ed25519_verify(base64.b64decode(record.get("public_key") or ""),
                              base64.b64decode(record.get("sig") or ""),
                              (REVOCATION_SCHEME + "\n" + _canon(claim)).encode("utf-8"))
    except Exception:
        ok = False
    if not ok:
        problems.append("bad_signature")
    if public_key is not None:
        try:
            if base64.b64decode(record.get("public_key") or "") != public_key:
                problems.append("wrong_signer")
        except Exception:
            problems.append("wrong_signer")
    return {"ok": not problems, "problems": problems, "target": claim["target"],
            "at": claim["at"]}


def load_revocations(text: str) -> list:
    """Accept a JSON array, a single object, or JSONL — the three shapes people actually store."""
    import json
    stripped = (text or "").strip()
    if not stripped:
        return []
    try:
        data = json.loads(stripped)
    except ValueError:
        return [json.loads(line) for line in stripped.splitlines() if line.strip()]
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return [data]
    raise AuthorityError("revocations must be a list, an object, or JSONL")


def is_revoked(record: dict, revocations: list) -> dict | None:
    """Return the first revocation that names this delegation, if any."""
    target = digest_of(record)
    for item in revocations or []:
        if str(item.get("target")) == target and verify_revocation(item)["ok"]:
            return item
    return None
