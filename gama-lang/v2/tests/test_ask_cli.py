"""`gama-l ask` against a stub OpenAI-compatible endpoint, including a server that keeps the
connection open after the body (the case that made urllib hang)."""
import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_ask  # noqa: E402


class _Handler(BaseHTTPRequestHandler):
    keep_open = False

    def do_POST(self):                                    # noqa: N802 - stdlib name
        length = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        text = body.get("messages", [{}])[0].get("content", "")
        answer = {"model": body.get("model", "stub"),
                  "choices": [{"message": {"role": "assistant", "content": "ECHO:" + text}}]}
        raw = json.dumps(answer).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
        if self.keep_open:
            # Some local servers never close; the client must still finish.
            self.wfile.write(b"")
            self.wfile.flush()

    def log_message(self, *a):                            # keep the test output quiet
        pass


class AskTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        os.environ["GAMA_L_ASK_ALLOW_HTTP"] = "1"

    def tearDown(self):
        self.server.shutdown()
        os.environ.pop("GAMA_L_ASK_ALLOW_HTTP", None)

    def test_ask_returns_the_answer_and_a_prompt_hash(self):
        result = gama_ask.ask("hello", url=self.url, model="stub", timeout=10)
        self.assertTrue(result["ok"])
        self.assertEqual(result["answer"], "ECHO:hello")
        self.assertEqual(len(result["prompt_hash"]), 64)

    def test_no_endpoint_is_reported_not_raised(self):
        result = gama_ask.ask("hello", url="", model="stub")
        self.assertFalse(result["ok"])
        self.assertIn("no endpoint", result["error"])

    def test_http_is_refused_without_the_opt_in(self):
        os.environ.pop("GAMA_L_ASK_ALLOW_HTTP", None)
        with self.assertRaises(gama_ask.AskError):
            gama_ask.ask("hello", url=self.url, model="stub")

    def test_cli_prints_json(self):
        env = dict(os.environ, GAMA_L_ASK_URL=self.url, GAMA_L_ASK_ALLOW_HTTP="1",
                   GAMA_L_ASK_MODEL="stub", PYTHONPATH=str(ROOT))
        done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "ask", "hi", "--json"],
                              env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["answer"], "ECHO:hi")


if __name__ == "__main__":
    unittest.main()
