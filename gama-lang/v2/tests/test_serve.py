"""`gama-l serve`: the compiler over HTTP, so an agent that is not Python can use it."""
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gamal2  # noqa: E402
import gama_serve  # noqa: E402


class ServeTests(unittest.TestCase):
    token = ""

    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0),
                                        gama_serve._make_handler(gamal2, cls.token))
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def _post(self, path, payload):
        request = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path),
                                         data=json.dumps(payload).encode(),
                                         headers={"content-type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            return exc.code, json.load(exc)

    def _get(self, path):
        with urllib.request.urlopen("http://127.0.0.1:%d%s" % (self.port, path), timeout=60) as r:
            return r.status, r.read()

    def test_check_reports_a_type_error(self):
        status, body = self._post("/check", {"source": 'let x: Int = "a"\n'})
        self.assertEqual(status, 200)
        self.assertFalse(body["ok"])
        self.assertEqual(body["errors"][0]["code"], "E_TYPE")

    def test_check_accepts_a_valid_program(self):
        status, body = self._post("/check", {"source": "let x: Int = 1\n"})
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])

    def test_run_returns_the_receipt_and_the_verdict(self):
        status, body = self._post("/run", {"source": "prove a = { x: 1 }\nverify a\n"})
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"], body)
        self.assertEqual(len(body["receipts"]), 1)
        self.assertEqual(len(body["receipts"][0]["sha256"]), 64)
        self.assertIn("chain intact", body["verify"])

    def test_run_reports_a_failing_program(self):
        status, body = self._post("/run", {"source": "print 1 / 0\n"})
        self.assertEqual(status, 200)
        self.assertFalse(body["ok"])
        self.assertTrue(body["stderr"])

    def test_schema_and_version(self):
        status, raw = self._get("/version")
        self.assertEqual(status, 200)
        self.assertIn("version", json.loads(raw))
        status, raw = self._get("/schema")
        self.assertEqual(status, 200)
        self.assertIn("builtins", json.loads(raw))

    def test_the_playground_page_is_served(self):
        status, raw = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"GAMA-L playground", raw)

    def test_a_missing_source_is_a_400(self):
        status, body = self._post("/check", {})
        self.assertEqual(status, 400)
        self.assertFalse(body["ok"])


class ServeTokenTests(ServeTests):
    token = "s3cret"

    def _post(self, path, payload):
        request = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path),
                                         data=json.dumps(payload).encode(),
                                         headers={"content-type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            return exc.code, json.load(exc)

    def test_without_the_token_every_request_is_401(self):
        status, body = self._post("/check", {"source": "let x: Int = 1\n"})
        self.assertEqual(status, 401)

    def test_the_playground_page_is_still_public(self):
        status, raw = self._get("/")
        self.assertEqual(status, 200)

    # inherited tests expect no token; skip them in this subclass
    test_check_reports_a_type_error = None
    test_check_accepts_a_valid_program = None
    test_run_returns_the_receipt_and_the_verdict = None
    test_run_reports_a_failing_program = None
    test_schema_and_version = None
    test_a_missing_source_is_a_400 = None


if __name__ == "__main__":
    unittest.main()
