"""Deterministic model routing: a task kind maps to a model, everything else to a default.

The policy comes from `GAMA_L_ROUTE`, either inline JSON or a path to a JSON file:

    GAMA_L_ROUTE='{"infer": "big-model", "ask": "small-model", "default": "cheap"}'

There are no heuristics and no randomness: an unknown kind uses `default`, and no policy at all
means "leave the model to the caller". The resolved choice is recorded in the trace.
"""
from __future__ import annotations

import json
import os

ENV = "GAMA_L_ROUTE"


class RouteError(ValueError):
    pass


def load() -> dict:
    raw = (os.environ.get(ENV) or "").strip()
    if not raw:
        return {}
    if raw.startswith("{"):
        text = raw
    else:
        try:
            with open(raw, encoding="utf-8") as fh:
                text = fh.read()
        except OSError as exc:
            raise RouteError("cannot read %s: %s" % (ENV, exc)) from None
    try:
        table = json.loads(text)
    except ValueError as exc:
        raise RouteError("%s is not JSON: %s" % (ENV, exc)) from None
    if not isinstance(table, dict):
        raise RouteError("%s must be a JSON object" % ENV)
    return {str(k): str(v) for k, v in table.items() if isinstance(v, str)}


def model_for(kind: str, table: dict | None = None, explicit: str | None = None) -> str | None:
    """The model to use for `kind`: an explicit request wins, then the table, then default."""
    if explicit:
        return explicit
    table = load() if table is None else table
    if not table:
        return None
    return table.get(kind) or table.get("default")
