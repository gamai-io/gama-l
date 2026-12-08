"""The browser verifier: a .gamab dropped into a tab is checked without our server.

This test needs Playwright with a Chromium build. It is skipped where that is not installed (CI),
which is stated in the changelog rather than glossed over: the page itself is plain HTML + WebCrypto.
"""
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gama_pack

PROGRAM = """
prove inv1 = { account: "1200", currency: "BAM", amount: "117.00" }
prove inv2 = { account: "6000", currency: "BAM", amount: "50.00" }
"""

try:
    from playwright.sync_api import sync_playwright
    _HAVE_PLAYWRIGHT = True
except Exception:                                   # pragma: no cover - depends on the machine
    _HAVE_PLAYWRIGHT = False

PAGE = ROOT.parent.parent / "docs" / "verify.html"


@unittest.skipUnless(_HAVE_PLAYWRIGHT and PAGE.exists(), "playwright/chromium not installed")
class BrowserVerifierTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.ledger = self.dir / "l.jsonl"
        (self.dir / "p.gm").write_text(PROGRAM)
        subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"], cwd=str(self.dir),
                       env=dict(os.environ, PYTHONPATH=str(ROOT),
                                GAMA_L_PROOF_LEDGER=str(self.ledger)),
                       check=True, capture_output=True)
        self.seed = os.urandom(32)
        self.bundle = self.dir / "review.gamab"
        gama_pack.write_bundle(str(self.ledger), str(self.bundle), self.seed)

    def tearDown(self):
        self.tmp.cleanup()

    def _rows(self, path):
        with sync_playwright() as driver:
            browser = driver.chromium.launch()
            page = browser.new_page()
            page.goto(PAGE.as_uri())
            page.set_input_files("#file", str(path))
            page.wait_for_selector("td.bad, td.ok", timeout=20000)
            page.wait_for_timeout(1200)
            rows = page.eval_on_selector_all(
                "#out tr", "els => els.map(e => e.innerText.replace(/\\s+/g, ' '))")
            browser.close()
        return rows

    def test_a_good_bundle_passes_every_check_in_the_browser(self):
        rows = self._rows(self.bundle)
        self.assertTrue(any("verdict PASS" in row for row in rows), rows)
        for check in ("manifest PASS", "receipt hashes PASS", "chain PASS", "close_id PASS",
                      "signature PASS"):
            self.assertTrue(any(check in row for row in rows), "%s missing from %s" % (check, rows))

    def test_a_flipped_amount_fails_and_says_which_file_changed(self):
        tampered = self.dir / "bad.gamab"
        with zipfile.ZipFile(self.bundle) as archive:
            payload = {name: archive.read(name) for name in archive.namelist()}
        payload["receipts.jsonl"] = payload["receipts.jsonl"].replace(b'"117.00"', b'"117.01"')
        with zipfile.ZipFile(tampered, "w") as archive:
            for name, data in payload.items():
                archive.writestr(name, data)
        rows = self._rows(tampered)
        self.assertTrue(any("verdict FAIL" in row for row in rows), rows)
        self.assertTrue(any("manifest FAIL" in row and "receipts.jsonl" in row for row in rows), rows)
        self.assertTrue(any("receipt hashes FAIL" in row for row in rows), rows)

    def test_a_file_that_is_not_a_bundle_is_refused(self):
        broken = self.dir / "broken.gamab"
        broken.write_bytes(b"not a zip at all")
        rows = self._rows(broken)
        self.assertTrue(any("bundle FAIL" in row for row in rows), rows)


if __name__ == "__main__":
    unittest.main()
