"""The audit bundle: build, verify offline, refuse an edit, and prove a rerun is identical."""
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

PROGRAM = ('let a = ask("what is 2+2?")\n'
           'prove answer = { value: a }\n'
           'verify answer\n'
           'print a\n')


class _Stub(BaseHTTPRequestHandler):
    def do_POST(self):                                    # noqa: N802
        length = int(self.headers.get("content-length") or 0)
        self.rfile.read(length)
        raw = json.dumps({"model": "stub",
                          "choices": [{"message": {"content": "four"}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


class BundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def _env(self, **extra):
        env = dict(os.environ, PYTHONPATH=str(ROOT),
                   GAMA_L_ASK_URL="http://127.0.0.1:%d" % self.httpd.server_address[1],
                   GAMA_L_ASK_ALLOW_HTTP="1", GAMA_L_ASK_MODEL="stub")
        env.update(extra)
        return env

    def _cli(self, args, env):
        return subprocess.run([sys.executable, str(ROOT / "gamal2.py")] + args, env=env,
                              capture_output=True, text=True, timeout=240)

    def _bundle(self, tmp):
        program = Path(tmp) / "p.gm"
        program.write_text(PROGRAM)
        out = Path(tmp) / "b.json"
        built = self._cli(["bundle", "build", str(program), "--out", str(out)], self._env())
        self.assertEqual(built.returncode, 0, built.stderr)
        return out, json.loads(built.stdout)

    def test_build_records_the_call_and_the_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            _out, summary = self._bundle(tmp)
            self.assertEqual(summary["calls"], 1)
            self.assertEqual(summary["receipts"], 1)
            self.assertEqual(len(summary["manifest_sha256"]), 64)

    def test_verify_is_offline_and_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, _ = self._bundle(tmp)
            env = dict(os.environ, PYTHONPATH=str(ROOT))
            verified = self._cli(["bundle", "verify", str(out)], env)
            self.assertEqual(verified.returncode, 0, verified.stdout + verified.stderr)
            self.assertTrue(json.loads(verified.stdout)["ok"])

    def test_a_changed_source_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, _ = self._bundle(tmp)
            bundle = json.loads(out.read_text())
            bundle["source"]["text"] = bundle["source"]["text"].replace("2+2", "3+3")
            out.write_text(json.dumps(bundle))
            env = dict(os.environ, PYTHONPATH=str(ROOT))
            result = self._cli(["bundle", "verify", str(out)], env)
            self.assertEqual(result.returncode, 1)
            self.assertIn("manifest", result.stdout)

    def test_a_changed_response_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, _ = self._bundle(tmp)
            bundle = json.loads(out.read_text())
            bundle["calls"][0]["response"] = "five"
            out.write_text(json.dumps(bundle))
            env = dict(os.environ, PYTHONPATH=str(ROOT))
            result = self._cli(["bundle", "verify", str(out)], env)
            self.assertEqual(result.returncode, 1)
            self.assertIn("call_response", result.stdout)

    def test_rerun_without_the_model_is_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, _ = self._bundle(tmp)
            env = dict(os.environ, PYTHONPATH=str(ROOT))   # no endpoint at all
            rerun = self._cli(["bundle", "verify", str(out), "--rerun"], env)
            self.assertEqual(rerun.returncode, 0, rerun.stdout + rerun.stderr)
            body = json.loads(rerun.stdout)
            self.assertTrue(body["rerun"]["ok"])
            self.assertIn("identical", body["rerun"]["detail"])


if __name__ == "__main__":
    unittest.main()
