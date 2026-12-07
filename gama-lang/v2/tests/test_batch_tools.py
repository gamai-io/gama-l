"""A single model turn may ask for several tools; they run under one guard pass and keep order."""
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

TOOLS = '''tool lookup_price(sku: Text) -> Decimal {
  if sku == "A" { return 199.00 }
  return 249.00
}
tool shell(cmd: Text) -> Text {
  return "ran"
}
'''


class _Stub(BaseHTTPRequestHandler):
    replies = []
    alternate = False
    counter = 0
    lock = threading.Lock()

    def do_POST(self):                                    # noqa: N802
        length = int(self.headers.get("content-length") or 0)
        self.rfile.read(length)
        with _Stub.lock:
            if _Stub.alternate:
                _Stub.counter += 1
                text = (json.dumps({"tools": [{"tool": "lookup_price", "args": {"sku": "A"}},
                                              {"tool": "lookup_price", "args": {"sku": "B"}}]})
                        if _Stub.counter % 2 else json.dumps({"answer": "199/249"}))
            else:
                text = _Stub.replies.pop(0) if _Stub.replies else json.dumps({"answer": "done"})
        raw = json.dumps({"model": "stub", "choices": [{"message": {"content": text}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


class BatchToolTests(unittest.TestCase):
    def setUp(self):
        _Stub.replies = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.env = dict(os.environ, GAMA_L_ASK_URL="http://127.0.0.1:%d" % self.server.server_address[1],
                        GAMA_L_ASK_ALLOW_HTTP="1", GAMA_L_ASK_MODEL="stub", PYTHONPATH=str(ROOT),
                        GAMA_L_REQUIRE_CAPS="1")

    def tearDown(self):
        self.server.shutdown()

    def _run(self, body, trace=None, extra=None):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(body)
            env = dict(self.env, **(extra or {}))
            if trace:
                env["GAMA_L_TRACE_FILE"] = str(trace)
            return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", str(path)],
                                  env=env, capture_output=True, text=True, timeout=180)

    def _program(self, steps=3):
        return (TOOLS + 'grant model\ngrant tool.lookup_price\ngrant tool.shell\n'
                'print agent("price A and B", %d)\n' % steps)

    def test_two_tools_in_one_turn_keep_their_order(self):
        _Stub.replies = [json.dumps({"tools": [{"tool": "lookup_price", "args": {"sku": "A"}},
                                              {"tool": "lookup_price", "args": {"sku": "B"}}]}),
                         json.dumps({"answer": "199/249"})]
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "t.jsonl"
            done = self._run(self._program(), trace)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.strip(), "199/249")
            events = [json.loads(l) for l in trace.read_text().splitlines() if l.strip()]
            tools = [e for e in events if e["kind"] == "agent_tool"]
            self.assertEqual(len(tools), 2)
            self.assertNotEqual(tools[0]["result_sha256"], tools[1]["result_sha256"])

    def test_one_denied_call_stops_the_whole_turn(self):
        _Stub.replies = [json.dumps({"tools": [{"tool": "lookup_price", "args": {"sku": "A"}},
                                              {"tool": "shell", "args": {"cmd": "rm -rf /"}}]})]
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "t.jsonl"
            done = self._run(self._program(), trace)
            self.assertEqual(done.returncode, 1)
            self.assertIn("guard: shell denied", done.stderr)
            events = [json.loads(l) for l in trace.read_text().splitlines() if l.strip()]
            self.assertFalse([e for e in events if e["kind"] == "agent_tool"])

    def test_parallel_mode_gives_the_same_answer(self):
        _Stub.replies = [json.dumps({"tools": [{"tool": "lookup_price", "args": {"sku": "A"}},
                                              {"tool": "lookup_price", "args": {"sku": "B"}}]}),
                         json.dumps({"answer": "199/249"})]
        done = self._run(self._program(), extra={"GAMA_L_TOOL_PARALLEL": "1"})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "199/249")


    def test_parallel_and_sequential_traces_are_identical(self):
        _Stub.alternate = True
        _Stub.counter = 0
        try:
            digests = []
            for mode in ("0", "1"):
                with tempfile.TemporaryDirectory() as tmp:
                    trace = Path(tmp) / "t.jsonl"
                    done = self._run(self._program(), trace,
                                     extra={"GAMA_L_TOOL_PARALLEL": mode})
                    self.assertEqual(done.returncode, 0, done.stderr)
                    events = [json.loads(l) for l in trace.read_text().splitlines() if l.strip()]
                    for event in events:
                        event.pop("ms", None)
                    digests.append(json.dumps(events, sort_keys=True))
            self.assertEqual(digests[0], digests[1])
        finally:
            _Stub.alternate = False


if __name__ == "__main__":
    unittest.main()
