"""The tool-calling loop: model picks a tool, the tool runs under its grant, the answer returns."""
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

TOOL = '''tool lookup_price(sku: Text) -> Decimal {
  if sku == "A" { return 199.00 }
  return 249.00
}
'''


class _Stub(BaseHTTPRequestHandler):
    replies = []
    lock = threading.Lock()

    def do_POST(self):                                    # noqa: N802
        length = int(self.headers.get("content-length") or 0)
        self.rfile.read(length)
        with _Stub.lock:
            text = _Stub.replies.pop(0) if _Stub.replies else json.dumps({"answer": "no more"})
        raw = json.dumps({"model": "stub", "choices": [{"message": {"content": text}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


class AgentLoopTests(unittest.TestCase):
    def setUp(self):
        _Stub.replies = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.env = dict(os.environ, GAMA_L_ASK_URL="http://127.0.0.1:%d" % self.server.server_address[1],
                        GAMA_L_ASK_ALLOW_HTTP="1", GAMA_L_ASK_MODEL="stub", PYTHONPATH=str(ROOT),
                        GAMA_L_REQUIRE_CAPS="1", GAMA_L_GUARD="0")

    def tearDown(self):
        self.server.shutdown()

    def _run(self, body, trace=None):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(body)
            env = dict(self.env)
            if trace:
                env["GAMA_L_TRACE_FILE"] = str(trace)
            return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", str(path)],
                                  env=env, capture_output=True, text=True, timeout=180)

    def test_tool_then_answer(self):
        _Stub.replies = [json.dumps({"tool": "lookup_price", "args": {"sku": "A"}}),
                         json.dumps({"answer": "199.00"})]
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "t.jsonl"
            done = self._run(TOOL + 'grant model\ngrant tool.lookup_price\n'
                                    'print agent("price of A?", 3)\n', trace)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.strip(), "199.00")
            kinds = [json.loads(l)["kind"] for l in trace.read_text().splitlines() if l.strip()]
            self.assertIn("agent_tool", kinds)
            self.assertIn("agent_answer", kinds)

    def test_unknown_tool_is_refused(self):
        _Stub.replies = [json.dumps({"tool": "rm_rf", "args": {}})]
        done = self._run(TOOL + 'grant model\nprint agent("x", 2)\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("unknown tool", done.stderr)

    def test_tool_without_grant_is_refused(self):
        _Stub.replies = [json.dumps({"tool": "lookup_price", "args": {"sku": "A"}})]
        done = self._run(TOOL + 'grant model\nprint agent("x", 2)\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("capability missing: tool.lookup_price", done.stderr)

    def test_non_json_reply_is_an_error(self):
        _Stub.replies = ["I would rather chat."]
        done = self._run(TOOL + 'grant model\ngrant tool.lookup_price\nprint agent("x", 2)\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("not JSON", done.stderr)

    def test_the_step_limit_is_enforced(self):
        _Stub.replies = [json.dumps({"tool": "lookup_price", "args": {"sku": "A"}}) for _ in range(3)]
        done = self._run(TOOL + 'grant model\ngrant tool.lookup_price\nprint agent("x", 2)\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("no answer within 2 step", done.stderr)

    def test_the_loop_spends_the_budget(self):
        _Stub.replies = [json.dumps({"tool": "lookup_price", "args": {"sku": "A"}}),
                         json.dumps({"answer": "199.00"})]
        done = self._run(TOOL + 'budget 1\ngrant model\ngrant tool.lookup_price\n'
                                'print agent("x", 3)\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("budget exhausted", done.stderr)


if __name__ == "__main__":
    unittest.main()
