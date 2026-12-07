"""Replayable model calls: record one call, replay it from a bundle, fail closed.

A bundle is JSONL, one canonical JSON object per line, with exactly the four fields the trace
needs to keep apart from the answer::

    {"kind": "ask"|"infer", "prompt_sha256": hex, "response_sha256": hex, "response": str}

The trace keeps the hashes, the bundle keeps the response. Replay returns the recorded answer
only while ``SHA256(response)`` still matches ``response_sha256``; an edited bundle is refused
instead of being replayed. The mode comes from ``GAMA_L_ASK_MODE`` (``live`` by default) so the
language can switch without a code change. Nothing here touches the network by itself.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile

import gama_ask

LIVE = "live"
REPLAY = "replay"
MODE_ENV = "GAMA_L_ASK_MODE"
KINDS = ("ask", "infer")

_HASH = re.compile(r"^[0-9a-f]{64}$")


class ReplayError(RuntimeError):
    """A call that cannot be recorded or replayed safely."""


class ReplayMiss(ReplayError, LookupError):
    """No recorded entry for this prompt and kind. Never guessed, never empty."""

    def __init__(self, prompt_sha256: str, kind: str):
        super().__init__("no recorded %s for prompt %s" % (kind, prompt_sha256[:16]))
        self.prompt_sha256 = prompt_sha256
        self.kind = kind


class ReplayIntegrityError(ReplayError):
    """A bundle entry is malformed or its response no longer matches its hash."""


# --------------------------------------------------------------------------- hashing

def canonical_json(value) -> str:
    """Deterministic JSON for hashing and for the bundle: sorted keys, no whitespace."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(value) -> str:
    """SHA256 of a string as UTF-8, of bytes as-is, of anything else as canonical JSON."""
    if isinstance(value, bytes):
        data = value
    elif isinstance(value, str):
        data = value.encode("utf-8")
    else:
        data = canonical_json(value).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def prompt_sha256(prompt: str) -> str:
    return sha256_hex(prompt)


def response_sha256(response: str) -> str:
    return sha256_hex(response)


def _checked_hash(value, field: str) -> str:
    if not isinstance(value, str) or not _HASH.match(value):
        raise ReplayIntegrityError("%s must be 64 lowercase hex characters, got %r"
                                   % (field, value if not isinstance(value, str) else value[:20]))
    return value


def _entry(value) -> dict:
    """Validate one entry and return exactly the four canonical fields."""
    if not isinstance(value, dict):
        raise ReplayIntegrityError("entry must be an object, got %s" % type(value).__name__)
    kind = value.get("kind")
    if kind not in KINDS:
        raise ReplayIntegrityError("entry kind must be one of %s, got %r" % (", ".join(KINDS), kind))
    prompt = _checked_hash(value.get("prompt_sha256"), "prompt_sha256")
    response = value.get("response")
    if not isinstance(response, str):
        raise ReplayIntegrityError("entry response must be a string, got %s"
                                   % type(response).__name__)
    stored = _checked_hash(value.get("response_sha256"), "response_sha256")
    normal = {"kind": kind, "prompt_sha256": prompt,
              "response_sha256": stored, "response": response}
    # Provenance travels beside the four required fields: a provider signature, the model that
    # answered, or the weights/seed/sampler needed to re-run it. Unknown keys are dropped.
    for extra in ("model", "model_id", "weights_sha256", "seed", "sampler",
                  "attestation", "origin"):
        if extra in value and value[extra] is not None:
            normal[extra] = value[extra]
    return normal


def _verify(entry: dict, wanted_prompt: str | None = None) -> None:
    """Refuse a bundle entry whose response, prompt or hash was edited."""
    entry = _entry(entry)
    if wanted_prompt is not None and entry["prompt_sha256"] != wanted_prompt:
        raise ReplayIntegrityError("entry prompt_sha256 does not match the requested prompt")
    if sha256_hex(entry["response"]) != entry["response_sha256"]:
        raise ReplayIntegrityError("response_sha256 does not match the stored response "
                                   "(bundle was tampered with)")


# --------------------------------------------------------------------------- store

