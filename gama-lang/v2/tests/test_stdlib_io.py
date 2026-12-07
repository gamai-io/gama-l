"""The five stdlib additions: fs (confined), dates, currency parsing, http_json."""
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


class _Stub(BaseHTTPRequestHandler):
    def do_GET(self):                                     # noqa: N802
        raw = json.dumps({"base": "BAM", "rate": 1.95583}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


class StdlibIoTests(unittest.TestCase):
    def _run(self, program, root=None, extra=None):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(program)
            env = dict(os.environ, PYTHONPATH=str(ROOT))
            env.update(extra or {})
            if root:
                env["GAMA_L_FS_ROOT"] = str(root)
            return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", str(path)],
                                  env=env, capture_output=True, text=True, timeout=120)

    def test_write_then_read_inside_the_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            done = self._run('write_file("note.txt", "hello")\nprint read_file("note.txt")\n', root=tmp)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.strip(), "hello")
            self.assertTrue((Path(tmp) / "note.txt").is_file())

    def test_a_path_outside_the_root_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            done = self._run('print read_file("../../etc/passwd")\n', root=tmp)
            self.assertEqual(done.returncode, 1)
            self.assertIn("outside GAMA_L_FS_ROOT", done.stderr)

    def test_date_add(self):
        done = self._run('print date_add("2026-12-07", 30)\n')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "2027-01-06")

    def test_parse_currency_handles_both_separators(self):
        done = self._run('print parse_currency("1.234,56")\nprint parse_currency("1,234.56")\n')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.split(), ["1234.56", "1234.56"])

    def test_http_json_reads_a_field(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = "http://127.0.0.1:%d/rate" % server.server_address[1]
            done = self._run('let m = http_json("%s")\nprint m.base\nprint m.rate\n' % url,
                             extra={"GAMA_L_ALLOW_HTTP": "1"})
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.split(), ["BAM", "1.95583"])
        finally:
            server.shutdown()

    def test_http_json_refuses_plain_http_without_the_flag(self):
        done = self._run('print http_json("http://127.0.0.1:1/x")\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("https:// only", done.stderr)


    def test_a_capability_is_required_when_enforced(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "x.txt").write_text("data")
            denied = self._run('print read_file("x.txt")\n', root=tmp,
                               extra={"GAMA_L_REQUIRE_CAPS": "1"})
            self.assertEqual(denied.returncode, 1)
            self.assertIn("capability missing: fs.read", denied.stderr)
            allowed = self._run('grant fs.read\nprint read_file("x.txt")\n', root=tmp,
                                extra={"GAMA_L_REQUIRE_CAPS": "1"})
            self.assertEqual(allowed.returncode, 0, allowed.stderr)
            self.assertEqual(allowed.stdout.strip(), "data")

    def test_json_parse_reads_a_string(self):
        done = self._run('let d = json_parse("{\\"a\\": 1}")\nprint d.a\n')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "1")

    def test_json_parse_refuses_garbage(self):
        done = self._run('print json_parse("not json")\n')
        self.assertEqual(done.returncode, 1)
        self.assertIn("json_parse", done.stderr)

if __name__ == "__main__":
    unittest.main()
