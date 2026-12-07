"""Routing policy (GAMA_L_ROUTE) and capability tokens (grant/revoke)."""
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


class _Stub(BaseHTTPRequestHandler):
    seen_models = []

    def do_POST(self):                                    # noqa: N802
        length = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        _Stub.seen_models.append(body.get("model"))
        content = json.dumps({"id": body.get("model") or "no-model", "customer": "K",
                              "amount": "1.00", "urgent": False})
        raw = json.dumps({"model": body.get("model") or "stub",
                          "choices": [{"message": {"content": content}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


class RoutingCapTests(unittest.TestCase):
    def setUp(self):
        _Stub.seen_models = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = dict(os.environ, GAMA_L_ASK_URL="http://127.0.0.1:%d" % self.server.server_address[1],
                         GAMA_L_ASK_ALLOW_HTTP="1", GAMA_L_ASK_MODEL="env-model", PYTHONPATH=str(ROOT))

    def tearDown(self):
        self.server.shutdown()

    def _run(self, body, extra=None):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(body)
            env = dict(self.base, **(extra or {}))
            return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", str(path)],
                                  env=env, capture_output=True, text=True, timeout=120)

    # routing -----------------------------------------------------------------
    def test_the_policy_picks_the_model_for_infer(self):
        done = self._run(RECORD + 'let t = infer Ticket "x"\nprint t.id\n',
                         {"GAMA_L_ROUTE": '{"infer": "big-model", "default": "cheap"}'})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "big-model")

    def test_unknown_kind_falls_back_to_default(self):
        done = self._run(RECORD + 'let t = infer Ticket "x"\nprint t.id\n',
                         {"GAMA_L_ROUTE": '{"default": "cheap"}'})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "cheap")

    def test_no_policy_uses_the_environment_model(self):
        done = self._run(RECORD + 'let t = infer Ticket "x"\nprint t.id\n', {"GAMA_L_ROUTE": ""})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "env-model")

    def test_cli_route_reports_the_table(self):
        env = dict(self.base, GAMA_L_ROUTE='{"infer": "big"}')
        done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "route"],
                              env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["infer"], "big")

    # capabilities ------------------------------------------------------------
    def test_model_calls_need_the_capability_when_enforced(self):
        done = self._run(RECORD + 'let t = infer Ticket "x"\nprint t.id\n',
                         {"GAMA_L_REQUIRE_CAPS": "1"})
        self.assertEqual(done.returncode, 1)
        self.assertIn("capability missing: model", done.stderr)

    def test_grant_allows_it_and_revoke_takes_it_back(self):
        ok = self._run(RECORD + 'grant model\nlet t = infer Ticket "x"\nprint t.id\n',
                       {"GAMA_L_REQUIRE_CAPS": "1"})
        self.assertEqual(ok.returncode, 0, ok.stderr)
        blocked = self._run(RECORD + 'grant model\nrevoke model\nlet t = infer Ticket "x"\n',
                            {"GAMA_L_REQUIRE_CAPS": "1"})
        self.assertEqual(blocked.returncode, 1)
        self.assertIn("capability missing", blocked.stderr)

    def test_capabilities_are_listed(self):
        done = self._run('grant model\ngrant sql.write\nprint capabilities()\n')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("model", done.stdout)
        self.assertIn("sql.write", done.stdout)

    def test_grant_does_not_enforce_when_the_flag_is_off(self):
        done = self._run(RECORD + 'let t = infer Ticket "x"\nprint t.id\n', {"GAMA_L_REQUIRE_CAPS": "0"})
        self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
