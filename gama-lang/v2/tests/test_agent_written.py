"""Every committed agent-written program still passes the checker, and its header says who wrote it."""
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT.parents[1] / "examples" / "agent-written"


class AgentWrittenTests(unittest.TestCase):
    def test_every_committed_program_checks(self):
        files = sorted(SAMPLES.rglob("*.gm")) if SAMPLES.exists() else []
        self.assertTrue(files, "no agent-written programs are committed")
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        for path in files:
            done = subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "check", str(path),
                                   "--json-errors"], env=env, capture_output=True, text=True,
                                  timeout=120)
            self.assertEqual(done.returncode, 0, "%s: %s" % (path.name, done.stdout + done.stderr))

    def test_every_program_carries_a_provenance_header(self):
        files = sorted(SAMPLES.rglob("*.gm")) if SAMPLES.exists() else []
        for path in files:
            head = path.read_text(encoding="utf-8").splitlines()[:3]
            self.assertTrue(any("written by" in line for line in head),
                            "%s has no provenance header" % path.name)
            self.assertRegex("\n".join(head), r"prompt_sha256 [0-9a-f]{16}")

    def test_the_log_and_the_files_agree(self):
        log = SAMPLES / "log.jsonl"
        if not log.exists():
            self.skipTest("no log")
        import hashlib
        import json
        for line in log.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            if not record.get("ok") or not record.get("file_sha256"):
                continue
            path = SAMPLES / record["arm"] / record["model"] / record["file"]
            self.assertTrue(path.exists(), "log names a missing file: %s" % path)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(digest, record["file_sha256"],
                             "%s changed after the log was written" % path.name)


if __name__ == "__main__":
    unittest.main()
