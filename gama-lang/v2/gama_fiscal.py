"""A fiscal document profile: named fields, a chained document id, and a verifier.

Every e-invoicing regime that signs documents does the same three things, in its own spelling:
a fixed set of fields, a digest over a *canonical* form, and a link to the previous document
(CFDI's `uuid`, NF-e's 44-digit key, ZATCA's PIH, Egypt's `uuid = hash(canonical + previous uuid)`).
The names and the transport differ; the shape does not.

This module implements the shape once, with the scheme named inside the digest:

    pih      the previous document's `doc_id`, or 64 zeros for the first document
    doc_id   sha256("<profile>\\n" + canonical(doc with pih))

so changing one field, moving a document in the chain, or dropping one from the middle is visible
to `verify_chain` as `doc_id_mismatch`, `broken_chain`, `doc_id_reused` or `number_reused`.

It is deliberately *not* a claim of compliance with any of those regimes. A real CFDI, NF-e or ZATCA
document carries a signature made by a registered provider, a specific XML schema and a certificate
chain this module does not have. What it gives is the part that is ours to get right, and the part a
test can hold still.
"""
from __future__ import annotations

import hashlib

import gama_canon

PROFILE = "gama-l.invoice/1"
GENESIS = "0" * 64
REQUIRED = ("number", "issued_at", "currency", "total")


class FiscalError(ValueError):
    pass


def _require(doc: dict) -> None:
    if not isinstance(doc, dict):
        raise FiscalError("a document must be a JSON object")
    missing = [name for name in REQUIRED if name not in doc]
    if "pih" not in doc:
        missing.append("pih")
    if missing:
        raise FiscalError("document is missing %s" % ", ".join(missing))


def pih_of(doc: dict) -> str:
    value = str(doc.get("pih") or "")
    if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
        raise FiscalError("pih must be 64 lowercase hex characters, got %r" % (value,))
    return value


def digest(doc: dict, profile: str = PROFILE) -> str:
    """The document digest under a named profile; `pih` must already be in the document.

    `doc_id` itself is excluded, so a sealed document re-hashes to the same value it carries.
    """
    pih_of(doc)
    body = {key: value for key, value in doc.items() if key != "doc_id"}
    return gama_canon.digest(body, profile)


def doc_id(doc: dict, prev: str = GENESIS, profile: str = PROFILE) -> str:
    """The id of `doc` at position `prev`.

    There is exactly one rule: the id is `digest()` of the document with `pih` set to `prev`. A
    document that already names a different `pih` is refused rather than silently re-positioned —
    two ways to compute the same id is how a chain ends up with two truths.
    """
    if prev != GENESIS and (len(prev) != 64 or any(ch not in "0123456789abcdef" for ch in prev)):
        raise FiscalError("prev must be %s or a 64-character hex digest" % GENESIS)
    declared = doc.get("pih")
    if declared is not None and str(declared) != prev:
        raise FiscalError("document names pih %s but is being placed after %s" % (declared, prev))
    body = {key: value for key, value in doc.items() if key != "doc_id"}
    body["pih"] = prev
    return digest(body, profile)


def chain(docs: list, profile: str = PROFILE) -> list:
    """Assign `pih` and `doc_id` to a list of documents in order; returns new dicts."""
    out = []
    prev = GENESIS
    for index, doc in enumerate(docs, 1):
        if not isinstance(doc, dict):
            raise FiscalError("document %d is not an object" % index)
        body = {key: value for key, value in doc.items() if key not in ("doc_id", "pih")}
        body["pih"] = prev
        _require(body)
        body["doc_id"] = digest(body, profile)
        prev = body["doc_id"]
        out.append(body)
    return out


def verify_chain(docs: list, profile: str = PROFILE) -> dict:
    """Check numbering, links and reuse. `problems` is a list of {index, error}."""
    problems = []
    seen_ids = {}
    seen_numbers = {}
    prev = GENESIS
    for index, doc in enumerate(docs, 1):
        if not isinstance(doc, dict):
            problems.append({"index": index, "error": "not_an_object"})
            continue
        try:
            _require(doc)
            declared_pih = pih_of(doc)
        except FiscalError as exc:
            problems.append({"index": index, "error": "invalid", "detail": str(exc)})
            continue
        if declared_pih != prev:
            problems.append({"index": index, "error": "broken_chain",
                             "expected": prev, "got": declared_pih})
        expected = digest(doc, profile)
        stored = str(doc.get("doc_id") or "")
        if not stored:
            problems.append({"index": index, "error": "missing_doc_id"})
        elif stored != expected:
            problems.append({"index": index, "error": "doc_id_mismatch"})
        if stored in seen_ids:
            problems.append({"index": index, "error": "doc_id_reused",
                             "first_seen": seen_ids[stored]})
        seen_ids.setdefault(stored, index)
        number = str(doc.get("number"))
        if number in seen_numbers:
            problems.append({"index": index, "error": "number_reused",
                             "first_seen": seen_numbers[number]})
        seen_numbers.setdefault(number, index)
        prev = stored or expected
    return {"ok": not problems, "documents": len(docs), "head": prev,
            "profile": profile, "problems": problems[:20], "problem_count": len(problems)}
