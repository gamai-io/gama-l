"""One call to an OpenAI-compatible endpoint, with the rules the language already enforces.

`GAMA_L_ASK_URL` must be https:// unless `GAMA_L_ASK_ALLOW_HTTP=1` (a local endpoint).
`GAMA_L_ASK_MODEL` defaults to `deepseek-chat`, `GAMA_L_ASK_KEY` is sent as a bearer token.
Nothing is retried and nothing is cached: the caller sees the error.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_MODEL = "deepseek-chat"
OPEN_OPENER = urllib.request.build_opener()


class AskError(RuntimeError):
    pass


def _post_json(url: str, body: bytes, headers: dict, timeout: int) -> dict:
    """POST and parse the first complete JSON answer.

    Some local servers keep the connection open after the body, so `read()` never returns:
    we parse what has arrived and stop at the first object that decodes.
    """
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise AskError("unsupported scheme: %s" % parts.scheme)
    conn_cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    conn = conn_cls(parts.hostname, parts.port, timeout=timeout)
    path = parts.path + (("?" + parts.query) if parts.query else "")
    buffer = b""
    try:
        conn.request("POST", path, body=body, headers=headers)
        response = conn.getresponse()
        if response.status >= 400:
            detail = response.read(400).decode("utf-8", "replace")
            raise AskError("HTTP %s from %s: %s" % (response.status, parts.netloc, detail[:200]))
        while True:
            try:
                chunk = response.read(4096)
            except socket.timeout:
                break
            if not chunk:
                break
            buffer += chunk
            try:
                return json.loads(buffer.decode())
            except ValueError:
                continue
        try:
            return json.loads(buffer.decode())
        except ValueError:
            raise AskError("no complete JSON from %s: %s" % (parts.netloc, buffer[:160]))
    finally:
        conn.close()


def endpoint() -> str:
    return (os.environ.get("GAMA_L_ASK_URL") or "").strip()


def configured() -> bool:
    return bool(endpoint())


def ask(prompt: str, url: str | None = None, model: str | None = None, timeout: int = 60) -> dict:
    target = (url or endpoint()).strip()
    if not target:
        return {"model": "mock", "prompt_hash": hashlib.sha256(prompt.encode()).hexdigest(),
                "answer": "Unavailable", "ok": False,
                "error": "no endpoint: set GAMA_L_ASK_URL (or pass --url)"}
    if not target.startswith("https://") and os.environ.get("GAMA_L_ASK_ALLOW_HTTP") != "1":
        raise AskError("endpoint must be https:// (set GAMA_L_ASK_ALLOW_HTTP=1 for a local one)")
    chosen = model or os.environ.get("GAMA_L_ASK_MODEL") or DEFAULT_MODEL
    body = json.dumps({"model": chosen, "messages": [{"role": "user", "content": prompt}]}).encode()
    headers = {"Content-Type": "application/json"}
    key = os.environ.get("GAMA_L_ASK_KEY", "")
    if key:
        headers["Authorization"] = "Bearer " + key
    payload = _post_json(target.rstrip("/") + "/v1/chat/completions", body, headers, timeout)
    try:
        answer = payload["choices"][0]["message"]["content"]
    except Exception:
        raise AskError("unexpected response shape: %s" % json.dumps(payload)[:200]) from None
    result = {"model": payload.get("model") or chosen,
              "prompt_hash": hashlib.sha256(prompt.encode()).hexdigest(),
              "answer": answer, "ok": True}
    attestation = payload.get("attestation")
    if isinstance(attestation, dict):
        result["attestation"] = attestation
    return result
