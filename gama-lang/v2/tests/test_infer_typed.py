"""Typed inference: the record declaration is the schema, and the value is a real record."""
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
        raw = json.dumps({"model": "stub", "choices": [{"message": {"content": text}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


RECORD = ('record Ticket {\n  id: Text,\n  customer: Text,\n  amount: Decimal,\n  urgent: Bool\n}\n')


class TypedInferTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.env = dict(os.environ, GAMA_L_ASK_URL="http://127.0.0.1:%d" % self.server.server_address[1],
                        GAMA_L_ASK_ALLOW_HTTP="1", GAMA_L_ASK_MODEL="stub", PYTHONPATH=str(ROOT))

    def tearDown(self):
        self.server.shutdown()

    def _run(self, body):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(body)
            return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", str(path)],
                                  env=self.env, capture_output=True, text=True, timeout=120)

    def test_number_as_string_is_coerced_to_the_declared_type(self):
        _Stub.replies = ['{"id": "2026-001", "customer": "K", "amount": "27939.60", "urgent": false}']
        done = self._run(RECORD + 'let t = infer Ticket "invoice"\nprint t.amount * 0.17\n')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("4749.7320", done.stdout)

    def test_missing_field_is_refused_and_names_the_field(self):
        _Stub.replies = ['{"id": "x", "customer": "K", "urgent": false}',
                         '{"id": "x", "customer": "K", "urgent": false}']
        done = self._run(RECORD + 'let t = infer Ticket "invoice"\nprint t\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("amount", done.stderr)

    def test_non_numeric_string_for_a_number_is_refused(self):
        _Stub.replies = ['{"id": "x", "customer": "K", "amount": "many", "urgent": false}',
                         '{"id": "x", "customer": "K", "amount": "lots", "urgent": false}']
        done = self._run(RECORD + 'let t = infer Ticket "invoice"\nprint t\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("must be number", done.stderr)

    def test_unknown_record_fails_at_check_time(self):
        done = self._run('let t = infer Nope "x"\nprint t\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("unknown record", done.stderr)


if __name__ == "__main__":
    unittest.main()
