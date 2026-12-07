"""Canonical JSON: sorted keys, no slack, and a digest that names its scheme."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_canon as C


class CanonTests(unittest.TestCase):
    def test_object_keys_are_sorted_and_whitespace_is_gone(self):
        self.assertEqual(C.canonical({"b": 1, "a": [1, 2]}), '{"a":[1,2],"b":1}')

    def test_unicode_is_not_escaped(self):
        self.assertEqual(C.canonical({"t": "ž"}), '{"t":"ž"}')

    def test_negative_zero_is_zero(self):
        self.assertEqual(C.canonical(-0.0), "0")
        self.assertEqual(C.canonical(0), "0")

    def test_nan_and_infinity_are_refused(self):
        with self.assertRaises(C.CanonError):
            C.canonical(float("nan"))
        with self.assertRaises(C.CanonError):
            C.canonical(float("inf"))

    def test_non_string_keys_are_refused(self):
        with self.assertRaises(C.CanonError):
            C.canonical({1: "x"})

    def test_digest_is_domain_separated(self):
        doc = {"amount": "117.00"}
        self.assertEqual(len(C.digest(doc)), 64)
        self.assertNotEqual(C.digest(doc), C.digest(doc, "other.scheme"))

    def test_the_same_document_in_another_key_order_hashes_the_same(self):
        one = {"a": 1, "b": 2}
        two = {"b": 2, "a": 1}
        self.assertEqual(C.digest(one), C.digest(two))


class CanonBuiltinTests(unittest.TestCase):
    def _run(self, body):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.gm"
            path.write_text(body)
            env = dict(os.environ, PYTHONPATH=str(ROOT))
            return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", str(path)],
                                  env=env, capture_output=True, text=True, timeout=120)

    def test_a_record_is_canonicalised_by_its_fields(self):
        done = self._run('record R { b: Int, a: Int }\nprint canon(R(2, 1))\n')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), '{"a":1,"b":2}')

    def test_the_digest_matches_python(self):
        done = self._run('print doc_digest({ a: 1 })\n')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), C.digest({"a": 1}))


if __name__ == "__main__":
    unittest.main()
