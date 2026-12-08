"""The `attest-run` GitHub Action: what it runs, and that it fails when the command fails."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
ACTION = ROOT.parent.parent / ".github" / "actions" / "attest-run" / "action.yml"

WRAPPER = """#!/usr/bin/env bash
exec "{python}" "{script}" "$@"
"""


@unittest.skipUnless(ACTION.exists(), "composite action not present in this checkout")
class AttestRunTests(unittest.TestCase):
    def setUp(self):
        self.action = yaml.safe_load(ACTION.read_text(encoding="utf-8"))
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        wrapper = self.bin / "gama-l"
        wrapper.write_text(WRAPPER.format(python=sys.executable,
                                          script=ROOT / "gamal2.py"))
        wrapper.chmod(0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def _block(self):
        return self.action["runs"]["steps"][0]["run"].replace(
            'python3 -m pip install --quiet "gama-l>=3.27"', "true")

    def _run(self, command, tool="ci", sign="false", gate="off"):
        out = self.dir / "github_output"
        summary = self.dir / "summary.md"
        out.write_text("")
        summary.write_text("")
        ledger = self.dir / ".gama" / "ci.jsonl"
        env = dict(os.environ, ATTEST_COMMAND=command, ATTEST_TOOL=tool, ATTEST_LEDGER=str(ledger),
                   ATTEST_SIGN=sign, ATTEST_GATE=gate, GITHUB_OUTPUT=str(out),
                   GITHUB_STEP_SUMMARY=str(summary),
                   PATH="%s:%s" % (self.bin, os.environ["PATH"]))
        env.pop("GAMA_L_WRAP_GATE", None)
        env.pop("GAMA_L_PROOF_KEY_FILE", None)
        done = subprocess.run(["bash", "-c", self._block()], cwd=str(self.dir), env=env,
                              capture_output=True, text=True, timeout=180)
        return done, out.read_text(), summary.read_text(), ledger

    def test_the_action_declares_inputs_outputs_and_one_attestation_step(self):
        self.assertEqual(self.action["runs"]["using"], "composite")
        self.assertIn("command", self.action["inputs"])
        self.assertEqual(sorted(self.action["outputs"]), ["exit", "head"])
        self.assertIn("run-wrap", self.action["runs"]["steps"][0]["run"])
        self.assertTrue(any(step.get("uses", "").startswith("actions/upload-artifact")
                            for step in self.action["runs"]["steps"]))

    def test_a_successful_command_produces_a_receipt_and_a_summary(self):
        done, out, summary, ledger = self._run('python3 -c "print(1)"')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("exit=0", out)
        self.assertRegex(out, r"head=[0-9a-f]{64}")
        self.assertIn("GAMA-L attestation", summary)
        self.assertEqual(len(ledger.read_text().splitlines()), 1)

    def test_a_failing_command_fails_the_step_but_still_leaves_a_receipt(self):
        done, out, summary, ledger = self._run('python3 -c "import sys; sys.exit(3)"')
        self.assertEqual(done.returncode, 3)
        self.assertIn("exit=3", out)
        self.assertTrue(ledger.exists())
        record = json.loads(ledger.read_text().splitlines()[0])
        self.assertEqual(record["value"]["exit"], 3)

    def test_signing_produces_a_signed_record(self):
        done, _out, _summary, ledger = self._run('python3 -c "print(2)"', sign="true")
        self.assertEqual(done.returncode, 0, done.stderr)
        record = json.loads(ledger.read_text().splitlines()[0])
        self.assertEqual(record.get("sig_alg"), "ed25519")


if __name__ == "__main__":
    unittest.main()
