"""Typed inference: the shape is declared in the program and a wrong shape is refused."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class _Stub(BaseHTTPRequestHandler):
    replies = []

    def do_POST(self):                                    # noqa: N802
        length = int(self.headers.get("content-length") or 0)
        self.rfile.read(length)
        text = self.replies.pop(0) if self.replies else "{}"
        raw = json.dumps({"model": "stub",
                          "choices": [{"message": {"content": text}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


class AskJsonTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        self.env = dict(os.environ, GAMA_L_ASK_URL=self.url, GAMA_L_ASK_ALLOW_HTTP="1",
                        GAMA_L_ASK_MODEL="stub", PYTHONPATH=str(ROOT))

    def tearDown(self):
        self.server.shutdown()

    def _run(self, program: str):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(program)
            return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", str(path)],
                                  env=self.env, capture_output=True, text=True, timeout=120)

    def test_matching_shape_is_returned(self):
        _Stub.replies = ['{"invoice": "2026-001", "net": 27939.6}']
        done = self._run('let inv = ask_json("extract", {invoice: "text", net: "number"})\nprint inv\n')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("2026-001", done.stdout)

    def test_wrong_shape_is_refused_after_a_retry(self):
        _Stub.replies = ['{"invoice": 1}', '{"invoice": 2}']
        done = self._run('let inv = ask_json("extract", {invoice: "text"})\nprint inv\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("ask_json", done.stderr)
        self.assertIn("must be text", done.stderr)

    def test_second_attempt_can_fix_it(self):
        _Stub.replies = ['{"invoice": 1}', '{"invoice": "2026-002"}']
        done = self._run('let inv = ask_json("extract", {invoice: "text"})\nprint inv\n')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("2026-002", done.stdout)


if __name__ == "__main__":
    unittest.main()
