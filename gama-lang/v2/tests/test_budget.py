"""`budget N` bounds the model calls a run may make; calls_left reports what is left."""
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

RECORD = 'record Ticket {\n  id: Text,\n  customer: Text,\n  amount: Decimal,\n  urgent: Bool\n}\n'
GOOD = '{"id": "1", "customer": "K", "amount": "1.00", "urgent": false}'


class _Stub(BaseHTTPRequestHandler):
    def do_POST(self):                                    # noqa: N802
        length = int(self.headers.get("content-length") or 0)
        self.rfile.read(length)
        raw = json.dumps({"model": "stub", "choices": [{"message": {"content": GOOD}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


class BudgetTests(unittest.TestCase):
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

    def test_the_third_call_is_refused_after_budget_two(self):
        done = self._run(RECORD + 'budget 2\nlet a = infer Ticket "1"\nlet b = infer Ticket "2"\n'
                                  'let c = infer Ticket "3"\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("budget exhausted", done.stderr)

    def test_calls_left_counts_down(self):
        done = self._run(RECORD + 'budget 2\nlet a = infer Ticket "1"\nprint calls_left()\n')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "1")

    def test_zero_budget_refuses_the_first_call(self):
        done = self._run(RECORD + 'budget 0\nlet a = infer Ticket "1"\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("budget exhausted", done.stderr)

    def test_negative_budget_is_a_runtime_error(self):
        done = self._run('budget 0 - 1\nprint 1\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("non-negative", done.stderr)


    def test_budget_is_shared_with_spawned_children(self):
        done = self._run(RECORD + 'budget 1\nlet h = spawn infer Ticket "1"\nprint await h\n'
                                  'let c = infer Ticket "2"\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("budget exhausted", done.stderr)

    def test_calls_left_sees_calls_made_inside_a_spawn(self):
        done = self._run(RECORD + 'budget 3\nlet h = spawn infer Ticket "1"\n'
                                  'print await h\nprint calls_left()\n')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip().splitlines()[-1], "2")

    def test_more_spawns_than_the_budget_fails_cleanly(self):
        done = self._run(RECORD + 'budget 2\n'
                                  'let a = spawn infer Ticket "1"\n'
                                  'let b = spawn infer Ticket "2"\n'
                                  'let c = spawn infer Ticket "3"\n'
                                  'print await a\nprint await b\nprint await c\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("budget exhausted", done.stderr)


if __name__ == "__main__":
    unittest.main()
