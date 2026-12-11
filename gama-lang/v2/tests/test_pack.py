"""A reviewer package: move it anywhere, check it offline, get told which file moved."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_pack as P

PROGRAM = """
prove inv1 = { account: "1200", currency: "BAM", amount: "117.00" }
prove inv2 = { account: "1200", currency: "BAM", amount: "234.00" }
prove inv3 = { account: "6000", currency: "BAM", amount: "50.00" }
"""


class PackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.ledger = self.dir / "l.jsonl"
        (self.dir / "p.gm").write_text(PROGRAM)
        subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(self.dir),
                       check=True, capture_output=True,
                       env=dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_PROOF_LEDGER=str(self.ledger)))
        self.seed = os.urandom(32)
        self.public = __import__("gama_receipt").ed25519_public_key(self.seed)

    def tearDown(self):
        self.tmp.cleanup()

    def _pack(self, name="pack", **kwargs):
        out = self.dir / name
        P.build(str(self.ledger), str(out), self.seed, **kwargs)
        return out

    def test_the_package_carries_the_receipts_it_sums(self):
        out = self._pack()
        self.assertTrue((out / "close.json").exists())
        self.assertTrue((out / "manifest.json").exists())
        lines = (out / "receipts.jsonl").read_text().splitlines()
        self.assertEqual(len(lines), 3)

    def test_a_clean_package_verifies_without_the_original_ledger(self):
        out = self._pack()
        moved = self.dir / "moved"
        out.rename(moved)
        result = P.verify(str(moved), self.public)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["recomputed"])
        self.assertTrue(result["signed"])

    def test_a_changed_receipt_is_named_in_the_verdict(self):
        out = self._pack()
        lines = (out / "receipts.jsonl").read_text().splitlines()
        record = json.loads(lines[0])
        record["value"]["amount"] = "999.00"
        lines[0] = json.dumps(record)
        (out / "receipts.jsonl").write_text("\n".join(lines) + "\n")
        result = P.verify(str(out), self.public)
        self.assertFalse(result["ok"])
        self.assertIn("file_changed: receipts.jsonl", result["problems"])
        self.assertIn("close_hash_mismatch", result["problems"])

    def test_a_changed_total_in_the_closing_is_caught(self):
        out = self._pack()
        closing = json.loads((out / "close.json").read_text())
        closing["total"] = "999.00"
        (out / "close.json").write_text(json.dumps(closing))
        result = P.verify(str(out), self.public)
        self.assertFalse(result["ok"])
        self.assertIn("file_changed: close.json", result["problems"])

    def test_a_key_that_did_not_sign_is_reported(self):
        out = self._pack()
        other = __import__("gama_receipt").ed25519_public_key(os.urandom(32))
        self.assertIn("wrong_signer", P.verify(str(out), other)["problems"])

    def test_an_unsigned_package_says_so(self):
        out = self.dir / "unsigned"
        P.build(str(self.ledger), str(out), None)
        result = P.verify(str(out))
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["signed"])

    def test_a_missing_package_is_a_clear_error(self):
        result = P.verify(str(self.dir / "nothing-here"))
        self.assertFalse(result["ok"])
        self.assertTrue(result["problems"][0].startswith("unreadable_package"))


class BundleTests(unittest.TestCase):
    def setUp(self):
        PackTests.setUp(self)

    def tearDown(self):
        PackTests.tearDown(self)

    def test_a_bundle_is_one_file_that_verifies_without_the_ledger(self):
        out = self.dir / "review.gamab"
        manifest = P.write_bundle(str(self.ledger), str(out), self.seed)
        self.assertTrue(out.exists())
        self.assertGreater(manifest["bytes"], 500)
        self.assertEqual(sorted(manifest["files"]),
                         ["README.txt", "close.json", "receipts.jsonl"])
        result = P.verify_bundle(str(out), self.public)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["signed"])

    def test_a_flipped_byte_inside_the_bundle_is_named(self):
        import zipfile
        out = self.dir / "review.gamab"
        P.write_bundle(str(self.ledger), str(out), self.seed)
        # rewrite the archive with one byte changed in receipts.jsonl
        with zipfile.ZipFile(out) as archive:
            payload = {name: archive.read(name) for name in archive.namelist()}
        payload["receipts.jsonl"] = payload["receipts.jsonl"].replace(b'"117.00"', b'"117.01"')
        with zipfile.ZipFile(out, "w") as archive:
            for name, data in payload.items():
                archive.writestr(name, data)
        result = P.verify_bundle(str(out), self.public)
        self.assertFalse(result["ok"])
        self.assertIn("file_changed: receipts.jsonl", result["problems"])

    def test_an_unexpected_member_is_reported_not_ignored(self):
        import zipfile
        out = self.dir / "review.gamab"
        P.write_bundle(str(self.ledger), str(out), self.seed)
        with zipfile.ZipFile(out, "a") as archive:
            archive.writestr("payload.sh", "echo hi")
        result = P.verify_bundle(str(out))
        self.assertFalse(result["ok"])
        self.assertIn("unexpected_file: payload.sh", result["problems"])

    def test_a_file_that_is_not_a_zip_is_refused(self):
        broken = self.dir / "broken.gamab"
        broken.write_bytes(b"not a zip")
        result = P.verify_bundle(str(broken))
        self.assertFalse(result["ok"])
        self.assertTrue(result["problems"][0].startswith("not_a_bundle"))

    def test_two_bundles_from_the_same_inputs_have_the_same_bytes(self):
        first = self.dir / "a.gamab"
        second = self.dir / "b.gamab"
        P.write_bundle(str(self.ledger), str(first))
        P.write_bundle(str(self.ledger), str(second))
        self.assertEqual(first.read_bytes(), second.read_bytes())


class PackCliTests(unittest.TestCase):
    def test_close_pack_then_verify_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            ledger = d / "l.jsonl"
            (d / "p.gm").write_text(PROGRAM)
            env = dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_PROOF_LEDGER=str(ledger))
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(d),
                           env=env, check=True, capture_output=True)
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "keygen",
                            str(d / "k.key")], env=env, check=True, capture_output=True)
            made = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt",
                                   "close-pack", str(ledger), "--out", str(d / "pack"),
                                   "--key", str(d / "k.key")],
                                  env=env, capture_output=True, text=True)
            self.assertEqual(made.returncode, 0, made.stderr)
            checked = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt",
                                      "close-pack-verify", str(d / "pack"),
                                      "--pubkey", str(d / "k.key.pub")],
                                     env=env, capture_output=True, text=True)
            self.assertEqual(checked.returncode, 0, checked.stdout)
            self.assertTrue(json.loads(checked.stdout)["ok"])

    def test_bundle_without_money_receipts_reports_a_clean_error(self):
        # Regression: this path used to raise UnboundLocalError (gama_close was imported in a
        # different branch) instead of refusing with a reason.
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            ledger = d / "l.jsonl"
            (d / "p.gm").write_text("prove note = { text: \"no money here\" }\n")
            env = dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_PROOF_LEDGER=str(ledger))
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(d),
                           env=env, check=True, capture_output=True)
            done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "bundle",
                                   str(ledger), "--out", str(d / "x.gamab")],
                                  env=env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 2)
            self.assertIn("close_not_amount", done.stderr)
            self.assertNotIn("Traceback", done.stderr)

    def test_bundle_then_verify_bundle_reports_a_bad_signature(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            ledger = d / "l.jsonl"
            (d / "p.gm").write_text(PROGRAM)
            env = dict(os.environ, PYTHONPATH=str(ROOT), GAMA_L_PROOF_LEDGER=str(ledger))
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(d),
                           env=env, check=True, capture_output=True)
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "keygen",
                            str(d / "k.key")], env=env, check=True, capture_output=True)
            made = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "bundle",
                                   str(ledger), "--out", str(d / "r.gamab"),
                                   "--key", str(d / "k.key")],
                                  env=env, capture_output=True, text=True)
            self.assertEqual(made.returncode, 0, made.stderr)
            good = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt",
                                   "verify-bundle", str(d / "r.gamab"),
                                   "--pubkey", str(d / "k.key.pub"), "--require-signature"],
                                  env=env, capture_output=True, text=True)
            self.assertEqual(good.returncode, 0, good.stdout)
            subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt", "keygen",
                            str(d / "other.key")], env=env, check=True, capture_output=True)
            wrong = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "receipt",
                                    "verify-bundle", str(d / "r.gamab"),
                                    "--pubkey", str(d / "other.key.pub")],
                                   env=env, capture_output=True, text=True)
            self.assertEqual(wrong.returncode, 1)
            self.assertIn("wrong_signer", wrong.stdout)


if __name__ == "__main__":
    unittest.main()
