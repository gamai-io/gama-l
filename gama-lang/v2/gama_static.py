"""Solver-free static contracts for the decidable interval fragment.

This module proves or refutes simple ``requires`` / ``ensures`` clauses over
numeric literals and parameters with declared ranges.  It deliberately does
not attempt general theorem proving: every expression is evaluated to an
interval (or to a three-valued boolean) and a comparison is decided only when
the intervals make the answer unambiguous.

Usage::

    from gama_static import Range, analyze, prove_contract

    analyze("x > 0", {"x": Range(1, 10)})        # (True, "...")
    prove_contract(["x > 0"], {"x": Range(-5, 0)})

The expression parser is the existing :mod:`gamal2` lexer/parser; only
``Literal``, ``Var``, ``Unary`` and ``Binary`` nodes are interpreted.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

import gamal2


# ---------------------------------------------------------------------------
# Range
# ---------------------------------------------------------------------------


def _dec(value):
    """Return ``Decimal`` for numeric input, else ``None``."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        try:
            return Decimal(str(value))
        except InvalidOperation:  # pragma: no cover - defensive
            return None
    return None


def _num(value: Decimal | None):
    """Render a bound as ``int`` when integral, else ``Decimal``."""
    if value is None:
        return None
    if value == value.to_integral_value():
        return int(value)
    return value


class Range:
    """Closed interval ``[lo, hi]``; ``None`` means unbounded on that side."""

    __slots__ = ("lo", "hi")

    def __init__(self, lo=None, hi=None):
        lo_d, hi_d = _dec(lo), _dec(hi)
        if lo is not None and lo_d is None:
            raise TypeError(f"Range bound must be numeric, got {lo!r}")
        if hi is not None and hi_d is None:
            raise TypeError(f"Range bound must be numeric, got {hi!r}")
        if lo_d is not None and hi_d is not None and lo_d > hi_d:
            raise ValueError(f"empty range [{lo}, {hi}]")
        self.lo = lo_d
        self.hi = hi_d

    # -- introspection ------------------------------------------------------
    def __repr__(self):
        return f"Range({_num(self.lo)!r}, {_num(self.hi)!r})"

    def __eq__(self, other):
        return (
            isinstance(other, Range)
            and self.lo == other.lo
            and self.hi == other.hi
        )

    def __hash__(self):
        return hash((self.lo, self.hi))

    def is_zero(self):
        return self.lo == 0 and self.hi == 0

    def contains_zero(self):
        lower = self.lo is None or self.lo <= 0
        upper = self.hi is None or self.hi >= 0
        return lower and upper

    def nonneg(self):
        return self.lo is not None and self.lo >= 0

    def nonpos(self):
        return self.hi is not None and self.hi <= 0

    # -- arithmetic ---------------------------------------------------------
    def add(self, other):
        lo = None if self.lo is None or other.lo is None else self.lo + other.lo
        hi = None if self.hi is None or other.hi is None else self.hi + other.hi
        return Range(lo, hi)

    def sub(self, other):
        lo = None if self.lo is None or other.hi is None else self.lo - other.hi
        hi = None if self.hi is None or other.lo is None else self.hi - other.lo
        return Range(lo, hi)

    def neg(self):
        return Range(None if self.hi is None else -self.hi,
                     None if self.lo is None else -self.lo)

    def mul(self, other):
        if self.is_zero() or other.is_zero():
            return Range(0, 0)
        a, b = self, other
        if a.nonneg() and b.nonneg():
            lo = None if a.lo is None or b.lo is None else a.lo * b.lo
            hi = None if a.hi is None or b.hi is None else a.hi * b.hi
            return Range(lo, hi)
        if a.nonpos() and b.nonpos():
            lo = None if a.hi is None or b.hi is None else a.hi * b.hi
            hi = None if a.lo is None or b.lo is None else a.lo * b.lo
            return Range(lo, hi)
        if a.nonneg() and b.nonpos():
            lo = None if a.hi is None or b.lo is None else a.hi * b.lo
            hi = None if a.lo is None or b.hi is None else a.lo * b.hi
            return Range(lo, hi)
        if a.nonpos() and b.nonneg():
            lo = None if a.lo is None or b.hi is None else a.lo * b.hi
            hi = None if a.hi is None or b.lo is None else a.hi * b.lo
            return Range(lo, hi)
        # Straddles zero: only bounded endpoints give a finite hull.
        if None in (a.lo, a.hi, b.lo, b.hi):
            return Range(None, None)
        products = [x * y for x in (a.lo, a.hi) for y in (b.lo, b.hi)]
        return Range(min(products), max(products))

    def div(self, other):
        """Interval division; raises ``ZeroDivisionError`` if 0 is possible."""
        if other.contains_zero():
            raise ZeroDivisionError("divisor may be zero")
        if other.lo is not None and other.hi is not None:
            if self.lo is not None and self.hi is not None:
                quotients = [x / y for x in (self.lo, self.hi)
                             for y in (other.lo, other.hi)]
                return Range(min(quotients), max(quotients))
        # Reciprocal of a sign-definite divisor.
        if other.lo is not None and other.lo > 0:
            rec_lo = Decimal(0) if other.hi is None else Decimal(1) / other.hi
            rec_hi = Decimal(1) / other.lo
        else:  # other.hi is not None and other.hi < 0
            rec_lo = Decimal(1) / other.hi
            rec_hi = Decimal(0) if other.lo is None else Decimal(1) / other.lo
        return self.mul(Range(rec_lo, rec_hi))

    # -- comparisons (True / False / None) ---------------------------------
    def lt(self, other):
        if self.hi is not None and other.lo is not None and self.hi < other.lo:
            return True
        if self.lo is not None and other.hi is not None and self.lo >= other.hi:
            return False
        return None

    def le(self, other):
        if self.hi is not None and other.lo is not None and self.hi <= other.lo:
            return True
        if self.lo is not None and other.hi is not None and self.lo > other.hi:
            return False
        return None

    def gt(self, other):
        return other.lt(self)

    def ge(self, other):
        return other.le(self)

    def eq(self, other):
        if self.lo is not None and self.hi is not None and self.lo == self.hi:
            if other.lo is not None and other.hi is not None:
                if self.lo == other.hi == other.lo:
                    return True
        if (self.hi is not None and other.lo is not None and self.hi < other.lo) or (
            other.hi is not None and self.lo is not None and other.hi < self.lo
        ):
            return False
        return None


