"""`gama-l serve` — the compiler as a local HTTP service, for any agent that is not Python.

    gama-l serve --port 8765

    POST /check    {"source": "..."}          -> {"ok": bool, "errors": [...]}
    POST /run      {"source": "...", "ledger": optional path}
                                              -> {"ok", "stdout", "receipts", "verify"}
    GET  /schema                              -> the language surface as JSON
    GET  /health, /version
    GET  /                                    -> a small playground page

The server writes nothing outside the ledger you name (default: a temporary file per request).
It binds 127.0.0.1 unless `--host` says otherwise, and if `GAMA_L_SERVE_TOKEN` is set every request
must carry `Authorization: Bearer <token>`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INDEX_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>GAMA-L playground</title>
<style>body{font:15px/1.5 system-ui,sans-serif;max-width:760px;margin:32px auto;padding:0 16px}
textarea{width:100%;height:180px;font:13px/1.45 ui-monospace,monospace;padding:10px;border:1px solid #ccc;border-radius:6px}
button{margin:8px 8px 0 0;padding:8px 14px;border:0;border-radius:6px;background:#111;color:#fff;font:inherit;cursor:pointer}
pre{background:#f6f6f6;padding:10px;border-radius:6px;overflow:auto}</style></head><body>
<h1>GAMA-L playground</h1>
<p>Type a program, check it, run it. The server is your own machine; nothing leaves it.</p>
<textarea id="src">prove doc.posted {
  invoice: "MOCK-1",
  total: 117.00
}
verify doc.posted</textarea>
<div><button onclick="call('/check')">Check</button><button onclick="call('/run')">Run</button></div>
<pre id="out">ready</pre>
<script>
async function call(path){
  const out=document.getElementById('out'); out.textContent='…';
  const r=await fetch(path,{method:'POST',headers:{'content-type':'application/json'},
    body:JSON.stringify({source:document.getElementById('src').value})});
  const j=await r.json(); out.textContent=JSON.stringify(j,null,1);
}
</script></body></html>"""


