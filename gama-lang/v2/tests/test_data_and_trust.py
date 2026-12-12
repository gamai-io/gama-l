"""The data-and-trust page names files and tests; this keeps it from rotting.

Borrowed from We Lock AI's Lumos, whose `docs/data-and-trust.md` writes down every control with the file
that performs it. The improvement is mechanical: if a file or a test named on that page disappears, this
test fails, so the page cannot describe a control that no longer exists.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "data-and-trust.md"

FILE_PATTERN = re.compile(r"`([A-Za-z0-9_./-]+\.(?:py|md|html|toml))`")
TEST_PATTERN = re.compile(r"`(tests/[A-Za-z0-9_]+\.py)`")


class DataAndTrustTests(unittest.TestCase):
    def setUp(self):
        self.text = PAGE.read_text(encoding="utf-8")

    def test_the_page_exists_and_has_the_two_tables(self):
        self.assertTrue(PAGE.exists())
        self.assertIn("## Applied controls", self.text)
        self.assertIn("## Known limits (not controls)", self.text)

    def test_every_file_named_on_the_page_exists(self):
        repo = ROOT.parents[1]                 # /root/gama-lang, where docs/verify.html lives
        missing = []
        for name in sorted(set(FILE_PATTERN.findall(self.text))):
            if not ((ROOT / name).exists() or (repo / name).exists()):
                missing.append(name)
        self.assertEqual(missing, [], "page names files that do not exist: %s" % missing)

    def test_every_test_named_on_the_page_exists(self):
        missing = [name for name in sorted(set(TEST_PATTERN.findall(self.text)))
                   if not (ROOT / name).exists()]
        self.assertEqual(missing, [], "page names tests that do not exist: %s" % missing)

    def test_each_table_has_consistent_columns(self):
        controls = self.text.split("## Applied controls")[1].split("##")[0]
        rows = [line for line in controls.splitlines()
                if line.startswith("| ") and not line.startswith("| Control") and "---" not in line]
        self.assertGreater(len(rows), 10, "the controls table lost its rows")
        for row in rows:
            self.assertEqual(row.count("|"), 6, "not a five-column controls row: %s" % row[:80])
        limits = self.text.split("## Known limits")[1].split("##")[0]
        for row in [l for l in limits.splitlines() if l.startswith("| ") and "---" not in l
                    and not l.startswith("| Limit")]:
            self.assertEqual(row.count("|"), 3, "not a two-column limits row: %s" % row[:80])

    def test_the_page_says_what_it_does_not_prove(self):
        for phrase in ("proves bytes, not arithmetic", "cannot see its own tail", "No outside users yet"):
            self.assertIn(phrase, self.text)


if __name__ == "__main__":
    unittest.main()
