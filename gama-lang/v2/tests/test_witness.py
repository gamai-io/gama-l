"""Publishing a head to a witness: dry run by default, and a check that catches a shortened ledger."""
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

import gama_witness as W
import gama_receipt as R

PROGRAM = """
prove a = { x: 1 }
prove b = { x: 2 }
"""


class _Stub(BaseHTTPRequestHandler):
    received = []

    def log_message(self, *args):
        pass

    def do_POST(self):                             # noqa: N802
        length = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        _Stub.received.append(body)
        answer = json.dumps({"ok": True, "stored": body.get("head"), "at": body.get("at")}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)


class WitnessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.ledger = self.dir / "l.jsonl"
        (self.dir / "p.gm").write_text(PROGRAM)
        env = dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_PROOF_LEDGER=str(self.ledger))
        subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(self.dir),
                       env=env, check=True, capture_output=True)
        self.seed = os.urandom(32)
        _Stub.received = []
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
        self.url = "http://127.0.0.1:%d/w" % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def test_the_payload_names_the_head_and_count_and_is_signed(self):
        body = W.payload(str(self.ledger), self.seed)
        records = R.load_records(str(self.ledger))
        self.assertEqual(body["head"], records[-1]["sha256"])
        self.assertEqual(body["count"], 2)
        self.assertEqual(len(body["sig"]), 88)          # 64 bytes base64
        self.assertEqual(body["scheme"], "gama-l.witness/1")

    def test_without_yes_nothing_is_sent(self):
        body = W.payload(str(self.ledger), self.seed)
        result = W.publish(self.url, body, yes=False)
        self.assertFalse(result["sent"])
        self.assertEqual(_Stub.received, [])
        self.assertEqual(result["would_send"]["head"], body["head"])

    def test_with_yes_it_is_sent_once_and_the_answer_is_kept(self):
        body = W.payload(str(self.ledger), self.seed)
        result = W.publish(self.url, body, yes=True)
        self.assertTrue(result["ok"])
        self.assertEqual(len(_Stub.received), 1)
        self.assertEqual(_Stub.received[0]["head"], body["head"])
        self.assertEqual(result["answer"]["stored"], body["head"])

    def test_a_shortened_ledger_does_not_match_the_witness(self):
        body = W.payload(str(self.ledger), self.seed)
        witness = dict(body, sig_alg="ed25519")
        lines = self.ledger.read_text().splitlines()
        self.ledger.write_text(lines[0] + "\n")
        result = W.check(witness, str(self.ledger))
        self.assertFalse(result["ok"])
        self.assertIn("head_mismatch", result["problems"])
        self.assertIn("count_mismatch", result["problems"])

    def test_a_forged_witness_signature_is_refused(self):
        body = dict(W.payload(str(self.ledger), self.seed), sig_alg="ed25519")
        forged = dict(body, sig=body["sig"][:-4] + "AAAA")
        result = W.check(forged, str(self.ledger))
        self.assertFalse(result["ok"])
        self.assertIn("bad_signature", result["problems"])

    def test_a_pinned_key_that_is_not_the_signer_is_reported(self):
        body = W.payload(str(self.ledger), self.seed)
        other = R.ed25519_public_key(os.urandom(32))
        result = W.check(dict(body, sig_alg="ed25519"), str(self.ledger), other)
        self.assertIn("wrong_signer", result["problems"])

    def test_an_unreachable_witness_is_an_error_not_a_silent_ok(self):
        body = W.payload(str(self.ledger), self.seed)
        with self.assertRaises(W.WitnessError):
            W.publish("http://127.0.0.1:9/w", body, yes=True, timeout=3)


class WitnessCliTests(unittest.TestCase):
    def _cli(self, args, directory):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt"] + args,
                              cwd=str(directory), env=env, capture_output=True, text=True,
                              timeout=120)

    def test_dry_run_then_witness_check_reports_a_shortened_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            ledger = d / "l.jsonl"
            (d / "p.gm").write_text(PROGRAM)
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(d),
                           env=dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_PROOF_LEDGER=str(ledger)),
                           check=True, capture_output=True)
            self._cli(["keygen", "k.key"], d)
            dry = self._cli(["publish", str(ledger), "--to", "http://127.0.0.1:9/w",
                             "--key", "k.key"], d)
            self.assertEqual(dry.returncode, 0, dry.stderr)
            body = json.loads(dry.stdout)
            self.assertFalse(body["sent"])
            witness = dict(body["would_send"], sig_alg="ed25519")
            (d / "w.json").write_text(json.dumps(witness))
            good = self._cli(["witness-check", str(d / "w.json"), "--ledger", str(ledger),
                              "--pubkey", "k.key.pub"], d)
            self.assertEqual(good.returncode, 0, good.stdout)
            lines = ledger.read_text().splitlines()
            ledger.write_text(lines[0] + "\n")
            short = self._cli(["witness-check", str(d / "w.json"), "--ledger", str(ledger)], d)
            self.assertEqual(short.returncode, 1)
            self.assertIn("head_mismatch", short.stdout)


if __name__ == "__main__":
    unittest.main()