def _json_response(handler, code: int, payload: dict) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _make_handler(gamal2_module, token: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = "gama-l-serve"

        def log_message(self, fmt, *args):        # keep the console quiet for a demo
            pass

        def _authorised(self) -> bool:
            if not token:
                return True
            return self.headers.get("Authorization") == "Bearer " + token

        def _body(self) -> dict:
            length = int(self.headers.get("content-length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                data = json.loads(raw or b"{}")
            except ValueError:
                return {}
            return data if isinstance(data, dict) else {}

        def do_GET(self):                          # noqa: N802 - stdlib naming
            if self.path in ("/", "/index.html"):
                body = INDEX_HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if not self._authorised():
                _json_response(self, 401, {"ok": False, "error": "unauthorized"})
                return
            if self.path == "/health":
                _json_response(self, 200, {"ok": True, "service": "gama-l-serve",
                                           "version": _version()})
                return
            if self.path == "/version":
                _json_response(self, 200, {"ok": True, "version": _version()})
                return
            if self.path == "/schema":
                with tempfile.TemporaryDirectory() as tmp:
                    done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "schema"],
                                          capture_output=True, text=True, timeout=120)
                try:
                    _json_response(self, 200, json.loads(done.stdout))
                except ValueError:
                    _json_response(self, 500, {"ok": False, "error": "schema failed"})
                return
            _json_response(self, 404, {"ok": False, "error": "not found"})

        def do_POST(self):                         # noqa: N802
            if not self._authorised():
                _json_response(self, 401, {"ok": False, "error": "unauthorized"})
                return
            body = self._body()
            if self.path in ("/close", "/audit", "/pack", "/merge"):
                _json_response(self, 200, _ledger_op(self.path, body))
                return
            source = body.get("source")
            if not isinstance(source, str) or not source.strip():
                _json_response(self, 400, {"ok": False, "error": "source is required"})
                return
            if self.path == "/check":
                _json_response(self, 200, _check(source))
                return
            if self.path == "/run":
                _json_response(self, 200, _run(source, body.get("ledger")))
                return
            _json_response(self, 404, {"ok": False, "error": "not found"})

    return Handler


def _ledger_op(path: str, body: dict) -> dict:
    """`/close` and `/audit` over an existing ledger file.

    No key is accepted here on purpose: a service that will sign with whatever path you send it is
    a service that will sign with any key on the box. `close` returns the unsigned body; sign it
    where the key lives (`gama-l receipt close --key`).
    """
    ledger = body.get("ledger")
    if not isinstance(ledger, str) or not ledger.strip():
        return {"ok": False, "error": "ledger is required"}
    if not os.path.exists(ledger):
        return {"ok": False, "error": "no such ledger: %s" % ledger}
    try:
        if path == "/audit":
            import gama_receipt
            return gama_receipt.audit_file(ledger, body.get("anchor"))
        import gama_close
        if path == "/merge":
            import gama_receipt
            other = body.get("b")
            out = body.get("out")
            if not isinstance(other, str) or not isinstance(out, str):
                return {"ok": False, "error": "b and out are required"}
            for candidate in (ledger, other):
                if not os.path.exists(candidate):
                    return {"ok": False, "error": "no such ledger: %s" % candidate}
            result = gama_receipt.merge_files(ledger, other, out)
            if result["ok"] and body.get("proof"):
                try:
                    with open(str(body["proof"]), "w", encoding="utf-8") as fh:
                        fh.write(json.dumps(result["proof"], ensure_ascii=False) + "\n")
                except OSError as exc:
                    return {"ok": False, "error": "proof: %s" % exc}
            return result
        if path == "/pack":
            import gama_pack
            out = body.get("out")
            if not isinstance(out, str) or not out.strip():
                return {"ok": False, "error": "out is required (a directory to write)"}
            try:
                manifest = gama_pack.build(ledger, out, None, body.get("from"), body.get("to"))
            except gama_close.CloseError as exc:
                return {"ok": False, "error": str(exc), "code": exc.code}
            return {"ok": True, "manifest": manifest, "dir": out}
        previous = body.get("previous")
        if previous is not None and not isinstance(previous, dict):
            return {"ok": False, "error": "previous must be an object"}
        # Wrapped, because the closing body is hashed exactly as built: adding "ok" inside it would
        # change the close_id the caller is supposed to check.
        return {"ok": True, "close": gama_close.build(ledger, body.get("from"), body.get("to"),
                                                      previous)}
    except Exception as exc:                      # a refusal is an answer, not a crash
        code = getattr(exc, "code", None)
        return {"ok": False, "error": str(exc), "code": code}


def _version() -> str:
    try:
        from importlib.metadata import version
        return version("gama-l")
    except Exception:
        return "unknown"


def _check(source: str) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "submitted.gm"
        path.write_text(source, encoding="utf-8")
        done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "check", str(path),
                               "--json-errors"], capture_output=True, text=True, timeout=120)
        try:
            result = json.loads(done.stdout or "{}")
        except ValueError:
            return {"ok": False, "errors": [{"code": "E_HARNESS", "message": done.stderr[:300]}]}
        return result


def _run(source: str, ledger: str | None) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        path = work / "submitted.gm"
        path.write_text(source, encoding="utf-8")
        ledger_path = Path(ledger) if ledger else (work / "ledger.jsonl")
        env = dict(os.environ, GAMA_L_PROOF_LEDGER=str(ledger_path))
        done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", str(path)],
                              capture_output=True, text=True, timeout=240, env=env)
        receipts = []
        if ledger_path.exists():
            for line in ledger_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    record = json.loads(line)
                    receipts.append({"name": record.get("name"), "sha256": record.get("sha256")})
        verdict = None
        if receipts:
            verify = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "verify",
                                     str(ledger_path)], capture_output=True, text=True, timeout=120)
            verdict = verify.stdout.strip()[:200]
        return {"ok": done.returncode == 0, "returncode": done.returncode,
                "stdout": done.stdout[-4000:], "stderr": done.stderr[-2000:],
                "receipts": receipts, "verify": verdict,
                "source_sha256": hashlib.sha256(source.encode()).hexdigest()}


def serve(host: str = "127.0.0.1", port: int = 8765, token: str = "") -> int:
    import gamal2 as module                     # noqa: F401 - imported to keep the server honest
    httpd = ThreadingHTTPServer((host, port), _make_handler(module, token))
    bound = httpd.server_address[1]
    print("gama-l serve on http://%s:%d  (playground at /, API at /check and /run)"
          % (host, bound), flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="gama-l serve",
                                 description="Serve check/run/schema over HTTP for other agents.")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--token", default=os.environ.get("GAMA_L_SERVE_TOKEN", ""))
    a = ap.parse_args(argv or [])
    return serve(a.host, a.port, a.token)


if __name__ == "__main__":
    raise SystemExit(main())
