"""Both sides of the gate enter the chain: a refusal and an approval are the same kind of record."""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

STUB = '''
"""A stand-in for gama_decision: one deterministic answer, set by GATE_VERDICT."""
import os


def decide_tool(tool, args, context=None):
    decision = os.environ.get("GATE_VERDICT", "allow")
    return {"decision": decision, "tier": 0, "reason": "stub", "rule_id": "stub-1",
            "decision_hash": "deadbeef"}
'''

PROGRAM = """
tool lookup(q: Text) -> Text { return "found" }
let r = lookup("x")
print r
"""


class AllowanceReceiptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        package = self.dir / "gama_decision"
        package.mkdir()
        (package / "__init__.py").write_text("")
        (package / "decision_l0.py").write_text(textwrap.dedent(STUB))
        (self.dir / "p.gm").write_text(PROGRAM)
        self.ledger = self.dir / "l.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, **extra):
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(self.dir), str(ROOT)]),
                   GAMA_L_REQUIRE_GATE="1", GAMA_L_PROOF_LEDGER=str(self.ledger))
        env.pop("GATE_VERDICT", None)
        env.update(extra)
        return subprocess.run([sys.executable, str(ROOT / "gamal2.py"), "run", "p.gm"],
                              cwd=str(self.dir), env=env, capture_output=True, text=True,
                              timeout=180)

    def _records(self):
        return [json.loads(line) for line in self.ledger.read_text().splitlines() if line.strip()]

    def test_an_allowed_call_is_written_to_the_chain(self):
        done = self._run()
        self.assertEqual(done.returncode, 0, done.stderr)
        records = self._records()
        self.assertEqual(len(records), 1)
        self.assertTrue(records[0]["name"].startswith("allowed_lookup_"))
        self.assertEqual(records[0]["value"]["decision"], "allow")

    def test_the_allowance_carries_the_decision_hash_of_the_gate(self):
        self._run()
        value = self._records()[0]["value"]
        self.assertEqual(value["decision"], "allow")
        self.assertEqual(value["tier"], 0)
        self.assertIn("args_sha256", value)
        self.assertEqual(len(value["args_sha256"]), 64)

    def test_assumed_approval_is_recorded_as_unrecorded_not_as_approval(self):
        done = self._run(GATE_VERDICT="ask", GAMA_L_ASSUME_APPROVED="1")
        self.assertEqual(done.returncode, 0, done.stderr)
        value = self._records()[0]["value"]
        self.assertTrue(value["assumed"])
        self.assertEqual(value["approver"], "unrecorded")

    def test_a_named_approver_is_recorded(self):
        self._run(GATE_VERDICT="ask", GAMA_L_ASSUME_APPROVED="1", GAMA_L_APPROVED_BY="renato")
        self.assertEqual(self._records()[0]["value"]["approver"], "renato")

    def test_an_ask_without_a_bypass_is_refused_and_that_too_is_recorded(self):
        done = self._run(GATE_VERDICT="ask")
        self.assertNotEqual(done.returncode, 0)
        records = self._records()
        self.assertTrue(records[0]["name"].startswith("refused_lookup_"))
        self.assertEqual(records[0]["value"]["decision"], "ask")

    def test_deny_writes_a_refusal_and_nothing_else(self):
        done = self._run(GATE_VERDICT="deny")
        self.assertNotEqual(done.returncode, 0)
        names = [record["name"] for record in self._records()]
        self.assertEqual(len(names), 1)
        self.assertTrue(names[0].startswith("refused_lookup_"))


if __name__ == "__main__":
    unittest.main()
