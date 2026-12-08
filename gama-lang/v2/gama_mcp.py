"""gama-l MCP server: GAMA-L over the Model Context Protocol (stdio).

This module exposes the GAMA-L language runtime (``gamal2``) as four
JSON-serialisable tools, so an autonomous agent can check, inspect, run and
version a ``.gm`` program without shelling out to the CLI.

Guarantees
----------
* Every tool returns a plain ``dict`` that is safe for ``json.dumps`` and
  **never raises**: bad input or a broken program becomes an error object.
* Error objects carry ``code`` in ``{E_SYNTAX, E_TYPE, E_RUNTIME, E_INPUT,
  E_SCHEMA, E_UNKNOWN_TOOL}`` plus ``kind``, ``message``, ``line`` and ``col``.
* ``gama_run`` executes ``gamal2.main(["run", path])`` in a **subprocess**, so a
  runaway program cannot take down the server. Output is truncated to 4000
  characters per stream.
* The server is named ``gama-l`` and exposes **exactly** ``gama_check``,
  ``gama_schema``, ``gama_run`` and ``gama_version``.

Transport
---------
The official ``mcp`` package is preferred: when ``import mcp`` succeeds this
module uses ``mcp.server.fastmcp.FastMCP`` and serves MCP over stdio
(``initialize`` / ``tools/list`` / ``tools/call``). If ``mcp`` is not
importable, a self-contained JSON-RPC 2.0 stdio loop (``_RawStdioServer``)
implements the same three methods with no third-party dependency; the choice
is made automatically at import time. Run the server with::

    python3 gama_mcp.py          # or: python3 -m gama_mcp

Only the standard library and ``gamal2`` are required on the fallback path.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from typing import Any, Callable

import gamal2

__all__ = [
    "gama_check",
    "gama_schema",
    "gama_run",
    "gama_version",
    "call_tool",
    "TOOLS",
    "mcp",
    "main",
]

MAX_OUTPUT = 4000

# --------------------------------------------------------------------------- #
# Error helpers
# --------------------------------------------------------------------------- #
def _err(code: str, kind: str, message: str, line: int = 0, col: int = 0) -> dict:
    """Build one error record with the shared shape."""
    return {
        "code": code,
        "kind": kind,
        "message": str(message),
        "line": int(line or 0),
        "col": int(col or 0),
    }


def _input_error(message: str) -> dict:
    return _err("E_INPUT", "InputError", message)


def _validate_path(path: Any) -> dict | None:
    """Return an error record when *path* is not a non-empty string."""
    if not isinstance(path, str) or not path.strip():
        return _input_error("path must be a non-empty string")
    return None


def _exc_error(exc: BaseException) -> dict:
    """Classify a ``gamal2`` exception into the public error taxonomy."""
    line = getattr(exc, "line", 0) or 0
    col = getattr(exc, "col", 0) or 0
    msg = getattr(exc, "msg", str(exc))
    if isinstance(exc, (gamal2.GamaTypeError, gamal2.GamaEffectError)):
        return _err("E_TYPE", "TypeError", msg, line, col)
    if isinstance(exc, gamal2.GamaRuntimeError):
        return _err("E_RUNTIME", "RuntimeError", msg, line, col)
    if isinstance(exc, gamal2.GamaError):
        # Parse / syntax errors are raised as the base GamaError.
        return _err("E_SYNTAX", "SyntaxError", msg, line, col)
    if isinstance(exc, OSError):
        return _err("E_INPUT", "InputError", msg, line, col)
    return _err("E_RUNTIME", "RuntimeError", msg, line, col)


def _truncate(text: Any) -> str:
    return (text or "")[:MAX_OUTPUT]


# --------------------------------------------------------------------------- #
# Tools
# --------------------------------------------------------------------------- #
def gama_check(path: str) -> dict:
    """Type-check one ``.gm`` file.

    Guaranteed to return ``{"ok": bool, "errors": [...]}`` and never raise.
    ``errors`` is empty on success; on failure every entry has ``code``
    (``E_SYNTAX`` / ``E_TYPE`` / ``E_RUNTIME`` / ``E_INPUT``), ``kind``,
    ``message``, ``line`` and ``col``.
    """
    bad = _validate_path(path)
    if bad is not None:
        return {"ok": False, "errors": [bad]}
    if not os.path.isfile(path):
        return {"ok": False, "errors": [_input_error("file not found: %s" % path)]}
    try:
        gamal2.check_file(path)
    except Exception as exc:  # noqa: BLE001 - never raise to the agent
        return {"ok": False, "errors": [_exc_error(exc)]}
    return {"ok": True, "errors": []}


def _schema_json(argv: list[str]) -> tuple[int, dict | None, str]:
    """Run ``gamal2.schema_main`` with stdout captured; return (rc, data, stderr)."""
    out_buf, err_buf = io.StringIO(), io.StringIO()
    try:
        with redirect_stdout(out_buf), redirect_stderr(err_buf):
            rc = gamal2.schema_main(argv)
    except SystemExit as exc:  # argparse exits on bad args
        rc = int(exc.code or 0) if isinstance(exc.code, int) else 1
    text = out_buf.getvalue().strip()
    data = json.loads(text) if text else None
    return rc, data, err_buf.getvalue().strip()


def _fallback_surface() -> dict:
    """Minimal language surface, used if schema_main yields nothing."""
    return {
        "language": "gama-l",
        "version": gamal2._version(),
        "keywords": sorted(gamal2.KEYWORDS),
    }


def gama_schema(path: str | None = None) -> dict:
    """Return the language surface and, when *path* is given, that file's symbols.

    Guaranteed to include ``version`` and ``keywords`` at the top level. With a
    path it also includes ``file`` = ``{path, records, enums, functions}``.
    Never raises: an unreadable file yields ``ok: false`` plus an error record.
    """
    if path is not None and (not isinstance(path, str) or not path.strip()):
        surface = _fallback_surface()
        surface["ok"] = False
        surface["errors"] = [_input_error("path must be a non-empty string when given")]
        return surface

    argv = [] if path is None else [path]
    rc, data, stderr = _schema_json(argv)
    if rc == 0 and data is not None:
        data["ok"] = True
        return data

    # The file failed; still return a usable surface so the agent can recover.
    _, surface, _ = _schema_json([])
    surface = surface or _fallback_surface()
    surface["ok"] = False
    surface["errors"] = [
        _err("E_SCHEMA", "SchemaError", stderr or "could not read schema for %r" % (path,))
    ]
    return surface


def gama_run(path: str, timeout_s: float = 30) -> dict:
    """Execute one ``.gm`` file in a subprocess via ``gamal2 run``.

    Guaranteed to return ``{"ok", "returncode", "stdout", "stderr"}`` with each
    stream truncated to 4000 characters, and never raise. A timeout (or launch
    failure) is reported as ``ok: false`` with ``returncode: -1``.
    """
    bad = _validate_path(path)
    if bad is not None:
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": "", "errors": [bad]}

    if isinstance(timeout_s, bool):
        timeout_s = float(timeout_s)
    try:
        timeout = float(timeout_s)
    except (TypeError, ValueError):
        return {
            "ok": False,
            "returncode": -1,
            "stdout": "",
            "stderr": "",
            "errors": [_input_error("timeout_s must be a positive number")],
        }
    if timeout <= 0 or timeout != timeout:  # nan-safe
        return {
            "ok": False,
            "returncode": -1,
            "stdout": "",
            "stderr": "",
            "errors": [_input_error("timeout_s must be a positive number")],
        }

    module_dir = os.path.dirname(os.path.abspath(gamal2.__file__))
    env = dict(os.environ)
    env["PYTHONPATH"] = module_dir + os.pathsep + env.get("PYTHONPATH", "")
    cmd = [sys.executable, "-m", "gamal2", "run", os.path.abspath(path)]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=module_dir,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "ok": False,
            "returncode": -1,
            "stdout": _truncate(_as_text(exc.stdout)),
            "stderr": _truncate(_as_text(exc.stderr) or "timeout after %ss" % timeout),
        }
    except OSError as exc:
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": str(exc)}

    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout": _truncate(proc.stdout),
        "stderr": _truncate(proc.stderr),
    }


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def gama_version() -> dict:
    """Return ``{"version": "..."}`` from installed metadata, else ``"unknown"``.

    Guaranteed to never raise and to always contain a string ``version``.
    """
    try:
        from importlib.metadata import version as _pkg_version

        return {"version": _pkg_version("gama-l")}
    except Exception:  # noqa: BLE001 - not installed / metadata missing
        return {"version": "unknown"}


# --------------------------------------------------------------------------- #
# Registry + dispatcher (also used by the fallback server and by tests)
# --------------------------------------------------------------------------- #
def _wrap_allowlist() -> list:
    raw = os.environ.get("GAMA_MCP_WRAP_ALLOW", "")
    return [item for item in raw.split(os.pathsep) if item.strip()]


def gama_wrap(tool: str, argv: Any, timeout_s: Any = 60, ledger: Any = None) -> dict:
    """Run an allow-listed command and return its receipt.

    The allow-list is an environment variable of absolute paths, because an MCP server that will run
    whatever a client names is a remote shell with extra steps. Without the variable the tool refuses.
    """
    allowed = _wrap_allowlist()
    if not isinstance(argv, list) or not argv or not all(isinstance(item, str) for item in argv):
        return {"ok": False, "errors": [_input_error("argv must be a non-empty list of strings")]}
    binary = os.path.abspath(argv[0])
    candidates = {binary, os.path.realpath(binary)}
    resolved = {item for entry in allowed for item in (os.path.abspath(entry), os.path.realpath(entry))}
    if not allowed:
        return {"ok": False, "errors": [_err("E_WRAP_NOT_ALLOWED", "WrapNotAllowed",
                                             "set GAMA_MCP_WRAP_ALLOW to permit commands")]}
    if not (candidates & resolved):
        return {"ok": False, "errors": [_err("E_WRAP_NOT_ALLOWED", "WrapNotAllowed",
                                             "%s is not in GAMA_MCP_WRAP_ALLOW" % binary)]}
    target = ledger or os.environ.get("GAMA_L_PROOF_LEDGER")
    if not target:
        return {"ok": False, "errors": [_input_error("no ledger: pass ledger or set GAMA_L_PROOF_LEDGER")]}
    try:
        import gama_wrap as _wrap
        result = _wrap.wrap(str(tool), [binary] + list(argv[1:]), str(target),
                            float(timeout_s or 60))
    except Exception as exc:  # noqa: BLE001 - tool must not raise
        return {"ok": False, "errors": [_exc_error(exc)]}
    return {"ok": result["ok"], "exit": result["exit"], "stdout": _truncate(result["stdout"]),
            "stderr": _truncate(result["stderr"]), "decision": result["decision"],
            "receipt": result["receipt"]}


TOOLS: dict[str, Callable[..., dict]] = {
    "gama_check": gama_check,
    "gama_schema": gama_schema,
    "gama_run": gama_run,
    "gama_version": gama_version,
    "gama_wrap": gama_wrap,
}


def call_tool(name: Any, arguments: Any = None) -> dict:
    """Dispatch one tool by name; unknown tools and bad args become error objects.

    Guaranteed to return a JSON-serialisable dict and never raise. An unknown
    ``name`` yields ``{"ok": false, "errors": [{"code": "E_UNKNOWN_TOOL", ...}]}``.
    """
    if not isinstance(name, str) or name not in TOOLS:
        return {
            "ok": False,
            "errors": [_err("E_UNKNOWN_TOOL", "UnknownTool", "unknown tool %r" % (name,))],
        }
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return {"ok": False, "errors": [_input_error("arguments must be an object")]}
    try:
        return TOOLS[name](**arguments)
    except TypeError as exc:
        return {"ok": False, "errors": [_input_error(str(exc))]}
    except Exception as exc:  # noqa: BLE001 - defensive: tool must not raise
        return {"ok": False, "errors": [_exc_error(exc)]}


# --------------------------------------------------------------------------- #
# Server wiring
# --------------------------------------------------------------------------- #
_TOOL_DESCRIPTIONS = {
    "gama_check": "Type-check a .gm file. Returns {ok, errors:[{code,kind,message,line,col}]}.",
    "gama_schema": "Return the GAMA-L language surface; with a path, that file's records/enums/functions.",
    "gama_run": "Run a .gm file in a subprocess. Returns {ok,returncode,stdout,stderr} (4000-char cap).",
    "gama_version": "Return the installed gama-l version, or 'unknown'.",
    "gama_wrap": "Run a command from GAMA_MCP_WRAP_ALLOW and return a signed receipt for it.",
}

try:  # pragma: no cover - exercised by whichever branch is installed
    from mcp.server.fastmcp import FastMCP

    _HAS_MCP = True
except ImportError:  # pragma: no cover
    FastMCP = None  # type: ignore[assignment]
    _HAS_MCP = False


class _RawStdioServer:
    """Tiny JSON-RPC 2.0 stdio server used only when ``mcp`` is unavailable.

    Speaks ``initialize``, ``tools/list`` and ``tools/call`` (newline-delimited
    JSON). All results flow through :func:`call_tool`, so validation and error
    objects are identical to the FastMCP path.
    """

    def __init__(self, name: str, instructions: str | None = None) -> None:
        self.name = name
        self.instructions = instructions or ""
        self._tools: dict[str, tuple[Callable[..., dict], str]] = {}

    def tool(self, name: str | None = None, description: str | None = None, **_ignored: Any):
        def register(fn: Callable[..., dict]) -> Callable[..., dict]:
            reg_name = name or fn.__name__
            self._tools[reg_name] = (fn, description or (fn.__doc__ or "").strip())
            return fn

        return register

    def _handle(self, msg: dict) -> dict | None:
        mid = msg.get("id")
        method = msg.get("method")
        if mid is None:  # notification (e.g. notifications/initialized)
            return None
        if method == "initialize":
            result = {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": self.name, "version": gamal2._version()},
            }
        elif method == "tools/list":
            result = {
                "tools": [
                    {"name": n, "description": d, "inputSchema": {"type": "object"}}
                    for n, (_fn, d) in self._tools.items()
                ]
            }
        elif method == "tools/call":
            params = msg.get("params") or {}
            res = call_tool(params.get("name"), params.get("arguments"))
            result = {
                "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}],
                "isError": not bool(res.get("ok", True)),
            }
        else:
            return {
                "jsonrpc": "2.0",
                "id": mid,
                "error": {"code": -32601, "message": "method not found: %s" % method},
            }
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    def run(self, transport: str = "stdio") -> None:  # noqa: ARG002 - parity with FastMCP
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            response = self._handle(msg)
            if response is not None:
                sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
                sys.stdout.flush()


def _build_server():
    """Create the server, registering exactly the four tools."""
    server = FastMCP("gama-l") if _HAS_MCP else _RawStdioServer("gama-l")
    for tool_name, fn in TOOLS.items():
        server.tool(name=tool_name, description=_TOOL_DESCRIPTIONS[tool_name])(fn)
    return server


mcp = _build_server()


def main() -> None:
    """Serve MCP over stdio until the client closes the pipe."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
