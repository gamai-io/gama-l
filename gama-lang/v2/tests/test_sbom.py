"""The SBOM must describe the wheel that exists, not a wheel we wish existed."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import sbom


class SbomTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.wheel = Path(self.tmp.name) / "gama_l-9.9.9-py3-none-any.whl"
        self.wheel.write_bytes(b"PK\x03\x04 not really a zip, but a stable byte string")

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_component_names_the_wheel_it_hashes(self):
        document = sbom.build(self.wheel)
        component = document["components"][0]
        self.assertEqual(component["name"], "gama-l")
        self.assertEqual(component["version"], "9.9.9")
        self.assertEqual(component["hashes"][0]["content"],
                         hashlib.sha256(self.wheel.read_bytes()).hexdigest())

    def test_the_document_is_cyclonedx_1_5_and_names_no_dependencies(self):
        document = sbom.build(self.wheel)
        self.assertEqual(document["bomFormat"], "CycloneDX")
        self.assertEqual(document["specVersion"], "1.5")
        self.assertNotIn("components", document["components"][0])
        self.assertEqual(document["components"][0]["properties"][1]["value"],
                         "none (standard library only)")

    def test_the_cli_writes_a_file_next_to_the_wheel(self):
        done = subprocess.run([sys.executable, str(ROOT / "tools" / "sbom.py"), str(self.wheel)],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        written = self.wheel.with_suffix(".cdx.json")
        self.assertTrue(written.exists())
        json.loads(written.read_text())

    def test_a_missing_wheel_is_a_usage_error(self):
        done = subprocess.run([sys.executable, str(ROOT / "tools" / "sbom.py"),
                               str(self.wheel.parent / "nope.whl")],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 2)


if __name__ == "__main__":
    unittest.main()
