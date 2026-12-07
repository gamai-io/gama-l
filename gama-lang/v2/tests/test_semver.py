"""Semver constraints and how the registry picks a version."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_registry
import gama_semver as V


class ConstraintTests(unittest.TestCase):
    def test_exact(self):
        self.assertTrue(V.matches("1.2.3", "1.2.3"))
        self.assertFalse(V.matches("1.2.4", "1.2.3"))

    def test_caret_and_tilde(self):
        self.assertTrue(V.matches("1.9.9", "^1.2.3"))
        self.assertFalse(V.matches("2.0.0", "^1.2.3"))
        self.assertTrue(V.matches("1.2.9", "~1.2.3"))
        self.assertFalse(V.matches("1.3.0", "~1.2.3"))

    def test_ranges_combine_with_commas(self):
        self.assertTrue(V.matches("1.5.0", ">=1.0,<2"))
        self.assertFalse(V.matches("2.0.0", ">=1.0,<2"))

    def test_wildcards(self):
        self.assertTrue(V.matches("1.2.7", "1.2.*"))
        self.assertFalse(V.matches("1.3.0", "1.2.*"))
        self.assertTrue(V.matches("9.9.9", "*"))

    def test_best_picks_the_highest_allowed(self):
        versions = ["1.0.0", "1.2.0", "1.2.5", "2.0.0"]
        self.assertEqual(V.best(versions, "^1.2"), "1.2.5")
        self.assertEqual(V.best(versions, "1.2.*"), "1.2.5")
        self.assertEqual(V.best(versions, "*"), "2.0.0")
        self.assertIsNone(V.best(versions, "3.*"))


class RegistryResolveTests(unittest.TestCase):
    INDEX = {"version": 1, "packages": {
        "geo": {"versions": {
            "1.0.0": {"git": "https://example.com/geo", "rev": "a"},
            "1.2.0": {"git": "https://example.com/geo", "rev": "b"},
            "1.2.5": {"git": "https://example.com/geo", "rev": "c"},
            "2.0.0": {"git": "https://example.com/geo", "rev": "d"}}},
        "old": {"version": "0.3.1", "git": "https://example.com/old"}}}

    def _index(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reg.json"
            path.write_text(json.dumps(self.INDEX))
            return gama_registry.load_registry(str(path))

    def test_a_versioned_entry_resolves_to_the_highest_match(self):
        index = self._index()
        self.assertEqual(gama_registry.resolve(index, "geo", "^1.2")["version"], "1.2.5")
        self.assertEqual(gama_registry.resolve(index, "geo", "*")["version"], "2.0.0")

    def test_no_match_names_what_is_available(self):
        index = self._index()
        with self.assertRaises(gama_registry.RegistryError) as caught:
            gama_registry.resolve(index, "geo", "^3")
        self.assertIn("available", str(caught.exception))

    def test_a_single_version_entry_still_works(self):
        index = self._index()
        self.assertEqual(gama_registry.resolve(index, "old", "0.3.1")["version"], "0.3.1")
        with self.assertRaises(gama_registry.RegistryError):
            gama_registry.resolve(index, "old", "0.4.0")


if __name__ == "__main__":
    unittest.main()
