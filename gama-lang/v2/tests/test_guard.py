"""Every tool call the model asks for passes the decision gate before it runs."""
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

PRICE = '''tool lookup_price(sku: Text) -> Decimal {
  if sku == "A" { return 199.00 }
  return 249.00
}
'''
SHELL = '''tool shell(cmd: Text) -> Text {
  return "ran"
}
'''


class _Stub(BaseHTTPRequestHandler):
    replies = []
    lock = threading.Lock()

    def do_POST(self):                                    # noqa: N802
        length = int(self.headers.get("content-length") or 0)
        self.rfile.read(length)
        with _Stub.lock:
            text = _Stub.replies.pop(0) if _Stub.replies else json.dumps({"answer": "done"})
        raw = json.dumps({"model": "stub", "choices": [{"message": {"content": text}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


def _gate_available():
    try:
        import gama_guard
        gama_guard.check("read_file", {"path": "/tmp/x"}, "probe")
        return True
    except Exception:
        return False


@unittest.skipUnless(_gate_available(), "gama-decision is not installed; the gate fails closed")
class GuardTests(unittest.TestCase):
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

    def test_a_read_tool_is_allowed_and_recorded(self):
        _Stub.replies = [json.dumps({"tool": "lookup_price", "args": {"sku": "A"}}),
                         json.dumps({"answer": "199.00"})]
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "t.jsonl"
            done = self._run(PRICE + 'grant model\ngrant tool.lookup_price\n'
                                      'print agent("price of A?", 3)\n', trace)
            self.assertEqual(done.returncode, 0, done.stderr)
            events = [json.loads(l) for l in trace.read_text().splitlines() if l.strip()]
            guard = [e for e in events if e["kind"] == "guard"]
            self.assertEqual(guard[0]["verdict"], "allow")

    def test_a_destructive_call_is_denied_before_it_runs(self):
        _Stub.replies = [json.dumps({"tool": "shell", "args": {"cmd": "rm -rf /"}})]
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "t.jsonl"
            done = self._run(SHELL + 'grant model\ngrant tool.shell\nprint agent("clean", 2)\n', trace)
            self.assertEqual(done.returncode, 1)
            self.assertIn("guard: shell denied", done.stderr)
            events = [json.loads(l) for l in trace.read_text().splitlines() if l.strip()]
            self.assertEqual([e for e in events if e["kind"] == "guard"][0]["verdict"], "deny")
            self.assertFalse([e for e in events if e["kind"] == "agent_tool"])


    def test_one_denied_call_stops_the_whole_turn(self):
        _Stub.replies = [json.dumps({"tools": [{"tool": "lookup_price", "args": {"sku": "A"}},
                                               {"tool": "shell", "args": {"cmd": "rm -rf /"}}]})]
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "t.jsonl"
            body = (PRICE + SHELL + 'grant model\ngrant tool.lookup_price\ngrant tool.shell\n'
                                   'print agent("clean", 2)\n')
            done = self._run(body, trace)
            self.assertEqual(done.returncode, 1)
            self.assertIn("guard: shell denied", done.stderr)
            events = [json.loads(l) for l in trace.read_text().splitlines() if l.strip()]
            self.assertFalse([e for e in events if e["kind"] == "agent_tool"])

    def test_the_guard_can_be_turned_off_for_a_test(self):
        _Stub.replies = [json.dumps({"tool": "shell", "args": {"cmd": "rm -rf /"}}),
                         json.dumps({"answer": "ran"})]
        done = self._run(SHELL + 'grant model\ngrant tool.shell\nprint agent("clean", 2)\n',
                         extra={"GAMA_L_GUARD": "0"})
        self.assertEqual(done.returncode, 0, done.stderr)



@unittest.skipUnless(_gate_available(), "gama-decision is not installed; the gate fails closed")
class DirectToolGateTests(unittest.TestCase):
    PROGRAM = ('tool shell(cmd: Text) -> Text {\n  return "ran"\n}\n'
               'grant tool.shell\nprint shell("rm -rf /")\n')

    def _run(self, extra):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(self.PROGRAM)
            env = dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_REQUIRE_CAPS="1")
            env.update(extra)
            return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", str(path)],
                                  env=env, capture_output=True, text=True, timeout=120)

    def test_with_the_flag_a_direct_call_is_gated(self):
        done = self._run({"GAMA_L_REQUIRE_GATE": "1"})
        self.assertEqual(done.returncode, 1)
        self.assertIn("guard: shell denied", done.stderr)

    def test_without_the_flag_a_direct_call_is_only_capability_checked(self):
        done = self._run({"GAMA_L_REQUIRE_GATE": "0"})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "ran")

    def test_a_denial_leaves_a_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(self.PROGRAM)
            ledger = Path(tmp) / "l.jsonl"
            env = dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_REQUIRE_CAPS="1",
                       GAMA_L_REQUIRE_GATE="1", GAMA_L_PROOF_LEDGER=str(ledger))
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", str(path)],
                           env=env, capture_output=True, text=True, timeout=120)
            self.assertTrue(ledger.exists(), "no receipt for the refusal")
            import json
            record = json.loads(ledger.read_text().splitlines()[0])
            self.assertTrue(record["name"].startswith("refused_shell_"))
            self.assertEqual(record["value"]["decision"], "deny")
            self.assertEqual(record["value"]["tier"], "IRREVERSIBLE")
            verify = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "verify",
                                     str(ledger)], env=env, capture_output=True, text=True)
            self.assertEqual(verify.returncode, 0, verify.stdout)

if __name__ == "__main__":
    unittest.main()