class Store:
    """The recorded calls for one bundle. Deterministic order, last write for a key wins."""

    def __init__(self, entries=None):
        self._entries: list[dict] = []
        for value in entries or ():
            self.record(value)

    # -- reads

    def __len__(self) -> int:
        return len(self._entries)

    def __iter__(self):
        return iter(self._entries)

    @property
    def entries(self) -> list[dict]:
        return list(self._entries)

    def find(self, prompt_sha256: str, kind: str) -> dict | None:
        """The most recent entry for ``(prompt_sha256, kind)``, or None. Never invents one."""
        if kind not in KINDS:
            raise ReplayError("unknown kind %r (expected %s)" % (kind, " or ".join(KINDS)))
        if not isinstance(prompt_sha256, str):
            return None
        for entry in reversed(self._entries):
            if entry["kind"] == kind and entry["prompt_sha256"] == prompt_sha256:
                return entry
        return None

    # -- writes

    def record(self, entry: dict) -> dict:
        """Validate and store one entry; replaces the same ``(kind, prompt)`` if repeated."""
        normal = _entry(entry)
        key = (normal["kind"], normal["prompt_sha256"])
        for index, existing in enumerate(self._entries):
            if (existing["kind"], existing["prompt_sha256"]) == key:
                self._entries[index] = normal
                return normal
        self._entries.append(normal)
        return normal

    @classmethod
    def load(cls, path: str) -> "Store":
        """Read a bundle (JSONL, a JSON list, or ``{"entries": [...]}``). Bad data is refused."""
        with open(path, encoding="utf-8") as handle:
            text = handle.read().strip()
        if not text:
            return cls()
        try:
            if text.startswith("["):
                data = json.loads(text)
                if not isinstance(data, list):
                    raise ReplayIntegrityError("a JSON list bundle must be a list")
                return cls(data)
            if text.startswith("{"):
                try:
                    data = json.loads(text)
                except json.JSONDecodeError:
                    data = None
                if isinstance(data, dict):
                    entries = data.get("entries") if "entries" in data else [data]
                    if not isinstance(entries, list):
                        raise ReplayIntegrityError("bundle entries must be a list")
                    return cls(entries)
            return cls([json.loads(line) for line in text.splitlines() if line.strip()])
        except (json.JSONDecodeError, TypeError) as exc:
            raise ReplayIntegrityError("unreadable bundle %s: %s" % (path, exc)) from None

    def save(self, path: str) -> None:
        """Write the bundle atomically as canonical JSONL (sorted keys, no whitespace)."""
        directory = os.path.dirname(os.path.abspath(path)) or "."
        fd, tmp = tempfile.mkstemp(dir=directory, prefix=".replay.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                for entry in self._entries:
                    handle.write(canonical_json(entry) + "\n")
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


# --------------------------------------------------------------------------- calls

def resolve_mode(mode: str | None = None) -> str:
    """Explicit mode, else ``GAMA_L_ASK_MODE``, else ``live``; anything else is refused."""
    chosen = (mode or os.environ.get(MODE_ENV) or LIVE).strip().lower()
    if chosen not in (LIVE, REPLAY):
        raise ReplayError("unknown mode %r (expected %s or %s, via %s or the mode argument)"
                          % (chosen, LIVE, REPLAY, MODE_ENV))
    return chosen


def ask_replayable(prompt: str, model: str | None = None, store: Store | None = None,
                   mode: str | None = None) -> dict:
    """One ask, either live (and recorded) or replayed from ``store``.

    ``mode=None`` reads ``GAMA_L_ASK_MODE``. Live returns the dict from ``gama_ask.ask``
    unchanged and records it with kind ``ask`` when ``store`` is given. Replay never calls the
    model: a missing entry raises ``ReplayMiss``, an edited response raises
    ``ReplayIntegrityError``.
    """
    if not isinstance(prompt, str):
        raise ReplayError("prompt must be a string, got %s" % type(prompt).__name__)
    chosen = resolve_mode(mode)
    digest = prompt_sha256(prompt)

    if chosen == REPLAY:
        if store is None:
            raise ReplayMiss(digest, "ask")
        entry = store.find(digest, "ask")
        if entry is None:
            raise ReplayMiss(digest, "ask")
        _verify(entry, digest)
        replayed = {"model": model if model is not None else entry.get("model"),
                    "prompt_hash": digest, "answer": entry["response"],
                    "ok": True, "replayed": True}
        if isinstance(entry.get("attestation"), dict):
            replayed["attestation"] = entry["attestation"]
        return replayed

    result = gama_ask.ask(prompt, model=model)
    answer = result.get("answer")
    if result.get("ok") and isinstance(answer, str) and store is not None:
        entry = {"kind": "ask", "prompt_sha256": digest,
                 "response_sha256": response_sha256(answer), "response": answer}
        if result.get("model"):
            entry["model"] = result["model"]
        if isinstance(result.get("attestation"), dict):
            entry["attestation"] = result["attestation"]
        store.record(entry)
    return result
