"""Structured inference: ask a model for JSON that matches a declared shape, once, with one retry.

This is the first experiment of the general-purpose track. The point is not "call an LLM" — every
language can do that — it is that the *shape* is declared in the program and the runtime refuses a
value that does not match it, instead of handing back a string the program then hopes about.
"""
from __future__ import annotations

import json
import os

import gama_ask

TYPES = {
    "text": str,
    "number": (int, float),
    "bool": bool,
    "list": list,
    "record": dict,
}


class ShapeError(ValueError):
    pass


def _check(value, schema: dict, path: str = "") -> None:
    if not isinstance(value, dict):
        raise ShapeError("%sexpected an object, got %s" % (path, type(value).__name__))
    missing = [k for k in schema if k not in value]
    if missing:
        raise ShapeError("%smissing keys: %s" % (path or "", ", ".join(missing)))
    for key, kind in schema.items():
        want = TYPES.get(str(kind).lower())
        if want is None:
            raise ShapeError("%sunknown type %r for %r" % (path, kind, key))
        if kind.lower() == "number" and isinstance(value[key], bool):
            raise ShapeError("%s%r must be a number, got a bool" % (path, key))
        got = value[key]
        if kind.lower() == "number" and isinstance(got, str):
            # Models often return numbers as strings; accept a string that parses, and let the
            # caller convert. A string that does not parse is still a shape error.
            try:
                float(got.replace(",", ""))
            except ValueError:
                raise ShapeError("%s%r must be number, got %r" % (path, key, got[:40])) from None
            continue
        if not isinstance(got, want):
            raise ShapeError("%s%r must be %s, got %s" % (path, key, kind, type(got).__name__))
        if kind.lower() == "record" and isinstance(value[key], dict):
            pass  # nested shapes are checked by the caller's schema when it declares them


def _prompt(prompt: str, schema: dict) -> str:
    fields = ", ".join("%s: %s" % (k, v) for k, v in schema.items())
    return ("Answer with one JSON object and nothing else. Required fields and types: %s.\n"
            "No prose, no markdown fences.\n\n%s" % (fields, prompt))


def ask_structured(prompt: str, schema: dict, model: str | None = None,
                   attempts: int = 2, timeout: int = 60, call=None) -> dict:
    """Return a dict matching `schema`, or raise ShapeError with what was wrong."""
    last = None
    for attempt in range(1, max(1, attempts) + 1):
        full = _prompt(prompt, schema)
        result = (call(full) if call is not None
                  else gama_ask.ask(full, model=model, timeout=timeout))
        if isinstance(result, dict) and not result.get("ok"):
            raise ShapeError(result.get("error") or "no answer")
        text = (result.get("answer") if isinstance(result, dict) else result or "").strip()
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        try:
            value = json.loads(text)
        except ValueError as exc:
            last = "not JSON: %s" % exc
            continue
        try:
            _check(value, schema)
        except ShapeError as exc:
            last = str(exc)
            continue
        return value
    raise ShapeError("after %d attempt(s): %s" % (attempts, last))
