"""Auditable gate decisions: a verdict that can be re-checked, not just obeyed.

The gate (`gama_decision.decision_l0`) says allow / ask / deny. That answers *what*
happened; it does not let anyone else confirm *why*, or that the same inputs and the
same rules would say the same thing again. This module turns one verdict into a
canonical record, and gives three operations over that record:

    decision_record(tool, args, verdict, policy=None, at=None) -> dict
        The nine canonical fields. No signature yet, so nothing here is proof.

    policy_hash(policy) -> str
        SHA-256 over canonical JSON (sorted keys, no whitespace). Two policies hash
        the same iff they are the same value.

    sign_record(record, seed) -> dict
        Adds an Ed25519 signature over `record_sha256` plus sig_alg, public_key, sig.
        The signature commits to the nine fields and to nothing else, so anything
        outside them (an id, a note) can change without voiding the record.

    verify_record(record, public_key=None) -> dict
        {"ok", "problems", "record_sha256"}. With a key given, the key must be the
        embedded one; otherwise the record is checked against its own key only.

    replay_decision(record, decider) -> bool
        Call `decider(tool, args)` again and compare decision / tier / rule_id, and
        the policy hash when both sides have one.

What a signed record proves: *this rule set produced this verdict for these args*.
What it does not prove: that the rule set is fair, complete, or sensibly chosen, or
that whoever holds the key was entitled to gate anything. Signature is integrity and
attribution, never correctness. A record is also not a transcript: `args` itself is
only bound by `args_sha256` (and carried outside the hash when a caller attaches it
for replay).

Zero dependencies; the Ed25519 arithmetic comes from `gama_receipt`.
"""
from __future__ import annotations

import base64
import hashlib
import json
from datetime import datetime, timezone

from gama_receipt import ed25519_public_key, ed25519_sign, ed25519_verify

SCHEMA_VERSION = 1

#: The fields that are hashed and signed. Order is presentation only.
RECORD_FIELDS = (
    "v", "tool", "args_sha256", "decision", "tier", "rule_id", "reason",
    "policy_sha256", "at",
)

SIG_ALG = "ed25519"

_SIGNED_FIELDS = ("sig_alg", "public_key", "sig", "record_sha256")


# --------------------------------------------------------------------------- hashing