# ---------------------------------------------------------------------------
# AST evaluation
# ---------------------------------------------------------------------------


class _Unknown(Exception):
    """Raised when a subexpression is outside the decidable fragment."""


def _expr_from_text(expr_text: str):
    text = expr_text.strip()
    for prefix in ("requires", "ensures"):
        if text == prefix or text.startswith(prefix + " "):
            text = text[len(prefix):].strip()
            break
    stmts = gamal2.parse(text)
    if len(stmts) != 1:
        raise _Unknown("expected a single expression")
    stmt = stmts[0]
    expr = getattr(stmt, "expr", None)
    if expr is None or type(stmt).__name__ != "ExprStmt":
        raise _Unknown("not a standalone expression")
    return expr


def _literal_range(value):
    if isinstance(value, bool) or value is None:
        raise _Unknown("non-numeric literal")
    dec = _dec(value)
    if dec is None:
        raise _Unknown("non-numeric literal")
    return Range(dec, dec)


def _interval(node, params):
    """Evaluate ``node`` to a :class:`Range` or raise :class:`_Unknown`."""
    name = type(node).__name__
    if name == "Literal":
        return _literal_range(node.value)
    if name == "Var":
        rng = params.get(node.name)
        if not isinstance(rng, Range):
            raise _Unknown(f"unknown variable {node.name!r}")
        return rng
    if name == "Unary":
        if node.op == "-":
            return _interval(node.right, params).neg()
        if node.op == "+":
            return _interval(node.right, params)
        raise _Unknown(f"unsupported unary {node.op!r}")
    if name == "Binary":
        left = _interval(node.left, params)
        right = _interval(node.right, params)
        if node.op == "+":
            return left.add(right)
        if node.op == "-":
            return left.sub(right)
        if node.op == "*":
            return left.mul(right)
        if node.op == "/":
            try:
                return left.div(right)
            except ZeroDivisionError:
                raise _Unknown("divisor may be zero") from None
        raise _Unknown(f"non-numeric operator {node.op!r}")
    raise _Unknown(f"unsupported expression {name}")


def _truth(node, params):
    """Evaluate ``node`` to a three-valued boolean."""
    name = type(node).__name__
    if name == "Literal":
        if isinstance(node.value, bool):
            return node.value
        raise _Unknown("non-boolean literal")
    if name == "Unary":
        if node.op == "not":
            inner = _truth(node.right, params)
            return None if inner is None else not inner
        raise _Unknown(f"unsupported unary {node.op!r}")
    if name == "Binary":
        op = node.op
        if op in ("and", "or"):
            left = _truth(node.left, params)
            right = _truth(node.right, params)
            if op == "and":
                if left is False or right is False:
                    return False
                if left is True and right is True:
                    return True
                return None
            if left is True or right is True:
                return True
            if left is False and right is False:
                return False
            return None
        if op in ("<", "<=", ">", ">=", "==", "!="):
            left = _interval(node.left, params)
            right = _interval(node.right, params)
            if op == "<":
                return left.lt(right)
            if op == "<=":
                return left.le(right)
            if op == ">":
                return left.gt(right)
            if op == ">=":
                return left.ge(right)
            if op == "==":
                return left.eq(right)
            result = left.eq(right)
            return None if result is None else not result
        raise _Unknown(f"non-boolean operator {op!r}")
    raise _Unknown(f"unsupported expression {name}")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def analyze(expr_text: str, params: dict[str, Range]) -> tuple[bool | None, str]:
    """Decide ``expr_text`` over the declared parameter ranges.

    Returns ``(True, reason)`` when the predicate always holds,
    ``(False, reason)`` when it cannot hold, and ``(None, reason)`` when the
    fragment is silent (unknown variable, division by a possibly-zero divisor,
    non-numeric or unsupported expression, parse failure).
    """
    try:
        expr = _expr_from_text(expr_text)
    except _Unknown as exc:
        return None, str(exc)
    except Exception as exc:  # gamal2.GamaError and friends
        return None, f"parse error: {exc}"
    try:
        verdict = _truth(expr, params)
    except _Unknown as exc:
        return None, str(exc)
    except Exception as exc:  # defensive: never crash a caller
        return None, f"cannot evaluate: {exc}"
    if verdict is True:
        return True, "holds for all inputs in the declared ranges"
    if verdict is False:
        return False, "cannot hold for any inputs in the declared ranges"
    return None, "ranges do not decide the clause"


def prove_contract(clauses: list[str], params: dict[str, Range]) -> dict:
    """Split ``clauses`` into proven / refuted / unknown buckets."""
    out = {"proven": [], "refuted": [], "unknown": []}
    for clause in clauses:
        verdict, _reason = analyze(clause, params)
        if verdict is True:
            out["proven"].append(clause)
        elif verdict is False:
            out["refuted"].append(clause)
        else:
            out["unknown"].append(clause)
    return out
