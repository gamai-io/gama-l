"""Every runtime module must be listed in pyproject, or it will be missing from the wheel."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEV_ONLY = {"release", "prepublish_scan", "conftest"}


class PackagingTests(unittest.TestCase):
    def test_every_module_is_packaged(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        match = re.search(r"py-modules = \[(.*?)\]", text, re.S)
        self.assertIsNotNone(match, "pyproject has no py-modules list")
        listed = set(re.findall(r'"([A-Za-z0-9_]+)"', match.group(1)))
        present = {path.stem for path in ROOT.glob("*.py")} - DEV_ONLY
        missing = sorted(present - listed)
        self.assertEqual(missing, [], "not in py-modules: %s" % ", ".join(missing))

    def test_every_document_package_file_exists(self):
        package = ROOT / "gama_l_docs"
        self.assertTrue((package / "AGENTS.md").is_file())
        self.assertTrue((package / "llms.txt").is_file())


if __name__ == "__main__":
    unittest.main()
