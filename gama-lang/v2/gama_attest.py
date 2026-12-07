"""Attestations for model output: what a record can prove about where it came from.

A record may carry a provider attestation -- a claim about the model, prompt and
response, signed by the provider's Ed25519 key. This module defines the claim
format, verifies the signature, and grades a record into exactly one level:

    provider-signed          a provider signature over the claim verifies and the
                             claim is consistent with the record;
    replayed-from-weights    no provider signature, but model_id, weights_sha256,
                             seed and sampler are present, so the record *could* be
                             re-run on the same weights. This is a possibility, not
                             proof that anyone re-ran it;
    unattested               anything else.

Zero dependencies: the Ed25519 arithmetic comes from `gama_receipt`.

Record shape (fields irrelevant to the level are ignored)::

    {
      "model_id": "...",
      "prompt": "...",                  # optional, bound when present
      "response": "...",                # bound by response_sha256
      "attestation": {
        "scheme": "ed25519-provider",
        "claim": {"scheme", "model_id", "prompt_sha256",
                  "response_sha256", "nonce", "issued_at"},
        "signature": "<base64 Ed25519 signature over canonical_claim(claim)>",
        "public_key": "<base64 raw 32-byte public key>"
      },
      "weights_sha256": "...", "seed": "...", "sampler": "..."   # replay metadata
    }

`attestation` may also be a list (`attestations`), and the claim fields may sit at
the top level of the record when the attestation itself omits a nested claim.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re

from gama_receipt import ed25519_verify

CLAIM_FIELDS = ("scheme", "model_id", "prompt_sha256", "response_sha256", "nonce", "issued_at")

PROVIDER_SIGNED = "provider-signed"
REPLAYED_FROM_WEIGHTS = "replayed-from-weights"
UNATTESTED = "unattested"

PROVIDER_SCHEME = "ed25519-provider"
REPLAY_FIELDS = ("model_id", "weights_sha256", "seed", "sampler")

_NONCE_RE = re.compile(r"^[0-9a-fA-F]{32,}$")


# --------------------------------------------------------------------------- claim

def canonical_claim(claim) -> bytes:
    """The bytes a provider signs: the six claim fields, sorted keys, no whitespace.

    Raises ValueError when `claim` is not an object or is missing a field, so a
    half-built claim can never be signed or verified by accident.
    """
    if not isinstance(claim, dict):
        raise ValueError("a claim must be a JSON object")
    missing = [name for name in CLAIM_FIELDS if name not in claim]
    if missing:
        raise ValueError("claim is missing field(s): " + ", ".join(missing))
    body = {name: claim[name] for name in CLAIM_FIELDS}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return text.encode("utf-8")


def verify_provider_signature(claim, signature_b64, public_key_b64) -> bool:
    """True only when `signature_b64` is a valid Ed25519 signature of `canonical_claim(claim)`."""
    try:
        signature = base64.b64decode(_text(signature_b64), validate=False)
        public_key = base64.b64decode(_text(public_key_b64), validate=False)
        message = canonical_claim(claim)
    except Exception:
        return False
    if len(signature) != 64 or len(public_key) != 32:
        return False
    return ed25519_verify(public_key, signature, message)


# --------------------------------------------------------------------------- grading

def level(record) -> str:
    """Grade a record: one of 'provider-signed', 'replayed-from-weights', 'unattested'."""
    return _evaluate(record)[0]


def check(record) -> dict:
    """Full verdict for a record: {"level", "ok", "problems"}. Never raises."""
    try:
        graded, problems = _evaluate(record)
    except Exception as exc:  # defensive: malformed input must never escape
        return {"level": UNATTESTED, "ok": False,
                "problems": ["could not evaluate record: %s" % exc]}
    return {"level": graded, "ok": graded != UNATTESTED and not problems,
            "problems": problems}


def _evaluate(record):
    if not isinstance(record, dict):
        return UNATTESTED, ["record is not a JSON object"]

    problems = []
    top = _top_claim(record)
    saw_provider = False

    for attestation in _attestations(record):
        if attestation.get("scheme") != PROVIDER_SCHEME:
            continue
        saw_provider = True
        claim = attestation.get("claim") if isinstance(attestation.get("claim"), dict) else attestation
        if not any(k in claim for k in CLAIM_FIELDS):
            claim = top
        if claim is None:
            problems.append("provider attestation has no claim")
            continue
        claim_problems = _claim_problems(claim, record)
        if claim_problems:
            problems.extend(claim_problems)
            continue
        signature = attestation.get("signature")
        public_key = attestation.get("public_key")
        if not signature or not public_key:
            problems.append("provider attestation has no signature or public_key")
            continue
        if not verify_provider_signature(claim, signature, public_key):
            problems.append("provider signature does not verify")
            continue
        return PROVIDER_SIGNED, []

    # A provider claim that is present but broken is a hard failure: do not let a
    # bad signature be laundered into the weaker (but still flattering) replay level.
    if saw_provider:
        return UNATTESTED, _dedupe(problems)

    if has_replay_metadata(record):
        return REPLAYED_FROM_WEIGHTS, []

    if not problems:
        problems.append(
            "no provider attestation and no replay metadata (%s)"
            % ", ".join(REPLAY_FIELDS)
        )
    return UNATTESTED, _dedupe(problems)


def _claim_problems(claim, record):
    """Everything wrong with a claim *relative to the record it is attached to*."""
    if not isinstance(claim, dict):
        return ["claim is not a JSON object"]
    missing = [name for name in CLAIM_FIELDS if name not in claim]
    if missing:
        return ["claim is missing field(s): " + ", ".join(missing)]

    problems = []
    if not _valid_nonce(claim["nonce"]):
        problems.append("nonce must be at least 32 hex characters")
    if "response" not in record:
        problems.append("record has no response to bind the attestation to")
    elif claim["response_sha256"] != sha256_hex(record["response"]):
        problems.append("response_sha256 does not match sha256(response)")
    if "prompt" in record and claim["prompt_sha256"] != sha256_hex(record["prompt"]):
        problems.append("prompt_sha256 does not match sha256(prompt)")
    if "model_id" in record and claim["model_id"] != record["model_id"]:
        problems.append("claim model_id disagrees with the record")
    return problems


# --------------------------------------------------------------------------- helpers

def sha256_hex(value) -> str:
    """SHA-256 of a value: text as UTF-8, bytes as-is, anything else as canonical JSON."""
    if isinstance(value, bytes):
        data = value
    elif isinstance(value, str):
        data = value.encode("utf-8")
    else:
        data = json.dumps(value, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def has_replay_metadata(record) -> bool:
    """True when every field needed to re-run the sample is present and non-empty."""
    if not isinstance(record, dict):
        return False
    return all(record.get(name) not in (None, "") for name in REPLAY_FIELDS)


def _attestations(record):
    found = []
    for key in ("attestation", "attestations"):
        value = record.get(key)
        if isinstance(value, dict):
            found.append(value)
        elif isinstance(value, list):
            found.extend(item for item in value if isinstance(item, dict))
    if record.get("scheme") == PROVIDER_SCHEME and (
            "signature" in record or "public_key" in record):
        flat = dict(record)
        if not isinstance(flat.get("claim"), dict) and _top_claim(record) is not None:
            flat["claim"] = _top_claim(record)
        found.append(flat)
    return found


def _top_claim(record):
    """Claim fields carried directly on the record, or None when none are present."""
    present = [name for name in CLAIM_FIELDS if name in record]
    if not present:
        return None
    return {name: record.get(name) for name in CLAIM_FIELDS}


def _valid_nonce(value) -> bool:
    return isinstance(value, str) and _NONCE_RE.match(value) is not None


def _text(value) -> str:
    return value.decode("ascii") if isinstance(value, bytes) else value


def _dedupe(items):
    seen, out = set(), []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out
