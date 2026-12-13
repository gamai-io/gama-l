"""The status page must notice when the site advertises an older release than PyPI has."""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]   # repo root, where tools/gamai_status.py lives
sys.path.insert(0, str(REPO / "tools"))

import gamai_status


class StatedVersionTests(unittest.TestCase):
    def test_it_reads_the_version_out_of_the_agent_page(self):
        html = "<pre>  [ok] gama-l             3.37.0\n</pre>"
        self.assertEqual(gamai_status.stated_version(html), "3.37.0")

    def test_it_finds_nothing_rather_than_guessing(self):
        self.assertEqual(gamai_status.stated_version("<p>pip install gama-l</p>"), "")

    def test_a_drifted_page_is_a_different_value(self):
        html = "[ok] gama-l             3.33.2"
        self.assertNotEqual(gamai_status.stated_version(html), "3.37.0")


if __name__ == "__main__":
    unittest.main()
