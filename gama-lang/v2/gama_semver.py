"""Semantic versions and the small constraint language the package manager accepts.

Supported: exact `1.2.3`, ranges `>=1.2.0`, `>1.2`, `<=2`, `<2.0.0`, caret `^1.2.3` (>=1.2.3 <2.0.0),
tilde `~1.2.3` (>=1.2.3 <1.3.0), wildcard `1.2.*` / `*`. Several terms combine with commas, all
must hold. Nothing here talks to the network: the registry decides what exists, this decides which
of those versions is allowed.
"""
from __future__ import annotations

import re

_VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:[-+]([0-9A-Za-z.-]+))?$")


class VersionError(ValueError):
    pass


def parse(text: str) -> tuple:
    """Return (major, minor, patch) for `1.2.3`; a missing component counts as zero."""
    raw = str(text or "").strip()
    if raw.startswith("v"):
        raw = raw[1:]
    parts = raw.split(".")
    if len(parts) > 3:
        raise VersionError("not a version: %r" % text)
    numbers = []
    for part in parts:
        if not part.isdigit():
            raise VersionError("not a version: %r" % text)
        numbers.append(int(part))
    while len(numbers) < 3:
        numbers.append(0)
    return tuple(numbers)


def format(version: tuple) -> str:
    return "%d.%d.%d" % version


def _split(constraint: str) -> list:
    return [term.strip() for term in str(constraint).split(",") if term.strip()]


def matches(version: str, constraint: str) -> bool:
    """True when `version` satisfies every term in `constraint`."""
    try:
        current = parse(version)
    except VersionError:
        return False
    for term in _split(constraint):
        if term in ("*", ""):
            continue
        if term.startswith("^"):
            base = parse(term[1:])
            if not (current >= base and current < (base[0] + 1, 0, 0)):
                return False
            continue
        if term.startswith("~"):
            base = parse(term[1:])
            if not (current >= base and current < (base[0], base[1] + 1, 0)):
                return False
            continue
        if term.endswith(".*"):
            parts = term[:-2].split(".")
            if not all(p.isdigit() for p in parts) or not parts:
                raise VersionError("bad wildcard %r" % term)
            base = tuple(int(p) for p in parts)
            if current[: len(base)] != base:
                return False
            continue
        for operator in (">=", "<=", ">", "<", "="):
            if term.startswith(operator):
                base = parse(term[len(operator):])
                if operator == ">=" and not current >= base:
                    return False
                if operator == "<=" and not current <= base:
                    return False
                if operator == ">" and not current > base:
                    return False
                if operator == "<" and not current < base:
                    return False
                if operator == "=" and not current == base:
                    return False
                break
        else:
            if current != parse(term):
                return False
    return True


def best(versions, constraint: str = "*") -> str | None:
    """The highest version that satisfies the constraint, or None."""
    allowed = []
    for version in versions:
        try:
            parsed = parse(version)
        except VersionError:
            continue
        if matches(version, constraint):
            allowed.append((parsed, version))
    if not allowed:
        return None
    return max(allowed)[1]
