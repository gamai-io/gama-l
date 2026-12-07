"""Static contracts: decide a `requires`/`ensures` clause when the intervals allow it.

The checker can only *name- and type-check* a clause. This module adds the next honest step: for
clauses that talk about numbers with known ranges, it either proves them, refutes them (a clause no
input can satisfy is a bug), or says `unknown`. `unknown` is a first-class answer and is never
reported as success — the fragment is decidable, the language is not.

    $ gama-l check fee.gm --contracts --assume n=1..10
    proven   fee requires n >= 0            n in [1,10]
    unknown  fee ensures  result <= 1000    result has no declared range

The assumptions come from the caller because they are not in the source: `n` is typed `Int`, not
`1..10`. A tool that guessed the range would be inventing the premise it then proves.
"""
from __future__ import annotations

import dataclasses
import re
from decimal import Decimal, InvalidOperation

import gamal2
import gama_static

_ASSUME = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(-?[0-9.]+)\s*\.\.\s*(-?[0-9.]+)\s*$")


class ContractError(ValueError):
    pass


def parse_assumption(text: str) -> tuple[str, "gama_static.Range"]:
    """`n=1..10` -> ("n", Range(Decimal(1), Decimal(10)))."""
    match = _ASSUME.match(text or "")
    if not match:
        raise ContractError("expected NAME=LO..HI, got %r" % (text,))
    name, low, high = match.groups()
    try:
        lo, hi = Decimal(low), Decimal(high)
    except InvalidOperation:
        raise ContractError("%r is not a number" % (text,)) from None
    if lo > hi:
        raise ContractError("%s: lower bound %s is above upper bound %s" % (name, lo, hi))
    return name, gama_static.Range(lo, hi)


def _functions(node):
    """Yield every `Fn` in the tree, without assuming a visitor exists."""
    if isinstance(node, gamal2.Fn):
        yield node
    if dataclasses.is_dataclass(node):
        for field in dataclasses.fields(node):
            yield from _functions(getattr(node, field.name, None))
    elif isinstance(node, (list, tuple)):
        for item in node:
            yield from _functions(item)


def _render(expr) -> str:
    """A clause as readable text, for the report (best effort, not a round-trip guarantee)."""
    name = getattr(expr, "name", None)
    if isinstance(name, str) and name:
        return name
    if isinstance(expr, bool):
        return "true" if expr else "false"
    if isinstance(expr, (int, float, Decimal, str)):
        return str(expr)
    left = getattr(expr, "left", None)
    right = getattr(expr, "right", None)
    if left is not None and right is not None:
        op = getattr(expr, "op", None) or getattr(expr, "operator", None) or "?"
        return "%s %s %s" % (_render(left), op, _render(right))
    operand = getattr(expr, "operand", None) or getattr(expr, "expr", None) or getattr(expr, "value", None)
    if operand is not None:
        op = getattr(expr, "op", None) or ""
        return "%s%s" % (op, _render(operand))
    inner = getattr(expr, "args", None)
    if isinstance(inner, (list, tuple)):
        return "%s(%s)" % (getattr(expr, "func", type(expr).__name__),
                           ", ".join(_render(item) for item in inner))
    return type(expr).__name__


def _describe(params: dict) -> str:
    if not params:
        return "no assumptions"
    return ", ".join("%s in [%s,%s]" % (name, value.lo, value.hi)
                     for name, value in sorted(params.items()))


def decide(expr, params: dict) -> tuple[str, str]:
    """Return (verdict, detail) for one clause node: proven / refuted / unknown."""
    try:
        value = gama_static._truth(expr, params)
    except gama_static._Unknown as exc:
        return "unknown", str(exc) or "outside the decidable fragment"
    except Exception as exc:                      # a clause we cannot even evaluate
        return "unknown", "%s: %s" % (type(exc).__name__, exc)
    if value is True:
        return "proven", _describe(params)
    if value is False:
        return "refuted", "no value of the assumed ranges satisfies this clause"
    return "unknown", "the clause is not decided by the intervals"


def check_source(source: str, assumptions: dict | None = None) -> dict:
    """Check every clause in `source` under `assumptions` (name -> Range)."""
    params = dict(assumptions or {})
    try:
        program = gamal2.parse(source)
    except Exception as exc:
        raise ContractError("cannot parse: %s" % exc) from None
    findings = []
    for fn in _functions(program):
        for kind in ("requires", "ensures"):
            for expr in getattr(fn, kind, None) or []:
                verdict, detail = decide(expr, params)
                findings.append({"function": fn.name, "kind": kind,
                                 "clause": _render(expr), "verdict": verdict,
                                 "detail": detail})
    refuted = [f for f in findings if f["verdict"] == "refuted"]
    return {"ok": not refuted, "functions": len({f["function"] for f in findings}),
            "clauses": len(findings), "proven": sum(1 for f in findings if f["verdict"] == "proven"),
            "refuted": len(refuted), "unknown": sum(1 for f in findings if f["verdict"] == "unknown"),
            "assumptions": _describe(params), "findings": findings}
