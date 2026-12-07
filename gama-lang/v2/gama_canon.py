"""Canonical JSON for documents whose digest people will compare.

The rule is a named scheme, not "whatever json.dumps does today":

    gama-l.jcs1: UTF-8, object keys sorted by UTF-16 code unit order, no insignificant whitespace,
                 numbers in ECMAScript shortest round-trip form, `-0` written as `0`, no NaN or
                 Infinity, strings escaped as JSON requires.

RFC 8785 (JCS) is the closest public description; it is an Informational RFC, so a document that
depends on it must name the scheme and its version. `digest()` also domain-separates, because the
same bytes can otherwise be an invoice and a key thumbprint.
"""
from __future__ import annotations

import hashlib
import json
import math

SCHEME = "gama-l.jcs1"


class CanonError(ValueError):
    pass


def _number(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if math.isnan(value) or math.isinf(value):
        raise CanonError("NaN and Infinity are not valid JSON numbers")
    if value == 0:
        return "0"                       # -0 and 0 are the same document
    text = repr(float(value))
    if text.endswith(".0"):
        text = text[:-2]
    if "e" in text or "E" in text:
        mantissa, _, exponent = text.partition("e")
        exponent = int(exponent)
        text = "%se%s%d" % (mantissa, "+" if exponent >= 0 else "-", abs(exponent))
    return text


def canonical(value) -> str:
    """Return the canonical text of `value`; raises CanonError on things JSON cannot represent."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, (int, float)):
        return _number(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(canonical(item) for item in value) + "]"
    if isinstance(value, dict):
        items = []
        for key in sorted(value, key=lambda k: str(k).encode("utf-16-be")):
            if not isinstance(key, str):
                raise CanonError("object keys must be strings, got %r" % (key,))
            items.append(json.dumps(key, ensure_ascii=False) + ":" + canonical(value[key]))
        return "{" + ",".join(items) + "}"
    raise CanonError("cannot canonicalise %s" % type(value).__name__)


def digest(value, scheme: str = SCHEME) -> str:
    """SHA-256 over `scheme + newline + canonical(value)`, so a digest cannot be reused elsewhere."""
    return hashlib.sha256((scheme + "\n" + canonical(value)).encode("utf-8")).hexdigest()
