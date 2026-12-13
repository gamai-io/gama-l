"""OpenTimestamps: a fresh proof is *pending*, and the exit code alone never says otherwise.

The `ots` client exits 0 in cases where it proved nothing (a missing target among them), so these tests pin
the parsing of its words, not its return code. A fake client stands in for the real one; the real binary is
used only when it happens to be installed and the network is up, and that case is skipped otherwise.
"""
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gama_timestamp as T

FAKE = """#!/bin/sh
# args: stamp <file> | upgrade <proof> | verify [-f target] <proof> | verify --help
case "$1" in
  stamp) shift; printf 'proof' > "$1.ots"; echo "Submitting to remote calendar https://a.pool.opentimestamps.org" ;;
  upgrade) : ;;
  verify)
    if [ "$2" = "--help" ]; then
      echo "usage: ots verify [-h] [-f FILE | -d DIGEST] TIMESTAMP"; echo "  -f FILE   Specify target file explicitly"; exit 0
    fi
    echo "$FAKE_VERIFY_OUTPUT"
    ;;
esac
exit 0
"""


class OtsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bin = Path(self.tmp.name) / "bin"
        self.bin.mkdir()
        client = self.bin / "ots"
        client.write_text(FAKE)
        client.chmod(client.stat().st_mode | stat.S_IEXEC)
        self.old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = str(self.bin) + os.pathsep + self.old_path
        self.head = Path(self.tmp.name) / "ledger.head"
        self.head.write_text("gama-l head\nhead %s\ncount 3\n" % ("ab" * 32))

    def tearDown(self):
        os.environ["PATH"] = self.old_path
        os.environ.pop("FAKE_VERIFY_OUTPUT", None)
        self.tmp.cleanup()

    def test_a_pending_proof_is_reported_as_pending_not_confirmed(self):
        os.environ["FAKE_VERIFY_OUTPUT"] = "Calendar https://x: Pending confirmation in Bitcoin blockchain"
        self.assertEqual(T.ots_status(str(self.head) + ".ots", target=str(self.head))["state"], "pending")

    def test_a_confirmed_proof_names_the_block(self):
        os.environ["FAKE_VERIFY_OUTPUT"] = "Success! Bitcoin block 872341 attests existence as of 2026-12-13"
        status = T.ots_status(str(self.head) + ".ots", target=str(self.head))
        self.assertEqual(status["state"], "confirmed")
        self.assertEqual(status["block"], 872341)

    def test_a_missing_target_is_its_own_state(self):
        os.environ["FAKE_VERIFY_OUTPUT"] = "Could not open target: no such file"
        status = T.ots_status(str(self.head) + ".ots", target=str(Path(self.tmp.name) / "gone.head"))
        self.assertEqual(status["state"], "missing_target")

    def test_stamping_reports_the_head_it_stamped(self):
        os.environ["FAKE_VERIFY_OUTPUT"] = "Pending confirmation in Bitcoin blockchain"
        anchor = T.ots_stamp(str(self.head), upgrade=False)
        self.assertEqual(anchor["scheme"], "gama-l.ots/1")
        self.assertEqual(anchor["state"], "pending")
        self.assertIsNone(anchor["bitcoin_block"])
        self.assertEqual(len(anchor["proof_sha256"]), 64)
        self.assertTrue(os.path.exists(str(self.head) + ".ots"))

    def test_a_stamp_that_writes_no_proof_is_an_error(self):
        empty = Path(self.bin) / "ots"
        empty.write_text("#!/bin/sh\necho 'calendars unreachable' >&2\nexit 0\n")
        empty.chmod(0o755)
        with self.assertRaises(T.TimestampError) as caught:
            T.ots_stamp(str(self.head))
        self.assertEqual(caught.exception.code, "ots_failed")

    def test_no_client_is_said_plainly(self):
        os.environ["PATH"] = self.tmp.name
        with self.assertRaises(T.TimestampError) as caught:
            T.ots_status(str(self.head) + ".ots", target=str(self.head))
        self.assertEqual(caught.exception.code, "ots_missing")

    def test_the_head_file_says_head_and_count(self):
        text = T.head_file([{"sha256": "cd" * 32}, {"sha256": "ef" * 32}])
        self.assertIn("head " + "ef" * 32, text)
        self.assertIn("count 2", text)


if __name__ == "__main__":
    unittest.main()