def canonical_json(value) -> str:
    """Deterministic JSON: sorted keys, no whitespace, unicode kept readable."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(value) -> str:
    """SHA-256 of bytes as-is, text as UTF-8, anything else as canonical JSON."""
    if isinstance(value, bytes):
        data = value
    elif isinstance(value, str):
        data = value.encode("utf-8")
    else:
        data = canonical_json(value).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def policy_hash(policy) -> str:
    """SHA-256 over the canonical JSON of a policy; '' means 'no policy given'.

    None is accepted so a caller without a policy file never has to invent one, but
    the empty string is deliberately not a hash of anything: it cannot collide with a
    real policy, and `replay_decision` treats it as 'unknown', not as 'matches'.
    """
    if policy is None:
        return ""
    if isinstance(policy, str):
        return hashlib.sha256(policy.encode("utf-8")).hexdigest()
    return hashlib.sha256(canonical_json(policy).encode("utf-8")).hexdigest()


def record_hash(record: dict) -> str:
    """SHA-256 of the nine canonical fields; signature fields are excluded."""
    body = {name: record.get(name) for name in RECORD_FIELDS}
    return sha256_hex(canonical_json(body))


# --------------------------------------------------------------------------- record

def decision_record(tool: str, args: dict, verdict: dict, policy=None,
                    at: str | None = None) -> dict:
    """Build the canonical record for one verdict.

    `verdict` may use `decision` or `verdict` for the outcome (the gate itself and
    `gama_guard` differ), and may omit any field; a missing field becomes None rather
    than being guessed. `at` defaults to the current UTC time in ISO-8601 seconds.
    """
    if not isinstance(args, dict):
        args = {}
    if not isinstance(verdict, dict):
        raise TypeError("verdict must be a dict")
    if at is None:
        at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "v": SCHEMA_VERSION,
        "tool": str(tool),
        "args_sha256": sha256_hex(args),
        "decision": _decision_of(verdict),
        "tier": verdict.get("tier"),
        "rule_id": verdict.get("rule_id"),
        "reason": verdict.get("reason"),
        "policy_sha256": policy_hash(policy),
        "at": str(at),
    }


# --------------------------------------------------------------------------- signing

def sign_record(record: dict, seed: bytes) -> dict:
    """Return a copy of `record` with sig_alg, public_key, sig and record_sha256.

    The signature covers `record_sha256` (the hex text, as UTF-8), which in turn
    covers the nine canonical fields. Fields outside that set stay unsigned.
    """
    if len(seed) != 32:
        raise ValueError("an Ed25519 seed is 32 bytes")
    digest = record_hash(record)
    signature = ed25519_sign(seed, digest.encode("utf-8"))
    public = ed25519_public_key(seed)
    signed = dict(record)
    signed["sig_alg"] = SIG_ALG
    signed["public_key"] = base64.b64encode(public).decode("ascii")
    signed["sig"] = base64.b64encode(signature).decode("ascii")
    signed["record_sha256"] = digest
    return signed


def verify_record(record: dict, public_key=None) -> dict:
    """Check a record's hash and signature. Never raises on malformed input.

    With `public_key` (raw 32 bytes, or its base64 text) the embedded key must be the
    same one; a record signed by someone else is a problem even if it verifies under
    its own key. Without it, the record is checked against the key it carries.
    """
    if not isinstance(record, dict):
        return {"ok": False, "problems": ["record is not an object"],
                "record_sha256": ""}

    problems = []
    digest = record_hash(record)
    embedded_hash = record.get("record_sha256")
    if embedded_hash != digest:
        problems.append("record_sha256_mismatch")

    alg = record.get("sig_alg")
    key = _b64(record.get("public_key"))
    signature = _b64(record.get("sig"))
    if not record.get("sig"):
        problems.append("missing_signature")
    elif alg not in (None, SIG_ALG):
        problems.append("unsupported_sig_alg(%s)" % alg)
    elif signature is None or len(signature) != 64:
        problems.append("malformed_signature")
    elif key is None or len(key) != 32:
        problems.append("malformed_public_key")
    elif not ed25519_verify(key, signature, digest.encode("utf-8")):
        problems.append("bad_signature")

    if public_key is not None:
        expected = _as_key_bytes(public_key)
        if expected is None:
            problems.append("public_key_invalid")
        elif key is None:
            problems.append("missing_public_key")
        elif expected != key:
            problems.append("public_key_mismatch")

    return {"ok": not problems, "problems": _dedupe(problems),
            "record_sha256": digest}


# --------------------------------------------------------------------------- replay

def replay_decision(record: dict, decider) -> bool:
    """Re-run `decider(tool, args)` and compare it to what the record says.

    `args` is not part of the record; a caller replaying may attach the original
    request as `record["args"]` (unsigned). Then `args_sha256` is checked first, so an
    edited request cannot be replayed against an unchanged hash. A decider that
    raises, or answers in a different shape, is a failed replay, never a pass.
    """
    if not isinstance(record, dict) or not callable(decider):
        return False

    args = record.get("args", {})
    if "args" in record and record.get("args_sha256"):
        if sha256_hex(args) != record["args_sha256"]:
            return False
    if not isinstance(args, dict):
        return False

    try:
        fresh = decider(record.get("tool"), args)
    except Exception:
        return False
    if not isinstance(fresh, dict):
        return False

    if _norm_decision(_decision_of(fresh)) != _norm_decision(_decision_of(record)):
        return False
    if _norm(fresh.get("tier")) != _norm(record.get("tier")):
        return False
    if _norm(fresh.get("rule_id")) != _norm(record.get("rule_id")):
        return False

    if "policy_sha256" in fresh:
        fresh_policy = fresh.get("policy_sha256") or ""
    elif "policy" in fresh:
        fresh_policy = policy_hash(fresh.get("policy"))
    else:
        fresh_policy = ""
    recorded_policy = record.get("policy_sha256") or ""
    if recorded_policy and fresh_policy and recorded_policy != fresh_policy:
        return False
    return True


# --------------------------------------------------------------------------- helpers

def _decision_of(verdict: dict) -> str:
    value = verdict.get("decision")
    if value is None:
        value = verdict.get("verdict")
    return str(value).lower() if value is not None else ""


def _norm_decision(value) -> str:
    return str(value or "").strip().lower()


def _norm(value) -> str:
    # Tiers arrive as 0 / "0" / 1; compare them by text so both spellings match.
    return str(value).strip() if value is not None else ""


def _as_key_bytes(public_key):
    if public_key is None:
        return None
    if isinstance(public_key, bytes) and len(public_key) == 32:
        return public_key
    decoded = _b64(public_key)
    return decoded if decoded is not None and len(decoded) == 32 else None


def _b64(value):
    if value is None:
        return None
    try:
        text = value.decode("ascii") if isinstance(value, bytes) else str(value)
        return base64.b64decode(text, validate=True)
    except Exception:
        return None


def _dedupe(items):
    seen, out = set(), []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out
