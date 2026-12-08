"""Run any command and leave a receipt: the part an MCP server can adopt without learning the language.

An MCP server that runs tools has no record of what it ran. This wrapper gives it one without asking
it to be rewritten: the server calls `gama-l receipt wrap --tool name -- command ...`, gets JSON back,
and the ledger gains a signed record with the arguments' digest, the exit code, the output's digest and
the gate's decision.

Two rules keep it honest:

* the gate runs **before** the command — a refused call is refused, not logged and run anyway;
* the receipt names digests, never the arguments themselves, so the ledger does not become a copy of
  everything the tool saw.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent


class WrapError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message


def _digest(value) -> str:
    if isinstance(value, bytes):
        return hashlib.sha256(value).hexdigest()
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def _gate(tool: str, argv: list, user_text: str = "") -> dict:
    """The decision. A missing gate is an error unless it is switched off on purpose."""
    if os.environ.get("GAMA_L_WRAP_GATE") == "0":
        return {"decision": "allow", "tier": None, "reason": "gate disabled (GAMA_L_WRAP_GATE=0)",
                "approver": "", "assumed": False}
    if os.environ.get("GAMA_L_GUARD") == "0":
        return {"decision": "allow", "tier": None, "reason": "guard disabled (GAMA_L_GUARD=0)",
                "approver": "", "assumed": False}
    import gama_guard
    try:
        verdict = gama_guard.require(tool, {"argv": argv}, user_text)
    except gama_guard.GuardDenied as exc:
        raise WrapError("wrap_denied", str(exc)) from None
    except gama_guard.GuardUnavailable as exc:
        raise WrapError("wrap_gate_unavailable", str(exc)) from None
    return {"decision": verdict.get("decision") or "allow", "tier": verdict.get("tier"),
            "reason": verdict.get("reason") or "",
            "approver": verdict.get("approver") or "",
            "assumed": bool(verdict.get("assumed"))}


def _record(name: str, value: dict, ledger: str) -> dict:
    """Write the receipt through the interpreter, so hashing, locking and signing are not re-invented."""
    import tempfile
    program = "prove %s = %s\n" % (name, json.dumps(value, ensure_ascii=False, sort_keys=True))
    with tempfile.NamedTemporaryFile("w", suffix=".gm", delete=False) as handle:
        handle.write(program)
        path = handle.name
    try:
        done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", path],
                              capture_output=True, text=True,
                              env=dict(os.environ, GAMA_L_PROOF_LEDGER=ledger))
    finally:
        os.unlink(path)
    if done.returncode != 0:
        raise WrapError("wrap_receipt_failed", (done.stderr or done.stdout).strip()[:400])
    for line in reversed(pathlib.Path(ledger).read_text(encoding="utf-8").splitlines()):
        if line.strip():
            record = json.loads(line)
            return {"name": record.get("name"), "sha256": record.get("sha256"),
                    "id": record.get("id"), "signed": record.get("sig_alg") == "ed25519"}
    raise WrapError("wrap_receipt_missing", "the ledger has no record after the run")


def wrap(tool: str, argv: list, ledger: str, timeout: float = 60.0, user_text: str = "",
         cwd: str | None = None) -> dict:
    """Gate, run, record. Returns the exit code, the output and the receipt it wrote."""
    if not tool:
        raise WrapError("wrap_bad_tool", "a tool name is required")
    if not argv:
        raise WrapError("wrap_bad_args", "a command is required")
    verdict = _gate(tool, argv, user_text)
    started = time.time()
    try:
        done = subprocess.run(argv, capture_output=True, timeout=timeout, cwd=cwd)
        code = done.returncode
        stdout, stderr = done.stdout, done.stderr
    except FileNotFoundError:
        raise WrapError("wrap_not_found", "%r is not on PATH" % argv[0]) from None
    except subprocess.TimeoutExpired:
        code, stdout, stderr = 124, b"", b"timeout"
    duration = int((time.time() - started) * 1000)
    payload = {"tool": tool, "argv_sha256": _digest(argv), "exit": code,
               "stdout_sha256": _digest(stdout), "stderr_sha256": _digest(stderr),
               "duration_ms": duration, "decision": verdict["decision"], "tier": verdict["tier"],
               "reason": verdict["reason"], "approver": verdict["approver"],
               "assumed": verdict["assumed"]}
    name = "run_%s_%s" % ("".join(ch if ch.isalnum() else "_" for ch in tool)[:24],
                          payload["argv_sha256"][:8])
    receipt = _record(name, payload, ledger)
    return {"ok": code == 0, "exit": code, "duration_ms": duration,
            "stdout": stdout.decode("utf-8", "replace")[:4000],
            "stderr": stderr.decode("utf-8", "replace")[:2000],
            "decision": verdict["decision"], "receipt": receipt, "ledger": ledger}
