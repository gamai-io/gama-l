"""spawn/await and the trace as a value: order, errors, and a digest that ignores timing."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class _Slow(BaseHTTPRequestHandler):
    delay = 0.6

    def do_POST(self):                                    # noqa: N802
        length = int(self.headers.get("content-length") or 0)
        self.rfile.read(length)
        time.sleep(self.delay)
        raw = json.dumps({"model": "stub",
                          "choices": [{"message": {"content": "{\"x\": \"ok\"}"}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


class TraceSpawnTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Slow)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.env = dict(os.environ, GAMA_L_ASK_URL="http://127.0.0.1:%d" % self.server.server_address[1],
                        GAMA_L_ASK_ALLOW_HTTP="1", GAMA_L_ASK_MODEL="stub", PYTHONPATH=str(ROOT))

    def tearDown(self):
        self.server.shutdown()

    def _run(self, source, extra_env=None):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(source)
            env = dict(self.env, **(extra_env or {}))
            return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", str(path)],
                                  env=env, capture_output=True, text=True, timeout=180)

    def test_both_spawns_start_before_the_first_await(self):
        program = ('let a = spawn ask_json("one", {x: "text"})\n'
                   'let b = spawn ask_json("two", {x: "text"})\n'
                   'print await a\nprint await b\n')
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "t.jsonl"
            done = self._run(program, {"GAMA_L_TRACE_FILE": str(trace)})
            self.assertEqual(done.returncode, 0, done.stderr)
            kinds = [json.loads(line)["kind"] for line in trace.read_text().splitlines() if line.strip()]
            self.assertEqual(kinds[:2], ["spawn", "spawn"])
            self.assertEqual(kinds.count("await"), 2)

    def test_await_reraises_the_child_error(self):
        done = self._run('let h = spawn 1 / 0\nprint await h\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("DivisionByZero", done.stderr)

    def test_trace_digest_ignores_timings(self):
        program = ('let a = spawn ask_json("one", {x: "text"})\n'
                   'print await a\nprint trace_len()\n')
        first = self._run(program, {"GAMA_L_TRACE_FILE": ""})
        second = self._run(program, {"GAMA_L_TRACE_FILE": ""})
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout.splitlines()[-1], "3")   # spawn + infer + await
        self.assertEqual(first.stdout.splitlines()[-1], second.stdout.splitlines()[-1])

    def test_replay_compares_the_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text('let a = spawn ask_json("one", {x: "text"})\nprint await a\n')
            done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "replay", str(path)],
                                  env=self.env, capture_output=True, text=True, timeout=180)
            self.assertEqual(done.returncode, 0, done.stderr)
            report = json.loads(done.stdout.strip().splitlines()[-1])
            self.assertTrue(report["same_trace"])
            self.assertEqual(report["trace_events"], 3)


    def test_a_fire_and_forget_spawn_still_leaves_its_events(self):
        program = ('let a = spawn ask_json("one", {x: "text"})\n'
                   'let b = spawn ask_json("two", {x: "text"})\n'
                   'print "done"\n')
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "t.jsonl"
            done = self._run(program, {"GAMA_L_TRACE_FILE": str(trace)})
            self.assertEqual(done.returncode, 0, done.stderr)
            kinds = [json.loads(line)["kind"] for line in trace.read_text().splitlines() if line.strip()]
            self.assertEqual(kinds.count("spawn"), 2)
            self.assertEqual(kinds.count("infer"), 2)

    def test_replay_is_deterministic_with_three_spawns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text('let a = spawn ask_json("1", {x: "text"})\n'
                            'let b = spawn ask_json("2", {x: "text"})\n'
                            'let c = spawn ask_json("3", {x: "text"})\n'
                            'print await c\nprint await a\nprint await b\n')
            digests = []
            for _ in range(2):
                done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "replay", str(path)],
                                      env=self.env, capture_output=True, text=True, timeout=180)
                self.assertEqual(done.returncode, 0, done.stderr)
                report = json.loads(done.stdout.strip().splitlines()[-1])
                self.assertTrue(report["same_trace"])
                digests.append(report["trace_digest"])
            self.assertEqual(digests[0], digests[1])


if __name__ == "__main__":
    unittest.main()
